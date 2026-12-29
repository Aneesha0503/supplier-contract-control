"""Strictly Tenant-Scoped Canonical Evidence Loader (Task 2C.3).

Guarantees:
- Uses `set_rls_org_context(db, organization_id)` exclusively — NEVER calls `set_rls_bypass`.
- Loads canonical records in bounded batch queries (avoiding N+1 query patterns).
- Enforces deterministic ordering on every collection so repeated evaluations produce identical
  fingerprints and calculation outputs.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.models.canonical import (
    CorrelationLink,
    GoodsReceipt,
    GoodsReceiptLine,
    NonConformanceReport,
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
    QualityInspection,
    QuarantinedRecord,
    SupplierEmailMessage,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import (
    Contract,
    ContractVersion,
    Document,
    ExternalEntityMapping,
    Obligation,
    OrganizationSetting,
    Supplier,
)
from app.modules.assurance.temporal_authority import (
    TemporalContractAuthorityContext,
    determine_transaction_date,
    resolve_temporal_contract_authority,
)


@dataclass
class LoadedAssuranceEvidence:
    organization_id: UUID
    evaluation_scope: str  # PURCHASE_ORDER | INVOICE | PO_INVOICES
    supplier: Supplier
    contract: Optional[Contract]
    contract_versions: list[ContractVersion]
    obligations: list[Obligation]
    org_settings: OrganizationSetting
    external_mappings: list[ExternalEntityMapping]
    purchase_order: Optional[PurchaseOrder]
    po_lines: list[PurchaseOrderLine]
    goods_receipts: list[GoodsReceipt]
    grn_lines: list[GoodsReceiptLine]
    quality_inspections: list[QualityInspection]
    ncrs: list[NonConformanceReport]
    invoices: list[SupplierInvoice]
    invoice_lines: list[SupplierInvoiceLine]
    # Additional invoices for the same supplier/PO used for duplicate detection
    peer_invoices_for_duplicate_check: list[SupplierInvoice]
    payments: list[PaymentReference]
    unallocated_supplier_payments: list[PaymentReference]
    correlation_links: list[CorrelationLink]
    documents: list[Document]
    emails: list[SupplierEmailMessage]
    related_quarantined_records: list[QuarantinedRecord]
    target_invoice: Optional[SupplierInvoice] = None
    missing_po_reference: Optional[str] = None
    temporal_authority: Optional[TemporalContractAuthorityContext] = None


def compute_evidence_fingerprint(
    evidence: LoadedAssuranceEvidence, *, rule_version: str
) -> str:
    """Deterministic SHA-256 over canonical evidence identities, versions, quantities & amounts."""
    snapshot: dict[str, Any] = {
        "ruleVersion": rule_version,
        "scope": evidence.evaluation_scope,
        "organizationId": str(evidence.organization_id),
        "supplierId": str(evidence.supplier.id),
        "contractId": str(evidence.contract.id) if evidence.contract else None,
        "contractCurrency": evidence.contract.currency if evidence.contract else None,
        "contractPriceSchedule": evidence.contract.price_schedule if evidence.contract else [],
        "temporalAuthority": (
            {
                "status": evidence.temporal_authority.overall_authority_status,
                "versionId": (
                    str(evidence.temporal_authority.authoritative_version_id)
                    if evidence.temporal_authority.authoritative_version_id
                    else None
                ),
                "appliedAmendments": evidence.temporal_authority.applied_amendment_ids,
                "txDate": evidence.temporal_authority.transaction_date.isoformat(),
                "conflicts": len(evidence.temporal_authority.conflict_descriptions),
            }
            if evidence.temporal_authority is not None
            else None
        ),
        "settings": {
            "priceTol": str(evidence.org_settings.price_variance_tolerance_pct),
            "qtyTol": str(evidence.org_settings.quantity_shortfall_tolerance_pct),
        },
        "po": (
            {
                "id": str(evidence.purchase_order.id),
                "ver": evidence.purchase_order.external_version,
                "status": evidence.purchase_order.po_status,
                "ccy": evidence.purchase_order.currency,
                "total": str(evidence.purchase_order.source_total_amount),
                "contractId": (
                    str(evidence.purchase_order.contract_id)
                    if evidence.purchase_order.contract_id
                    else None
                ),
            }
            if evidence.purchase_order
            else None
        ),
        "poLines": [
            {
                "id": str(l.id),
                "ln": l.line_number,
                "sku": l.material_sku,
                "uom": l.uom,
                "qty": str(l.ordered_qty),
                "price": str(l.po_unit_price),
                "inspReq": l.inspection_required,
            }
            for l in evidence.po_lines
        ],
        "grns": [
            {"id": str(g.id), "num": g.grn_number, "status": g.receipt_status}
            for g in evidence.goods_receipts
        ],
        "grnLines": [
            {
                "id": str(gl.id),
                "grnId": str(gl.goods_receipt_id),
                "poLineId": str(gl.purchase_order_line_id),
                "uom": gl.uom,
                "qty": str(gl.received_qty),
            }
            for gl in evidence.grn_lines
        ],
        "inspections": [
            {
                "id": str(q.id),
                "grnId": str(q.goods_receipt_id),
                "grnLineId": str(q.goods_receipt_line_id) if q.goods_receipt_line_id else None,
                "sup": str(q.supersedes_inspection_id) if q.supersedes_inspection_id else None,
                "latest": q.is_latest,
                "disp": q.disposition,
                "insp": str(q.inspected_qty),
                "acc": str(q.accepted_qty),
                "rej": str(q.rejected_qty),
            }
            for q in evidence.quality_inspections
        ],
        "invoices": [
            {
                "id": str(inv.id),
                "num": inv.invoice_number,
                "type": inv.document_type,
                "ccy": inv.currency,
                "sub": str(inv.signed_subtotal_amount),
                "tax": str(inv.signed_tax_amount),
                "tot": str(inv.signed_total_amount),
                "fp": inv.duplicate_fingerprint,
                "status": inv.source_invoice_status,
                "rel": str(inv.related_invoice_id) if inv.related_invoice_id else None,
            }
            for inv in evidence.invoices
        ],
        "invoiceLines": [
            {
                "id": str(il.id),
                "invId": str(il.invoice_id),
                "poLineId": str(il.purchase_order_line_id) if il.purchase_order_line_id else None,
                "type": il.charge_type,
                "qty": str(il.billed_qty),
                "price": str(il.billed_unit_price),
                "sub": str(il.signed_line_subtotal),
                "tax": str(il.signed_tax_amount),
            }
            for il in evidence.invoice_lines
        ],
        "payments": [
            {
                "id": str(p.id),
                "invId": str(p.invoice_id) if p.invoice_id else None,
                "ref": p.payment_ref,
                "amt": str(p.paid_amount),
                "status": p.payment_status,
                "ccy": p.currency,
            }
            for p in evidence.payments
        ],
        "unallocatedPayments": [
            {
                "id": str(p.id),
                "ref": p.payment_ref,
                "amt": str(p.paid_amount),
                "status": p.payment_status,
            }
            for p in evidence.unallocated_supplier_payments
        ],
        "correlationLinks": [
            {
                "id": str(c.id),
                "rel": c.relationship_type,
                "method": c.match_method,
                "status": c.verification_status,
            }
            for c in evidence.correlation_links
        ],
        "quarantineCount": len(evidence.related_quarantined_records),
    }
    raw = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_org_settings(db: Session, organization_id: UUID) -> OrganizationSetting:
    cfg = db.execute(
        select(OrganizationSetting).where(OrganizationSetting.organization_id == organization_id)
    ).scalar_one_or_none()
    if cfg is not None:
        return cfg
    # Safe in-memory defaults if org settings row was not explicitly seeded
    return OrganizationSetting(organization_id=organization_id)


def _load_bundle(
    db: Session,
    *,
    organization_id: UUID,
    evaluation_scope: str,
    purchase_order: Optional[PurchaseOrder],
    target_invoice: Optional[SupplierInvoice] = None,
) -> LoadedAssuranceEvidence:
    """Batch-load all related canonical evidence for a PO and/or Invoice under active tenant RLS."""
    set_rls_org_context(db, organization_id)

    supplier_id = (
        purchase_order.supplier_id if purchase_order is not None else target_invoice.supplier_id  # type: ignore[union-attr]
    )
    contract_id = (
        purchase_order.contract_id
        if purchase_order is not None and purchase_order.contract_id is not None
        else (target_invoice.contract_id if target_invoice is not None else None)
    )

    supplier = db.execute(
        select(Supplier).where(
            Supplier.organization_id == organization_id,
            Supplier.id == supplier_id,
        )
    ).scalar_one()

    contract: Optional[Contract] = None
    contract_versions: list[ContractVersion] = []
    obligations: list[Obligation] = []
    if contract_id is not None:
        contract = db.execute(
            select(Contract).where(
                Contract.organization_id == organization_id,
                Contract.id == contract_id,
            )
        ).scalar_one_or_none()
        if contract is not None:
            contract_versions = list(
                db.execute(
                    select(ContractVersion)
                    .where(
                        ContractVersion.organization_id == organization_id,
                        ContractVersion.contract_id == contract.id,
                    )
                    .order_by(ContractVersion.effective_from.asc(), ContractVersion.id.asc())
                )
                .scalars()
                .all()
            )
            obligations = list(
                db.execute(
                    select(Obligation)
                    .where(
                        Obligation.organization_id == organization_id,
                        Obligation.contract_id == contract.id,
                    )
                    .order_by(Obligation.clause_ref.asc(), Obligation.id.asc())
                )
                .scalars()
                .all()
            )

    org_settings = _load_org_settings(db, organization_id)
    external_mappings = list(
        db.execute(
            select(ExternalEntityMapping)
            .where(
                ExternalEntityMapping.organization_id == organization_id,
                ExternalEntityMapping.supplier_id == supplier.id,
            )
            .order_by(ExternalEntityMapping.id.asc())
        )
        .scalars()
        .all()
    )

    po_lines: list[PurchaseOrderLine] = []
    goods_receipts: list[GoodsReceipt] = []
    grn_lines: list[GoodsReceiptLine] = []
    quality_inspections: list[QualityInspection] = []
    ncrs: list[NonConformanceReport] = []
    documents: list[Document] = []
    emails: list[SupplierEmailMessage] = []
    correlation_links: list[CorrelationLink] = []

    if purchase_order is not None:
        po_lines = list(
            db.execute(
                select(PurchaseOrderLine)
                .where(
                    PurchaseOrderLine.organization_id == organization_id,
                    PurchaseOrderLine.purchase_order_id == purchase_order.id,
                )
                .order_by(PurchaseOrderLine.line_number.asc(), PurchaseOrderLine.id.asc())
            )
            .scalars()
            .all()
        )
        goods_receipts = list(
            db.execute(
                select(GoodsReceipt)
                .where(
                    GoodsReceipt.organization_id == organization_id,
                    GoodsReceipt.purchase_order_id == purchase_order.id,
                )
                .order_by(GoodsReceipt.receipt_date.asc(), GoodsReceipt.grn_number.asc(), GoodsReceipt.id.asc())
            )
            .scalars()
            .all()
        )
        grn_ids = [g.id for g in goods_receipts]
        if grn_ids:
            grn_lines = list(
                db.execute(
                    select(GoodsReceiptLine)
                    .where(
                        GoodsReceiptLine.organization_id == organization_id,
                        GoodsReceiptLine.goods_receipt_id.in_(grn_ids),
                    )
                    .order_by(GoodsReceiptLine.goods_receipt_id.asc(), GoodsReceiptLine.line_number.asc(), GoodsReceiptLine.id.asc())
                )
                .scalars()
                .all()
            )
        quality_inspections = list(
            db.execute(
                select(QualityInspection)
                .where(
                    QualityInspection.organization_id == organization_id,
                    QualityInspection.purchase_order_id == purchase_order.id,
                )
                .order_by(
                    QualityInspection.inspection_date.asc(),
                    QualityInspection.first_seen_at.asc(),
                    QualityInspection.id.asc(),
                )
            )
            .scalars()
            .all()
        )
        ncrs = list(
            db.execute(
                select(NonConformanceReport)
                .where(
                    NonConformanceReport.organization_id == organization_id,
                    NonConformanceReport.purchase_order_id == purchase_order.id,
                )
                .order_by(NonConformanceReport.opened_date.asc(), NonConformanceReport.id.asc())
            )
            .scalars()
            .all()
        )
        documents = list(
            db.execute(
                select(Document)
                .where(
                    Document.organization_id == organization_id,
                    or_(
                        Document.purchase_order_id == purchase_order.id,
                        Document.contract_id == contract_id if contract_id else False,
                    ),
                )
                .order_by(Document.uploaded_at.asc(), Document.id.asc())
            )
            .scalars()
            .all()
        )
        emails = list(
            db.execute(
                select(SupplierEmailMessage)
                .where(
                    SupplierEmailMessage.organization_id == organization_id,
                    SupplierEmailMessage.purchase_order_id == purchase_order.id,
                )
                .order_by(SupplierEmailMessage.sent_at.asc(), SupplierEmailMessage.id.asc())
            )
            .scalars()
            .all()
        )
        correlation_links = list(
            db.execute(
                select(CorrelationLink)
                .where(
                    CorrelationLink.organization_id == organization_id,
                    or_(
                        CorrelationLink.anchor_po_id == purchase_order.id,
                        CorrelationLink.from_entity_id == purchase_order.id,
                        CorrelationLink.to_entity_id == purchase_order.id,
                    ),
                )
                .order_by(CorrelationLink.created_at.asc(), CorrelationLink.id.asc())
            )
            .scalars()
            .all()
        )

    # Load invoices according to scope
    if target_invoice is not None:
        # Target invoice + any credit/debit memos pointing to it
        related_memos = list(
            db.execute(
                select(SupplierInvoice)
                .where(
                    SupplierInvoice.organization_id == organization_id,
                    SupplierInvoice.related_invoice_id == target_invoice.id,
                )
                .order_by(SupplierInvoice.invoice_date.asc(), SupplierInvoice.first_seen_at.asc(), SupplierInvoice.id.asc())
            )
            .scalars()
            .all()
        )
        invoices = [target_invoice, *related_memos]
        # Also load peer invoices for the same supplier to detect duplicates accurately
        peer_invoices = list(
            db.execute(
                select(SupplierInvoice)
                .where(
                    SupplierInvoice.organization_id == organization_id,
                    SupplierInvoice.supplier_id == supplier.id,
                )
                .order_by(SupplierInvoice.invoice_date.asc(), SupplierInvoice.first_seen_at.asc(), SupplierInvoice.id.asc())
            )
            .scalars()
            .all()
        )
    elif purchase_order is not None:
        invoices = list(
            db.execute(
                select(SupplierInvoice)
                .where(
                    SupplierInvoice.organization_id == organization_id,
                    SupplierInvoice.purchase_order_id == purchase_order.id,
                )
                .order_by(SupplierInvoice.invoice_date.asc(), SupplierInvoice.first_seen_at.asc(), SupplierInvoice.id.asc())
            )
            .scalars()
            .all()
        )
        peer_invoices = list(invoices)
    else:
        invoices = []
        peer_invoices = []

    inv_ids = [inv.id for inv in invoices]
    invoice_lines: list[SupplierInvoiceLine] = []
    payments: list[PaymentReference] = []
    if inv_ids:
        invoice_lines = list(
            db.execute(
                select(SupplierInvoiceLine)
                .where(
                    SupplierInvoiceLine.organization_id == organization_id,
                    SupplierInvoiceLine.invoice_id.in_(inv_ids),
                )
                .order_by(SupplierInvoiceLine.invoice_id.asc(), SupplierInvoiceLine.line_number.asc(), SupplierInvoiceLine.id.asc())
            )
            .scalars()
            .all()
        )
        payments = list(
            db.execute(
                select(PaymentReference)
                .where(
                    PaymentReference.organization_id == organization_id,
                    PaymentReference.invoice_id.in_(inv_ids),
                )
                .order_by(PaymentReference.first_seen_at.asc(), PaymentReference.id.asc())
            )
            .scalars()
            .all()
        )

    unallocated_payments = list(
        db.execute(
            select(PaymentReference)
            .where(
                PaymentReference.organization_id == organization_id,
                PaymentReference.supplier_id == supplier.id,
                PaymentReference.invoice_id.is_(None),
            )
            .order_by(PaymentReference.first_seen_at.asc(), PaymentReference.id.asc())
        )
        .scalars()
        .all()
    )

    # Check open quarantined records referencing this PO or supplier (surfaces integration/data issues)
    q_stmt = (
        select(QuarantinedRecord)
        .where(
            QuarantinedRecord.organization_id == organization_id,
            QuarantinedRecord.resolution_status.in_(("OPEN", "MAPPED_PENDING_REPLAY")),
        )
        .order_by(QuarantinedRecord.created_at.asc(), QuarantinedRecord.id.asc())
        .limit(100)
    )
    all_open_q = list(db.execute(q_stmt).scalars().all())
    po_num_upper = purchase_order.po_number.upper() if purchase_order else (
        (target_invoice.po_number_ref or "").upper() if target_invoice else ""
    )
    related_q = [
        q
        for q in all_open_q
        if (po_num_upper and str(q.raw_payload.get("poNumber") or "").upper() == po_num_upper)
        or (q.resolved_supplier_id == supplier.id)
    ]

    missing_po_ref = None
    if purchase_order is None and target_invoice is not None and target_invoice.po_number_ref:
        missing_po_ref = target_invoice.po_number_ref

    temporal_authority: Optional[TemporalContractAuthorityContext] = None
    if contract is not None:
        tx_date, tx_date_source = determine_transaction_date(
            purchase_order=purchase_order,
            target_invoice=target_invoice,
            invoices=invoices,
        )
        temporal_authority = resolve_temporal_contract_authority(
            db,
            organization_id=organization_id,
            contract=contract,
            transaction_date=tx_date,
            transaction_date_source=tx_date_source,
        )

    return LoadedAssuranceEvidence(
        organization_id=organization_id,
        evaluation_scope=evaluation_scope,
        supplier=supplier,
        contract=contract,
        contract_versions=contract_versions,
        obligations=obligations,
        org_settings=org_settings,
        external_mappings=external_mappings,
        purchase_order=purchase_order,
        po_lines=po_lines,
        goods_receipts=goods_receipts,
        grn_lines=grn_lines,
        quality_inspections=quality_inspections,
        ncrs=ncrs,
        invoices=invoices,
        invoice_lines=invoice_lines,
        peer_invoices_for_duplicate_check=peer_invoices,
        payments=payments,
        unallocated_supplier_payments=unallocated_payments,
        correlation_links=correlation_links,
        documents=documents,
        emails=emails,
        related_quarantined_records=related_q,
        target_invoice=target_invoice,
        missing_po_reference=missing_po_ref,
        temporal_authority=temporal_authority,
    )


def load_evidence_for_purchase_order(
    db: Session,
    *,
    organization_id: UUID,
    po_id: UUID,
    evaluation_scope: str = "PURCHASE_ORDER",
) -> LoadedAssuranceEvidence:
    set_rls_org_context(db, organization_id)
    po = db.execute(
        select(PurchaseOrder).where(
            PurchaseOrder.organization_id == organization_id,
            PurchaseOrder.id == po_id,
        )
    ).scalar_one_or_none()
    if po is None:
        raise ApiException(
            status_code=404,
            code="PURCHASE_ORDER_NOT_FOUND",
            message=f"Purchase order '{po_id}' was not found in your organization.",
        )
    return _load_bundle(
        db,
        organization_id=organization_id,
        evaluation_scope=evaluation_scope,
        purchase_order=po,
        target_invoice=None,
    )


def load_evidence_for_invoice(
    db: Session,
    *,
    organization_id: UUID,
    invoice_id: UUID,
) -> LoadedAssuranceEvidence:
    set_rls_org_context(db, organization_id)
    inv = db.execute(
        select(SupplierInvoice).where(
            SupplierInvoice.organization_id == organization_id,
            SupplierInvoice.id == invoice_id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_INVOICE_NOT_FOUND",
            message=f"Supplier invoice '{invoice_id}' was not found in your organization.",
        )

    po: Optional[PurchaseOrder] = None
    if inv.purchase_order_id is not None:
        po = db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == organization_id,
                PurchaseOrder.id == inv.purchase_order_id,
            )
        ).scalar_one_or_none()

    return _load_bundle(
        db,
        organization_id=organization_id,
        evaluation_scope="INVOICE",
        purchase_order=po,
        target_invoice=inv,
    )
