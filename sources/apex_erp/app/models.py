"""ApexERP independent SQLAlchemy 2 models (owned exclusively by apex_erp database)."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sources.shared.models import bind_common_tables


class ErpBase(DeclarativeBase):
    pass


ErpSyncEvent, ErpAccessAuditLog, ErpSeedRun = bind_common_tables(ErpBase)


class ErpSupplier(ErpBase):
    __tablename__ = "erp_suppliers"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    tax_id: Mapped[str] = mapped_column(String(64), nullable=False)
    duns_number: Mapped[str] = mapped_column(String(32), nullable=False)
    country: Mapped[str] = mapped_column(String(8), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    primary_contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    primary_contact_email: Mapped[str] = mapped_column(String(180), nullable=False)
    payment_terms: Mapped[str] = mapped_column(String(32), nullable=False)
    default_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    assigned_plant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ErpPurchaseOrder(ErpBase):
    __tablename__ = "erp_purchase_orders"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_version_ref: Mapped[str] = mapped_column(String(32), nullable=False)
    plant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    buyer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    order_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    promised_delivery_date: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    total_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ErpGoodsReceipt(ErpBase):
    __tablename__ = "erp_goods_receipts"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    grn_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    plant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    receipt_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    delivery_note_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    received_by: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ErpInvoice(ErpBase):
    __tablename__ = "erp_invoices"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    invoice_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    grn_numbers: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    related_invoice_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    invoice_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    due_date: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    subtotal_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    tax_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    total_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ErpPayment(ErpBase):
    __tablename__ = "erp_payments"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payment_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    invoice_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payment_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    payment_method: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    paid_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    bank_trace_id: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class ErpDocument(ErpBase):
    __tablename__ = "erp_documents"

    file_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_subpath: Mapped[str] = mapped_column(String(512), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
