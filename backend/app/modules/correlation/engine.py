"""Deterministic Cross-Source Evidence Correlation Engine (Phase 1, Task 10)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from app.modules.correlation.candidates import NormalizedRecordIndex
from app.modules.correlation.provenance import (
    compute_correlation_id,
    compute_correlation_idempotency_key,
)
from app.modules.correlation.repository import CorrelationRepository
from app.modules.correlation.rules import generate_all_correlation_candidates
from app.modules.correlation.schemas import (
    CorrelationAuditEvent,
    CorrelationBatchResult,
    CorrelationHistoryEntry,
    CorrelationProvenance,
    CorrelationRecord,
)
from app.modules.correlation.scoring import (
    DEFAULT_SCORING_CONFIG,
    CorrelationScoringConfig,
    score_correlation_candidate,
)
from app.modules.correlation.validators import validate_correlation_candidate
from app.modules.normalization.schemas import NormalizedRecordResult


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class CrossSourceCorrelationEngine:
    """Deterministic, explainable cross-source evidence correlation engine."""

    def __init__(
        self,
        repository: CorrelationRepository,
        scoring_config: CorrelationScoringConfig = DEFAULT_SCORING_CONFIG,
    ) -> None:
        self.repo = repository
        self.scoring_config = scoring_config

    def correlate(
        self,
        *,
        tenant_id: str,
        normalized_records: list[NormalizedRecordResult],
        actor_id: Optional[str] = None,
        actor_name: str = "Correlation Engine",
        actor_role: str = "SYSTEM",
    ) -> CorrelationBatchResult:
        idx = NormalizedRecordIndex.build(tenant_id=tenant_id, records=normalized_records)
        candidates = generate_all_correlation_candidates(idx)

        results: list[CorrelationRecord] = []
        created_count = 0
        duplicate_count = 0
        version_updated_count = 0
        state_counts: dict[str, int] = {}

        for cand in candidates:
            score = score_correlation_candidate(cand, self.scoring_config)
            validation = validate_correlation_candidate(
                cand, source_tenant_id=tenant_id, target_tenant_id=tenant_id
            )
            corr_id = compute_correlation_id(
                tenant_id=tenant_id,
                relationship_type=cand.relationship_type,
                source_entity_type=cand.source_entity_type,
                source_canonical_id=cand.source_canonical_id,
                target_entity_type=cand.target_entity_type,
                target_canonical_id=cand.target_canonical_id,
            )
            idem_key = compute_correlation_idempotency_key(
                tenant_id=tenant_id,
                relationship_type=cand.relationship_type,
                source_entity_type=cand.source_entity_type,
                source_canonical_id=cand.source_canonical_id,
                source_version_fingerprint=cand.source_version_fingerprint,
                target_entity_type=cand.target_entity_type,
                target_canonical_id=cand.target_canonical_id,
                target_version_fingerprint=cand.target_version_fingerprint,
                rule_id=cand.rule_id,
                rule_version=cand.rule_version,
            )
            now = _now_utc()

            # Concurrency-safe PostgreSQL atomic upsert path when backed by PostgresCorrelationRepository
            if hasattr(self.repo, "upsert_correlation"):
                prov = CorrelationProvenance(
                    tenant_id=tenant_id,
                    rule_id=cand.rule_id,
                    rule_version=cand.rule_version,
                    source_system=cand.source_system,
                    source_entity_type=cand.source_entity_type,
                    source_canonical_id=cand.source_canonical_id,
                    source_record_id=cand.source_record_id,
                    source_version_fingerprint=cand.source_version_fingerprint,
                    target_system=cand.target_system,
                    target_entity_type=cand.target_entity_type,
                    target_canonical_id=cand.target_canonical_id,
                    target_record_id=cand.target_record_id,
                    target_version_fingerprint=cand.target_version_fingerprint,
                    idempotency_key=idem_key,
                    created_at_utc=now,
                )
                init_hist = CorrelationHistoryEntry(
                    history_id=str(uuid4()),
                    correlation_id=corr_id,
                    tenant_id=tenant_id,
                    previous_state=None,
                    new_state=validation.recommended_state,
                    actor_id=actor_id,
                    actor_name=actor_name,
                    actor_role=actor_role,
                    reason=cand.human_review_reason or cand.ambiguity_reason or score.explanation,
                    decided_at_utc=now,
                    audit_reference="",
                )
                candidate_rec = CorrelationRecord(
                    correlation_id=corr_id,
                    tenant_id=tenant_id,
                    relationship_type=cand.relationship_type,
                    state=validation.recommended_state,
                    source_entity_type=cand.source_entity_type,
                    source_canonical_id=cand.source_canonical_id,
                    source_record_id=cand.source_record_id,
                    source_system=cand.source_system,
                    target_entity_type=cand.target_entity_type,
                    target_canonical_id=cand.target_canonical_id,
                    target_record_id=cand.target_record_id,
                    target_system=cand.target_system,
                    rule_id=cand.rule_id,
                    rule_version=cand.rule_version,
                    score=score,
                    matching_evidence=cand.matching_evidence,
                    conflicting_evidence=cand.conflicting_evidence,
                    validation=validation,
                    provenance=prov,
                    # Auto-verified deterministic Tier-1 matches have no human proposer;
                    # human-review proposals record proposed_by_actor_id for SoD enforcement.
                    proposed_by_actor_id=(
                        None if validation.recommended_state.value == "VERIFIED" else actor_id
                    ),
                    resolution_reason=cand.human_review_reason or cand.ambiguity_reason,
                    change_status="NEW",
                    history=[init_hist],
                )
                persisted = self.repo.upsert_correlation(
                    record=candidate_rec,
                    actor_id=actor_id,
                    actor_name=actor_name,
                    actor_role=actor_role,
                )
                if persisted.change_status == "UNCHANGED_DUPLICATE":
                    duplicate_count += 1
                elif persisted.change_status == "VERSION_UPDATED":
                    version_updated_count += 1
                else:
                    created_count += 1
                state_counts[persisted.state.value] = state_counts.get(persisted.state.value, 0) + 1
                results.append(persisted)
                continue

            existing = self.repo.get(tenant_id=tenant_id, correlation_id=corr_id)
            if existing is not None:
                if existing.provenance.idempotency_key == idem_key:
                    dup = existing.model_copy(update={"change_status": "UNCHANGED_DUPLICATE"})
                    duplicate_count += 1
                    state_counts[dup.state.value] = state_counts.get(dup.state.value, 0) + 1
                    results.append(dup)
                    continue
                # Source or target version changed -> distinguishable VERSION_UPDATED
                audit_id = f"aud_corr_{uuid4().hex[:12]}"
                hist_entry = CorrelationHistoryEntry(
                    history_id=str(uuid4()),
                    correlation_id=corr_id,
                    tenant_id=tenant_id,
                    previous_state=existing.state,
                    new_state=validation.recommended_state,
                    actor_id=actor_id,
                    actor_name=actor_name,
                    actor_role=actor_role,
                    reason="Source or target record version updated; re-evaluated deterministically.",
                    decided_at_utc=now,
                    audit_reference=audit_id,
                )
                prov = CorrelationProvenance(
                    tenant_id=tenant_id,
                    rule_id=cand.rule_id,
                    rule_version=cand.rule_version,
                    source_system=cand.source_system,
                    source_entity_type=cand.source_entity_type,
                    source_canonical_id=cand.source_canonical_id,
                    source_record_id=cand.source_record_id,
                    source_version_fingerprint=cand.source_version_fingerprint,
                    target_system=cand.target_system,
                    target_entity_type=cand.target_entity_type,
                    target_canonical_id=cand.target_canonical_id,
                    target_record_id=cand.target_record_id,
                    target_version_fingerprint=cand.target_version_fingerprint,
                    idempotency_key=idem_key,
                    created_at_utc=now,
                )
                updated = existing.model_copy(
                    update={
                        "state": validation.recommended_state,
                        "score": score,
                        "matching_evidence": cand.matching_evidence,
                        "conflicting_evidence": cand.conflicting_evidence,
                        "validation": validation,
                        "provenance": prov,
                        "change_status": "VERSION_UPDATED",
                        "history": [*existing.history, hist_entry],
                    }
                )
                self.repo.save(updated)
                self.repo.append_audit(
                    CorrelationAuditEvent(
                        audit_id=audit_id,
                        tenant_id=tenant_id,
                        actor_id=actor_id,
                        actor_name=actor_name,
                        actor_role=actor_role,
                        action="CORRELATION_VERSION_UPDATED",
                        correlation_id=corr_id,
                        details=f"{cand.relationship_type.value} updated on source version change ({existing.state.value} -> {updated.state.value}).",
                        created_at_utc=now,
                    )
                )
                version_updated_count += 1
                state_counts[updated.state.value] = state_counts.get(updated.state.value, 0) + 1
                results.append(updated)
                continue

            # Brand new correlation record
            audit_id = f"aud_corr_{uuid4().hex[:12]}"
            prov = CorrelationProvenance(
                tenant_id=tenant_id,
                rule_id=cand.rule_id,
                rule_version=cand.rule_version,
                source_system=cand.source_system,
                source_entity_type=cand.source_entity_type,
                source_canonical_id=cand.source_canonical_id,
                source_record_id=cand.source_record_id,
                source_version_fingerprint=cand.source_version_fingerprint,
                target_system=cand.target_system,
                target_entity_type=cand.target_entity_type,
                target_canonical_id=cand.target_canonical_id,
                target_record_id=cand.target_record_id,
                target_version_fingerprint=cand.target_version_fingerprint,
                idempotency_key=idem_key,
                created_at_utc=now,
            )
            init_hist = CorrelationHistoryEntry(
                history_id=str(uuid4()),
                correlation_id=corr_id,
                tenant_id=tenant_id,
                previous_state=None,
                new_state=validation.recommended_state,
                actor_id=actor_id,
                actor_name=actor_name,
                actor_role=actor_role,
                reason=cand.human_review_reason or cand.ambiguity_reason or score.explanation,
                decided_at_utc=now,
                audit_reference=audit_id,
            )
            rec = CorrelationRecord(
                correlation_id=corr_id,
                tenant_id=tenant_id,
                relationship_type=cand.relationship_type,
                state=validation.recommended_state,
                source_entity_type=cand.source_entity_type,
                source_canonical_id=cand.source_canonical_id,
                source_record_id=cand.source_record_id,
                source_system=cand.source_system,
                target_entity_type=cand.target_entity_type,
                target_canonical_id=cand.target_canonical_id,
                target_record_id=cand.target_record_id,
                target_system=cand.target_system,
                rule_id=cand.rule_id,
                rule_version=cand.rule_version,
                score=score,
                matching_evidence=cand.matching_evidence,
                conflicting_evidence=cand.conflicting_evidence,
                validation=validation,
                provenance=prov,
                proposed_by_actor_id=actor_id,
                resolution_reason=cand.human_review_reason or cand.ambiguity_reason,
                change_status="NEW",
                history=[init_hist],
            )
            self.repo.save(rec)
            self.repo.append_audit(
                CorrelationAuditEvent(
                    audit_id=audit_id,
                    tenant_id=tenant_id,
                    actor_id=actor_id,
                    actor_name=actor_name,
                    actor_role=actor_role,
                    action="CORRELATION_CREATED",
                    correlation_id=corr_id,
                    details=f"Created {cand.relationship_type.value} in state {rec.state.value} via {cand.rule_id}.",
                    created_at_utc=now,
                )
            )
            created_count += 1
            state_counts[rec.state.value] = state_counts.get(rec.state.value, 0) + 1
            results.append(rec)

        return CorrelationBatchResult(
            tenant_id=tenant_id,
            total_candidates=len(candidates),
            created_count=created_count,
            duplicate_count=duplicate_count,
            version_updated_count=version_updated_count,
            state_counts=state_counts,
            correlations=results,
        )
