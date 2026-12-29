"""Phase 1, Task 8B — Document Extraction Persistence & Human Review History.

Creates five tenant-scoped tables with composite foreign keys, PostgreSQL RLS,
immutability triggers, and database-level separation-of-duties protections:
  1. document_extraction_runs
  2. document_extracted_facts
  3. document_obligation_candidates
  4. document_fact_corrections
  5. document_review_decisions

Strictly additive. Preserves migrations 0001-0008 and all existing tables untouched.

Revision ID: 0009_document_extraction_history
Revises: 0008_cv_lifecycle_hardening
Create Date: 2026-12-24
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009_document_extraction_history"
down_revision = "0008_cv_lifecycle_hardening"
branch_labels = None
depends_on = None

NEW_TABLES = (
    "document_extraction_runs",
    "document_extracted_facts",
    "document_obligation_candidates",
    "document_fact_corrections",
    "document_review_decisions",
)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()
    json_obj_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")
    json_arr_default = sa.text("'[]'::jsonb") if is_pg else sa.text("'[]'")

    # 1. document_extraction_runs
    op.create_table(
        "document_extraction_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("document_name", sa.String(length=255), nullable=False),
        sa.Column("document_version", sa.String(length=64), nullable=False),
        sa.Column("document_checksum", sa.String(length=64), nullable=False),
        sa.Column("document_preview_excerpt", sa.Text(), nullable=True),
        sa.Column("classification_category", sa.String(length=64), nullable=False),
        sa.Column("classification_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("classification_method", sa.String(length=32), nullable=False, server_default="RULE_BASED"),
        sa.Column("extraction_status", sa.String(length=24), nullable=False, server_default="SUCCEEDED"),
        sa.Column("parser_name", sa.String(length=64), nullable=False),
        sa.Column("parser_version", sa.String(length=64), nullable=False),
        sa.Column("ocr_engine", sa.String(length=64), nullable=True),
        sa.Column("ocr_version", sa.String(length=64), nullable=True),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("validation_summary", json_type, nullable=False, server_default=json_obj_default),
        sa.Column("processing_errors", json_type, nullable=False, server_default=json_arr_default),
        sa.Column("prompt_injection_detected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("fact_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pending_fact_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("obligation_candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_doc_ext_runs_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_ext_runs_org_document",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "extraction_status IN ('SUCCEEDED', 'PARTIAL', 'FAILED')",
            name="ck_doc_ext_runs_extraction_status",
        ),
        sa.CheckConstraint(
            "review_status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'ESCALATED')",
            name="ck_doc_ext_runs_review_status",
        ),
        sa.CheckConstraint(
            "classification_confidence >= 0.0 AND classification_confidence <= 1.0",
            name="ck_doc_ext_runs_cls_conf",
        ),
    )
    op.create_index("ix_document_extraction_runs_organization_id", "document_extraction_runs", ["organization_id"])
    op.create_index(
        "ix_doc_ext_runs_org_review_ts",
        "document_extraction_runs",
        ["organization_id", "review_status", "extracted_at"],
    )
    op.create_index(
        "ix_doc_ext_runs_org_doc_ts",
        "document_extraction_runs",
        ["organization_id", "document_id", "extracted_at"],
    )

    # 2. document_extracted_facts
    op.create_table(
        "document_extracted_facts",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("extraction_run_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("field_name", sa.String(length=200), nullable=False),
        sa.Column("original_extracted_value", sa.Text(), nullable=True),
        sa.Column("original_normalized_value", json_type, nullable=True),
        sa.Column("effective_value", json_type, nullable=True),
        sa.Column("active_correction_id", sa.Uuid(), nullable=True),
        sa.Column("data_type", sa.String(length=32), nullable=False, server_default="STRING"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("extraction_status", sa.String(length=32), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("evidence_reference", json_type, nullable=True),
        sa.Column("reviewer_status", sa.String(length=32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("last_reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("last_reviewed_by_name", sa.String(length=200), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_submitted_correction_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_doc_ext_facts_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "extraction_run_id"],
            ["document_extraction_runs.organization_id", "document_extraction_runs.id"],
            name="fk_doc_ext_facts_org_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_ext_facts_org_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "last_reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_ext_facts_org_reviewer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "last_submitted_correction_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_ext_facts_org_corr_sub",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_doc_ext_facts_conf"),
        sa.CheckConstraint(
            "reviewer_status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'ESCALATED')",
            name="ck_doc_ext_facts_reviewer_status",
        ),
    )
    op.create_index("ix_document_extracted_facts_organization_id", "document_extracted_facts", ["organization_id"])
    op.create_index("ix_doc_ext_facts_org_run", "document_extracted_facts", ["organization_id", "extraction_run_id"])
    op.create_index("ix_doc_ext_facts_org_status", "document_extracted_facts", ["organization_id", "reviewer_status"])

    # 3. document_obligation_candidates
    op.create_table(
        "document_obligation_candidates",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("extraction_run_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("contract_version_id", sa.Uuid(), nullable=True),
        sa.Column("authority_status", sa.String(length=48), nullable=False, server_default="CONFLICTING_UNCLEAR"),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("clause_reference", sa.String(length=128), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("responsible_party", sa.String(length=64), nullable=False, server_default="SUPPLIER"),
        sa.Column("threshold_or_target", sa.String(length=255), nullable=True),
        sa.Column("penalty_or_remedy", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("evidence_reference", json_type, nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_by_name", sa.String(length=200), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("promoted_obligation_id", sa.Uuid(), nullable=True),
        sa.Column("escalation_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_doc_obl_cand_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "extraction_run_id"],
            ["document_extraction_runs.organization_id", "document_extraction_runs.id"],
            name="fk_doc_obl_cand_org_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_obl_cand_org_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_doc_obl_cand_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_doc_obl_cand_org_ctr_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "promoted_obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_doc_obl_cand_org_promoted",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_obl_cand_org_reviewer",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_doc_obl_cand_conf"),
        sa.CheckConstraint(
            "review_status IN ('PENDING_REVIEW', 'APPROVED_CANDIDATE', 'PROMOTED_TO_OBLIGATION', 'REJECTED', 'ESCALATED')",
            name="ck_doc_obl_cand_review_status",
        ),
        sa.CheckConstraint(
            "promoted_obligation_id IS NULL OR review_status = 'PROMOTED_TO_OBLIGATION'",
            name="ck_doc_obl_cand_promoted_gate",
        ),
    )
    op.create_index(
        "ix_document_obligation_candidates_organization_id",
        "document_obligation_candidates",
        ["organization_id"],
    )
    op.create_index(
        "ix_doc_obl_cand_org_run",
        "document_obligation_candidates",
        ["organization_id", "extraction_run_id"],
    )

    # 4. document_fact_corrections
    op.create_table(
        "document_fact_corrections",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("extraction_run_id", sa.Uuid(), nullable=False),
        sa.Column("fact_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("field_name", sa.String(length=200), nullable=False),
        sa.Column("original_value", json_type, nullable=True),
        sa.Column("corrected_value", json_type, nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_name", sa.String(length=200), nullable=False),
        sa.Column("reviewer_role", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("approval_status", sa.String(length=24), nullable=False, server_default="PENDING_APPROVAL"),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("approved_by_name", sa.String(length=200), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_note", sa.Text(), nullable=True),
        sa.Column("audit_reference", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("organization_id", "id", name="uq_doc_fact_corr_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "extraction_run_id"],
            ["document_extraction_runs.organization_id", "document_extraction_runs.id"],
            name="fk_doc_fact_corr_org_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "fact_id"],
            ["document_extracted_facts.organization_id", "document_extracted_facts.id"],
            name="fk_doc_fact_corr_org_fact",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_doc_fact_corr_org_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewer_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_fact_corr_org_reviewer",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "approved_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_fact_corr_org_approver",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "approval_status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED')",
            name="ck_doc_fact_corr_approval_status",
        ),
        sa.CheckConstraint(
            "approved_by_id IS NULL OR approved_by_id <> reviewer_id",
            name="ck_doc_fact_corr_sod_approver",
        ),
    )
    op.create_index("ix_document_fact_corrections_organization_id", "document_fact_corrections", ["organization_id"])
    op.create_index(
        "ix_doc_fact_corr_org_fact",
        "document_fact_corrections",
        ["organization_id", "fact_id", "submitted_at"],
    )
    op.create_index(
        "ix_doc_fact_corr_org_run",
        "document_fact_corrections",
        ["organization_id", "extraction_run_id", "submitted_at"],
    )

    # 5. document_review_decisions (append-only)
    op.create_table(
        "document_review_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=False),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("actor_name", sa.String(length=200), nullable=False),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("audit_reference", sa.String(length=64), nullable=False),
        sa.UniqueConstraint("organization_id", "id", name="uq_doc_rev_dec_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"],
            name="fk_doc_rev_dec_org_actor",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "target_type IN ('EXTRACTION_RUN', 'EXTRACTED_FACT', 'OBLIGATION_CANDIDATE', 'CORRECTION')",
            name="ck_doc_rev_dec_target_type",
        ),
    )
    op.create_index("ix_document_review_decisions_organization_id", "document_review_decisions", ["organization_id"])
    op.create_index(
        "ix_doc_rev_dec_org_target",
        "document_review_decisions",
        ["organization_id", "target_type", "target_id", "decided_at"],
    )

    if is_pg:
        # Enable + Force RLS and attach tenant isolation policies on all 5 tables
        for tbl in NEW_TABLES:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
            op.execute(
                f"""
                CREATE POLICY tenant_isolation_{tbl} ON {tbl}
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

        # Immutability Trigger 1: document_extracted_facts original AI values & provenance are immutable
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_doc_fact_original_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'document_extracted_facts is append-only: DELETE operations are prohibited'
                        USING ERRCODE = '55000';
                END IF;
                IF (
                    NEW.id IS DISTINCT FROM OLD.id OR
                    NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                    NEW.extraction_run_id IS DISTINCT FROM OLD.extraction_run_id OR
                    NEW.document_id IS DISTINCT FROM OLD.document_id OR
                    NEW.field_name IS DISTINCT FROM OLD.field_name OR
                    NEW.original_extracted_value IS DISTINCT FROM OLD.original_extracted_value OR
                    NEW.original_normalized_value IS DISTINCT FROM OLD.original_normalized_value OR
                    NEW.data_type IS DISTINCT FROM OLD.data_type OR
                    NEW.confidence IS DISTINCT FROM OLD.confidence OR
                    NEW.extraction_status IS DISTINCT FROM OLD.extraction_status OR
                    NEW.evidence_reference IS DISTINCT FROM OLD.evidence_reference OR
                    NEW.created_at IS DISTINCT FROM OLD.created_at
                ) THEN
                    RAISE EXCEPTION 'document_extracted_facts original AI values and evidence_reference are immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_doc_extracted_facts_immutable_orig
            BEFORE UPDATE OR DELETE ON document_extracted_facts
            FOR EACH ROW EXECUTE FUNCTION prevent_doc_fact_original_mutation();
            """
        )

        # Immutability Trigger 2: document_fact_corrections immutable except single PENDING_APPROVAL decision
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_doc_correction_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'document_fact_corrections is append-only: DELETE operations are prohibited'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.approval_status <> 'PENDING_APPROVAL' THEN
                    RAISE EXCEPTION 'document_fact_corrections is immutable once approval decision is finalized'
                        USING ERRCODE = '55000';
                END IF;
                IF (
                    NEW.id IS DISTINCT FROM OLD.id OR
                    NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                    NEW.extraction_run_id IS DISTINCT FROM OLD.extraction_run_id OR
                    NEW.fact_id IS DISTINCT FROM OLD.fact_id OR
                    NEW.document_id IS DISTINCT FROM OLD.document_id OR
                    NEW.field_name IS DISTINCT FROM OLD.field_name OR
                    NEW.original_value IS DISTINCT FROM OLD.original_value OR
                    NEW.corrected_value IS DISTINCT FROM OLD.corrected_value OR
                    NEW.reviewer_id IS DISTINCT FROM OLD.reviewer_id OR
                    NEW.reviewer_name IS DISTINCT FROM OLD.reviewer_name OR
                    NEW.reviewer_role IS DISTINCT FROM OLD.reviewer_role OR
                    NEW.reason IS DISTINCT FROM OLD.reason OR
                    NEW.submitted_at IS DISTINCT FROM OLD.submitted_at OR
                    NEW.audit_reference IS DISTINCT FROM OLD.audit_reference
                ) THEN
                    RAISE EXCEPTION 'document_fact_corrections submission payload is immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_doc_fact_corrections_immutable
            BEFORE UPDATE OR DELETE ON document_fact_corrections
            FOR EACH ROW EXECUTE FUNCTION prevent_doc_correction_mutation();
            """
        )

        # Immutability Trigger 3: document_review_decisions strictly append-only
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_doc_review_decision_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'document_review_decisions is strictly append-only: % prohibited', TG_OP
                    USING ERRCODE = '55000';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_doc_review_decisions_append_only
            BEFORE UPDATE OR DELETE ON document_review_decisions
            FOR EACH ROW EXECUTE FUNCTION prevent_doc_review_decision_mutation();
            """
        )

        # Grant least-privilege runtime access to scc_app if the role exists
        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app') THEN
                    GRANT SELECT, INSERT, UPDATE ON document_extraction_runs TO scc_app;
                    GRANT SELECT, INSERT, UPDATE ON document_extracted_facts TO scc_app;
                    GRANT SELECT, INSERT, UPDATE ON document_obligation_candidates TO scc_app;
                    GRANT SELECT, INSERT, UPDATE ON document_fact_corrections TO scc_app;
                    GRANT SELECT, INSERT ON document_review_decisions TO scc_app;
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("SELECT set_config('app.rls_bypass', 'on', true)")
        op.execute("DROP TRIGGER IF EXISTS trg_doc_review_decisions_append_only ON document_review_decisions;")
        op.execute("DROP FUNCTION IF EXISTS prevent_doc_review_decision_mutation();")
        op.execute("DROP TRIGGER IF EXISTS trg_doc_fact_corrections_immutable ON document_fact_corrections;")
        op.execute("DROP FUNCTION IF EXISTS prevent_doc_correction_mutation();")
        op.execute("DROP TRIGGER IF EXISTS trg_doc_extracted_facts_immutable_orig ON document_extracted_facts;")
        op.execute("DROP FUNCTION IF EXISTS prevent_doc_fact_original_mutation();")
        for tbl in reversed(NEW_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl};")

    op.drop_table("document_review_decisions")
    op.drop_table("document_fact_corrections")
    op.drop_table("document_obligation_candidates")
    op.drop_table("document_extracted_facts")
    op.drop_table("document_extraction_runs")
