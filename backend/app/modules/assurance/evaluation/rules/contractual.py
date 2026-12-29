"""Contractual Authority & Obligation Evaluation Rules (EVAL-CTR-01..03)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from app.modules.assurance.evaluation.findings import build_finding
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvidencePointer,
    FindingCategory,
    FindingClassification,
    FindingSeverity,
)
from app.modules.normalization.schemas import NormalizedRecordResult


@dataclass
class AuthoritativeContractContext:
    contract_number: Optional[str] = None
    currency: Optional[str] = None
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    authoritative_version: Optional[str] = None
    sku_unit_prices: dict[str, Decimal] = field(default_factory=dict)
    price_tolerance_pct: Decimal = Decimal("0")
    sla_delivery_grace_days: int = 0
    sla_ld_rate_pct_per_week: Decimal = Decimal("0")
    unsigned_drafts_excluded: list[str] = field(default_factory=list)
    contract_record: Optional[NormalizedRecordResult] = None


def _parse_date(val: Any) -> Optional[date]:
    if not val:
        return None
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def evaluate_contractual_authority(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    contracts: list[NormalizedRecordResult],
    amendments: list[NormalizedRecordResult],
    versions: list[NormalizedRecordResult],
    pos: list[NormalizedRecordResult],
    as_of_date: Optional[date],
) -> tuple[AuthoritativeContractContext, list[AssuranceFinding]]:
    findings: list[AssuranceFinding] = []
    ctx = AuthoritativeContractContext()

    if not contracts:
        return ctx, findings

    ctr = contracts[0]
    cp = ctr.canonical_payload or {}
    ctx.contract_record = ctr
    ctx.contract_number = cp.get("contract_number")
    ctx.currency = cp.get("currency")
    ctx.effective_from = _parse_date(cp.get("effective_from"))
    ctx.effective_to = _parse_date(cp.get("effective_to"))
    ctx.authoritative_version = cp.get("current_version") or "v1.0"
    if cp.get("price_tolerance_pct") is not None:
        ctx.price_tolerance_pct = Decimal(str(cp["price_tolerance_pct"]))
    if cp.get("sla_delivery_grace_days") is not None:
        ctx.sla_delivery_grace_days = int(cp["sla_delivery_grace_days"])
    if cp.get("sla_ld_rate_pct_per_week") is not None:
        ctx.sla_ld_rate_pct_per_week = Decimal(str(cp["sla_ld_rate_pct_per_week"]))

    # Load baseline contract schedule prices
    for item in cp.get("commercial_schedule") or []:
        if item.get("sku_code") and item.get("unit_price") is not None:
            ctx.sku_unit_prices[str(item["sku_code"])] = Decimal(str(item["unit_price"]))

    # Reference date for amendment effective-date resolution (order date if present, else as_of_date)
    ref_date = as_of_date
    if pos:
        po_order_date = _parse_date((pos[0].canonical_payload or {}).get("order_date"))
        if po_order_date:
            ref_date = po_order_date

    # Apply ONLY executed signed versions & amendments effective on ref_date; exclude unsigned drafts
    for amd in amendments:
        ap = amd.canonical_payload or {}
        if ctx.contract_number and ap.get("contract_number") != ctx.contract_number:
            continue
        amd_code = ap.get("amendment_code") or amd.source_record_id
        status_str = str(ap.get("source_status") or "").upper()
        signed_buyer = ap.get("signed_by_buyer")
        signed_sup = ap.get("signed_by_supplier")
        is_unsigned = (
            signed_buyer is False
            or signed_sup is False
            or "DRAFT" in status_str
            or "UNSIGNED" in status_str
        )
        if is_unsigned:
            ctx.unsigned_drafts_excluded.append(str(amd_code))
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-CTR-01",
                    discriminator=str(amd_code),
                    category=FindingCategory.CONTRACTUAL,
                    classification=FindingClassification.CONFLICTING_EVIDENCE,
                    severity=FindingSeverity.HIGH,
                    supplier_code=cp.get("supplier_code"),
                    contract_number=ctx.contract_number,
                    explanation=(
                        f"Amendment '{amd_code}' is unsigned/draft (status={status_str}, buyer_signed={signed_buyer}, "
                        f"supplier_signed={signed_sup}) and is strictly excluded from contractual authority."
                    ),
                    expected_value="Executed amendment signed by both buyer and supplier",
                    observed_value=f"{amd_code} ({status_str})",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=amd.source_system.value,
                            entity_type=amd.entity_type.value,
                            source_record_id=amd.source_record_id,
                            canonical_id=amd.canonical_id,
                            evidence_role="CONFLICTING",
                            excerpt=ap.get("summary"),
                        )
                    ],
                    conflicting_evidence=[f"Unsigned draft amendment {amd_code} cannot override signed contract terms."],
                    recommended_next_action="Route unsigned amendment to Legal & Procurement for formal execution or rejection.",
                )
            )
            continue

        # Executed amendment: apply only if effective_from <= ref_date (or no ref_date)
        amd_eff = _parse_date(ap.get("effective_from"))
        if amd_eff is None or ref_date is None or amd_eff <= ref_date:
            if ap.get("resulting_version"):
                ctx.authoritative_version = str(ap["resulting_version"])
            if ap.get("sku_code") and ap.get("new_unit_price") is not None:
                ctx.sku_unit_prices[str(ap["sku_code"])] = Decimal(str(ap["new_unit_price"]))

    # Also apply any ACTIVE/EFFECTIVE executed contract version schedule matching authoritative_version
    for ver in versions:
        vp = ver.canonical_payload or {}
        if ctx.contract_number and vp.get("contract_number") != ctx.contract_number:
            continue
        v_status = str(vp.get("source_version_status") or "").upper()
        if v_status in ("ACTIVE", "EFFECTIVE") and vp.get("version_label") == ctx.authoritative_version:
            for item in vp.get("commercial_schedule") or []:
                if item.get("sku_code") and item.get("unit_price") is not None:
                    ctx.sku_unit_prices[str(item["sku_code"])] = Decimal(str(item["unit_price"]))

    # EVAL-CTR-02: Expired contract check against PO order dates
    for po in pos:
        pp = po.canonical_payload or {}
        po_date = _parse_date(pp.get("order_date"))
        ctr_status = str(cp.get("source_status") or "").upper()
        expired_by_date = bool(ctx.effective_to and po_date and po_date > ctx.effective_to)
        expired_by_status = "EXPIRED" in ctr_status
        if expired_by_date or expired_by_status:
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-CTR-02",
                    discriminator=f"{ctx.contract_number}:{pp.get('po_number')}",
                    category=FindingCategory.CONTRACTUAL,
                    classification=FindingClassification.CONFIRMED_DEVIATION,
                    severity=FindingSeverity.HIGH,
                    supplier_code=pp.get("supplier_code") or cp.get("supplier_code"),
                    contract_number=ctx.contract_number,
                    po_number=pp.get("po_number"),
                    explanation=(
                        f"Purchase Order '{pp.get('po_number')}' (order_date={pp.get('order_date')}) references "
                        f"contract '{ctx.contract_number}' which expired on {ctx.effective_to} (status={ctr_status})."
                    ),
                    expected_value=f"Order date <= {ctx.effective_to} on active contract",
                    observed_value=f"order_date={pp.get('order_date')}, contract_status={ctr_status}",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=ctr.source_system.value,
                            entity_type=ctr.entity_type.value,
                            source_record_id=ctr.source_record_id,
                            canonical_id=ctr.canonical_id,
                            evidence_role="AUTHORITATIVE",
                        ),
                        EvidencePointer(
                            source_system=po.source_system.value,
                            entity_type=po.entity_type.value,
                            source_record_id=po.source_record_id,
                            canonical_id=po.canonical_id,
                            evidence_role="OPERATIONAL",
                        ),
                    ],
                    recommended_next_action="Verify renewal/extension agreement before approving payments under expired contract.",
                )
            )

    return ctx, findings
