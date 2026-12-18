"""Deterministic Service Invoice Reconciliation & Mixed Invoice Allocation (Task 2D.2b).

Evaluates ONLY `charge_type == 'SERVICE'` lines (and header-only `SERVICE` invoices) without
double-counting shared Goods+Services invoice headers.
Maintains the disjoint financial waterfall on every evaluated positive service line:
  `supported + price_discrepancy + rejected_hold + pending_hold + excess_or_unsupported + duplicate_line == billed_base`

Computes all 14 mandatory `ServiceExposureBreakdown` fields from Task 2D.2b Section 9.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
from uuid import UUID

from app.core.money import LEDGER_QUANT, ROUNDING_MODE, quantize_ledger
from app.modules.assurance.models import EvidenceRef, UnresolvedCondition, ZERO
from app.modules.assurance.services.acceptance_reconciliation import AcceptanceReconciliationOutput
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.evidence_validator import ServiceEvidenceValidationReport
from app.modules.assurance.services.rate_reconciliation import RateReconciliationOutput
from app.modules.assurance.services.schemas import (
    MixedInvoiceAllocation,
    ServiceExposureBreakdown,
    ServiceInvoiceEvaluation,
    ServiceInvoiceLineEvaluation,
)
from app.modules.assurance.services.service_calculator import (
    TraceCollector,
    clamp_nonnegative,
    multiply_qty_price,
    period_within,
    sum_decimals,
)


@dataclass
class ServiceInvoiceReconciliationOutput:
    exposure: ServiceExposureBreakdown
    invoice_evaluations: list[ServiceInvoiceEvaluation] = field(default_factory=list)
    mixed_allocations: dict[UUID, MixedInvoiceAllocation] = field(default_factory=dict)
    duplicate_invoice_count: int = 0
    duplicate_invoice_line_count: int = 0
    missing_ses_line_ref_count: int = 0
    missing_wo_ref_count: int = 0
    invoice_period_mismatch_count: int = 0
    mixed_allocation_mismatch_count: int = 0
    credit_note_mismatch_count: int = 0
    tax_discrepancy_count: int = 0
    total_tax_discrepancy: Decimal = ZERO
    unsupported_line_count: int = 0
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)


def reconcile_service_invoices(
    evidence: LoadedServiceEvidence,
    *,
    validation: ServiceEvidenceValidationReport,
    acceptance: AcceptanceReconciliationOutput,
    rates: RateReconciliationOutput,
    trace: TraceCollector,
) -> ServiceInvoiceReconciliationOutput:
    ccy = validation.governing_currency
    exp = ServiceExposureBreakdown(currency=ccy)
    out = ServiceInvoiceReconciliationOutput(exposure=exp)

    # 1. Contractual service value & 2. Authorized service commitment
    if evidence.contract is not None and evidence.contract.total_contract_value is not None:
        exp.contractual_service_value = quantize_ledger(evidence.contract.total_contract_value)

    wo = evidence.work_order
    if wo is not None and wo.estimated_amount is not None:
        exp.authorized_service_commitment = quantize_ledger(wo.estimated_amount)
    elif evidence.po_lines:
        svc_po_total = sum_decimals(
            (
                multiply_qty_price(pl.ordered_qty, pl.po_unit_price)
                for pl in evidence.po_lines
                if pl.line_type in ("SERVICE", "MIXED") or (wo and wo.purchase_order_line_id == pl.id)
            )
        )
        exp.authorized_service_commitment = svc_po_total

    # 3-6. Submitted / Accepted / Rejected / Pending service value from active SES lines
    for ln in acceptance.summary.lines:
        if ln.is_duplicate:
            continue
        r = rates.by_ses_line_id.get(ln.service_entry_line_id)
        unit_val = r.authoritative_rate if (r and r.authoritative_rate is not None) else ln.source_unit_rate
        exp.submitted_service_value += multiply_qty_price(ln.submitted_qty, unit_val)
        exp.accepted_service_value += multiply_qty_price(ln.accepted_qty, unit_val)
        exp.rejected_service_value += multiply_qty_price(ln.rejected_qty, unit_val)
        exp.pending_service_value += multiply_qty_price(ln.pending_qty, unit_val)

    # Also include accepted/pending/rejected milestone values if no SES line references that milestone
    ses_ms_ids = {ln.milestone_id for ln in acceptance.summary.lines if not ln.is_duplicate and ln.milestone_id}
    for ms in evidence.milestones:
        if ms.id in ses_ms_ids:
            continue
        amt = quantize_ledger(ms.planned_amount)
        if ms.acceptance_status == "ACCEPTED" and ms.accepted_at is not None:
            exp.accepted_service_value += amt
            exp.submitted_service_value += amt
        elif ms.acceptance_status == "REJECTED":
            exp.rejected_service_value += amt
            exp.submitted_service_value += amt
        elif ms.acceptance_status == "PENDING" and ms.milestone_status == "SUBMITTED":
            exp.pending_service_value += amt
            exp.submitted_service_value += amt

    exp.submitted_service_value = quantize_ledger(exp.submitted_service_value)
    exp.accepted_service_value = quantize_ledger(exp.accepted_service_value)
    exp.rejected_service_value = quantize_ledger(exp.rejected_service_value)
    exp.pending_service_value = quantize_ledger(exp.pending_service_value)

    # Track running remaining accepted/rejected/pending quantity per active SES line (prevents multi-invoice double counting)
    rem_acc_by_ses: dict[UUID, Decimal] = {
        lid: ln.accepted_qty for lid, ln in acceptance.active_lines_by_id.items()
    }
    rem_pend_by_ses: dict[UUID, Decimal] = {
        lid: ln.pending_qty for lid, ln in acceptance.active_lines_by_id.items()
    }
    rem_rej_by_ses: dict[UUID, Decimal] = {
        lid: ln.rejected_qty for lid, ln in acceptance.active_lines_by_id.items()
    }
    # Running unbilled accepted milestone amount
    rem_ms_by_id: dict[UUID, Decimal] = {
        m.id: quantize_ledger(m.planned_amount)
        for m in evidence.milestones
        if m.acceptance_status == "ACCEPTED" and m.accepted_at is not None
    }
    ms_map = {m.id: m for m in evidence.milestones}

    # Index invoice lines by invoice_id
    lines_by_inv: dict[UUID, list] = {}
    for il in evidence.invoice_lines:
        lines_by_inv.setdefault(il.invoice_id, []).append(il)

    # Duplicate invoice detection using peer invoices (ordered deterministically)
    seen_fp: dict[str, UUID] = {}
    seen_nat: dict[tuple, UUID] = {}
    for peer in evidence.peer_invoices_for_duplicate_check:
        if peer.duplicate_fingerprint and peer.duplicate_fingerprint not in seen_fp:
            seen_fp[peer.duplicate_fingerprint] = peer.id
        nat = (peer.invoice_number.strip().upper(), str(peer.signed_total_amount), peer.currency)
        if nat not in seen_nat:
            seen_nat[nat] = peer.id

    loaded_inv_by_id = {i.id: i for i in evidence.invoices}
    seen_inv_line_keys: dict[tuple, UUID] = {}

    for inv in evidence.invoices:
        if inv.source_invoice_status in ("VOIDED", "CANCELLED"):
            continue
        inv_ref = EvidenceRef(
            entity_type="SUPPLIER_INVOICE",
            entity_id=str(inv.id),
            reference_code=inv.invoice_number,
            source_system_id=str(inv.source_system_id),
            external_record_id=inv.external_record_id,
            evidence_state="VERIFIED",
        )
        inv_lines = lines_by_inv.get(inv.id, [])

        # Mixed invoice allocation (computed whenever invoice_domain == MIXED or has mixed line types)
        svc_sub = sum_decimals((l.signed_line_subtotal for l in inv_lines if l.charge_type == "SERVICE"))
        svc_tax = sum_decimals((l.signed_tax_amount for l in inv_lines if l.charge_type == "SERVICE"))
        gds_sub = sum_decimals((l.signed_line_subtotal for l in inv_lines if l.charge_type == "GOODS"))
        gds_tax = sum_decimals((l.signed_tax_amount for l in inv_lines if l.charge_type == "GOODS"))
        oth_sub = sum_decimals((l.signed_line_subtotal for l in inv_lines if l.charge_type not in ("SERVICE", "GOODS")))
        oth_tax = sum_decimals((l.signed_tax_amount for l in inv_lines if l.charge_type not in ("SERVICE", "GOODS")))

        mixed_alloc: Optional[MixedInvoiceAllocation] = None
        if inv.invoice_domain == "MIXED" or (inv_lines and gds_sub > ZERO and svc_sub > ZERO):
            delta = quantize_ledger(inv.signed_subtotal_amount - (svc_sub + gds_sub + oth_sub))
            is_bal = delta == ZERO
            if not is_bal:
                out.mixed_allocation_mismatch_count += 1
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-MIXED-ALLOC-MISMATCH",
                        category="ALLOCATION",
                        severity="HIGH",
                        classification="DATA_QUALITY_ISSUE",
                        message=(
                            f"Mixed invoice '{inv.invoice_number}' line subtotals ({svc_sub + gds_sub + oth_sub}) "
                            f"do not equal header subtotal ({inv.signed_subtotal_amount}); delta={delta}."
                        ),
                        blocks_payable=True,
                        evidence_refs=[inv_ref],
                    )
                )
            share_ratio = (
                (svc_sub / inv.signed_subtotal_amount).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)
                if inv.signed_subtotal_amount > ZERO
                else ZERO
            )
            if share_ratio > Decimal("1.0000"):
                share_ratio = Decimal("1.0000")
            mixed_alloc = MixedInvoiceAllocation(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                invoice_domain=inv.invoice_domain,
                currency=inv.currency,
                header_signed_subtotal=quantize_ledger(inv.signed_subtotal_amount),
                header_signed_tax=quantize_ledger(inv.signed_tax_amount),
                header_rounding_adjustment=quantize_ledger(inv.rounding_adjustment_amount),
                header_signed_total=quantize_ledger(inv.signed_total_amount),
                service_lines_subtotal=svc_sub,
                service_lines_tax=svc_tax,
                goods_lines_subtotal=gds_sub,
                goods_lines_tax=gds_tax,
                other_lines_subtotal=oth_sub,
                other_lines_tax=oth_tax,
                reconciliation_delta=delta,
                is_balanced=is_bal,
                service_share_ratio=share_ratio,
            )
            out.mixed_allocations[inv.id] = mixed_alloc

        # Skip pure GOODS invoices without SERVICE lines
        service_lines = [l for l in inv_lines if l.charge_type == "SERVICE"]
        if inv.invoice_domain == "GOODS" and not service_lines:
            continue

        # Duplicate invoice check
        is_dup = False
        dup_of_id: Optional[UUID] = None
        if inv.document_type == "INVOICE":
            if inv.duplicate_fingerprint and seen_fp.get(inv.duplicate_fingerprint) not in (None, inv.id):
                is_dup = True
                dup_of_id = seen_fp[inv.duplicate_fingerprint]
            else:
                nat = (inv.invoice_number.strip().upper(), str(inv.signed_total_amount), inv.currency)
                if seen_nat.get(nat) not in (None, inv.id):
                    is_dup = True
                    dup_of_id = seen_nat[nat]

        ccy_mismatch = inv.currency != ccy

        # Work order reference check
        if inv.work_order_id is None and inv.document_type == "INVOICE":
            out.missing_wo_ref_count += 1

        # Invoice service period vs SES / contract check
        if inv.service_period_start and inv.service_period_end and inv.document_type == "INVOICE":
            if evidence.contract and evidence.contract.effective_date:
                if not period_within(
                    inv.service_period_start,
                    inv.service_period_end,
                    evidence.contract.effective_date,
                    evidence.contract.expiration_date or inv.service_period_end,
                ):
                    out.invoice_period_mismatch_count += 1
            active_ses = [s for s in evidence.entry_sheets if s.is_latest and s.acceptance_status not in ("REVERSED", "SUPERSEDED")]
            if active_ses:
                min_s = min(s.service_period_start for s in active_ses)
                max_e = max(s.service_period_end for s in active_ses)
                if not period_within(inv.service_period_start, inv.service_period_end, min_s, max_e):
                    out.invoice_period_mismatch_count += 1

        billed_base_for_inv = svc_sub if inv_lines else quantize_ledger(inv.signed_subtotal_amount)
        billed_tax_for_inv = svc_tax if inv_lines else quantize_ledger(inv.signed_tax_amount)

        inv_eval = ServiceInvoiceEvaluation(
            invoice_id=inv.id,
            invoice_number=inv.invoice_number,
            document_type=inv.document_type,
            invoice_domain=inv.invoice_domain,
            currency=inv.currency,
            source_currency=inv.source_currency,
            source_invoice_status=inv.source_invoice_status,
            related_invoice_id=inv.related_invoice_id,
            is_duplicate=is_dup,
            duplicate_of_invoice_id=dup_of_id,
            currency_mismatch=ccy_mismatch,
            service_billed_base=billed_base_for_inv,
            service_billed_tax=billed_tax_for_inv,
            supported_invoice_amount=ZERO,
            recommended_hold=ZERO,
            duplicate_invoice_exposure=ZERO,
            mixed_allocation=mixed_alloc,
            evidence_refs=[inv_ref],
        )

        # Credit note handling
        if inv.document_type == "CREDIT_NOTE":
            cn_amt = quantize_ledger(inv.signed_subtotal_amount)  # Negative
            exp.credit_note_adjustments += cn_amt
            exp.service_tax_amount += quantize_ledger(inv.signed_tax_amount)
            parent = loaded_inv_by_id.get(inv.related_invoice_id) if inv.related_invoice_id else None
            if parent is None:
                out.credit_note_mismatch_count += 1
            elif abs(cn_amt) > parent.signed_subtotal_amount:
                out.credit_note_mismatch_count += 1
            inv_eval.supported_invoice_amount = cn_amt
            exp.supported_invoice_amount += cn_amt
            out.invoice_evaluations.append(inv_eval)
            continue

        # Debit note handling
        if inv.document_type == "DEBIT_NOTE":
            dn_amt = quantize_ledger(inv.signed_subtotal_amount)  # Positive
            exp.debit_note_adjustments += dn_amt
            exp.service_tax_amount += quantize_ledger(inv.signed_tax_amount)
            inv_eval.recommended_hold = dn_amt
            exp.other_unresolved_exposure += dn_amt
            out.invoice_evaluations.append(inv_eval)
            continue

        # Standard INVOICE
        exp.gross_service_invoice_amount += billed_base_for_inv
        exp.service_tax_amount += billed_tax_for_inv

        if is_dup:
            out.duplicate_invoice_count += 1
            inv_eval.duplicate_invoice_exposure = billed_base_for_inv
            inv_eval.recommended_hold = billed_base_for_inv
            exp.duplicate_invoice_exposure += billed_base_for_inv
            out.invoice_evaluations.append(inv_eval)
            continue

        if validation.blocks_payable_contract_missing or validation.blocks_payable_currency_mismatch or validation.blocks_payable_supplier_mismatch or ccy_mismatch:
            inv_eval.recommended_hold = billed_base_for_inv
            exp.other_unresolved_exposure += billed_base_for_inv
            out.invoice_evaluations.append(inv_eval)
            continue

        if not service_lines:
            # Header-only SERVICE invoice without line detail -> unsupported / unresolved allocation
            out.unsupported_line_count += 1
            inv_eval.recommended_hold = billed_base_for_inv
            exp.unsupported_line_hold += billed_base_for_inv
            out.invoice_evaluations.append(inv_eval)
            continue

        # Evaluate each SERVICE invoice line
        for il in service_lines:
            line_sub = quantize_ledger(il.signed_line_subtotal)
            line_tax = quantize_ledger(il.signed_tax_amount)
            line_tot = quantize_ledger(il.signed_line_total)
            b_qty = il.billed_qty
            b_price = quantize_ledger(il.billed_unit_price)
            il_ref = EvidenceRef(
                entity_type="INVOICE_LINE",
                entity_id=str(il.id),
                reference_code=f"{inv.invoice_number}#L{il.line_number}",
                evidence_state="VERIFIED",
            )

            # Tax discrepancy check where tax_rate_pct is supplied
            tax_disc = ZERO
            if il.tax_rate_pct is not None:
                expected_tax = quantize_ledger((line_sub * il.tax_rate_pct) / Decimal("100"))
                tax_disc = quantize_ledger(line_tax - expected_tax)
                if tax_disc != ZERO:
                    out.tax_discrepancy_count += 1
                    out.total_tax_discrepancy += abs(tax_disc)

            # Duplicate invoice line detection within same invoice (same SES line or same description/qty/price)
            dup_key = (
                inv.id,
                str(il.service_entry_line_id) if il.service_entry_line_id else "",
                str(il.milestone_id) if il.milestone_id else "",
                (il.material_sku or il.description or "").strip().upper(),
                str(b_qty),
                str(b_price),
            )
            is_dup_line = dup_key in seen_inv_line_keys
            if is_dup_line:
                out.duplicate_invoice_line_count += 1
                le = ServiceInvoiceLineEvaluation(
                    invoice_line_id=il.id,
                    invoice_id=inv.id,
                    line_number=il.line_number,
                    charge_type=il.charge_type,
                    service_code=il.material_sku,
                    service_entry_line_id=il.service_entry_line_id,
                    milestone_id=il.milestone_id,
                    purchase_order_line_id=il.purchase_order_line_id,
                    billed_qty=b_qty,
                    billed_unit_price=b_price,
                    authoritative_unit_rate=None,
                    signed_line_subtotal=line_sub,
                    signed_tax_amount=line_tax,
                    signed_line_total=line_tot,
                    supported_amount=ZERO,
                    price_discrepancy_hold=ZERO,
                    rejected_service_hold=ZERO,
                    pending_acceptance_hold=ZERO,
                    excess_or_unsupported_hold=ZERO,
                    duplicate_line_exposure=line_sub,
                    tax_discrepancy=tax_disc,
                    is_duplicate_line=True,
                    allocation_status="DUPLICATE_LINE",
                    evidence_refs=[il_ref],
                )
                inv_eval.line_evaluations.append(le)
                inv_eval.recommended_hold += line_sub
                exp.duplicate_invoice_exposure += line_sub
                continue
            seen_inv_line_keys[dup_key] = il.id

            # Case 1: Milestone-linked invoice line
            if il.milestone_id is not None and il.service_entry_line_id is None:
                ms = ms_map.get(il.milestone_id)
                if ms is None:
                    out.unsupported_line_count += 1
                    supported, excess_h, pend_h, rej_h = ZERO, line_sub, ZERO, ZERO
                    alloc_status = "UNRESOLVED_MILESTONE"
                elif ms.acceptance_status == "ACCEPTED" and ms.accepted_at is not None:
                    avail = rem_ms_by_id.get(ms.id, ZERO)
                    supported = min(line_sub, avail)
                    rem_ms_by_id[ms.id] = clamp_nonnegative(avail - supported)
                    excess_h = clamp_nonnegative(line_sub - supported)
                    pend_h, rej_h = ZERO, ZERO
                    alloc_status = "MATCHED_MILESTONE"
                elif ms.acceptance_status == "REJECTED":
                    supported, excess_h, pend_h, rej_h = ZERO, ZERO, ZERO, line_sub
                    alloc_status = "REJECTED_MILESTONE"
                else:
                    supported, excess_h, pend_h, rej_h = ZERO, ZERO, line_sub, ZERO
                    alloc_status = "PENDING_MILESTONE"

                le = ServiceInvoiceLineEvaluation(
                    invoice_line_id=il.id,
                    invoice_id=inv.id,
                    line_number=il.line_number,
                    charge_type=il.charge_type,
                    service_code=il.material_sku,
                    service_entry_line_id=None,
                    milestone_id=il.milestone_id,
                    purchase_order_line_id=il.purchase_order_line_id,
                    billed_qty=b_qty,
                    billed_unit_price=b_price,
                    authoritative_unit_rate=ms.planned_amount if ms else None,
                    signed_line_subtotal=line_sub,
                    signed_tax_amount=line_tax,
                    signed_line_total=line_tot,
                    supported_amount=supported,
                    price_discrepancy_hold=ZERO,
                    rejected_service_hold=rej_h,
                    pending_acceptance_hold=pend_h,
                    excess_or_unsupported_hold=excess_h,
                    duplicate_line_exposure=ZERO,
                    tax_discrepancy=tax_disc,
                    allocation_status=alloc_status,
                    evidence_refs=[il_ref],
                )
                inv_eval.line_evaluations.append(le)
                inv_eval.supported_invoice_amount += supported
                inv_eval.recommended_hold += clamp_nonnegative(line_sub - supported)
                exp.supported_invoice_amount += supported
                exp.rejected_service_hold += rej_h
                exp.pending_acceptance_hold += pend_h
                if alloc_status == "UNRESOLVED_MILESTONE":
                    exp.unsupported_line_hold += excess_h
                else:
                    exp.excess_quantity_hold += excess_h
                continue

            # Case 2: Missing SES line reference
            if il.service_entry_line_id is None:
                out.missing_ses_line_ref_count += 1
                # Check if rate is resolved for informational purposes, but without SES acceptance cannot support payable
                out.unsupported_line_count += 1
                le = ServiceInvoiceLineEvaluation(
                    invoice_line_id=il.id,
                    invoice_id=inv.id,
                    line_number=il.line_number,
                    charge_type=il.charge_type,
                    service_code=il.material_sku,
                    service_entry_line_id=None,
                    milestone_id=None,
                    purchase_order_line_id=il.purchase_order_line_id,
                    billed_qty=b_qty,
                    billed_unit_price=b_price,
                    authoritative_unit_rate=None,
                    signed_line_subtotal=line_sub,
                    signed_tax_amount=line_tax,
                    signed_line_total=line_tot,
                    supported_amount=ZERO,
                    price_discrepancy_hold=ZERO,
                    rejected_service_hold=ZERO,
                    pending_acceptance_hold=ZERO,
                    excess_or_unsupported_hold=line_sub,
                    duplicate_line_exposure=ZERO,
                    tax_discrepancy=tax_disc,
                    allocation_status="MISSING_SES_LINE_REF",
                    evidence_refs=[il_ref],
                )
                inv_eval.line_evaluations.append(le)
                inv_eval.recommended_hold += line_sub
                exp.unsupported_line_hold += line_sub
                continue

            # Case 3: Linked to an active SES line
            ses_line = acceptance.active_lines_by_id.get(il.service_entry_line_id)
            rate_res = rates.by_ses_line_id.get(il.service_entry_line_id)
            if ses_line is None or rate_res is None or rate_res.blocks_payable or rate_res.authoritative_rate is None:
                out.unsupported_line_count += 1
                le = ServiceInvoiceLineEvaluation(
                    invoice_line_id=il.id,
                    invoice_id=inv.id,
                    line_number=il.line_number,
                    charge_type=il.charge_type,
                    service_code=il.material_sku or (ses_line.service_code if ses_line else None),
                    service_entry_line_id=il.service_entry_line_id,
                    milestone_id=il.milestone_id,
                    purchase_order_line_id=il.purchase_order_line_id,
                    billed_qty=b_qty,
                    billed_unit_price=b_price,
                    authoritative_unit_rate=rate_res.authoritative_rate if rate_res else None,
                    signed_line_subtotal=line_sub,
                    signed_tax_amount=line_tax,
                    signed_line_total=line_tot,
                    supported_amount=ZERO,
                    price_discrepancy_hold=ZERO,
                    rejected_service_hold=ZERO,
                    pending_acceptance_hold=ZERO,
                    excess_or_unsupported_hold=line_sub,
                    duplicate_line_exposure=ZERO,
                    tax_discrepancy=tax_disc,
                    allocation_status="RATE_OR_SES_UNRESOLVED",
                    evidence_refs=[il_ref],
                )
                inv_eval.line_evaluations.append(le)
                inv_eval.recommended_hold += line_sub
                exp.unsupported_line_hold += line_sub
                continue

            auth_rate = rate_res.authoritative_rate
            # Consume billed_qty strictly in order: accepted -> pending -> rejected -> excess
            qty_left = b_qty
            avail_acc = rem_acc_by_ses.get(ses_line.service_entry_line_id, ZERO)
            q_acc = min(qty_left, avail_acc)
            rem_acc_by_ses[ses_line.service_entry_line_id] = clamp_nonnegative(avail_acc - q_acc)
            qty_left -= q_acc

            avail_pend = rem_pend_by_ses.get(ses_line.service_entry_line_id, ZERO)
            q_pend = min(qty_left, avail_pend)
            rem_pend_by_ses[ses_line.service_entry_line_id] = clamp_nonnegative(avail_pend - q_pend)
            qty_left -= q_pend

            avail_rej = rem_rej_by_ses.get(ses_line.service_entry_line_id, ZERO)
            q_rej = min(qty_left, avail_rej)
            rem_rej_by_ses[ses_line.service_entry_line_id] = clamp_nonnegative(avail_rej - q_rej)
            qty_left -= q_rej

            q_excess = clamp_nonnegative(qty_left)

            # Price variance strictly over billed qty at positive delta above auth_rate
            eff_rate_for_supported = min(b_price, auth_rate)
            supported = multiply_qty_price(q_acc, eff_rate_for_supported)
            pend_h = multiply_qty_price(q_pend, eff_rate_for_supported)
            rej_h = multiply_qty_price(q_rej, eff_rate_for_supported)
            excess_h = multiply_qty_price(q_excess, eff_rate_for_supported)
            price_h = clamp_nonnegative(multiply_qty_price(b_qty, b_price) - multiply_qty_price(b_qty, eff_rate_for_supported))

            # Reconcile any sub-penny rounding against line_sub so the disjoint sum is exact
            accounted = supported + pend_h + rej_h + excess_h + price_h
            rounding_diff = quantize_ledger(line_sub - accounted)
            if rounding_diff > ZERO:
                excess_h = quantize_ledger(excess_h + rounding_diff)
            elif rounding_diff < ZERO:
                # Cap holds / supported to line_sub if line_sub was discounted below qty*price
                supported = clamp_nonnegative(supported + rounding_diff)

            le = ServiceInvoiceLineEvaluation(
                invoice_line_id=il.id,
                invoice_id=inv.id,
                line_number=il.line_number,
                charge_type=il.charge_type,
                service_code=ses_line.service_code,
                service_entry_line_id=ses_line.service_entry_line_id,
                milestone_id=il.milestone_id,
                purchase_order_line_id=il.purchase_order_line_id,
                billed_qty=b_qty,
                billed_unit_price=b_price,
                authoritative_unit_rate=auth_rate,
                signed_line_subtotal=line_sub,
                signed_tax_amount=line_tax,
                signed_line_total=line_tot,
                supported_amount=supported,
                price_discrepancy_hold=price_h,
                rejected_service_hold=rej_h,
                pending_acceptance_hold=pend_h,
                excess_or_unsupported_hold=excess_h,
                duplicate_line_exposure=ZERO,
                tax_discrepancy=tax_disc,
                allocation_status="MATCHED_SES_LINE",
                evidence_refs=[il_ref] + rate_res.evidence_refs,
            )
            inv_eval.line_evaluations.append(le)
            inv_eval.supported_invoice_amount += supported
            inv_eval.recommended_hold += clamp_nonnegative(line_sub - supported)
            exp.supported_invoice_amount += supported
            exp.price_discrepancy += price_h
            exp.rejected_service_hold += rej_h
            exp.pending_acceptance_hold += pend_h
            exp.excess_quantity_hold += excess_h

        inv_eval.supported_invoice_amount = quantize_ledger(inv_eval.supported_invoice_amount)
        inv_eval.recommended_hold = quantize_ledger(inv_eval.recommended_hold)
        out.invoice_evaluations.append(inv_eval)

    # Finalize exposure totals
    exp.gross_service_invoice_amount = quantize_ledger(exp.gross_service_invoice_amount)
    exp.credit_note_adjustments = quantize_ledger(exp.credit_note_adjustments)
    exp.debit_note_adjustments = quantize_ledger(exp.debit_note_adjustments)
    exp.invoice_amount = quantize_ledger(
        exp.gross_service_invoice_amount + exp.credit_note_adjustments + exp.debit_note_adjustments
    )
    exp.service_tax_amount = quantize_ledger(exp.service_tax_amount)
    exp.supported_invoice_amount = clamp_nonnegative(quantize_ledger(exp.supported_invoice_amount))
    exp.price_discrepancy = quantize_ledger(exp.price_discrepancy)
    exp.rejected_service_hold = quantize_ledger(exp.rejected_service_hold)
    exp.pending_acceptance_hold = quantize_ledger(exp.pending_acceptance_hold)
    exp.excess_quantity_hold = quantize_ledger(exp.excess_quantity_hold)
    exp.unsupported_line_hold = quantize_ledger(exp.unsupported_line_hold)
    exp.unsupported_or_excess_service_value = quantize_ledger(exp.excess_quantity_hold + exp.unsupported_line_hold)
    exp.duplicate_invoice_exposure = quantize_ledger(exp.duplicate_invoice_exposure)
    exp.other_unresolved_exposure = quantize_ledger(exp.other_unresolved_exposure)
    exp.total_recommended_hold = sum_decimals(
        (
            exp.price_discrepancy,
            exp.rejected_service_hold,
            exp.pending_acceptance_hold,
            exp.unsupported_or_excess_service_value,
            exp.duplicate_invoice_exposure,
            exp.other_unresolved_exposure,
        )
    )

    trace.record(
        formula_id="SVC_INVOICE_WATERFALL",
        inputs={
            "grossServiceInvoiced": exp.gross_service_invoice_amount,
            "creditNotes": exp.credit_note_adjustments,
            "debitNotes": exp.debit_note_adjustments,
            "netInvoiceAmount": exp.invoice_amount,
            "supportedInvoiceAmount": exp.supported_invoice_amount,
            "priceDiscrepancy": exp.price_discrepancy,
            "rejectedHold": exp.rejected_service_hold,
            "pendingHold": exp.pending_acceptance_hold,
            "excessOrUnsupported": exp.unsupported_or_excess_service_value,
            "duplicateExposure": exp.duplicate_invoice_exposure,
            "otherUnresolved": exp.other_unresolved_exposure,
        },
        output_amount=exp.supported_invoice_amount,
        currency=ccy,
    )
    return out
