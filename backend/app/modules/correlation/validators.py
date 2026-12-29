"""Deterministic Correlation Candidate Validator & 6-Point Compatibility Gate (Phase 1, Task 10).

Enforces:
  1. Closed entity-type allowlist (compatible with existing `correlation_links` + Task 9 entities).
  2. Strict same-tenant boundary (cross-tenant collisions rejected).
  3. No self-loops.
  4. Multiple candidate matches -> AMBIGUOUS (never silently verified).
  5. Conflicting evidence (unsigned drafts, conflicting versions, mismatched suppliers/currencies)
     -> blocks auto-verification (`PENDING_REVIEW` or `AMBIGUOUS`).
  6. Tier 4/5 indirect/contextual evidence -> `AI_PROPOSED` or `PENDING_REVIEW` (never auto-VERIFIED).
"""
from __future__ import annotations

from app.modules.correlation.schemas import (
    CorrelationCandidate,
    CorrelationState,
    CorrelationValidationResult,
    EvidencePriorityTier,
)
from app.modules.normalization.schemas import CanonicalEntityType

ALLOWED_CORRELATION_ENTITIES: set[str] = {e.value for e in CanonicalEntityType}

_AUTO_VERIFY_ELIGIBLE_TIERS: set[EvidencePriorityTier] = {
    EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
    EvidencePriorityTier.TIER_2_EXACT_CANONICAL_ID,
    EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
}


def validate_correlation_candidate(
    candidate: CorrelationCandidate,
    *,
    source_tenant_id: str,
    target_tenant_id: str,
) -> CorrelationValidationResult:
    passed: list[str] = []
    failed: list[str] = []

    # Check 1: Closed entity allowlist
    if (
        candidate.source_entity_type in ALLOWED_CORRELATION_ENTITIES
        and candidate.target_entity_type in ALLOWED_CORRELATION_ENTITIES
    ):
        passed.append("CLOSED_ENTITY_REGISTRY")
    else:
        failed.append("CLOSED_ENTITY_REGISTRY")

    # Check 2: Strict tenant isolation
    if source_tenant_id == target_tenant_id:
        passed.append("TENANT_BOUNDARY_MATCH")
    else:
        failed.append("CROSS_TENANT_COLLISION")

    # Check 3: No self-loop
    if not (
        candidate.source_entity_type == candidate.target_entity_type
        and candidate.source_canonical_id == candidate.target_canonical_id
    ):
        passed.append("NO_SELF_LOOP")
    else:
        failed.append("SELF_LOOP_PROHIBITED")

    # Check 4: Matching evidence required
    if len(candidate.matching_evidence) > 0:
        passed.append("EXPLICIT_MATCHING_EVIDENCE")
    else:
        failed.append("MISSING_MATCHING_EVIDENCE")

    # Check 5: Ambiguity & conflict evaluation
    has_error_conflict = any(c.severity == "ERROR" for c in candidate.conflicting_evidence)
    has_any_conflict = len(candidate.conflicting_evidence) > 0

    if not candidate.is_ambiguous:
        passed.append("UNAMBIGUOUS_TARGET")
    else:
        failed.append("AMBIGUOUS_MULTIPLE_TARGETS")

    if not has_any_conflict:
        passed.append("NO_CONFLICTING_EVIDENCE")
    else:
        failed.append("CONFLICTING_EVIDENCE_DETECTED")

    is_structurally_valid = (
        "CLOSED_ENTITY_REGISTRY" in passed
        and "TENANT_BOUNDARY_MATCH" in passed
        and "NO_SELF_LOOP" in passed
        and "EXPLICIT_MATCHING_EVIDENCE" in passed
    )

    if not is_structurally_valid:
        return CorrelationValidationResult(
            is_valid=False,
            auto_verify_eligible=False,
            checks_passed=passed,
            checks_failed=failed,
            recommended_state=CorrelationState.REJECTED,
        )

    if candidate.is_ambiguous:
        return CorrelationValidationResult(
            is_valid=True,
            auto_verify_eligible=False,
            checks_passed=passed,
            checks_failed=failed,
            recommended_state=CorrelationState.AMBIGUOUS,
        )

    if has_error_conflict or has_any_conflict or candidate.requires_human_review:
        return CorrelationValidationResult(
            is_valid=True,
            auto_verify_eligible=False,
            checks_passed=passed,
            checks_failed=failed,
            recommended_state=CorrelationState.PENDING_REVIEW,
        )

    if candidate.priority_tier not in _AUTO_VERIFY_ELIGIBLE_TIERS:
        return CorrelationValidationResult(
            is_valid=True,
            auto_verify_eligible=False,
            checks_passed=passed,
            checks_failed=failed,
            recommended_state=CorrelationState.AI_PROPOSED,
        )

    return CorrelationValidationResult(
        is_valid=True,
        auto_verify_eligible=True,
        checks_passed=passed,
        checks_failed=failed,
        recommended_state=CorrelationState.VERIFIED,
    )
