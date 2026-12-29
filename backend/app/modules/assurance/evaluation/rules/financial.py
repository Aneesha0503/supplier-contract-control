"""Financial Assurance Rules (EVAL-FIN-01..04) — 100% Python Decimal.

Distinguishes gross exposure, confirmed variance, credit/debit offsets, and proposed
recoverable amount without double-counting or assuming currency conversion/tax rates.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from app.modules.assurance.evaluation.findings import build_finding, q_money
from app.modules.assurance.evaluation.rules.contractual import AuthoritativeContractContext
from app.modules.assurance.evaluation.rules.quantity import QuantityMetrics
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvidencePointer,
    FindingCategory,
    FindingClassification,
    FindingSeverity,
    FinancialSummaryDTO,
)
from app.modules.normalization.schemas import NormalizedRecordResult


def evaluate_financial_rules(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    ctr_ctx: AuthoritativeContractContext,
    qty_metrics: QuantityMetrics,
    pos: list[NormalizedRecordResult],
    invoices: list[NormalizedRecordResult],
    credit_notes: list[NormalizedRecordResult],
    debit_notes: list[NormalizedRecordResult],
) -> tuple[FinancialSummaryDTO, list[AssuranceFinding]]:
    findings: list[AssuranceFinding] = []

    currencies: set[str] = set()
    if ctr_ctx.currency:
        currencies.add(ctr_ctx.currency)
    for rec in pos + invoices + credit_notes + debit_notes:
        c = (rec.canonical_payload or {}).get("currency")
        if c:
            currencies.add(str(c).upper())

    currency_mismatch = len(currencies) > 1
    primary_currency = ctr_ctx.currency or (sorted(currencies)[0] if currencies else None)

    # EVAL-FIN-03: Currency mismatch detection (never invents FX rates)
    if currency_mismatch:
        findings.append(
            build_finding(
                tenant_id=tenant_id,
                evaluation_id=evaluation_id,
                evaluation_version=evaluation_version,
                evaluated_at_utc=evaluated_at_utc,
                rule_id="EVAL-FIN-03",
                discriminator=f"CURRENCY:{','.join(sorted(currencies))}",
                category=FindingCategory.FINANCIAL,
                classification=FindingClassification.CONFLICTING_EVIDENCE,
                severity=FindingSeverity.HIGH,
                contract_number=ctr_ctx.contract_number,
                po_number=(pos[0].canonical_payload or {}).get("po_number") if pos else None,
                currency=primary_currency,
                explanation=(
                    f"Currency mismatch detected across evaluated records ({', '.join(sorted(currencies))}). "
                    "No exchange rate is assumed; manual financial reconciliation required."
                ),
                expected_value=ctr_ctx.currency or "Single consistent ISO-4217 currency",
                observed_value=sorted(currencies),
                conflicting_evidence=[f"Observed multiple currencies: {sorted(currencies)}"],
                recommended_next_action="Reconcile invoice currency against authoritative contract currency with AP.",
            )
        )

    # Ordered value & PO unit price map
    ordered_value = Decimal("0")
    po_unit_price_by_sku: dict[str, Decimal] = {}
    for po in pos:
        pp = po.canonical_payload or {}
        if pp.get("total_amount") is not None:
            ordered_value += Decimal(str(pp["total_amount"]))
        for line in pp.get("lines") or []:
            if line.get("sku_code") and line.get("unit_price") is not None:
                po_unit_price_by_sku[str(line["sku_code"])] = Decimal(str(line["unit_price"]))

    # Authoritative unit price lookup (Contract/Executed Amendment takes precedence over PO)
    def _auth_price(sku: str) -> Optional[Decimal]:
        return ctr_ctx.sku_unit_prices.get(sku) or po_unit_price_by_sku.get(sku)

    # EVAL-FIN-02: Duplicate invoice detection + total invoiced
    total_invoiced = Decimal("0")
    duplicate_exposure = Decimal("0")
    price_overcharge_exposure = Decimal("0")
    seen_inv_keys: dict[tuple[str, str, str], str] = {}
    duplicate_inv_nums: set[str] = set()

    for inv in invoices:
        ip = inv.canonical_payload or {}
        inv_num = str(ip.get("invoice_number") or inv.source_record_id)
        inv_total = Decimal(str(ip.get("source_total_amount") or "0"))
        total_invoiced += inv_total

        dup_key = (
            str(ip.get("supplier_code") or ""),
            str(ip.get("po_number") or ""),
            str(inv_total),
        )
        if dup_key in seen_inv_keys and ip.get("po_number"):
            first_inv = seen_inv_keys[dup_key]
            duplicate_inv_nums.add(inv_num)
            duplicate_exposure += inv_total
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-FIN-02",
                    discriminator=f"DUP:{first_inv}:{inv_num}",
                    category=FindingCategory.FINANCIAL,
                    classification=FindingClassification.CONFIRMED_DEVIATION,
                    severity=FindingSeverity.CRITICAL,
                    supplier_code=ip.get("supplier_code"),
                    contract_number=ip.get("contract_number") or ctr_ctx.contract_number,
                    po_number=ip.get("po_number"),
                    invoice_number=inv_num,
                    financial_exposure=inv_total,
                    currency=ip.get("currency") or primary_currency,
                    explanation=(
                        f"Duplicate invoice '{inv_num}' matches earlier invoice '{first_inv}' for PO "
                        f"'{ip.get('po_number')}' and amount {q_money(inv_total)} {ip.get('currency')}."
                    ),
                    expected_value=f"Single invoice ({first_inv}) for PO {ip.get('po_number')}",
                    observed_value=f"Duplicate invoice {inv_num} for {q_money(inv_total)}",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=inv.source_system.value,
                            entity_type=inv.entity_type.value,
                            source_record_id=inv.source_record_id,
                            canonical_id=inv.canonical_id,
                        )
                    ],
                    recommended_next_action="Place duplicate invoice under review and prevent duplicate disbursement.",
                )
            )
            continue
        seen_inv_keys[dup_key] = inv_num

        # EVAL-FIN-01: Invoice unit price vs authoritative contract/amendment rate
        for idx, line in enumerate(ip.get("lines") or []):
            sku = str(line.get("sku_code") or "")
            auth_p = _auth_price(sku)
            if auth_p is None or line.get("unit_price") is None or line.get("invoiced_qty") is None:
                continue
            inv_p = Decimal(str(line["unit_price"]))
            inv_q = Decimal(str(line["invoiced_qty"]))
            tol_limit = auth_p * (Decimal("1") + ctr_ctx.price_tolerance_pct / Decimal("100"))
            if inv_p > tol_limit:
                var_amt = (inv_p - auth_p) * inv_q
                price_overcharge_exposure += var_amt
                findings.append(
                    build_finding(
                        tenant_id=tenant_id,
                        evaluation_id=evaluation_id,
                        evaluation_version=evaluation_version,
                        evaluated_at_utc=evaluated_at_utc,
                        rule_id="EVAL-FIN-01",
                        discriminator=f"PRICE:{inv_num}:L{idx}",
                        category=FindingCategory.FINANCIAL,
                        classification=FindingClassification.CONFIRMED_DEVIATION,
                        severity=FindingSeverity.HIGH,
                        supplier_code=ip.get("supplier_code"),
                        contract_number=ip.get("contract_number") or ctr_ctx.contract_number,
                        po_number=ip.get("po_number"),
                        invoice_number=inv_num,
                        financial_exposure=var_amt,
                        currency=ip.get("currency") or primary_currency,
                        explanation=(
                            f"Invoice '{inv_num}' billed SKU '{sku}' at {q_money(inv_p)} vs authoritative "
                            f"contract price {q_money(auth_p)} (version {ctr_ctx.authoritative_version}), "
                            f"creating a price variance of {q_money(var_amt)} {ip.get('currency')} across {inv_q} units."
                        ),
                        expected_value=q_money(auth_p),
                        observed_value=q_money(inv_p),
                        supporting_evidence=[
                            EvidencePointer(
                                source_system=inv.source_system.value,
                                entity_type=inv.entity_type.value,
                                source_record_id=inv.source_record_id,
                                canonical_id=inv.canonical_id,
                            )
                        ],
                        recommended_next_action="Request supplier credit note for unit price overcharge above contracted rate.",
                    )
                )

    # EVAL-FIN-04: Credit & Debit note offsets (avoiding double-counting!)
    credit_debit_offset = Decimal("0")
    for note in credit_notes + debit_notes:
        np = note.canonical_payload or {}
        if np.get("normalized_total_amount") is not None:
            credit_debit_offset += Decimal(str(np["normalized_total_amount"]))

    # Compute QMS-accepted payable value, rejected value, quality-pending value
    primary_price: Optional[Decimal] = None
    if pos and (pos[0].canonical_payload or {}).get("lines"):
        sku0 = str((pos[0].canonical_payload or {})["lines"][0].get("sku_code") or "")
        primary_price = _auth_price(sku0)

    accepted_val = (qty_metrics.accepted_qty * primary_price) if primary_price is not None else Decimal("0")
    rejected_val = (qty_metrics.rejected_qty * primary_price) if primary_price is not None else Decimal("0")
    pending_val = (qty_metrics.quality_pending_qty * primary_price) if primary_price is not None else Decimal("0")
    qty_overbill_val = (qty_metrics.invoiced_excess_qty * primary_price) if primary_price is not None else Decimal("0")

    net_invoiced = total_invoiced + credit_debit_offset
    gross_exposure = duplicate_exposure + price_overcharge_exposure + qty_overbill_val
    # Confirmed variance = non-overlapping sum of duplicate + price overcharge + quantity overbill
    confirmed_variance = gross_exposure
    # Proposed recoverable amount nets out credit/debit offsets already issued (never negative)
    proposed_recoverable = max(Decimal("0"), confirmed_variance + credit_debit_offset)

    summary = FinancialSummaryDTO(
        currency=primary_currency,
        currencies_observed=sorted(currencies),
        currency_mismatch_detected=currency_mismatch,
        ordered_value=q_money(ordered_value),
        accepted_payable_value=q_money(accepted_val),
        rejected_value=q_money(rejected_val),
        quality_pending_value=q_money(pending_val),
        total_invoiced=q_money(total_invoiced),
        credit_debit_offset=q_money(credit_debit_offset),
        net_invoiced=q_money(net_invoiced),
        gross_exposure=q_money(gross_exposure),
        confirmed_variance=q_money(confirmed_variance),
        proposed_recoverable_amount=q_money(proposed_recoverable),
    )
    return summary, findings
