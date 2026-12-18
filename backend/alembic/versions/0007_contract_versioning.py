"""Task 2D.4.5C-R1 — Controlled Migration 0007: Contract Versioning Schema & Core Models.

Establishes three distinct data responsibilities:
  1. `contracts` — long-lived contract identity and current projection (`current_version_id`).
  2. `contract_amendments` — amendment workflow records (drafts, received, review, approval,
     execution, scheduled/effective/superseded/rejected/withdrawn metadata).
  3. `contract_versions` — immutable, execution-grade snapshots (`sequence_number`, term & SLA
     snapshots, `snapshot_provenance`, `trg_contract_versions_immutable`).

Additive extensions:
  - `assurance_runs.contract_version_id` (nullable composite FK ON DELETE RESTRICT)
  - `documents.contract_version_id`, `documents.contract_amendment_id`, `document_role`,
    `extraction_provenance`
  - Replaces `fk_contract_versions_org_contract` ON DELETE CASCADE -> ON DELETE RESTRICT

Revision ID: 0007_contract_versioning
Revises: 0006_supplier_foundation
Create Date: 2026-12-17
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.models.canonical import iso_4217_check_sql

revision = "0007_contract_versioning"
down_revision = "0006_supplier_foundation"
branch_labels = None
depends_on = None


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = _json_type()
    json_array_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")
    json_obj_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    if is_pg:
        # Allow migration backfill across tenants while executing within migration transaction.
        op.execute("SELECT set_config('app.rls_bypass', 'on', true)")

    # ── 1. Relax rigid nullable columns on contracts & add unique/version anchor on contract_versions ─
    op.alter_column("contracts", "expiration_date", existing_type=sa.Date(), nullable=True)
    op.alter_column("contracts", "contract_owner", existing_type=sa.String(length=200), nullable=True)
    op.alter_column("contracts", "legal_reviewer", existing_type=sa.String(length=200), nullable=True)

    # Required composite unique key so contracts.(organization_id, id, current_version_id) cannot point
    # to another contract's version or another tenant's version.
    op.create_unique_constraint(
        "uq_contract_versions_org_ctr_id",
        "contract_versions",
        ["organization_id", "contract_id", "id"],
    )

    # ── 2. Create `contract_amendments` (1 new tenant-scoped table) ──────────
    op.create_table(
        "contract_amendments",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("target_base_version_id", sa.Uuid(), nullable=True),
        sa.Column("resulting_version_id", sa.Uuid(), nullable=True),
        sa.Column("amendment_code", sa.String(length=64), nullable=False),
        sa.Column("proposed_version_number", sa.String(length=32), nullable=False),
        sa.Column(
            "amendment_kind",
            sa.String(length=24),
            nullable=False,
            server_default="AMENDMENT",
        ),
        sa.Column(
            "amendment_state",
            sa.String(length=32),
            nullable=False,
            server_default="RECEIVED",
        ),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("change_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "commercial_delta",
            sa.Numeric(18, 4),
            nullable=False,
            server_default="0.0000",
        ),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column(
            "modified_clauses",
            json_type,
            nullable=False,
            server_default=json_array_default,
        ),
        sa.Column(
            "proposed_terms_delta",
            json_type,
            nullable=False,
            server_default=json_obj_default,
        ),
        sa.Column(
            "origin_type",
            sa.String(length=24),
            nullable=False,
            server_default="INTEGRATION",
        ),
        sa.Column("source_system_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=True),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_payload_sha256", sa.String(length=64), nullable=True),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("source_document_id", sa.Uuid(), nullable=True),
        sa.Column("executed_document_id", sa.Uuid(), nullable=True),
        sa.Column("submitted_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("executed_by_id", sa.Uuid(), nullable=True),
        sa.Column("legal_approver", sa.String(length=200), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_contract_amendments_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "contract_id",
            "amendment_code",
            name="uq_contract_amendments_org_ctr_code",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_amd_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "target_base_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_amd_org_base_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "resulting_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_amd_org_res_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_amd_org_src_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_amd_org_ing_evt",
            ondelete="SET NULL (ingested_event_id)" if is_pg else "SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_amd_org_src_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "executed_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_amd_org_exec_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "submitted_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_submitter",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_reviewer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "approved_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_approver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "executed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_executor",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "amendment_kind IN ('AMENDMENT', 'RENEWAL', 'TERMINATION', 'CORRECTION')",
            name="ck_amd_kind",
        ),
        sa.CheckConstraint(
            "amendment_state IN ('DRAFT', 'RECEIVED', 'UNDER_REVIEW', 'APPROVED', 'EXECUTED', "
            "'SCHEDULED', 'EFFECTIVE', 'SUPERSEDED', 'REJECTED', 'WITHDRAWN')",
            name="ck_amd_state",
        ),
        sa.CheckConstraint(
            "origin_type IN ('INTEGRATION', 'AI_EXTRACTED', 'MANUAL_FALLBACK')",
            name="ck_amd_origin_type",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_amd_dates",
        ),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_amd_currency_iso4217"),
        sa.CheckConstraint(
            "executed_by_id IS NULL OR submitted_by_id IS NULL "
            "OR origin_type <> 'MANUAL_FALLBACK' OR executed_by_id <> submitted_by_id",
            name="ck_amd_sod_exec_submitter",
        ),
    )
    op.create_index("ix_contract_amendments_organization_id", "contract_amendments", ["organization_id"])
    op.create_index(
        "uq_contract_amendments_org_src_ext",
        "contract_amendments",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )
    op.create_index(
        "ix_contract_amendments_org_ctr_state",
        "contract_amendments",
        ["organization_id", "contract_id", "amendment_state"],
    )

    # ── 3. Extend `contract_versions` additively before backfill ─────────────
    op.add_column("contract_versions", sa.Column("sequence_number", sa.Integer(), nullable=True))
    op.add_column(
        "contract_versions",
        sa.Column("version_kind", sa.String(length=24), nullable=False, server_default="BASE"),
    )
    op.add_column(
        "contract_versions",
        sa.Column("version_status", sa.String(length=24), nullable=False, server_default="EFFECTIVE"),
    )
    op.add_column(
        "contract_versions",
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("contract_versions", sa.Column("supersedes_version_id", sa.Uuid(), nullable=True))
    op.add_column("contract_versions", sa.Column("originating_amendment_id", sa.Uuid(), nullable=True))
    op.add_column("contract_versions", sa.Column("executed_document_id", sa.Uuid(), nullable=True))
    op.add_column(
        "contract_versions",
        sa.Column("executed_document_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column("contract_versions", sa.Column("legal_approver", sa.String(length=200), nullable=True))
    op.add_column(
        "contract_versions",
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "contract_versions",
        sa.Column("modified_clauses", json_type, nullable=False, server_default=json_array_default),
    )
    op.add_column(
        "contract_versions",
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "total_contract_value_snapshot",
            sa.Numeric(18, 4),
            nullable=False,
            server_default="0.0000",
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column("payment_terms_snapshot", sa.String(length=64), nullable=False, server_default="Net 45"),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "covered_plants_snapshot",
            json_type,
            nullable=False,
            server_default=json_array_default,
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "price_schedule_snapshot",
            json_type,
            nullable=False,
            server_default=json_array_default,
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column("sla_terms_snapshot", json_type, nullable=False, server_default=json_array_default),
    )
    op.add_column(
        "contract_versions",
        sa.Column("header_terms_snapshot", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "obligations_snapshot",
            json_type,
            nullable=False,
            server_default=json_array_default,
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column(
            "snapshot_provenance",
            sa.String(length=24),
            nullable=False,
            server_default="BASELINE_CAPTURED",
        ),
    )
    op.add_column(
        "contract_versions",
        sa.Column("record_origin", sa.String(length=16), nullable=False, server_default="MANUAL"),
    )
    op.add_column("contract_versions", sa.Column("source_system_id", sa.Uuid(), nullable=True))
    op.add_column("contract_versions", sa.Column("external_record_id", sa.String(length=160), nullable=True))
    op.add_column("contract_versions", sa.Column("external_version", sa.String(length=64), nullable=True))
    op.add_column(
        "contract_versions",
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "contract_versions",
        sa.Column("source_payload_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column("contract_versions", sa.Column("ingested_event_id", sa.Uuid(), nullable=True))
    op.add_column("contract_versions", sa.Column("created_by_id", sa.Uuid(), nullable=True))

    # ── 4. Extend `contracts` columns & relax nullable fields before backfill ─
    op.add_column("contracts", sa.Column("legal_entity_id", sa.Uuid(), nullable=True))
    op.add_column("contracts", sa.Column("parent_contract_id", sa.Uuid(), nullable=True))
    op.add_column("contracts", sa.Column("current_version_id", sa.Uuid(), nullable=True))
    op.add_column(
        "contracts",
        sa.Column("record_origin", sa.String(length=16), nullable=False, server_default="MANUAL"),
    )
    op.add_column("contracts", sa.Column("source_system_id", sa.Uuid(), nullable=True))
    op.add_column("contracts", sa.Column("external_record_id", sa.String(length=160), nullable=True))
    op.add_column("contracts", sa.Column("external_version", sa.String(length=64), nullable=True))
    op.add_column("contracts", sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("contracts", sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "contracts",
        sa.Column("last_source_payload_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "contracts",
        sa.Column("sync_status", sa.String(length=24), nullable=False, server_default="UNSYNCED"),
    )
    op.add_column(
        "contracts",
        sa.Column("provenance_metadata", json_type, nullable=False, server_default=json_obj_default),
    )
    op.add_column(
        "contracts",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # ── 5. Conservative Baseline Backfill (BEFORE trigger & constraints) ───────
    if is_pg:
        op.execute(
            """
            UPDATE contracts
            SET updated_at = COALESCE(created_at, now())
            """
        )

        # 5a. Create one BASE v1.0 version for any existing contract lacking version rows.
        op.execute(
            """
            INSERT INTO contract_versions (
                id,
                organization_id,
                contract_id,
                sequence_number,
                version_number,
                amendment_code,
                version_kind,
                version_status,
                is_current,
                title,
                status,
                effective_from,
                effective_to,
                commercial_delta,
                clause_summary,
                currency,
                total_contract_value_snapshot,
                payment_terms_snapshot,
                covered_plants_snapshot,
                price_schedule_snapshot,
                sla_terms_snapshot,
                header_terms_snapshot,
                obligations_snapshot,
                snapshot_provenance,
                record_origin,
                executed_at,
                created_at
            )
            SELECT
                (
                    substr(md5(c.id::text || '|v1.0|0007'), 1, 8) || '-' ||
                    substr(md5(c.id::text || '|v1.0|0007'), 9, 4) || '-4' ||
                    substr(md5(c.id::text || '|v1.0|0007'), 14, 3) || '-8' ||
                    substr(md5(c.id::text || '|v1.0|0007'), 18, 3) || '-' ||
                    substr(md5(c.id::text || '|v1.0|0007'), 21, 12)
                )::uuid,
                c.organization_id,
                c.id,
                1,
                'v1.0',
                'BASE',
                'BASE',
                CASE
                    WHEN lower(c.status) IN ('terminated', 'cancelled') THEN 'TERMINATED'
                    WHEN c.effective_date > CURRENT_DATE THEN 'SCHEDULED'
                    ELSE 'EFFECTIVE'
                END,
                CASE
                    WHEN lower(c.status) NOT IN ('terminated', 'cancelled')
                         AND c.effective_date <= CURRENT_DATE
                    THEN TRUE
                    ELSE FALSE
                END,
                'Executed Base Agreement',
                CASE
                    WHEN lower(c.status) IN ('terminated', 'cancelled') THEN c.status
                    ELSE 'Executed Active'
                END,
                c.effective_date,
                c.expiration_date,
                0.0000,
                COALESCE(c.summary, ''),
                c.currency,
                c.total_contract_value,
                c.payment_terms,
                c.covered_plants,
                c.price_schedule,
                c.sla_terms,
                jsonb_build_object(
                    'contractType', c.contract_type,
                    'renewalNoticeDays', c.renewal_notice_days,
                    'autoRenew', c.auto_renew,
                    'capturedByMigration', '0007_contract_versioning'
                ),
                '[]'::jsonb,
                'BASELINE_CAPTURED',
                'MANUAL',
                c.created_at,
                c.created_at
            FROM contracts c
            WHERE NOT EXISTS (
                SELECT 1 FROM contract_versions cv
                WHERE cv.organization_id = c.organization_id
                  AND cv.contract_id = c.id
            )
            """
        )

        # 5b. Assign deterministic sequence_number, version_status, is_current, and truthful
        # snapshot_provenance to pre-existing contract_versions rows (never label multi-version
        # inferred legacy rows as SOURCE_VERIFIED!).
        op.execute(
            """
            WITH ranked AS (
                SELECT
                    cv.id,
                    cv.organization_id,
                    cv.contract_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY cv.organization_id, cv.contract_id
                        ORDER BY cv.effective_from ASC, cv.created_at ASC, cv.id ASC
                    ) AS seq_num,
                    COUNT(*) OVER (
                        PARTITION BY cv.organization_id, cv.contract_id
                    ) AS total_versions
                FROM contract_versions cv
            ),
            active_target AS (
                SELECT DISTINCT ON (cv.organization_id, cv.contract_id)
                    cv.id AS current_id
                FROM contract_versions cv
                JOIN ranked r ON r.id = cv.id
                WHERE lower(cv.status) NOT IN ('superseded', 'terminated', 'cancelled')
                  AND cv.effective_from <= CURRENT_DATE
                ORDER BY cv.organization_id, cv.contract_id, r.seq_num DESC
            )
            UPDATE contract_versions cv
            SET
                sequence_number = r.seq_num,
                version_kind = CASE
                    WHEN upper(cv.amendment_code) = 'BASE' THEN 'BASE'
                    WHEN lower(cv.status) LIKE '%terminat%' THEN 'TERMINATION'
                    WHEN lower(cv.title) LIKE '%renew%' THEN 'RENEWAL'
                    ELSE 'AMENDMENT'
                END,
                version_status = CASE
                    WHEN lower(cv.status) IN ('terminated', 'cancelled') THEN 'TERMINATED'
                    WHEN cv.id = at.current_id THEN 'EFFECTIVE'
                    WHEN cv.effective_from > CURRENT_DATE
                         AND lower(cv.status) NOT IN ('superseded', 'terminated', 'cancelled')
                    THEN 'SCHEDULED'
                    ELSE 'SUPERSEDED'
                END,
                is_current = (at.current_id IS NOT NULL AND cv.id = at.current_id),
                currency = c.currency,
                -- Only capture current contract header terms for single-version baselines or the
                -- active latest version; earlier multi-version rows keep empty arrays + INFERRED_UNVERIFIED
                total_contract_value_snapshot = CASE
                    WHEN r.total_versions = 1 OR cv.id = at.current_id THEN c.total_contract_value
                    ELSE 0.0000
                END,
                payment_terms_snapshot = CASE
                    WHEN r.total_versions = 1 OR cv.id = at.current_id THEN c.payment_terms
                    ELSE 'Net 45'
                END,
                covered_plants_snapshot = CASE
                    WHEN r.total_versions = 1 OR cv.id = at.current_id THEN c.covered_plants
                    ELSE '[]'::jsonb
                END,
                price_schedule_snapshot = CASE
                    WHEN r.total_versions = 1 OR cv.id = at.current_id THEN c.price_schedule
                    ELSE '[]'::jsonb
                END,
                sla_terms_snapshot = CASE
                    WHEN r.total_versions = 1 OR cv.id = at.current_id THEN c.sla_terms
                    ELSE '[]'::jsonb
                END,
                header_terms_snapshot = CASE
                    WHEN r.total_versions = 1 OR cv.id = at.current_id THEN jsonb_build_object(
                        'contractType', c.contract_type,
                        'renewalNoticeDays', c.renewal_notice_days,
                        'autoRenew', c.auto_renew,
                        'capturedByMigration', '0007_contract_versioning'
                    )
                    ELSE jsonb_build_object('capturedByMigration', '0007_contract_versioning', 'historicalTermsUnknown', true)
                END,
                snapshot_provenance = CASE
                    WHEN r.total_versions = 1 THEN 'BASELINE_CAPTURED'
                    WHEN cv.id = at.current_id THEN 'BASELINE_CAPTURED'
                    ELSE 'INFERRED_UNVERIFIED'
                END,
                record_origin = COALESCE(cv.record_origin, 'MANUAL'),
                executed_at = COALESCE(cv.executed_at, cv.created_at)
            FROM ranked r
            JOIN contracts c
              ON c.organization_id = r.organization_id
             AND c.id = r.contract_id
            LEFT JOIN active_target at
              ON at.current_id = r.id
            WHERE cv.id = r.id
            """
        )

        # Normalize any pre-existing invalid date rows only by reporting failure if constraint fails later.
        op.execute(
            """
            UPDATE contracts c
            SET current_version_id = cv.id
            FROM contract_versions cv
            WHERE cv.organization_id = c.organization_id
              AND cv.contract_id = c.id
              AND cv.is_current = TRUE
            """
        )

    # ── 6. Finalize `contract_versions` NOT NULL, FKs, checks, and unique indexes ─
    op.alter_column("contract_versions", "sequence_number", existing_type=sa.Integer(), nullable=False)

    op.create_unique_constraint(
        "uq_contract_versions_seq",
        "contract_versions",
        ["organization_id", "contract_id", "sequence_number"],
    )
    op.create_index(
        "uq_contract_versions_org_ctr_current",
        "contract_versions",
        ["organization_id", "contract_id"],
        unique=True,
        postgresql_where=sa.text("is_current = TRUE"),
    )
    op.create_index(
        "uq_contract_versions_org_src_ext",
        "contract_versions",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )

    op.create_foreign_key(
        "fk_cv_org_supersedes",
        "contract_versions",
        "contract_versions",
        ["organization_id", "supersedes_version_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_cv_org_amendment",
        "contract_versions",
        "contract_amendments",
        ["organization_id", "originating_amendment_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_foreign_key(
        "fk_cv_org_exec_doc",
        "contract_versions",
        "documents",
        ["organization_id", "executed_document_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_cv_org_src_sys",
        "contract_versions",
        "source_systems",
        ["organization_id", "source_system_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_cv_org_ing_evt",
        "contract_versions",
        "ingestion_events",
        ["organization_id", "ingested_event_id"],
        ["organization_id", "id"],
        ondelete="SET NULL (ingested_event_id)" if is_pg else "SET NULL",
    )
    op.create_foreign_key(
        "fk_cv_org_creator",
        "contract_versions",
        "users",
        ["organization_id", "created_by_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )

    op.create_check_constraint("ck_cv_sequence_pos", "contract_versions", "sequence_number >= 1")
    op.create_check_constraint(
        "ck_cv_dates",
        "contract_versions",
        "effective_to IS NULL OR effective_to >= effective_from",
    )
    op.create_check_constraint(
        "ck_cv_version_kind",
        "contract_versions",
        "version_kind IN ('BASE', 'AMENDMENT', 'RENEWAL', 'TERMINATION', 'CORRECTION')",
    )
    op.create_check_constraint(
        "ck_cv_version_status",
        "contract_versions",
        "version_status IN ('SCHEDULED', 'EFFECTIVE', 'SUPERSEDED', 'TERMINATED')",
    )
    op.create_check_constraint(
        "ck_cv_snapshot_provenance",
        "contract_versions",
        "snapshot_provenance IN ('SOURCE_VERIFIED', 'BASELINE_CAPTURED', 'INFERRED_UNVERIFIED')",
    )
    op.create_check_constraint(
        "ck_cv_record_origin",
        "contract_versions",
        "record_origin IN ('MANUAL', 'INTEGRATED', 'SEED')",
    )
    op.create_check_constraint(
        "ck_cv_tcv_nonneg",
        "contract_versions",
        "total_contract_value_snapshot >= 0",
    )
    op.create_check_constraint(
        "ck_cv_currency_iso4217",
        "contract_versions",
        iso_4217_check_sql("currency"),
    )
    op.create_check_constraint(
        "ck_cv_current_must_be_effective",
        "contract_versions",
        "NOT is_current OR version_status = 'EFFECTIVE'",
    )

    # ── 7. Extend `documents` with version/amendment FKs and document provenance ─
    op.add_column("documents", sa.Column("contract_version_id", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("contract_amendment_id", sa.Uuid(), nullable=True))
    op.add_column(
        "documents",
        sa.Column(
            "document_role",
            sa.String(length=32),
            nullable=False,
            server_default="SUPPORTING_EVIDENCE",
        ),
    )
    op.add_column(
        "documents",
        sa.Column(
            "extraction_provenance",
            sa.String(length=32),
            nullable=False,
            server_default="UNEXTRACTED",
        ),
    )
    op.create_foreign_key(
        "fk_documents_org_contract_ver",
        "documents",
        "contract_versions",
        ["organization_id", "contract_version_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_documents_org_contract_amd",
        "documents",
        "contract_amendments",
        ["organization_id", "contract_amendment_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_documents_role",
        "documents",
        "document_role IN ('EXECUTED_CONTRACT', 'EXECUTED_AMENDMENT', 'PROPOSED_AMENDMENT', "
        "'COMMERCIAL_SCHEDULE', 'SIGNATURE_CERTIFICATE', 'SUPPORTING_EVIDENCE')",
    )
    op.create_check_constraint(
        "ck_documents_extraction_provenance",
        "documents",
        "extraction_provenance IN ('UNEXTRACTED', 'AI_EXTRACTED_UNVERIFIED', 'HUMAN_VERIFIED', 'SOURCE_STRUCTURED')",
    )

    # ── 8. Extend `assurance_runs` with nullable `contract_version_id` ────────
    op.add_column("assurance_runs", sa.Column("contract_version_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_assurance_runs_org_contract_version",
        "assurance_runs",
        "contract_versions",
        ["organization_id", "contract_version_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_assurance_runs_org_ctr_ver",
        "assurance_runs",
        ["organization_id", "contract_version_id"],
    )

    # ── 9. Finalize `contracts` FKs, checks, indexes & current_version deferrable FK ─
    op.create_foreign_key(
        "fk_contracts_org_legal_entity",
        "contracts",
        "legal_entities",
        ["organization_id", "legal_entity_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_contracts_org_parent",
        "contracts",
        "contracts",
        ["organization_id", "parent_contract_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_contracts_org_src_sys",
        "contracts",
        "source_systems",
        ["organization_id", "source_system_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_contracts_org_current_ver",
        "contracts",
        "contract_versions",
        ["organization_id", "id", "current_version_id"],
        ["organization_id", "contract_id", "id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_check_constraint(
        "ck_contracts_record_origin",
        "contracts",
        "record_origin IN ('MANUAL', 'INTEGRATED', 'SEED')",
    )
    op.create_check_constraint(
        "ck_contracts_sync_status",
        "contracts",
        "sync_status IN ('UNSYNCED', 'SYNCED', 'STALE_IGNORED', 'PENDING_REVIEW', 'CONFLICT', 'ERROR')",
    )
    op.create_index(
        "uq_contracts_org_src_ext_rec",
        "contracts",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )
    op.create_index(
        "ix_contracts_org_parent",
        "contracts",
        ["organization_id", "parent_contract_id"],
        postgresql_where=sa.text("parent_contract_id IS NOT NULL"),
    )

    # ── 10. Harden `fk_contract_versions_org_contract` CASCADE -> RESTRICT ────
    op.drop_constraint("fk_contract_versions_org_contract", "contract_versions", type_="foreignkey")
    op.create_foreign_key(
        "fk_contract_versions_org_contract",
        "contract_versions",
        "contracts",
        ["organization_id", "contract_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )

    # ── 11. PostgreSQL RLS & Immutable Version Trigger (post-backfill) ───────
    if is_pg:
        op.execute("ALTER TABLE contract_amendments ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE contract_amendments FORCE ROW LEVEL SECURITY;")
        op.execute(
            """
            CREATE POLICY tenant_isolation_contract_amendments ON contract_amendments
            USING (
                current_setting('app.rls_bypass', true) = 'on'
                OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
            WITH CHECK (
                current_setting('app.rls_bypass', true) = 'on'
                OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            );
            """
        )

        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_contract_version_mutation()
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

                -- 2. Executed document reference cannot be replaced or removed once set
                IF exec_doc_changed AND OLD.executed_document_id IS NOT NULL THEN
                    RAISE EXCEPTION 'executed_document_id on contract_versions cannot be replaced or removed'
                        USING ERRCODE = '55000';
                END IF;

                -- 3. Closed effective_to cannot be reopened or altered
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

                -- 4. Validate controlled state transitions & is_current synchronization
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
        op.execute(
            """
            CREATE TRIGGER trg_contract_versions_immutable
            BEFORE UPDATE OR DELETE ON contract_versions
            FOR EACH ROW EXECUTE FUNCTION prevent_contract_version_mutation();
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("SELECT set_config('app.rls_bypass', 'on', true)")
        op.execute("DROP TRIGGER IF EXISTS trg_contract_versions_immutable ON contract_versions;")
        op.execute("DROP FUNCTION IF EXISTS prevent_contract_version_mutation();")
        op.execute("DROP POLICY IF EXISTS tenant_isolation_contract_amendments ON contract_amendments;")

    # Restore contract_versions -> contracts FK CASCADE (0001 parity)
    op.drop_constraint("fk_contract_versions_org_contract", "contract_versions", type_="foreignkey")
    op.create_foreign_key(
        "fk_contract_versions_org_contract",
        "contract_versions",
        "contracts",
        ["organization_id", "contract_id"],
        ["organization_id", "id"],
        ondelete="CASCADE",
    )

    # Drop contracts extensions & restore non-null defaults safely
    op.drop_index("ix_contracts_org_parent", table_name="contracts")
    op.drop_index("uq_contracts_org_src_ext_rec", table_name="contracts")
    op.drop_constraint("ck_contracts_sync_status", "contracts", type_="check")
    op.drop_constraint("ck_contracts_record_origin", "contracts", type_="check")
    op.drop_constraint("fk_contracts_org_current_ver", "contracts", type_="foreignkey")
    op.drop_constraint("fk_contracts_org_src_sys", "contracts", type_="foreignkey")
    op.drop_constraint("fk_contracts_org_parent", "contracts", type_="foreignkey")
    op.drop_constraint("fk_contracts_org_legal_entity", "contracts", type_="foreignkey")

    if is_pg:
        op.execute(
            """
            UPDATE contracts
            SET expiration_date = COALESCE(expiration_date, effective_date + INTERVAL '365 days'),
                contract_owner = COALESCE(contract_owner, ''),
                legal_reviewer = COALESCE(legal_reviewer, '')
            """
        )
    op.alter_column("contracts", "legal_reviewer", existing_type=sa.String(length=200), nullable=False)
    op.alter_column("contracts", "contract_owner", existing_type=sa.String(length=200), nullable=False)
    op.alter_column("contracts", "expiration_date", existing_type=sa.Date(), nullable=False)

    for col_name in [
        "updated_at",
        "provenance_metadata",
        "sync_status",
        "last_source_payload_sha256",
        "last_synced_at",
        "source_updated_at",
        "external_version",
        "external_record_id",
        "source_system_id",
        "record_origin",
        "current_version_id",
        "parent_contract_id",
        "legal_entity_id",
    ]:
        op.drop_column("contracts", col_name)

    # Drop assurance_runs extension
    op.drop_index("ix_assurance_runs_org_ctr_ver", table_name="assurance_runs")
    op.drop_constraint("fk_assurance_runs_org_contract_version", "assurance_runs", type_="foreignkey")
    op.drop_column("assurance_runs", "contract_version_id")

    # Drop documents extensions
    op.drop_constraint("ck_documents_extraction_provenance", "documents", type_="check")
    op.drop_constraint("ck_documents_role", "documents", type_="check")
    op.drop_constraint("fk_documents_org_contract_amd", "documents", type_="foreignkey")
    op.drop_constraint("fk_documents_org_contract_ver", "documents", type_="foreignkey")
    for col_name in [
        "extraction_provenance",
        "document_role",
        "contract_amendment_id",
        "contract_version_id",
    ]:
        op.drop_column("documents", col_name)

    # Release mutual FK before dropping contract_amendments
    op.drop_constraint("fk_cv_org_amendment", "contract_versions", type_="foreignkey")

    op.drop_index("ix_contract_amendments_org_ctr_state", table_name="contract_amendments")
    op.drop_index("uq_contract_amendments_org_src_ext", table_name="contract_amendments")
    op.drop_index("ix_contract_amendments_organization_id", table_name="contract_amendments")
    op.drop_table("contract_amendments")

    # Drop remaining contract_versions constraints, indexes, and columns
    for chk_name in [
        "ck_cv_current_must_be_effective",
        "ck_cv_currency_iso4217",
        "ck_cv_tcv_nonneg",
        "ck_cv_record_origin",
        "ck_cv_snapshot_provenance",
        "ck_cv_version_status",
        "ck_cv_version_kind",
        "ck_cv_dates",
        "ck_cv_sequence_pos",
    ]:
        op.drop_constraint(chk_name, "contract_versions", type_="check")

    for fk_name in [
        "fk_cv_org_creator",
        "fk_cv_org_ing_evt",
        "fk_cv_org_src_sys",
        "fk_cv_org_exec_doc",
        "fk_cv_org_supersedes",
    ]:
        op.drop_constraint(fk_name, "contract_versions", type_="foreignkey")

    op.drop_index("uq_contract_versions_org_src_ext", table_name="contract_versions")
    op.drop_index("uq_contract_versions_org_ctr_current", table_name="contract_versions")
    op.drop_constraint("uq_contract_versions_seq", "contract_versions", type_="unique")
    op.drop_constraint("uq_contract_versions_org_ctr_id", "contract_versions", type_="unique")

    for col_name in [
        "created_by_id",
        "ingested_event_id",
        "source_payload_sha256",
        "source_updated_at",
        "external_version",
        "external_record_id",
        "source_system_id",
        "record_origin",
        "snapshot_provenance",
        "obligations_snapshot",
        "header_terms_snapshot",
        "sla_terms_snapshot",
        "price_schedule_snapshot",
        "covered_plants_snapshot",
        "payment_terms_snapshot",
        "total_contract_value_snapshot",
        "currency",
        "modified_clauses",
        "executed_at",
        "legal_approver",
        "executed_document_sha256",
        "executed_document_id",
        "originating_amendment_id",
        "supersedes_version_id",
        "is_current",
        "version_status",
        "version_kind",
        "sequence_number",
    ]:
        op.drop_column("contract_versions", col_name)
