"""Migration 0012: Durable Ingestion Orchestration Persistence.

Implements the 5 durable ingestion orchestration tables while reusing existing
`source_systems` and `source_sync_checkpoints` tables:
  1. `ingestion_jobs` (GOVERNED_BUSINESS_ENTITY: SELECT, INSERT, UPDATE)
  2. `ingestion_job_attempts` (GOVERNED_BUSINESS_ENTITY: SELECT, INSERT, UPDATE)
  3. `ingestion_idempotency_receipts` (GOVERNED_BUSINESS_ENTITY: SELECT, INSERT, UPDATE)
  4. `ingestion_dead_letters` (GOVERNED_BUSINESS_ENTITY: SELECT, INSERT, UPDATE)
  5. `source_retrieval_audit` (IMMUTABLE_APPEND_ONLY: SELECT, INSERT + trigger)

Revision ID: 0012_ingestion_orchestration
Revises: 0011_scc_app_privilege_parity
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_ingestion_orchestration"
down_revision = "0011_scc_app_privilege_parity"
branch_labels = None
depends_on = None


_JOB_STATES = (
    "'CREATED','QUEUED','RUNNING','RETRIEVING','VALIDATING','NORMALIZING',"
    "'PERSISTING','COMPLETED','COMPLETED_WITH_WARNINGS','FAILED','RETRY_PENDING','CANCELLED'"
)
_JOB_MODES = "'INCREMENTAL_SYNC','MANUAL_SYNC','BACKFILL','WEBHOOK_EVENT'"
_ATTEMPT_OUTCOMES = (
    "'RUNNING','SUCCEEDED','SUCCEEDED_WITH_WARNINGS','FAILED',"
    "'RETRY_SCHEDULED','CANCELLED','ABANDONED_LEASE_EXPIRED'"
)
_RECEIPT_STATUSES = "'APPLIED','SUPERSEDED_VERSION','OUT_OF_ORDER_IGNORED'"
_DLQ_STATES = "'OPEN','REPLAYED','RESOLVED','DISMISSED'"
_AUDIT_OUTCOMES = "'SUCCESS','WARNING','FAILED','QUARANTINED','CANCELLED'"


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
    # 1. ingestion_jobs
    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("connector_code", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(32), nullable=False, server_default="MANUAL_SYNC"),
        sa.Column("state", sa.String(32), nullable=False, server_default="CREATED"),
        sa.Column("pipeline_version", sa.String(32), nullable=False, server_default="1.0.0"),
        sa.Column("trace_id", sa.String(120), nullable=True),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_by_name", sa.String(200), nullable=False, server_default="System"),
        sa.Column("claimed_by_worker_id", sa.String(120), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_requested", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("cancellation_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cursor_token", sa.String(512), nullable=True),
        sa.Column("records_retrieved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_normalized", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_duplicate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_out_of_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("documents_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("validation_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quarantined_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correlations_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error_code", sa.String(64), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ingestion_jobs_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ing_jobs_org_src_sys",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"state IN ({_JOB_STATES})", name="ck_ing_jobs_state"),
        sa.CheckConstraint(f"mode IN ({_JOB_MODES})", name="ck_ing_jobs_mode"),
        sa.CheckConstraint("attempt_count >= 0 AND max_retries >= 0", name="ck_ing_jobs_retry_nonneg"),
    )
    op.create_index("ix_ing_jobs_org_state", "ingestion_jobs", ["organization_id", "state", "created_at"])
    op.create_index(
        "ix_ing_jobs_claimable",
        "ingestion_jobs",
        ["state", "lease_expires_at", "next_retry_at", "created_at"],
        postgresql_where=sa.text("state IN ('QUEUED','RETRY_PENDING','RUNNING','RETRIEVING','VALIDATING','NORMALIZING','PERSISTING')"),
    )
    _enable_tenant_rls("ingestion_jobs")

    # 2. ingestion_job_attempts
    op.create_table(
        "ingestion_job_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(120), nullable=False),
        sa.Column("lease_acquired_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(32), nullable=False, server_default="RUNNING"),
        sa.Column("retry_classification", sa.String(40), nullable=True),
        sa.Column("reclaimed_from_worker_id", sa.String(120), nullable=True),
        sa.Column("cursor_before", sa.String(512), nullable=True),
        sa.Column("cursor_after", sa.String(512), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.UniqueConstraint("organization_id", "id", name="uq_ing_attempts_org_id"),
        sa.UniqueConstraint("organization_id", "job_id", "attempt_number", name="uq_ing_attempts_org_job_num"),
        sa.ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["ingestion_jobs.organization_id", "ingestion_jobs.id"],
            name="fk_ing_attempts_org_job",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"outcome IN ({_ATTEMPT_OUTCOMES})", name="ck_ing_attempts_outcome"),
        sa.CheckConstraint("attempt_number >= 1", name="ck_ing_attempts_num_pos"),
    )
    op.create_index("ix_ing_attempts_org_job", "ingestion_job_attempts", ["organization_id", "job_id", "attempt_number"])
    _enable_tenant_rls("ingestion_job_attempts")

    # 3. ingestion_idempotency_receipts
    op.create_table(
        "ingestion_idempotency_receipts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("source_system", sa.String(64), nullable=False),
        sa.Column("source_event_id", sa.String(160), nullable=True),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("source_record_id", sa.String(160), nullable=False),
        sa.Column("source_record_version", sa.String(64), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("original_payload_sha256", sa.String(64), nullable=False),
        sa.Column("normalizer_version", sa.String(32), nullable=False),
        sa.Column("pipeline_version", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        sa.Column("canonical_id", sa.String(160), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="APPLIED"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ing_idemp_org_id"),
        sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_ing_idemp_org_key"),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ing_idemp_org_src_sys",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"status IN ({_RECEIPT_STATUSES})", name="ck_ing_idemp_status"),
    )
    op.create_index(
        "ix_ing_idemp_org_src_rec",
        "ingestion_idempotency_receipts",
        ["organization_id", "source_system", "entity_type", "source_record_id"],
    )
    _enable_tenant_rls("ingestion_idempotency_receipts")

    # 4. ingestion_dead_letters
    op.create_table(
        "ingestion_dead_letters",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("attempt_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("connector_code", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("source_event_id", sa.String(160), nullable=True),
        sa.Column("source_record_id", sa.String(160), nullable=True),
        sa.Column("failure_classification", sa.String(48), nullable=False, server_default="PERMANENT_FAILURE"),
        sa.Column("error_code", sa.String(64), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("original_payload_sha256", sa.String(64), nullable=True),
        sa.Column("retry_eligible", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")),
        sa.Column("resolution_state", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("replay_history_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("replayed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ing_dlq_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["ingestion_jobs.organization_id", "ingestion_jobs.id"],
            name="fk_ing_dlq_org_job",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "attempt_id"],
            ["ingestion_job_attempts.organization_id", "ingestion_job_attempts.id"],
            name="fk_ing_dlq_org_attempt",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"resolution_state IN ({_DLQ_STATES})", name="ck_ing_dlq_state"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_ing_dlq_attempts_nonneg"),
    )
    op.create_index("ix_ing_dlq_org_job_state", "ingestion_dead_letters", ["organization_id", "job_id", "resolution_state"])
    _enable_tenant_rls("ingestion_dead_letters")

    # 5. source_retrieval_audit (strictly append-only)
    op.create_table(
        "source_retrieval_audit",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("attempt_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("connector_code", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("actor_name", sa.String(200), nullable=False, server_default="System"),
        sa.Column("cursor_or_page", sa.String(256), nullable=True),
        sa.Column("records_retrieved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("response_digest_sha256", sa.String(64), nullable=True),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("details", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "id", name="uq_src_ret_audit_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["ingestion_jobs.organization_id", "ingestion_jobs.id"],
            name="fk_src_ret_audit_org_job",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_src_ret_audit_org_src_sys",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"outcome IN ({_AUDIT_OUTCOMES})", name="ck_src_ret_audit_outcome"),
    )
    op.create_index("ix_src_ret_audit_org_job", "source_retrieval_audit", ["organization_id", "job_id", "created_at"])
    _enable_tenant_rls("source_retrieval_audit")

    # 6. Scoped append-only trigger for source_retrieval_audit
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_ing_append_only_mutation()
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
        CREATE TRIGGER trg_source_retrieval_audit_immutable
        BEFORE UPDATE OR DELETE ON public.source_retrieval_audit
        FOR EACH ROW EXECUTE FUNCTION public.prevent_ing_append_only_mutation();
        """
    )

    # 7. Explicit least-privilege grants for `scc_app` (zero reliance on conftest.py)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app') THEN
                REVOKE ALL ON public.ingestion_jobs FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.ingestion_jobs TO scc_app;

                REVOKE ALL ON public.ingestion_job_attempts FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.ingestion_job_attempts TO scc_app;

                REVOKE ALL ON public.ingestion_idempotency_receipts FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.ingestion_idempotency_receipts TO scc_app;

                REVOKE ALL ON public.ingestion_dead_letters FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON public.ingestion_dead_letters TO scc_app;

                REVOKE ALL ON public.source_retrieval_audit FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT ON public.source_retrieval_audit TO scc_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    """Cleanly remove ONLY objects created by Migration 0012."""
    op.execute("DROP TRIGGER IF EXISTS trg_source_retrieval_audit_immutable ON public.source_retrieval_audit")
    op.execute("DROP FUNCTION IF EXISTS public.prevent_ing_append_only_mutation()")
    op.drop_table("source_retrieval_audit")
    op.drop_table("ingestion_dead_letters")
    op.drop_table("ingestion_idempotency_receipts")
    op.drop_table("ingestion_job_attempts")
    op.drop_table("ingestion_jobs")
