"""Strictly Tenant-Scoped Canonical Evidence Loader for Services Assurance (Task 2D.2b).

Guarantees:
- Uses `set_rls_org_context(db, organization_id)` exclusively — NEVER calls `set_rls_bypass`.
- Loads canonical records in bounded batch queries with deterministic ordering so repeated
  evaluations produce identical SHA-256 fingerprints and calculation outputs.
- Preserves strict domain separation: NEVER reads `goods_receipts`, `goods_receipt_lines`,
  `quality_inspections`, or `non_conformance_reports`.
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
    PaymentReference,
    PurchaseOrder,
    PurchaseOrderLine,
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
    Organization,
    OrganizationSetting,
    Plant,
    Supplier,
)
from app.models.services import (
    ServiceEntryLine,
    ServiceEntrySheet,
    ServiceIncident,
    ServiceMilestone,
    ServiceRateCard,
    ServiceSlaDefinition,
    ServiceSlaMeasurement,
    ServiceTimesheet,
    ServiceWorkOrder,
)


@dataclass
class LoadedServiceEvidence:
    organization_id: UUID
    evaluation_scope: str  # SERVICE_WORK_ORDER | SERVICE_ENTRY_SHEET | SERVICE_INVOICE
    organization: Organization
    plant: Optional[Plant]
    supplier: Supplier
    contract: Optional[Contract]
    contract_versions: list[ContractVersion]
    obligations: list[Obligation]
    org_settings: OrganizationSetting
    external_mappings: list[ExternalEntityMapping]
    rate_cards: list[ServiceRateCard]
    sla_definitions: list[ServiceSlaDefinition]
    purchase_order: Optional[PurchaseOrder]
    po_lines: list[PurchaseOrderLine]
    work_order: Optional[ServiceWorkOrder]
    target_entry_sheet: Optional[ServiceEntrySheet]
    entry_sheets: list[ServiceEntrySheet]
    entry_lines: list[ServiceEntryLine]
    milestones: list[ServiceMilestone]
    timesheets: list[ServiceTimesheet]
    incidents: list[ServiceIncident]
    sla_measurements: list[ServiceSlaMeasurement]
    target_invoice: Optional[SupplierInvoice]
    invoices: list[SupplierInvoice]
    invoice_lines: list[SupplierInvoiceLine]
    peer_invoices_for_duplicate_check: list[SupplierInvoice]
    payments: list[PaymentReference]
    unallocated_supplier_payments: list[PaymentReference]
    correlation_links: list[CorrelationLink]
    documents: list[Document]
    emails: list[SupplierEmailMessage]
    related_quarantined_records: list[QuarantinedRecord]


def compute_service_evidence_fingerprint(
    evidence: LoadedServiceEvidence, *, rule_version: str
) -> str:
    """Deterministic SHA-256 over canonical service evidence identities, versions, quantities & dates."""
    snapshot: dict[str, Any] = {
        "ruleVersion": rule_version,
        "scope": evidence.evaluation_scope,
        "organizationId": str(evidence.organization_id),
        "orgTz": evidence.organization.default_timezone,
        "plantId": str(evidence.plant.id) if evidence.plant else None,
        "plantTz": evidence.plant.timezone if evidence.plant else None,
        "supplierId": str(evidence.supplier.id),
        "contractId": str(evidence.contract.id) if evidence.contract else None,
        "contractCurrency": evidence.contract.currency if evidence.contract else None,
        "contractStatus": evidence.contract.status if evidence.contract else None,
        "contractEff": str(evidence.contract.effective_date) if evidence.contract else None,
        "contractExp": str(evidence.contract.expiration_date) if evidence.contract else None,
        "contractPriceSchedule": evidence.contract.price_schedule if evidence.contract else [],
        "settings": {
            "priceTol": str(evidence.org_settings.price_variance_tolerance_pct),
            "qtyTol": str(evidence.org_settings.quantity_shortfall_tolerance_pct),
        },
        "rateCards": [
            {
                "id": str(rc.id),
                "code": rc.rate_card_code,
                "svc": rc.service_code,
                "pm": rc.pricing_model,
                "unit": rc.billing_unit,
                "rate": str(rc.contracted_rate),
                "ot": str(rc.overtime_multiplier),
                "wknd": str(rc.weekend_holiday_multiplier),
                "effFrom": str(rc.effective_from),
                "effTo": str(rc.effective_to) if rc.effective_to else None,
                "state": rc.activation_state,
                "plant": str(rc.plant_id) if rc.plant_id else None,
                "ccy": rc.currency,
            }
            for rc in evidence.rate_cards
        ],
        "slaDefs": [
            {
                "id": str(sd.id),
                "code": sd.sla_code,
                "metric": sd.metric_type,
                "sev": sd.severity_scope,
                "op": sd.comparison_operator,
                "target": str(sd.target_value),
                "basis": sd.time_basis,
                "pen": sd.penalty_model,
                "ratePct": str(sd.credit_rate_pct) if sd.credit_rate_pct is not None else None,
                "fixed": str(sd.fixed_credit_amount) if sd.fixed_credit_amount is not None else None,
                "state": sd.activation_state,
                "reopenPolicy": sd.raw_metadata.get("reopenPolicy") if isinstance(sd.raw_metadata, dict) else None,
            }
            for sd in evidence.sla_definitions
        ],
        "po": (
            {
                "id": str(evidence.purchase_order.id),
                "num": evidence.purchase_order.po_number,
                "status": evidence.purchase_order.po_status,
                "ccy": evidence.purchase_order.currency,
                "total": str(evidence.purchase_order.source_total_amount),
            }
            if evidence.purchase_order
            else None
        ),
        "poLines": [
            {
                "id": str(l.id),
                "ln": l.line_number,
                "type": l.line_type,
                "svc": l.service_code,
                "sku": l.material_sku,
                "uom": l.uom,
                "qty": str(l.ordered_qty),
                "price": str(l.po_unit_price),
            }
            for l in evidence.po_lines
        ],
        "workOrder": (
            {
                "id": str(evidence.work_order.id),
                "num": evidence.work_order.work_order_number,
                "svc": evidence.work_order.service_code,
                "bm": evidence.work_order.billing_model,
                "status": evidence.work_order.work_order_status,
                "est": str(evidence.work_order.estimated_amount) if evidence.work_order.estimated_amount is not None else None,
                "ccy": evidence.work_order.currency,
                "ver": evidence.work_order.external_version,
                "schedStart": evidence.work_order.scheduled_start_at.isoformat() if evidence.work_order.scheduled_start_at else None,
                "schedEnd": evidence.work_order.scheduled_end_at.isoformat() if evidence.work_order.scheduled_end_at else None,
            }
            if evidence.work_order
            else None
        ),
        "entrySheets": [
            {
                "id": str(s.id),
                "num": s.ses_number,
                "status": s.acceptance_status,
                "latest": s.is_latest,
                "sup": str(s.supersedes_ses_id) if s.supersedes_ses_id else None,
                "ps": str(s.service_period_start),
                "pe": str(s.service_period_end),
                "cert": str(s.completion_certificate_doc_id) if s.completion_certificate_doc_id else None,
                "sub": str(s.source_submitted_amount),
                "acc": str(s.source_accepted_amount),
            }
            for s in evidence.entry_sheets
        ],
        "entryLines": [
            {
                "id": str(l.id),
                "ses": str(l.service_entry_sheet_id),
                "ln": l.line_number,
                "svc": l.service_code,
                "uom": l.uom,
                "sub": str(l.submitted_qty),
                "acc": str(l.accepted_qty),
                "rej": str(l.rejected_qty),
                "pend": str(l.pending_qty),
                "rate": str(l.source_unit_rate),
                "amt": str(l.normalized_line_amount),
            }
            for l in evidence.entry_lines
        ],
        "milestones": [
            {
                "id": str(m.id),
                "code": m.milestone_code,
                "status": m.milestone_status,
                "acc": m.acceptance_status,
                "amt": str(m.planned_amount),
                "doc": str(m.deliverable_doc_id) if m.deliverable_doc_id else None,
            }
            for m in evidence.milestones
        ],
        "timesheets": [
            {
                "id": str(t.id),
                "ref": t.timesheet_ref,
                "date": str(t.work_date),
                "reg": str(t.regular_hours),
                "ot": str(t.overtime_hours),
                "hol": str(t.holiday_hours),
                "sub": str(t.submitted_hours),
                "appr": str(t.approved_hours),
                "status": t.approval_status,
            }
            for t in evidence.timesheets
        ],
        "incidents": [
            {
                "id": str(i.id),
                "num": i.incident_number,
                "sev": i.severity,
                "status": i.incident_status,
                "open": i.opened_at.isoformat(),
                "resp": i.responded_at.isoformat() if i.responded_at else None,
                "res": i.resolved_at.isoformat() if i.resolved_at else None,
                "reopen": i.reopen_count,
                "fault": i.fault_attribution,
                "exc": str(i.excused_downtime_minutes),
                "pauses": i.raw_metadata.get("clockPauses", []),
                "reopenHist": i.raw_metadata.get("reopenHistory", []),
                "activeIvs": i.raw_metadata.get("activeIntervals", []),
                "initRes": i.raw_metadata.get("initialResolvedAt"),
            }
            for i in evidence.incidents
        ],
        "slaMeasurements": [
            {
                "id": str(m.id),
                "code": m.measurement_code,
                "defId": str(m.sla_definition_id),
                "val": str(m.measured_value),
                "res": m.source_reported_result,
                "verif": m.verification_status,
                "latest": m.is_latest,
            }
            for m in evidence.sla_measurements
        ],
        "invoices": [
            {
                "id": str(inv.id),
                "num": inv.invoice_number,
                "type": inv.document_type,
                "dom": inv.invoice_domain,
                "ccy": inv.currency,
                "sub": str(inv.signed_subtotal_amount),
                "tax": str(inv.signed_tax_amount),
                "tot": str(inv.signed_total_amount),
                "fp": inv.duplicate_fingerprint,
                "status": inv.source_invoice_status,
                "ps": str(inv.service_period_start) if inv.service_period_start else None,
                "pe": str(inv.service_period_end) if inv.service_period_end else None,
            }
            for inv in evidence.invoices
        ],
        "invoiceLines": [
            {
                "id": str(il.id),
                "inv": str(il.invoice_id),
                "ln": il.line_number,
                "ct": il.charge_type,
                "sesLine": str(il.service_entry_line_id) if il.service_entry_line_id else None,
                "ms": str(il.milestone_id) if il.milestone_id else None,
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
                "inv": str(p.invoice_id) if p.invoice_id else None,
                "ref": p.payment_ref,
                "amt": str(p.paid_amount),
                "status": p.payment_status,
                "ccy": p.currency,
                "allocMeta": p.raw_metadata.get("lineAllocations") or p.raw_metadata.get("domainAllocations") if isinstance(p.raw_metadata, dict) else None,
            }
            for p in evidence.payments
        ],
        "unallocatedPayments": [
            {"id": str(p.id), "ref": p.payment_ref, "amt": str(p.paid_amount), "status": p.payment_status}
            for p in evidence.unallocated_supplier_payments
        ],
        "correlationLinks": [
            {"id": str(c.id), "rel": c.relationship_type, "method": c.match_method, "status": c.verification_status}
            for c in evidence.correlation_links
        ],
        "quarantineIds": [str(q.id) for q in evidence.related_quarantined_records],
    }
    raw = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load_org_settings(db: Session, organization_id: UUID) -> OrganizationSetting:
    cfg = db.execute(
        select(OrganizationSetting).where(OrganizationSetting.organization_id == organization_id)
    ).scalar_one_or_none()
    return cfg if cfg is not None else OrganizationSetting(organization_id=organization_id)


def _load_service_bundle(
    db: Session,
    *,
    organization_id: UUID,
    evaluation_scope: str,
    work_order: Optional[ServiceWorkOrder] = None,
    target_entry_sheet: Optional[ServiceEntrySheet] = None,
    target_invoice: Optional[SupplierInvoice] = None,
) -> LoadedServiceEvidence:
    set_rls_org_context(db, organization_id)

    # Resolve primary work order if evaluating SES or invoice
    if work_order is None and target_entry_sheet is not None and target_entry_sheet.work_order_id:
        work_order = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == organization_id,
                ServiceWorkOrder.id == target_entry_sheet.work_order_id,
            )
        ).scalar_one_or_none()
    if work_order is None and target_invoice is not None and target_invoice.work_order_id:
        work_order = db.execute(
            select(ServiceWorkOrder).where(
                ServiceWorkOrder.organization_id == organization_id,
                ServiceWorkOrder.id == target_invoice.work_order_id,
            )
        ).scalar_one_or_none()
    if target_entry_sheet is None and target_invoice is not None and target_invoice.service_entry_sheet_id:
        target_entry_sheet = db.execute(
            select(ServiceEntrySheet).where(
                ServiceEntrySheet.organization_id == organization_id,
                ServiceEntrySheet.id == target_invoice.service_entry_sheet_id,
            )
        ).scalar_one_or_none()
        if work_order is None and target_entry_sheet is not None and target_entry_sheet.work_order_id:
            work_order = db.execute(
                select(ServiceWorkOrder).where(
                    ServiceWorkOrder.organization_id == organization_id,
                    ServiceWorkOrder.id == target_entry_sheet.work_order_id,
                )
            ).scalar_one_or_none()

    anchor = work_order or target_entry_sheet or target_invoice
    assert anchor is not None, "At least one anchor record is required"

    supplier_id = anchor.supplier_id
    contract_id = (
        (work_order.contract_id if work_order and work_order.contract_id else None)
        or (target_entry_sheet.contract_id if target_entry_sheet and target_entry_sheet.contract_id else None)
        or (target_invoice.contract_id if target_invoice and target_invoice.contract_id else None)
    )
    po_id = (
        (work_order.purchase_order_id if work_order and work_order.purchase_order_id else None)
        or (target_entry_sheet.purchase_order_id if target_entry_sheet and target_entry_sheet.purchase_order_id else None)
        or (target_invoice.purchase_order_id if target_invoice and target_invoice.purchase_order_id else None)
    )
    plant_id = (
        (work_order.plant_id if work_order and work_order.plant_id else None)
        or (target_entry_sheet.plant_id if target_entry_sheet and target_entry_sheet.plant_id else None)
    )

    organization = db.execute(
        select(Organization).where(Organization.id == organization_id)
    ).scalar_one()
    supplier = db.execute(
        select(Supplier).where(Supplier.organization_id == organization_id, Supplier.id == supplier_id)
    ).scalar_one()
    org_settings = _load_org_settings(db, organization_id)

    purchase_order: Optional[PurchaseOrder] = None
    po_lines: list[PurchaseOrderLine] = []
    if po_id is not None:
        purchase_order = db.execute(
            select(PurchaseOrder).where(PurchaseOrder.organization_id == organization_id, PurchaseOrder.id == po_id)
        ).scalar_one_or_none()
        if purchase_order is not None:
            if contract_id is None and purchase_order.contract_id is not None:
                contract_id = purchase_order.contract_id
            if plant_id is None and purchase_order.plant_id is not None:
                plant_id = purchase_order.plant_id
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

    plant: Optional[Plant] = None
    if plant_id is not None:
        plant = db.execute(
            select(Plant).where(Plant.organization_id == organization_id, Plant.id == plant_id)
        ).scalar_one_or_none()

    contract: Optional[Contract] = None
    contract_versions: list[ContractVersion] = []
    obligations: list[Obligation] = []
    rate_cards: list[ServiceRateCard] = []
    sla_definitions: list[ServiceSlaDefinition] = []
    if contract_id is not None:
        contract = db.execute(
            select(Contract).where(Contract.organization_id == organization_id, Contract.id == contract_id)
        ).scalar_one_or_none()
        if contract is not None:
            contract_versions = list(
                db.execute(
                    select(ContractVersion)
                    .where(ContractVersion.organization_id == organization_id, ContractVersion.contract_id == contract.id)
                    .order_by(ContractVersion.effective_from.asc(), ContractVersion.id.asc())
                )
                .scalars()
                .all()
            )
            obligations = list(
                db.execute(
                    select(Obligation)
                    .where(Obligation.organization_id == organization_id, Obligation.contract_id == contract.id)
                    .order_by(Obligation.clause_ref.asc(), Obligation.id.asc())
                )
                .scalars()
                .all()
            )
            rate_cards = list(
                db.execute(
                    select(ServiceRateCard)
                    .where(ServiceRateCard.organization_id == organization_id, ServiceRateCard.contract_id == contract.id)
                    .order_by(ServiceRateCard.effective_from.asc(), ServiceRateCard.rate_card_code.asc(), ServiceRateCard.id.asc())
                )
                .scalars()
                .all()
            )
            sla_definitions = list(
                db.execute(
                    select(ServiceSlaDefinition)
                    .where(ServiceSlaDefinition.organization_id == organization_id, ServiceSlaDefinition.contract_id == contract.id)
                    .order_by(ServiceSlaDefinition.sla_code.asc(), ServiceSlaDefinition.effective_from.asc(), ServiceSlaDefinition.id.asc())
                )
                .scalars()
                .all()
            )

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

    # Entry sheets
    entry_sheets: list[ServiceEntrySheet] = []
    if evaluation_scope == "SERVICE_ENTRY_SHEET" and target_entry_sheet is not None:
        entry_sheets = [target_entry_sheet]
        # Also include sibling SES on the same WO for duplicate/supersession visibility if WO exists
        if work_order is not None:
            siblings = list(
                db.execute(
                    select(ServiceEntrySheet)
                    .where(
                        ServiceEntrySheet.organization_id == organization_id,
                        ServiceEntrySheet.work_order_id == work_order.id,
                        ServiceEntrySheet.id != target_entry_sheet.id,
                    )
                    .order_by(ServiceEntrySheet.service_period_start.asc(), ServiceEntrySheet.ses_number.asc())
                )
                .scalars()
                .all()
            )
            entry_sheets = sorted(entry_sheets + siblings, key=lambda s: (s.service_period_start, s.ses_number, str(s.id)))
    elif work_order is not None:
        entry_sheets = list(
            db.execute(
                select(ServiceEntrySheet)
                .where(
                    ServiceEntrySheet.organization_id == organization_id,
                    ServiceEntrySheet.work_order_id == work_order.id,
                )
                .order_by(ServiceEntrySheet.service_period_start.asc(), ServiceEntrySheet.ses_number.asc(), ServiceEntrySheet.id.asc())
            )
            .scalars()
            .all()
        )
    elif target_entry_sheet is not None:
        entry_sheets = [target_entry_sheet]
    elif po_id is not None:
        entry_sheets = list(
            db.execute(
                select(ServiceEntrySheet)
                .where(
                    ServiceEntrySheet.organization_id == organization_id,
                    ServiceEntrySheet.purchase_order_id == po_id,
                )
                .order_by(ServiceEntrySheet.service_period_start.asc(), ServiceEntrySheet.ses_number.asc(), ServiceEntrySheet.id.asc())
            )
            .scalars()
            .all()
        )

    ses_ids = [s.id for s in entry_sheets]
    entry_lines: list[ServiceEntryLine] = []
    if ses_ids:
        entry_lines = list(
            db.execute(
                select(ServiceEntryLine)
                .where(
                    ServiceEntryLine.organization_id == organization_id,
                    ServiceEntryLine.service_entry_sheet_id.in_(ses_ids),
                )
                .order_by(ServiceEntryLine.service_entry_sheet_id.asc(), ServiceEntryLine.line_number.asc(), ServiceEntryLine.id.asc())
            )
            .scalars()
            .all()
        )

    # Milestones
    milestones: list[ServiceMilestone] = []
    if work_order is not None:
        ms_conds = [ServiceMilestone.work_order_id == work_order.id]
        if po_id is not None:
            ms_conds.append(ServiceMilestone.purchase_order_id == po_id)
        milestones = list(
            db.execute(
                select(ServiceMilestone)
                .where(ServiceMilestone.organization_id == organization_id, or_(*ms_conds))
                .order_by(ServiceMilestone.sequence_order.asc(), ServiceMilestone.milestone_code.asc())
            )
            .scalars()
            .all()
        )
    elif po_id is not None:
        milestones = list(
            db.execute(
                select(ServiceMilestone)
                .where(ServiceMilestone.organization_id == organization_id, ServiceMilestone.purchase_order_id == po_id)
                .order_by(ServiceMilestone.sequence_order.asc(), ServiceMilestone.milestone_code.asc())
            )
            .scalars()
            .all()
        )

    # Timesheets
    timesheets: list[ServiceTimesheet] = []
    ts_conds = []
    if work_order is not None:
        ts_conds.append(ServiceTimesheet.work_order_id == work_order.id)
    if ses_ids:
        ts_conds.append(ServiceTimesheet.service_entry_sheet_id.in_(ses_ids))
    if ts_conds:
        timesheets = list(
            db.execute(
                select(ServiceTimesheet)
                .where(ServiceTimesheet.organization_id == organization_id, or_(*ts_conds))
                .order_by(ServiceTimesheet.work_date.asc(), ServiceTimesheet.timesheet_ref.asc(), ServiceTimesheet.id.asc())
            )
            .scalars()
            .all()
        )

    # Incidents & SLA measurements
    incidents: list[ServiceIncident] = []
    sla_measurements: list[ServiceSlaMeasurement] = []
    if work_order is not None:
        incidents = list(
            db.execute(
                select(ServiceIncident)
                .where(ServiceIncident.organization_id == organization_id, ServiceIncident.work_order_id == work_order.id)
                .order_by(ServiceIncident.opened_at.asc(), ServiceIncident.incident_number.asc())
            )
            .scalars()
            .all()
        )
        inc_ids = [i.id for i in incidents]
        meas_conds = [ServiceSlaMeasurement.work_order_id == work_order.id]
        if inc_ids:
            meas_conds.append(ServiceSlaMeasurement.incident_id.in_(inc_ids))
        sla_measurements = list(
            db.execute(
                select(ServiceSlaMeasurement)
                .where(ServiceSlaMeasurement.organization_id == organization_id, or_(*meas_conds))
                .order_by(ServiceSlaMeasurement.period_start.asc(), ServiceSlaMeasurement.measurement_code.asc())
            )
            .scalars()
            .all()
        )

    # Invoices & lines
    invoices_map: dict[UUID, SupplierInvoice] = {}
    if target_invoice is not None:
        invoices_map[target_invoice.id] = target_invoice
    inv_conds = []
    if evaluation_scope != "SERVICE_INVOICE":
        if work_order is not None:
            inv_conds.append(SupplierInvoice.work_order_id == work_order.id)
        if ses_ids:
            inv_conds.append(SupplierInvoice.service_entry_sheet_id.in_(ses_ids))
        if po_id is not None:
            inv_conds.append(
                (SupplierInvoice.purchase_order_id == po_id)
                & (SupplierInvoice.invoice_domain.in_(("SERVICE", "MIXED")))
            )
    else:
        # Include credit/debit memos referencing target invoice
        if target_invoice is not None:
            inv_conds.append(SupplierInvoice.related_invoice_id == target_invoice.id)
    if inv_conds:
        for inv in (
            db.execute(
                select(SupplierInvoice)
                .where(SupplierInvoice.organization_id == organization_id, or_(*inv_conds))
                .order_by(SupplierInvoice.invoice_date.asc(), SupplierInvoice.invoice_number.asc(), SupplierInvoice.id.asc())
            )
            .scalars()
            .all()
        ):
            invoices_map[inv.id] = inv
    # Also fetch credit/debit notes attached to any loaded invoice
    if invoices_map:
        base_inv_ids = list(invoices_map.keys())
        for memo in (
            db.execute(
                select(SupplierInvoice).where(
                    SupplierInvoice.organization_id == organization_id,
                    SupplierInvoice.related_invoice_id.in_(base_inv_ids),
                )
            )
            .scalars()
            .all()
        ):
            invoices_map[memo.id] = memo

    invoices = sorted(invoices_map.values(), key=lambda i: (i.invoice_date, i.invoice_number, str(i.id)))
    inv_ids = [i.id for i in invoices]
    invoice_lines: list[SupplierInvoiceLine] = []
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
        # If evaluating a standalone invoice that references SES lines without header WO/SES, fetch those SES lines/headers
        ref_ses_line_ids = {il.service_entry_line_id for il in invoice_lines if il.service_entry_line_id is not None}
        loaded_ses_line_ids = {l.id for l in entry_lines}
        missing_sl_ids = ref_ses_line_ids - loaded_ses_line_ids
        if missing_sl_ids:
            extra_lines = list(
                db.execute(
                    select(ServiceEntryLine).where(
                        ServiceEntryLine.organization_id == organization_id,
                        ServiceEntryLine.id.in_(list(missing_sl_ids)),
                    )
                )
                .scalars()
                .all()
            )
            entry_lines.extend(extra_lines)
            extra_ses_ids = {l.service_entry_sheet_id for l in extra_lines} - {s.id for s in entry_sheets}
            if extra_ses_ids:
                extra_sheets = list(
                    db.execute(
                        select(ServiceEntrySheet).where(
                            ServiceEntrySheet.organization_id == organization_id,
                            ServiceEntrySheet.id.in_(list(extra_ses_ids)),
                        )
                    )
                    .scalars()
                    .all()
                )
                entry_sheets = sorted(entry_sheets + extra_sheets, key=lambda s: (s.service_period_start, s.ses_number, str(s.id)))
                ses_ids = [s.id for s in entry_sheets]

        ref_ms_ids = {il.milestone_id for il in invoice_lines if il.milestone_id is not None}
        loaded_ms_ids = {m.id for m in milestones}
        missing_ms_ids = ref_ms_ids - loaded_ms_ids
        if missing_ms_ids:
            milestones.extend(
                db.execute(
                    select(ServiceMilestone).where(
                        ServiceMilestone.organization_id == organization_id,
                        ServiceMilestone.id.in_(list(missing_ms_ids)),
                    )
                )
                .scalars()
                .all()
            )

    # Peer invoices for duplicate detection
    peer_invoices = list(
        db.execute(
            select(SupplierInvoice)
            .where(
                SupplierInvoice.organization_id == organization_id,
                SupplierInvoice.supplier_id == supplier.id,
                SupplierInvoice.document_type == "INVOICE",
                SupplierInvoice.source_invoice_status.notin_(("VOIDED", "CANCELLED")),
            )
            .order_by(SupplierInvoice.invoice_date.asc(), SupplierInvoice.invoice_number.asc(), SupplierInvoice.id.asc())
        )
        .scalars()
        .all()
    )

    # Payments & unallocated supplier payments
    payments: list[PaymentReference] = []
    if inv_ids:
        payments = list(
            db.execute(
                select(PaymentReference)
                .where(
                    PaymentReference.organization_id == organization_id,
                    PaymentReference.invoice_id.in_(inv_ids),
                )
                .order_by(PaymentReference.payment_date.asc(), PaymentReference.payment_ref.asc(), PaymentReference.id.asc())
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
                PaymentReference.payment_status.notin_(("REVERSED", "CANCELLED")),
            )
            .order_by(PaymentReference.payment_date.asc(), PaymentReference.payment_ref.asc())
        )
        .scalars()
        .all()
    )

    # Correlation links
    corr_conds = []
    if work_order is not None:
        corr_conds.append(CorrelationLink.anchor_work_order_id == work_order.id)
    if po_id is not None:
        corr_conds.append(CorrelationLink.anchor_po_id == po_id)
    if contract_id is not None:
        corr_conds.append(CorrelationLink.anchor_contract_id == contract_id)
    correlation_links: list[CorrelationLink] = []
    if corr_conds:
        correlation_links = list(
            db.execute(
                select(CorrelationLink)
                .where(CorrelationLink.organization_id == organization_id, or_(*corr_conds))
                .order_by(CorrelationLink.created_at.asc(), CorrelationLink.id.asc())
            )
            .scalars()
            .all()
        )

    # Documents
    doc_conds = []
    if work_order is not None:
        doc_conds.append(Document.work_order_id == work_order.id)
    if ses_ids:
        doc_conds.append(Document.service_entry_sheet_id.in_(ses_ids))
    if inv_ids:
        doc_conds.append(Document.invoice_id.in_(inv_ids))
    ms_ids = [m.id for m in milestones]
    if ms_ids:
        doc_conds.append(Document.milestone_id.in_(ms_ids))
    cert_ids = [s.completion_certificate_doc_id for s in entry_sheets if s.completion_certificate_doc_id]
    cert_ids += [m.deliverable_doc_id for m in milestones if m.deliverable_doc_id]
    if cert_ids:
        doc_conds.append(Document.id.in_(cert_ids))
    documents: list[Document] = []
    if doc_conds:
        documents = list(
            db.execute(
                select(Document)
                .where(Document.organization_id == organization_id, or_(*doc_conds))
                .order_by(Document.uploaded_at.asc(), Document.id.asc())
            )
            .scalars()
            .all()
        )

    # Emails
    email_conds = []
    if work_order is not None:
        email_conds.append(SupplierEmailMessage.work_order_id == work_order.id)
    if po_id is not None:
        email_conds.append(SupplierEmailMessage.purchase_order_id == po_id)
    emails: list[SupplierEmailMessage] = []
    if email_conds:
        emails = list(
            db.execute(
                select(SupplierEmailMessage)
                .where(SupplierEmailMessage.organization_id == organization_id, or_(*email_conds))
                .order_by(SupplierEmailMessage.sent_at.asc(), SupplierEmailMessage.id.asc())
            )
            .scalars()
            .all()
        )

    # Open quarantined records affecting this supplier/contract
    q_conds = [QuarantinedRecord.resolved_supplier_id == supplier.id]
    if contract_id is not None:
        q_conds.append(QuarantinedRecord.resolved_contract_id == contract_id)
    open_quarantined = list(
        db.execute(
            select(QuarantinedRecord)
            .where(
                QuarantinedRecord.organization_id == organization_id,
                QuarantinedRecord.resolution_status.in_(("OPEN", "IN_REVIEW")),
                or_(*q_conds),
            )
            .order_by(QuarantinedRecord.created_at.asc(), QuarantinedRecord.id.asc())
        )
        .scalars()
        .all()
    )

    return LoadedServiceEvidence(
        organization_id=organization_id,
        evaluation_scope=evaluation_scope,
        organization=organization,
        plant=plant,
        supplier=supplier,
        contract=contract,
        contract_versions=contract_versions,
        obligations=obligations,
        org_settings=org_settings,
        external_mappings=external_mappings,
        rate_cards=rate_cards,
        sla_definitions=sla_definitions,
        purchase_order=purchase_order,
        po_lines=po_lines,
        work_order=work_order,
        target_entry_sheet=target_entry_sheet,
        entry_sheets=entry_sheets,
        entry_lines=entry_lines,
        milestones=milestones,
        timesheets=timesheets,
        incidents=incidents,
        sla_measurements=sla_measurements,
        target_invoice=target_invoice,
        invoices=invoices,
        invoice_lines=invoice_lines,
        peer_invoices_for_duplicate_check=peer_invoices,
        payments=payments,
        unallocated_supplier_payments=unallocated_payments,
        correlation_links=correlation_links,
        documents=documents,
        emails=emails,
        related_quarantined_records=open_quarantined,
    )


def load_evidence_for_work_order(
    db: Session, *, organization_id: UUID, work_order_id: UUID
) -> LoadedServiceEvidence:
    set_rls_org_context(db, organization_id)
    wo = db.execute(
        select(ServiceWorkOrder).where(
            ServiceWorkOrder.organization_id == organization_id,
            ServiceWorkOrder.id == work_order_id,
        )
    ).scalar_one_or_none()
    if wo is None:
        raise ApiException(
            status_code=404,
            code="SERVICE_WORK_ORDER_NOT_FOUND",
            message=f"Service work order '{work_order_id}' was not found in your organization.",
        )
    return _load_service_bundle(
        db,
        organization_id=organization_id,
        evaluation_scope="SERVICE_WORK_ORDER",
        work_order=wo,
    )


def load_evidence_for_entry_sheet(
    db: Session, *, organization_id: UUID, entry_sheet_id: UUID
) -> LoadedServiceEvidence:
    set_rls_org_context(db, organization_id)
    ses = db.execute(
        select(ServiceEntrySheet).where(
            ServiceEntrySheet.organization_id == organization_id,
            ServiceEntrySheet.id == entry_sheet_id,
        )
    ).scalar_one_or_none()
    if ses is None:
        raise ApiException(
            status_code=404,
            code="SERVICE_ENTRY_SHEET_NOT_FOUND",
            message=f"Service entry sheet '{entry_sheet_id}' was not found in your organization.",
        )
    return _load_service_bundle(
        db,
        organization_id=organization_id,
        evaluation_scope="SERVICE_ENTRY_SHEET",
        target_entry_sheet=ses,
    )


def load_evidence_for_service_invoice(
    db: Session, *, organization_id: UUID, invoice_id: UUID
) -> LoadedServiceEvidence:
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
    return _load_service_bundle(
        db,
        organization_id=organization_id,
        evaluation_scope="SERVICE_INVOICE",
        target_invoice=inv,
    )
