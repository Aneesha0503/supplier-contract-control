"""Milestone 1 — Hardened Multi-Tenant PostgreSQL Foundation (Composite FKs, RLS, Audit Trigger, No pgvector).

Revision ID: 0001_milestone_1_foundation
Revises:
Create Date: 2026-12-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_milestone_1_foundation"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_SCOPED_TABLES = [
    "legal_entities",
    "plants",
    "users",
    "revoked_tokens",
    "organization_settings",
    "suppliers",
    "external_entity_mappings",
    "contracts",
    "contract_versions",
    "obligations",
    "documents",
    "transactions",
    "assurance_runs",
    "assurance_checks",
    "assurance_cases",
    "evidence_items",
    "recovery_claims",
    "approval_workflows",
    "audit_logs",
    "idempotency_keys",
]


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("default_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("default_timezone", sa.String(length=64), nullable=False, server_default="America/Chicago"),
        sa.Column("retention_years", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "legal_entities",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("country", sa.String(length=100), nullable=False),
        sa.Column("tax_registration", sa.String(length=100), nullable=False),
        sa.Column("functional_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_legal_entities_org_id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_legal_entities_org_code"),
    )
    op.create_index("ix_legal_entities_organization_id", "legal_entities", ["organization_id"])

    op.create_table(
        "plants",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("legal_entity_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="America/Chicago"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_plants_org_id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_plants_org_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "legal_entity_id"],
            ["legal_entities.organization_id", "legal_entities.id"],
            name="fk_plants_org_legal_entity",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_plants_organization_id", "plants", ["organization_id"])
    op.create_index("ix_plants_legal_entity_id", "plants", ["legal_entity_id"])

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_users_org_id"),
    )
    op.create_index("ix_users_organization_id", "users", ["organization_id"])
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "revoked_tokens",
        sa.Column("jti", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reason", sa.String(length=120), nullable=False, server_default="user_logout"),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            name="fk_revoked_tokens_org_user",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_revoked_tokens_organization_id", "revoked_tokens", ["organization_id"])
    op.create_index("ix_revoked_tokens_user_id", "revoked_tokens", ["user_id"])

    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("client_ip", sa.String(length=64), nullable=False, server_default="unknown"),
        sa.Column("succeeded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_login_attempts_email_ip_time", "login_attempts", ["email", "client_ip", "attempted_at"])

    op.create_table(
        "organization_settings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("price_variance_tolerance_pct", sa.Numeric(10, 4), nullable=False, server_default="1.5000"),
        sa.Column("quantity_shortfall_tolerance_pct", sa.Numeric(10, 4), nullable=False, server_default="2.0000"),
        sa.Column("auto_escalate_threshold_usd", sa.Numeric(18, 4), nullable=False, server_default="25000.0000"),
        sa.Column("dual_approval_threshold_usd", sa.Numeric(18, 4), nullable=False, server_default="50000.0000"),
        sa.Column("default_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("erp_sync_schedule", sa.String(length=64), nullable=False, server_default="Every 4 Hours"),
        sa.Column("notify_procurement_leads", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notify_plant_controllers", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", name="uq_org_settings_org_id"),
    )
    op.create_index("ix_organization_settings_organization_id", "organization_settings", ["organization_id"])

    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("legal_name", sa.String(length=255), nullable=False),
        sa.Column("duns_number", sa.String(length=64), nullable=False),
        sa.Column("tax_id", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=120), nullable=False),
        sa.Column("tier", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="Active"),
        sa.Column("risk_level", sa.String(length=32), nullable=False, server_default="Low"),
        sa.Column("country", sa.String(length=100), nullable=False),
        sa.Column("region", sa.String(length=100), nullable=False),
        sa.Column("headquarters", sa.String(length=255), nullable=False),
        sa.Column("plants_served", _json_type(), nullable=False),
        sa.Column("annual_contracted_spend", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("compliance_score_pct", sa.Numeric(6, 2), nullable=False, server_default="98.00"),
        sa.Column("on_time_delivery_pct", sa.Numeric(6, 2), nullable=False, server_default="97.50"),
        sa.Column("quality_acceptance_pct", sa.Numeric(6, 2), nullable=False, server_default="99.00"),
        sa.Column("last_audit_date", sa.Date(), nullable=False),
        sa.Column("primary_contact", _json_type(), nullable=False),
        sa.Column("account_owner", sa.String(length=200), nullable=False),
        sa.Column("iso_certifications", _json_type(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_suppliers_org_id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_suppliers_org_code"),
        sa.CheckConstraint("annual_contracted_spend >= 0", name="ck_suppliers_spend_nonneg"),
    )
    op.create_index("ix_suppliers_organization_id", "suppliers", ["organization_id"])

    op.create_table(
        "external_entity_mappings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("external_vendor_id", sa.String(length=120), nullable=False),
        sa.Column("external_contract_ref", sa.String(length=120), nullable=True),
        sa.Column("business_unit", sa.String(length=120), nullable=False),
        sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sync_cadence", sa.String(length=64), nullable=False, server_default="Every 4 Hours"),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_matched_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "source_system", "external_vendor_id", name="uq_ext_mapping_org_sys_vendor"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_ext_mapping_org_supplier",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_external_entity_mappings_organization_id", "external_entity_mappings", ["organization_id"])
    op.create_index("ix_external_entity_mappings_supplier_id", "external_entity_mappings", ["supplier_id"])

    op.create_table(
        "contracts",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_number", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("contract_type", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="Active"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("total_contract_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("ytd_invoiced_spend", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("expiration_date", sa.Date(), nullable=False),
        sa.Column("renewal_notice_days", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("auto_renew", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payment_terms", sa.String(length=64), nullable=False, server_default="Net 45"),
        sa.Column("covered_plants", _json_type(), nullable=False),
        sa.Column("contract_owner", sa.String(length=200), nullable=False),
        sa.Column("legal_reviewer", sa.String(length=200), nullable=False),
        sa.Column("compliance_score_pct", sa.Numeric(6, 2), nullable=False, server_default="98.00"),
        sa.Column("price_schedule", _json_type(), nullable=False),
        sa.Column("sla_terms", _json_type(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("monitoring_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_contracts_org_id"),
        sa.UniqueConstraint("organization_id", "contract_number", name="uq_contracts_org_number"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_contracts_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("total_contract_value >= 0", name="ck_contracts_tcv_nonneg"),
        sa.CheckConstraint("ytd_invoiced_spend >= 0", name="ck_contracts_ytd_nonneg"),
    )
    op.create_index("ix_contracts_organization_id", "contracts", ["organization_id"])
    op.create_index("ix_contracts_supplier_id", "contracts", ["supplier_id"])

    op.create_table(
        "contract_versions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.String(length=32), nullable=False),
        sa.Column("amendment_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="Executed Active"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("commercial_delta", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("clause_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_contract_versions_org_id"),
        sa.UniqueConstraint("organization_id", "contract_id", "version_number", name="uq_contract_versions_ver"),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_contract_versions_org_contract",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_contract_versions_organization_id", "contract_versions", ["organization_id"])
    op.create_index("ix_contract_versions_contract_id", "contract_versions", ["contract_id"])

    op.create_table(
        "obligations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("contract_version_id", sa.Uuid(), nullable=True),
        sa.Column("clause_ref", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("threshold", sa.String(length=255), nullable=False),
        sa.Column("actual_performance", sa.String(length=255), nullable=False, server_default="Pending baseline"),
        sa.Column("verification_frequency", sa.String(length=64), nullable=False, server_default="Monthly"),
        sa.Column("financial_penalty_rule", sa.Text(), nullable=False, server_default=""),
        sa.Column("activation_state", sa.String(length=64), nullable=False, server_default="DRAFT_AI_EXTRACTED"),
        sa.Column("compliance_status", sa.String(length=64), nullable=False, server_default="Pending Verification"),
        sa.Column("estimated_exposure", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("verified_by_id", sa.Uuid(), nullable=True),
        sa.Column("verified_by_name", sa.String(length=200), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_obligations_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_obligations_org_contract",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_obligations_org_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_obligations_org_verifier",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("estimated_exposure >= 0", name="ck_obligations_exposure_nonneg"),
    )
    op.create_index("ix_obligations_organization_id", "obligations", ["organization_id"])
    op.create_index("ix_obligations_contract_id", "obligations", ["contract_id"])

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("document_code", sa.String(length=64), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("plant", sa.String(length=120), nullable=False, server_default="Global"),
        sa.Column("uploaded_by", sa.String(length=200), nullable=False),
        sa.Column("file_size_kb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.String(length=32), nullable=False, server_default="v1.0"),
        sa.Column("verification_state", sa.String(length=64), nullable=False, server_default="Pending Extraction"),
        sa.Column("extracted_clauses_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sha256_digest", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("superseded_by_id", sa.Uuid(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_documents_org_id"),
        sa.UniqueConstraint("organization_id", "document_code", name="uq_documents_org_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_documents_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_documents_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "superseded_by_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_documents_org_superseded",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_documents_organization_id", "documents", ["organization_id"])
    op.create_index("ix_documents_supplier_id", "documents", ["supplier_id"])
    op.create_index("ix_documents_contract_id", "documents", ["contract_id"])

    op.create_table(
        "transactions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("business_module", sa.String(length=64), nullable=False),
        sa.Column("txn_type", sa.String(length=32), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("external_txn_id", sa.String(length=120), nullable=False),
        sa.Column("po_number", sa.String(length=100), nullable=True),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("accepted_quantity", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("total_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("dedupe_hash", sa.String(length=64), nullable=False),
        sa.Column("raw_metadata", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_transactions_org_id"),
        sa.UniqueConstraint("organization_id", "dedupe_hash", name="uq_transactions_org_dedupe"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_transactions_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_transactions_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_transactions_org_plant",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_transactions_organization_id", "transactions", ["organization_id"])
    op.create_index("ix_transactions_supplier_id", "transactions", ["supplier_id"])
    op.create_index("ix_transactions_contract_id", "transactions", ["contract_id"])
    op.create_index("ix_transactions_plant_id", "transactions", ["plant_id"])

    op.create_table(
        "assurance_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("run_code", sa.String(length=64), nullable=False),
        sa.Column("entry_point", sa.String(length=64), nullable=False),
        sa.Column("business_module", sa.String(length=64), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("initiated_by", sa.String(length=200), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("calculated_exposure", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_assurance_runs_org_id"),
        sa.UniqueConstraint("organization_id", "run_code", name="uq_assurance_runs_org_code"),
        sa.UniqueConstraint("organization_id", "dedupe_key", name="uq_assurance_runs_org_dedupe"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_assurance_runs_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_assurance_runs_org_contract",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_assurance_runs_organization_id", "assurance_runs", ["organization_id"])
    op.create_index("ix_assurance_runs_supplier_id", "assurance_runs", ["supplier_id"])
    op.create_index("ix_assurance_runs_contract_id", "assurance_runs", ["contract_id"])

    op.create_table(
        "assurance_checks",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("obligation_id", sa.Uuid(), nullable=True),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("decision_outcome", sa.String(length=32), nullable=False),
        sa.Column("calculated_exposure", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("missing_evidence", _json_type(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_assurance_checks_org_id"),
        sa.UniqueConstraint("organization_id", "dedupe_key", name="uq_assurance_checks_org_dedupe"),
        sa.ForeignKeyConstraint(
            ["organization_id", "run_id"],
            ["assurance_runs.organization_id", "assurance_runs.id"],
            name="fk_assurance_checks_org_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_assurance_checks_org_obligation",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_assurance_checks_organization_id", "assurance_checks", ["organization_id"])
    op.create_index("ix_assurance_checks_run_id", "assurance_checks", ["run_id"])

    op.create_table(
        "assurance_cases",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("obligation_id", sa.Uuid(), nullable=True),
        sa.Column("check_id", sa.Uuid(), nullable=True),
        sa.Column("case_number", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("business_module", sa.String(length=64), nullable=False),
        sa.Column("lifecycle_state", sa.String(length=48), nullable=False, server_default="POTENTIAL_EXCEPTION"),
        sa.Column("classification", sa.String(length=48), nullable=False, server_default="POTENTIAL_EXCEPTION"),
        sa.Column("priority", sa.String(length=32), nullable=False, server_default="High"),
        sa.Column("claim_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("agreed_recovery", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("owner_name", sa.String(length=200), nullable=False),
        sa.Column("target_resolution_date", sa.Date(), nullable=False),
        sa.Column("clause_citations", _json_type(), nullable=False),
        sa.Column("next_action", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_insufficient_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("capa_completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", "id", name="uq_cases_org_id"),
        sa.UniqueConstraint("organization_id", "case_number", name="uq_cases_org_number"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_cases_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_cases_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_cases_org_obligation",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "check_id"],
            ["assurance_checks.organization_id", "assurance_checks.id"],
            name="fk_cases_org_check",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "owner_id"],
            ["users.organization_id", "users.id"],
            name="fk_cases_org_owner",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("claim_amount >= 0", name="ck_cases_claim_nonneg"),
        sa.CheckConstraint("agreed_recovery >= 0", name="ck_cases_recovery_nonneg"),
    )
    op.create_index("ix_assurance_cases_organization_id", "assurance_cases", ["organization_id"])
    op.create_index("ix_assurance_cases_supplier_id", "assurance_cases", ["supplier_id"])
    op.create_index("ix_assurance_cases_contract_id", "assurance_cases", ["contract_id"])

    op.create_table(
        "evidence_items",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("transaction_id", sa.Uuid(), nullable=True),
        sa.Column("field_label", sa.String(length=200), nullable=False),
        sa.Column("contract_expectation", sa.String(length=255), nullable=False),
        sa.Column("observed_value", sa.String(length=255), nullable=False),
        sa.Column("source_system", sa.String(length=100), nullable=False),
        sa.Column("source_ref", sa.String(length=120), nullable=False),
        sa.Column("provenance_hash", sa.String(length=64), nullable=False),
        sa.Column("verified_by_human", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verified_by_id", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_evidence_org_case",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_evidence_org_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["transactions.organization_id", "transactions.id"],
            name="fk_evidence_org_transaction",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_evidence_org_verifier",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_evidence_items_organization_id", "evidence_items", ["organization_id"])
    op.create_index("ix_evidence_items_case_id", "evidence_items", ["case_id"])

    op.create_table(
        "recovery_claims",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("claim_ref", sa.String(length=64), nullable=False),
        sa.Column("mechanism", sa.String(length=64), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("claim_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("adjustment_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("recovered_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="Identified"),
        sa.Column("settlement_ref", sa.String(length=120), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("finance_owner", sa.String(length=200), nullable=False, server_default="Richard Sterling"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "claim_ref", name="uq_recovery_claims_org_ref"),
        sa.ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_recovery_org_case",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("claim_amount > 0", name="ck_recovery_claim_positive"),
        sa.CheckConstraint("recovered_amount >= 0", name="ck_recovery_recovered_nonneg"),
    )
    op.create_index("ix_recovery_claims_organization_id", "recovery_claims", ["organization_id"])
    op.create_index("ix_recovery_claims_case_id", "recovery_claims", ["case_id"])

    op.create_table(
        "approval_workflows",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=True),
        sa.Column("workflow_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("workflow_type", sa.String(length=100), nullable=False),
        sa.Column("supplier_name", sa.String(length=255), nullable=False),
        sa.Column("contract_number", sa.String(length=100), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("current_stage", sa.String(length=120), nullable=False),
        sa.Column("approver_role", sa.String(length=64), nullable=False),
        sa.Column("assigned_approver", sa.String(length=200), nullable=False),
        sa.Column("submitted_by_id", sa.Uuid(), nullable=False),
        sa.Column("submitted_by_name", sa.String(length=200), nullable=False),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by_name", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False, server_default="Pending Approval"),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("sla_due_date", sa.Date(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", "workflow_code", name="uq_approvals_org_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_approvals_org_case",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "submitted_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_approvals_org_submitter",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "decided_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_approvals_org_decider",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "decided_by_id IS NULL OR decided_by_id <> submitted_by_id",
            name="ck_approvals_segregation_of_duties",
        ),
        sa.CheckConstraint("amount >= 0", name="ck_approvals_amount_nonneg"),
    )
    op.create_index("ix_approval_workflows_organization_id", "approval_workflows", ["organization_id"])
    op.create_index("ix_approval_workflows_case_id", "approval_workflows", ["case_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_name", sa.String(length=200), nullable=False),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("module", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_ref", sa.String(length=120), nullable=False),
        sa.Column("plant", sa.String(length=120), nullable=False, server_default="Global"),
        sa.Column("outcome", sa.String(length=32), nullable=False, server_default="Success"),
        sa.Column("details", sa.Text(), nullable=False, server_default=""),
        sa.Column("before_state", _json_type(), nullable=True),
        sa.Column("after_state", _json_type(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_audit_logs_organization_id", "audit_logs", ["organization_id"])
    op.create_index("ix_audit_logs_org_created", "audit_logs", ["organization_id", "created_at"])

    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("endpoint", sa.String(length=255), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_body", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "idempotency_key", "endpoint", name="uq_idempotency_org_key_ep"),
    )
    op.create_index("ix_idempotency_keys_organization_id", "idempotency_keys", ["organization_id"])

    # ── PostgreSQL Hardening: Append-Only Audit Trigger & Row-Level Security ─
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs is append-only: % operations are prohibited', TG_OP
                    USING ERRCODE = '55000';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_audit_logs_immutable
            BEFORE UPDATE OR DELETE ON audit_logs
            FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
            """
        )

        for tbl in TENANT_SCOPED_TABLES:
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


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in reversed(TENANT_SCOPED_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl};")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation();")

    for table in [
        "idempotency_keys",
        "audit_logs",
        "approval_workflows",
        "recovery_claims",
        "evidence_items",
        "assurance_cases",
        "assurance_checks",
        "assurance_runs",
        "transactions",
        "documents",
        "obligations",
        "contract_versions",
        "contracts",
        "external_entity_mappings",
        "suppliers",
        "organization_settings",
        "login_attempts",
        "revoked_tokens",
        "users",
        "plants",
        "legal_entities",
        "organizations",
    ]:
        op.drop_table(table)
