"""Tenant-Isolated Correlation Repository, Review FSM & SoD Service (Phase 1, Task 10)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, Protocol
from uuid import uuid4

from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.modules.correlation.schemas import (
    CorrelationAuditEvent,
    CorrelationHistoryEntry,
    CorrelationRecord,
    CorrelationState,
)

# Explicit Relationship State Machine
ALLOWED_CORRELATION_TRANSITIONS: dict[CorrelationState, set[CorrelationState]] = {
    CorrelationState.AI_PROPOSED: {
        CorrelationState.VERIFIED,
        CorrelationState.PENDING_REVIEW,
        CorrelationState.REJECTED,
    },
    CorrelationState.PENDING_REVIEW: {
        CorrelationState.VERIFIED,
        CorrelationState.REJECTED,
    },
    CorrelationState.AMBIGUOUS: {
        CorrelationState.VERIFIED,
        CorrelationState.PENDING_REVIEW,
        CorrelationState.REJECTED,
    },
    CorrelationState.VERIFIED: {
        CorrelationState.REVOKED,
    },
    CorrelationState.REJECTED: set(),
    CorrelationState.REVOKED: set(),
}


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class CorrelationRepository(Protocol):
    def save(self, record: CorrelationRecord) -> None: ...
    def get(self, *, tenant_id: str, correlation_id: str) -> Optional[CorrelationRecord]: ...
    def list_all(
        self,
        *,
        tenant_id: str,
        state: Optional[CorrelationState] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
    ) -> list[CorrelationRecord]: ...
    def append_audit(self, event: CorrelationAuditEvent) -> None: ...
    def list_audits(self, *, tenant_id: str) -> list[CorrelationAuditEvent]: ...


class InMemoryCorrelationRepository:
    """Tenant-isolated in-memory store (pre-Migration 0010 runtime & isolated tests)."""

    def __init__(self) -> None:
        self._records: dict[str, CorrelationRecord] = {}
        self._audits: list[CorrelationAuditEvent] = []

    def clear(self) -> None:
        self._records.clear()
        self._audits.clear()

    def save(self, record: CorrelationRecord) -> None:
        self._records[record.correlation_id] = record.model_copy(deep=True)

    def get(self, *, tenant_id: str, correlation_id: str) -> Optional[CorrelationRecord]:
        rec = self._records.get(correlation_id)
        if rec is None or rec.tenant_id != tenant_id:
            return None
        return rec.model_copy(deep=True)

    def list_all(
        self,
        *,
        tenant_id: str,
        state: Optional[CorrelationState] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
    ) -> list[CorrelationRecord]:
        items = [r.model_copy(deep=True) for r in self._records.values() if r.tenant_id == tenant_id]
        if state is not None:
            items = [r for r in items if r.state == state]
        if entity_type:
            et = entity_type.strip().upper()
            items = [
                r
                for r in items
                if r.source_entity_type == et or r.target_entity_type == et
            ]
        if entity_id:
            eid = entity_id.strip()
            items = [
                r
                for r in items
                if r.source_canonical_id == eid
                or r.target_canonical_id == eid
                or r.source_record_id == eid
                or r.target_record_id == eid
            ]
        items.sort(key=lambda r: (r.relationship_type.value, r.source_record_id, r.target_record_id))
        return items

    def append_audit(self, event: CorrelationAuditEvent) -> None:
        self._audits.append(event.model_copy(deep=True))

    def list_audits(self, *, tenant_id: str) -> list[CorrelationAuditEvent]:
        return [a.model_copy(deep=True) for a in self._audits if a.tenant_id == tenant_id]


class CorrelationReviewService:
    """RBAC, SoD, and FSM-enforced governance service for cross-source correlations."""

    def __init__(self, repo: CorrelationRepository) -> None:
        self.repo = repo

    def _require_perm(self, actor: CurrentUser, permission: str) -> None:
        if not actor.has_permission(permission):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN",
                message=f"Role '{actor.role_label}' lacks required permission '{permission}'.",
            )

    def _transition(
        self,
        *,
        actor: CurrentUser,
        correlation_id: str,
        target_state: CorrelationState,
        reason: str,
        action_name: str,
    ) -> CorrelationRecord:
        self._require_perm(actor, "case:verify_evidence")
        if hasattr(self.repo, "transition_relationship"):
            return self.repo.transition_relationship(
                actor=actor,
                correlation_id=correlation_id,
                target_state=target_state,
                reason=reason,
                action_name=action_name,
            )
        tenant_id = str(actor.organization_id)
        rec = self.repo.get(tenant_id=tenant_id, correlation_id=correlation_id)
        if rec is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_NOT_FOUND",
                message="Correlation relationship not found in your organization.",
            )

        # SoD: an actor who proposed/submitted a correlation cannot self-approve it
        if (
            target_state == CorrelationState.VERIFIED
            and rec.proposed_by_actor_id is not None
            and rec.proposed_by_actor_id == str(actor.id)
        ):
            self.repo.append_audit(
                CorrelationAuditEvent(
                    audit_id=f"aud_corr_{uuid4().hex[:12]}",
                    tenant_id=tenant_id,
                    actor_id=str(actor.id),
                    actor_name=actor.full_name,
                    actor_role=actor.role,
                    action="CORRELATION_APPROVAL_BLOCKED_SOD",
                    correlation_id=rec.correlation_id,
                    outcome="DENIED",
                    details="Blocked self-approval of proposed correlation relationship.",
                    created_at_utc=_now_utc(),
                )
            )
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message="Separation of duties violation: you cannot approve a correlation you proposed.",
            )

        allowed = ALLOWED_CORRELATION_TRANSITIONS.get(rec.state, set())
        if target_state not in allowed:
            raise ApiException(
                status_code=409,
                code="INVALID_STATE_TRANSITION",
                message=f"Correlation state cannot transition from {rec.state.value} to {target_state.value}.",
            )

        now = _now_utc()
        audit_id = f"aud_corr_{uuid4().hex[:12]}"
        hist = CorrelationHistoryEntry(
            history_id=str(uuid4()),
            correlation_id=rec.correlation_id,
            tenant_id=tenant_id,
            previous_state=rec.state,
            new_state=target_state,
            actor_id=str(actor.id),
            actor_name=actor.full_name,
            actor_role=actor.role,
            reason=reason,
            decided_at_utc=now,
            audit_reference=audit_id,
        )
        updated = rec.model_copy(
            update={
                "state": target_state,
                "reviewed_by_id": str(actor.id),
                "reviewed_by_name": actor.full_name,
                "reviewed_at_utc": now,
                "resolution_reason": reason,
                "history": [*rec.history, hist],
            }
        )
        self.repo.save(updated)
        self.repo.append_audit(
            CorrelationAuditEvent(
                audit_id=audit_id,
                tenant_id=tenant_id,
                actor_id=str(actor.id),
                actor_name=actor.full_name,
                actor_role=actor.role,
                action=action_name,
                correlation_id=rec.correlation_id,
                details=f"Transitioned {rec.relationship_type.value}: {rec.state.value} -> {target_state.value}.",
                created_at_utc=now,
            )
        )
        return updated

    def list_relationships(
        self,
        *,
        actor: CurrentUser,
        state: Optional[CorrelationState] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
    ) -> list[CorrelationRecord]:
        return self.repo.list_all(
            tenant_id=str(actor.organization_id),
            state=state,
            entity_type=entity_type,
            entity_id=entity_id,
        )

    def list_pending_review(self, *, actor: CurrentUser) -> list[CorrelationRecord]:
        all_recs = self.repo.list_all(tenant_id=str(actor.organization_id))
        return [
            r
            for r in all_recs
            if r.state in (CorrelationState.AI_PROPOSED, CorrelationState.PENDING_REVIEW, CorrelationState.AMBIGUOUS)
        ]

    def get_relationship(self, *, actor: CurrentUser, correlation_id: str) -> CorrelationRecord:
        rec = self.repo.get(tenant_id=str(actor.organization_id), correlation_id=correlation_id)
        if rec is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_NOT_FOUND",
                message="Correlation relationship not found in your organization.",
            )
        return rec

    def get_history(self, *, actor: CurrentUser, correlation_id: str) -> list[CorrelationHistoryEntry]:
        return self.get_relationship(actor=actor, correlation_id=correlation_id).history

    def approve_relationship(
        self, *, actor: CurrentUser, correlation_id: str, reason: str
    ) -> CorrelationRecord:
        return self._transition(
            actor=actor,
            correlation_id=correlation_id,
            target_state=CorrelationState.VERIFIED,
            reason=reason,
            action_name="CORRELATION_APPROVED",
        )

    def reject_relationship(
        self, *, actor: CurrentUser, correlation_id: str, reason: str
    ) -> CorrelationRecord:
        return self._transition(
            actor=actor,
            correlation_id=correlation_id,
            target_state=CorrelationState.REJECTED,
            reason=reason,
            action_name="CORRELATION_REJECTED",
        )

    def revoke_relationship(
        self, *, actor: CurrentUser, correlation_id: str, reason: str
    ) -> CorrelationRecord:
        return self._transition(
            actor=actor,
            correlation_id=correlation_id,
            target_state=CorrelationState.REVOKED,
            reason=reason,
            action_name="CORRELATION_REVOKED",
        )


default_correlation_repository = InMemoryCorrelationRepository()
default_correlation_review_service = CorrelationReviewService(default_correlation_repository)
