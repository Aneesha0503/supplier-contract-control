"""Tenant-isolated, thread-safe repository for Contract Knowledge Model & Obligation Lifecycle.

Enforces:
  - Strict tenant_id scoping on every read and write.
  - Immutable finalized ContractVersion snapshots (cannot be overwritten).
  - Append-only ObligationTransitionRecord, AuthorityResolutionResult, and ContractKnowledgeAuditEvent ledgers.
  - Per-entity locking for concurrent approval protection.
"""
from __future__ import annotations

import threading
from typing import Optional

from app.core.schemas import ApiException
from app.modules.contracts.knowledge.schemas import (
    AuthorityResolutionResult,
    ContractAmendmentRecord,
    ContractClauseRecord,
    ContractConflictRecord,
    ContractKnowledgeAuditEvent,
    ContractKnowledgeRecord,
    ContractObligationRecord,
    ContractVersionRecord,
    ObligationTransitionRecord,
)


class ContractKnowledgeRepository:
    """In-memory tenant-isolated repository with concurrency locking and append-only audit."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entity_locks: dict[str, threading.Lock] = {}
        self._contracts: dict[tuple[str, str], ContractKnowledgeRecord] = {}
        self._versions: dict[tuple[str, str], ContractVersionRecord] = {}
        self._amendments: dict[tuple[str, str], ContractAmendmentRecord] = {}
        self._obligations: dict[tuple[str, str], ContractObligationRecord] = {}
        self._obligation_transitions: dict[tuple[str, str], list[ObligationTransitionRecord]] = {}
        self._clauses: dict[tuple[str, str], ContractClauseRecord] = {}
        self._conflicts: dict[tuple[str, str], ContractConflictRecord] = {}
        self._authority_history: dict[tuple[str, str], list[AuthorityResolutionResult]] = {}
        self._audit_events: list[ContractKnowledgeAuditEvent] = []

    def entity_lock(self, key: str) -> threading.Lock:
        with self._lock:
            lock = self._entity_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._entity_locks[key] = lock
            return lock

    # ── Contracts ────────────────────────────────────────────────────────────

    def save_contract(self, record: ContractKnowledgeRecord) -> ContractKnowledgeRecord:
        with self._lock:
            self._contracts[(record.tenant_id, record.contract_id)] = record.model_copy(deep=True)
            return record.model_copy(deep=True)

    def get_contract(self, *, tenant_id: str, contract_id: str) -> Optional[ContractKnowledgeRecord]:
        with self._lock:
            rec = self._contracts.get((tenant_id, contract_id))
            return rec.model_copy(deep=True) if rec else None

    def list_contracts(self, *, tenant_id: str) -> list[ContractKnowledgeRecord]:
        with self._lock:
            return [
                c.model_copy(deep=True)
                for (tid, _), c in self._contracts.items()
                if tid == tenant_id
            ]

    # ── Contract Versions (Immutable once finalized) ─────────────────────────

    def save_version(self, record: ContractVersionRecord) -> ContractVersionRecord:
        with self._lock:
            key = (record.tenant_id, record.version_id)
            existing = self._versions.get(key)
            if existing is not None and existing.is_finalized:
                # Only supersession pointer update is allowed; snapshot/terms/checksum are immutable
                if (
                    existing.terms_snapshot != record.terms_snapshot
                    or existing.document_sha256 != record.document_sha256
                    or existing.version_number != record.version_number
                    or existing.effective_date != record.effective_date
                ):
                    raise ApiException(
                        status_code=409,
                        code="CONTRACT_VERSION_IMMUTABLE",
                        message=(
                            f"Contract version '{existing.version_number}' is finalized and immutable. "
                            "Create a new revision or correction version instead."
                        ),
                    )
            self._versions[key] = record.model_copy(deep=True)
            return record.model_copy(deep=True)

    def get_version(self, *, tenant_id: str, version_id: str) -> Optional[ContractVersionRecord]:
        with self._lock:
            rec = self._versions.get((tenant_id, version_id))
            return rec.model_copy(deep=True) if rec else None

    def list_versions(self, *, tenant_id: str, contract_id: str) -> list[ContractVersionRecord]:
        with self._lock:
            items = [
                v.model_copy(deep=True)
                for (tid, _), v in self._versions.items()
                if tid == tenant_id and v.contract_id == contract_id
            ]
            return sorted(items, key=lambda v: v.sequence_number)

    # ── Amendments ───────────────────────────────────────────────────────────

    def save_amendment(self, record: ContractAmendmentRecord) -> ContractAmendmentRecord:
        with self._lock:
            self._amendments[(record.tenant_id, record.amendment_id)] = record.model_copy(deep=True)
            return record.model_copy(deep=True)

    def get_amendment(
        self, *, tenant_id: str, amendment_id: str, for_update: bool = False
    ) -> Optional[ContractAmendmentRecord]:
        with self._lock:
            rec = self._amendments.get((tenant_id, amendment_id))
            return rec.model_copy(deep=True) if rec else None

    def list_amendments(
        self, *, tenant_id: str, contract_id: str
    ) -> list[ContractAmendmentRecord]:
        with self._lock:
            items = [
                a.model_copy(deep=True)
                for (tid, _), a in self._amendments.items()
                if tid == tenant_id and a.contract_id == contract_id
            ]
            return sorted(items, key=lambda a: (a.effective_date, a.amendment_number))

    # ── Obligations & Transition History ─────────────────────────────────────

    def save_obligation(self, record: ContractObligationRecord) -> ContractObligationRecord:
        with self._lock:
            self._obligations[(record.tenant_id, record.obligation_id)] = record.model_copy(
                deep=True
            )
            return record.model_copy(deep=True)

    def get_obligation(
        self, *, tenant_id: str, obligation_id: str, for_update: bool = False
    ) -> Optional[ContractObligationRecord]:
        with self._lock:
            rec = self._obligations.get((tenant_id, obligation_id))
            return rec.model_copy(deep=True) if rec else None

    def find_obligation_by_candidate(
        self, *, tenant_id: str, extraction_candidate_id: str
    ) -> Optional[ContractObligationRecord]:
        with self._lock:
            for (tid, _), o in self._obligations.items():
                if tid == tenant_id and o.extraction_candidate_id == extraction_candidate_id:
                    return o.model_copy(deep=True)
            return None

    def list_obligations(
        self, *, tenant_id: str, contract_id: Optional[str] = None
    ) -> list[ContractObligationRecord]:
        with self._lock:
            return [
                o.model_copy(deep=True)
                for (tid, _), o in self._obligations.items()
                if tid == tenant_id and (contract_id is None or o.contract_id == contract_id)
            ]

    def append_obligation_transition(
        self, record: ObligationTransitionRecord
    ) -> ObligationTransitionRecord:
        with self._lock:
            key = (record.tenant_id, record.obligation_id)
            self._obligation_transitions.setdefault(key, []).append(record.model_copy(deep=True))
            return record.model_copy(deep=True)

    def list_obligation_transitions(
        self, *, tenant_id: str, obligation_id: str
    ) -> list[ObligationTransitionRecord]:
        with self._lock:
            return [
                t.model_copy(deep=True)
                for t in self._obligation_transitions.get((tenant_id, obligation_id), [])
            ]

    # ── Clauses ──────────────────────────────────────────────────────────────

    def save_clause(self, record: ContractClauseRecord) -> ContractClauseRecord:
        with self._lock:
            self._clauses[(record.tenant_id, record.clause_id)] = record.model_copy(deep=True)
            return record.model_copy(deep=True)

    def get_clause(self, *, tenant_id: str, clause_id: str) -> Optional[ContractClauseRecord]:
        with self._lock:
            rec = self._clauses.get((tenant_id, clause_id))
            return rec.model_copy(deep=True) if rec else None

    def list_clauses(self, *, tenant_id: str, contract_id: str) -> list[ContractClauseRecord]:
        with self._lock:
            return [
                c.model_copy(deep=True)
                for (tid, _), c in self._clauses.items()
                if tid == tenant_id and c.contract_id == contract_id
            ]

    # ── Conflicts ────────────────────────────────────────────────────────────

    def save_conflict(self, record: ContractConflictRecord) -> ContractConflictRecord:
        with self._lock:
            self._conflicts[(record.tenant_id, record.conflict_id)] = record.model_copy(deep=True)
            return record.model_copy(deep=True)

    def get_conflict(
        self, *, tenant_id: str, conflict_id: str, for_update: bool = False
    ) -> Optional[ContractConflictRecord]:
        with self._lock:
            rec = self._conflicts.get((tenant_id, conflict_id))
            return rec.model_copy(deep=True) if rec else None

    def list_conflicts(self, *, tenant_id: str, contract_id: str) -> list[ContractConflictRecord]:
        with self._lock:
            return [
                c.model_copy(deep=True)
                for (tid, _), c in self._conflicts.items()
                if tid == tenant_id and c.contract_id == contract_id
            ]

    # ── Authority History (Append-Only) ──────────────────────────────────────

    def append_authority_resolution(
        self, result: AuthorityResolutionResult
    ) -> AuthorityResolutionResult:
        with self._lock:
            key = (result.tenant_id, result.contract_id)
            self._authority_history.setdefault(key, []).append(result.model_copy(deep=True))
            return result.model_copy(deep=True)

    def list_authority_history(
        self, *, tenant_id: str, contract_id: str
    ) -> list[AuthorityResolutionResult]:
        with self._lock:
            return [
                r.model_copy(deep=True)
                for r in self._authority_history.get((tenant_id, contract_id), [])
            ]

    # ── Audit Trail (Strictly Append-Only) ───────────────────────────────────

    def append_audit(self, event: ContractKnowledgeAuditEvent) -> ContractKnowledgeAuditEvent:
        with self._lock:
            self._audit_events.append(event)
            return event

    def list_audit_events(
        self, *, tenant_id: str, contract_id: Optional[str] = None
    ) -> list[ContractKnowledgeAuditEvent]:
        with self._lock:
            return [
                e
                for e in self._audit_events
                if e.tenant_id == tenant_id
                and (contract_id is None or e.contract_id == contract_id)
            ]

    def mutate_audit_event(self, event_id: str) -> None:
        raise ApiException(
            status_code=403,
            code="AUDIT_LOG_IMMUTABLE",
            message=f"Audit event '{event_id}' is strictly append-only and cannot be modified or deleted.",
        )

    def delete_audit_event(self, event_id: str) -> None:
        raise ApiException(
            status_code=403,
            code="AUDIT_LOG_IMMUTABLE",
            message=f"Audit event '{event_id}' is strictly append-only and cannot be modified or deleted.",
        )
