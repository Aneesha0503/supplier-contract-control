"""Quantity & QMS-Verified Acceptance Rules (EVAL-QTY-01..03).

Strictly distinguishes QMS-verified accepted quantity, rejected quantity,
and quality-pending (uninspected) quantity — never treats delivered or rejected
quantities as accepted!
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from app.modules.assurance.evaluation.findings import build_finding, q_money
from app.modules.assurance.evaluation.rules.contractual import AuthoritativeContractContext
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvidencePointer,
    FindingCategory,
    FindingClassification,
    FindingSeverity,
    QuantitySummaryDTO,
)
from app.modules.normalization.schemas import NormalizedRecordResult


@dataclass
class QuantityMetrics:
    ordered_qty: Decimal = Decimal("0")
    delivered_qty: Decimal = Decimal("0")
    accepted_qty: Decimal = Decimal("0")
    rejected_qty: Decimal = Decimal("0")
    quality_pending_qty: Decimal = Decimal("0")
    invoiced_qty: Decimal = Decimal("0")
    invoiced_excess_qty: Decimal = Decimal("0")

    def to_dto(self) -> QuantitySummaryDTO:
        return QuantitySummaryDTO(
            ordered_qty=q_money(self.ordered_qty),
            delivered_qty=q_money(self.delivered_qty),
            accepted_qty=q_money(self.accepted_qty),
            rejected_qty=q_money(self.rejected_qty),
            quality_pending_qty=q_money(self.quality_pending_qty),
            invoiced_qty=q_money(self.invoiced_qty),
        )


def evaluate_quantity_rules(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    ctr_ctx: AuthoritativeContractContext,
    pos: list[NormalizedRecordResult],
    grns: list[NormalizedRecordResult],
    inspections: list[NormalizedRecordResult],
    invoices: list[NormalizedRecordResult],
) -> tuple[QuantityMetrics, list[AssuranceFinding]]:
    metrics = QuantityMetrics()
    findings: list[AssuranceFinding] = []

    # Ordered quantity across PO lines
    for po in pos:
        pp = po.canonical_payload or {}
        for line in pp.get("lines") or []:
            if line.get("ordered_qty") is not None:
                metrics.ordered_qty += Decimal(str(line["ordered_qty"]))

    # Delivered quantity across all GRNs (supports split/partial deliveries cleanly)
    grn_qty_by_num: dict[str, Decimal] = {}
    for grn in grns:
        gp = grn.canonical_payload or {}
        g_num = str(gp.get("grn_number") or grn.source_record_id)
        g_qty = Decimal("0")
        for line in gp.get("lines") or []:
            if line.get("received_qty") is not None:
                g_qty += Decimal(str(line["received_qty"]))
        grn_qty_by_num[g_num] = grn_qty_by_num.get(g_num, Decimal("0")) + g_qty
        metrics.delivered_qty += g_qty

    # QMS-verified accepted & rejected quantities per GRN (uninspected GRNs remain quality_pending!)
    inspected_grns: set[str] = set()
    for insp in inspections:
        qp = insp.canonical_payload or {}
        g_num = str(qp.get("grn_number") or "")
        if g_num:
            inspected_grns.add(g_num)
        if qp.get("accepted_qty") is not None:
            metrics.accepted_qty += Decimal(str(qp["accepted_qty"]))
        if qp.get("rejected_qty") is not None:
            metrics.rejected_qty += Decimal(str(qp["rejected_qty"]))

    for g_num, g_qty in grn_qty_by_num.items():
        if g_num not in inspected_grns:
            metrics.quality_pending_qty += g_qty

    # Invoiced quantity across positive invoices (excluding credit/debit notes & duplicate invoices counted once)
    seen_inv_sigs: set[tuple[str, str, str]] = set()
    for inv in invoices:
        ip = inv.canonical_payload or {}
        sig = (
            str(ip.get("po_number") or ""),
            str(ip.get("source_total_amount") or ""),
            str(len(ip.get("lines") or [])),
        )
        # Do not double-count exact duplicate invoice quantities in aggregate invoiced_qty
        if sig in seen_inv_sigs and ip.get("po_number"):
            continue
        seen_inv_sigs.add(sig)
        for line in ip.get("lines") or []:
            if line.get("invoiced_qty") is not None:
                metrics.invoiced_qty += Decimal(str(line["invoiced_qty"]))

    primary_po = (pos[0].canonical_payload or {}).get("po_number") if pos else None
    primary_sup = (pos[0].canonical_payload or {}).get("supplier_code") if pos else None
    primary_cur = (pos[0].canonical_payload or {}).get("currency") if pos else ctr_ctx.currency

    # EVAL-QTY-01: Over-delivery check (delivered > ordered)
    if metrics.ordered_qty > Decimal("0") and metrics.delivered_qty > metrics.ordered_qty:
        over_qty = metrics.delivered_qty - metrics.ordered_qty
        findings.append(
            build_finding(
                tenant_id=tenant_id,
                evaluation_id=evaluation_id,
                evaluation_version=evaluation_version,
                evaluated_at_utc=evaluated_at_utc,
                rule_id="EVAL-QTY-01",
                discriminator=f"OVER_DELIVERY:{primary_po}",
                category=FindingCategory.QUANTITY,
                classification=FindingClassification.CONFIRMED_DEVIATION,
                severity=FindingSeverity.MEDIUM,
                supplier_code=primary_sup,
                contract_number=ctr_ctx.contract_number,
                po_number=primary_po,
                explanation=f"Delivered quantity ({metrics.delivered_qty}) exceeds PO ordered quantity ({metrics.ordered_qty}) by {over_qty}.",
                expected_value=q_money(metrics.ordered_qty),
                observed_value=q_money(metrics.delivered_qty),
                recommended_next_action="Confirm whether over-delivery was pre-authorized by Procurement.",
            )
        )

    # EVAL-QTY-02: Uninspected (quality-pending) GRNs flagged as INSUFFICIENT_EVIDENCE
    if metrics.quality_pending_qty > Decimal("0"):
        findings.append(
            build_finding(
                tenant_id=tenant_id,
                evaluation_id=evaluation_id,
                evaluation_version=evaluation_version,
                evaluated_at_utc=evaluated_at_utc,
                rule_id="EVAL-QTY-02",
                discriminator=f"QMS_PENDING:{primary_po}",
                category=FindingCategory.QUANTITY,
                classification=FindingClassification.INSUFFICIENT_EVIDENCE,
                severity=FindingSeverity.MEDIUM,
                supplier_code=primary_sup,
                contract_number=ctr_ctx.contract_number,
                po_number=primary_po,
                explanation=(
                    f"{metrics.quality_pending_qty} delivered units lack a QMS inspection record. "
                    "Uninspected delivered units are classified as quality-pending, never as QMS-accepted."
                ),
                expected_value="QMS inspection recorded for every GRN",
                observed_value=f"quality_pending_qty={q_money(metrics.quality_pending_qty)}",
                missing_evidence=["QMS inspection record for uninspected Goods Receipt(s)"],
                recommended_next_action="Obtain QMS inspection disposition before releasing payment for uninspected units.",
            )
        )

    # EVAL-QTY-03: Invoiced quantity exceeds QMS-verified accepted quantity
    if inspections and metrics.invoiced_qty > metrics.accepted_qty:
        excess = metrics.invoiced_qty - metrics.accepted_qty
        metrics.invoiced_excess_qty = excess
        # Calculate exposure using authoritative unit price or PO unit price
        unit_price: Optional[Decimal] = None
        if pos:
            lines = (pos[0].canonical_payload or {}).get("lines") or []
            if lines:
                sku = str(lines[0].get("sku_code") or "")
                unit_price = ctr_ctx.sku_unit_prices.get(sku) or (
                    Decimal(str(lines[0]["unit_price"])) if lines[0].get("unit_price") else None
                )
        exposure = (excess * unit_price) if unit_price is not None else None
        findings.append(
            build_finding(
                tenant_id=tenant_id,
                evaluation_id=evaluation_id,
                evaluation_version=evaluation_version,
                evaluated_at_utc=evaluated_at_utc,
                rule_id="EVAL-QTY-03",
                discriminator=f"INV_EXCEEDS_ACCEPTED:{primary_po}",
                category=FindingCategory.QUANTITY,
                classification=FindingClassification.CONFIRMED_DEVIATION,
                severity=FindingSeverity.HIGH,
                supplier_code=primary_sup,
                contract_number=ctr_ctx.contract_number,
                po_number=primary_po,
                invoice_number=(invoices[0].canonical_payload or {}).get("invoice_number") if invoices else None,
                financial_exposure=exposure,
                currency=primary_cur,
                explanation=(
                    f"Invoiced quantity ({metrics.invoiced_qty}) exceeds QMS-verified accepted quantity "
                    f"({metrics.accepted_qty}) by {excess} units (rejected={metrics.rejected_qty}, quality_pending={metrics.quality_pending_qty})."
                ),
                expected_value=q_money(metrics.accepted_qty),
                observed_value=q_money(metrics.invoiced_qty),
                supporting_evidence=[
                    EvidencePointer(source_system=q.source_system.value, entity_type=q.entity_type.value, source_record_id=q.source_record_id, canonical_id=q.canonical_id)
                    for q in inspections
                ],
                recommended_next_action="Verify credit note / quantity adjustment before approving invoice settlement.",
            )
        )

    return metrics, findings
