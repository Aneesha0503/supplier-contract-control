"""ApexERP domain data contracts (owned exclusively by ApexERP)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class ErpSupplierRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    supplier_code: str
    legal_name: str
    tax_id: str
    duns_number: str
    country: str
    address: str
    primary_contact_name: str
    primary_contact_email: str
    payment_terms: str
    default_currency: str
    assigned_plant_code: str
    status: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpPurchaseOrderLine:
    line_id: str
    line_number: int
    sku_code: str
    description: str
    uom: str
    ordered_qty: str
    unit_price: str
    line_amount: str
    currency: str
    contract_number: str
    promised_delivery_date: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpPurchaseOrder:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    po_number: str
    supplier_code: str
    contract_number: str
    contract_version_ref: str
    plant_code: str
    buyer_name: str
    order_date: str
    promised_delivery_date: str
    currency: str
    total_amount: str
    status: str
    lines: list[ErpPurchaseOrderLine]
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpGoodsReceiptLine:
    grn_line_id: str
    po_line_number: int
    sku_code: str
    uom: str
    received_qty: str
    warehouse_bin: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpGoodsReceipt:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    grn_number: str
    po_number: str
    supplier_code: str
    plant_code: str
    receipt_date: str
    delivery_note_ref: str
    received_by: str
    status: str
    lines: list[ErpGoodsReceiptLine]
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpInvoiceLine:
    invoice_line_id: str
    line_number: int
    po_line_number: int
    sku_code: str
    uom: str
    invoiced_qty: str
    unit_price: str
    line_amount: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpInvoice:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    invoice_number: str
    document_type: str  # INVOICE | CREDIT_NOTE | DEBIT_NOTE
    supplier_code: str
    po_number: str
    contract_number: str
    grn_numbers: list[str]
    related_invoice_number: Optional[str]
    invoice_date: str
    due_date: str
    currency: str
    subtotal_amount: str
    tax_amount: str
    total_amount: str
    status: str
    lines: list[ErpInvoiceLine]
    notes: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ErpPaymentRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    payment_reference: str
    invoice_number: str
    supplier_code: str
    payment_date: str
    payment_method: str
    currency: str
    paid_amount: str
    bank_trace_id: str
    status: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
