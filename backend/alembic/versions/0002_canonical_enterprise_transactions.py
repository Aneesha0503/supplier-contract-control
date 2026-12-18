"""Task 2B — Canonical Enterprise Transaction Schema (18 Tables, 3 Additive Extensions, ISO-4217, RLS, Immutability Trigger).

Revision ID: 0002_canonical_transactions
Revises: 0001_milestone_1_foundation
Create Date: 2026-12-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_canonical_transactions"
down_revision: Union[str, None] = "0001_milestone_1_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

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
)


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def _iso_4217_sql(col: str) -> str:
    quoted = ", ".join(f"'{code}'" for code in ISO_4217_CURRENCY_CODES)
    return f"{col} IN ({quoted})"


def _corr_entity_sql() -> str:
    quoted = ", ".join(f"'{e}'" for e in CORRELATION_ENTITY_TYPES)
    return f"from_entity_type IN ({quoted}) AND to_entity_type IN ({quoted})"


def upgrade() -> None:
    # ═════════════════════════════════════════════════════════════════════════
    # STEP 1 — INTEGRATION & INGESTION CONTROL PLANE (6 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "source_systems",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("system_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("domain_type", sa.String(length=32), nullable=False),
        sa.Column("vendor_type", sa.String(length=64), nullable=False),
        sa.Column("integration_mode", sa.String(length=32), nullable=False, server_default="SIMULATED"),
        sa.Column("external_tenant_ref", sa.String(length=120), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("connection_status", sa.String(length=32), nullable=False, server_default="CONNECTED"),
        sa.Column("sync_schedule", sa.String(length=64), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("config_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_source_systems_org_id"),
        sa.UniqueConstraint("organization_id", "system_code", name="uq_source_systems_org_code"),
        sa.CheckConstraint(
            "domain_type IN ('ERP', 'QMS', 'EMAIL', 'DMS', 'CLM', 'WMS', 'CMMS')",
            name="ck_source_systems_domain_type",
        ),
        sa.CheckConstraint(
            "integration_mode IN ('SIMULATED', 'REST_API', 'WEBHOOK', 'POLLING', 'SFTP', 'MANUAL_IMPORT')",
            name="ck_source_systems_integration_mode",
        ),
        sa.CheckConstraint(
            "connection_status IN ('CONNECTED', 'DEGRADED', 'DISCONNECTED', 'CREDENTIAL_EXPIRED', 'DISABLED')",
            name="ck_source_systems_connection_status",
        ),
    )
    op.create_index("ix_source_systems_organization_id", "source_systems", ["organization_id"])
    op.create_index("ix_source_systems_org_domain", "source_systems", ["organization_id", "domain_type"])

    op.create_table(
        "external_master_mappings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("external_entity_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("legal_entity_id", sa.Uuid(), nullable=True),
        sa.Column("internal_sku_code", sa.String(length=100), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verified_by_id", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_matched_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ext_master_map_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "entity_type",
            "external_entity_id",
            name="uq_ext_master_map_org_src_type_ext",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ext_master_map_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ext_master_map_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_ext_master_map_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "legal_entity_id"],
            ["legal_entities.organization_id", "legal_entities.id"],
            name="fk_ext_master_map_org_legal_entity",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ext_master_map_org_verifier",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "entity_type IN ('CONTRACT', 'PLANT', 'LEGAL_ENTITY', 'MATERIAL_SKU')",
            name="ck_ext_master_map_entity_type",
        ),
        sa.CheckConstraint(
            "(entity_type = 'CONTRACT' AND contract_id IS NOT NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL) "
            "OR (entity_type = 'PLANT' AND plant_id IS NOT NULL AND contract_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL) "
            "OR (entity_type = 'LEGAL_ENTITY' AND legal_entity_id IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND internal_sku_code IS NULL) "
            "OR (entity_type = 'MATERIAL_SKU' AND internal_sku_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL)",
            name="ck_ext_master_map_target_arc",
        ),
    )
    op.create_index("ix_external_master_mappings_organization_id", "external_master_mappings", ["organization_id"])
    op.create_index(
        "ix_ext_master_map_org_contract",
        "external_master_mappings",
        ["organization_id", "contract_id"],
        postgresql_where=sa.text("contract_id IS NOT NULL"),
    )
    op.create_index(
        "ix_ext_master_map_org_plant",
        "external_master_mappings",
        ["organization_id", "plant_id"],
        postgresql_where=sa.text("plant_id IS NOT NULL"),
    )

    op.create_table(
        "ingestion_batches",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("batch_code", sa.String(length=64), nullable=False),
        sa.Column("ingestion_mode", sa.String(length=32), nullable=False),
        sa.Column("entity_scope", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="RUNNING"),
        sa.Column("watermark_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("watermark_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("records_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_applied", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_skipped_duplicate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_quarantined", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("initiated_by_id", sa.Uuid(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", "id", name="uq_ingestion_batches_org_id"),
        sa.UniqueConstraint("organization_id", "batch_code", name="uq_ingestion_batches_org_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ingestion_batches_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "initiated_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ingestion_batches_org_initiator",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "ingestion_mode IN ('WEBHOOK_MICROBATCH', 'SCHEDULED_POLL', 'HISTORICAL_BACKFILL', 'MANUAL_UPLOAD', 'QUARANTINE_REPLAY')",
            name="ck_ingestion_batches_mode",
        ),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'PARTIAL_SUCCESS', 'FAILED', 'CANCELLED')",
            name="ck_ingestion_batches_status",
        ),
        sa.CheckConstraint(
            "records_received >= 0 AND records_applied >= 0 AND records_skipped_duplicate >= 0 "
            "AND records_quarantined >= 0 AND records_failed >= 0",
            name="ck_ingestion_batches_counts_nonneg",
        ),
    )
    op.create_index("ix_ingestion_batches_organization_id", "ingestion_batches", ["organization_id"])
    op.create_index(
        "ix_ingestion_batches_org_src_started",
        "ingestion_batches",
        ["organization_id", "source_system_id", "started_at"],
    )

    op.create_table(
        "source_sync_checkpoints",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("source_entity_type", sa.String(length=48), nullable=False),
        sa.Column("last_watermark_ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_cursor_token", sa.String(length=512), nullable=True),
        sa.Column("last_batch_id", sa.Uuid(), nullable=True),
        sa.Column("last_successful_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_sync_checkpoints_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "source_entity_type",
            name="uq_sync_checkpoints_org_src_entity",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_sync_checkpoints_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "last_batch_id"],
            ["ingestion_batches.organization_id", "ingestion_batches.id"],
            name="fk_sync_checkpoints_org_batch",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("consecutive_failures >= 0", name="ck_sync_checkpoints_failures_nonneg"),
    )
    op.create_index("ix_source_sync_checkpoints_organization_id", "source_sync_checkpoints", ["organization_id"])

    op.create_table(
        "ingestion_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_event_id", sa.String(length=160), nullable=False),
        sa.Column("source_entity_type", sa.String(length=48), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("raw_payload", _json_type(), nullable=False),
        sa.Column("source_occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="RECEIVED"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", "id", name="uq_ingestion_events_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_event_id",
            name="uq_ingestion_events_org_src_evt",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ingestion_events_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "batch_id"],
            ["ingestion_batches.organization_id", "ingestion_batches.id"],
            name="fk_ingestion_events_org_batch",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "processing_status IN ('RECEIVED', 'PROCESSING', 'PROCESSED', 'DUPLICATE_IGNORED', 'QUARANTINED', 'FAILED')",
            name="ck_ingestion_events_status",
        ),
        sa.CheckConstraint("retry_count >= 0", name="ck_ingestion_events_retry_nonneg"),
    )
    op.create_index("ix_ingestion_events_organization_id", "ingestion_events", ["organization_id"])
    op.create_index(
        "ix_ingestion_events_org_status_retry",
        "ingestion_events",
        ["organization_id", "processing_status", "next_retry_at"],
    )
    op.create_index(
        "ix_ingestion_events_org_src_rec",
        "ingestion_events",
        ["organization_id", "source_system_id", "source_entity_type", "external_record_id"],
    )

    op.create_table(
        "quarantined_records",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("ingestion_event_id", sa.Uuid(), nullable=True),
        sa.Column("source_entity_type", sa.String(length=48), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("quarantine_reason_code", sa.String(length=64), nullable=False),
        sa.Column("reason_detail", sa.Text(), nullable=False),
        sa.Column("validation_errors", _json_type(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("raw_payload", _json_type(), nullable=False),
        sa.Column("resolution_status", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column("resolved_supplier_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_contract_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_by_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reprocessed_batch_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "id", name="uq_quarantined_records_org_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_quarantined_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingestion_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_quarantined_org_event",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "resolved_supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_quarantined_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "resolved_contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_quarantined_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "resolved_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_quarantined_org_resolver",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reprocessed_batch_id"],
            ["ingestion_batches.organization_id", "ingestion_batches.id"],
            name="fk_quarantined_org_batch",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "resolution_status IN ('OPEN', 'MAPPED_PENDING_REPLAY', 'REPROCESSED', 'SUPPRESSED')",
            name="ck_quarantined_resolution_status",
        ),
    )
    op.create_index("ix_quarantined_records_organization_id", "quarantined_records", ["organization_id"])
    op.create_index(
        "ix_quarantined_org_status",
        "quarantined_records",
        ["organization_id", "resolution_status", "created_at"],
    )

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 2 — PHASE-1 ADDITIVE EXTENSIONS ON external_entity_mappings & documents
    # ═════════════════════════════════════════════════════════════════════════
    op.add_column("external_entity_mappings", sa.Column("source_system_id", sa.Uuid(), nullable=True))
    op.add_column("external_entity_mappings", sa.Column("external_version", sa.String(length=64), nullable=True))
    op.add_column(
        "external_entity_mappings",
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("external_entity_mappings", sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "external_entity_mappings",
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_foreign_key(
        "fk_ext_mapping_org_source_sys",
        "external_entity_mappings",
        "source_systems",
        ["organization_id", "source_system_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "uq_ext_mapping_org_src_vendor",
        "external_entity_mappings",
        ["organization_id", "source_system_id", "external_vendor_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL"),
    )

    op.add_column("documents", sa.Column("source_system_id", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("external_record_id", sa.String(length=160), nullable=True))
    op.add_column("documents", sa.Column("external_version", sa.String(length=64), nullable=True))
    op.add_column(
        "documents",
        sa.Column("mime_type", sa.String(length=120), nullable=False, server_default="application/pdf"),
    )
    op.add_column(
        "documents",
        sa.Column("storage_provider", sa.String(length=32), nullable=False, server_default="s3_compatible"),
    )
    op.add_column("documents", sa.Column("storage_bucket", sa.String(length=128), nullable=True))
    op.add_column("documents", sa.Column("source_uri", sa.String(length=512), nullable=True))
    op.add_column("documents", sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "documents",
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_foreign_key(
        "fk_documents_org_source_sys",
        "documents",
        "source_systems",
        ["organization_id", "source_system_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "uq_documents_org_src_ext",
        "documents",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 3 — PROCUREMENT CANONICAL TABLES (4 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("po_number", sa.String(length=100), nullable=False),
        sa.Column("po_status", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("source_total_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("expected_delivery_date", sa.Date(), nullable=True),
        sa.Column("buyer_name", sa.String(length=200), nullable=True),
        sa.Column("payment_terms", sa.String(length=64), nullable=True),
        sa.Column("incoterms", sa.String(length=32), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_purchase_orders_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_purchase_orders_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "po_number", name="uq_purchase_orders_org_po_number"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_po_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_po_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_po_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_po_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_po_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "po_status IN ('OPEN', 'ACKNOWLEDGED', 'PARTIALLY_DELIVERED', 'DELIVERED', 'DELAYED', 'CLOSED', 'CANCELLED')",
            name="ck_po_status",
        ),
        sa.CheckConstraint("source_total_amount >= 0", name="ck_po_total_nonneg"),
        sa.CheckConstraint(_iso_4217_sql("currency"), name="ck_po_currency_iso4217"),
    )
    op.create_index("ix_purchase_orders_organization_id", "purchase_orders", ["organization_id"])
    op.create_index("ix_po_org_supplier_date", "purchase_orders", ["organization_id", "supplier_id", "order_date"])
    op.create_index("ix_po_org_contract", "purchase_orders", ["organization_id", "contract_id"])

    op.create_table(
        "purchase_order_lines",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("external_line_id", sa.String(length=120), nullable=True),
        sa.Column("material_sku", sa.String(length=100), nullable=False),
        sa.Column("material_description", sa.String(length=255), nullable=False),
        sa.Column("source_uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("uom_conversion_factor", sa.Numeric(18, 6), nullable=False, server_default="1.000000"),
        sa.Column("ordered_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("po_unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_line_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("inspection_required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("expected_delivery_date", sa.Date(), nullable=True),
        sa.Column("line_status", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_po_lines_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "purchase_order_id",
            "line_number",
            name="uq_po_lines_org_po_linenum",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_po_lines_org_po",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "line_status IN ('OPEN', 'PARTIALLY_DELIVERED', 'DELIVERED', 'CLOSED', 'CANCELLED')",
            name="ck_po_lines_status",
        ),
        sa.CheckConstraint("ordered_qty > 0", name="ck_po_lines_qty_pos"),
        sa.CheckConstraint("po_unit_price >= 0", name="ck_po_lines_price_nonneg"),
        sa.CheckConstraint("source_line_total >= 0", name="ck_po_lines_total_nonneg"),
        sa.CheckConstraint("uom_conversion_factor > 0", name="ck_po_lines_uom_factor_pos"),
        sa.CheckConstraint(_iso_4217_sql("currency"), name="ck_po_lines_currency_iso4217"),
    )
    op.create_index("ix_purchase_order_lines_organization_id", "purchase_order_lines", ["organization_id"])
    op.create_index("ix_po_lines_org_sku", "purchase_order_lines", ["organization_id", "material_sku"])

    op.create_table(
        "goods_receipts",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=False),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("grn_number", sa.String(length=100), nullable=False),
        sa.Column("po_number_ref", sa.String(length=100), nullable=False),
        sa.Column("receipt_date", sa.Date(), nullable=False),
        sa.Column("warehouse_dock", sa.String(length=120), nullable=True),
        sa.Column("delivery_note_ref", sa.String(length=120), nullable=True),
        sa.Column("carrier_ref", sa.String(length=120), nullable=True),
        sa.Column("receipt_status", sa.String(length=32), nullable=False, server_default="POSTED"),
        sa.Column("source_inspection_status", sa.String(length=32), nullable=False, server_default="PENDING_INSPECTION"),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_goods_receipts_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_goods_receipts_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "grn_number", name="uq_goods_receipts_org_grn_number"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_grn_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_grn_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_grn_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_grn_org_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_grn_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_grn_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "receipt_status IN ('POSTED', 'REVERSED', 'CANCELLED')",
            name="ck_grn_receipt_status",
        ),
        sa.CheckConstraint(
            "source_inspection_status IN ('PENDING_INSPECTION', 'PASSED', 'QUALITY_HOLD', 'INSPECTION_FAILED', 'NOT_REQUIRED')",
            name="ck_grn_source_insp_status",
        ),
    )
    op.create_index("ix_goods_receipts_organization_id", "goods_receipts", ["organization_id"])
    op.create_index("ix_grn_org_po_date", "goods_receipts", ["organization_id", "purchase_order_id", "receipt_date"])

    op.create_table(
        "goods_receipt_lines",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("goods_receipt_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_order_line_id", sa.Uuid(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("external_line_id", sa.String(length=120), nullable=True),
        sa.Column("material_sku", sa.String(length=100), nullable=False),
        sa.Column("source_uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("uom_conversion_factor", sa.Numeric(18, 6), nullable=False, server_default="1.000000"),
        sa.Column("received_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_reported_accepted_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("source_reported_rejected_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("lot_batch_number", sa.String(length=100), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_grn_lines_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "goods_receipt_id",
            "line_number",
            name="uq_grn_lines_org_grn_linenum",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_grn_lines_org_grn",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_grn_lines_org_po_line",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("received_qty > 0", name="ck_grn_lines_received_pos"),
        sa.CheckConstraint("uom_conversion_factor > 0", name="ck_grn_lines_uom_factor_pos"),
        sa.CheckConstraint(
            "source_reported_accepted_qty IS NULL OR source_reported_accepted_qty >= 0",
            name="ck_grn_lines_src_acc_nonneg",
        ),
        sa.CheckConstraint(
            "source_reported_rejected_qty IS NULL OR source_reported_rejected_qty >= 0",
            name="ck_grn_lines_src_rej_nonneg",
        ),
    )
    op.create_index("ix_goods_receipt_lines_organization_id", "goods_receipt_lines", ["organization_id"])
    op.create_index("ix_grn_lines_org_po_line", "goods_receipt_lines", ["organization_id", "purchase_order_line_id"])

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 4 — QUALITY CANONICAL TABLES (2 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "quality_inspections",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=False),
        sa.Column("goods_receipt_id", sa.Uuid(), nullable=False),
        sa.Column("goods_receipt_line_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("certificate_document_id", sa.Uuid(), nullable=True),
        sa.Column("supersedes_inspection_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("inspection_lot_number", sa.String(length=100), nullable=False),
        sa.Column("material_sku", sa.String(length=100), nullable=False),
        sa.Column("source_uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("inspected_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("accepted_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("rejected_qty", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("measured_spec", sa.String(length=255), nullable=True),
        sa.Column("required_spec", sa.String(length=255), nullable=True),
        sa.Column("inspector_name", sa.String(length=200), nullable=True),
        sa.Column("inspection_date", sa.Date(), nullable=False),
        sa.Column("disposition", sa.String(length=32), nullable=False, server_default="PENDING_INSPECTION"),
        sa.Column("certificate_ref", sa.String(length=120), nullable=True),
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_quality_inspections_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_quality_inspections_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "inspection_lot_number", name="uq_quality_inspections_org_lot"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_qms_insp_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_qms_insp_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_qms_insp_org_grn",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "goods_receipt_line_id"],
            ["goods_receipt_lines.organization_id", "goods_receipt_lines.id"],
            name="fk_qms_insp_org_grn_line",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_qms_insp_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "certificate_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_qms_insp_org_cert_doc",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supersedes_inspection_id"],
            ["quality_inspections.organization_id", "quality_inspections.id"],
            name="fk_qms_insp_org_supersedes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_qms_insp_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_qms_insp_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "disposition IN ('PENDING_INSPECTION', 'PASSED', 'QUALITY_HOLD', 'INSPECTION_FAILED', 'SUPERSEDED')",
            name="ck_qms_insp_disposition",
        ),
        sa.CheckConstraint(
            "inspected_qty >= 0 AND accepted_qty >= 0 AND rejected_qty >= 0 AND (accepted_qty + rejected_qty) <= inspected_qty",
            name="ck_qms_insp_qty_bounds",
        ),
        sa.CheckConstraint(
            "supersedes_inspection_id IS NULL OR supersedes_inspection_id <> id",
            name="ck_qms_insp_no_self_supersede",
        ),
    )
    op.create_index("ix_quality_inspections_organization_id", "quality_inspections", ["organization_id"])
    op.create_index(
        "ix_qms_insp_org_grn_latest",
        "quality_inspections",
        ["organization_id", "goods_receipt_id", "is_latest", "inspection_date"],
    )

    op.create_table(
        "non_conformance_reports",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("goods_receipt_id", sa.Uuid(), nullable=True),
        sa.Column("quality_inspection_id", sa.Uuid(), nullable=True),
        sa.Column("plant_id", sa.Uuid(), nullable=True),
        sa.Column("linked_case_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("ncr_number", sa.String(length=100), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False, server_default="HIGH"),
        sa.Column("defect_category", sa.String(length=100), nullable=False),
        sa.Column("defect_details", sa.Text(), nullable=False),
        sa.Column("uom", sa.String(length=32), nullable=False, server_default="EA"),
        sa.Column("rejected_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("source_estimated_scrap_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("ncr_status", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column("opened_date", sa.Date(), nullable=False),
        sa.Column("closed_date", sa.Date(), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_ncrs_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_ncrs_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "ncr_number", name="uq_ncrs_org_number"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_ncr_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_ncr_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_ncr_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_ncr_org_grn",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "quality_inspection_id"],
            ["quality_inspections.organization_id", "quality_inspections.id"],
            name="fk_ncr_org_inspection",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_ncr_org_plant",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "linked_case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_ncr_org_case",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ncr_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_ncr_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')", name="ck_ncr_severity"),
        sa.CheckConstraint(
            "ncr_status IN ('OPEN', 'UNDER_INVESTIGATION', 'AWAITING_SUPPLIER', 'CAPA_IN_PROGRESS', 'RESOLVED', 'CLOSED')",
            name="ck_ncr_status",
        ),
        sa.CheckConstraint("rejected_qty >= 0", name="ck_ncr_rejected_nonneg"),
        sa.CheckConstraint("source_estimated_scrap_amount >= 0", name="ck_ncr_scrap_nonneg"),
        sa.CheckConstraint(_iso_4217_sql("currency"), name="ck_ncr_currency_iso4217"),
    )
    op.create_index("ix_non_conformance_reports_organization_id", "non_conformance_reports", ["organization_id"])
    op.create_index("ix_ncrs_org_po", "non_conformance_reports", ["organization_id", "purchase_order_id"])
    op.create_index("ix_ncrs_org_inspection", "non_conformance_reports", ["organization_id", "quality_inspection_id"])

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 5 — FINANCE CANONICAL TABLES (3 NEW TABLES — D1 UNIFIED LEDGER)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "supplier_invoices",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("related_invoice_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("invoice_number", sa.String(length=120), nullable=False),
        sa.Column("document_type", sa.String(length=24), nullable=False, server_default="INVOICE"),
        sa.Column("po_number_ref", sa.String(length=100), nullable=True),
        sa.Column("grn_number_ref", sa.String(length=100), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("source_subtotal_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_total_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("signed_subtotal_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("signed_tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("rounding_adjustment_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("signed_total_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_invoice_status", sa.String(length=48), nullable=False, server_default="POSTED"),
        sa.Column("source_payment_status", sa.String(length=48), nullable=False, server_default="UNPAID"),
        sa.Column("duplicate_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_supplier_invoices_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_supplier_invoices_org_src_ext",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_inv_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_inv_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_inv_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "related_invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_inv_org_related_inv",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_inv_org_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_inv_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_inv_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "document_type IN ('INVOICE', 'CREDIT_NOTE', 'DEBIT_NOTE')",
            name="ck_inv_document_type",
        ),
        sa.CheckConstraint(
            "source_invoice_status IN ('POSTED', 'MATCHED', 'EXCEPTION_FLAGGED', 'DISPUTED', 'APPROVED', 'VOIDED', 'CANCELLED')",
            name="ck_inv_source_status",
        ),
        sa.CheckConstraint(
            "source_payment_status IN ('UNPAID', 'PAYMENT_SCHEDULED', 'PAYMENT_HELD', 'PARTIALLY_PAID', 'PAID', 'CANCELLED')",
            name="ck_inv_payment_status",
        ),
        sa.CheckConstraint(_iso_4217_sql("currency"), name="ck_inv_currency_iso4217"),
        sa.CheckConstraint(
            "(document_type IN ('INVOICE', 'DEBIT_NOTE') AND signed_subtotal_amount >= 0 AND signed_tax_amount >= 0 AND signed_total_amount >= 0) "
            "OR (document_type = 'CREDIT_NOTE' AND signed_subtotal_amount <= 0 AND signed_tax_amount <= 0 AND signed_total_amount <= 0)",
            name="ck_inv_signed_convention",
        ),
        sa.CheckConstraint(
            "signed_total_amount = signed_subtotal_amount + signed_tax_amount + rounding_adjustment_amount",
            name="ck_inv_header_balance",
        ),
        sa.CheckConstraint(
            "related_invoice_id IS NULL OR related_invoice_id <> id",
            name="ck_inv_related_not_self",
        ),
        sa.CheckConstraint(
            "(document_type = 'INVOICE' AND related_invoice_id IS NULL) OR (document_type IN ('CREDIT_NOTE', 'DEBIT_NOTE'))",
            name="ck_inv_related_only_memo",
        ),
    )
    op.create_index("ix_supplier_invoices_organization_id", "supplier_invoices", ["organization_id"])
    op.create_index("ix_invoices_org_po", "supplier_invoices", ["organization_id", "purchase_order_id"])
    op.create_index(
        "ix_invoices_org_related",
        "supplier_invoices",
        ["organization_id", "related_invoice_id"],
        postgresql_where=sa.text("related_invoice_id IS NOT NULL"),
    )
    op.create_index(
        "ix_invoices_org_supplier_num",
        "supplier_invoices",
        ["organization_id", "supplier_id", "invoice_number"],
    )
    op.create_index("ix_invoices_org_dup_fp", "supplier_invoices", ["organization_id", "duplicate_fingerprint"])

    op.create_table(
        "supplier_invoice_lines",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_order_line_id", sa.Uuid(), nullable=True),
        sa.Column("goods_receipt_line_id", sa.Uuid(), nullable=True),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("external_line_id", sa.String(length=120), nullable=True),
        sa.Column("charge_type", sa.String(length=32), nullable=False, server_default="GOODS"),
        sa.Column("material_sku", sa.String(length=100), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("source_uom", sa.String(length=32), nullable=True),
        sa.Column("uom", sa.String(length=32), nullable=True),
        sa.Column("uom_conversion_factor", sa.Numeric(18, 6), nullable=False, server_default="1.000000"),
        sa.Column("billed_qty", sa.Numeric(18, 4), nullable=False),
        sa.Column("billed_unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("tax_code", sa.String(length=32), nullable=True),
        sa.Column("tax_rate_pct", sa.Numeric(7, 4), nullable=True),
        sa.Column("source_line_subtotal", sa.Numeric(18, 4), nullable=False),
        sa.Column("source_tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("source_line_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("signed_line_subtotal", sa.Numeric(18, 4), nullable=False),
        sa.Column("signed_tax_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("signed_line_total", sa.Numeric(18, 4), nullable=False),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_invoice_lines_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "invoice_id",
            "line_number",
            name="uq_invoice_lines_org_inv_linenum",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_inv_lines_org_invoice",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_inv_lines_org_po_line",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "goods_receipt_line_id"],
            ["goods_receipt_lines.organization_id", "goods_receipt_lines.id"],
            name="fk_inv_lines_org_grn_line",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "charge_type IN ('GOODS', 'SERVICE', 'SURCHARGE', 'FREIGHT', 'TAX_ADJUSTMENT', 'CREDIT_ADJUSTMENT', 'OTHER')",
            name="ck_inv_lines_charge_type",
        ),
        sa.CheckConstraint("billed_qty >= 0", name="ck_inv_lines_qty_nonneg"),
        sa.CheckConstraint("billed_unit_price >= 0", name="ck_inv_lines_price_nonneg"),
        sa.CheckConstraint("uom_conversion_factor > 0", name="ck_inv_lines_uom_factor_pos"),
        sa.CheckConstraint(
            "tax_rate_pct IS NULL OR (tax_rate_pct >= 0 AND tax_rate_pct <= 100)",
            name="ck_inv_lines_tax_rate_bounds",
        ),
        sa.CheckConstraint(
            "signed_line_total = signed_line_subtotal + signed_tax_amount",
            name="ck_inv_lines_balance",
        ),
    )
    op.create_index("ix_supplier_invoice_lines_organization_id", "supplier_invoice_lines", ["organization_id"])
    op.create_index("ix_invoice_lines_org_po_line", "supplier_invoice_lines", ["organization_id", "purchase_order_line_id"])
    op.create_index("ix_invoice_lines_org_grn_line", "supplier_invoice_lines", ["organization_id", "goods_receipt_line_id"])

    op.create_table(
        "payment_references",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("payment_ref", sa.String(length=120), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=True),
        sa.Column("source_currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
        sa.Column("paid_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("payment_method", sa.String(length=48), nullable=False, server_default="ACH"),
        sa.Column("payment_status", sa.String(length=32), nullable=False, server_default="SCHEDULED"),
        sa.Column("bank_reference", sa.String(length=120), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_payment_refs_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_payment_refs_org_src_ext",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_pay_ref_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_pay_ref_org_invoice",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_pay_ref_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_pay_ref_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "payment_status IN ('SCHEDULED', 'HELD', 'PROCESSING', 'PAID', 'REVERSED', 'CANCELLED')",
            name="ck_pay_ref_status",
        ),
        sa.CheckConstraint("paid_amount >= 0", name="ck_pay_ref_amount_nonneg"),
        sa.CheckConstraint(_iso_4217_sql("currency"), name="ck_pay_ref_currency_iso4217"),
    )
    op.create_index("ix_payment_references_organization_id", "payment_references", ["organization_id"])
    op.create_index("ix_payment_refs_org_invoice", "payment_references", ["organization_id", "invoice_id"])

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 6 — COMMUNICATIONS CANONICAL TABLES (2 NEW TABLES)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "supplier_email_messages",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("purchase_order_id", sa.Uuid(), nullable=True),
        sa.Column("linked_case_id", sa.Uuid(), nullable=True),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("external_record_id", sa.String(length=160), nullable=False),
        sa.Column("external_version", sa.String(length=64), nullable=True),
        sa.Column("email_code", sa.String(length=64), nullable=False),
        sa.Column("external_thread_id", sa.String(length=160), nullable=False),
        sa.Column("in_reply_to_ref", sa.String(length=160), nullable=True),
        sa.Column("folder", sa.String(length=32), nullable=False, server_default="INBOX"),
        sa.Column("sender_address", sa.String(length=255), nullable=False),
        sa.Column("sender_name", sa.String(length=200), nullable=True),
        sa.Column("recipient_addresses", _json_type(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("cc_addresses", _json_type(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("subject", sa.String(length=500), nullable=False),
        sa.Column("body_preview", sa.Text(), nullable=False, server_default=""),
        sa.Column("body_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_flagged", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("evidence_relation", sa.String(length=32), nullable=False, server_default="UNCLASSIFIED"),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ingested_event_id", sa.Uuid(), nullable=True),
        sa.Column("raw_metadata", _json_type(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "id", name="uq_email_messages_org_id"),
        sa.UniqueConstraint(
            "organization_id",
            "source_system_id",
            "external_record_id",
            name="uq_email_messages_org_src_ext",
        ),
        sa.UniqueConstraint("organization_id", "email_code", name="uq_email_messages_org_code"),
        sa.ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_email_org_supplier",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_email_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_email_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "linked_case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_email_org_case",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_email_org_source_sys",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_email_org_event",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("folder IN ('INBOX', 'SENT', 'ARCHIVED')", name="ck_email_folder"),
        sa.CheckConstraint(
            "evidence_relation IN ('UNCLASSIFIED', 'SUPPORTS_CONTRACT', 'CONTRADICTS_CONTRACT', 'CLARIFICATION', 'INFORMATIONAL')",
            name="ck_email_evidence_relation",
        ),
    )
    op.create_index("ix_supplier_email_messages_organization_id", "supplier_email_messages", ["organization_id"])
    op.create_index(
        "ix_email_org_thread_sent",
        "supplier_email_messages",
        ["organization_id", "source_system_id", "external_thread_id", "sent_at"],
    )
    op.create_index("ix_email_org_po", "supplier_email_messages", ["organization_id", "purchase_order_id"])

    op.create_table(
        "email_attachments",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("email_message_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("external_attachment_id", sa.String(length=160), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("file_size_kb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sha256_digest", sa.String(length=64), nullable=False),
        sa.Column("storage_provider", sa.String(length=32), nullable=False, server_default="s3_compatible"),
        sa.Column("storage_bucket", sa.String(length=128), nullable=True),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("ingestion_status", sa.String(length=32), nullable=False, server_default="DISCOVERED"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "organization_id",
            "email_message_id",
            "external_attachment_id",
            name="uq_email_attachments_org_msg_ext",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "email_message_id"],
            ["supplier_email_messages.organization_id", "supplier_email_messages.id"],
            name="fk_email_att_org_message",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_email_att_org_document",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "ingestion_status IN ('DISCOVERED', 'PROMOTED_TO_DMS', 'IGNORED', 'FAILED')",
            name="ck_email_att_ingestion_status",
        ),
        sa.CheckConstraint("file_size_kb >= 0", name="ck_email_att_size_nonneg"),
    )
    op.create_index("ix_email_attachments_organization_id", "email_attachments", ["organization_id"])

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 7 — CROSS-SYSTEM CORRELATION TABLE (1 NEW TABLE)
    # ═════════════════════════════════════════════════════════════════════════
    op.create_table(
        "correlation_links",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("anchor_po_id", sa.Uuid(), nullable=True),
        sa.Column("anchor_contract_id", sa.Uuid(), nullable=True),
        sa.Column("assurance_case_id", sa.Uuid(), nullable=True),
        sa.Column("from_entity_type", sa.String(length=48), nullable=False),
        sa.Column("from_entity_id", sa.Uuid(), nullable=False),
        sa.Column("to_entity_type", sa.String(length=48), nullable=False),
        sa.Column("to_entity_id", sa.Uuid(), nullable=False),
        sa.Column("relationship_type", sa.String(length=48), nullable=False),
        sa.Column("match_method", sa.String(length=32), nullable=False),
        sa.Column("confidence_score", sa.Numeric(5, 4), nullable=False, server_default="1.0000"),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="UNVERIFIED"),
        sa.Column("verified_by_id", sa.Uuid(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "organization_id",
            "from_entity_type",
            "from_entity_id",
            "to_entity_type",
            "to_entity_id",
            "relationship_type",
            name="uq_corr_links_org_edge",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "anchor_po_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_corr_links_org_po",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "anchor_contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_corr_links_org_contract",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "assurance_case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_corr_links_org_case",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_corr_links_org_verifier",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(_corr_entity_sql(), name="ck_corr_links_entity_types"),
        sa.CheckConstraint(
            "relationship_type IN ('GOVERNS', 'FULFILLS', 'INSPECTS', 'REJECTS', 'BILLS', 'CREDITS', 'PAYS', 'REFERENCES', 'SUPPORTS', 'CONTRADICTS')",
            name="ck_corr_links_relationship_type",
        ),
        sa.CheckConstraint(
            "match_method IN ('EXACT_REF_ID', 'PO_NUMBER_MATCH', 'GRN_NUMBER_MATCH', 'HUMAN_VERIFIED', 'AI_PROPOSED')",
            name="ck_corr_links_match_method",
        ),
        sa.CheckConstraint(
            "verification_status IN ('VERIFIED', 'UNVERIFIED', 'DISPUTED', 'SUPERSEDED')",
            name="ck_corr_links_verification_status",
        ),
        sa.CheckConstraint("confidence_score >= 0 AND confidence_score <= 1", name="ck_corr_links_confidence_bounds"),
        sa.CheckConstraint(
            "NOT (from_entity_type = to_entity_type AND from_entity_id = to_entity_id)",
            name="ck_corr_links_no_self_loop",
        ),
    )
    op.create_index("ix_correlation_links_organization_id", "correlation_links", ["organization_id"])
    op.create_index("ix_corr_links_org_anchor_po", "correlation_links", ["organization_id", "anchor_po_id"])
    op.create_index("ix_corr_links_org_from", "correlation_links", ["organization_id", "from_entity_type", "from_entity_id"])
    op.create_index("ix_corr_links_org_to", "correlation_links", ["organization_id", "to_entity_type", "to_entity_id"])

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 8 — PHASE-2 NATIVE CANONICAL COMPOSITE FKs ON documents & evidence_items
    # ═════════════════════════════════════════════════════════════════════════
    op.add_column("documents", sa.Column("purchase_order_id", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("goods_receipt_id", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("quality_inspection_id", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("invoice_id", sa.Uuid(), nullable=True))
    op.add_column("documents", sa.Column("email_message_id", sa.Uuid(), nullable=True))

    op.create_foreign_key(
        "fk_documents_org_po",
        "documents",
        "purchase_orders",
        ["organization_id", "purchase_order_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_documents_org_grn",
        "documents",
        "goods_receipts",
        ["organization_id", "goods_receipt_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_documents_org_qms_insp",
        "documents",
        "quality_inspections",
        ["organization_id", "quality_inspection_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_documents_org_invoice",
        "documents",
        "supplier_invoices",
        ["organization_id", "invoice_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_documents_org_email",
        "documents",
        "supplier_email_messages",
        ["organization_id", "email_message_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_documents_org_po",
        "documents",
        ["organization_id", "purchase_order_id"],
        postgresql_where=sa.text("purchase_order_id IS NOT NULL"),
    )
    op.create_index(
        "ix_documents_org_grn",
        "documents",
        ["organization_id", "goods_receipt_id"],
        postgresql_where=sa.text("goods_receipt_id IS NOT NULL"),
    )
    op.create_index(
        "ix_documents_org_invoice",
        "documents",
        ["organization_id", "invoice_id"],
        postgresql_where=sa.text("invoice_id IS NOT NULL"),
    )

    op.add_column("evidence_items", sa.Column("source_system_id", sa.Uuid(), nullable=True))
    op.add_column(
        "evidence_items",
        sa.Column("evidence_role", sa.String(length=32), nullable=False, server_default="SUPPORTING"),
    )
    op.add_column("evidence_items", sa.Column("external_record_id", sa.String(length=160), nullable=True))
    op.add_column("evidence_items", sa.Column("source_snapshot", _json_type(), nullable=True))
    op.add_column("evidence_items", sa.Column("purchase_order_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("purchase_order_line_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("goods_receipt_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("goods_receipt_line_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("quality_inspection_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("ncr_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("invoice_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("invoice_line_id", sa.Uuid(), nullable=True))
    op.add_column("evidence_items", sa.Column("email_message_id", sa.Uuid(), nullable=True))

    for fk_name, target_tbl, col_name in [
        ("fk_evidence_org_source_sys", "source_systems", "source_system_id"),
        ("fk_evidence_org_po", "purchase_orders", "purchase_order_id"),
        ("fk_evidence_org_po_line", "purchase_order_lines", "purchase_order_line_id"),
        ("fk_evidence_org_grn", "goods_receipts", "goods_receipt_id"),
        ("fk_evidence_org_grn_line", "goods_receipt_lines", "goods_receipt_line_id"),
        ("fk_evidence_org_qms_insp", "quality_inspections", "quality_inspection_id"),
        ("fk_evidence_org_ncr", "non_conformance_reports", "ncr_id"),
        ("fk_evidence_org_invoice", "supplier_invoices", "invoice_id"),
        ("fk_evidence_org_invoice_line", "supplier_invoice_lines", "invoice_line_id"),
        ("fk_evidence_org_email", "supplier_email_messages", "email_message_id"),
    ]:
        op.create_foreign_key(
            fk_name,
            "evidence_items",
            target_tbl,
            ["organization_id", col_name],
            ["organization_id", "id"],
            ondelete="RESTRICT",
        )

    op.create_check_constraint(
        "ck_evidence_role_valid",
        "evidence_items",
        "evidence_role IN ('SUPPORTING', 'CONTRADICTING', 'CONTEXTUAL')",
    )
    op.create_check_constraint(
        "ck_evidence_single_canonical_target",
        "evidence_items",
        "num_nonnulls("
        "purchase_order_id, purchase_order_line_id, goods_receipt_id, goods_receipt_line_id, "
        "quality_inspection_id, ncr_id, invoice_id, invoice_line_id, email_message_id"
        ") <= 1",
    )

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 9 — POSTGRESQL HARDENING: IMMUTABILITY TRIGGER & ROW-LEVEL SECURITY
    # ═════════════════════════════════════════════════════════════════════════
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Approved Decision D3: Protect ingestion_events identity & raw payload from mutation/deletion
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_ingestion_event_mutation()
            RETURNS trigger AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'ingestion_events is append-only: DELETE operations are prohibited'
                        USING ERRCODE = '55000';
                END IF;
                IF (
                    NEW.id IS DISTINCT FROM OLD.id OR
                    NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                    NEW.source_system_id IS DISTINCT FROM OLD.source_system_id OR
                    NEW.external_event_id IS DISTINCT FROM OLD.external_event_id OR
                    NEW.source_entity_type IS DISTINCT FROM OLD.source_entity_type OR
                    NEW.external_record_id IS DISTINCT FROM OLD.external_record_id OR
                    NEW.external_version IS DISTINCT FROM OLD.external_version OR
                    NEW.event_type IS DISTINCT FROM OLD.event_type OR
                    NEW.payload_sha256 IS DISTINCT FROM OLD.payload_sha256 OR
                    NEW.raw_payload IS DISTINCT FROM OLD.raw_payload OR
                    NEW.source_occurred_at IS DISTINCT FROM OLD.source_occurred_at OR
                    NEW.received_at IS DISTINCT FROM OLD.received_at
                ) THEN
                    RAISE EXCEPTION 'ingestion_events identity and raw payload fields are immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_ingestion_events_immutable
            BEFORE UPDATE OR DELETE ON ingestion_events
            FOR EACH ROW EXECUTE FUNCTION prevent_ingestion_event_mutation();
            """
        )

        # Enforce strict multi-tenant RLS on all 18 new tenant-scoped canonical tables
        for tbl in NEW_TENANT_SCOPED_TABLES:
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
        for tbl in reversed(NEW_TENANT_SCOPED_TABLES):
            op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl};")
        op.execute("DROP TRIGGER IF EXISTS trg_ingestion_events_immutable ON ingestion_events;")
        op.execute("DROP FUNCTION IF EXISTS prevent_ingestion_event_mutation();")

    # Drop Step 8 extensions on evidence_items FIRST to release FKs to canonical tables
    op.drop_constraint("ck_evidence_single_canonical_target", "evidence_items", type_="check")
    op.drop_constraint("ck_evidence_role_valid", "evidence_items", type_="check")
    for fk_name in [
        "fk_evidence_org_email",
        "fk_evidence_org_invoice_line",
        "fk_evidence_org_invoice",
        "fk_evidence_org_ncr",
        "fk_evidence_org_qms_insp",
        "fk_evidence_org_grn_line",
        "fk_evidence_org_grn",
        "fk_evidence_org_po_line",
        "fk_evidence_org_po",
        "fk_evidence_org_source_sys",
    ]:
        op.drop_constraint(fk_name, "evidence_items", type_="foreignkey")
    for col_name in [
        "email_message_id",
        "invoice_line_id",
        "invoice_id",
        "ncr_id",
        "quality_inspection_id",
        "goods_receipt_line_id",
        "goods_receipt_id",
        "purchase_order_line_id",
        "purchase_order_id",
        "source_snapshot",
        "external_record_id",
        "evidence_role",
        "source_system_id",
    ]:
        op.drop_column("evidence_items", col_name)

    # Drop Step 8 native canonical FKs on documents FIRST
    op.drop_index("ix_documents_org_invoice", table_name="documents")
    op.drop_index("ix_documents_org_grn", table_name="documents")
    op.drop_index("ix_documents_org_po", table_name="documents")
    for fk_name in [
        "fk_documents_org_email",
        "fk_documents_org_invoice",
        "fk_documents_org_qms_insp",
        "fk_documents_org_grn",
        "fk_documents_org_po",
    ]:
        op.drop_constraint(fk_name, "documents", type_="foreignkey")
    for col_name in [
        "email_message_id",
        "invoice_id",
        "quality_inspection_id",
        "goods_receipt_id",
        "purchase_order_id",
    ]:
        op.drop_column("documents", col_name)

    # Drop Steps 7 -> 3 canonical tables in strict reverse dependency order
    for table in [
        "correlation_links",
        "email_attachments",
        "supplier_email_messages",
        "payment_references",
        "supplier_invoice_lines",
        "supplier_invoices",
        "non_conformance_reports",
        "quality_inspections",
        "goods_receipt_lines",
        "goods_receipts",
        "purchase_order_lines",
        "purchase_orders",
    ]:
        op.drop_table(table)

    # Drop Step 2 extensions on documents & external_entity_mappings
    op.drop_index("uq_documents_org_src_ext", table_name="documents")
    op.drop_constraint("fk_documents_org_source_sys", "documents", type_="foreignkey")
    for col_name in [
        "raw_metadata",
        "last_synced_at",
        "source_updated_at",
        "source_uri",
        "storage_bucket",
        "storage_provider",
        "mime_type",
        "external_version",
        "external_record_id",
        "source_system_id",
    ]:
        op.drop_column("documents", col_name)

    op.drop_index("uq_ext_mapping_org_src_vendor", table_name="external_entity_mappings")
    op.drop_constraint("fk_ext_mapping_org_source_sys", "external_entity_mappings", type_="foreignkey")
    for col_name in [
        "raw_metadata",
        "source_updated_at",
        "first_seen_at",
        "external_version",
        "source_system_id",
    ]:
        op.drop_column("external_entity_mappings", col_name)

    # Drop Step 1 Integration & Ingestion tables in reverse dependency order
    for table in [
        "quarantined_records",
        "ingestion_events",
        "source_sync_checkpoints",
        "ingestion_batches",
        "external_master_mappings",
        "source_systems",
    ]:
        op.drop_table(table)
