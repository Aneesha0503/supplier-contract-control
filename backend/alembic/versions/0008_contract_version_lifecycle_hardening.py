"""Task 2D.4.5C-R2 — Contract Version Lifecycle Security Hardening.

Hardens PostgreSQL privilege separation, executed-document integrity, effective-interval
closure coupling, and business-date activation enforcement around `contract_versions`
without rewriting migrations 0001-0007 or existing historical rows.

Key security controls:
  1. Dedicated non-login function-owner role `scc_lifecycle_owner` (`NOLOGIN NOINHERIT
     NOBYPASSRLS`) owns the SECURITY DEFINER lifecycle procedures (`SET search_path =
     pg_catalog, public`, zero dynamic SQL).
  2. Ordinary application role `scc_app` loses `UPDATE`, `DELETE`, and `TRUNCATE` on
     `contract_versions` (retaining `SELECT, INSERT` plus `EXECUTE` on the 4 lifecycle
     procedures).
  3. Trigger `prevent_contract_version_mutation()` enforces `current_user =
     'scc_lifecycle_owner'` plus internal transaction-local operation tagging, coupled
     `effective_to` closure (`EFFECTIVE -> SUPERSEDED | TERMINATED`), reopening/alteration
     blocking, and `effective_from <= org_business_date` on `SCHEDULED -> EFFECTIVE`.
  4. `_scc_validate_executed_document()` + `trg_contract_versions_insert_integrity`
     validate same-org + contract/amendment linkage, approved `document_role`
     (`EXECUTED_CONTRACT`, `EXECUTED_AMENDMENT`, `SIGNATURE_CERTIFICATE`), 64-hex SHA-256
     parity, and `executed_at` policy across inserts, attachments, and activations.

Revision ID: 0008_contract_version_lifecycle_hardening
Revises: 0007_contract_versioning
Create Date: 2026-12-17
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0008_cv_lifecycle_hardening"
down_revision = "0007_contract_versioning"
branch_labels = None
depends_on = None

LIFECYCLE_OWNER_ROLE = "scc_lifecycle_owner"
APP_RUNTIME_ROLE = "scc_app"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # ── 1. Provision or verify dedicated non-login function-owner role ────────
    role_exists = bind.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
        {"r": LIFECYCLE_OWNER_ROLE},
    ).scalar()

    if not role_exists:
        can_create_role = bind.execute(
            text(
                "SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user"
            )
        ).scalar_one()
        if not can_create_role:
            raise RuntimeError(
                "PostgreSQL role 'scc_lifecycle_owner' does not exist and current_user lacks "
                "CREATEROLE/SUPERUSER. Run the DBA test/cluster bootstrap SQL as postgres first "
                "(CREATE ROLE scc_lifecycle_owner NOLOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOBYPASSRLS) "
                "and run migrations via an admin/migrator role."
            )
        op.execute(
            """
            CREATE ROLE scc_lifecycle_owner
            NOLOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOBYPASSRLS;
            """
        )

    # Ensure scc_app cannot inherit or SET ROLE into scc_lifecycle_owner
    app_exists = bind.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
        {"r": APP_RUNTIME_ROLE},
    ).scalar()
    if app_exists:
        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1
                    FROM pg_auth_members am
                    JOIN pg_roles r ON r.oid = am.roleid
                    JOIN pg_roles m ON m.oid = am.member
                    WHERE r.rolname = 'scc_lifecycle_owner' AND m.rolname = 'scc_app'
                ) THEN
                    REVOKE scc_lifecycle_owner FROM scc_app;
                END IF;
            END
            $$;
            """
        )

    # Ensure table ownership on contract_versions belongs to migration admin (not scc_app)
    # whenever migration is executed by a separate privileged/migrator role.
    op.execute(
        """
        DO $$
        DECLARE
            v_owner name;
        BEGIN
            SELECT pg_get_userbyid(c.relowner) INTO v_owner
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = 'contract_versions';

            IF v_owner = 'scc_app' AND current_user <> 'scc_app' THEN
                EXECUTE format('ALTER TABLE public.contract_versions OWNER TO %I', current_user);
            END IF;
        END
        $$;
        """
    )

    # ── 2. Shared helper: authoritative executed-document validation ──────────
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public._scc_validate_executed_document(
            p_organization_id uuid,
            p_contract_id uuid,
            p_version_id uuid,
            p_originating_amendment_id uuid,
            p_document_id uuid,
            p_expected_sha256 text
        )
        RETURNS text
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_doc record;
            v_doc_sha text;
        BEGIN
            IF p_document_id IS NULL THEN
                RAISE EXCEPTION 'executed_document_id must not be NULL'
                    USING ERRCODE = '55000';
            END IF;

            SELECT
                id,
                organization_id,
                contract_id,
                contract_version_id,
                contract_amendment_id,
                document_role,
                sha256_digest
            INTO v_doc
            FROM public.documents
            WHERE id = p_document_id
              AND organization_id = p_organization_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'executed document % not found in organization %',
                    p_document_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.contract_id IS NOT NULL AND v_doc.contract_id <> p_contract_id THEN
                RAISE EXCEPTION 'executed document % belongs to a different contract (%)',
                    p_document_id, v_doc.contract_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.contract_version_id IS NOT NULL AND v_doc.contract_version_id <> p_version_id THEN
                RAISE EXCEPTION 'executed document % is bound to a different contract version (%)',
                    p_document_id, v_doc.contract_version_id
                    USING ERRCODE = '55000';
            END IF;

            IF p_originating_amendment_id IS NOT NULL
               AND v_doc.contract_amendment_id IS NOT NULL
               AND v_doc.contract_amendment_id <> p_originating_amendment_id THEN
                RAISE EXCEPTION 'executed document % belongs to a different contract amendment (%)',
                    p_document_id, v_doc.contract_amendment_id
                    USING ERRCODE = '55000';
            END IF;

            IF NOT COALESCE(
                (v_doc.contract_id IS NOT NULL AND v_doc.contract_id = p_contract_id)
                OR (v_doc.contract_version_id IS NOT NULL AND v_doc.contract_version_id = p_version_id)
                OR (
                    p_originating_amendment_id IS NOT NULL
                    AND v_doc.contract_amendment_id IS NOT NULL
                    AND v_doc.contract_amendment_id = p_originating_amendment_id
                ),
                FALSE
            ) THEN
                RAISE EXCEPTION 'executed document % lacks contract, version, or amendment context',
                    p_document_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.document_role NOT IN (
                'EXECUTED_CONTRACT',
                'EXECUTED_AMENDMENT',
                'SIGNATURE_CERTIFICATE'
            ) THEN
                RAISE EXCEPTION 'document % role % is not an approved executed contract evidence role',
                    p_document_id, v_doc.document_role
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.sha256_digest IS NULL OR v_doc.sha256_digest !~ '^[0-9a-fA-F]{64}$' THEN
                RAISE EXCEPTION 'executed document % lacks a valid 64-character SHA-256 digest',
                    p_document_id
                    USING ERRCODE = '55000';
            END IF;

            v_doc_sha := pg_catalog.lower(v_doc.sha256_digest);

            IF p_expected_sha256 IS NOT NULL AND pg_catalog.lower(p_expected_sha256) <> v_doc_sha THEN
                RAISE EXCEPTION 'executed_document_sha256 mismatch against validated document % digest',
                    p_document_id
                    USING ERRCODE = '55000';
            END IF;

            RETURN v_doc_sha;
        END;
        $$;
        """
    )

    # ── 3. Shared helper: strict active-tenant context assertion ──────────────
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public._scc_assert_lifecycle_tenant_context(
            p_organization_id uuid
        )
        RETURNS date
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_ctx_org_text text;
            v_ctx_org uuid;
            v_org_tz text;
        BEGIN
            IF p_organization_id IS NULL THEN
                RAISE EXCEPTION 'organization_id is required for lifecycle operation'
                    USING ERRCODE = '42501';
            END IF;

            v_ctx_org_text := NULLIF(pg_catalog.current_setting('app.current_org_id', true), '');
            IF v_ctx_org_text IS NULL THEN
                RAISE EXCEPTION 'tenant context app.current_org_id must be set before lifecycle operations'
                    USING ERRCODE = '42501';
            END IF;

            BEGIN
                v_ctx_org := v_ctx_org_text::uuid;
            EXCEPTION WHEN invalid_text_representation THEN
                RAISE EXCEPTION 'invalid app.current_org_id tenant context'
                    USING ERRCODE = '42501';
            END;

            IF v_ctx_org <> p_organization_id THEN
                RAISE EXCEPTION 'cross-tenant lifecycle operation denied (context %, target %)',
                    v_ctx_org, p_organization_id
                    USING ERRCODE = '42501';
            END IF;

            SELECT default_timezone
            INTO v_org_tz
            FROM public.organizations
            WHERE id = p_organization_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'organization % not found', p_organization_id
                    USING ERRCODE = '42501';
            END IF;

            RETURN (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(v_org_tz, ''), 'America/Chicago'))::date;
        END;
        $$;
        """
    )

    # ── 4. Authorized SECURITY DEFINER lifecycle operations ───────────────────
    # 4a. Atomic executed-document attachment & checksum/executed_at capture
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.scc_attach_contract_version_document(
            p_organization_id uuid,
            p_contract_id uuid,
            p_version_id uuid,
            p_document_id uuid,
            p_executed_at timestamptz DEFAULT NULL
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_ver record;
            v_sha text;
            v_amd_exec_at timestamptz;
            v_eff_exec_at timestamptz;
        BEGIN
            PERFORM public._scc_assert_lifecycle_tenant_context(p_organization_id);

            PERFORM 1
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status NOT IN ('SCHEDULED', 'EFFECTIVE') THEN
                RAISE EXCEPTION 'cannot attach executed document to % version %',
                    v_ver.version_status, p_version_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.executed_document_id IS NOT NULL THEN
                RAISE EXCEPTION 'executed_document_id is already set on contract version % and cannot be replaced',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            v_sha := public._scc_validate_executed_document(
                p_organization_id,
                p_contract_id,
                p_version_id,
                v_ver.originating_amendment_id,
                p_document_id,
                v_ver.executed_document_sha256
            );

            IF v_ver.originating_amendment_id IS NOT NULL THEN
                SELECT executed_at
                INTO v_amd_exec_at
                FROM public.contract_amendments
                WHERE id = v_ver.originating_amendment_id
                  AND organization_id = p_organization_id;
            END IF;

            IF v_ver.executed_at IS NOT NULL THEN
                IF p_executed_at IS NOT NULL AND p_executed_at <> v_ver.executed_at THEN
                    RAISE EXCEPTION 'executed_at already captured on version % and cannot be overwritten',
                        p_version_id
                        USING ERRCODE = '55000';
                END IF;
                v_eff_exec_at := v_ver.executed_at;
            ELSE
                v_eff_exec_at := COALESCE(p_executed_at, v_amd_exec_at);
            END IF;

            IF v_eff_exec_at IS NULL THEN
                RAISE EXCEPTION 'executed_at timestamp is required when attaching an executed document to version %',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'ATTACH_DOC', true);
                UPDATE public.contract_versions
                SET executed_document_id = p_document_id,
                    executed_document_sha256 = v_sha,
                    executed_at = v_eff_exec_at
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            RETURN p_version_id;
        END;
        $$;
        """
    )

    # 4b. Coupled supersession: EFFECTIVE -> SUPERSEDED + effective_to closure
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.scc_supersede_contract_version(
            p_organization_id uuid,
            p_contract_id uuid,
            p_version_id uuid,
            p_effective_to date
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_ctr record;
            v_ver record;
            v_closing_date date;
            v_overlap_id uuid;
        BEGIN
            PERFORM public._scc_assert_lifecycle_tenant_context(p_organization_id);

            SELECT id, current_version_id
            INTO v_ctr
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status <> 'EFFECTIVE' THEN
                RAISE EXCEPTION 'only EFFECTIVE versions can be superseded (version % is %)',
                    p_version_id, v_ver.version_status
                    USING ERRCODE = '55000';
            END IF;

            IF p_effective_to IS NULL THEN
                RAISE EXCEPTION 'p_effective_to closing date is required when superseding version %',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.effective_to IS NOT NULL AND p_effective_to <> v_ver.effective_to THEN
                RAISE EXCEPTION 'closed effective_to (%) on version % cannot be changed to %',
                    v_ver.effective_to, p_version_id, p_effective_to
                    USING ERRCODE = '55000';
            END IF;

            v_closing_date := COALESCE(v_ver.effective_to, p_effective_to);

            IF v_closing_date < v_ver.effective_from THEN
                RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)',
                    v_closing_date, v_ver.effective_from
                    USING ERRCODE = '55000';
            END IF;

            -- Validate half-open interval [effective_from, v_closing_date) has no overlap
            -- against other non-TERMINATED, non-SCHEDULED (or active/superseded) versions.
            SELECT other.id
            INTO v_overlap_id
            FROM public.contract_versions other
            WHERE other.organization_id = p_organization_id
              AND other.contract_id = p_contract_id
              AND other.id <> p_version_id
              AND other.version_status IN ('EFFECTIVE', 'SUPERSEDED')
              AND (other.effective_to IS NULL OR v_ver.effective_from < other.effective_to)
              AND (other.effective_from < v_closing_date)
            LIMIT 1;

            IF v_overlap_id IS NOT NULL THEN
                RAISE EXCEPTION 'closing version % to [%, %) overlaps existing version %',
                    p_version_id, v_ver.effective_from, v_closing_date, v_overlap_id
                    USING ERRCODE = '55000';
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'SUPERSEDE', true);
                UPDATE public.contract_versions
                SET version_status = 'SUPERSEDED',
                    is_current = FALSE,
                    effective_to = v_closing_date
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            IF v_ctr.current_version_id = p_version_id THEN
                UPDATE public.contracts
                SET current_version_id = NULL,
                    updated_at = pg_catalog.clock_timestamp()
                WHERE id = p_contract_id AND organization_id = p_organization_id;
            END IF;

            RETURN p_version_id;
        END;
        $$;
        """
    )

    # 4c. Scheduled activation: SCHEDULED -> EFFECTIVE (business date, predecessor closure, doc check)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.scc_activate_scheduled_contract_version(
            p_organization_id uuid,
            p_contract_id uuid,
            p_version_id uuid
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_business_date date;
            v_ver record;
            v_pred record;
            v_current_other uuid;
            v_overlap_id uuid;
        BEGIN
            v_business_date := public._scc_assert_lifecycle_tenant_context(p_organization_id);

            PERFORM 1
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status <> 'SCHEDULED' OR v_ver.is_current IS TRUE THEN
                RAISE EXCEPTION 'only non-current SCHEDULED versions can activate (version % status=%, is_current=%)',
                    p_version_id, v_ver.version_status, v_ver.is_current
                    USING ERRCODE = '55000';
            END IF;

            -- Enforce org business-date gate
            IF v_ver.effective_from > v_business_date THEN
                RAISE EXCEPTION 'cannot activate scheduled version % before effective_from (%) on org business date (%)',
                    p_version_id, v_ver.effective_from, v_business_date
                    USING ERRCODE = '55000';
            END IF;

            -- Enforce execution evidence & timestamp before marking EFFECTIVE
            IF v_ver.executed_document_id IS NULL THEN
                RAISE EXCEPTION 'cannot activate version % without verified executed_document_id',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            PERFORM public._scc_validate_executed_document(
                p_organization_id,
                p_contract_id,
                p_version_id,
                v_ver.originating_amendment_id,
                v_ver.executed_document_id,
                v_ver.executed_document_sha256
            );

            IF v_ver.executed_document_sha256 IS NULL OR v_ver.executed_at IS NULL THEN
                RAISE EXCEPTION 'cannot activate version % without executed_document_sha256 and executed_at',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            -- Single-current & no active EFFECTIVE version invariant
            SELECT id
            INTO v_current_other
            FROM public.contract_versions
            WHERE organization_id = p_organization_id
              AND contract_id = p_contract_id
              AND id <> p_version_id
              AND (is_current = TRUE OR version_status = 'EFFECTIVE')
            LIMIT 1;

            IF v_current_other IS NOT NULL THEN
                RAISE EXCEPTION 'predecessor/active version % must be superseded or terminated before activating %',
                    v_current_other, p_version_id
                    USING ERRCODE = '55000';
            END IF;

            -- Validate declared predecessor closure
            IF v_ver.supersedes_version_id IS NOT NULL THEN
                SELECT id, version_status, is_current, effective_to
                INTO v_pred
                FROM public.contract_versions
                WHERE id = v_ver.supersedes_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;

                IF NOT FOUND THEN
                    RAISE EXCEPTION 'supersedes_version_id % not found on contract %',
                        v_ver.supersedes_version_id, p_contract_id
                        USING ERRCODE = '55000';
                END IF;

                IF v_pred.version_status NOT IN ('SUPERSEDED', 'TERMINATED')
                   OR v_pred.is_current IS TRUE
                   OR v_pred.effective_to IS NULL
                   OR v_pred.effective_to > v_ver.effective_from THEN
                    RAISE EXCEPTION 'predecessor version % must be closed (<= %) and non-current before activating %',
                        v_pred.id, v_ver.effective_from, p_version_id
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            -- Validate half-open interval non-overlap against all non-TERMINATED active/superseded versions
            SELECT other.id
            INTO v_overlap_id
            FROM public.contract_versions other
            WHERE other.organization_id = p_organization_id
              AND other.contract_id = p_contract_id
              AND other.id <> p_version_id
              AND other.version_status IN ('EFFECTIVE', 'SUPERSEDED')
              AND (other.effective_to IS NULL OR v_ver.effective_from < other.effective_to)
              AND (v_ver.effective_to IS NULL OR other.effective_from < v_ver.effective_to)
            LIMIT 1;

            IF v_overlap_id IS NOT NULL THEN
                RAISE EXCEPTION 'activating version % [%, %) overlaps existing version %',
                    p_version_id, v_ver.effective_from, v_ver.effective_to, v_overlap_id
                    USING ERRCODE = '55000';
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'ACTIVATE', true);
                UPDATE public.contract_versions
                SET version_status = 'EFFECTIVE',
                    is_current = TRUE
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            UPDATE public.contracts
            SET current_version_id = p_version_id,
                updated_at = pg_catalog.clock_timestamp()
            WHERE id = p_contract_id AND organization_id = p_organization_id;

            RETURN p_version_id;
        END;
        $$;
        """
    )

    # 4d. Coupled termination / scheduled withdrawal: SCHEDULED|EFFECTIVE -> TERMINATED
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.scc_terminate_contract_version(
            p_organization_id uuid,
            p_contract_id uuid,
            p_version_id uuid,
            p_effective_to date DEFAULT NULL
        )
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_ctr record;
            v_ver record;
            v_closing_date date;
        BEGIN
            PERFORM public._scc_assert_lifecycle_tenant_context(p_organization_id);

            SELECT id, current_version_id
            INTO v_ctr
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status NOT IN ('SCHEDULED', 'EFFECTIVE') THEN
                RAISE EXCEPTION 'only SCHEDULED or EFFECTIVE versions can be terminated (version % is %)',
                    p_version_id, v_ver.version_status
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status = 'SCHEDULED' THEN
                -- Cancelling a scheduled version closes to empty half-open interval [T, T)
                IF v_ver.effective_to IS NOT NULL THEN
                    IF p_effective_to IS NOT NULL AND p_effective_to <> v_ver.effective_to THEN
                        RAISE EXCEPTION 'closed effective_to (%) on scheduled version % cannot be changed to %',
                            v_ver.effective_to, p_version_id, p_effective_to
                            USING ERRCODE = '55000';
                    END IF;
                    v_closing_date := v_ver.effective_to;
                ELSE
                    v_closing_date := COALESCE(p_effective_to, v_ver.effective_from);
                    IF v_closing_date <> v_ver.effective_from THEN
                        RAISE EXCEPTION 'cancelling scheduled version % must set empty interval effective_to = effective_from (%)',
                            p_version_id, v_ver.effective_from
                            USING ERRCODE = '55000';
                    END IF;
                END IF;
            ELSE
                -- Terminating an EFFECTIVE version requires closing effective_to (or preserving existing)
                IF v_ver.effective_to IS NOT NULL THEN
                    IF p_effective_to IS NOT NULL AND p_effective_to <> v_ver.effective_to THEN
                        RAISE EXCEPTION 'closed effective_to (%) on effective version % cannot be changed to %',
                            v_ver.effective_to, p_version_id, p_effective_to
                            USING ERRCODE = '55000';
                    END IF;
                    v_closing_date := v_ver.effective_to;
                ELSE
                    IF p_effective_to IS NULL THEN
                        RAISE EXCEPTION 'p_effective_to closing date is required when terminating open EFFECTIVE version %',
                            p_version_id
                            USING ERRCODE = '55000';
                    END IF;
                    IF p_effective_to < v_ver.effective_from THEN
                        RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)',
                            p_effective_to, v_ver.effective_from
                            USING ERRCODE = '55000';
                    END IF;
                    v_closing_date := p_effective_to;
                END IF;
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'TERMINATE', true);
                UPDATE public.contract_versions
                SET version_status = 'TERMINATED',
                    is_current = FALSE,
                    effective_to = v_closing_date
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            IF v_ctr.current_version_id = p_version_id THEN
                UPDATE public.contracts
                SET current_version_id = NULL,
                    updated_at = pg_catalog.clock_timestamp()
                WHERE id = p_contract_id AND organization_id = p_organization_id;
            END IF;

            RETURN p_version_id;
        END;
        $$;
        """
    )

    # ── 5. Insert integrity trigger & hardened Update/Delete trigger ──────────
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.validate_contract_version_insert()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_doc_sha text;
            v_overlap_id uuid;
        BEGIN
            IF NEW.executed_document_id IS NULL AND NEW.executed_document_sha256 IS NOT NULL THEN
                RAISE EXCEPTION 'executed_document_sha256 cannot be supplied without executed_document_id'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.executed_document_id IS NOT NULL THEN
                v_doc_sha := public._scc_validate_executed_document(
                    NEW.organization_id,
                    NEW.contract_id,
                    NEW.id,
                    NEW.originating_amendment_id,
                    NEW.executed_document_id,
                    NEW.executed_document_sha256
                );
                NEW.executed_document_sha256 := v_doc_sha;
            END IF;

            IF NEW.version_status IN ('EFFECTIVE', 'SUPERSEDED') THEN
                SELECT other.id
                INTO v_overlap_id
                FROM public.contract_versions other
                WHERE other.organization_id = NEW.organization_id
                  AND other.contract_id = NEW.contract_id
                  AND other.id <> NEW.id
                  AND other.version_status IN ('EFFECTIVE', 'SUPERSEDED')
                  AND (other.effective_to IS NULL OR NEW.effective_from < other.effective_to)
                  AND (NEW.effective_to IS NULL OR other.effective_from < NEW.effective_to)
                LIMIT 1;

                IF v_overlap_id IS NOT NULL THEN
                    RAISE EXCEPTION 'inserted contract version [%, %) overlaps existing version %',
                        NEW.effective_from, NEW.effective_to, v_overlap_id
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE TRIGGER trg_contract_versions_insert_integrity
        BEFORE INSERT ON public.contract_versions
        FOR EACH ROW EXECUTE FUNCTION public.validate_contract_version_insert();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_contract_version_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_op text;
            v_org_tz text;
            v_business_date date;
            status_changed boolean;
            is_current_changed boolean;
            effective_to_changed boolean;
            exec_doc_changed boolean;
            exec_sha_changed boolean;
            exec_at_changed boolean;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'contract_versions is immutable: DELETE operations are prohibited'
                    USING ERRCODE = '55000';
            END IF;

            IF current_user <> 'scc_lifecycle_owner' THEN
                RAISE EXCEPTION 'direct UPDATE on contract_versions is denied for role %; use authorized lifecycle functions',
                    current_user
                    USING ERRCODE = '42501';
            END IF;

            v_op := NULLIF(pg_catalog.current_setting('scc.cv_op_context', true), '');
            IF v_op IS NULL OR v_op NOT IN ('ATTACH_DOC', 'ACTIVATE', 'SUPERSEDE', 'TERMINATE') THEN
                RAISE EXCEPTION 'contract_versions update rejected outside authorized lifecycle boundary'
                    USING ERRCODE = '42501';
            END IF;

            -- 1. All historical identity, sequencing, term snapshots & provenance are strictly immutable
            IF (
                NEW.id IS DISTINCT FROM OLD.id OR
                NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                NEW.contract_id IS DISTINCT FROM OLD.contract_id OR
                NEW.sequence_number IS DISTINCT FROM OLD.sequence_number OR
                NEW.version_number IS DISTINCT FROM OLD.version_number OR
                NEW.amendment_code IS DISTINCT FROM OLD.amendment_code OR
                NEW.version_kind IS DISTINCT FROM OLD.version_kind OR
                NEW.supersedes_version_id IS DISTINCT FROM OLD.supersedes_version_id OR
                NEW.originating_amendment_id IS DISTINCT FROM OLD.originating_amendment_id OR
                NEW.title IS DISTINCT FROM OLD.title OR
                NEW.status IS DISTINCT FROM OLD.status OR
                NEW.effective_from IS DISTINCT FROM OLD.effective_from OR
                NEW.commercial_delta IS DISTINCT FROM OLD.commercial_delta OR
                NEW.clause_summary IS DISTINCT FROM OLD.clause_summary OR
                NEW.legal_approver IS DISTINCT FROM OLD.legal_approver OR
                NEW.modified_clauses IS DISTINCT FROM OLD.modified_clauses OR
                NEW.currency IS DISTINCT FROM OLD.currency OR
                NEW.total_contract_value_snapshot IS DISTINCT FROM OLD.total_contract_value_snapshot OR
                NEW.payment_terms_snapshot IS DISTINCT FROM OLD.payment_terms_snapshot OR
                NEW.covered_plants_snapshot IS DISTINCT FROM OLD.covered_plants_snapshot OR
                NEW.price_schedule_snapshot IS DISTINCT FROM OLD.price_schedule_snapshot OR
                NEW.sla_terms_snapshot IS DISTINCT FROM OLD.sla_terms_snapshot OR
                NEW.header_terms_snapshot IS DISTINCT FROM OLD.header_terms_snapshot OR
                NEW.obligations_snapshot IS DISTINCT FROM OLD.obligations_snapshot OR
                NEW.snapshot_provenance IS DISTINCT FROM OLD.snapshot_provenance OR
                NEW.record_origin IS DISTINCT FROM OLD.record_origin OR
                NEW.source_system_id IS DISTINCT FROM OLD.source_system_id OR
                NEW.external_record_id IS DISTINCT FROM OLD.external_record_id OR
                NEW.external_version IS DISTINCT FROM OLD.external_version OR
                NEW.source_updated_at IS DISTINCT FROM OLD.source_updated_at OR
                NEW.source_payload_sha256 IS DISTINCT FROM OLD.source_payload_sha256 OR
                NEW.ingested_event_id IS DISTINCT FROM OLD.ingested_event_id OR
                NEW.created_by_id IS DISTINCT FROM OLD.created_by_id OR
                NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'contract_versions snapshot terms, sequence, and provenance fields are immutable'
                    USING ERRCODE = '55000';
            END IF;

            status_changed := (NEW.version_status IS DISTINCT FROM OLD.version_status);
            is_current_changed := (NEW.is_current IS DISTINCT FROM OLD.is_current);
            effective_to_changed := (NEW.effective_to IS DISTINCT FROM OLD.effective_to);
            exec_doc_changed := (NEW.executed_document_id IS DISTINCT FROM OLD.executed_document_id);
            exec_sha_changed := (NEW.executed_document_sha256 IS DISTINCT FROM OLD.executed_document_sha256);
            exec_at_changed := (NEW.executed_at IS DISTINCT FROM OLD.executed_at);

            -- 2. Executed document & checksum one-way atomic attachment
            IF v_op = 'ATTACH_DOC' THEN
                IF status_changed OR is_current_changed OR effective_to_changed THEN
                    RAISE EXCEPTION 'ATTACH_DOC cannot mutate version_status, is_current, or effective_to'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.executed_document_id IS NOT NULL THEN
                    RAISE EXCEPTION 'executed_document_id on contract_versions cannot be replaced or removed'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.executed_document_id IS NULL OR NEW.executed_document_sha256 IS NULL OR NEW.executed_at IS NULL THEN
                    RAISE EXCEPTION 'ATTACH_DOC requires non-null executed_document_id, executed_document_sha256, and executed_at'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.executed_at IS NOT NULL AND exec_at_changed THEN
                    RAISE EXCEPTION 'existing executed_at on contract_versions is immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END IF;

            IF exec_doc_changed OR exec_sha_changed OR exec_at_changed THEN
                RAISE EXCEPTION 'executed document fields may only be populated via scc_attach_contract_version_document'
                    USING ERRCODE = '55000';
            END IF;

            -- 3. Closed effective_to cannot be reopened/altered; closing MUST couple to SUPERSEDED/TERMINATED
            IF effective_to_changed THEN
                IF OLD.effective_to IS NOT NULL THEN
                    RAISE EXCEPTION 'closed effective_to on contract_versions cannot be reopened or changed'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.effective_to < OLD.effective_from THEN
                    RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)', NEW.effective_to, OLD.effective_from
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.version_status NOT IN ('SUPERSEDED', 'TERMINATED') THEN
                    RAISE EXCEPTION 'effective_to cannot be closed while leaving version_status=%', NEW.version_status
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            -- 4. Validate controlled state transitions & operation alignment
            IF NOT status_changed THEN
                RAISE EXCEPTION 'lifecycle operation % requires valid version_status transition', v_op
                    USING ERRCODE = '55000';
            END IF;

            IF v_op = 'ACTIVATE' THEN
                IF NOT (
                    OLD.version_status = 'SCHEDULED' AND NEW.version_status = 'EFFECTIVE'
                    AND OLD.is_current = FALSE AND NEW.is_current = TRUE
                ) THEN
                    RAISE EXCEPTION 'invalid ACTIVATE transition (%/% -> %/%)',
                        OLD.version_status, OLD.is_current, NEW.version_status, NEW.is_current
                        USING ERRCODE = '55000';
                END IF;
                SELECT default_timezone INTO v_org_tz
                FROM public.organizations
                WHERE id = OLD.organization_id;
                v_business_date := (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(v_org_tz, ''), 'America/Chicago'))::date;
                IF OLD.effective_from > v_business_date THEN
                    RAISE EXCEPTION 'cannot activate scheduled version prior to effective_from (%) on business date (%)',
                        OLD.effective_from, v_business_date
                        USING ERRCODE = '55000';
                END IF;
            ELSIF v_op = 'SUPERSEDE' THEN
                IF NOT (
                    OLD.version_status = 'EFFECTIVE' AND NEW.version_status = 'SUPERSEDED'
                    AND NEW.is_current = FALSE AND NEW.effective_to IS NOT NULL
                ) THEN
                    RAISE EXCEPTION 'invalid SUPERSEDE transition (% -> %, is_current=%, effective_to=%)',
                        OLD.version_status, NEW.version_status, NEW.is_current, NEW.effective_to
                        USING ERRCODE = '55000';
                END IF;
            ELSIF v_op = 'TERMINATE' THEN
                IF NOT (
                    OLD.version_status IN ('SCHEDULED', 'EFFECTIVE') AND NEW.version_status = 'TERMINATED'
                    AND NEW.is_current = FALSE AND NEW.effective_to IS NOT NULL
                ) THEN
                    RAISE EXCEPTION 'invalid TERMINATE transition (% -> %, is_current=%, effective_to=%)',
                        OLD.version_status, NEW.version_status, NEW.is_current, NEW.effective_to
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.version_status = 'SCHEDULED' AND NEW.effective_to <> OLD.effective_from THEN
                    RAISE EXCEPTION 'scheduled cancellation must close effective_to (%) equal to effective_from (%)',
                        NEW.effective_to, OLD.effective_from
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;
        """
    )

    # ── 6. Ownership, narrow privileges, and REVOKE UPDATE from scc_app ───────
    op.execute(
        """
        GRANT USAGE, CREATE ON SCHEMA public TO scc_lifecycle_owner;

        ALTER FUNCTION public._scc_validate_executed_document(uuid, uuid, uuid, uuid, uuid, text)
            OWNER TO scc_lifecycle_owner;
        ALTER FUNCTION public._scc_assert_lifecycle_tenant_context(uuid)
            OWNER TO scc_lifecycle_owner;
        ALTER FUNCTION public.scc_attach_contract_version_document(uuid, uuid, uuid, uuid, timestamptz)
            OWNER TO scc_lifecycle_owner;
        ALTER FUNCTION public.scc_supersede_contract_version(uuid, uuid, uuid, date)
            OWNER TO scc_lifecycle_owner;
        ALTER FUNCTION public.scc_activate_scheduled_contract_version(uuid, uuid, uuid)
            OWNER TO scc_lifecycle_owner;
        ALTER FUNCTION public.scc_terminate_contract_version(uuid, uuid, uuid, date)
            OWNER TO scc_lifecycle_owner;

        REVOKE CREATE ON SCHEMA public FROM scc_lifecycle_owner;
        GRANT SELECT ON public.organizations, public.contracts, public.contract_amendments, public.documents
            TO scc_lifecycle_owner;
        GRANT SELECT, UPDATE (
            version_status,
            is_current,
            effective_to,
            executed_document_id,
            executed_document_sha256,
            executed_at
        ) ON public.contract_versions TO scc_lifecycle_owner;
        GRANT UPDATE (current_version_id, updated_at) ON public.contracts TO scc_lifecycle_owner;

        REVOKE ALL ON FUNCTION public._scc_validate_executed_document(uuid, uuid, uuid, uuid, uuid, text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public._scc_assert_lifecycle_tenant_context(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.scc_attach_contract_version_document(uuid, uuid, uuid, uuid, timestamptz) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.scc_supersede_contract_version(uuid, uuid, uuid, date) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.scc_activate_scheduled_contract_version(uuid, uuid, uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.scc_terminate_contract_version(uuid, uuid, uuid, date) FROM PUBLIC;

        REVOKE ALL ON public.contract_versions FROM PUBLIC;
        """
    )

    if app_exists:
        op.execute(
            """
            REVOKE ALL ON public.contract_versions FROM scc_app;
            GRANT SELECT, INSERT ON public.contract_versions TO scc_app;

            GRANT EXECUTE ON FUNCTION public._scc_validate_executed_document(uuid, uuid, uuid, uuid, uuid, text) TO scc_app;
            GRANT EXECUTE ON FUNCTION public.scc_attach_contract_version_document(uuid, uuid, uuid, uuid, timestamptz) TO scc_app;
            GRANT EXECUTE ON FUNCTION public.scc_supersede_contract_version(uuid, uuid, uuid, date) TO scc_app;
            GRANT EXECUTE ON FUNCTION public.scc_activate_scheduled_contract_version(uuid, uuid, uuid) TO scc_app;
            GRANT EXECUTE ON FUNCTION public.scc_terminate_contract_version(uuid, uuid, uuid, date) TO scc_app;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    app_exists = bind.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
        {"r": APP_RUNTIME_ROLE},
    ).scalar()

    op.execute("DROP TRIGGER IF EXISTS trg_contract_versions_insert_integrity ON public.contract_versions;")
    op.execute("DROP FUNCTION IF EXISTS public.validate_contract_version_insert();")

    # Restore exact 0007 prevent_contract_version_mutation() definition
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_contract_version_mutation()
        RETURNS trigger AS $$
        DECLARE
            status_changed boolean;
            is_current_changed boolean;
            effective_to_changed boolean;
            exec_doc_changed boolean;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'contract_versions is immutable: DELETE operations are prohibited'
                    USING ERRCODE = '55000';
            END IF;

            IF (
                NEW.id IS DISTINCT FROM OLD.id OR
                NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                NEW.contract_id IS DISTINCT FROM OLD.contract_id OR
                NEW.sequence_number IS DISTINCT FROM OLD.sequence_number OR
                NEW.version_number IS DISTINCT FROM OLD.version_number OR
                NEW.amendment_code IS DISTINCT FROM OLD.amendment_code OR
                NEW.version_kind IS DISTINCT FROM OLD.version_kind OR
                NEW.supersedes_version_id IS DISTINCT FROM OLD.supersedes_version_id OR
                NEW.originating_amendment_id IS DISTINCT FROM OLD.originating_amendment_id OR
                NEW.title IS DISTINCT FROM OLD.title OR
                NEW.status IS DISTINCT FROM OLD.status OR
                NEW.effective_from IS DISTINCT FROM OLD.effective_from OR
                NEW.commercial_delta IS DISTINCT FROM OLD.commercial_delta OR
                NEW.clause_summary IS DISTINCT FROM OLD.clause_summary OR
                NEW.executed_document_sha256 IS DISTINCT FROM OLD.executed_document_sha256 OR
                NEW.legal_approver IS DISTINCT FROM OLD.legal_approver OR
                NEW.executed_at IS DISTINCT FROM OLD.executed_at OR
                NEW.modified_clauses IS DISTINCT FROM OLD.modified_clauses OR
                NEW.currency IS DISTINCT FROM OLD.currency OR
                NEW.total_contract_value_snapshot IS DISTINCT FROM OLD.total_contract_value_snapshot OR
                NEW.payment_terms_snapshot IS DISTINCT FROM OLD.payment_terms_snapshot OR
                NEW.covered_plants_snapshot IS DISTINCT FROM OLD.covered_plants_snapshot OR
                NEW.price_schedule_snapshot IS DISTINCT FROM OLD.price_schedule_snapshot OR
                NEW.sla_terms_snapshot IS DISTINCT FROM OLD.sla_terms_snapshot OR
                NEW.header_terms_snapshot IS DISTINCT FROM OLD.header_terms_snapshot OR
                NEW.obligations_snapshot IS DISTINCT FROM OLD.obligations_snapshot OR
                NEW.snapshot_provenance IS DISTINCT FROM OLD.snapshot_provenance OR
                NEW.record_origin IS DISTINCT FROM OLD.record_origin OR
                NEW.source_system_id IS DISTINCT FROM OLD.source_system_id OR
                NEW.external_record_id IS DISTINCT FROM OLD.external_record_id OR
                NEW.external_version IS DISTINCT FROM OLD.external_version OR
                NEW.source_updated_at IS DISTINCT FROM OLD.source_updated_at OR
                NEW.source_payload_sha256 IS DISTINCT FROM OLD.source_payload_sha256 OR
                NEW.ingested_event_id IS DISTINCT FROM OLD.ingested_event_id OR
                NEW.created_by_id IS DISTINCT FROM OLD.created_by_id OR
                NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'contract_versions snapshot terms, sequence, and provenance fields are immutable'
                    USING ERRCODE = '55000';
            END IF;

            status_changed := (NEW.version_status IS DISTINCT FROM OLD.version_status);
            is_current_changed := (NEW.is_current IS DISTINCT FROM OLD.is_current);
            effective_to_changed := (NEW.effective_to IS DISTINCT FROM OLD.effective_to);
            exec_doc_changed := (NEW.executed_document_id IS DISTINCT FROM OLD.executed_document_id);

            IF exec_doc_changed AND OLD.executed_document_id IS NOT NULL THEN
                RAISE EXCEPTION 'executed_document_id on contract_versions cannot be replaced or removed'
                    USING ERRCODE = '55000';
            END IF;

            IF effective_to_changed THEN
                IF OLD.effective_to IS NOT NULL THEN
                    RAISE EXCEPTION 'closed effective_to on contract_versions cannot be reopened or changed'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.effective_to < OLD.effective_from THEN
                    RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)', NEW.effective_to, OLD.effective_from
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF status_changed THEN
                IF NOT (
                    (OLD.version_status = 'SCHEDULED' AND NEW.version_status IN ('EFFECTIVE', 'TERMINATED')) OR
                    (OLD.version_status = 'EFFECTIVE' AND NEW.version_status IN ('SUPERSEDED', 'TERMINATED'))
                ) THEN
                    RAISE EXCEPTION 'invalid contract_versions state transition: % -> %', OLD.version_status, NEW.version_status
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            IF is_current_changed THEN
                IF NOT (
                    (OLD.is_current = FALSE AND NEW.is_current = TRUE
                     AND OLD.version_status = 'SCHEDULED' AND NEW.version_status = 'EFFECTIVE')
                    OR
                    (OLD.is_current = TRUE AND NEW.is_current = FALSE
                     AND OLD.version_status = 'EFFECTIVE' AND NEW.version_status IN ('SUPERSEDED', 'TERMINATED'))
                ) THEN
                    RAISE EXCEPTION 'arbitrary is_current transition rejected (status % -> %, is_current % -> %)',
                        OLD.version_status, NEW.version_status, OLD.is_current, NEW.is_current
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute("DROP FUNCTION IF EXISTS public.scc_attach_contract_version_document(uuid, uuid, uuid, uuid, timestamptz);")
    op.execute("DROP FUNCTION IF EXISTS public.scc_supersede_contract_version(uuid, uuid, uuid, date);")
    op.execute("DROP FUNCTION IF EXISTS public.scc_activate_scheduled_contract_version(uuid, uuid, uuid);")
    op.execute("DROP FUNCTION IF EXISTS public.scc_terminate_contract_version(uuid, uuid, uuid, date);")
    op.execute("DROP FUNCTION IF EXISTS public._scc_validate_executed_document(uuid, uuid, uuid, uuid, uuid, text);")
    op.execute("DROP FUNCTION IF EXISTS public._scc_assert_lifecycle_tenant_context(uuid);")

    if app_exists:
        op.execute("GRANT ALL ON public.contract_versions TO scc_app;")

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_lifecycle_owner') THEN
                REVOKE ALL ON public.contract_versions FROM scc_lifecycle_owner;
                REVOKE ALL ON public.contracts FROM scc_lifecycle_owner;
                REVOKE ALL ON public.organizations, public.contract_amendments, public.documents FROM scc_lifecycle_owner;
            END IF;
        END
        $$;
        """
    )
