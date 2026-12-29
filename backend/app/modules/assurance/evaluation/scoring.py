"""Deterministic Severity Aggregation & Advisory Case-Readiness Model (Phase 1, Task 11).

Strictly advisory: NEVER creates supplier assurance cases, NEVER starts SLA timers,
NEVER initiates payment holds or supplier communications.
"""
from __future__ import annotations

from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    CaseReadinessLevel,
    CaseReadinessRecommendation,
    FindingClassification,
    FindingSeverity,
)

_SEVERITY_RANK: dict[FindingSeverity, int] = {
    FindingSeverity.INFO: 0,
    FindingSeverity.LOW: 1,
    FindingSeverity.MEDIUM: 2,
    FindingSeverity.HIGH: 3,
    FindingSeverity.CRITICAL: 4,
}


def compute_overall_classification(findings: list[AssuranceFinding]) -> FindingClassification:
    classes = {f.classification for f in findings}
    if FindingClassification.CONFIRMED_DEVIATION in classes:
        return FindingClassification.CONFIRMED_DEVIATION
    if FindingClassification.CONFLICTING_EVIDENCE in classes:
        return FindingClassification.CONFLICTING_EVIDENCE
    if FindingClassification.INSUFFICIENT_EVIDENCE in classes:
        return FindingClassification.INSUFFICIENT_EVIDENCE
    if FindingClassification.POTENTIAL_DEVIATION in classes:
        return FindingClassification.POTENTIAL_DEVIATION
    return FindingClassification.NO_DEVIATION


def compute_highest_severity(findings: list[AssuranceFinding]) -> FindingSeverity:
    if not findings:
        return FindingSeverity.INFO
    return max((f.severity for f in findings), key=lambda s: _SEVERITY_RANK[s])


def build_case_readiness_recommendation(
    findings: list[AssuranceFinding],
) -> CaseReadinessRecommendation:
    confirmed = [
        f
        for f in findings
        if f.classification == FindingClassification.CONFIRMED_DEVIATION
        and f.severity in (FindingSeverity.HIGH, FindingSeverity.CRITICAL)
    ]
    if confirmed:
        categories = sorted({f.category.value for f in confirmed})
        return CaseReadinessRecommendation(
            readiness_level=CaseReadinessLevel.READY_FOR_INVESTIGATION,
            recommended_case_type=f"SUPPLIER_ASSURANCE_{categories[0]}",
            triggering_finding_ids=[f.finding_id for f in confirmed],
            rationale=(
                f"{len(confirmed)} high/critical confirmed deviation(s) detected across {', '.join(categories)}. "
                "Human approval is required before opening an assurance case or taking operational action."
            ),
        )

    review_needed = [
        f
        for f in findings
        if f.classification
        in (
            FindingClassification.CONFLICTING_EVIDENCE,
            FindingClassification.INSUFFICIENT_EVIDENCE,
            FindingClassification.POTENTIAL_DEVIATION,
            FindingClassification.CONFIRMED_DEVIATION,
        )
    ]
    if review_needed:
        return CaseReadinessRecommendation(
            readiness_level=CaseReadinessLevel.HUMAN_REVIEW_REQUIRED,
            recommended_case_type="EVIDENCE_CLARIFICATION_REVIEW",
            triggering_finding_ids=[f.finding_id for f in review_needed],
            rationale=(
                f"{len(review_needed)} finding(s) require human evidence verification, legal review, "
                "or supplier clarification before any operational action."
            ),
        )

    return CaseReadinessRecommendation(
        readiness_level=CaseReadinessLevel.NO_ACTION_REQUIRED,
        recommended_case_type=None,
        triggering_finding_ids=[],
        rationale="All evaluated contractual, delivery, quality, and financial checks passed with no deviations.",
    )
