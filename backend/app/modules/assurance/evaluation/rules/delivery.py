"""Delivery Assurance Rules (EVAL-DEL-01..03)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from app.modules.assurance.evaluation.findings import build_finding
from app.modules.assurance.evaluation.rules.contractual import AuthoritativeContractContext
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvidencePointer,
    FindingCategory,
    FindingClassification,
    FindingSeverity,
)
from app.modules.normalization.schemas import NormalizedRecordResult


def _parse_date(val) -> Optional[date]:
    if not val:
        return None
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def evaluate_delivery_rules(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    ctr_ctx: AuthoritativeContractContext,
    pos: list[NormalizedRecordResult],
    grns: list[NormalizedRecordResult],
    invoices: list[NormalizedRecordResult],
) -> list[AssuranceFinding]:
    findings: list[AssuranceFinding] = []
    po_by_num = {(p.canonical_payload or {}).get("po_number"): p for p in pos}

    # EVAL-DEL-01: Invoice submitted with zero supporting GRN -> INSUFFICIENT_EVIDENCE (never confirmed failure)
    if invoices and not grns:
        for inv in invoices:
            ip = inv.canonical_payload or {}
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-DEL-01",
                    discriminator=str(ip.get("invoice_number") or inv.source_record_id),
                    category=FindingCategory.DELIVERY,
                    classification=FindingClassification.INSUFFICIENT_EVIDENCE,
                    severity=FindingSeverity.HIGH,
                    supplier_code=ip.get("supplier_code"),
                    contract_number=ip.get("contract_number") or ctr_ctx.contract_number,
                    po_number=ip.get("po_number"),
                    invoice_number=ip.get("invoice_number"),
                    financial_exposure=Decimal(str(ip["source_total_amount"])) if ip.get("source_total_amount") else None,
                    currency=ip.get("currency"),
                    explanation=(
                        f"Invoice '{ip.get('invoice_number')}' has no supporting Goods Receipt Note (GRN). "
                        "Missing delivery evidence is classified as INSUFFICIENT_EVIDENCE, not confirmed supplier breach."
                    ),
                    expected_value=">= 1 Goods Receipt Note verifying physical delivery",
                    observed_value="0 GRNs",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=inv.source_system.value,
                            entity_type=inv.entity_type.value,
                            source_record_id=inv.source_record_id,
                            canonical_id=inv.canonical_id,
                            evidence_role="OPERATIONAL",
                        )
                    ],
                    missing_evidence=["Goods Receipt Note (GRN) from ERP", "Quality Inspection record from QMS"],
                    recommended_next_action="Request warehouse receipt confirmation and delivery proof before payment approval.",
                )
            )

    # EVAL-DEL-02 & EVAL-DEL-03: Check GRNs against PO promised schedule + SLA grace window and cancelled/expired POs
    for grn in grns:
        gp = grn.canonical_payload or {}
        po_num = gp.get("po_number")
        po_rec = po_by_num.get(po_num)
        if po_rec is None:
            continue
        pp = po_rec.canonical_payload or {}

        # EVAL-DEL-03: Delivery against cancelled or expired order
        po_status = str(pp.get("status") or "").upper()
        if po_status in ("CANCELLED", "CANCELED", "EXPIRED", "VOID"):
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-DEL-03",
                    discriminator=f"{po_num}:{gp.get('grn_number')}",
                    category=FindingCategory.DELIVERY,
                    classification=FindingClassification.CONFIRMED_DEVIATION,
                    severity=FindingSeverity.HIGH,
                    supplier_code=gp.get("supplier_code"),
                    contract_number=pp.get("contract_number") or ctr_ctx.contract_number,
                    po_number=po_num,
                    explanation=f"Goods Receipt '{gp.get('grn_number')}' was recorded against {po_status} PO '{po_num}'.",
                    expected_value="Active/Open Purchase Order",
                    observed_value=f"PO status={po_status}",
                    supporting_evidence=[
                        EvidencePointer(source_system=grn.source_system.value, entity_type=grn.entity_type.value, source_record_id=grn.source_record_id, canonical_id=grn.canonical_id),
                        EvidencePointer(source_system=po_rec.source_system.value, entity_type=po_rec.entity_type.value, source_record_id=po_rec.source_record_id, canonical_id=po_rec.canonical_id),
                    ],
                    recommended_next_action="Review unauthorized receipt against cancelled/expired order with Procurement.",
                )
            )

        # EVAL-DEL-02: Delivery delay beyond promised_delivery_date + contractual SLA grace days
        promised = _parse_date(pp.get("promised_delivery_date"))
        received = _parse_date(gp.get("receipt_date"))
        if promised and received:
            deadline = promised + timedelta(days=ctr_ctx.sla_delivery_grace_days)
            if received > deadline:
                delay_days = (received - promised).days
                grace_exceeded_days = (received - deadline).days
                # Compute contractual LD exposure if sla_ld_rate_pct_per_week is defined
                ld_exposure: Optional[Decimal] = None
                if ctr_ctx.sla_ld_rate_pct_per_week > Decimal("0") and pp.get("total_amount"):
                    weeks = Decimal((grace_exceeded_days + 6) // 7)
                    ld_exposure = (
                        Decimal(str(pp["total_amount"]))
                        * (ctr_ctx.sla_ld_rate_pct_per_week / Decimal("100"))
                        * weeks
                    )
                findings.append(
                    build_finding(
                        tenant_id=tenant_id,
                        evaluation_id=evaluation_id,
                        evaluation_version=evaluation_version,
                        evaluated_at_utc=evaluated_at_utc,
                        rule_id="EVAL-DEL-02",
                        discriminator=f"{po_num}:{gp.get('grn_number')}",
                        category=FindingCategory.DELIVERY,
                        classification=FindingClassification.CONFIRMED_DEVIATION,
                        severity=FindingSeverity.HIGH if delay_days >= 14 else FindingSeverity.MEDIUM,
                        supplier_code=gp.get("supplier_code"),
                        contract_number=pp.get("contract_number") or ctr_ctx.contract_number,
                        po_number=po_num,
                        financial_exposure=ld_exposure,
                        currency=pp.get("currency") or ctr_ctx.currency,
                        explanation=(
                            f"GRN '{gp.get('grn_number')}' arrived on {received.isoformat()}, {delay_days} days after "
                            f"promised date {promised.isoformat()} (exceeding {ctr_ctx.sla_delivery_grace_days}-day SLA grace window by {grace_exceeded_days} days)."
                        ),
                        expected_value=f"Receipt <= {deadline.isoformat()} (promised {promised.isoformat()} + {ctr_ctx.sla_delivery_grace_days}d grace)",
                        observed_value=received.isoformat(),
                        supporting_evidence=[
                            EvidencePointer(source_system=grn.source_system.value, entity_type=grn.entity_type.value, source_record_id=grn.source_record_id, canonical_id=grn.canonical_id),
                            EvidencePointer(source_system=po_rec.source_system.value, entity_type=po_rec.entity_type.value, source_record_id=po_rec.source_record_id, canonical_id=po_rec.canonical_id),
                        ],
                        recommended_next_action="Review delivery delay and contractual liquidated damages eligibility with Procurement.",
                    )
                )

    return findings
