"""Migration 0013: Cross-Source Correlation PostgreSQL Persistence.

Adds 3 strictly tenant-scoped, RLS-enforced tables to replace process-local
`InMemoryCorrelationRepository` (`GAP-02`) while preserving existing `0001-0012`
tables (including `correlation_links`) completely untouched:
  1. `cross_source_correlations` (GOVERNED_BUSINESS_ENTITY: SELECT, INSERT, UPDATE)
  2. `cross_source_correlation_history` (IMMUTABLE_APPEND_ONLY: SELECT, INSERT + trigger)
  3. `cross_source_correlation_audit` (IMMUTABLE_APPEND_ONLY: SELECT, INSERT + trigger)

Revision ID: 0013_cross_source_correlation_persistence
Revises: 0012_ingestion_orchestration
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_correlation_persistence"
down_revision = "0012_ingestion_orchestration"
branch_labels = None
depends_on = None


_RELATIONSHIP_TYPES = (
    "'SUPPLIER_CONTRACT','CONTRACT_AMENDMENT','CONTRACT_VERSION','CONTRACT_PURCHASE_ORDER',"
    "'OBLIGATION_PO_LINE','PURCHASE_ORDER_GOODS_RECEIPT','PURCHASE_ORDER_INVOICE',"
    "'PO_LINE_INVOICE_LINE','GOODS_RECEIPT_INVOICE','GRN_LINE_INVOICE_LINE',"
    "'INVOICE_CREDIT_NOTE','INVOICE_DEBIT_NOTE','INVOICE_PAYMENT',"
    "'GOODS_RECEIPT_QUALITY_INSPECTION','QUALITY_INSPECTION_DEFECT','DEFECT_NCR','NCR_CAPA',"
    "'QUALITY_CERTIFICATE_SUPPLIER','QUALITY_CERTIFICATE_CONTRACT_OR_PO',"
    "'SUPPLIER_EMAIL_THREAD','EMAIL_THREAD_MESSAGE','EMAIL_MESSAGE_CONTRACT',"
    "'EMAIL_MESSAGE_PO','EMAIL_MESSAGE_INVOICE','EMAIL_ATTACHMENT_SUPPORTING_DOC',"
    "'EMAIL_ATTACHMENT_BUSINESS_RECORD'"
)

_CORRELATION_STATES = "'VERIFIED','AI_PROPOSED','PENDING_REVIEW','AMBIGUOUS','REJECTED','REVOKED'"
_CHANGE_STATUSES = "'NEW','UNCHANGED_DUPLICATE','VERSION_UPDATED'"
_AUDIT_OUTCOMES = "'SUCCESS','DENIED','CONFLICT'"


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
    # 1. cross_source_correlations
    op.create_table(
        "cross_source_correlations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("relationship_type", sa.String(64), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("change_status", sa.String(24), nullable=False, server_default="NEW"),
        sa.Column("source_system", sa.String(64), nullable=False),
        sa.Column("source_system_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("source_entity_type", sa.String(64), nullable=False),
        sa.Column("source_canonical_id", sa.String(160), nullable=False),
        sa.Column("source_record_id", sa.String(160), nullable=False),
        sa.Column("source_version_fingerprint", sa.String(128), nullable=False),
        sa.Column("target_system", sa.String(64), nullable=False),
        sa.Column("target_system_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("target_entity_type", sa.String(64), nullable=False),
        sa.Column("target_canonical_id", sa.String(160), nullable=False),
        sa.Column("target_record_id", sa.String(160), nullable=False),
        sa.Column("target_version_fingerprint", sa.String(128), nullable=False),
        sa.Column("canonical_correlation_link_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("rule_id", sa.String(80), nullable=False),
        sa.Column("rule_version", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("score_breakdown_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "matching_evidence_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "conflicting_evidence_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("validation_result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("proposed_by_actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reviewed_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reviewed_by_name", sa.String(200), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_reason", sa.Text(), nullable=True),
        sa.Column("version_stamp", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_cs_corr_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "relationship_type",
            "source_entity_type",
            "source_canonical_id",
            "target_entity_type",
            "target_canonical_id",
            name="uq_cs_corr_org_edge",
        ),
        sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_cs_corr_org_idemp"),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_cs_corr_org_src_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "target_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_cs_corr_org_tgt_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "proposed_by_actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_org_proposer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_org_reviewer",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"relationship_type IN ({_RELATIONSHIP_TYPES})", name="ck_cs_corr_rel_type"),
        sa.CheckConstraint(f"state IN ({_CORRELATION_STATES})", name="ck_cs_corr_state"),
        sa.CheckConstraint(f"change_status IN ({_CHANGE_STATUSES})", name="ck_cs_corr_change_status"),
        sa.CheckConstraint("confidence_score >= 0 AND confidence_score <= 1", name="ck_cs_corr_conf_bounds"),
        sa.CheckConstraint("version_stamp >= 1", name="ck_cs_corr_ver_pos"),
        sa.CheckConstraint(
            "NOT (source_entity_type = target_entity_type AND source_canonical_id = target_canonical_id)",
            name="ck_cs_corr_no_self_edge",
        ),
        # Mandatory Task 18B SoD correction: VERIFIED with known proposer requires distinct non-NULL reviewer
        sa.CheckConstraint(
            "state <> 'VERIFIED' OR proposed_by_actor_id IS NULL "
            "OR (reviewed_by_id IS NOT NULL AND proposed_by_actor_id <> reviewed_by_id)",
            name="ck_cs_corr_sod_no_self_verify",
        ),
    )
    op.create_index("ix_cs_corr_org_state", "cross_source_correlations", ["organization_id", "state", "updated_at"])
    op.create_index(
        "ix_cs_corr_org_src",
        "cross_source_correlations",
        ["organization_id", "source_entity_type", "source_canonical_id"],
    )
    op.create_index(
        "ix_cs_corr_org_tgt",
        "cross_source_correlations",
        ["organization_id", "target_entity_type", "target_canonical_id"],
    )
    op.create_index(
        "ix_cs_corr_org_pending",
        "cross_source_correlations",
        ["organization_id", "updated_at"],
        postgresql_where=sa.text("state IN ('AI_PROPOSED','PENDING_REVIEW','AMBIGUOUS')"),
    )
    _enable_tenant_rls("cross_source_correlations")

    # 2. cross_source_correlation_history (strictly append-only)
    op.create_table(
        "cross_source_correlation_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("correlation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("previous_state", sa.String(24), nullable=True),
        sa.Column("new_state", sa.String(24), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_name", sa.String(200), nullable=False),
        sa.Column("actor_role", sa.String(64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("audit_reference", sa.String(64), nullable=False),
        sa.Column("idempotency_key_snapshot", sa.String(64), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_cs_corr_hist_org_id"),
        sa.UniqueConstraint("organization_id", "correlation_id", "sequence_no", name="uq_cs_corr_hist_org_corr_seq"),
        sa.ForeignKeyConstraint(
            ["organization_id", "correlation_id"],
            ["cross_source_correlations.organization_id", "cross_source_correlations.id"],
            name="fk_cs_corr_hist_org_corr",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_hist_org_actor",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            f"previous_state IS NULL OR previous_state IN ({_CORRELATION_STATES})",
            name="ck_cs_corr_hist_prev_state",
        ),
        sa.CheckConstraint(f"new_state IN ({_CORRELATION_STATES})", name="ck_cs_corr_hist_new_state"),
        sa.CheckConstraint("sequence_no >= 1", name="ck_cs_corr_hist_seq_pos"),
    )
    op.create_index(
        "ix_cs_corr_hist_org_corr",
        "cross_source_correlation_history",
        ["organization_id", "correlation_id", "sequence_no"],
    )
    _enable_tenant_rls("cross_source_correlation_history")

    # 3. cross_source_correlation_audit (strictly append-only)
    op.create_table(
        "cross_source_correlation_audit",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("correlation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_name", sa.String(200), nullable=False),
        sa.Column("actor_role", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False, server_default="SUCCESS"),
        sa.Column("details", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_cs_corr_audit_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "correlation_id"],
            ["cross_source_correlations.organization_id", "cross_source_correlations.id"],
            name="fk_cs_corr_audit_org_corr",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_cs_corr_audit_org_actor",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"outcome IN ({_AUDIT_OUTCOMES})", name="ck_cs_corr_audit_outcome"),
    )
    op.create_index(
        "ix_cs_corr_audit_org_corr",
        "cross_source_correlation_audit",
        ["organization_id", "correlation_id", "created_at"],
    )
    _enable_tenant_rls("cross_source_correlation_audit")

    # 4. Scoped append-only trigger function & triggers for history and audit
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_corr_append_only_mutation()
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
        CREATE TRIGGER trg_cs_corr_history_immutable
        BEFORE UPDATE OR DELETE ON public.cross_source_correlation_history
        FOR EACH ROW EXECUTE FUNCTION public.prevent_corr_append_only_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_cs_corr_audit_immutable
        BEFORE UPDATE OR DELETE ON public.cross_source_correlation_audit
        FOR EACH ROW EXECUTE FUNCTION public.prevent_corr_append_only_mutation();
        """
    )

    # 5. Explicit least-privilege grants for `scc_app`
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app') THEN
                REVOKE ALL ON public.cross_source_correlations FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.cross_source_correlations TO scc_app;

                REVOKE ALL ON public.cross_source_correlation_history FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT ON public.cross_source_correlation_history TO scc_app;

                REVOKE ALL ON public.cross_source_correlation_audit FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT ON public.cross_source_correlation_audit TO scc_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    """Cleanly remove ONLY objects created by Migration 0013 in reverse dependency order."""
    op.execute("DROP TRIGGER IF EXISTS trg_cs_corr_audit_immutable ON public.cross_source_correlation_audit")
    op.execute("DROP TRIGGER IF EXISTS trg_cs_corr_history_immutable ON public.cross_source_correlation_history")
    op.execute("DROP FUNCTION IF EXISTS public.prevent_corr_append_only_mutation()")
    op.drop_table("cross_source_correlation_audit")
    op.drop_table("cross_source_correlation_history")
    op.drop_table("cross_source_correlations")
