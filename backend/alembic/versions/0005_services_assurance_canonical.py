"""Task 2D.2a — Services Assurance Canonical Schema & Shared Table Extensions.

Implements Option C (Hybrid Goods/Services Architecture):
- Creates 9 new strictly tenant-scoped, RLS-enforced Services canonical tables:
    1. service_rate_cards
    2. service_sla_definitions
    3. service_work_orders
    4. service_milestones
    5. service_entry_sheets
    6. service_entry_lines
    7. service_timesheets
    8. service_incidents
    9. service_sla_measurements
- Applies minimal, backward-compatible additive extensions to existing shared tables:
    source_systems, external_master_mappings, purchase_orders, purchase_order_lines,
    supplier_invoices, supplier_invoice_lines, supplier_email_messages, documents,
    evidence_items, correlation_links, assurance_runs.
- Preserves all 22 Milestone 1 tables, all 18 Task 2B tables, all Goods operational tables
  (goods_receipts, goods_receipt_lines, quality_inspections, non_conformance_reports),
  and all existing triggers (trg_audit_logs_immutable, trg_ingestion_events_immutable).

Revision ID note: uses `0005_services_assurance` (23 chars) to remain safely within
Alembic's default `alembic_version.version_num VARCHAR(32)` column width while matching
`0004_financial_assurance` (24 chars) and `0003_integration_runtime` (24 chars).

Revision ID: 0005_services_assurance
Revises: 0004_financial_assurance
Create Date: 2026-12-16
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.models.canonical import CORRELATION_ENTITY_TYPES, iso_4217_check_sql
from app.models.services import SERVICES_TENANT_SCOPED_TABLES

revision = "0005_services_assurance"
down_revision = "0004_financial_assurance"
branch_labels = None
depends_on = None

_OLD_CORR_ENTITY_TYPES: tuple[str, ...] = (
    "CONTRACT",
    "OBLIGATION",
    "PURCHASE_ORDER",
    "PO_LINE",
    "GOODS_RECEIPT",
    "GRN_LINE",
    "QUALITY_INSPECTION",
    "NCR",
    "SUPPLIER_INVOICE",
    "INVOICE_LINE",
    "PAYMENT_REFERENCE",
    "EMAIL_MESSAGE",
    "DOCUMENT",
    "ASSURANCE_CASE",
)


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 1 — ADDITIVE WIDENING OF SHARED SOURCE / MASTER / PO TABLES
    # ═════════════════════════════════════════════════════════════════════════
    op.drop_constraint("ck_source_systems_domain_type", "source_systems", type_="check")
    op.create_check_constraint(
        "ck_source_systems_domain_type",
        "source_systems",
        "domain_type IN ('ERP', 'QMS', 'EMAIL', 'DMS', 'CLM', 'WMS', 'CMMS', 'ITSM', 'EAM', 'WFM', 'TMS')",
    )

    op.add_column(
        "external_master_mappings",
        sa.Column("internal_service_code", sa.String(length=100), nullable=True),
    )
    op.drop_constraint("ck_ext_master_map_entity_type", "external_master_mappings", type_="check")
    op.drop_constraint("ck_ext_master_map_target_arc", "external_master_mappings", type_="check")
    op.create_check_constraint(
        "ck_ext_master_map_entity_type",
        "external_master_mappings",
        "entity_type IN ('CONTRACT', 'PLANT', 'LEGAL_ENTITY', 'MATERIAL_SKU', 'SERVICE_CODE')",
    )
    op.create_check_constraint(
        "ck_ext_master_map_target_arc",
        "external_master_mappings",
        "(entity_type = 'CONTRACT' AND contract_id IS NOT NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL AND internal_service_code IS NULL) "
        "OR (entity_type = 'PLANT' AND plant_id IS NOT NULL AND contract_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL AND internal_service_code IS NULL) "
        "OR (entity_type = 'LEGAL_ENTITY' AND legal_entity_id IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND internal_sku_code IS NULL AND internal_service_code IS NULL) "
        "OR (entity_type = 'MATERIAL_SKU' AND internal_sku_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_service_code IS NULL) "
        "OR (entity_type = 'SERVICE_CODE' AND internal_service_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL)",
    )

    op.add_column(
        "purchase_orders",
        sa.Column("order_category", sa.String(length=16), nullable=False, server_default="GOODS"),
    )
    op.create_check_constraint(
        "ck_po_order_category",
        "purchase_orders",
        "order_category IN ('GOODS', 'SERVICE', 'MIXED')",
    )

    op.add_column(
        "purchase_order_lines",
        sa.Column("line_type", sa.String(length=16), nullable=False, server_default="GOODS"),
    )
    op.add_column(
        "purchase_order_lines",
        sa.Column("billing_model", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "purchase_order_lines",
        sa.Column("service_code", sa.String(length=100), nullable=True),
    )
    op.create_check_constraint(
        "ck_po_lines_type",
        "purchase_order_lines",
        "line_type IN ('GOODS', 'SERVICE')",
    )
    op.create_check_constraint(
        "ck_po_lines_billing_model",
        "purchase_order_lines",
        "billing_model IS NULL OR billing_model IN ('FIXED_FEE', 'TIME_AND_MATERIALS', 'MILESTONE', 'RECURRING_AMC', 'UNIT_RATE')",
    )

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 2 — GROUP A: CONTRACTUAL SERVICE TERMS (2 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "service_rate_cards",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("contract_version_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=True),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=True),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("rate_card_code", sa.String(length=64), nullable=False),
        sa.Column("service_code", sa.String(length=100), nullable=False),
        sa.Column("service_category", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("role_or_skill_tier", sa.String(length=100), nullable=True),
        sa.Column("pricing_model", sa.String(length=32), nullable=False, server_default="HOURLY"),
        sa.Column("billing_unit", sa.String(length=32), nullable=False, server_default="HR"),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("contracted_rate", sa.Numeric(18, 4), nullable=False),
        sa.Column("overtime_multiplier", sa.Numeric(8, 4), nullable=False, server_default="1.0000"),
        sa.Column("weekend_holiday_multiplier", sa.Numeric(8, 4), nullable=False, server_default="1.0000"),
        sa.Column("max_tolerance_pct", sa.Numeric(7, 4), nullable=False, server_default="0.0000"),
        sa.Column("nte_cap_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("activation_state", sa.String(length=32), nullable=False, server_default="DRAFT_AI_EXTRACTED"),
        sa.Column("verified_by_id", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_rate_cards_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "contract_id",
            "rate_card_code",
            "effective_from",
            name="uq_service_rate_cards_org_ctr_code_eff",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_rc_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_svc_rc_org_contract_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_rc_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_rc_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_rc_org_event",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_svc_rc_org_verifier",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "pricing_model IN ('FIXED_PRICE', 'HOURLY', 'DAILY', 'PER_VISIT', 'PER_UNIT', 'MILESTONE', 'RECURRING_RETAINER')",
            name="ck_svc_rc_pricing_model",
        ),
        sa.CheckConstraint(
            "activation_state IN ('DRAFT_AI_EXTRACTED', 'VERIFIED_ACTIVE', 'SUPERSEDED', 'INACTIVE')",
            name="ck_svc_rc_activation_state",
        ),
        sa.CheckConstraint("contracted_rate >= 0", name="ck_svc_rc_rate_nonneg"),
        sa.CheckConstraint("overtime_multiplier >= 1", name="ck_svc_rc_ot_mult_min"),
        sa.CheckConstraint("weekend_holiday_multiplier >= 1", name="ck_svc_rc_wknd_mult_min"),
        sa.CheckConstraint("max_tolerance_pct >= 0 AND max_tolerance_pct <= 100", name="ck_svc_rc_tol_bounds"),
        sa.CheckConstraint("nte_cap_amount IS NULL OR nte_cap_amount >= 0", name="ck_svc_rc_nte_nonneg"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_svc_rc_effective_dates"),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_rc_currency_iso4217"),
    )
    op.create_index("ix_service_rate_cards_organization_id", "service_rate_cards", ["organization_id"])
    op.create_index(
        "uq_svc_rc_org_src_ext",
        "service_rate_cards",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )
    op.create_index(
        "ix_svc_rc_org_contract_code",
        "service_rate_cards",
        ["organization_id", "contract_id", "service_code", "effective_from"],
    )
    if is_pg:
        # Prevent duplicate active rate-card start dates for the same contract/service/unit/location
        op.execute(
            """
            CREATE UNIQUE INDEX uq_svc_rc_active_eff_start
            ON service_rate_cards (
                organization_id,
                contract_id,
                service_code,
                billing_unit,
                COALESCE(plant_id, '00000000-0000-0000-0000-000000000000'::uuid),
                effective_from
            )
            WHERE activation_state = 'VERIFIED_ACTIVE';
            """
        )

    op.create_table(
        "service_sla_definitions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("contract_version_id", sa.Uuid(), nullable=True),
        sa.Column("obligation_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=True),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=True),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("sla_code", sa.String(length=64), nullable=False),
        sa.Column("metric_name", sa.String(length=200), nullable=False),
        sa.Column("metric_type", sa.String(length=48), nullable=False),
        sa.Column("severity_scope", sa.String(length=24), nullable=False, server_default="ALL"),
        sa.Column("comparison_operator", sa.String(length=8), nullable=False, server_default="LTE"),
        sa.Column("target_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("measurement_unit", sa.String(length=32), nullable=False, server_default="HOURS"),
        sa.Column("measurement_window", sa.String(length=24), nullable=False, server_default="MONTHLY"),
        sa.Column("time_basis", sa.String(length=24), nullable=False, server_default="CALENDAR_HOURS"),
        sa.Column("response_threshold_hours", sa.Numeric(10, 4), nullable=True),
        sa.Column("resolution_threshold_hours", sa.Numeric(10, 4), nullable=True),
        sa.Column("applicable_service_scope", sa.Text(), nullable=False, server_default=""),
        sa.Column("exclusion_policy_ref", sa.String(length=200), nullable=True),
        sa.Column("penalty_model", sa.String(length=32), nullable=False, server_default="NONE"),
        sa.Column("credit_rate_pct", sa.Numeric(7, 4), nullable=True),
        sa.Column("fixed_credit_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("max_credit_cap_pct", sa.Numeric(7, 4), nullable=True),
        sa.Column("grace_breaches_allowed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tiered_credit_schedule", _json_type(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("activation_state", sa.String(length=32), nullable=False, server_default="DRAFT_AI_EXTRACTED"),
        sa.Column("verified_by_id", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_sla_defs_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "contract_id",
            "sla_code",
            "effective_from",
            name="uq_service_sla_defs_org_ctr_code_eff",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_sla_def_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_svc_sla_def_org_contract_ver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_svc_sla_def_org_obligation",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_sla_def_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_sla_def_org_event",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_svc_sla_def_org_verifier",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "metric_type IN ('RESPONSE_TIME_HOURS', 'RESOLUTION_TIME_HOURS', 'AVAILABILITY_PCT', "
            "'PM_COMPLETION_PCT', 'ON_TIME_ARRIVAL_PCT', 'DEFECT_REWORK_RATE_PCT', "
            "'HEADCOUNT_FILL_PCT', 'MILESTONE_ON_TIME')",
            name="ck_svc_sla_def_metric_type",
        ),
        sa.CheckConstraint(
            "severity_scope IN ('ALL', 'P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')",
            name="ck_svc_sla_def_severity_scope",
        ),
        sa.CheckConstraint("comparison_operator IN ('LTE', 'GTE', 'LT', 'GT', 'EQ')", name="ck_svc_sla_def_operator"),
        sa.CheckConstraint(
            "measurement_window IN ('PER_INCIDENT', 'PER_WORK_ORDER', 'MONTHLY', 'QUARTERLY', 'ANNUAL')",
            name="ck_svc_sla_def_window",
        ),
        sa.CheckConstraint("time_basis IN ('CALENDAR_HOURS', 'BUSINESS_HOURS')", name="ck_svc_sla_def_time_basis"),
        sa.CheckConstraint(
            "penalty_model IN ('NONE', 'FIXED_AMOUNT', 'PCT_OF_PERIOD_FEE', 'PCT_OF_WORK_ORDER', 'TIERED_SCHEDULE')",
            name="ck_svc_sla_def_penalty_model",
        ),
        sa.CheckConstraint(
            "activation_state IN ('DRAFT_AI_EXTRACTED', 'VERIFIED_ACTIVE', 'SUPERSEDED', 'INACTIVE')",
            name="ck_svc_sla_def_activation_state",
        ),
        sa.CheckConstraint("response_threshold_hours IS NULL OR response_threshold_hours >= 0", name="ck_svc_sla_def_resp_nonneg"),
        sa.CheckConstraint("resolution_threshold_hours IS NULL OR resolution_threshold_hours >= 0", name="ck_svc_sla_def_res_nonneg"),
        sa.CheckConstraint(
            "credit_rate_pct IS NULL OR (credit_rate_pct >= 0 AND credit_rate_pct <= 100)",
            name="ck_svc_sla_def_credit_pct_bounds",
        ),
        sa.CheckConstraint("fixed_credit_amount IS NULL OR fixed_credit_amount >= 0", name="ck_svc_sla_def_fixed_credit_nonneg"),
        sa.CheckConstraint(
            "max_credit_cap_pct IS NULL OR (max_credit_cap_pct >= 0 AND max_credit_cap_pct <= 100)",
            name="ck_svc_sla_def_cap_pct_bounds",
        ),
        sa.CheckConstraint("grace_breaches_allowed >= 0", name="ck_svc_sla_def_grace_nonneg"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_svc_sla_def_effective_dates"),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_sla_def_currency_iso4217"),
    )
    op.create_index("ix_service_sla_definitions_organization_id", "service_sla_definitions", ["organization_id"])
    op.create_index(
        "uq_svc_sla_def_org_src_ext",
        "service_sla_definitions",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )
    op.create_index(
        "ix_svc_sla_defs_org_contract",
        "service_sla_definitions",
        ["organization_id", "contract_id", "activation_state"],
    )

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 3 — GROUP B: OPERATIONAL EXECUTION & ACCEPTANCE (5 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "service_work_orders",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_line_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("parent_work_order_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("work_order_number", sa.String(length=100), nullable=False),
        sa.Column("service_code", sa.String(length=100), nullable=True),
        sa.Column("service_category", sa.String(length=64), nullable=False, server_default="EQUIPMENT_MAINTENANCE"),
        sa.Column("work_order_type", sa.String(length=32), nullable=False, server_default="PREVENTIVE"),
        sa.Column("billing_model", sa.String(length=32), nullable=False, server_default="TIME_AND_MATERIALS"),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default="P3_MEDIUM"),
        sa.Column("asset_tag", sa.String(length=120), nullable=True),
        sa.Column("service_location", sa.String(length=200), nullable=True),
        sa.Column("service_scope", sa.Text(), nullable=False),
        sa.Column("scheduled_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scheduled_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("estimated_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("is_rework", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("work_order_status", sa.String(length=32), nullable=False, server_default="SCHEDULED"),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_work_orders_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_work_orders_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "work_order_number", name="uq_service_work_orders_org_wo_num"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_wo_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_wo_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_wo_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_svc_wo_org_po_line",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_wo_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "parent_work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_wo_org_parent_wo",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_wo_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_wo_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "work_order_type IN ('PREVENTIVE', 'CORRECTIVE', 'EMERGENCY', 'INSTALLATION', "
            "'MANAGED_RECURRING', 'MILESTONE_PROJECT', 'MANPOWER', 'LOGISTICS')",
            name="ck_svc_wo_type",
        ),
        sa.CheckConstraint(
            "billing_model IN ('FIXED_FEE', 'TIME_AND_MATERIALS', 'MILESTONE', 'RECURRING_AMC', 'UNIT_RATE')",
            name="ck_svc_wo_billing_model",
        ),
        sa.CheckConstraint(
            "priority IN ('P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')",
            name="ck_svc_wo_priority",
        ),
        sa.CheckConstraint(
            "work_order_status IN ('SCHEDULED', 'DISPATCHED', 'IN_PROGRESS', 'PARTIALLY_COMPLETED', "
            "'COMPLETED', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name="ck_svc_wo_status",
        ),
        sa.CheckConstraint("estimated_amount IS NULL OR estimated_amount >= 0", name="ck_svc_wo_est_nonneg"),
        sa.CheckConstraint("parent_work_order_id IS NULL OR parent_work_order_id <> id", name="ck_svc_wo_no_self_parent"),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_wo_currency_iso4217"),
    )
    op.create_index("ix_service_work_orders_organization_id", "service_work_orders", ["organization_id"])
    op.create_index("ix_svc_wo_org_supplier_status", "service_work_orders", ["organization_id", "supplier_id", "work_order_status"])
    op.create_index("ix_svc_wo_org_contract", "service_work_orders", ["organization_id", "contract_id"])
    op.create_index("ix_svc_wo_org_po", "service_work_orders", ["organization_id", "purchase_order_id"])
    op.create_index("ix_svc_wo_org_asset", "service_work_orders", ["organization_id", "asset_tag"])

    op.create_table(
        "service_milestones",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_line_id", sa.Uuid(), nullable=True),
        sa.Column("work_order_id", sa.Uuid(), nullable=True),
        sa.Column("deliverable_doc_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("milestone_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("sequence_order", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("planned_due_date", sa.Date(), nullable=False),
        sa.Column("actual_delivered_date", sa.Date(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("weight_pct", sa.Numeric(7, 4), nullable=True),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("planned_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("milestone_status", sa.String(length=32), nullable=False, server_default="PLANNED"),
        sa.Column("acceptance_status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("accepted_by_name", sa.String(length=200), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_milestones_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_milestones_org_src_ext",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "contract_id",
            "milestone_code",
            name="uq_service_milestones_org_ctr_code",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_ms_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_ms_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_ms_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_svc_ms_org_po_line",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_ms_org_wo",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "deliverable_doc_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_svc_ms_org_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_ms_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_ms_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "milestone_status IN ('PLANNED', 'IN_PROGRESS', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'DELAYED', 'WAIVED')",
            name="ck_svc_ms_status",
        ),
        sa.CheckConstraint(
            "acceptance_status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'WAIVED')",
            name="ck_svc_ms_acceptance_status",
        ),
        sa.CheckConstraint(
            "acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL",
            name="ck_svc_ms_accepted_requires_ts",
        ),
        sa.CheckConstraint("planned_amount >= 0", name="ck_svc_ms_planned_nonneg"),
        sa.CheckConstraint("weight_pct IS NULL OR (weight_pct >= 0 AND weight_pct <= 100)", name="ck_svc_ms_weight_bounds"),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_ms_currency_iso4217"),
    )
    op.create_index("ix_service_milestones_organization_id", "service_milestones", ["organization_id"])
    op.create_index("ix_svc_ms_org_contract_status", "service_milestones", ["organization_id", "contract_id", "milestone_status"])

    op.create_table(
        "service_entry_sheets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("work_order_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("completion_certificate_doc_id", sa.Uuid(), nullable=True),
        sa.Column("supersedes_ses_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("ses_number", sa.String(length=100), nullable=False),
        sa.Column("service_period_start", sa.Date(), nullable=False),
        sa.Column("service_period_end", sa.Date(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acceptance_status", sa.String(length=32), nullable=False, server_default="PENDING_ACCEPTANCE"),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("source_submitted_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_accepted_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_rejected_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_pending_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("accepted_by_name", sa.String(length=200), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_entry_sheets_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_entry_sheets_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "ses_number", name="uq_service_entry_sheets_org_ses_num"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_ses_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_ses_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_ses_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_ses_org_wo",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_ses_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "completion_certificate_doc_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_svc_ses_org_cert_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supersedes_ses_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_svc_ses_org_supersedes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_ses_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_ses_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "acceptance_status IN ('SUBMITTED', 'PENDING_ACCEPTANCE', 'PARTIALLY_ACCEPTED', "
            "'ACCEPTED', 'REJECTED', 'REVERSED', 'SUPERSEDED')",
            name="ck_svc_ses_acceptance_status",
        ),
        sa.CheckConstraint(
            "acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL",
            name="ck_svc_ses_accepted_requires_ts",
        ),
        sa.CheckConstraint("service_period_end >= service_period_start", name="ck_svc_ses_period_bounds"),
        sa.CheckConstraint(
            "source_submitted_amount >= 0 AND source_accepted_amount >= 0 "
            "AND source_rejected_amount >= 0 AND source_pending_amount >= 0",
            name="ck_svc_ses_amounts_nonneg",
        ),
        sa.CheckConstraint("supersedes_ses_id IS NULL OR supersedes_ses_id <> id", name="ck_svc_ses_no_self_supersede"),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_ses_currency_iso4217"),
    )
    op.create_index("ix_service_entry_sheets_organization_id", "service_entry_sheets", ["organization_id"])
    op.create_index("ix_svc_ses_org_wo", "service_entry_sheets", ["organization_id", "work_order_id", "is_latest"])
    op.create_index("ix_svc_ses_org_po", "service_entry_sheets", ["organization_id", "purchase_order_id", "is_latest"])
    op.create_index(
        "ix_svc_ses_org_contract_period",
        "service_entry_sheets",
        ["organization_id", "contract_id", "service_period_start", "service_period_end"],
    )

    op.create_table(
        "service_entry_lines",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("service_entry_sheet_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_order_line_id", sa.Uuid(), nullable=True),
        sa.Column("rate_card_id", sa.Uuid(), nullable=True),
        sa.Column("milestone_id", sa.Uuid(), nullable=True),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("external_line_id", sa.String(length=120), nullable=True),
        sa.Column("service_code", sa.String(length=100), nullable=False),
        sa.Column("role_or_skill_tier", sa.String(length=100), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("source_uom", sa.String(length=32), nullable=False, server_default="HR"),
        sa.Column("uom", sa.String(length=32), nullable=False, server_default="HR"),
        sa.Column("uom_conversion_factor", sa.Numeric(18, 6), nullable=False, server_default="1.000000"),
        sa.Column("submitted_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("accepted_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("rejected_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("pending_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_unit_rate", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_line_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("normalized_line_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_entry_lines_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "service_entry_sheet_id",
            "line_number",
            name="uq_service_entry_lines_org_ses_linenum",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_svc_ses_line_org_ses",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_svc_ses_line_org_po_line",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "rate_card_id"],
            ["service_rate_cards.organization_id", "service_rate_cards.id"],
            name="fk_svc_ses_line_org_rate_card",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "milestone_id"],
            ["service_milestones.organization_id", "service_milestones.id"],
            name="fk_svc_ses_line_org_milestone",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("submitted_qty > 0", name="ck_svc_ses_line_sub_pos"),
        sa.CheckConstraint("accepted_qty >= 0 AND rejected_qty >= 0 AND pending_qty >= 0", name="ck_svc_ses_line_qtys_nonneg"),
        sa.CheckConstraint("(accepted_qty + rejected_qty + pending_qty) = submitted_qty", name="ck_svc_ses_line_disjoint_qty_sum"),
        sa.CheckConstraint("uom_conversion_factor > 0", name="ck_svc_ses_line_uom_factor_pos"),
        sa.CheckConstraint(
            "source_unit_rate >= 0 AND source_line_amount >= 0 AND normalized_line_amount >= 0",
            name="ck_svc_ses_line_amounts_nonneg",
        ),
        sa.CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_ses_line_currency_iso4217"),
    )
    op.create_index("ix_service_entry_lines_organization_id", "service_entry_lines", ["organization_id"])
    op.create_index("ix_svc_ses_lines_org_po_line", "service_entry_lines", ["organization_id", "purchase_order_line_id"])
    op.create_index("ix_svc_ses_lines_org_milestone", "service_entry_lines", ["organization_id", "milestone_id"])

    op.create_table(
        "service_timesheets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("work_order_id", sa.Uuid(), nullable=True),
        sa.Column("service_entry_sheet_id", sa.Uuid(), nullable=True),
        sa.Column("service_entry_line_id", sa.Uuid(), nullable=True),
        sa.Column("rate_card_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("timesheet_ref", sa.String(length=100), nullable=False),
        sa.Column("worker_external_id", sa.String(length=100), nullable=False),
        sa.Column("worker_role_tier", sa.String(length=100), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("shift_start_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("shift_end_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("billing_unit", sa.String(length=32), nullable=False, server_default="HR"),
        sa.Column("regular_hours", sa.Numeric(10, 4), nullable=False, server_default="0.0000"),
        sa.Column("overtime_hours", sa.Numeric(10, 4), nullable=False, server_default="0.0000"),
        sa.Column("holiday_hours", sa.Numeric(10, 4), nullable=False, server_default="0.0000"),
        sa.Column("submitted_hours", sa.Numeric(10, 4), nullable=False, server_default="0.0000"),
        sa.Column("approved_hours", sa.Numeric(10, 4), nullable=False, server_default="0.0000"),
        sa.Column("approval_status", sa.String(length=32), nullable=False, server_default="SUBMITTED"),
        sa.Column("approved_by_name", sa.String(length=200), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attendance_evidence_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_timesheets_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_timesheets_org_src_ext",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_ts_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_ts_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_ts_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_ts_org_wo",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_svc_ts_org_ses",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "service_entry_line_id"],
            ["service_entry_lines.organization_id", "service_entry_lines.id"],
            name="fk_svc_ts_org_ses_line",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "rate_card_id"],
            ["service_rate_cards.organization_id", "service_rate_cards.id"],
            name="fk_svc_ts_org_rate_card",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_ts_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_ts_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_ts_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "approval_status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'DISPUTED', 'SUPERSEDED')",
            name="ck_svc_ts_approval_status",
        ),
        sa.CheckConstraint(
            "regular_hours >= 0 AND overtime_hours >= 0 AND holiday_hours >= 0 "
            "AND submitted_hours >= 0 AND approved_hours >= 0",
            name="ck_svc_ts_hours_nonneg",
        ),
        sa.CheckConstraint(
            "submitted_hours = (regular_hours + overtime_hours + holiday_hours)",
            name="ck_svc_ts_submitted_sum",
        ),
        sa.CheckConstraint("approved_hours <= submitted_hours", name="ck_svc_ts_approved_le_sub"),
        sa.CheckConstraint("submitted_hours <= 24.0000", name="ck_svc_ts_daily_cap"),
    )
    op.create_index("ix_service_timesheets_organization_id", "service_timesheets", ["organization_id"])
    op.create_index(
        "ix_svc_ts_org_worker_date",
        "service_timesheets",
        ["organization_id", "supplier_id", "worker_external_id", "work_date"],
    )
    op.create_index("ix_svc_ts_org_wo", "service_timesheets", ["organization_id", "work_order_id"])
    op.create_index("ix_svc_ts_org_ses", "service_timesheets", ["organization_id", "service_entry_sheet_id"])

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 4 — GROUP C: SLA PERFORMANCE & INCIDENTS (2 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "service_incidents",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("work_order_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("repeat_of_incident_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("incident_number", sa.String(length=100), nullable=False),
        sa.Column("incident_category", sa.String(length=100), nullable=False, server_default="EQUIPMENT_BREAKDOWN"),
        sa.Column("asset_tag", sa.String(length=120), nullable=True),
        sa.Column("service_location", sa.String(length=200), nullable=True),
        sa.Column("severity", sa.String(length=24), nullable=False, server_default="P2_HIGH"),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("downtime_minutes", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("excused_downtime_minutes", sa.Numeric(14, 4), nullable=False, server_default="0.0000"),
        sa.Column("fault_attribution", sa.String(length=32), nullable=False, server_default="UNASSIGNED"),
        sa.Column("reopen_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("incident_status", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column("root_cause_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_incidents_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_incidents_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "incident_number", name="uq_service_incidents_org_inc_num"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_inc_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_inc_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_inc_org_wo",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_inc_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "repeat_of_incident_id"],
            ["service_incidents.organization_id", "service_incidents.id"],
            name="fk_svc_inc_org_repeat_inc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_inc_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_inc_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("severity IN ('P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')", name="ck_svc_inc_severity"),
        sa.CheckConstraint(
            "fault_attribution IN ('SUPPLIER_ATTRIBUTABLE', 'CUSTOMER_ATTRIBUTABLE', 'THIRD_PARTY', 'FORCE_MAJEURE', 'UNASSIGNED')",
            name="ck_svc_inc_attribution",
        ),
        sa.CheckConstraint(
            "incident_status IN ('OPEN', 'ACKNOWLEDGED', 'RESPONDED', 'RESOLVED', 'REOPENED', 'CLOSED', 'CANCELLED')",
            name="ck_svc_inc_status",
        ),
        sa.CheckConstraint(
            "downtime_minutes >= 0 AND excused_downtime_minutes >= 0 AND excused_downtime_minutes <= downtime_minutes",
            name="ck_svc_inc_downtime_bounds",
        ),
        sa.CheckConstraint("reopen_count >= 0", name="ck_svc_inc_reopen_nonneg"),
        sa.CheckConstraint("repeat_of_incident_id IS NULL OR repeat_of_incident_id <> id", name="ck_svc_inc_no_self_repeat"),
    )
    op.create_index("ix_service_incidents_organization_id", "service_incidents", ["organization_id"])
    op.create_index("ix_svc_inc_org_contract_opened", "service_incidents", ["organization_id", "contract_id", "opened_at"])
    op.create_index("ix_svc_inc_org_wo", "service_incidents", ["organization_id", "work_order_id"])
    op.create_index("ix_svc_inc_org_asset", "service_incidents", ["organization_id", "asset_tag", "opened_at"])

    op.create_table(
        "service_sla_measurements",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("sla_definition_id", sa.Uuid(), nullable=False),
        sa.Column("work_order_id", sa.Uuid(), nullable=True),
        sa.Column("incident_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_doc_id", sa.Uuid(), nullable=True),
        sa.Column("supersedes_measurement_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("measurement_code", sa.String(length=100), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("measured_value", sa.Numeric(18, 4), nullable=False),
        sa.Column("target_value_snapshot", sa.Numeric(18, 4), nullable=True),
        sa.Column("measurement_unit", sa.String(length=32), nullable=False, server_default="HOURS"),
        sa.Column("measurement_basis", sa.String(length=24), nullable=False, server_default="CALENDAR_HOURS"),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source_reported_result", sa.String(length=24), nullable=False, server_default="PENDING"),
        sa.Column("verification_status", sa.String(length=24), nullable=False, server_default="UNVERIFIED"),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("waiver_or_excuse_note", sa.Text(), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_service_sla_meas_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_sla_meas_org_src_ext",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_sla_m_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_sla_m_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "sla_definition_id"],
            ["service_sla_definitions.organization_id", "service_sla_definitions.id"],
            name="fk_svc_sla_m_org_sla_def",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_sla_m_org_wo",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["service_incidents.organization_id", "service_incidents.id"],
            name="fk_svc_sla_m_org_incident",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_sla_m_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "evidence_doc_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_svc_sla_m_org_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supersedes_measurement_id"],
            ["service_sla_measurements.organization_id", "service_sla_measurements.id"],
            name="fk_svc_sla_m_org_supersedes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_sla_m_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_sla_m_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("period_end >= period_start", name="ck_svc_sla_m_period_bounds"),
        sa.CheckConstraint("sample_size >= 0", name="ck_svc_sla_m_sample_nonneg"),
        sa.CheckConstraint(
            "measurement_basis IN ('CALENDAR_HOURS', 'BUSINESS_HOURS', 'COUNT', 'PERCENTAGE')",
            name="ck_svc_sla_m_basis",
        ),
        sa.CheckConstraint(
            "source_reported_result IN ('MET', 'BREACHED', 'EXCUSED', 'PENDING', 'UNKNOWN')",
            name="ck_svc_sla_m_src_result",
        ),
        sa.CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'DISPUTED', 'EXCUSED', 'WAIVED', 'SUPERSEDED')",
            name="ck_svc_sla_m_verif_status",
        ),
        sa.CheckConstraint(
            "supersedes_measurement_id IS NULL OR supersedes_measurement_id <> id",
            name="ck_svc_sla_m_no_self_supersede",
        ),
    )
    op.create_index("ix_service_sla_measurements_organization_id", "service_sla_measurements", ["organization_id"])
    op.create_index(
        "ix_svc_sla_meas_org_ctr_period",
        "service_sla_measurements",
        ["organization_id", "contract_id", "sla_definition_id", "period_start", "period_end", "is_latest"],
    )

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 5 — POSTGRESQL ROW-LEVEL SECURITY ON ALL 9 NEW SERVICES TABLES
    # ═════════════════════════════════════════════════════════════════════════
    if is_pg:
        for tbl in SERVICES_TENANT_SCOPED_TABLES:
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

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 6 — ADDITIVE COMPOSITE FKS ON SHARED FINANCE / DOCS / EVIDENCE / CORR / RUNS
    # ═════════════════════════════════════════════════════════════════════════
    # 6a. supplier_invoices
    op.add_column(
        "supplier_invoices",
        sa.Column("invoice_domain", sa.String(length=16), nullable=False, server_default="GOODS"),
    )
    op.add_column("supplier_invoices", sa.Column("work_order_id", sa.Uuid(), nullable=True))
    op.add_column("supplier_invoices", sa.Column("service_entry_sheet_id", sa.Uuid(), nullable=True))
    op.add_column("supplier_invoices", sa.Column("service_period_start", sa.Date(), nullable=True))
    op.add_column("supplier_invoices", sa.Column("service_period_end", sa.Date(), nullable=True))
    op.create_foreign_key(
        "fk_inv_org_wo",
        "supplier_invoices",
        "service_work_orders",
        ["organization_id", "work_order_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inv_org_ses",
        "supplier_invoices",
        "service_entry_sheets",
        ["organization_id", "service_entry_sheet_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_inv_domain",
        "supplier_invoices",
        "invoice_domain IN ('GOODS', 'SERVICE', 'MIXED')",
    )
    op.create_check_constraint(
        "ck_inv_service_period_bounds",
        "supplier_invoices",
        "service_period_end IS NULL OR service_period_start IS NULL OR service_period_end >= service_period_start",
    )
    op.create_index(
        "ix_invoices_org_wo",
        "supplier_invoices",
        ["organization_id", "work_order_id"],
        postgresql_where=sa.text("work_order_id IS NOT NULL"),
    )
    op.create_index(
        "ix_invoices_org_ses",
        "supplier_invoices",
        ["organization_id", "service_entry_sheet_id"],
        postgresql_where=sa.text("service_entry_sheet_id IS NOT NULL"),
    )

    # 6b. supplier_invoice_lines
    op.add_column("supplier_invoice_lines", sa.Column("service_entry_line_id", sa.Uuid(), nullable=True))
    op.add_column("supplier_invoice_lines", sa.Column("milestone_id", sa.Uuid(), nullable=True))
    op.add_column("supplier_invoice_lines", sa.Column("rate_card_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_inv_lines_org_ses_line",
        "supplier_invoice_lines",
        "service_entry_lines",
        ["organization_id", "service_entry_line_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inv_lines_org_milestone",
        "supplier_invoice_lines",
        "service_milestones",
        ["organization_id", "milestone_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_inv_lines_org_rate_card",
        "supplier_invoice_lines",
        "service_rate_cards",
        ["organization_id", "rate_card_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )

    # 6c. supplier_email_messages
    op.add_column("supplier_email_messages", sa.Column("work_order_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_email_org_wo",
        "supplier_email_messages",
        "service_work_orders",
        ["organization_id", "work_order_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )

    # 6d. documents
    for col_name, fk_name, target_tbl in [
        ("work_order_id", "fk_documents_org_wo", "service_work_orders"),
        ("service_entry_sheet_id", "fk_documents_org_ses", "service_entry_sheets"),
        ("milestone_id", "fk_documents_org_milestone", "service_milestones"),
        ("sla_measurement_id", "fk_documents_org_sla_meas", "service_sla_measurements"),
    ]:
        op.add_column("documents", sa.Column(col_name, sa.Uuid(), nullable=True))
        op.create_foreign_key(
            fk_name,
            "documents",
            target_tbl,
            ["organization_id", col_name],
            ["organization_id", "id"],
            ondelete="RESTRICT",
        )

    # 6e. evidence_items
    for col_name, fk_name, target_tbl in [
        ("work_order_id", "fk_evidence_org_wo", "service_work_orders"),
        ("service_entry_sheet_id", "fk_evidence_org_ses", "service_entry_sheets"),
        ("service_entry_line_id", "fk_evidence_org_ses_line", "service_entry_lines"),
        ("milestone_id", "fk_evidence_org_milestone", "service_milestones"),
        ("timesheet_id", "fk_evidence_org_timesheet", "service_timesheets"),
        ("incident_id", "fk_evidence_org_incident", "service_incidents"),
        ("sla_measurement_id", "fk_evidence_org_sla_meas", "service_sla_measurements"),
    ]:
        op.add_column("evidence_items", sa.Column(col_name, sa.Uuid(), nullable=True))
        op.create_foreign_key(
            fk_name,
            "evidence_items",
            target_tbl,
            ["organization_id", col_name],
            ["organization_id", "id"],
            ondelete="RESTRICT",
        )
    op.drop_constraint("ck_evidence_single_canonical_target", "evidence_items", type_="check")
    op.create_check_constraint(
        "ck_evidence_single_canonical_target",
        "evidence_items",
        "num_nonnulls("
        "purchase_order_id, purchase_order_line_id, goods_receipt_id, goods_receipt_line_id, "
        "quality_inspection_id, ncr_id, invoice_id, invoice_line_id, email_message_id, "
        "work_order_id, service_entry_sheet_id, service_entry_line_id, milestone_id, "
        "timesheet_id, incident_id, sla_measurement_id"
        ") <= 1",
    )

    # 6f. correlation_links
    op.add_column("correlation_links", sa.Column("anchor_work_order_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_corr_links_org_wo",
        "correlation_links",
        "service_work_orders",
        ["organization_id", "anchor_work_order_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_corr_links_org_anchor_wo",
        "correlation_links",
        ["organization_id", "anchor_work_order_id"],
        postgresql_where=sa.text("anchor_work_order_id IS NOT NULL"),
    )
    op.drop_constraint("ck_corr_links_entity_types", "correlation_links", type_="check")
    op.drop_constraint("ck_corr_links_relationship_type", "correlation_links", type_="check")
    op.drop_constraint("ck_corr_links_match_method", "correlation_links", type_="check")
    new_corr_sql = _sql_in(CORRELATION_ENTITY_TYPES)
    op.create_check_constraint(
        "ck_corr_links_entity_types",
        "correlation_links",
        f"from_entity_type IN ({new_corr_sql}) AND to_entity_type IN ({new_corr_sql})",
    )
    op.create_check_constraint(
        "ck_corr_links_relationship_type",
        "correlation_links",
        "relationship_type IN ('GOVERNS', 'FULFILLS', 'INSPECTS', 'REJECTS', 'BILLS', 'CREDITS', "
        "'PAYS', 'REFERENCES', 'SUPPORTS', 'CONTRADICTS', 'EXECUTES', 'CERTIFIES', 'ACCEPTS', "
        "'MEASURES', 'LOGS_TIME', 'REPORTS_INCIDENT', 'TRIGGERS_CREDIT')",
    )
    op.create_check_constraint(
        "ck_corr_links_match_method",
        "correlation_links",
        "match_method IN ('EXACT_REF_ID', 'PO_NUMBER_MATCH', 'GRN_NUMBER_MATCH', "
        "'WO_NUMBER_MATCH', 'SES_NUMBER_MATCH', 'HUMAN_VERIFIED', 'AI_PROPOSED')",
    )

    # 6g. assurance_runs
    op.add_column("assurance_runs", sa.Column("work_order_id", sa.Uuid(), nullable=True))
    op.add_column("assurance_runs", sa.Column("service_entry_sheet_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_assurance_runs_org_wo",
        "assurance_runs",
        "service_work_orders",
        ["organization_id", "work_order_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_assurance_runs_org_ses",
        "assurance_runs",
        "service_entry_sheets",
        ["organization_id", "service_entry_sheet_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint("ck_assurance_runs_scope", "assurance_runs", type_="check")
    op.create_check_constraint(
        "ck_assurance_runs_scope",
        "assurance_runs",
        "evaluation_scope IN ('CONTRACT', 'PURCHASE_ORDER', 'INVOICE', 'PO_INVOICES', "
        "'SERVICE_WORK_ORDER', 'SERVICE_ENTRY_SHEET', 'SERVICE_PERIOD', 'SERVICE_INVOICE')",
    )
    op.create_index("ix_assurance_runs_org_wo", "assurance_runs", ["organization_id", "work_order_id"])
    op.create_index("ix_assurance_runs_org_ses", "assurance_runs", ["organization_id", "service_entry_sheet_id"])


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    # 1. Remove Step 6g assurance_runs extensions
    op.drop_index("ix_assurance_runs_org_ses", table_name="assurance_runs")
    op.drop_index("ix_assurance_runs_org_wo", table_name="assurance_runs")
    op.execute(
        "DELETE FROM assurance_runs WHERE evaluation_scope IN "
        "('SERVICE_WORK_ORDER', 'SERVICE_ENTRY_SHEET', 'SERVICE_PERIOD', 'SERVICE_INVOICE')"
    )
    op.drop_constraint("ck_assurance_runs_scope", "assurance_runs", type_="check")
    op.create_check_constraint(
        "ck_assurance_runs_scope",
        "assurance_runs",
        "evaluation_scope IN ('CONTRACT', 'PURCHASE_ORDER', 'INVOICE', 'PO_INVOICES')",
    )
    op.drop_constraint("fk_assurance_runs_org_ses", "assurance_runs", type_="foreignkey")
    op.drop_constraint("fk_assurance_runs_org_wo", "assurance_runs", type_="foreignkey")
    op.drop_column("assurance_runs", "service_entry_sheet_id")
    op.drop_column("assurance_runs", "work_order_id")

    # 2. Remove Step 6f correlation_links extensions
    old_corr_sql = _sql_in(_OLD_CORR_ENTITY_TYPES)
    op.execute(
        f"DELETE FROM correlation_links WHERE from_entity_type NOT IN ({old_corr_sql}) "
        f"OR to_entity_type NOT IN ({old_corr_sql}) "
        "OR relationship_type NOT IN ('GOVERNS', 'FULFILLS', 'INSPECTS', 'REJECTS', 'BILLS', 'CREDITS', 'PAYS', 'REFERENCES', 'SUPPORTS', 'CONTRADICTS') "
        "OR match_method NOT IN ('EXACT_REF_ID', 'PO_NUMBER_MATCH', 'GRN_NUMBER_MATCH', 'HUMAN_VERIFIED', 'AI_PROPOSED')"
    )
    op.drop_constraint("ck_corr_links_match_method", "correlation_links", type_="check")
    op.drop_constraint("ck_corr_links_relationship_type", "correlation_links", type_="check")
    op.drop_constraint("ck_corr_links_entity_types", "correlation_links", type_="check")
    op.create_check_constraint(
        "ck_corr_links_entity_types",
        "correlation_links",
        f"from_entity_type IN ({old_corr_sql}) AND to_entity_type IN ({old_corr_sql})",
    )
    op.create_check_constraint(
        "ck_corr_links_relationship_type",
        "correlation_links",
        "relationship_type IN ('GOVERNS', 'FULFILLS', 'INSPECTS', 'REJECTS', 'BILLS', 'CREDITS', 'PAYS', 'REFERENCES', 'SUPPORTS', 'CONTRADICTS')",
    )
    op.create_check_constraint(
        "ck_corr_links_match_method",
        "correlation_links",
        "match_method IN ('EXACT_REF_ID', 'PO_NUMBER_MATCH', 'GRN_NUMBER_MATCH', 'HUMAN_VERIFIED', 'AI_PROPOSED')",
    )
    op.drop_index("ix_corr_links_org_anchor_wo", table_name="correlation_links")
    op.drop_constraint("fk_corr_links_org_wo", "correlation_links", type_="foreignkey")
    op.drop_column("correlation_links", "anchor_work_order_id")

    # 3. Remove Step 6e evidence_items extensions
    op.drop_constraint("ck_evidence_single_canonical_target", "evidence_items", type_="check")
    for col_name, fk_name in [
        ("sla_measurement_id", "fk_evidence_org_sla_meas"),
        ("incident_id", "fk_evidence_org_incident"),
        ("timesheet_id", "fk_evidence_org_timesheet"),
        ("milestone_id", "fk_evidence_org_milestone"),
        ("service_entry_line_id", "fk_evidence_org_ses_line"),
        ("service_entry_sheet_id", "fk_evidence_org_ses"),
        ("work_order_id", "fk_evidence_org_wo"),
    ]:
        op.drop_constraint(fk_name, "evidence_items", type_="foreignkey")
        op.drop_column("evidence_items", col_name)
    op.create_check_constraint(
        "ck_evidence_single_canonical_target",
        "evidence_items",
        "num_nonnulls("
        "purchase_order_id, purchase_order_line_id, goods_receipt_id, goods_receipt_line_id, "
        "quality_inspection_id, ncr_id, invoice_id, invoice_line_id, email_message_id"
        ") <= 1",
    )

    # 4. Remove Step 6d documents extensions
    for col_name, fk_name in [
        ("sla_measurement_id", "fk_documents_org_sla_meas"),
        ("milestone_id", "fk_documents_org_milestone"),
        ("service_entry_sheet_id", "fk_documents_org_ses"),
        ("work_order_id", "fk_documents_org_wo"),
    ]:
        op.drop_constraint(fk_name, "documents", type_="foreignkey")
        op.drop_column("documents", col_name)

    # 5. Remove Step 6c supplier_email_messages extension
    op.drop_constraint("fk_email_org_wo", "supplier_email_messages", type_="foreignkey")
    op.drop_column("supplier_email_messages", "work_order_id")

    # 6. Remove Step 6b supplier_invoice_lines extensions
    for col_name, fk_name in [
        ("rate_card_id", "fk_inv_lines_org_rate_card"),
        ("milestone_id", "fk_inv_lines_org_milestone"),
        ("service_entry_line_id", "fk_inv_lines_org_ses_line"),
    ]:
        op.drop_constraint(fk_name, "supplier_invoice_lines", type_="foreignkey")
        op.drop_column("supplier_invoice_lines", col_name)

    # 7. Remove Step 6a supplier_invoices extensions
    op.drop_index("ix_invoices_org_ses", table_name="supplier_invoices")
    op.drop_index("ix_invoices_org_wo", table_name="supplier_invoices")
    op.drop_constraint("ck_inv_service_period_bounds", "supplier_invoices", type_="check")
    op.drop_constraint("ck_inv_domain", "supplier_invoices", type_="check")
    op.drop_constraint("fk_inv_org_ses", "supplier_invoices", type_="foreignkey")
    op.drop_constraint("fk_inv_org_wo", "supplier_invoices", type_="foreignkey")
    op.drop_column("supplier_invoices", "service_period_end")
    op.drop_column("supplier_invoices", "service_period_start")
    op.drop_column("supplier_invoices", "service_entry_sheet_id")
    op.drop_column("supplier_invoices", "work_order_id")
    op.drop_column("supplier_invoices", "invoice_domain")

    # 8. Drop RLS policies & the 9 Services tables in reverse FK dependency order
    if is_pg:
        for tbl in reversed(SERVICES_TENANT_SCOPED_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl};")
        op.execute("DROP INDEX IF EXISTS uq_svc_rc_active_eff_start;")

    for tbl in [
        "service_sla_measurements",
        "service_incidents",
        "service_timesheets",
        "service_entry_lines",
        "service_entry_sheets",
        "service_milestones",
        "service_work_orders",
        "service_sla_definitions",
        "service_rate_cards",
    ]:
        op.drop_table(tbl)

    # 9. Restore Step 1 shared tables
    op.drop_constraint("ck_po_lines_billing_model", "purchase_order_lines", type_="check")
    op.drop_constraint("ck_po_lines_type", "purchase_order_lines", type_="check")
    op.drop_column("purchase_order_lines", "service_code")
    op.drop_column("purchase_order_lines", "billing_model")
    op.drop_column("purchase_order_lines", "line_type")

    op.drop_constraint("ck_po_order_category", "purchase_orders", type_="check")
    op.drop_column("purchase_orders", "order_category")

    op.execute("DELETE FROM external_master_mappings WHERE entity_type = 'SERVICE_CODE'")
    op.drop_constraint("ck_ext_master_map_target_arc", "external_master_mappings", type_="check")
    op.drop_constraint("ck_ext_master_map_entity_type", "external_master_mappings", type_="check")
    op.drop_column("external_master_mappings", "internal_service_code")
    op.create_check_constraint(
        "ck_ext_master_map_entity_type",
        "external_master_mappings",
        "entity_type IN ('CONTRACT', 'PLANT', 'LEGAL_ENTITY', 'MATERIAL_SKU')",
    )
    op.create_check_constraint(
        "ck_ext_master_map_target_arc",
        "external_master_mappings",
        "(entity_type = 'CONTRACT' AND contract_id IS NOT NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL) "
        "OR (entity_type = 'PLANT' AND plant_id IS NOT NULL AND contract_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL) "
        "OR (entity_type = 'LEGAL_ENTITY' AND legal_entity_id IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND internal_sku_code IS NULL) "
        "OR (entity_type = 'MATERIAL_SKU' AND internal_sku_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL)",
    )

    op.execute("DELETE FROM source_systems WHERE domain_type IN ('ITSM', 'EAM', 'WFM', 'TMS')")
    op.drop_constraint("ck_source_systems_domain_type", "source_systems", type_="check")
    op.create_check_constraint(
        "ck_source_systems_domain_type",
        "source_systems",
        "domain_type IN ('ERP', 'QMS', 'EMAIL', 'DMS', 'CLM', 'WMS', 'CMMS')",
    )
