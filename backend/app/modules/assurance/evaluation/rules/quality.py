"""Quality Assurance Evaluation Rules (EVAL-QMS-01..03)."""
from __future__ import annotations

from datetime import date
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


def evaluate_quality_rules(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    ctr_ctx: AuthoritativeContractContext,
    inspections: list[NormalizedRecordResult],
    defects: list[NormalizedRecordResult],
    ncrs: list[NormalizedRecordResult],
    capas: list[NormalizedRecordResult],
    certificates: list[NormalizedRecordResult],
    as_of_date: Optional[date],
) -> list[AssuranceFinding]:
    findings: list[AssuranceFinding] = []

    # EVAL-QMS-01: Quality rejections & defects
    for insp in inspections:
        qp = insp.canonical_payload or {}
        rej = Decimal(str(qp.get("rejected_qty") or "0"))
        if rej > Decimal("0"):
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-QMS-01",
                    discriminator=str(qp.get("inspection_number") or insp.source_record_id),
                    category=FindingCategory.QUALITY,
                    classification=FindingClassification.CONFIRMED_DEVIATION,
                    severity=FindingSeverity.HIGH if rej >= Decimal("40") else FindingSeverity.MEDIUM,
                    supplier_code=qp.get("supplier_code"),
                    contract_number=qp.get("contract_number") or ctr_ctx.contract_number,
                    po_number=qp.get("po_number"),
                    explanation=(
                        f"QMS Inspection '{qp.get('inspection_number')}' rejected {rej} units "
                        f"(disposition={qp.get('disposition')}, required={qp.get('required_spec')}, measured={qp.get('measured_spec')})."
                    ),
                    expected_value=f"0 rejected units ({qp.get('required_spec')})",
                    observed_value=f"{rej} rejected ({qp.get('measured_spec')})",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=insp.source_system.value,
                            entity_type=insp.entity_type.value,
                            source_record_id=insp.source_record_id,
                            canonical_id=insp.canonical_id,
                            evidence_role="OPERATIONAL",
                        )
                    ],
                    recommended_next_action="Ensure rejected units are excluded from payable amount and tracked via NCR/CAPA.",
                )
            )

    # EVAL-QMS-02: High-severity NCRs & open/overdue CAPAs
    for ncr in ncrs:
        np = ncr.canonical_payload or {}
        sev_str = str(np.get("severity") or "MEDIUM").upper()
        sev = (
            FindingSeverity.CRITICAL
            if sev_str == "CRITICAL"
            else FindingSeverity.HIGH
            if sev_str in ("HIGH", "MAJOR")
            else FindingSeverity.MEDIUM
        )
        scrap_amt = Decimal(str(np["estimated_scrap_amount"])) if np.get("estimated_scrap_amount") else None
        findings.append(
            build_finding(
                tenant_id=tenant_id,
                evaluation_id=evaluation_id,
                evaluation_version=evaluation_version,
                evaluated_at_utc=evaluated_at_utc,
                rule_id="EVAL-QMS-02",
                discriminator=str(np.get("ncr_number") or ncr.source_record_id),
                category=FindingCategory.QUALITY,
                classification=FindingClassification.CONFIRMED_DEVIATION,
                severity=sev,
                supplier_code=np.get("supplier_code"),
                contract_number=np.get("contract_number") or ctr_ctx.contract_number,
                po_number=np.get("po_number"),
                financial_exposure=scrap_amt,
                currency=np.get("currency") or ctr_ctx.currency,
                explanation=(
                    f"NCR '{np.get('ncr_number')}' (severity={sev_str}, status={np.get('status')}) recorded "
                    f"{np.get('rejected_qty')} rejected units: {np.get('defect_summary')}."
                ),
                expected_value="Zero non-conformance reports",
                observed_value=f"{np.get('ncr_number')} ({sev_str} / {np.get('status')})",
                supporting_evidence=[
                    EvidencePointer(
                        source_system=ncr.source_system.value,
                        entity_type=ncr.entity_type.value,
                        source_record_id=ncr.source_record_id,
                        canonical_id=ncr.canonical_id,
                    )
                ],
                recommended_next_action="Verify CAPA closure evidence and supplier debit/credit settlement before release.",
            )
        )

    for capa in capas:
        cp = capa.canonical_payload or {}
        status = str(cp.get("status") or "").upper()
        due = _parse_date(cp.get("due_date"))
        is_overdue = bool(due and as_of_date and due < as_of_date and status not in ("CLOSED", "VERIFIED_CLOSED"))
        if is_overdue or status not in ("CLOSED", "VERIFIED_CLOSED"):
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-QMS-02",
                    discriminator=f"CAPA:{cp.get('capa_number') or capa.source_record_id}",
                    category=FindingCategory.QUALITY,
                    classification=FindingClassification.CONFIRMED_DEVIATION if is_overdue else FindingClassification.POTENTIAL_DEVIATION,
                    severity=FindingSeverity.HIGH if is_overdue else FindingSeverity.MEDIUM,
                    supplier_code=cp.get("supplier_code"),
                    contract_number=ctr_ctx.contract_number,
                    po_number=cp.get("po_number"),
                    explanation=(
                        f"CAPA '{cp.get('capa_number')}' (NCR={cp.get('ncr_number')}) is {status} "
                        f"(due_date={cp.get('due_date')}). Supplier promises do not constitute verified closure."
                    ),
                    expected_value="CAPA VERIFIED_CLOSED with QA evidence",
                    observed_value=f"{status} (due {cp.get('due_date')})",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=capa.source_system.value,
                            entity_type=capa.entity_type.value,
                            source_record_id=capa.source_record_id,
                            canonical_id=capa.canonical_id,
                        )
                    ],
                    recommended_next_action="Require QA verification of root-cause corrective action prior to closure.",
                )
            )

    # EVAL-QMS-03: Quality certificate verification status
    for cert in certificates:
        cep = cert.canonical_payload or {}
        vstat = str(cep.get("verification_status") or "").upper()
        if vstat and vstat not in ("VERIFIED", "VALID", "APPROVED", "PASSED"):
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-QMS-03",
                    discriminator=str(cep.get("certificate_number") or cert.source_record_id),
                    category=FindingCategory.QUALITY,
                    classification=FindingClassification.CONFLICTING_EVIDENCE if "REJECT" in vstat or "FAIL" in vstat else FindingClassification.INSUFFICIENT_EVIDENCE,
                    severity=FindingSeverity.MEDIUM,
                    supplier_code=cep.get("supplier_code"),
                    po_number=cep.get("po_number"),
                    explanation=f"Quality Certificate '{cep.get('certificate_number')}' has status '{vstat}'.",
                    expected_value="VERIFIED quality certificate",
                    observed_value=vstat,
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=cert.source_system.value,
                            entity_type=cert.entity_type.value,
                            source_record_id=cert.source_record_id,
                            canonical_id=cert.canonical_id,
                        )
                    ],
                    recommended_next_action="Obtain valid verified lab/mill quality certificate from supplier.",
                )
            )

    return findings
