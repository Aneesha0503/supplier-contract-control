"""Line-Level & Header-Level Supplier Invoice Reconciliation Engine (Task 2C.3).

Core financial guarantees:
- Strictly disjoint exposure waterfall (ZERO double counting):
  `supported_payable + total_recommended_hold == billed_base_evaluated` (for every primary invoice).
- Supports single-line, multi-line, multi-SKU, partial-quantity invoices (never erroneously holds
  unbilled PO pending/rejected/undelivered units against a partial invoice!), multiple invoices
  against one PO (running bucket capacities prevent double-claiming accepted units), header-only
  invoices, duplicate invoices, credit notes, debit notes, and tax separation.
- Respects currency & contract blocking conditions without converting FX or guessing rates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
from uuid import UUID

from app.core.money import quantize_ledger
from app.modules.assurance.evidence_loader import LoadedAssuranceEvidence
from app.modules.assurance.evidence_validator import EvidenceValidationReport
from app.modules.assurance.financial_calculator import (
    TraceCollector,
    clamp_nonnegative,
    compute_percentage_variance,
    compute_variance_amount,
    multiply_qty_price,
    sum_decimals,
)
from app.modules.assurance.models import (
    PCT_ZERO,
    ZERO,
    EvidenceRef,
    FinancialExposureBreakdown,
    InvoiceEvaluation,
    InvoiceLineEvaluation,
    UnresolvedCondition,
)
from app.modules.assurance.price_reconciliation import PriceReconciliationOutput
from app.modules.assurance.quantity_reconciliation import QuantityReconciliationOutput


@dataclass
class InvoiceReconciliationOutput:
    invoice_evaluations: list[InvoiceEvaluation] = field(default_factory=list)
    exposure: FinancialExposureBreakdown = field(
        default_factory=lambda: FinancialExposureBreakdown(currency="USD")
    )
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    duplicate_invoice_count: int = 0
    has_unresolved_allocation: bool = False
    has_credit_debit_mismatch: bool = False
    max_invoice_price_variance_pct: Decimal = PCT_ZERO


def _detect_duplicates(
    evidence: LoadedAssuranceEvidence,
) -> dict[UUID, UUID]:
    """Return map of {duplicate_invoice_id: original_invoice_id} among active INVOICE documents."""
    active_invoices = [
        inv
        for inv in evidence.peer_invoices_for_duplicate_check
        if inv.document_type == "INVOICE"
        and inv.source_invoice_status not in ("VOIDED", "CANCELLED")
    ]
    # Deterministic chronological ordering so the earliest invoice is always the original
    active_invoices.sort(key=lambda i: (i.invoice_date, i.first_seen_at, str(i.id)))

    first_by_fp: dict[str, UUID] = {}
    first_by_key: dict[tuple[UUID, str, Decimal], UUID] = {}
    dup_map: dict[UUID, UUID] = {}

    for inv in active_invoices:
        fp = (inv.duplicate_fingerprint or "").strip()
        natural_key = (inv.supplier_id, inv.invoice_number.strip().upper(), inv.signed_total_amount)

        orig_id: Optional[UUID] = None
        if fp and fp in first_by_fp:
            orig_id = first_by_fp[fp]
        elif natural_key in first_by_key:
            orig_id = first_by_key[natural_key]

        if orig_id is not None and orig_id != inv.id:
            dup_map[inv.id] = orig_id
        else:
            if fp and fp not in first_by_fp:
                first_by_fp[fp] = inv.id
            if natural_key not in first_by_key:
                first_by_key[natural_key] = inv.id

    return dup_map


def _resolve_po_line_for_invoice_line(
    inv_line,
    *,
    po_lines_by_id: dict[UUID, object],
    po_lines_by_sku: dict[str, list],
    all_po_lines: list,
) -> tuple[Optional[UUID], str]:
    """Deterministically link an invoice line to a single PO line, or flag UNRESOLVED_ALLOCATION."""
    if inv_line.purchase_order_line_id is not None and inv_line.purchase_order_line_id in po_lines_by_id:
        return inv_line.purchase_order_line_id, "MATCHED_PO_LINE"

    if inv_line.material_sku:
        matches = po_lines_by_sku.get(inv_line.material_sku.strip().upper(), [])
        if len(matches) == 1:
            return matches[0].id, "MATCHED_PO_LINE"
        if len(matches) > 1:
            return None, "UNRESOLVED_ALLOCATION"

    if len(all_po_lines) == 1 and inv_line.charge_type in ("GOODS", "SERVICE"):
        return all_po_lines[0].id, "MATCHED_PO_LINE"

    return None, "UNRESOLVED_ALLOCATION"


def reconcile_invoices(
    evidence: LoadedAssuranceEvidence,
    *,
    validation: EvidenceValidationReport,
    qty_out: QuantityReconciliationOutput,
    price_out: PriceReconciliationOutput,
    trace: TraceCollector,
) -> InvoiceReconciliationOutput:
    gov_ccy = validation.governing_currency
    out = InvoiceReconciliationOutput(exposure=FinancialExposureBreakdown(currency=gov_ccy))
    exp = out.exposure

    # 1. Compute authoritative PO-level disjoint value classifications
    po_lines_by_id = {pl.id: pl for pl in evidence.po_lines}
    po_lines_by_sku: dict[str, list] = {}
    for pl in evidence.po_lines:
        po_lines_by_sku.setdefault(pl.material_sku.strip().upper(), []).append(pl)

    # Running remaining physical buckets per PO line so multiple invoices NEVER double-claim
    rem_buckets: dict[UUID, dict[str, Decimal]] = {}
    for lq in qty_out.lines:
        lp = price_out.by_po_line_id[lq.po_line_id]
        unit_p = lp.authoritative_unit_price

        line_ordered_val = multiply_qty_price(lq.ordered_qty, unit_p)
        line_acc_val = multiply_qty_price(lq.accepted_qty, unit_p)
        line_rej_val = multiply_qty_price(lq.rejected_qty, unit_p)
        line_pend_val = multiply_qty_price(lq.quality_pending_qty, unit_p)
        line_undeliv_val = multiply_qty_price(lq.undelivered_qty, unit_p)
        line_over_val = multiply_qty_price(lq.over_delivered_qty, unit_p)

        exp.po_ordered_value = sum_decimals((exp.po_ordered_value, line_ordered_val))
        exp.accepted_goods_value = sum_decimals((exp.accepted_goods_value, line_acc_val))
        exp.rejected_goods_value = sum_decimals((exp.rejected_goods_value, line_rej_val))
        exp.quality_pending_value = sum_decimals((exp.quality_pending_value, line_pend_val))
        exp.undelivered_goods_value = sum_decimals((exp.undelivered_goods_value, line_undeliv_val))
        exp.over_delivered_goods_value = sum_decimals((exp.over_delivered_goods_value, line_over_val))

        rem_buckets[lq.po_line_id] = {
            "accepted": lq.accepted_qty,
            "pending": lq.quality_pending_qty,
            "rejected": lq.rejected_qty,
            "undelivered": lq.undelivered_qty,
            "overdelivered": lq.over_delivered_qty,
        }

        trace.record(
            formula_id="PO_LINE_VALUE_PARTITION_V1",
            inputs={
                "poLineNumber": lq.line_number,
                "unitPrice": unit_p,
                "acceptedValue": line_acc_val,
                "rejectedValue": line_rej_val,
                "qualityPendingValue": line_pend_val,
                "undeliveredValue": line_undeliv_val,
                "overDeliveredValue": line_over_val,
            },
            output_amount=line_acc_val,
            source_refs=lq.evidence_refs,
            currency=gov_ccy,
        )

    # Global blocking flag (missing contract, supplier mismatch, cancelled PO, missing PO, UOM mismatch, conflicting contract price)
    global_blocks_payable = (
        validation.blocks_payable_contract_missing
        or validation.blocks_payable_supplier_mismatch
        or evidence.purchase_order is None
        or (evidence.purchase_order is not None and evidence.purchase_order.po_status == "CANCELLED")
        or qty_out.has_uom_mismatch
        or price_out.has_conflicting_contract_price
    )

    # Index invoice lines by invoice_id
    lines_by_inv: dict[UUID, list] = {}
    for il in evidence.invoice_lines:
        lines_by_inv.setdefault(il.invoice_id, []).append(il)

    duplicate_map = _detect_duplicates(evidence)
    invoices_by_id = {inv.id: inv for inv in evidence.invoices}

    # 2. Evaluate every invoice / credit note / debit note deterministically
    for inv in evidence.invoices:
        inv_ref = EvidenceRef(
            entity_type="SUPPLIER_INVOICE",
            entity_id=str(inv.id),
            reference_code=inv.invoice_number,
            source_system_id=str(inv.source_system_id),
            external_record_id=inv.external_record_id,
            evidence_state=(
                "INVALID" if inv.source_invoice_status in ("VOIDED", "CANCELLED") else "VERIFIED"
            ),
            note=f"{inv.document_type} subtotal={inv.signed_subtotal_amount} {inv.currency}",
        )

        # Voided / cancelled invoices contribute $0 exposure
        if inv.source_invoice_status in ("VOIDED", "CANCELLED"):
            out.invoice_evaluations.append(
                InvoiceEvaluation(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    document_type=inv.document_type,
                    currency=inv.currency,
                    source_currency=inv.source_currency,
                    source_invoice_status=inv.source_invoice_status,
                    related_invoice_id=inv.related_invoice_id,
                    is_duplicate=False,
                    duplicate_of_invoice_id=None,
                    currency_mismatch=(inv.currency != gov_ccy),
                    signed_subtotal_amount=ZERO,
                    signed_tax_amount=ZERO,
                    rounding_adjustment_amount=ZERO,
                    signed_total_amount=ZERO,
                    supported_payable=ZERO,
                    recommended_hold=ZERO,
                    price_variance_hold=ZERO,
                    quality_pending_hold=ZERO,
                    quality_rejection_hold=ZERO,
                    undelivered_hold=ZERO,
                    over_delivery_hold=ZERO,
                    excess_quantity_exposure=ZERO,
                    duplicate_invoice_exposure=ZERO,
                    other_unresolved_exposure=ZERO,
                    evidence_refs=[inv_ref],
                )
            )
            continue

        ccy_mismatch = inv.currency != gov_ccy
        inv_blocks_payable = global_blocks_payable or ccy_mismatch
        signed_sub = quantize_ledger(inv.signed_subtotal_amount)
        signed_tax = quantize_ledger(inv.signed_tax_amount)
        rounding_adj = quantize_ledger(inv.rounding_adjustment_amount)
        signed_tot = quantize_ledger(inv.signed_total_amount)

        # ── CREDIT_NOTE / DEBIT_NOTE adjustments ──────────────────────────────
        if inv.document_type == "CREDIT_NOTE":
            exp.credit_note_adjustments = sum_decimals((exp.credit_note_adjustments, signed_sub))
            exp.invoiced_tax_amount = sum_decimals((exp.invoiced_tax_amount, signed_tax))

            if inv.related_invoice_id is None:
                out.has_credit_debit_mismatch = True
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-CREDIT-NOTE-UNLINKED",
                        category="ALLOCATION",
                        severity="MEDIUM",
                        classification="DATA_QUALITY_ISSUE",
                        message=f"Credit note '{inv.invoice_number}' is not linked to a parent invoice.",
                        blocks_payable=False,
                        evidence_refs=[inv_ref],
                    )
                )
            elif inv.related_invoice_id in invoices_by_id:
                parent_inv = invoices_by_id[inv.related_invoice_id]
                if abs(signed_sub) > parent_inv.signed_subtotal_amount:
                    out.has_credit_debit_mismatch = True
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-CREDIT-EXCEEDS-INVOICE",
                            category="ALLOCATION",
                            severity="HIGH",
                            classification="FINANCIAL_DISCREPANCY",
                            message=(
                                f"Credit note '{inv.invoice_number}' ({signed_sub}) exceeds related "
                                f"invoice '{parent_inv.invoice_number}' subtotal ({parent_inv.signed_subtotal_amount})."
                            ),
                            blocks_payable=False,
                            evidence_refs=[inv_ref],
                        )
                    )

            out.invoice_evaluations.append(
                InvoiceEvaluation(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    document_type=inv.document_type,
                    currency=inv.currency,
                    source_currency=inv.source_currency,
                    source_invoice_status=inv.source_invoice_status,
                    related_invoice_id=inv.related_invoice_id,
                    is_duplicate=False,
                    duplicate_of_invoice_id=None,
                    currency_mismatch=ccy_mismatch,
                    signed_subtotal_amount=signed_sub,
                    signed_tax_amount=signed_tax,
                    rounding_adjustment_amount=rounding_adj,
                    signed_total_amount=signed_tot,
                    supported_payable=ZERO,
                    recommended_hold=ZERO,
                    price_variance_hold=ZERO,
                    quality_pending_hold=ZERO,
                    quality_rejection_hold=ZERO,
                    undelivered_hold=ZERO,
                    over_delivery_hold=ZERO,
                    excess_quantity_exposure=ZERO,
                    duplicate_invoice_exposure=ZERO,
                    other_unresolved_exposure=ZERO,
                    evidence_refs=[inv_ref],
                )
            )
            continue

        if inv.document_type == "DEBIT_NOTE":
            exp.debit_note_adjustments = sum_decimals((exp.debit_note_adjustments, signed_sub))
            exp.invoiced_tax_amount = sum_decimals((exp.invoiced_tax_amount, signed_tax))

            if inv.related_invoice_id is None:
                out.has_credit_debit_mismatch = True
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-DEBIT-NOTE-UNLINKED",
                        category="ALLOCATION",
                        severity="MEDIUM",
                        classification="DATA_QUALITY_ISSUE",
                        message=f"Debit note '{inv.invoice_number}' is not linked to a parent invoice.",
                        blocks_payable=False,
                        evidence_refs=[inv_ref],
                    )
                )

            # Debit notes represent additional supplier charges requiring approval/review -> hold under unresolved
            exp.other_unresolved_exposure = sum_decimals((exp.other_unresolved_exposure, signed_sub))
            out.invoice_evaluations.append(
                InvoiceEvaluation(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    document_type=inv.document_type,
                    currency=inv.currency,
                    source_currency=inv.source_currency,
                    source_invoice_status=inv.source_invoice_status,
                    related_invoice_id=inv.related_invoice_id,
                    is_duplicate=False,
                    duplicate_of_invoice_id=None,
                    currency_mismatch=ccy_mismatch,
                    signed_subtotal_amount=signed_sub,
                    signed_tax_amount=signed_tax,
                    rounding_adjustment_amount=rounding_adj,
                    signed_total_amount=signed_tot,
                    supported_payable=ZERO,
                    recommended_hold=signed_sub,
                    price_variance_hold=ZERO,
                    quality_pending_hold=ZERO,
                    quality_rejection_hold=ZERO,
                    undelivered_hold=ZERO,
                    over_delivery_hold=ZERO,
                    excess_quantity_exposure=ZERO,
                    duplicate_invoice_exposure=ZERO,
                    other_unresolved_exposure=signed_sub,
                    evidence_refs=[inv_ref],
                )
            )
            continue

        # ── PRIMARY OR DUPLICATE SUPPLIER INVOICE ─────────────────────────────
        exp.gross_invoiced_base_amount = sum_decimals((exp.gross_invoiced_base_amount, signed_sub))
        exp.invoiced_tax_amount = sum_decimals((exp.invoiced_tax_amount, signed_tax))

        dup_orig_id = duplicate_map.get(inv.id)
        if dup_orig_id is not None:
            out.duplicate_invoice_count += 1
            orig_ref = EvidenceRef(
                entity_type="SUPPLIER_INVOICE",
                entity_id=str(dup_orig_id),
                reference_code=f"ORIGINAL:{dup_orig_id}",
                evidence_state="VERIFIED",
                note="Earlier original invoice with matching fingerprint/key.",
            )
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-DUPLICATE-INVOICE",
                    category="ALLOCATION",
                    severity="CRITICAL",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Invoice '{inv.invoice_number}' ({inv.currency} {signed_sub}) duplicates "
                        f"earlier invoice '{dup_orig_id}'. Full amount isolated in duplicate exposure."
                    ),
                    blocks_payable=True,
                    evidence_refs=[orig_ref, inv_ref],
                )
            )
            exp.duplicate_invoice_exposure = sum_decimals((exp.duplicate_invoice_exposure, signed_sub))
            out.invoice_evaluations.append(
                InvoiceEvaluation(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    document_type=inv.document_type,
                    currency=inv.currency,
                    source_currency=inv.source_currency,
                    source_invoice_status=inv.source_invoice_status,
                    related_invoice_id=inv.related_invoice_id,
                    is_duplicate=True,
                    duplicate_of_invoice_id=dup_orig_id,
                    currency_mismatch=ccy_mismatch,
                    signed_subtotal_amount=signed_sub,
                    signed_tax_amount=signed_tax,
                    rounding_adjustment_amount=rounding_adj,
                    signed_total_amount=signed_tot,
                    supported_payable=ZERO,
                    recommended_hold=signed_sub,
                    price_variance_hold=ZERO,
                    quality_pending_hold=ZERO,
                    quality_rejection_hold=ZERO,
                    undelivered_hold=ZERO,
                    over_delivery_hold=ZERO,
                    excess_quantity_exposure=ZERO,
                    duplicate_invoice_exposure=signed_sub,
                    other_unresolved_exposure=ZERO,
                    evidence_refs=[orig_ref, inv_ref],
                )
            )
            trace.record(
                formula_id="INV_DUPLICATE_ISOLATION_V1",
                inputs={"invoiceNumber": inv.invoice_number, "originalInvoiceId": str(dup_orig_id)},
                output_amount=signed_sub,
                source_refs=[orig_ref, inv_ref],
                currency=inv.currency,
            )
            continue

        # Non-duplicate primary invoice -> disjoint line or header allocation
        inv_lines = lines_by_inv.get(inv.id, [])
        line_evals: list[InvoiceLineEvaluation] = []

        inv_supported = ZERO
        inv_price_hold = ZERO
        inv_pend_hold = ZERO
        inv_rej_hold = ZERO
        inv_undeliv_hold = ZERO
        inv_over_hold = ZERO
        inv_excess_exp = ZERO
        inv_other_exp = ZERO

        if inv_lines:
            for il in inv_lines:
                il_ref = EvidenceRef(
                    entity_type="INVOICE_LINE",
                    entity_id=str(il.id),
                    reference_code=f"{inv.invoice_number}#L{il.line_number}",
                    evidence_state="VERIFIED",
                    note=f"{il.charge_type} qty={il.billed_qty} @ {il.billed_unit_price}",
                )
                il_sub = quantize_ledger(il.signed_line_subtotal)
                il_tax = quantize_ledger(il.signed_tax_amount)
                il_tot = quantize_ledger(il.signed_line_total)

                if il.charge_type not in ("GOODS", "SERVICE"):
                    inv_other_exp = sum_decimals((inv_other_exp, il_sub))
                    line_evals.append(
                        InvoiceLineEvaluation(
                            invoice_line_id=il.id,
                            invoice_id=inv.id,
                            line_number=il.line_number,
                            charge_type=il.charge_type,
                            material_sku=il.material_sku,
                            po_line_id=None,
                            billed_qty=il.billed_qty,
                            billed_unit_price=il.billed_unit_price,
                            authoritative_unit_price=None,
                            unit_price_variance=ZERO,
                            price_variance_pct=PCT_ZERO,
                            signed_line_subtotal=il_sub,
                            signed_tax_amount=il_tax,
                            signed_line_total=il_tot,
                            supported_payable=ZERO,
                            price_variance_hold=ZERO,
                            quality_pending_hold=ZERO,
                            quality_rejection_hold=ZERO,
                            undelivered_hold=ZERO,
                            over_delivery_hold=ZERO,
                            excess_quantity_exposure=ZERO,
                            other_unresolved_exposure=il_sub,
                            allocation_status="NON_GOODS_CHARGE",
                            evidence_refs=[inv_ref, il_ref],
                        )
                    )
                    continue

                matched_po_line_id, alloc_status = _resolve_po_line_for_invoice_line(
                    il,
                    po_lines_by_id=po_lines_by_id,
                    po_lines_by_sku=po_lines_by_sku,
                    all_po_lines=evidence.po_lines,
                )

                if matched_po_line_id is None or matched_po_line_id not in price_out.by_po_line_id:
                    out.has_unresolved_allocation = True
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-UNRESOLVED-INVOICE-ALLOCATION",
                            category="ALLOCATION",
                            severity="HIGH",
                            classification="DATA_QUALITY_ISSUE",
                            message=(
                                f"Invoice '{inv.invoice_number}' line {il.line_number} cannot be "
                                "unambiguously allocated to a PO line."
                            ),
                            blocks_payable=True,
                            evidence_refs=[inv_ref, il_ref],
                        )
                    )
                    inv_other_exp = sum_decimals((inv_other_exp, il_sub))
                    line_evals.append(
                        InvoiceLineEvaluation(
                            invoice_line_id=il.id,
                            invoice_id=inv.id,
                            line_number=il.line_number,
                            charge_type=il.charge_type,
                            material_sku=il.material_sku,
                            po_line_id=None,
                            billed_qty=il.billed_qty,
                            billed_unit_price=il.billed_unit_price,
                            authoritative_unit_price=None,
                            unit_price_variance=ZERO,
                            price_variance_pct=PCT_ZERO,
                            signed_line_subtotal=il_sub,
                            signed_tax_amount=il_tax,
                            signed_line_total=il_tot,
                            supported_payable=ZERO,
                            price_variance_hold=ZERO,
                            quality_pending_hold=ZERO,
                            quality_rejection_hold=ZERO,
                            undelivered_hold=ZERO,
                            over_delivery_hold=ZERO,
                            excess_quantity_exposure=ZERO,
                            other_unresolved_exposure=il_sub,
                            allocation_status="UNRESOLVED_ALLOCATION",
                            evidence_refs=[inv_ref, il_ref],
                        )
                    )
                    continue

                price_rec = price_out.by_po_line_id[matched_po_line_id]
                auth_price = price_rec.authoritative_unit_price
                buckets = rem_buckets[matched_po_line_id]

                unit_var = compute_variance_amount(il.billed_unit_price, auth_price)
                var_pct = compute_percentage_variance(il.billed_unit_price, auth_price)
                if var_pct > out.max_invoice_price_variance_pct:
                    out.max_invoice_price_variance_pct = var_pct

                # 1. Isolate unit price overcharge strictly on the billed quantity of THIS line
                pos_unit_excess = clamp_nonnegative(unit_var)
                l_price_hold = multiply_qty_price(il.billed_qty, pos_unit_excess)
                effective_unit_p = min(il.billed_unit_price, auth_price)

                # 2. Allocate billed_qty sequentially across disjoint remaining physical buckets
                rem_q = il.billed_qty
                q_acc = min(rem_q, buckets["accepted"])
                buckets["accepted"] -= q_acc
                rem_q -= q_acc

                q_pend = min(rem_q, buckets["pending"])
                buckets["pending"] -= q_pend
                rem_q -= q_pend

                q_rej = min(rem_q, buckets["rejected"])
                buckets["rejected"] -= q_rej
                rem_q -= q_rej

                q_undeliv = min(rem_q, buckets["undelivered"])
                buckets["undelivered"] -= q_undeliv
                rem_q -= q_undeliv

                q_over = min(rem_q, buckets["overdelivered"])
                buckets["overdelivered"] -= q_over
                rem_q -= q_over

                q_excess = rem_q

                l_supported = multiply_qty_price(q_acc, effective_unit_p)
                l_pend_hold = multiply_qty_price(q_pend, effective_unit_p)
                l_rej_hold = multiply_qty_price(q_rej, effective_unit_p)
                l_undeliv_hold = multiply_qty_price(q_undeliv, effective_unit_p)
                l_over_hold = multiply_qty_price(q_over, effective_unit_p)
                l_excess_exp = multiply_qty_price(q_excess, effective_unit_p)

                allocated_sum = sum_decimals(
                    (
                        l_supported,
                        l_price_hold,
                        l_pend_hold,
                        l_rej_hold,
                        l_undeliv_hold,
                        l_over_hold,
                        l_excess_exp,
                    )
                )
                l_other = clamp_nonnegative(il_sub - allocated_sum)

                # Apply blocking governance condition (missing contract / currency mismatch) without double counting
                if inv_blocks_payable:
                    l_other = sum_decimals((l_other, l_supported))
                    l_supported = ZERO

                inv_supported = sum_decimals((inv_supported, l_supported))
                inv_price_hold = sum_decimals((inv_price_hold, l_price_hold))
                inv_pend_hold = sum_decimals((inv_pend_hold, l_pend_hold))
                inv_rej_hold = sum_decimals((inv_rej_hold, l_rej_hold))
                inv_undeliv_hold = sum_decimals((inv_undeliv_hold, l_undeliv_hold))
                inv_over_hold = sum_decimals((inv_over_hold, l_over_hold))
                inv_excess_exp = sum_decimals((inv_excess_exp, l_excess_exp))
                inv_other_exp = sum_decimals((inv_other_exp, l_other))

                line_refs = [inv_ref, il_ref, *price_rec.evidence_refs]
                line_evals.append(
                    InvoiceLineEvaluation(
                        invoice_line_id=il.id,
                        invoice_id=inv.id,
                        line_number=il.line_number,
                        charge_type=il.charge_type,
                        material_sku=il.material_sku,
                        po_line_id=matched_po_line_id,
                        billed_qty=il.billed_qty,
                        billed_unit_price=il.billed_unit_price,
                        authoritative_unit_price=auth_price,
                        unit_price_variance=unit_var,
                        price_variance_pct=var_pct,
                        signed_line_subtotal=il_sub,
                        signed_tax_amount=il_tax,
                        signed_line_total=il_tot,
                        supported_payable=l_supported,
                        price_variance_hold=l_price_hold,
                        quality_pending_hold=l_pend_hold,
                        quality_rejection_hold=l_rej_hold,
                        undelivered_hold=l_undeliv_hold,
                        over_delivery_hold=l_over_hold,
                        excess_quantity_exposure=l_excess_exp,
                        other_unresolved_exposure=l_other,
                        allocation_status=alloc_status,
                        evidence_refs=line_refs,
                    )
                )
                trace.record(
                    formula_id="INV_LINE_WATERFALL_V1",
                    inputs={
                        "invoiceNumber": inv.invoice_number,
                        "lineNumber": il.line_number,
                        "billedQty": il.billed_qty,
                        "billedUnitPrice": il.billed_unit_price,
                        "authoritativeUnitPrice": auth_price,
                        "supportedPayable": l_supported,
                        "priceVarianceHold": l_price_hold,
                        "qualityPendingHold": l_pend_hold,
                        "qualityRejectionHold": l_rej_hold,
                        "undeliveredHold": l_undeliv_hold,
                        "overDeliveryHold": l_over_hold,
                        "excessQuantityExposure": l_excess_exp,
                        "otherUnresolvedExposure": l_other,
                    },
                    output_amount=l_supported,
                    source_refs=line_refs,
                    currency=inv.currency,
                )
        else:
            # Header-only invoice (no supplier_invoice_lines rows)
            if len(evidence.po_lines) == 1:
                only_pl = evidence.po_lines[0]
                price_rec = price_out.by_po_line_id[only_pl.id]
                auth_price = price_rec.authoritative_unit_price
                buckets = rem_buckets[only_pl.id]

                ordered_ceiling = multiply_qty_price(only_pl.ordered_qty, auth_price)
                inv_price_hold = clamp_nonnegative(signed_sub - ordered_ceiling)
                if ordered_ceiling > ZERO and signed_sub > ordered_ceiling:
                    hdr_var_pct = compute_percentage_variance(signed_sub, ordered_ceiling)
                    if hdr_var_pct > out.max_invoice_price_variance_pct:
                        out.max_invoice_price_variance_pct = hdr_var_pct

                rem_val = min(signed_sub, ordered_ceiling)
                for bucket_name in ("accepted", "pending", "rejected", "undelivered", "overdelivered"):
                    cap_val = multiply_qty_price(buckets[bucket_name], auth_price)
                    take = min(rem_val, cap_val)
                    if auth_price > ZERO and take > ZERO:
                        consumed_qty = min(buckets[bucket_name], take / auth_price)
                        buckets[bucket_name] = clamp_nonnegative(buckets[bucket_name] - consumed_qty)
                    rem_val = clamp_nonnegative(rem_val - take)
                    if bucket_name == "accepted":
                        inv_supported = take
                    elif bucket_name == "pending":
                        inv_pend_hold = take
                    elif bucket_name == "rejected":
                        inv_rej_hold = take
                    elif bucket_name == "undelivered":
                        inv_undeliv_hold = take
                    elif bucket_name == "overdelivered":
                        inv_over_hold = take

                inv_other_exp = rem_val
                if inv_blocks_payable:
                    inv_other_exp = sum_decimals((inv_other_exp, inv_supported))
                    inv_supported = ZERO
            else:
                # Multi-line PO or missing PO with header-only invoice -> cannot guess allocation!
                out.has_unresolved_allocation = True
                inv_other_exp = signed_sub
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-UNRESOLVED-HEADER-INVOICE",
                        category="ALLOCATION",
                        severity="HIGH",
                        classification="INSUFFICIENT_EVIDENCE",
                        message=(
                            f"Header-only invoice '{inv.invoice_number}' cannot be allocated unambiguously "
                            f"across {len(evidence.po_lines)} PO lines without invoice line detail."
                        ),
                        blocks_payable=True,
                        evidence_refs=[inv_ref],
                    )
                )

        inv_hold = sum_decimals(
            (
                inv_price_hold,
                inv_pend_hold,
                inv_rej_hold,
                inv_undeliv_hold,
                inv_over_hold,
                inv_excess_exp,
                inv_other_exp,
            )
        )

        # Accumulate into exposure breakdown
        exp.supported_payable = sum_decimals((exp.supported_payable, inv_supported))
        exp.price_variance_hold = sum_decimals((exp.price_variance_hold, inv_price_hold))
        exp.quality_pending_hold = sum_decimals((exp.quality_pending_hold, inv_pend_hold))
        exp.quality_rejection_hold = sum_decimals((exp.quality_rejection_hold, inv_rej_hold))
        exp.undelivered_quantity_hold = sum_decimals((exp.undelivered_quantity_hold, inv_undeliv_hold))
        exp.over_delivery_hold = sum_decimals((exp.over_delivery_hold, inv_over_hold))
        exp.excess_quantity_exposure = sum_decimals((exp.excess_quantity_exposure, inv_excess_exp))
        exp.other_unresolved_exposure = sum_decimals((exp.other_unresolved_exposure, inv_other_exp))

        out.invoice_evaluations.append(
            InvoiceEvaluation(
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                document_type=inv.document_type,
                currency=inv.currency,
                source_currency=inv.source_currency,
                source_invoice_status=inv.source_invoice_status,
                related_invoice_id=inv.related_invoice_id,
                is_duplicate=False,
                duplicate_of_invoice_id=None,
                currency_mismatch=ccy_mismatch,
                signed_subtotal_amount=signed_sub,
                signed_tax_amount=signed_tax,
                rounding_adjustment_amount=rounding_adj,
                signed_total_amount=signed_tot,
                supported_payable=inv_supported,
                recommended_hold=inv_hold,
                price_variance_hold=inv_price_hold,
                quality_pending_hold=inv_pend_hold,
                quality_rejection_hold=inv_rej_hold,
                undelivered_hold=inv_undeliv_hold,
                over_delivery_hold=inv_over_hold,
                excess_quantity_exposure=inv_excess_exp,
                duplicate_invoice_exposure=ZERO,
                other_unresolved_exposure=inv_other_exp,
                line_evaluations=line_evals,
                evidence_refs=[inv_ref],
            )
        )

    # 3. Apply verified Credit Note adjustments cleanly (offsets holds first, then payable if credit exceeds holds)
    if exp.credit_note_adjustments < ZERO:
        credit_to_apply = abs(exp.credit_note_adjustments)
        for attr in (
            "price_variance_hold",
            "quality_rejection_hold",
            "quality_pending_hold",
            "undelivered_quantity_hold",
            "over_delivery_hold",
            "excess_quantity_exposure",
            "other_unresolved_exposure",
            "supported_payable",
        ):
            if credit_to_apply <= ZERO:
                break
            cur_val = getattr(exp, attr)
            offset = min(cur_val, credit_to_apply)
            setattr(exp, attr, sum_decimals((cur_val, -offset)))
            credit_to_apply = sum_decimals((credit_to_apply, -offset))

    exp.net_invoiced_base_amount = sum_decimals(
        (exp.gross_invoiced_base_amount, exp.credit_note_adjustments, exp.debit_note_adjustments)
    )
    exp.net_invoiced_total_with_tax = sum_decimals(
        (exp.net_invoiced_base_amount, exp.invoiced_tax_amount)
    )
    exp.total_recommended_hold = sum_decimals(
        (
            exp.price_variance_hold,
            exp.quality_rejection_hold,
            exp.quality_pending_hold,
            exp.undelivered_quantity_hold,
            exp.over_delivery_hold,
            exp.excess_quantity_exposure,
            exp.duplicate_invoice_exposure,
            exp.other_unresolved_exposure,
        )
    )

    trace.record(
        formula_id="EXPOSURE_TOTAL_RECONCILIATION_V1",
        inputs={
            "grossInvoicedBase": exp.gross_invoiced_base_amount,
            "creditNoteAdjustments": exp.credit_note_adjustments,
            "debitNoteAdjustments": exp.debit_note_adjustments,
            "netInvoicedBase": exp.net_invoiced_base_amount,
            "supportedPayable": exp.supported_payable,
            "totalRecommendedHold": exp.total_recommended_hold,
        },
        output_amount=exp.supported_payable,
        currency=gov_ccy,
    )

    return out
