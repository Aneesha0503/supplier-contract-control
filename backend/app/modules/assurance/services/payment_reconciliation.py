"""Deterministic Service Payment Reconciliation (Task 2D.2b-R1).

Reconciles `payment_references` strictly for the evaluated service invoice(s):
- Confirmed `PAID` amounts on pure SERVICE invoices or `EXPLICIT_LINE_LEVEL` mixed allocations
  reduce `remaining_payable_exposure` (verified settlement evidence).
- On `MIXED` invoices WITHOUT explicit line-level allocation evidence (`raw_metadata["lineAllocations"]`
  or `raw_metadata["domainAllocations"]`), computes a **proportional estimated** split using the
  exact largest-remainder (Hamilton) method so `allocated_goods + allocated_services + allocated_other
  == source_paid_amount` with ZERO rounding leakage.
- Estimated allocations are labeled `allocationBasis="PROPORTIONAL_ESTIMATED"`, `isEstimated=True`,
  and tracked in `estimated_service_payment_amount` — NEVER treated as verified service settlement
  evidence or silently folded into `confirmed_payments`.
- Unbalanced explicit allocations are NEVER silently adjusted; they emit an unresolved condition
  (`COND-SVC-PAYMENT-ALLOC-MISMATCH`) and are excluded from `confirmed_payments`.
- `SCHEDULED` / `HELD` / `PROCESSING` / `INITIATED` tracked as pending (not deducted).
- `REVERSED` / `CANCELLED` tracked separately and excluded from subtraction.
- Duplicate `payment_ref` against the same invoice excluded from double subtraction.
- Unallocated supplier payments (`invoice_id IS NULL`) preserved separately without deduction.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_DOWN
from typing import Any, Optional
from uuid import UUID

from app.core.money import LEDGER_QUANT, quantize_ledger
from app.modules.assurance.models import (
    EvidenceRef,
    PaymentReconciliationSummary,
    UnresolvedCondition,
    ZERO,
)
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.schemas import MixedInvoiceAllocation, ServiceExposureBreakdown
from app.modules.assurance.services.service_calculator import (
    TraceCollector,
    clamp_nonnegative,
    safe_decimal,
)

QUANT_STEP = Decimal("0.0001")


@dataclass
class ServicePaymentReconciliationOutput:
    summary: PaymentReconciliationSummary
    estimated_service_payment_amount: Decimal = ZERO
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)


def _proportional_hamilton_split(
    total_payment: Decimal,
    weights: dict[str, Decimal],
) -> tuple[dict[str, Decimal], Decimal]:
    """Split `total_payment` across domains proportionally with zero rounding leakage.

    Uses floor-quantization to `0.0001` followed by deterministic largest-remainder (tie-broken
    alphabetically by domain key: GOODS, OTHER, SERVICE) so the sum equals `total_payment` exactly.
    Returns `(allocated_by_domain, remainder_units_distributed_amount)`.
    """
    weight_sum = sum(weights.values(), Decimal("0"))
    if weight_sum <= Decimal("0"):
        return {k: ZERO for k in weights}, ZERO

    floors: dict[str, Decimal] = {}
    remainders: list[tuple[Decimal, str]] = []
    for k in sorted(weights.keys()):
        exact = (total_payment * weights[k]) / weight_sum
        floored = exact.quantize(LEDGER_QUANT, rounding=ROUND_DOWN)
        floors[k] = floored
        remainders.append((exact - floored, k))

    distributed_sum = sum(floors.values(), Decimal("0"))
    rem_amount = quantize_ledger(total_payment - distributed_sum)
    steps = int((rem_amount / QUANT_STEP).to_integral_value(rounding=ROUND_DOWN))
    # Sort descending by fractional remainder, tie-break deterministically by key name
    remainders.sort(key=lambda item: (-item[0], item[1]))
    for idx in range(steps):
        _, domain_key = remainders[idx % len(remainders)]
        floors[domain_key] = quantize_ledger(floors[domain_key] + QUANT_STEP)

    return floors, rem_amount


def _extract_explicit_mixed_allocation(
    raw_meta: Any,
    invoice_lines_by_id: dict[str, str],
) -> Optional[dict[str, Decimal]]:
    """Extract explicit SERVICE/GOODS/OTHER allocation from `payment.raw_metadata`, if provided."""
    if not isinstance(raw_meta, dict):
        return None
    dom = raw_meta.get("domainAllocations")
    if isinstance(dom, dict) and dom:
        svc = safe_decimal(dom.get("SERVICE", dom.get("service", 0)), ZERO) or ZERO
        gds = safe_decimal(dom.get("GOODS", dom.get("goods", 0)), ZERO) or ZERO
        oth = safe_decimal(dom.get("OTHER", dom.get("other", 0)), ZERO) or ZERO
        return {"SERVICE": quantize_ledger(svc), "GOODS": quantize_ledger(gds), "OTHER": quantize_ledger(oth)}

    line_allocs = raw_meta.get("lineAllocations")
    if isinstance(line_allocs, list) and line_allocs:
        totals = {"SERVICE": ZERO, "GOODS": ZERO, "OTHER": ZERO}
        for item in line_allocs:
            if not isinstance(item, dict):
                return None
            amt = safe_decimal(item.get("amount"), None)
            if amt is None or amt < Decimal("0"):
                return None
            ct = item.get("chargeType")
            if not ct and item.get("invoiceLineId"):
                ct = invoice_lines_by_id.get(str(item.get("invoiceLineId")))
            ct_up = str(ct or "").strip().upper()
            if ct_up == "SERVICE":
                totals["SERVICE"] = quantize_ledger(totals["SERVICE"] + amt)
            elif ct_up == "GOODS":
                totals["GOODS"] = quantize_ledger(totals["GOODS"] + amt)
            else:
                totals["OTHER"] = quantize_ledger(totals["OTHER"] + amt)
        return totals
    return None


def reconcile_service_payments(
    evidence: LoadedServiceEvidence,
    *,
    exposure: ServiceExposureBreakdown,
    mixed_allocations: dict[UUID, MixedInvoiceAllocation],
    trace: TraceCollector,
) -> ServicePaymentReconciliationOutput:
    ccy = exposure.currency
    summary = PaymentReconciliationSummary(currency=ccy)
    out = ServicePaymentReconciliationOutput(summary=summary)

    invoice_lines_by_id: dict[str, str] = {
        str(il.id): il.charge_type for il in evidence.invoice_lines
    }

    seen_refs: set[tuple[UUID, str]] = set()
    for p in evidence.payments:
        if p.invoice_id is None:
            continue
        source_paid = quantize_ledger(p.paid_amount)
        is_mixed = p.invoice_id in mixed_allocations

        p_ref = EvidenceRef(
            entity_type="PAYMENT_REFERENCE",
            entity_id=str(p.id),
            reference_code=p.payment_ref,
            source_system_id=str(p.source_system_id),
            external_record_id=p.external_record_id,
            evidence_state="VERIFIED" if p.payment_status == "PAID" else "UNVERIFIED",
        )

        # Determine domain allocation before counting
        allocation_basis = "DIRECT_SERVICE_INVOICE"
        is_estimated = False
        alloc_svc = source_paid
        alloc_gds = ZERO
        alloc_oth = ZERO
        rounding_rem = ZERO
        alloc_delta = ZERO
        alloc_unresolved = False

        if is_mixed:
            ma = mixed_allocations[p.invoice_id]
            explicit = _extract_explicit_mixed_allocation(p.raw_metadata, invoice_lines_by_id)
            if explicit is not None:
                exp_sum = quantize_ledger(explicit["SERVICE"] + explicit["GOODS"] + explicit["OTHER"])
                alloc_delta = quantize_ledger(source_paid - exp_sum)
                if alloc_delta == ZERO:
                    allocation_basis = "EXPLICIT_LINE_LEVEL"
                    is_estimated = False
                    alloc_svc = explicit["SERVICE"]
                    alloc_gds = explicit["GOODS"]
                    alloc_oth = explicit["OTHER"]
                else:
                    allocation_basis = "UNRESOLVED_ALLOCATION"
                    is_estimated = True
                    alloc_svc = ZERO
                    alloc_gds = explicit["GOODS"]
                    alloc_oth = explicit["OTHER"]
                    alloc_unresolved = True
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-SVC-PAYMENT-ALLOC-MISMATCH",
                            category="PAYMENT",
                            severity="HIGH",
                            classification="DATA_QUALITY_ISSUE",
                            message=(
                                f"Explicit allocation on mixed-invoice payment '{p.payment_ref}' sums to "
                                f"{exp_sum} {p.currency}, differing from source payment {source_paid} {p.currency} "
                                f"(delta={alloc_delta}). Excluded from verified settlement; not silently adjusted."
                            ),
                            blocks_payable=False,
                            evidence_refs=[p_ref],
                        )
                    )
            else:
                weights = {
                    "SERVICE": ma.service_lines_subtotal,
                    "GOODS": ma.goods_lines_subtotal,
                    "OTHER": ma.other_lines_subtotal,
                }
                if sum(weights.values(), Decimal("0")) <= Decimal("0"):
                    allocation_basis = "UNRESOLVED_ALLOCATION"
                    is_estimated = True
                    alloc_svc = ZERO
                    alloc_unresolved = True
                    out.unresolved_conditions.append(
                        UnresolvedCondition(
                            code="COND-SVC-PAYMENT-ALLOC-UNRESOLVABLE",
                            category="PAYMENT",
                            severity="HIGH",
                            classification="INSUFFICIENT_EVIDENCE",
                            message=(
                                f"Cannot compute proportional allocation for payment '{p.payment_ref}' on mixed "
                                f"invoice '{ma.invoice_number}' because domain line subtotals sum to zero."
                            ),
                            blocks_payable=False,
                            evidence_refs=[p_ref],
                        )
                    )
                else:
                    split, rounding_rem = _proportional_hamilton_split(source_paid, weights)
                    allocation_basis = "PROPORTIONAL_ESTIMATED"
                    is_estimated = True
                    alloc_svc = split["SERVICE"]
                    alloc_gds = split["GOODS"]
                    alloc_oth = split["OTHER"]
                    alloc_delta = quantize_ledger(source_paid - (alloc_svc + alloc_gds + alloc_oth))

        summary.payments.append(
            {
                "paymentId": str(p.id),
                "invoiceId": str(p.invoice_id),
                "paymentRef": p.payment_ref,
                "sourcePaidAmount": str(source_paid),
                "sourceCurrency": p.source_currency,
                "currency": p.currency,
                "paidAmount": str(source_paid),
                "allocationBasis": allocation_basis,
                "isEstimated": is_estimated,
                "allocatedServiceAmount": str(alloc_svc),
                "allocatedGoodsAmount": str(alloc_gds),
                "allocatedOtherAmount": str(alloc_oth),
                "roundingRemainderApplied": str(rounding_rem),
                "allocationReconciliationDelta": str(alloc_delta),
                "status": p.payment_status,
            }
        )

        if p.currency != ccy:
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-PAYMENT-CURRENCY-MISMATCH",
                    category="CURRENCY",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"Payment '{p.payment_ref}' currency {p.currency} differs from governing {ccy}.",
                    blocks_payable=False,
                    evidence_refs=[p_ref],
                )
            )
            continue

        if p.payment_status in ("REVERSED", "CANCELLED"):
            summary.reversed_or_cancelled_amount += alloc_svc
            continue

        key = (p.invoice_id, p.payment_ref.strip().upper())
        if key in seen_refs:
            summary.duplicate_payment_amount += alloc_svc
            summary.duplicate_payment_ids.append(str(p.id))
            out.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-DUPLICATE-PAYMENT-REF",
                    category="PAYMENT",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"Duplicate payment reference '{p.payment_ref}' excluded from double subtraction.",
                    blocks_payable=False,
                    evidence_refs=[p_ref],
                )
            )
            continue
        seen_refs.add(key)

        if alloc_unresolved:
            continue

        if p.payment_status == "PAID":
            if is_estimated:
                out.estimated_service_payment_amount += alloc_svc
                out.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-ESTIMATED-PAYMENT-ALLOCATION",
                        category="PAYMENT",
                        severity="LOW",
                        classification="INSUFFICIENT_EVIDENCE",
                        message=(
                            f"Payment '{p.payment_ref}' ({source_paid} {p.currency}) on mixed invoice has no "
                            f"explicit line-level allocation; {alloc_svc} {p.currency} is recorded as an "
                            "ESTIMATED service allocation, not verified settlement evidence."
                        ),
                        blocks_payable=False,
                        evidence_refs=[p_ref],
                    )
                )
            else:
                summary.confirmed_paid_amount += alloc_svc
        else:
            summary.pending_payment_amount += alloc_svc

    for up in evidence.unallocated_supplier_payments:
        amt = quantize_ledger(up.paid_amount)
        summary.unallocated_payment_amount += amt
        summary.unallocated_payment_ids.append(str(up.id))
        out.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-SVC-UNALLOCATED-PAYMENT",
                category="PAYMENT",
                severity="MEDIUM",
                classification="INSUFFICIENT_EVIDENCE",
                message=f"Unallocated supplier payment '{up.payment_ref}' ({amt} {up.currency}) preserved without invoice deduction.",
                blocks_payable=False,
                evidence_refs=[
                    EvidenceRef(
                        entity_type="PAYMENT_REFERENCE",
                        entity_id=str(up.id),
                        reference_code=up.payment_ref,
                        evidence_state="UNVERIFIED",
                    )
                ],
            )
        )

    summary.confirmed_paid_amount = quantize_ledger(summary.confirmed_paid_amount)
    out.estimated_service_payment_amount = quantize_ledger(out.estimated_service_payment_amount)
    summary.pending_payment_amount = quantize_ledger(summary.pending_payment_amount)
    summary.reversed_or_cancelled_amount = quantize_ledger(summary.reversed_or_cancelled_amount)
    summary.duplicate_payment_amount = quantize_ledger(summary.duplicate_payment_amount)
    summary.unallocated_payment_amount = quantize_ledger(summary.unallocated_payment_amount)

    # Verified settlement only for authoritative remaining payable & recovery
    summary.remaining_payable = clamp_nonnegative(exposure.supported_invoice_amount - summary.confirmed_paid_amount)
    summary.potential_recovery_amount = clamp_nonnegative(summary.confirmed_paid_amount - exposure.supported_invoice_amount)

    exposure.confirmed_payments = summary.confirmed_paid_amount
    exposure.estimated_service_payment_amount = out.estimated_service_payment_amount
    exposure.remaining_payable_exposure = summary.remaining_payable
    exposure.estimated_remaining_payable_after_estimates = clamp_nonnegative(
        exposure.supported_invoice_amount - summary.confirmed_paid_amount - out.estimated_service_payment_amount
    )
    exposure.potential_recovery_exposure = summary.potential_recovery_amount

    trace.record(
        formula_id="SVC_PAYMENT_RECONCILIATION",
        inputs={
            "supportedInvoiceAmount": exposure.supported_invoice_amount,
            "confirmedVerifiedPaidAmount": summary.confirmed_paid_amount,
            "estimatedServicePaymentAmount": out.estimated_service_payment_amount,
            "pendingPaymentAmount": summary.pending_payment_amount,
            "duplicatePaymentAmount": summary.duplicate_payment_amount,
            "unallocatedPaymentAmount": summary.unallocated_payment_amount,
        },
        output_amount=summary.remaining_payable,
        currency=ccy,
    )
    return out
