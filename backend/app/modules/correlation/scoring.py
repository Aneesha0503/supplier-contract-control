"""Deterministic, Configurable Explainable Scoring Framework (Phase 1, Task 10).

A high score is NEVER sufficient authority on its own to mark a relationship VERIFIED;
validation rules, ambiguity checks, and human-approval gates remain authoritative.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.modules.correlation.schemas import (
    CorrelationCandidate,
    EvidencePriorityTier,
    ScoreBreakdown,
)


@dataclass(frozen=True)
class CorrelationScoringConfig:
    tier_weights: dict[EvidencePriorityTier, float] = field(
        default_factory=lambda: {
            EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID: 0.92,
            EvidencePriorityTier.TIER_2_EXACT_CANONICAL_ID: 0.90,
            EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF: 0.85,
            EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF: 0.75,
            EvidencePriorityTier.TIER_5_CONTEXTUAL_METADATA: 0.55,
        }
    )
    corroborating_evidence_step: float = 0.04
    max_corroborating_bonus: float = 0.08
    warning_conflict_penalty: float = 0.15
    error_conflict_penalty: float = 0.35
    ambiguity_penalty: float = 0.30


DEFAULT_SCORING_CONFIG = CorrelationScoringConfig()


def score_correlation_candidate(
    candidate: CorrelationCandidate,
    config: CorrelationScoringConfig = DEFAULT_SCORING_CONFIG,
) -> ScoreBreakdown:
    base = config.tier_weights.get(candidate.priority_tier, 0.50)
    extra_evidence = max(0, len(candidate.matching_evidence) - 1)
    bonus = min(config.max_corroborating_bonus, extra_evidence * config.corroborating_evidence_step)

    conflict_pen = 0.0
    for c in candidate.conflicting_evidence:
        conflict_pen += (
            config.error_conflict_penalty if c.severity == "ERROR" else config.warning_conflict_penalty
        )
    conflict_pen = min(1.0, round(conflict_pen, 4))

    ambig_pen = config.ambiguity_penalty if candidate.is_ambiguous else 0.0
    final = max(0.0, min(1.0, round(base + bonus - conflict_pen - ambig_pen, 4)))

    parts = [
        f"Base {base:.2f} ({candidate.priority_tier.value})",
        f"+{bonus:.2f} corroborating evidence ({len(candidate.matching_evidence)} items)",
    ]
    if conflict_pen > 0:
        parts.append(f"-{conflict_pen:.2f} conflict penalty ({len(candidate.conflicting_evidence)} conflicts)")
    if ambig_pen > 0:
        parts.append(f"-{ambig_pen:.2f} ambiguity penalty")
    parts.append(f"= {final:.4f} (rule {candidate.rule_id} v{candidate.rule_version})")

    return ScoreBreakdown(
        base_tier_score=round(base, 4),
        corroborating_bonus=round(bonus, 4),
        conflict_penalty=conflict_pen,
        ambiguity_penalty=ambig_pen,
        final_score=final,
        explanation="; ".join(parts),
    )
