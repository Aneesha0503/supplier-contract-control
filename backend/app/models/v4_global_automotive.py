"""SCC V4 Wave 5 ORM Models — Global Automotive & EAM Extension:
- Maintenance & Assets (`S07`, `M01`): v4_maintenance_assets, v4_pm_plans, v4_work_order_task_results
- Warranty (`G02`): v4_warranty_terms, v4_warranty_claims
- Trade & FX (`E03`, `E04`, `X11`): v4_tariff_measures, v4_fx_rate_sets (append-only)
- Risk & Sanctions (`E01`, `R02`, `X10`): v4_sanctions_screenings, v4_risk_exposure_snapshots
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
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
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


# ── Maintenance & Assets (S07 / M01) ─────────────────────────────────────────


class V4MaintenanceAssetORM(Base):
    __tablename__ = "v4_maintenance_assets"
    __table_args__ = (
        UniqueConstraint("organization_id", "asset_code", name="uq_v4_asset_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_asset_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_v4_asset_plant_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    asset_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    plant_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    asset_category: Mapped[str] = mapped_column(String(64), nullable=False, default="PRODUCTION_LINE")
    criticality: Mapped[str] = mapped_column(String(24), nullable=False, default="HIGH")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPERATIONAL")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4PmPlanORM(Base):
    __tablename__ = "v4_pm_plans"
    __table_args__ = (
        UniqueConstraint("organization_id", "plan_code", name="uq_v4_pm_plan_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_pm_plan_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "asset_id"],
            ["v4_maintenance_assets.organization_id", "v4_maintenance_assets.id"],
            name="fk_v4_pm_asset_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_line_id"],
            ["v4_contract_lines.organization_id", "v4_contract_lines.id"],
            name="fk_v4_pm_ctr_line_tenant",
        ),
        CheckConstraint("frequency_days >= 1", name="ck_v4_pm_freq_pos"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    plan_code: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    contract_line_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    frequency_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    required_tasks_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4WorkOrderTaskResultORM(Base):
    """Separates technical task completion from contractual acceptance (S07 / M01)."""

    __tablename__ = "v4_work_order_task_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_v4_wotr_wo_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "pm_plan_id"],
            ["v4_pm_plans.organization_id", "v4_pm_plans.id"],
            name="fk_v4_wotr_pm_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "evidence_document_version_id"],
            ["v4_document_versions.organization_id", "v4_document_versions.id"],
            name="fk_v4_wotr_docver_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    work_order_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    pm_plan_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    task_code: Mapped[str] = mapped_column(String(64), nullable=False)
    task_name: Mapped[str] = mapped_column(String(200), nullable=False)
    technical_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    contractual_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_by_actor: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    evidence_document_version_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)


# ── Warranty Domain (G02) ────────────────────────────────────────────────────


class V4WarrantyTermORM(Base):
    __tablename__ = "v4_warranty_terms"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_v4_warr_term_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "contract_line_id"],
            ["v4_contract_lines.organization_id", "v4_contract_lines.id"],
            name="fk_v4_warr_line_tenant",
        ),
        CheckConstraint("warranty_months >= 1", name="ck_v4_warr_months_pos"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    contract_line_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    warranty_months: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    coverage_scope: Mapped[str] = mapped_column(String(160), nullable=False, default="DEFECTS_IN_MATERIAL_AND_WORKMANSHIP")
    remedy_type: Mapped[str] = mapped_column(String(48), nullable=False, default="FREE_REPLACEMENT")
    labor_covered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    parts_covered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4WarrantyClaimORM(Base):
    __tablename__ = "v4_warranty_claims"
    __table_args__ = (
        UniqueConstraint("organization_id", "claim_code", name="uq_v4_warr_claim_code"),
        ForeignKeyConstraint(
            ["organization_id", "warranty_term_id"],
            ["v4_warranty_terms.organization_id", "v4_warranty_terms.id"],
            name="fk_v4_warr_claim_term_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_warr_claim_sup_le_tenant",
        ),
        CheckConstraint("claimed_amount >= 0", name="ck_v4_warr_claim_amt_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    claim_code: Mapped[str] = mapped_column(String(80), nullable=False)
    warranty_term_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    supplier_legal_entity_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    defect_description: Mapped[str] = mapped_column(Text, nullable=False)
    replacement_po_number: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    billed_invoice_number: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    duplicate_charge_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Trade & FX Domain (E03 / E04 / X11) ──────────────────────────────────────


class V4TariffMeasureORM(Base):
    __tablename__ = "v4_tariff_measures"
    __table_args__ = (
        UniqueConstraint("organization_id", "measure_code", name="uq_v4_tariff_code"),
        CheckConstraint("duty_rate_pct >= 0", name="ck_v4_tariff_rate_nonneg"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_v4_tariff_half_open"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    measure_code: Mapped[str] = mapped_column(String(80), nullable=False)
    hs_code: Mapped[str] = mapped_column(String(24), nullable=False)
    origin_country_code: Mapped[str] = mapped_column(String(2), ForeignKey("v4_ref_countries.code"), nullable=False)
    destination_country_code: Mapped[str] = mapped_column(String(2), ForeignKey("v4_ref_countries.code"), nullable=False)
    duty_rate_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    provider_source: Mapped[str] = mapped_column(String(80), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class V4FxRateSetORM(Base):
    """Immutable append-only FX fixing rates preserving historical reproducibility (E04 / X11)."""

    __tablename__ = "v4_fx_rate_sets"
    __table_args__ = (
        CheckConstraint("exchange_rate > 0", name="ck_v4_fx_rate_pos"),
        Index(
            "ix_v4_fx_org_pair_date",
            "organization_id",
            "base_currency_code",
            "quote_currency_code",
            "fixing_date",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    provider_source: Mapped[str] = mapped_column(String(80), nullable=False)
    rate_type: Mapped[str] = mapped_column(String(32), nullable=False, default="SPOT_FIXING")
    base_currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("v4_ref_currencies.code"), nullable=False)
    quote_currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("v4_ref_currencies.code"), nullable=False)
    fixing_date: Mapped[date] = mapped_column(Date, nullable=False)
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Risk & Sanctions Domain (E01 / R02 / X10) ────────────────────────────────


class V4SanctionsScreeningORM(Base):
    """Human-reviewed sanctions screening matches — never auto-guilty (E01 / X10)."""

    __tablename__ = "v4_sanctions_screenings"
    __table_args__ = (
        UniqueConstraint("organization_id", "screening_code", name="uq_v4_sanc_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_sanc_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_sanc_sup_le_tenant",
        ),
        CheckConstraint("match_score >= 0 AND match_score <= 1", name="ck_v4_sanc_score_range"),
        CheckConstraint(
            "review_status IN ('PENDING_HUMAN_REVIEW', 'CONFIRMED_MATCH', 'FALSE_POSITIVE', 'ESCALATED')",
            name="ck_v4_sanc_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    screening_code: Mapped[str] = mapped_column(String(80), nullable=False)
    supplier_legal_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    list_provider: Mapped[str] = mapped_column(String(80), nullable=False)
    list_version: Mapped[str] = mapped_column(String(64), nullable=False)
    match_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    matched_name: Mapped[str] = mapped_column(String(240), nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_HUMAN_REVIEW")
    reviewed_by_actor_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    screened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4RiskExposureSnapshotORM(Base):
    __tablename__ = "v4_risk_exposure_snapshots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "screening_id"],
            ["v4_sanctions_screenings.organization_id", "v4_sanctions_screenings.id"],
            name="fk_v4_risk_exp_sanc_tenant",
        ),
        CheckConstraint("exposed_contracts_count >= 0", name="ck_v4_risk_exp_cnt_nonneg"),
        CheckConstraint("exposed_open_po_amount >= 0", name="ck_v4_risk_exp_amt_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    screening_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    exposed_contracts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exposed_open_po_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    propagated_to_affiliates: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
