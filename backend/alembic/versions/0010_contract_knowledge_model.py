"""Migration 0010: Contract Knowledge Model, Obligation Lifecycle & Security Hardening.

STATUS: READY FOR APPROVAL — NOT APPLIED TO DEVELOPMENT OR SHARED TEST DATABASES.
Verified via disposable PostgreSQL upgrade -> downgrade -> re-upgrade cycle in
`tests/test_contract_knowledge_pg_p1t13b.py`.

Revision ID: 0010_contract_knowledge_model
Revises: 0009_document_extraction_history
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0010_contract_knowledge_model"
down_revision = "0009_document_extraction_history"
branch_labels = None
depends_on = None


_OBLIGATION_STATES = (
    "'DETECTED','EXTRACTED','PENDING_REVIEW','APPROVED','ACTIVE','SUSPENDED',"
    "'FULFILLED','BREACHED','EXPIRED','SUPERSEDED','REJECTED','WITHDRAWN'"
)
_AUTHORITY_STATUSES = (
    "'AUTHORITATIVE','PENDING_EXECUTION','PENDING_EFFECTIVE_DATE','PENDING_REVIEW',"
    "'CONFLICTED','SUPERSEDED','EXPIRED','UNVERIFIED'"
)
_CLAUSE_CATEGORIES = (
    "'PAYMENT_TERMS','DELIVERY_SCHEDULE','LEAD_TIME','MIN_ORDER_QUANTITY','MAX_ORDER_QUANTITY',"
    "'PRICING_ADJUSTMENT','QUALITY_ACCEPTANCE','REJECTION_THRESHOLD','WARRANTY',"
    "'SERVICE_LEVEL_AGREEMENT','PENALTY_LIQUIDATED_DAMAGES','CERTIFICATION','RENEWAL','TERMINATION'"
)


def _enable_tenant_rls(table_name: str) -> None:
    op.execute(f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE public."{table_name}" FORCE ROW LEVEL SECURITY')
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_{table_name} ON public."{table_name}"
        USING (
            current_setting('app.rls_bypass', true) = 'on'
            OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        WITH CHECK (
            current_setting('app.rls_bypass', true) = 'on'
            OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
        )
        """
    )


def upgrade() -> None:
    # 1. Extend existing `obligations` safely (additive, preserving all Milestone 1 & Task 8B rows)
    op.add_column("obligations", sa.Column("lifecycle_state", sa.String(32), nullable=False, server_default="PENDING_REVIEW"))
    op.add_column("obligations", sa.Column("authority_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"))
    op.add_column("obligations", sa.Column("review_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"))
    op.add_column("obligations", sa.Column("origin_type", sa.String(32), nullable=False, server_default="AI_EXTRACTED"))
    op.add_column("obligations", sa.Column("responsible_party", sa.String(160), nullable=False, server_default=""))
    op.add_column("obligations", sa.Column("beneficiary", sa.String(160), nullable=False, server_default=""))
    op.add_column("obligations", sa.Column("expected_action", sa.Text(), nullable=False, server_default=""))
    op.add_column("obligations", sa.Column("description", sa.Text(), nullable=False, server_default=""))
    op.add_column("obligations", sa.Column("expected_quantity", sa.Numeric(18, 4), nullable=True))
    op.add_column("obligations", sa.Column("expected_value", sa.Numeric(18, 4), nullable=True))
    op.add_column("obligations", sa.Column("currency", sa.String(8), nullable=True))
    op.add_column("obligations", sa.Column("unit_of_measurement", sa.String(40), nullable=True))
    op.add_column("obligations", sa.Column("start_date", sa.Date(), nullable=True))
    op.add_column("obligations", sa.Column("due_date", sa.Date(), nullable=True))
    op.add_column("obligations", sa.Column("expiry_date", sa.Date(), nullable=True))
    op.add_column("obligations", sa.Column("severity", sa.String(16), nullable=False, server_default="MEDIUM"))
    op.add_column("obligations", sa.Column("is_mandatory", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")))
    op.add_column("obligations", sa.Column("source_document_ref", sa.String(160), nullable=True))
    op.add_column("obligations", sa.Column("extraction_run_id", sa.String(160), nullable=True))
    op.add_column("obligations", sa.Column("extraction_candidate_id", sa.String(160), nullable=True))
    op.add_column("obligations", sa.Column("proposed_by_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("obligations", sa.Column("superseded_by_obligation_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("obligations", sa.Column("supersedes_obligation_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("obligations", sa.Column("provenance_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("obligations", sa.Column("correction_history_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("obligations", sa.Column("approval_rationale", sa.Text(), nullable=True))
    op.add_column("obligations", sa.Column("version_stamp", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("obligations", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")))

    # Backfill existing VERIFIED_ACTIVE rows to ACTIVE + AUTHORITATIVE
    op.execute(
        """
        UPDATE public.obligations
        SET lifecycle_state = 'ACTIVE',
            authority_status = 'AUTHORITATIVE',
            review_status = 'APPROVED'
        WHERE activation_state = 'VERIFIED_ACTIVE'
        """
    )

    op.create_check_constraint(
        "ck_obligations_lifecycle_state",
        "obligations",
        f"lifecycle_state IN ({_OBLIGATION_STATES})",
    )
    op.create_check_constraint(
        "ck_obligations_authority_status",
        "obligations",
        f"authority_status IN ({_AUTHORITY_STATUSES})",
    )
    op.create_check_constraint(
        "ck_obligations_sod_proposer_verifier",
        "obligations",
        "verified_by_id IS NULL OR proposed_by_id IS NULL OR verified_by_id <> proposed_by_id",
    )
    op.create_foreign_key(
        "fk_obligations_org_proposer",
        "obligations",
        "users",
        ["organization_id", "proposed_by_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_obligations_org_superseded_by",
        "obligations",
        "obligations",
        ["organization_id", "superseded_by_obligation_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "uq_obligations_org_extraction_candidate",
        "obligations",
        ["organization_id", "extraction_candidate_id"],
        unique=True,
        postgresql_where=sa.text("extraction_candidate_id IS NOT NULL"),
    )
    op.create_index(
        "ix_obligations_org_contract_state",
        "obligations",
        ["organization_id", "contract_id", "lifecycle_state"],
    )

    # 2. New table: contract_clauses
    op.create_table(
        "contract_clauses",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("contract_version_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("clause_ref", sa.String(80), nullable=False),
        sa.Column("clause_category", sa.String(64), nullable=False),
        sa.Column("original_clause_text", sa.Text(), nullable=False),
        sa.Column("normalized_terms_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("is_ambiguous", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("ambiguity_note", sa.Text(), nullable=True),
        sa.Column("source_location_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("extraction_run_id", sa.String(160), nullable=True),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("authority_status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("reviewed_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_contract_clauses_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_contract_clauses_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_contract_clauses_org_version",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"clause_category IN ({_CLAUSE_CATEGORIES})", name="ck_contract_clauses_category"),
        sa.CheckConstraint(f"authority_status IN ({_AUTHORITY_STATUSES})", name="ck_contract_clauses_authority"),
    )
    op.create_index("ix_contract_clauses_org_ctr", "contract_clauses", ["organization_id", "contract_id"])
    _enable_tenant_rls("contract_clauses")

    # 3. New append-only table: obligation_state_transitions
    op.create_table(
        "obligation_state_transitions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("obligation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("previous_state", sa.String(32), nullable=False),
        sa.Column("new_state", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_role", sa.String(80), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("comments", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_references_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_obl_transitions_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_obl_transitions_org_obl",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"previous_state IN ({_OBLIGATION_STATES})", name="ck_obl_trans_prev_state"),
        sa.CheckConstraint(f"new_state IN ({_OBLIGATION_STATES})", name="ck_obl_trans_new_state"),
    )
    op.create_index("ix_obl_transitions_org_obl", "obligation_state_transitions", ["organization_id", "obligation_id", "created_at"])
    _enable_tenant_rls("obligation_state_transitions")

    # 4. New append-only table: contract_authority_resolutions
    op.create_table(
        "contract_authority_resolutions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("overall_authority_status", sa.String(32), nullable=False),
        sa.Column("authoritative_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("applied_amendment_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("effective_terms_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("assessments_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("reasoning_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("evidence_references_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ctr_auth_res_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ctr_auth_res_org_ctr",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"overall_authority_status IN ({_AUTHORITY_STATUSES})", name="ck_ctr_auth_res_status"),
    )
    op.create_index("ix_ctr_auth_res_org_ctr", "contract_authority_resolutions", ["organization_id", "contract_id", "resolved_at"])
    _enable_tenant_rls("contract_authority_resolutions")

    # 5. New table: contract_conflicts
    op.create_table(
        "contract_conflicts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conflict_type", sa.String(40), nullable=False),
        sa.Column("affected_clause_or_term", sa.String(160), nullable=False),
        sa.Column("conflicting_entity_ids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("detected_by", sa.String(120), nullable=False, server_default="SYSTEM_AUTHORITY_ENGINE"),
        sa.Column("winning_entity_id", sa.String(120), nullable=True),
        sa.Column("resolution_rationale", sa.Text(), nullable=True),
        sa.Column("resolved_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_references_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ctr_conflicts_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ctr_conflicts_org_ctr",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("status IN ('OPEN','UNDER_REVIEW','RESOLVED','DISMISSED')", name="ck_ctr_conflicts_status"),
    )
    op.create_index("ix_ctr_conflicts_org_ctr", "contract_conflicts", ["organization_id", "contract_id", "status"])
    _enable_tenant_rls("contract_conflicts")

    # 6. Scoped append-only immutability triggers (isolated to Contract Knowledge tables)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_ck_append_only_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is strictly append-only; % operations are prohibited.', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_obligation_transitions_immutable
        BEFORE UPDATE OR DELETE ON public.obligation_state_transitions
        FOR EACH ROW EXECUTE FUNCTION public.prevent_ck_append_only_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_authority_resolutions_immutable
        BEFORE UPDATE OR DELETE ON public.contract_authority_resolutions
        FOR EACH ROW EXECUTE FUNCTION public.prevent_ck_append_only_mutation();
        """
    )

    # 7. Least-privilege grants hardening for `scc_app`
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app') THEN
                REVOKE ALL ON public.contract_clauses FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.contract_clauses TO scc_app;

                REVOKE ALL ON public.contract_conflicts FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.contract_conflicts TO scc_app;

                REVOKE ALL ON public.obligation_state_transitions FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT ON public.obligation_state_transitions TO scc_app;

                REVOKE ALL ON public.contract_authority_resolutions FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT ON public.contract_authority_resolutions TO scc_app;

                -- Harden existing governed tables: remove unnecessary DELETE/UPDATE privileges
                REVOKE DELETE ON public.contracts, public.contract_amendments, public.obligations, public.document_obligation_candidates FROM PUBLIC, scc_app;
                REVOKE UPDATE, DELETE ON public.audit_logs FROM PUBLIC, scc_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    """Remove ONLY objects created by Migration 0010.

    Note: Previously revoked `DELETE`/`UPDATE` privileges on `contracts`,
    `contract_amendments`, `obligations`, `document_obligation_candidates`, and
    `audit_logs` are intentionally NOT re-granted during downgrade to preserve
    defense-in-depth least-privilege posture.
    """
    op.execute("DROP TRIGGER IF EXISTS trg_authority_resolutions_immutable ON public.contract_authority_resolutions")
    op.execute("DROP TRIGGER IF EXISTS trg_obligation_transitions_immutable ON public.obligation_state_transitions")
    op.execute("DROP FUNCTION IF EXISTS public.prevent_ck_append_only_mutation()")

    op.drop_table("contract_conflicts")
    op.drop_table("contract_authority_resolutions")
    op.drop_table("obligation_state_transitions")
    op.drop_table("contract_clauses")

    op.drop_index("ix_obligations_org_contract_state", table_name="obligations")
    op.drop_index("uq_obligations_org_extraction_candidate", table_name="obligations")
    op.drop_constraint("fk_obligations_org_superseded_by", "obligations", type_="foreignkey")
    op.drop_constraint("fk_obligations_org_proposer", "obligations", type_="foreignkey")
    op.drop_constraint("ck_obligations_sod_proposer_verifier", "obligations", type_="check")
    op.drop_constraint("ck_obligations_authority_status", "obligations", type_="check")
    op.drop_constraint("ck_obligations_lifecycle_state", "obligations", type_="check")

    for col in (
        "updated_at",
        "version_stamp",
        "approval_rationale",
        "correction_history_json",
        "provenance_json",
        "supersedes_obligation_id",
        "superseded_by_obligation_id",
        "proposed_by_id",
        "extraction_candidate_id",
        "extraction_run_id",
        "source_document_ref",
        "is_mandatory",
        "severity",
        "expiry_date",
        "due_date",
        "start_date",
        "unit_of_measurement",
        "currency",
        "expected_value",
        "expected_quantity",
        "description",
        "expected_action",
        "beneficiary",
        "responsible_party",
        "origin_type",
        "review_status",
        "authority_status",
        "lifecycle_state",
    ):
        op.drop_column("obligations", col)
