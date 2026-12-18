"""Payment Reference Reconciliation & Remaining Payable / Overpayment Recovery Engine (Task 2C.3).

Rules:
- Matches `payment_references` strictly to linked invoices; NEVER invents a payment allocation table.
- Counts ONLY `payment_status == 'PAID'` (non-duplicate, currency-matched) toward `confirmed_paid_amount`.
- Keeps `SCHEDULED`, `HELD`, and `PROCESSING` separately as `pending_payment_amount` (never assumes
  completed bank settlement).
- Excludes `REVERSED` and `CANCELLED` payments from confirmed paid totals.
- Preserves unallocated supplier payments (`invoice_id IS NULL`) explicitly in `unallocated_payment_amount`
  and NEVER subtracts them from a specific invoice payable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.core.money import quantize_ledger
from app.modules.assurance.evidence_loader import LoadedAssuranceEvidence
from app.modules.assurance.financial_calculator import (
    TraceCollector,
    clamp_nonnegative,
    sum_decimals,
)
from app.modules.assurance.models import (
    ZERO,
    EvidenceRef,
    FinancialExposureBreakdown,
    PaymentReconciliationSummary,
    UnresolvedCondition,
)


@dataclass
class PaymentReconciliationOutput:
    summary: PaymentReconciliationSummary
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)


def reconcile_payments(
    evidence: LoadedAssuranceEvidence,
    *,
    exposure: FinancialExposureBreakdown,
    trace: TraceCollector,
) -> PaymentReconciliationOutput:
    gov_ccy = exposure.currency
    summary = PaymentReconciliationSummary(currency=gov_ccy)
    unresolved: list[UnresolvedCondition] = []

    seen_refs: set[tuple[str, str]] = set()  # (invoice_id_or_none, payment_ref_upper)

    for pay in evidence.payments:
        amt = quantize_ledger(pay.paid_amount)
        pay_ref_key = (str(pay.invoice_id), pay.payment_ref.strip().upper())
        ev_ref = EvidenceRef(
            entity_type="PAYMENT_REFERENCE",
            entity_id=str(pay.id),
            reference_code=pay.payment_ref,
            source_system_id=str(pay.source_system_id),
            external_record_id=pay.external_record_id,
            evidence_state="VERIFIED",
            note=f"status={pay.payment_status}, amount={amt} {pay.currency}",
        )

        if pay.payment_status in ("REVERSED", "CANCELLED"):
            summary.reversed_or_cancelled_amount = sum_decimals(
                (summary.reversed_or_cancelled_amount, amt)
            )
            summary.payments.append(
                {
                    "paymentId": str(pay.id),
                    "paymentRef": pay.payment_ref,
                    "invoiceId": str(pay.invoice_id) if pay.invoice_id else None,
                    "currency": pay.currency,
                    "paidAmount": str(amt),
                    "paymentStatus": pay.payment_status,
                    "classification": "REVERSED_OR_CANCELLED",
                }
            )
            continue

        if pay_ref_key in seen_refs:
            summary.duplicate_payment_amount = sum_decimals((summary.duplicate_payment_amount, amt))
            summary.duplicate_payment_ids.append(str(pay.id))
            unresolved.append(
                UnresolvedCondition(
                    code="COND-DUPLICATE-PAYMENT-REF",
                    category="PAYMENT",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Duplicate payment reference '{pay.payment_ref}' ({pay.currency} {amt}) "
                        "detected on the same invoice; excluded from double subtraction."
                    ),
                    blocks_payable=False,
                    evidence_refs=[ev_ref],
                )
            )
            summary.payments.append(
                {
                    "paymentId": str(pay.id),
                    "paymentRef": pay.payment_ref,
                    "invoiceId": str(pay.invoice_id) if pay.invoice_id else None,
                    "currency": pay.currency,
                    "paidAmount": str(amt),
                    "paymentStatus": pay.payment_status,
                    "classification": "DUPLICATE_PAYMENT_REF",
                }
            )
            continue
        seen_refs.add(pay_ref_key)

        if pay.currency != gov_ccy:
            summary.unallocated_payment_amount = sum_decimals((summary.unallocated_payment_amount, amt))
            summary.unallocated_payment_ids.append(str(pay.id))
            unresolved.append(
                UnresolvedCondition(
                    code="COND-PAYMENT-CURRENCY-MISMATCH",
                    category="PAYMENT",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Payment '{pay.payment_ref}' currency ({pay.currency}) differs from governing "
                        f"currency ({gov_ccy}); not subtracted from remaining payable."
                    ),
                    blocks_payable=False,
                    evidence_refs=[ev_ref],
                )
            )
            summary.payments.append(
                {
                    "paymentId": str(pay.id),
                    "paymentRef": pay.payment_ref,
                    "invoiceId": str(pay.invoice_id) if pay.invoice_id else None,
                    "currency": pay.currency,
                    "paidAmount": str(amt),
                    "paymentStatus": pay.payment_status,
                    "classification": "CURRENCY_MISMATCH",
                }
            )
            continue

        if pay.payment_status == "PAID":
            summary.confirmed_paid_amount = sum_decimals((summary.confirmed_paid_amount, amt))
            classification = "CONFIRMED_PAID"
        else:
            # SCHEDULED | HELD | PROCESSING — never assume settled!
            summary.pending_payment_amount = sum_decimals((summary.pending_payment_amount, amt))
            classification = "PENDING_SETTLEMENT"

        summary.payments.append(
            {
                "paymentId": str(pay.id),
                "paymentRef": pay.payment_ref,
                "invoiceId": str(pay.invoice_id) if pay.invoice_id else None,
                "currency": pay.currency,
                "paidAmount": str(amt),
                "paymentStatus": pay.payment_status,
                "classification": classification,
            }
        )

    # Preserve unallocated supplier payments (invoice_id IS NULL) WITHOUT subtracting from payable!
    for upay in evidence.unallocated_supplier_payments:
        if upay.payment_status in ("REVERSED", "CANCELLED"):
            continue
        uamt = quantize_ledger(upay.paid_amount)
        summary.unallocated_payment_amount = sum_decimals((summary.unallocated_payment_amount, uamt))
        summary.unallocated_payment_ids.append(str(upay.id))
        ev_ref = EvidenceRef(
            entity_type="PAYMENT_REFERENCE",
            entity_id=str(upay.id),
            reference_code=upay.payment_ref,
            source_system_id=str(upay.source_system_id),
            external_record_id=upay.external_record_id,
            evidence_state="UNVERIFIED",
            note=f"Unallocated supplier payment ({upay.payment_status}, {upay.currency} {uamt})",
        )
        unresolved.append(
            UnresolvedCondition(
                code="COND-UNALLOCATED-PAYMENT",
                category="PAYMENT",
                severity="MEDIUM",
                classification="INSUFFICIENT_EVIDENCE",
                message=(
                    f"Supplier payment reference '{upay.payment_ref}' ({upay.currency} {uamt}) has no "
                    "invoice_id allocation and was NOT subtracted from invoice remaining payable."
                ),
                blocks_payable=False,
                evidence_refs=[ev_ref],
            )
        )
        summary.payments.append(
            {
                "paymentId": str(upay.id),
                "paymentRef": upay.payment_ref,
                "invoiceId": None,
                "currency": upay.currency,
                "paidAmount": str(uamt),
                "paymentStatus": upay.payment_status,
                "classification": "UNALLOCATED",
            }
        )

    # Compute remaining payable & potential overpayment recovery
    summary.remaining_payable = clamp_nonnegative(
        exposure.supported_payable - summary.confirmed_paid_amount
    )
    summary.potential_recovery_amount = clamp_nonnegative(
        summary.confirmed_paid_amount - exposure.supported_payable
    )

    exposure.previously_paid_amount = summary.confirmed_paid_amount
    exposure.remaining_payable = summary.remaining_payable
    exposure.potential_recovery_amount = summary.potential_recovery_amount

    trace.record(
        formula_id="PAYMENT_BALANCE_V1",
        inputs={
            "supportedPayable": exposure.supported_payable,
            "confirmedPaidAmount": summary.confirmed_paid_amount,
            "pendingPaymentAmount": summary.pending_payment_amount,
            "unallocatedPaymentAmount": summary.unallocated_payment_amount,
            "remainingPayable": summary.remaining_payable,
            "potentialRecoveryAmount": summary.potential_recovery_amount,
        },
        output_amount=summary.remaining_payable,
        currency=gov_ccy,
    )

    return PaymentReconciliationOutput(summary=summary, unresolved_conditions=unresolved)
