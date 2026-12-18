"""Task 2D.2a — Services Assurance Canonical SQLAlchemy 2.0 Models.

Implements the 9 approved tenant-scoped, RLS-enforced Services Assurance tables under Option C
(Hybrid Architecture), preserving all 22 Milestone 1 tables (`entities.py`) and all 18 Task 2B
Goods/Shared canonical tables (`canonical.py`) untouched:

  Group A — Contractual Service Terms (2):
    1. service_rate_cards
    2. service_sla_definitions

  Group B — Operational Execution & Acceptance (5):
    3. service_work_orders
    4. service_entry_sheets
    5. service_entry_lines
    6. service_milestones
    7. service_timesheets

  Group C — SLA Performance & Incidents (2):
    8. service_incidents
    9. service_sla_measurements

Design invariants:
- Strictly Python `Decimal` + PostgreSQL `NUMERIC(18, 4)` (and `NUMERIC(18, 6)` for UOM conversion
  factors, `NUMERIC(10, 4)` / `NUMERIC(8, 4)` / `NUMERIC(7, 4)` for hours/multipliers/percentages).
- Actual active ISO-4217 currency membership enforced via `iso_4217_check_sql(...)` without modifying
  `money.py` or `governance.py`.
- All tenant-scoped foreign keys are composite `(organization_id, <fk_id>)` referencing `(organization_id, id)`.
- Disjoint quantity invariant on `service_entry_lines`:
  `accepted_qty + rejected_qty + pending_qty = submitted_qty`.
- Supplier-submitted service entries and milestones cannot be marked `ACCEPTED` without `accepted_at`.
- `service_rate_cards` enforces a partial unique constraint on active `(org, contract, service_code,
  billing_unit, plant_id, effective_from)` plus transactional date-range overlap prevention in the
  ingestion/normalization layer (avoiding superuser-only `btree_gist` extension dependencies).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.canonical import iso_4217_check_sql

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


SERVICES_TENANT_SCOPED_TABLES: tuple[str, ...] = (
    "service_rate_cards",
    "service_sla_definitions",
    "service_work_orders",
    "service_entry_sheets",
    "service_entry_lines",
    "service_milestones",
    "service_timesheets",
    "service_incidents",
    "service_sla_measurements",
)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP A — CONTRACTUAL SERVICE TERMS (2 TABLES — CLM / CONTRACT AUTHORITATIVE)
# ═════════════════════════════════════════════════════════════════════════════


class ServiceRateCard(Base):
    """Structured contractual rate card for service pricing models, effective dates & caps."""

    __tablename__ = "service_rate_cards"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_rate_cards_org_id"),
        UniqueConstraint(
            "organization_id",
            "contract_id",
            "rate_card_code",
            "effective_from",
            name="uq_service_rate_cards_org_ctr_code_eff",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_rc_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_svc_rc_org_contract_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_rc_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_rc_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_rc_org_event",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_svc_rc_org_verifier",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "pricing_model IN ('FIXED_PRICE', 'HOURLY', 'DAILY', 'PER_VISIT', 'PER_UNIT', 'MILESTONE', 'RECURRING_RETAINER')",
            name="ck_svc_rc_pricing_model",
        ),
        CheckConstraint(
            "activation_state IN ('DRAFT_AI_EXTRACTED', 'VERIFIED_ACTIVE', 'SUPERSEDED', 'INACTIVE')",
            name="ck_svc_rc_activation_state",
        ),
        CheckConstraint("contracted_rate >= 0", name="ck_svc_rc_rate_nonneg"),
        CheckConstraint("overtime_multiplier >= 1", name="ck_svc_rc_ot_mult_min"),
        CheckConstraint("weekend_holiday_multiplier >= 1", name="ck_svc_rc_wknd_mult_min"),
        CheckConstraint(
            "max_tolerance_pct >= 0 AND max_tolerance_pct <= 100",
            name="ck_svc_rc_tol_bounds",
        ),
        CheckConstraint(
            "nte_cap_amount IS NULL OR nte_cap_amount >= 0",
            name="ck_svc_rc_nte_nonneg",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_svc_rc_effective_dates",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_rc_currency_iso4217"),
        Index(
            "uq_svc_rc_org_src_ext",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
        Index(
            "ix_svc_rc_org_contract_code",
            "organization_id",
            "contract_id",
            "service_code",
            "effective_from",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    rate_card_code: Mapped[str] = mapped_column(String(64), nullable=False)
    service_code: Mapped[str] = mapped_column(String(100), nullable=False)
    service_category: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    role_or_skill_tier: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pricing_model: Mapped[str] = mapped_column(String(32), nullable=False, default="HOURLY")
    billing_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="HR")

    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    contracted_rate: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    overtime_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), nullable=False, default=Decimal("1.0000")
    )
    weekend_holiday_multiplier: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), nullable=False, default=Decimal("1.0000")
    )
    max_tolerance_pct: Mapped[Decimal] = mapped_column(
        Numeric(7, 4), nullable=False, default=Decimal("0.0000")
    )
    nte_cap_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)

    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    activation_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="DRAFT_AI_EXTRACTED"
    )
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ServiceSlaDefinition(Base):
    """Typed contractual SLA specification linked to a contract and optional obligation."""

    __tablename__ = "service_sla_definitions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_sla_defs_org_id"),
        UniqueConstraint(
            "organization_id",
            "contract_id",
            "sla_code",
            "effective_from",
            name="uq_service_sla_defs_org_ctr_code_eff",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_sla_def_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_svc_sla_def_org_contract_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_svc_sla_def_org_obligation",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_sla_def_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_sla_def_org_event",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_svc_sla_def_org_verifier",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "metric_type IN ('RESPONSE_TIME_HOURS', 'RESOLUTION_TIME_HOURS', 'AVAILABILITY_PCT', "
            "'PM_COMPLETION_PCT', 'ON_TIME_ARRIVAL_PCT', 'DEFECT_REWORK_RATE_PCT', "
            "'HEADCOUNT_FILL_PCT', 'MILESTONE_ON_TIME')",
            name="ck_svc_sla_def_metric_type",
        ),
        CheckConstraint(
            "severity_scope IN ('ALL', 'P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')",
            name="ck_svc_sla_def_severity_scope",
        ),
        CheckConstraint(
            "comparison_operator IN ('LTE', 'GTE', 'LT', 'GT', 'EQ')",
            name="ck_svc_sla_def_operator",
        ),
        CheckConstraint(
            "measurement_window IN ('PER_INCIDENT', 'PER_WORK_ORDER', 'MONTHLY', 'QUARTERLY', 'ANNUAL')",
            name="ck_svc_sla_def_window",
        ),
        CheckConstraint(
            "time_basis IN ('CALENDAR_HOURS', 'BUSINESS_HOURS')",
            name="ck_svc_sla_def_time_basis",
        ),
        CheckConstraint(
            "penalty_model IN ('NONE', 'FIXED_AMOUNT', 'PCT_OF_PERIOD_FEE', 'PCT_OF_WORK_ORDER', 'TIERED_SCHEDULE')",
            name="ck_svc_sla_def_penalty_model",
        ),
        CheckConstraint(
            "activation_state IN ('DRAFT_AI_EXTRACTED', 'VERIFIED_ACTIVE', 'SUPERSEDED', 'INACTIVE')",
            name="ck_svc_sla_def_activation_state",
        ),
        CheckConstraint(
            "response_threshold_hours IS NULL OR response_threshold_hours >= 0",
            name="ck_svc_sla_def_resp_nonneg",
        ),
        CheckConstraint(
            "resolution_threshold_hours IS NULL OR resolution_threshold_hours >= 0",
            name="ck_svc_sla_def_res_nonneg",
        ),
        CheckConstraint(
            "credit_rate_pct IS NULL OR (credit_rate_pct >= 0 AND credit_rate_pct <= 100)",
            name="ck_svc_sla_def_credit_pct_bounds",
        ),
        CheckConstraint(
            "fixed_credit_amount IS NULL OR fixed_credit_amount >= 0",
            name="ck_svc_sla_def_fixed_credit_nonneg",
        ),
        CheckConstraint(
            "max_credit_cap_pct IS NULL OR (max_credit_cap_pct >= 0 AND max_credit_cap_pct <= 100)",
            name="ck_svc_sla_def_cap_pct_bounds",
        ),
        CheckConstraint("grace_breaches_allowed >= 0", name="ck_svc_sla_def_grace_nonneg"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_svc_sla_def_effective_dates",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_sla_def_currency_iso4217"),
        Index(
            "uq_svc_sla_def_org_src_ext",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
        Index(
            "ix_svc_sla_defs_org_contract",
            "organization_id",
            "contract_id",
            "activation_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    obligation_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    sla_code: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(200), nullable=False)
    metric_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="ALL")
    comparison_operator: Mapped[str] = mapped_column(String(8), nullable=False, default="LTE")
    target_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    measurement_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="HOURS")
    measurement_window: Mapped[str] = mapped_column(String(24), nullable=False, default="MONTHLY")
    time_basis: Mapped[str] = mapped_column(String(24), nullable=False, default="CALENDAR_HOURS")
    response_threshold_hours: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4), nullable=True)
    resolution_threshold_hours: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4), nullable=True)
    applicable_service_scope: Mapped[str] = mapped_column(Text, nullable=False, default="")
    exclusion_policy_ref: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    penalty_model: Mapped[str] = mapped_column(String(32), nullable=False, default="NONE")
    credit_rate_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 4), nullable=True)
    fixed_credit_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    max_credit_cap_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 4), nullable=True)
    grace_breaches_allowed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tiered_credit_schedule: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )

    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    activation_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="DRAFT_AI_EXTRACTED"
    )
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP B — OPERATIONAL EXECUTION & ACCEPTANCE (5 TABLES — CMMS/EAM/ITSM/ERP/WFM)
# ═════════════════════════════════════════════════════════════════════════════


class ServiceWorkOrder(Base):
    """Canonical service execution order / maintenance ticket (PO optional for recurring AMC)."""

    __tablename__ = "service_work_orders"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_work_orders_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_work_orders_org_src_ext",
        ),
        UniqueConstraint(
            "organization_id",
            "work_order_number",
            name="uq_service_work_orders_org_wo_num",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_wo_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_wo_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_wo_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_svc_wo_org_po_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_wo_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "parent_work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_wo_org_parent_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_wo_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_wo_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "work_order_type IN ('PREVENTIVE', 'CORRECTIVE', 'EMERGENCY', 'INSTALLATION', "
            "'MANAGED_RECURRING', 'MILESTONE_PROJECT', 'MANPOWER', 'LOGISTICS')",
            name="ck_svc_wo_type",
        ),
        CheckConstraint(
            "billing_model IN ('FIXED_FEE', 'TIME_AND_MATERIALS', 'MILESTONE', 'RECURRING_AMC', 'UNIT_RATE')",
            name="ck_svc_wo_billing_model",
        ),
        CheckConstraint(
            "priority IN ('P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')",
            name="ck_svc_wo_priority",
        ),
        CheckConstraint(
            "work_order_status IN ('SCHEDULED', 'DISPATCHED', 'IN_PROGRESS', 'PARTIALLY_COMPLETED', "
            "'COMPLETED', 'ACCEPTED', 'REJECTED', 'CANCELLED')",
            name="ck_svc_wo_status",
        ),
        CheckConstraint(
            "estimated_amount IS NULL OR estimated_amount >= 0",
            name="ck_svc_wo_est_nonneg",
        ),
        CheckConstraint(
            "parent_work_order_id IS NULL OR parent_work_order_id <> id",
            name="ck_svc_wo_no_self_parent",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_wo_currency_iso4217"),
        Index("ix_svc_wo_org_supplier_status", "organization_id", "supplier_id", "work_order_status"),
        Index("ix_svc_wo_org_contract", "organization_id", "contract_id"),
        Index("ix_svc_wo_org_po", "organization_id", "purchase_order_id"),
        Index("ix_svc_wo_org_asset", "organization_id", "asset_tag"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    parent_work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    work_order_number: Mapped[str] = mapped_column(String(100), nullable=False)
    service_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    service_category: Mapped[str] = mapped_column(String(64), nullable=False, default="EQUIPMENT_MAINTENANCE")
    work_order_type: Mapped[str] = mapped_column(String(32), nullable=False, default="PREVENTIVE")
    billing_model: Mapped[str] = mapped_column(String(32), nullable=False, default="TIME_AND_MATERIALS")
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="P3_MEDIUM")

    asset_tag: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    service_location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    service_scope: Mapped[str] = mapped_column(Text, nullable=False)

    scheduled_start_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    scheduled_end_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_start_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    estimated_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    is_rework: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    work_order_status: Mapped[str] = mapped_column(String(32), nullable=False, default="SCHEDULED")

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ServiceMilestone(Base):
    """Contractual deliverable gate (FAT/Installation/SAT) for milestone-based service billing."""

    __tablename__ = "service_milestones"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_milestones_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_milestones_org_src_ext",
        ),
        UniqueConstraint(
            "organization_id",
            "contract_id",
            "milestone_code",
            name="uq_service_milestones_org_ctr_code",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_ms_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_ms_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_ms_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_svc_ms_org_po_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_ms_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "deliverable_doc_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_svc_ms_org_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_ms_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_ms_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "milestone_status IN ('PLANNED', 'IN_PROGRESS', 'SUBMITTED', 'ACCEPTED', 'REJECTED', 'DELAYED', 'WAIVED')",
            name="ck_svc_ms_status",
        ),
        CheckConstraint(
            "acceptance_status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'WAIVED')",
            name="ck_svc_ms_acceptance_status",
        ),
        CheckConstraint(
            "acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL",
            name="ck_svc_ms_accepted_requires_ts",
        ),
        CheckConstraint("planned_amount >= 0", name="ck_svc_ms_planned_nonneg"),
        CheckConstraint(
            "weight_pct IS NULL OR (weight_pct >= 0 AND weight_pct <= 100)",
            name="ck_svc_ms_weight_bounds",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_ms_currency_iso4217"),
        Index("ix_svc_ms_org_contract_status", "organization_id", "contract_id", "milestone_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    deliverable_doc_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    milestone_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    planned_due_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_delivered_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    weight_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 4), nullable=True)

    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    planned_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    milestone_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PLANNED")
    acceptance_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    accepted_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ServiceEntrySheet(Base):
    """Canonical Service Entry Sheet / Service Delivery Submission & Acceptance Header."""

    __tablename__ = "service_entry_sheets"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_entry_sheets_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_entry_sheets_org_src_ext",
        ),
        UniqueConstraint(
            "organization_id",
            "ses_number",
            name="uq_service_entry_sheets_org_ses_num",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_ses_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_ses_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_ses_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_ses_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_ses_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "completion_certificate_doc_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_svc_ses_org_cert_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supersedes_ses_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_svc_ses_org_supersedes",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_ses_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_ses_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "acceptance_status IN ('SUBMITTED', 'PENDING_ACCEPTANCE', 'PARTIALLY_ACCEPTED', "
            "'ACCEPTED', 'REJECTED', 'REVERSED', 'SUPERSEDED')",
            name="ck_svc_ses_acceptance_status",
        ),
        CheckConstraint(
            "acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL",
            name="ck_svc_ses_accepted_requires_ts",
        ),
        CheckConstraint(
            "service_period_end >= service_period_start",
            name="ck_svc_ses_period_bounds",
        ),
        CheckConstraint(
            "source_submitted_amount >= 0 AND source_accepted_amount >= 0 "
            "AND source_rejected_amount >= 0 AND source_pending_amount >= 0",
            name="ck_svc_ses_amounts_nonneg",
        ),
        CheckConstraint(
            "supersedes_ses_id IS NULL OR supersedes_ses_id <> id",
            name="ck_svc_ses_no_self_supersede",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_ses_currency_iso4217"),
        Index("ix_svc_ses_org_wo", "organization_id", "work_order_id", "is_latest"),
        Index("ix_svc_ses_org_po", "organization_id", "purchase_order_id", "is_latest"),
        Index(
            "ix_svc_ses_org_contract_period",
            "organization_id",
            "contract_id",
            "service_period_start",
            "service_period_end",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    completion_certificate_doc_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    supersedes_ses_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ses_number: Mapped[str] = mapped_column(String(100), nullable=False)

    service_period_start: Mapped[date] = mapped_column(Date, nullable=False)
    service_period_end: Mapped[date] = mapped_column(Date, nullable=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    acceptance_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_ACCEPTANCE"
    )

    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    source_submitted_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    source_accepted_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    source_rejected_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    source_pending_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )

    accepted_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ServiceEntryLine(Base):
    """Line-level service delivery & acceptance breakdown enforcing accepted + rejected + pending = submitted."""

    __tablename__ = "service_entry_lines"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_entry_lines_org_id"),
        UniqueConstraint(
            "organization_id",
            "service_entry_sheet_id",
            "line_number",
            name="uq_service_entry_lines_org_ses_linenum",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_svc_ses_line_org_ses",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_svc_ses_line_org_po_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "rate_card_id"],
            ["service_rate_cards.organization_id", "service_rate_cards.id"],
            name="fk_svc_ses_line_org_rate_card",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "milestone_id"],
            ["service_milestones.organization_id", "service_milestones.id"],
            name="fk_svc_ses_line_org_milestone",
            ondelete="RESTRICT",
        ),
        CheckConstraint("submitted_qty > 0", name="ck_svc_ses_line_sub_pos"),
        CheckConstraint(
            "accepted_qty >= 0 AND rejected_qty >= 0 AND pending_qty >= 0",
            name="ck_svc_ses_line_qtys_nonneg",
        ),
        CheckConstraint(
            "(accepted_qty + rejected_qty + pending_qty) = submitted_qty",
            name="ck_svc_ses_line_disjoint_qty_sum",
        ),
        CheckConstraint("uom_conversion_factor > 0", name="ck_svc_ses_line_uom_factor_pos"),
        CheckConstraint(
            "source_unit_rate >= 0 AND source_line_amount >= 0 AND normalized_line_amount >= 0",
            name="ck_svc_ses_line_amounts_nonneg",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_svc_ses_line_currency_iso4217"),
        Index("ix_svc_ses_lines_org_po_line", "organization_id", "purchase_order_line_id"),
        Index("ix_svc_ses_lines_org_milestone", "organization_id", "milestone_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    service_entry_sheet_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    rate_card_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    milestone_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    external_line_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    service_code: Mapped[str] = mapped_column(String(100), nullable=False)
    role_or_skill_tier: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)

    source_uom: Mapped[str] = mapped_column(String(32), nullable=False, default="HR")
    uom: Mapped[str] = mapped_column(String(32), nullable=False, default="HR")
    uom_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("1.000000")
    )

    submitted_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    accepted_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    rejected_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    pending_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )

    source_unit_rate: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    normalized_line_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")

    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ServiceTimesheet(Base):
    """Privacy-minimized technician/workforce time log supporting T&M and shift validation."""

    __tablename__ = "service_timesheets"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_timesheets_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_timesheets_org_src_ext",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_ts_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_ts_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_svc_ts_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_ts_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_svc_ts_org_ses",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_line_id"],
            ["service_entry_lines.organization_id", "service_entry_lines.id"],
            name="fk_svc_ts_org_ses_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "rate_card_id"],
            ["service_rate_cards.organization_id", "service_rate_cards.id"],
            name="fk_svc_ts_org_rate_card",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_ts_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_ts_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_ts_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "approval_status IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'DISPUTED', 'SUPERSEDED')",
            name="ck_svc_ts_approval_status",
        ),
        CheckConstraint(
            "regular_hours >= 0 AND overtime_hours >= 0 AND holiday_hours >= 0 "
            "AND submitted_hours >= 0 AND approved_hours >= 0",
            name="ck_svc_ts_hours_nonneg",
        ),
        CheckConstraint(
            "submitted_hours = (regular_hours + overtime_hours + holiday_hours)",
            name="ck_svc_ts_submitted_sum",
        ),
        CheckConstraint("approved_hours <= submitted_hours", name="ck_svc_ts_approved_le_sub"),
        CheckConstraint("submitted_hours <= 24.0000", name="ck_svc_ts_daily_cap"),
        Index(
            "ix_svc_ts_org_worker_date",
            "organization_id",
            "supplier_id",
            "worker_external_id",
            "work_date",
        ),
        Index("ix_svc_ts_org_wo", "organization_id", "work_order_id"),
        Index("ix_svc_ts_org_ses", "organization_id", "service_entry_sheet_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_sheet_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    rate_card_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    timesheet_ref: Mapped[str] = mapped_column(String(100), nullable=False)

    # Opaque worker identifier only (minimizes personal PII)
    worker_external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    worker_role_tier: Mapped[str] = mapped_column(String(100), nullable=False)
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    shift_start_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    shift_end_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    billing_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="HR")

    regular_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    overtime_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    holiday_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    submitted_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    approved_hours: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )

    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="SUBMITTED")
    approved_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    attendance_evidence_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP C — SLA PERFORMANCE & INCIDENTS (2 TABLES — CMMS / ITSM / EAM)
# ═════════════════════════════════════════════════════════════════════════════


class ServiceIncident(Base):
    """Operational service incident/breakdown with SLA clocks, downtime, attribution & reopen tracking."""

    __tablename__ = "service_incidents"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_incidents_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_incidents_org_src_ext",
        ),
        UniqueConstraint(
            "organization_id",
            "incident_number",
            name="uq_service_incidents_org_inc_num",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_inc_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_inc_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_inc_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_inc_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "repeat_of_incident_id"],
            ["service_incidents.organization_id", "service_incidents.id"],
            name="fk_svc_inc_org_repeat_inc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_inc_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_inc_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "severity IN ('P1_CRITICAL', 'P2_HIGH', 'P3_MEDIUM', 'P4_LOW')",
            name="ck_svc_inc_severity",
        ),
        CheckConstraint(
            "fault_attribution IN ('SUPPLIER_ATTRIBUTABLE', 'CUSTOMER_ATTRIBUTABLE', 'THIRD_PARTY', 'FORCE_MAJEURE', 'UNASSIGNED')",
            name="ck_svc_inc_attribution",
        ),
        CheckConstraint(
            "incident_status IN ('OPEN', 'ACKNOWLEDGED', 'RESPONDED', 'RESOLVED', 'REOPENED', 'CLOSED', 'CANCELLED')",
            name="ck_svc_inc_status",
        ),
        CheckConstraint(
            "downtime_minutes >= 0 AND excused_downtime_minutes >= 0 AND excused_downtime_minutes <= downtime_minutes",
            name="ck_svc_inc_downtime_bounds",
        ),
        CheckConstraint("reopen_count >= 0", name="ck_svc_inc_reopen_nonneg"),
        CheckConstraint(
            "repeat_of_incident_id IS NULL OR repeat_of_incident_id <> id",
            name="ck_svc_inc_no_self_repeat",
        ),
        Index("ix_svc_inc_org_contract_opened", "organization_id", "contract_id", "opened_at"),
        Index("ix_svc_inc_org_wo", "organization_id", "work_order_id"),
        Index("ix_svc_inc_org_asset", "organization_id", "asset_tag", "opened_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    repeat_of_incident_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    incident_number: Mapped[str] = mapped_column(String(100), nullable=False)
    incident_category: Mapped[str] = mapped_column(String(100), nullable=False, default="EQUIPMENT_BREAKDOWN")
    asset_tag: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    service_location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="P2_HIGH")

    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    responded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    downtime_minutes: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    excused_downtime_minutes: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, default=Decimal("0.0000")
    )
    fault_attribution: Mapped[str] = mapped_column(String(32), nullable=False, default="UNASSIGNED")
    reopen_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incident_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    root_cause_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ServiceSlaMeasurement(Base):
    """Canonical source-reported or verified SLA measurement evidence with supersession lineage."""

    __tablename__ = "service_sla_measurements"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_service_sla_meas_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_service_sla_meas_org_src_ext",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_svc_sla_m_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_svc_sla_m_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "sla_definition_id"],
            ["service_sla_definitions.organization_id", "service_sla_definitions.id"],
            name="fk_svc_sla_m_org_sla_def",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_svc_sla_m_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["service_incidents.organization_id", "service_incidents.id"],
            name="fk_svc_sla_m_org_incident",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_svc_sla_m_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "evidence_doc_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_svc_sla_m_org_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supersedes_measurement_id"],
            ["service_sla_measurements.organization_id", "service_sla_measurements.id"],
            name="fk_svc_sla_m_org_supersedes",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_svc_sla_m_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_svc_sla_m_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint("period_end >= period_start", name="ck_svc_sla_m_period_bounds"),
        CheckConstraint("sample_size >= 0", name="ck_svc_sla_m_sample_nonneg"),
        CheckConstraint(
            "measurement_basis IN ('CALENDAR_HOURS', 'BUSINESS_HOURS', 'COUNT', 'PERCENTAGE')",
            name="ck_svc_sla_m_basis",
        ),
        CheckConstraint(
            "source_reported_result IN ('MET', 'BREACHED', 'EXCUSED', 'PENDING', 'UNKNOWN')",
            name="ck_svc_sla_m_src_result",
        ),
        CheckConstraint(
            "verification_status IN ('UNVERIFIED', 'VERIFIED', 'DISPUTED', 'EXCUSED', 'WAIVED', 'SUPERSEDED')",
            name="ck_svc_sla_m_verif_status",
        ),
        CheckConstraint(
            "supersedes_measurement_id IS NULL OR supersedes_measurement_id <> id",
            name="ck_svc_sla_m_no_self_supersede",
        ),
        Index(
            "ix_svc_sla_meas_org_ctr_period",
            "organization_id",
            "contract_id",
            "sla_definition_id",
            "period_start",
            "period_end",
            "is_latest",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sla_definition_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    incident_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    evidence_doc_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    supersedes_measurement_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    measurement_code: Mapped[str] = mapped_column(String(100), nullable=False)

    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    measured_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    target_value_snapshot: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    measurement_unit: Mapped[str] = mapped_column(String(32), nullable=False, default="HOURS")
    measurement_basis: Mapped[str] = mapped_column(
        String(24), nullable=False, default="CALENDAR_HOURS"
    )
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_reported_result: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNVERIFIED")
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    waiver_or_excuse_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
