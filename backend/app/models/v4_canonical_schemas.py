"""Canonical 21-Domain V4 Physical Schema SQLAlchemy 2 ORM Models (WP-30C Stage C5).

Maps SCC application models natively to the 21 domain-qualified PostgreSQL schemas:
  - 13 Shared MockEnv Domains: platform, organisation, commercial, supplier, document,
    contract, procurement, quality, maintenance, finance, trade, risk, communication.
  - 8 SCC-Owned Domains: integration, mapping, obligation, evidence, assurance,
    monitoring, configuration, analytics.

Notes:
  - Uses a dedicated DeclarativeBase (`CanonicalV4Base`) so legacy `public.*` models in
    `Base.metadata` remain 100% undisturbed during `ODD-03` coexistence.
  - `platform.tenants` is intentionally NOT exposed for direct `scc_app` ORM SELECT;
    tenant resolution always routes through `platform.resolve_*` SECURITY DEFINER functions.
  - `public.correlation_links` and `public.audit_logs` remain protected in `public`.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class CanonicalV4Base(DeclarativeBase):
    """Dedicated SQLAlchemy 2 metadata registry for the 21 domain-qualified V4 schemas."""


SHARED_13_DOMAIN_SCHEMAS: tuple[str, ...] = (
    "platform",
    "organisation",
    "commercial",
    "supplier",
    "document",
    "contract",
    "procurement",
    "quality",
    "maintenance",
    "finance",
    "trade",
    "risk",
    "communication",
)

SCC_8_OWNED_DOMAIN_SCHEMAS: tuple[str, ...] = (
    "integration",
    "mapping",
    "obligation",
    "evidence",
    "assurance",
    "monitoring",
    "configuration",
    "analytics",
)

CANONICAL_21_DOMAIN_SCHEMAS: tuple[str, ...] = SHARED_13_DOMAIN_SCHEMAS + SCC_8_OWNED_DOMAIN_SCHEMAS


class CanonicalSupplier(CanonicalV4Base):
    __tablename__ = "suppliers"
    __table_args__ = {"schema": "supplier"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    supplier_number: Mapped[str] = mapped_column(Text, nullable=False)
    legal_name: Mapped[str] = mapped_column(Text, nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CanonicalContract(CanonicalV4Base):
    __tablename__ = "contracts"
    __table_args__ = {"schema": "contract"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    contract_number: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    contract_family: Mapped[str] = mapped_column(Text, nullable=False)
    governing_buyer_entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    primary_supplier_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CanonicalContractVersion(CanonicalV4Base):
    __tablename__ = "contract_versions"
    __table_args__ = {"schema": "contract"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    contract_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    signature_status: Mapped[str] = mapped_column(Text, nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class CanonicalDocumentAsset(CanonicalV4Base):
    __tablename__ = "document_assets"
    __table_args__ = {"schema": "document"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    logical_document_key: Mapped[str] = mapped_column(Text, nullable=False)
    version_key: Mapped[str] = mapped_column(Text, nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    storage_ref: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(Text, nullable=False)
    authority_status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalServiceEntry(CanonicalV4Base):
    __tablename__ = "service_entries"
    __table_args__ = {"schema": "procurement"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    purchase_order_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    service_site_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    entry_no: Mapped[str] = mapped_column(Text, nullable=False)
    period_from: Mapped[date] = mapped_column(Date, nullable=False)
    period_to: Mapped[date] = mapped_column(Date, nullable=False)
    submitted_by: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalServiceEntryLine(CanonicalV4Base):
    __tablename__ = "service_entry_lines"
    __table_args__ = {"schema": "procurement"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    service_entry_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    po_line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    acceptance_status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalQualityInspection(CanonicalV4Base):
    __tablename__ = "inspections"
    __table_args__ = {"schema": "quality"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    inspection_no: Mapped[str] = mapped_column(Text, nullable=False)
    supplier_site_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    site_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    inspection_type: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    inspected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CanonicalMaintenanceWorkOrder(CanonicalV4Base):
    __tablename__ = "work_orders"
    __table_args__ = {"schema": "maintenance"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    work_order_no: Mapped[str] = mapped_column(Text, nullable=False)
    asset_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    site_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    work_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False)


class CanonicalObligation(CanonicalV4Base):
    __tablename__ = "obligations"
    __table_args__ = {"schema": "obligation"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    record_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    clause_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanonicalEvidenceItem(CanonicalV4Base):
    __tablename__ = "evidence_items"
    __table_args__ = {"schema": "evidence"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    record_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    document_version_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    obligation_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    provenance_hash: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanonicalAssuranceCase(CanonicalV4Base):
    __tablename__ = "assurance_cases"
    __table_args__ = {"schema": "assurance"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    record_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    supplier_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    obligation_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    claim_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanonicalEvaluationResult(CanonicalV4Base):
    __tablename__ = "evaluation_results"
    __table_args__ = {"schema": "assurance"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    record_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    obligation_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    decision_outcome: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    calculated_exposure: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanonicalConfigurationSet(CanonicalV4Base):
    __tablename__ = "configuration_sets"
    __table_args__ = {"schema": "configuration"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    config_key: Mapped[str] = mapped_column(String(80), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    rule_definition_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanonicalMetricSnapshot(CanonicalV4Base):
    __tablename__ = "metric_snapshots"
    __table_args__ = {"schema": "analytics"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    period_month: Mapped[str] = mapped_column(String(7), nullable=False)
    supplier_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    metric_code: Mapped[str] = mapped_column(String(64), nullable=False)
    metric_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency_code: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanonicalLegalEntity(CanonicalV4Base):
    __tablename__ = "legal_entities"
    __table_args__ = {"schema": "organisation"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    organisation_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    entity_code: Mapped[str] = mapped_column(Text, nullable=False)
    legal_name: Mapped[str] = mapped_column(Text, nullable=False)
    registration_country: Mapped[str] = mapped_column(String(2), nullable=False)
    functional_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    is_buyer: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalSite(CanonicalV4Base):
    __tablename__ = "sites"
    __table_args__ = {"schema": "organisation"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    legal_entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    site_code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    site_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalContractAmendment(CanonicalV4Base):
    __tablename__ = "contract_amendments"
    __table_args__ = {"schema": "contract"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    contract_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    amendment_number: Mapped[str] = mapped_column(Text, nullable=False)
    amendment_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_effective_date: Mapped[date] = mapped_column(Date, nullable=False)


class CanonicalPurchaseOrder(CanonicalV4Base):
    __tablename__ = "purchase_orders"
    __table_args__ = {"schema": "procurement"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    po_number: Mapped[str] = mapped_column(Text, nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    buyer_entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    supplier_legal_entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalInvoice(CanonicalV4Base):
    __tablename__ = "invoices"
    __table_args__ = {"schema": "finance"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    invoice_no: Mapped[str] = mapped_column(Text, nullable=False)
    supplier_legal_entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    buyer_entity_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)


class CanonicalRiskExposure(CanonicalV4Base):
    __tablename__ = "risk_exposures"
    __table_args__ = {"schema": "risk"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    risk_indicator_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    exposure_type: Mapped[str] = mapped_column(Text, nullable=False)
    exposure_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)


class CanonicalEvaluationRun(CanonicalV4Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = {"schema": "assurance"}

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    record_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
