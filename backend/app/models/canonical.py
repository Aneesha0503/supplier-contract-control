"""Task 2B — Canonical Enterprise Transaction & Integration SQLAlchemy 2.0 Models.

Preserves all 22 Milestone 1 tables in `entities.py` and introduces 18 strictly tenant-scoped,
RLS-enforced canonical tables across six bounded domains:
  1. Integration & Ingestion Control Plane (6):
     source_systems, external_master_mappings, ingestion_batches,
     source_sync_checkpoints, ingestion_events, quarantined_records
  2. Procurement (4):
     purchase_orders, purchase_order_lines, goods_receipts, goods_receipt_lines
  3. Quality (2):
     quality_inspections, non_conformance_reports
  4. Finance (3):
     supplier_invoices (unified INVOICE / CREDIT_NOTE / DEBIT_NOTE),
     supplier_invoice_lines, payment_references
  5. Communications (2):
     supplier_email_messages, email_attachments
  6. Cross-System Correlation (1):
     correlation_links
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

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Authoritative active ISO-4217 circulating currency codes (excludes XXX/XTS/precious metals).
# Enforced via PostgreSQL CHECK constraints on canonical monetary tables without altering
# existing Milestone 1 `governance.py` (USD|EUR) or `money.py` (USD|EUR|GBP) policies.
ISO_4217_CURRENCY_CODES: tuple[str, ...] = (
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN",
    "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BRL",
    "BSD", "BTN", "BWP", "BYN", "BZD", "CAD", "CDF", "CHF", "CLP", "CNY",
    "COP", "CRC", "CUP", "CVE", "CZK", "DJF", "DKK", "DOP", "DZD", "EGP",
    "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS", "GIP", "GMD",
    "GNF", "GTQ", "GYD", "HKD", "HNL", "HTG", "HUF", "IDR", "ILS", "INR",
    "IQD", "IRR", "ISK", "JMD", "JOD", "JPY", "KES", "KGS", "KHR", "KMF",
    "KPW", "KRW", "KWD", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD", "LSL",
    "LYD", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRU", "MUR",
    "MVR", "MWK", "MXN", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK", "NPR",
    "NZD", "OMR", "PAB", "PEN", "PGK", "PHP", "PKR", "PLN", "PYG", "QAR",
    "RON", "RSD", "RUB", "RWF", "SAR", "SBD", "SCR", "SDG", "SEK", "SGD",
    "SHP", "SLE", "SOS", "SRD", "SSP", "STN", "SVC", "SYP", "SZL", "THB",
    "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH", "UGX",
    "USD", "UYU", "UZS", "VED", "VES", "VND", "VUV", "WST", "XAF", "XCD",
    "XOF", "XPF", "YER", "ZAR", "ZMW", "ZWG",
)

ISO_4217_CURRENCY_SET: frozenset[str] = frozenset(ISO_4217_CURRENCY_CODES)


def iso_4217_check_sql(column_name: str) -> str:
    quoted = ", ".join(f"'{code}'" for code in ISO_4217_CURRENCY_CODES)
    return f"{column_name} IN ({quoted})"


NEW_TENANT_SCOPED_TABLES: tuple[str, ...] = (
    "source_systems",
    "external_master_mappings",
    "ingestion_batches",
    "source_sync_checkpoints",
    "ingestion_events",
    "quarantined_records",
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
    "quality_inspections",
    "non_conformance_reports",
    "supplier_invoices",
    "supplier_invoice_lines",
    "payment_references",
    "supplier_email_messages",
    "email_attachments",
    "correlation_links",
)

CORRELATION_ENTITY_TYPES: tuple[str, ...] = (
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
    # Task 2D.2a Services Assurance canonical entity types (total: 23)
    "SERVICE_RATE_CARD",
    "SERVICE_SLA_DEFINITION",
    "SERVICE_WORK_ORDER",
    "SERVICE_ENTRY_SHEET",
    "SERVICE_ENTRY_LINE",
    "SERVICE_MILESTONE",
    "SERVICE_TIMESHEET",
    "SERVICE_INCIDENT",
    "SERVICE_SLA_MEASUREMENT",
)

_CORR_ENTITY_SQL = ", ".join(f"'{e}'" for e in CORRELATION_ENTITY_TYPES)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP 1 — INTEGRATION & INGESTION CONTROL PLANE (6 TABLES)
# ═════════════════════════════════════════════════════════════════════════════


class SourceSystem(Base):
    __tablename__ = "source_systems"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_source_systems_org_id"),
        UniqueConstraint("organization_id", "system_code", name="uq_source_systems_org_code"),
        CheckConstraint(
            "domain_type IN ('ERP', 'QMS', 'EMAIL', 'DMS', 'CLM', 'WMS', 'CMMS', 'ITSM', 'EAM', 'WFM', 'TMS')",
            name="ck_source_systems_domain_type",
        ),
        CheckConstraint(
            "integration_mode IN ('SIMULATED', 'REST_API', 'WEBHOOK', 'POLLING', 'SFTP', 'MANUAL_IMPORT')",
            name="ck_source_systems_integration_mode",
        ),
        CheckConstraint(
            "connection_status IN ('CONNECTED', 'DEGRADED', 'DISCONNECTED', 'CREDENTIAL_EXPIRED', 'DISABLED')",
            name="ck_source_systems_connection_status",
        ),
        Index("ix_source_systems_org_domain", "organization_id", "domain_type"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    system_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    domain_type: Mapped[str] = mapped_column(String(32), nullable=False)
    vendor_type: Mapped[str] = mapped_column(String(64), nullable=False)
    integration_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="SIMULATED")
    external_tenant_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    connection_status: Mapped[str] = mapped_column(String(32), nullable=False, default="CONNECTED")
    sync_schedule: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    config_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ExternalMasterMapping(Base):
    """Dedicated FK-enforced mapping table for non-supplier master entities (Contract, Plant, LegalEntity, SKU)."""

    __tablename__ = "external_master_mappings"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ext_master_map_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "entity_type",
            "external_entity_id",
            name="uq_ext_master_map_org_src_type_ext",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ext_master_map_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ext_master_map_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_ext_master_map_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "legal_entity_id"],
            ["legal_entities.organization_id", "legal_entities.id"],
            name="fk_ext_master_map_org_legal_entity",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ext_master_map_org_verifier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "deactivated_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ext_master_map_org_deactivator",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "mapping_status IN ('ACTIVE', 'INACTIVE', 'DEPRECATED', 'MERGED')",
            name="ck_ext_master_map_status",
        ),
        CheckConstraint(
            "entity_type IN ('CONTRACT', 'PLANT', 'LEGAL_ENTITY', 'MATERIAL_SKU', 'SERVICE_CODE')",
            name="ck_ext_master_map_entity_type",
        ),
        CheckConstraint(
            "(entity_type = 'CONTRACT' AND contract_id IS NOT NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL AND internal_service_code IS NULL) "
            "OR (entity_type = 'PLANT' AND plant_id IS NOT NULL AND contract_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL AND internal_service_code IS NULL) "
            "OR (entity_type = 'LEGAL_ENTITY' AND legal_entity_id IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND internal_sku_code IS NULL AND internal_service_code IS NULL) "
            "OR (entity_type = 'MATERIAL_SKU' AND internal_sku_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_service_code IS NULL) "
            "OR (entity_type = 'SERVICE_CODE' AND internal_service_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL)",
            name="ck_ext_master_map_target_arc",
        ),
        Index(
            "ix_ext_master_map_org_contract",
            "organization_id",
            "contract_id",
            postgresql_where=text("contract_id IS NOT NULL"),
        ),
        Index(
            "ix_ext_master_map_org_plant",
            "organization_id",
            "plant_id",
            postgresql_where=text("plant_id IS NOT NULL"),
        ),
        Index(
            "ix_ext_master_map_org_status",
            "organization_id",
            "entity_type",
            "mapping_status",
            "verified",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    external_entity_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    legal_entity_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    internal_sku_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    internal_service_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_matched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    # Task 2D.4.2 shared mapping lifecycle columns (preserves exclusive-arc design)
    mapping_status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    is_primary_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deactivated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    deactivation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ingestion_batches_org_id"),
        UniqueConstraint("organization_id", "batch_code", name="uq_ingestion_batches_org_code"),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ingestion_batches_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "initiated_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ingestion_batches_org_initiator",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "ingestion_mode IN ('WEBHOOK_MICROBATCH', 'SCHEDULED_POLL', 'HISTORICAL_BACKFILL', 'MANUAL_UPLOAD', 'QUARANTINE_REPLAY')",
            name="ck_ingestion_batches_mode",
        ),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'PARTIAL_SUCCESS', 'FAILED', 'CANCELLED')",
            name="ck_ingestion_batches_status",
        ),
        CheckConstraint(
            "records_received >= 0 AND records_applied >= 0 AND records_skipped_duplicate >= 0 "
            "AND records_quarantined >= 0 AND records_failed >= 0",
            name="ck_ingestion_batches_counts_nonneg",
        ),
        Index(
            "ix_ingestion_batches_org_src_started",
            "organization_id",
            "source_system_id",
            "started_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    batch_code: Mapped[str] = mapped_column(String(64), nullable=False)
    ingestion_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_scope: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING")
    watermark_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    watermark_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    records_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_applied: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_skipped_duplicate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_quarantined: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    initiated_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    error_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class SourceSyncCheckpoint(Base):
    __tablename__ = "source_sync_checkpoints"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_sync_checkpoints_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "source_entity_type",
            name="uq_sync_checkpoints_org_src_entity",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_sync_checkpoints_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "last_batch_id"],
            ["ingestion_batches.organization_id", "ingestion_batches.id"],
            name="fk_sync_checkpoints_org_batch",
            ondelete="SET NULL",
        ),
        CheckConstraint("consecutive_failures >= 0", name="ck_sync_checkpoints_failures_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    last_watermark_ts: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_cursor_token: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    last_batch_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    last_successful_sync_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IngestionEvent(Base):
    """Forensic intake log. Protected by PostgreSQL trigger `trg_ingestion_events_immutable`."""

    __tablename__ = "ingestion_events"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ingestion_events_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_event_id",
            name="uq_ingestion_events_org_src_evt",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ingestion_events_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["ingestion_batches.organization_id", "ingestion_batches.id"],
            name="fk_ingestion_events_org_batch",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "processing_status IN ('RECEIVED', 'PROCESSING', 'PROCESSED', 'DUPLICATE_IGNORED', 'QUARANTINED', 'FAILED')",
            name="ck_ingestion_events_status",
        ),
        CheckConstraint(
            "processing_outcome IS NULL OR processing_outcome IN ("
            "'INSERTED', 'UPDATED', 'STALE_UPDATE_IGNORED', 'DUPLICATE_IGNORED', 'QUARANTINED', 'NO_OP')",
            name="ck_ingestion_events_outcome",
        ),
        CheckConstraint("retry_count >= 0", name="ck_ingestion_events_retry_nonneg"),
        Index(
            "ix_ingestion_events_org_status_retry",
            "organization_id",
            "processing_status",
            "next_retry_at",
        ),
        Index(
            "ix_ingestion_events_org_src_rec",
            "organization_id",
            "source_system_id",
            "source_entity_type",
            "external_record_id",
        ),
        Index(
            "ix_ingestion_events_org_trace",
            "organization_id",
            "trace_id",
        ),
    )

    # Immutable identity & raw payload columns (frozen by trg_ingestion_events_immutable)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    envelope_schema_version: Mapped[str] = mapped_column(String(16), nullable=False, default="1.0")
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    source_entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    source_occurred_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    # Mutable processing & retry lifecycle columns (permitted by trg_ingestion_events_immutable)
    batch_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="RECEIVED")
    processing_outcome: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class QuarantinedRecord(Base):
    __tablename__ = "quarantined_records"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_quarantined_records_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_quarantined_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingestion_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_quarantined_org_event",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["organization_id", "resolved_supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_quarantined_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "resolved_contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_quarantined_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "resolved_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_quarantined_org_resolver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reprocessed_batch_id"],
            ["ingestion_batches.organization_id", "ingestion_batches.id"],
            name="fk_quarantined_org_batch",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "resolution_status IN ('OPEN', 'MAPPED_PENDING_REPLAY', 'REPROCESSED', 'SUPPRESSED')",
            name="ck_quarantined_resolution_status",
        ),
        Index(
            "ix_quarantined_org_status",
            "organization_id",
            "resolution_status",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ingestion_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    quarantine_reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    reason_detail: Mapped[str] = mapped_column(Text, nullable=False)
    validation_errors: Mapped[list[Any]] = mapped_column(JSONVariant, nullable=False, default=list)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    resolution_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    resolved_supplier_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    resolved_contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    resolved_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reprocessed_batch_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP 2 — PROCUREMENT CANONICAL TABLES (4 TABLES — ERP AUTHORITATIVE)
# ═════════════════════════════════════════════════════════════════════════════


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_purchase_orders_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_purchase_orders_org_src_ext",
        ),
        UniqueConstraint("organization_id", "po_number", name="uq_purchase_orders_org_po_number"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_po_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_po_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_po_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_po_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_po_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "po_status IN ('OPEN', 'ACKNOWLEDGED', 'PARTIALLY_DELIVERED', 'DELIVERED', 'DELAYED', 'CLOSED', 'CANCELLED')",
            name="ck_po_status",
        ),
        CheckConstraint(
            "order_category IN ('GOODS', 'SERVICE', 'MIXED')",
            name="ck_po_order_category",
        ),
        CheckConstraint("source_total_amount >= 0", name="ck_po_total_nonneg"),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_po_currency_iso4217"),
        Index("ix_po_org_supplier_date", "organization_id", "supplier_id", "order_date"),
        Index("ix_po_org_contract", "organization_id", "contract_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    po_number: Mapped[str] = mapped_column(String(100), nullable=False)
    po_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    order_category: Mapped[str] = mapped_column(String(16), nullable=False, default="GOODS")
    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    source_total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    buyer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    payment_terms: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    incoterms: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_po_lines_org_id"),
        UniqueConstraint(
            "organization_id",
            "purchase_order_id",
            "line_number",
            name="uq_po_lines_org_po_linenum",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_po_lines_org_po",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "line_status IN ('OPEN', 'PARTIALLY_DELIVERED', 'DELIVERED', 'CLOSED', 'CANCELLED')",
            name="ck_po_lines_status",
        ),
        CheckConstraint("line_type IN ('GOODS', 'SERVICE')", name="ck_po_lines_type"),
        CheckConstraint(
            "billing_model IS NULL OR billing_model IN ('FIXED_FEE', 'TIME_AND_MATERIALS', 'MILESTONE', 'RECURRING_AMC', 'UNIT_RATE')",
            name="ck_po_lines_billing_model",
        ),
        CheckConstraint("ordered_qty > 0", name="ck_po_lines_qty_pos"),
        CheckConstraint("po_unit_price >= 0", name="ck_po_lines_price_nonneg"),
        CheckConstraint("source_line_total >= 0", name="ck_po_lines_total_nonneg"),
        CheckConstraint("uom_conversion_factor > 0", name="ck_po_lines_uom_factor_pos"),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_po_lines_currency_iso4217"),
        Index("ix_po_lines_org_sku", "organization_id", "material_sku"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    purchase_order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    external_line_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    line_type: Mapped[str] = mapped_column(String(16), nullable=False, default="GOODS")
    billing_model: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    service_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    material_sku: Mapped[str] = mapped_column(String(100), nullable=False)
    material_description: Mapped[str] = mapped_column(String(255), nullable=False)
    source_uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    uom_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("1.000000")
    )
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    po_unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    inspection_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expected_delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    line_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class GoodsReceipt(Base):
    __tablename__ = "goods_receipts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_goods_receipts_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_goods_receipts_org_src_ext",
        ),
        UniqueConstraint("organization_id", "grn_number", name="uq_goods_receipts_org_grn_number"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_grn_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_grn_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_grn_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_grn_org_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_grn_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_grn_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "receipt_status IN ('POSTED', 'REVERSED', 'CANCELLED')",
            name="ck_grn_receipt_status",
        ),
        CheckConstraint(
            "source_inspection_status IN ('PENDING_INSPECTION', 'PASSED', 'QUALITY_HOLD', 'INSPECTION_FAILED', 'NOT_REQUIRED')",
            name="ck_grn_source_insp_status",
        ),
        Index("ix_grn_org_po_date", "organization_id", "purchase_order_id", "receipt_date"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    # Approved Decision D2: strictly NOT NULL; out-of-order GRNs route to quarantined_records for replay
    purchase_order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    grn_number: Mapped[str] = mapped_column(String(100), nullable=False)
    po_number_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    receipt_date: Mapped[date] = mapped_column(Date, nullable=False)
    warehouse_dock: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    delivery_note_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    carrier_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    receipt_status: Mapped[str] = mapped_column(String(32), nullable=False, default="POSTED")
    source_inspection_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PENDING_INSPECTION"
    )
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class GoodsReceiptLine(Base):
    __tablename__ = "goods_receipt_lines"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_grn_lines_org_id"),
        UniqueConstraint(
            "organization_id",
            "goods_receipt_id",
            "line_number",
            name="uq_grn_lines_org_grn_linenum",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_grn_lines_org_grn",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_grn_lines_org_po_line",
            ondelete="RESTRICT",
        ),
        CheckConstraint("received_qty > 0", name="ck_grn_lines_received_pos"),
        CheckConstraint("uom_conversion_factor > 0", name="ck_grn_lines_uom_factor_pos"),
        CheckConstraint(
            "source_reported_accepted_qty IS NULL OR source_reported_accepted_qty >= 0",
            name="ck_grn_lines_src_acc_nonneg",
        ),
        CheckConstraint(
            "source_reported_rejected_qty IS NULL OR source_reported_rejected_qty >= 0",
            name="ck_grn_lines_src_rej_nonneg",
        ),
        Index("ix_grn_lines_org_po_line", "organization_id", "purchase_order_line_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    goods_receipt_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_line_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    external_line_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    material_sku: Mapped[str] = mapped_column(String(100), nullable=False)
    source_uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    uom_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("1.000000")
    )
    received_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_reported_accepted_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    source_reported_rejected_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    lot_batch_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP 3 — QUALITY CANONICAL TABLES (2 TABLES — QMS AUTHORITATIVE)
# ═════════════════════════════════════════════════════════════════════════════


class QualityInspection(Base):
    __tablename__ = "quality_inspections"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_quality_inspections_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_quality_inspections_org_src_ext",
        ),
        UniqueConstraint(
            "organization_id",
            "inspection_lot_number",
            name="uq_quality_inspections_org_lot",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_qms_insp_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_qms_insp_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_qms_insp_org_grn",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_line_id"],
            ["goods_receipt_lines.organization_id", "goods_receipt_lines.id"],
            name="fk_qms_insp_org_grn_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_qms_insp_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "certificate_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_qms_insp_org_cert_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supersedes_inspection_id"],
            ["quality_inspections.organization_id", "quality_inspections.id"],
            name="fk_qms_insp_org_supersedes",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_qms_insp_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_qms_insp_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "disposition IN ('PENDING_INSPECTION', 'PASSED', 'QUALITY_HOLD', 'INSPECTION_FAILED', 'SUPERSEDED')",
            name="ck_qms_insp_disposition",
        ),
        CheckConstraint(
            "inspected_qty >= 0 AND accepted_qty >= 0 AND rejected_qty >= 0 AND (accepted_qty + rejected_qty) <= inspected_qty",
            name="ck_qms_insp_qty_bounds",
        ),
        CheckConstraint(
            "supersedes_inspection_id IS NULL OR supersedes_inspection_id <> id",
            name="ck_qms_insp_no_self_supersede",
        ),
        Index(
            "ix_qms_insp_org_grn_latest",
            "organization_id",
            "goods_receipt_id",
            "is_latest",
            "inspection_date",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    goods_receipt_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    goods_receipt_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    certificate_document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    supersedes_inspection_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    inspection_lot_number: Mapped[str] = mapped_column(String(100), nullable=False)
    material_sku: Mapped[str] = mapped_column(String(100), nullable=False)
    source_uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    inspected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    accepted_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    rejected_qty: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    measured_spec: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    required_spec: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    inspector_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    inspection_date: Mapped[date] = mapped_column(Date, nullable=False)
    disposition: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_INSPECTION")
    certificate_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class NonConformanceReport(Base):
    __tablename__ = "non_conformance_reports"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_ncrs_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_ncrs_org_src_ext",
        ),
        UniqueConstraint("organization_id", "ncr_number", name="uq_ncrs_org_number"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_ncr_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ncr_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_ncr_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_ncr_org_grn",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "quality_inspection_id"],
            ["quality_inspections.organization_id", "quality_inspections.id"],
            name="fk_ncr_org_inspection",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_ncr_org_plant",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "linked_case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_ncr_org_case",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ncr_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_ncr_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_ncr_severity",
        ),
        CheckConstraint(
            "ncr_status IN ('OPEN', 'UNDER_INVESTIGATION', 'AWAITING_SUPPLIER', 'CAPA_IN_PROGRESS', 'RESOLVED', 'CLOSED')",
            name="ck_ncr_status",
        ),
        CheckConstraint("rejected_qty >= 0", name="ck_ncr_rejected_nonneg"),
        CheckConstraint("source_estimated_scrap_amount >= 0", name="ck_ncr_scrap_nonneg"),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_ncr_currency_iso4217"),
        Index("ix_ncrs_org_po", "organization_id", "purchase_order_id"),
        Index("ix_ncrs_org_inspection", "organization_id", "quality_inspection_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    goods_receipt_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    quality_inspection_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    linked_case_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ncr_number: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="HIGH")
    defect_category: Mapped[str] = mapped_column(String(100), nullable=False)
    defect_details: Mapped[str] = mapped_column(Text, nullable=False)
    uom: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    rejected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    source_estimated_scrap_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    ncr_status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    opened_date: Mapped[date] = mapped_column(Date, nullable=False)
    closed_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP 4 — FINANCE CANONICAL TABLES (3 TABLES — ERP / AP AUTHORITATIVE)
# ═════════════════════════════════════════════════════════════════════════════


class SupplierInvoice(Base):
    """Unified AP invoice, credit note, and debit note ledger (Approved Decision D1)."""

    __tablename__ = "supplier_invoices"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_supplier_invoices_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_supplier_invoices_org_src_ext",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_inv_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_inv_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_inv_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_inv_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_inv_org_ses",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "related_invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_inv_org_related_inv",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_inv_org_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_inv_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_inv_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "document_type IN ('INVOICE', 'CREDIT_NOTE', 'DEBIT_NOTE')",
            name="ck_inv_document_type",
        ),
        CheckConstraint(
            "source_invoice_status IN ('POSTED', 'MATCHED', 'EXCEPTION_FLAGGED', 'DISPUTED', 'APPROVED', 'VOIDED', 'CANCELLED')",
            name="ck_inv_source_status",
        ),
        CheckConstraint(
            "source_payment_status IN ('UNPAID', 'PAYMENT_SCHEDULED', 'PAYMENT_HELD', 'PARTIALLY_PAID', 'PAID', 'CANCELLED')",
            name="ck_inv_payment_status",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_inv_currency_iso4217"),
        CheckConstraint(
            "(document_type IN ('INVOICE', 'DEBIT_NOTE') AND signed_subtotal_amount >= 0 AND signed_tax_amount >= 0 AND signed_total_amount >= 0) "
            "OR (document_type = 'CREDIT_NOTE' AND signed_subtotal_amount <= 0 AND signed_tax_amount <= 0 AND signed_total_amount <= 0)",
            name="ck_inv_signed_convention",
        ),
        CheckConstraint(
            "signed_total_amount = signed_subtotal_amount + signed_tax_amount + rounding_adjustment_amount",
            name="ck_inv_header_balance",
        ),
        CheckConstraint(
            "related_invoice_id IS NULL OR related_invoice_id <> id",
            name="ck_inv_related_not_self",
        ),
        CheckConstraint(
            "(document_type = 'INVOICE' AND related_invoice_id IS NULL) OR (document_type IN ('CREDIT_NOTE', 'DEBIT_NOTE'))",
            name="ck_inv_related_only_memo",
        ),
        CheckConstraint(
            "invoice_domain IN ('GOODS', 'SERVICE', 'MIXED')",
            name="ck_inv_domain",
        ),
        CheckConstraint(
            "service_period_end IS NULL OR service_period_start IS NULL OR service_period_end >= service_period_start",
            name="ck_inv_service_period_bounds",
        ),
        Index("ix_invoices_org_po", "organization_id", "purchase_order_id"),
        Index(
            "ix_invoices_org_wo",
            "organization_id",
            "work_order_id",
            postgresql_where=text("work_order_id IS NOT NULL"),
        ),
        Index(
            "ix_invoices_org_ses",
            "organization_id",
            "service_entry_sheet_id",
            postgresql_where=text("service_entry_sheet_id IS NOT NULL"),
        ),
        Index(
            "ix_invoices_org_related",
            "organization_id",
            "related_invoice_id",
            postgresql_where=text("related_invoice_id IS NOT NULL"),
        ),
        Index("ix_invoices_org_supplier_num", "organization_id", "supplier_id", "invoice_number"),
        Index("ix_invoices_org_dup_fp", "organization_id", "duplicate_fingerprint"),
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
    related_invoice_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    invoice_number: Mapped[str] = mapped_column(String(120), nullable=False)
    document_type: Mapped[str] = mapped_column(String(24), nullable=False, default="INVOICE")
    invoice_domain: Mapped[str] = mapped_column(String(16), nullable=False, default="GOODS")
    po_number_ref: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    grn_number_ref: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    service_period_start: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    service_period_end: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    # Verbatim source-reported currency & figures (NEVER sign-flipped)
    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    source_subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    source_total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    # Normalized ISO-4217 currency & accounting-signed amounts
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    signed_subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    signed_tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    rounding_adjustment_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    signed_total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    source_invoice_status: Mapped[str] = mapped_column(String(48), nullable=False, default="POSTED")
    source_payment_status: Mapped[str] = mapped_column(String(48), nullable=False, default="UNPAID")
    duplicate_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class SupplierInvoiceLine(Base):
    __tablename__ = "supplier_invoice_lines"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_invoice_lines_org_id"),
        UniqueConstraint(
            "organization_id",
            "invoice_id",
            "line_number",
            name="uq_invoice_lines_org_inv_linenum",
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_inv_lines_org_invoice",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_inv_lines_org_po_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_line_id"],
            ["goods_receipt_lines.organization_id", "goods_receipt_lines.id"],
            name="fk_inv_lines_org_grn_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_line_id"],
            ["service_entry_lines.organization_id", "service_entry_lines.id"],
            name="fk_inv_lines_org_ses_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "milestone_id"],
            ["service_milestones.organization_id", "service_milestones.id"],
            name="fk_inv_lines_org_milestone",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "rate_card_id"],
            ["service_rate_cards.organization_id", "service_rate_cards.id"],
            name="fk_inv_lines_org_rate_card",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "charge_type IN ('GOODS', 'SERVICE', 'SURCHARGE', 'FREIGHT', 'TAX_ADJUSTMENT', 'CREDIT_ADJUSTMENT', 'OTHER')",
            name="ck_inv_lines_charge_type",
        ),
        CheckConstraint("billed_qty >= 0", name="ck_inv_lines_qty_nonneg"),
        CheckConstraint("billed_unit_price >= 0", name="ck_inv_lines_price_nonneg"),
        CheckConstraint("uom_conversion_factor > 0", name="ck_inv_lines_uom_factor_pos"),
        CheckConstraint(
            "tax_rate_pct IS NULL OR (tax_rate_pct >= 0 AND tax_rate_pct <= 100)",
            name="ck_inv_lines_tax_rate_bounds",
        ),
        CheckConstraint(
            "signed_line_total = signed_line_subtotal + signed_tax_amount",
            name="ck_inv_lines_balance",
        ),
        Index("ix_invoice_lines_org_po_line", "organization_id", "purchase_order_line_id"),
        Index("ix_invoice_lines_org_grn_line", "organization_id", "goods_receipt_line_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    invoice_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    purchase_order_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    goods_receipt_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    milestone_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    rate_card_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    external_line_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    charge_type: Mapped[str] = mapped_column(String(32), nullable=False, default="GOODS")
    material_sku: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    source_uom: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    uom: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    uom_conversion_factor: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal("1.000000")
    )
    billed_qty: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    billed_unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tax_rate_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 4), nullable=True)
    source_line_subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    source_line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    signed_line_subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    signed_tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    signed_line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class PaymentReference(Base):
    __tablename__ = "payment_references"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_payment_refs_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_payment_refs_org_src_ext",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_pay_ref_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_pay_ref_org_invoice",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_pay_ref_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_pay_ref_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint(
            "payment_status IN ('SCHEDULED', 'HELD', 'PROCESSING', 'PAID', 'REVERSED', 'CANCELLED')",
            name="ck_pay_ref_status",
        ),
        CheckConstraint("paid_amount >= 0", name="ck_pay_ref_amount_nonneg"),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_pay_ref_currency_iso4217"),
        Index("ix_payment_refs_org_invoice", "organization_id", "invoice_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    invoice_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    payment_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    payment_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(48), nullable=False, default="ACH")
    payment_status: Mapped[str] = mapped_column(String(32), nullable=False, default="SCHEDULED")
    bank_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP 5 — COMMUNICATIONS CANONICAL TABLES (2 TABLES — EMAIL AUTHORITATIVE)
# ═════════════════════════════════════════════════════════════════════════════


class SupplierEmailMessage(Base):
    __tablename__ = "supplier_email_messages"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_email_messages_org_id"),
        UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_email_messages_org_src_ext",
        ),
        UniqueConstraint("organization_id", "email_code", name="uq_email_messages_org_code"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_email_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_email_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_email_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_email_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "linked_case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_email_org_case",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_email_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_email_org_event",
            ondelete="SET NULL",
        ),
        CheckConstraint("folder IN ('INBOX', 'SENT', 'ARCHIVED')", name="ck_email_folder"),
        CheckConstraint(
            "evidence_relation IN ('UNCLASSIFIED', 'SUPPORTS_CONTRACT', 'CONTRADICTS_CONTRACT', 'CLARIFICATION', 'INFORMATIONAL')",
            name="ck_email_evidence_relation",
        ),
        Index(
            "ix_email_org_thread_sent",
            "organization_id",
            "source_system_id",
            "external_thread_id",
            "sent_at",
        ),
        Index("ix_email_org_po", "organization_id", "purchase_order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    linked_case_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_system_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    email_code: Mapped[str] = mapped_column(String(64), nullable=False)
    external_thread_id: Mapped[str] = mapped_column(String(160), nullable=False)
    in_reply_to_ref: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    folder: Mapped[str] = mapped_column(String(32), nullable=False, default="INBOX")
    sender_address: Mapped[str] = mapped_column(String(255), nullable=False)
    sender_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    recipient_addresses: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    cc_addresses: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    body_preview: Mapped[str] = mapped_column(Text, nullable=False, default="")
    body_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_flagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence_relation: Mapped[str] = mapped_column(String(32), nullable=False, default="UNCLASSIFIED")
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)


class EmailAttachment(Base):
    __tablename__ = "email_attachments"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "email_message_id",
            "external_attachment_id",
            name="uq_email_attachments_org_msg_ext",
        ),
        ForeignKeyConstraint(
            ["organization_id", "email_message_id"],
            ["supplier_email_messages.organization_id", "supplier_email_messages.id"],
            name="fk_email_att_org_message",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_email_att_org_document",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "ingestion_status IN ('DISCOVERED', 'PROMOTED_TO_DMS', 'IGNORED', 'FAILED')",
            name="ck_email_att_ingestion_status",
        ),
        CheckConstraint("file_size_kb >= 0", name="ck_email_att_size_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    email_message_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_attachment_id: Mapped[str] = mapped_column(String(160), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_kb: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="s3_compatible")
    storage_bucket: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    ingestion_status: Mapped[str] = mapped_column(String(32), nullable=False, default="DISCOVERED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ═════════════════════════════════════════════════════════════════════════════
# GROUP 6 — CROSS-SYSTEM CORRELATION TABLE (1 TABLE — SCC AUTHORITATIVE)
# ═════════════════════════════════════════════════════════════════════════════


class CorrelationLink(Base):
    """Cross-system evidence graph edge governed by allowlist CHECK + 6-point application protocol."""

    __tablename__ = "correlation_links"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "from_entity_type",
            "from_entity_id",
            "to_entity_type",
            "to_entity_id",
            "relationship_type",
            name="uq_corr_links_org_edge",
        ),
        ForeignKeyConstraint(
            ["organization_id", "anchor_po_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_corr_links_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "anchor_contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_corr_links_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "anchor_work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_corr_links_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "assurance_case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_corr_links_org_case",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_corr_links_org_verifier",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            f"from_entity_type IN ({_CORR_ENTITY_SQL}) AND to_entity_type IN ({_CORR_ENTITY_SQL})",
            name="ck_corr_links_entity_types",
        ),
        CheckConstraint(
            "relationship_type IN ('GOVERNS', 'FULFILLS', 'INSPECTS', 'REJECTS', 'BILLS', 'CREDITS', "
            "'PAYS', 'REFERENCES', 'SUPPORTS', 'CONTRADICTS', 'EXECUTES', 'CERTIFIES', 'ACCEPTS', "
            "'MEASURES', 'LOGS_TIME', 'REPORTS_INCIDENT', 'TRIGGERS_CREDIT')",
            name="ck_corr_links_relationship_type",
        ),
        CheckConstraint(
            "match_method IN ('EXACT_REF_ID', 'PO_NUMBER_MATCH', 'GRN_NUMBER_MATCH', "
            "'WO_NUMBER_MATCH', 'SES_NUMBER_MATCH', 'HUMAN_VERIFIED', 'AI_PROPOSED')",
            name="ck_corr_links_match_method",
        ),
        CheckConstraint(
            "verification_status IN ('VERIFIED', 'UNVERIFIED', 'DISPUTED', 'SUPERSEDED')",
            name="ck_corr_links_verification_status",
        ),
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="ck_corr_links_confidence_bounds",
        ),
        CheckConstraint(
            "NOT (from_entity_type = to_entity_type AND from_entity_id = to_entity_id)",
            name="ck_corr_links_no_self_loop",
        ),
        Index("ix_corr_links_org_anchor_po", "organization_id", "anchor_po_id"),
        Index(
            "ix_corr_links_org_anchor_wo",
            "organization_id",
            "anchor_work_order_id",
            postgresql_where=text("anchor_work_order_id IS NOT NULL"),
        ),
        Index("ix_corr_links_org_from", "organization_id", "from_entity_type", "from_entity_id"),
        Index("ix_corr_links_org_to", "organization_id", "to_entity_type", "to_entity_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    anchor_po_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    anchor_contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    anchor_work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    assurance_case_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    from_entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    from_entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    to_entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    to_entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(48), nullable=False)
    match_method: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("1.0000")
    )
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNVERIFIED")
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
