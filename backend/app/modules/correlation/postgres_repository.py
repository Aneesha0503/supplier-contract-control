"""PostgreSQL-Backed Durable Cross-Source Correlation Repository (Task 18B).

Replaces process-local `InMemoryCorrelationRepository` in production FastAPI DI (`GAP-02`).

Key Guarantees:
- Transaction-local PostgreSQL RLS (`set_rls_org_context`) on every operation.
- Multi-worker / multi-session concurrency safety:
  - Simultaneous first inserts: `INSERT ... ON CONFLICT (organization_id, id) DO NOTHING`
    followed by deterministic `SELECT ... FOR UPDATE` re-read (zero duplicate-key errors).
  - Concurrent version updates & competing human review transitions: row-level locking via
    `SELECT ... FOR UPDATE` on `cross_source_correlations` with sequential
    `MAX(sequence_no) + 1` history entries inside one atomic transaction.
- Denied SoD audit durability (`R-18-01`):
  - When a proposer attempts self-approval, persists the `DENIED` audit event in an
    INDEPENDENT SQLAlchemy session & transaction (`Session(bind=self.db.get_bind())`)
    so the denial is durably committed WITHOUT committing any unrelated pending work
    in the caller's request session!
  - If the independent audit transaction fails, surfaces an explicit `500 AUDIT_PERSISTENCE_FAILED`
    error instead of falsely claiming the denial was audited.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable, Optional
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import SourceSystem
from app.models.correlation import (
    CrossSourceCorrelationAuditORM,
    CrossSourceCorrelationHistoryORM,
    CrossSourceCorrelationORM,
)
from app.modules.correlation.repository import ALLOWED_CORRELATION_TRANSITIONS
from app.modules.correlation.schemas import (
    ConflictingEvidenceItem,
    CorrelationAuditEvent,
    CorrelationHistoryEntry,
    CorrelationProvenance,
    CorrelationRecord,
    CorrelationState,
    CorrelationValidationResult,
    MatchingEvidenceItem,
    RelationshipType,
    ScoreBreakdown,
)


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _try_uuid(val: Optional[str]) -> Optional[UUID]:
    if not val:
        return None
    try:
        return UUID(str(val))
    except ValueError:
        return None


def _hist_orm_to_dto(row: CrossSourceCorrelationHistoryORM) -> CorrelationHistoryEntry:
    return CorrelationHistoryEntry(
        history_id=str(row.id),
        correlation_id=str(row.correlation_id),
        tenant_id=str(row.organization_id),
        previous_state=CorrelationState(row.previous_state) if row.previous_state else None,
        new_state=CorrelationState(row.new_state),
        actor_id=str(row.actor_id) if row.actor_id else None,
        actor_name=row.actor_name,
        actor_role=row.actor_role,
        reason=row.reason,
        decided_at_utc=_to_iso(row.decided_at) or "",
        audit_reference=row.audit_reference,
    )


def _audit_orm_to_dto(row: CrossSourceCorrelationAuditORM) -> CorrelationAuditEvent:
    return CorrelationAuditEvent(
        audit_id=str(row.id),
        tenant_id=str(row.organization_id),
        actor_id=str(row.actor_id) if row.actor_id else None,
        actor_name=row.actor_name,
        actor_role=row.actor_role,
        action=row.action,
        correlation_id=str(row.correlation_id),
        outcome=row.outcome,  # type: ignore[arg-type]
        details=row.details,
        created_at_utc=_to_iso(row.created_at) or "",
    )


def _corr_orm_to_dto(
    row: CrossSourceCorrelationORM,
    history_rows: list[CrossSourceCorrelationHistoryORM],
) -> CorrelationRecord:
    prov = CorrelationProvenance(
        tenant_id=str(row.organization_id),
        rule_id=row.rule_id,
        rule_version=row.rule_version,
        source_system=row.source_system,
        source_entity_type=row.source_entity_type,
        source_canonical_id=row.source_canonical_id,
        source_record_id=row.source_record_id,
        source_version_fingerprint=row.source_version_fingerprint,
        target_system=row.target_system,
        target_entity_type=row.target_entity_type,
        target_canonical_id=row.target_canonical_id,
        target_record_id=row.target_record_id,
        target_version_fingerprint=row.target_version_fingerprint,
        idempotency_key=row.idempotency_key,
        created_at_utc=_to_iso(row.updated_at) or _to_iso(row.created_at) or "",
    )
    return CorrelationRecord(
        correlation_id=str(row.id),
        tenant_id=str(row.organization_id),
        relationship_type=RelationshipType(row.relationship_type),
        state=CorrelationState(row.state),
        source_entity_type=row.source_entity_type,
        source_canonical_id=row.source_canonical_id,
        source_record_id=row.source_record_id,
        source_system=row.source_system,
        target_entity_type=row.target_entity_type,
        target_canonical_id=row.target_canonical_id,
        target_record_id=row.target_record_id,
        target_system=row.target_system,
        rule_id=row.rule_id,
        rule_version=row.rule_version,
        score=ScoreBreakdown.model_validate(row.score_breakdown_json),
        matching_evidence=[MatchingEvidenceItem.model_validate(m) for m in (row.matching_evidence_json or [])],
        conflicting_evidence=[ConflictingEvidenceItem.model_validate(c) for c in (row.conflicting_evidence_json or [])],
        validation=CorrelationValidationResult.model_validate(row.validation_result_json),
        provenance=prov,
        proposed_by_actor_id=str(row.proposed_by_actor_id) if row.proposed_by_actor_id else None,
        reviewed_by_id=str(row.reviewed_by_id) if row.reviewed_by_id else None,
        reviewed_by_name=row.reviewed_by_name,
        reviewed_at_utc=_to_iso(row.reviewed_at),
        resolution_reason=row.resolution_reason,
        change_status=row.change_status,  # type: ignore[arg-type]
        history=[_hist_orm_to_dto(h) for h in history_rows],
    )


class PostgresCorrelationRepository:
    """Durable, RLS-enforced, concurrency-safe PostgreSQL repository for Task 10/18B."""

    def __init__(
        self,
        db: Session,
        *,
        auto_commit: bool = True,
        independent_session_factory: Optional[Callable[[], Session]] = None,
    ) -> None:
        self.db = db
        self._auto_commit = auto_commit
        self._independent_session_factory = independent_session_factory

    def _bind_rls(self, tenant_id: str) -> UUID:
        org_uuid = UUID(str(tenant_id))
        set_rls_org_context(self.db, org_uuid)
        return org_uuid

    def _resolve_source_system_id(self, org_uuid: UUID, system_code: str) -> Optional[UUID]:
        return self.db.execute(
            select(SourceSystem.id).where(
                SourceSystem.organization_id == org_uuid,
                func.upper(SourceSystem.system_code) == system_code.strip().upper(),
            )
        ).scalar_one_or_none()

    def _load_history(self, org_uuid: UUID, corr_uuid: UUID) -> list[CrossSourceCorrelationHistoryORM]:
        return list(
            self.db.execute(
                select(CrossSourceCorrelationHistoryORM)
                .where(
                    CrossSourceCorrelationHistoryORM.organization_id == org_uuid,
                    CrossSourceCorrelationHistoryORM.correlation_id == corr_uuid,
                )
                .order_by(CrossSourceCorrelationHistoryORM.sequence_no.asc())
            ).scalars()
        )

    def _next_history_seq(self, org_uuid: UUID, corr_uuid: UUID) -> int:
        cur_max = self.db.execute(
            select(func.coalesce(func.max(CrossSourceCorrelationHistoryORM.sequence_no), 0)).where(
                CrossSourceCorrelationHistoryORM.organization_id == org_uuid,
                CrossSourceCorrelationHistoryORM.correlation_id == corr_uuid,
            )
        ).scalar_one()
        return int(cur_max) + 1

    def _maybe_commit(self) -> None:
        if self._auto_commit:
            self.db.commit()
        else:
            self.db.flush()

    # ── Independent Denied-Audit Persistence (R-18-01) ───────────────────────

    def append_denied_audit_independent(
        self,
        *,
        tenant_id: str,
        correlation_id: str,
        actor: CurrentUser,
        action: str,
        details: str,
    ) -> CorrelationAuditEvent:
        """Persist a DENIED audit record in a SEPARATE SQLAlchemy session & transaction.

        Never commits or touches the caller's request session `self.db`.
        Raises explicit HTTP 500 `AUDIT_PERSISTENCE_FAILED` if the independent commit fails.
        """
        org_uuid = UUID(str(tenant_id))
        corr_uuid = UUID(str(correlation_id))
        audit_id = uuid4()
        now = _now_dt()

        if self._independent_session_factory is not None:
            audit_db = self._independent_session_factory()
        else:
            bind = self.db.get_bind()
            audit_db = Session(bind=bind, autocommit=False, autoflush=False)

        try:
            set_rls_org_context(audit_db, org_uuid)
            row = CrossSourceCorrelationAuditORM(
                id=audit_id,
                organization_id=org_uuid,
                correlation_id=corr_uuid,
                actor_id=actor.id,
                actor_name=actor.full_name,
                actor_role=actor.role,
                action=action,
                outcome="DENIED",
                details=details,
                created_at=now,
            )
            audit_db.add(row)
            audit_db.commit()
            return _audit_orm_to_dto(row)
        except Exception as exc:
            try:
                audit_db.rollback()
            except Exception:
                pass
            raise ApiException(
                status_code=500,
                code="AUDIT_PERSISTENCE_FAILED",
                message=f"Failed to durably record denied SoD audit event: {exc}",
            ) from exc
        finally:
            audit_db.close()

    # ── Concurrency-Safe Atomic Upsert for Correlation Engine ────────────────

    def upsert_correlation(
        self,
        *,
        record: CorrelationRecord,
        actor_id: Optional[str],
        actor_name: str,
        actor_role: str,
    ) -> CorrelationRecord:
        """Atomically insert or version-update a correlation under row-level locks.

        - Simultaneous first inserts: `INSERT ... ON CONFLICT (organization_id, id) DO NOTHING`
          + deterministic `SELECT ... FOR UPDATE` fallback so zero duplicate-key errors escape.
        - Concurrent version updates: serialized by `SELECT ... FOR UPDATE` on the parent
          correlation row; assigns sequential `MAX(sequence_no) + 1` history entries atomically.
        """
        org_uuid = self._bind_rls(record.tenant_id)
        corr_uuid = UUID(record.correlation_id)
        now = _now_dt()
        src_sys_id = self._resolve_source_system_id(org_uuid, record.source_system)
        tgt_sys_id = self._resolve_source_system_id(org_uuid, record.target_system)
        actor_uuid = _try_uuid(actor_id)
        proposer_uuid = (
            None
            if record.state == CorrelationState.VERIFIED
            else _try_uuid(record.proposed_by_actor_id)
        )
        reviewer_uuid = _try_uuid(record.reviewed_by_id)
        conf_dec = Decimal(f"{record.score.final_score:.4f}")

        # 1. Try lock-first lookup
        existing = self.db.execute(
            select(CrossSourceCorrelationORM)
            .where(
                CrossSourceCorrelationORM.organization_id == org_uuid,
                CrossSourceCorrelationORM.id == corr_uuid,
            )
            .with_for_update()
        ).scalar_one_or_none()

        if existing is None:
            # Attempt atomic first insert (handles simultaneous first-insert race cleanly)
            ins = (
                pg_insert(CrossSourceCorrelationORM)
                .values(
                    id=corr_uuid,
                    organization_id=org_uuid,
                    relationship_type=record.relationship_type.value,
                    state=record.state.value,
                    change_status="NEW",
                    source_system=record.source_system,
                    source_system_id=src_sys_id,
                    source_entity_type=record.source_entity_type,
                    source_canonical_id=record.source_canonical_id,
                    source_record_id=record.source_record_id,
                    source_version_fingerprint=record.provenance.source_version_fingerprint,
                    target_system=record.target_system,
                    target_system_id=tgt_sys_id,
                    target_entity_type=record.target_entity_type,
                    target_canonical_id=record.target_canonical_id,
                    target_record_id=record.target_record_id,
                    target_version_fingerprint=record.provenance.target_version_fingerprint,
                    rule_id=record.rule_id,
                    rule_version=record.rule_version,
                    idempotency_key=record.provenance.idempotency_key,
                    confidence_score=conf_dec,
                    score_breakdown_json=record.score.model_dump(mode="json"),
                    matching_evidence_json=[m.model_dump(mode="json") for m in record.matching_evidence],
                    conflicting_evidence_json=[c.model_dump(mode="json") for c in record.conflicting_evidence],
                    validation_result_json=record.validation.model_dump(mode="json"),
                    proposed_by_actor_id=proposer_uuid,
                    reviewed_by_id=reviewer_uuid,
                    reviewed_by_name=record.reviewed_by_name,
                    reviewed_at=_parse_iso(record.reviewed_at_utc),
                    resolution_reason=record.resolution_reason,
                    version_stamp=1,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(constraint="uq_cs_corr_org_id")
                .returning(CrossSourceCorrelationORM.id)
            )
            inserted_id = self.db.execute(ins).scalar_one_or_none()
            if inserted_id is not None:
                audit_uuid = uuid4()
                init_reason = (
                    record.history[0].reason
                    if record.history
                    else (record.resolution_reason or record.score.explanation)
                )
                self.db.add(
                    CrossSourceCorrelationHistoryORM(
                        id=uuid4(),
                        organization_id=org_uuid,
                        correlation_id=corr_uuid,
                        sequence_no=1,
                        previous_state=None,
                        new_state=record.state.value,
                        actor_id=actor_uuid,
                        actor_name=actor_name,
                        actor_role=actor_role,
                        reason=init_reason,
                        audit_reference=str(audit_uuid),
                        idempotency_key_snapshot=record.provenance.idempotency_key,
                        decided_at=now,
                    )
                )
                self.db.add(
                    CrossSourceCorrelationAuditORM(
                        id=audit_uuid,
                        organization_id=org_uuid,
                        correlation_id=corr_uuid,
                        actor_id=actor_uuid,
                        actor_name=actor_name,
                        actor_role=actor_role,
                        action="CORRELATION_CREATED",
                        outcome="SUCCESS",
                        details=f"Created {record.relationship_type.value} in state {record.state.value} via {record.rule_id}.",
                        created_at=now,
                    )
                )
                self.db.flush()
                created_row = self.db.execute(
                    select(CrossSourceCorrelationORM).where(
                        CrossSourceCorrelationORM.organization_id == org_uuid,
                        CrossSourceCorrelationORM.id == corr_uuid,
                    )
                ).scalar_one()
                hist_rows = self._load_history(org_uuid, corr_uuid)
                self._maybe_commit()
                return _corr_orm_to_dto(created_row, hist_rows)

            # Conflict lost to concurrent first inserter -> lock and re-read winning row
            existing = self.db.execute(
                select(CrossSourceCorrelationORM)
                .where(
                    CrossSourceCorrelationORM.organization_id == org_uuid,
                    CrossSourceCorrelationORM.id == corr_uuid,
                )
                .with_for_update()
            ).scalar_one()

        # Existing row is locked by FOR UPDATE
        if existing.idempotency_key == record.provenance.idempotency_key:
            hist_rows = self._load_history(org_uuid, corr_uuid)
            dto = _corr_orm_to_dto(existing, hist_rows).model_copy(
                update={"change_status": "UNCHANGED_DUPLICATE"}
            )
            self._maybe_commit()
            return dto

        # Version updated under FOR UPDATE lock
        prev_state = existing.state
        next_seq = self._next_history_seq(org_uuid, corr_uuid)
        audit_uuid = uuid4()

        existing.state = record.state.value
        existing.change_status = "VERSION_UPDATED"
        existing.source_record_id = record.source_record_id
        existing.source_version_fingerprint = record.provenance.source_version_fingerprint
        existing.target_record_id = record.target_record_id
        existing.target_version_fingerprint = record.provenance.target_version_fingerprint
        existing.rule_id = record.rule_id
        existing.rule_version = record.rule_version
        existing.idempotency_key = record.provenance.idempotency_key
        existing.confidence_score = conf_dec
        existing.score_breakdown_json = record.score.model_dump(mode="json")
        existing.matching_evidence_json = [m.model_dump(mode="json") for m in record.matching_evidence]
        existing.conflicting_evidence_json = [c.model_dump(mode="json") for c in record.conflicting_evidence]
        existing.validation_result_json = record.validation.model_dump(mode="json")
        if record.state == CorrelationState.VERIFIED:
            existing.proposed_by_actor_id = None
        existing.version_stamp = existing.version_stamp + 1
        existing.updated_at = now

        self.db.add(
            CrossSourceCorrelationHistoryORM(
                id=uuid4(),
                organization_id=org_uuid,
                correlation_id=corr_uuid,
                sequence_no=next_seq,
                previous_state=prev_state,
                new_state=record.state.value,
                actor_id=actor_uuid,
                actor_name=actor_name,
                actor_role=actor_role,
                reason="Source or target record version updated; re-evaluated deterministically.",
                audit_reference=str(audit_uuid),
                idempotency_key_snapshot=record.provenance.idempotency_key,
                decided_at=now,
            )
        )
        self.db.add(
            CrossSourceCorrelationAuditORM(
                id=audit_uuid,
                organization_id=org_uuid,
                correlation_id=corr_uuid,
                actor_id=actor_uuid,
                actor_name=actor_name,
                actor_role=actor_role,
                action="CORRELATION_VERSION_UPDATED",
                outcome="SUCCESS",
                details=f"{record.relationship_type.value} updated on source version change ({prev_state} -> {record.state.value}).",
                created_at=now,
            )
        )
        self.db.flush()
        hist_rows = self._load_history(org_uuid, corr_uuid)
        self._maybe_commit()
        return _corr_orm_to_dto(existing, hist_rows)

    # ── Concurrency-Safe Review Transition with Independent Denied Audit ─────

    def transition_relationship(
        self,
        *,
        actor: CurrentUser,
        correlation_id: str,
        target_state: CorrelationState,
        reason: str,
        action_name: str,
    ) -> CorrelationRecord:
        """Atomically transition correlation review state under `SELECT ... FOR UPDATE`."""
        org_uuid = self._bind_rls(str(actor.organization_id))
        corr_uuid = _try_uuid(correlation_id)
        if corr_uuid is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_NOT_FOUND",
                message="Correlation relationship not found in your organization.",
            )

        row = self.db.execute(
            select(CrossSourceCorrelationORM)
            .where(
                CrossSourceCorrelationORM.organization_id == org_uuid,
                CrossSourceCorrelationORM.id == corr_uuid,
            )
            .with_for_update(key_share=True)
        ).scalar_one_or_none()
        if row is None:
            raise ApiException(
                status_code=404,
                code="CORRELATION_NOT_FOUND",
                message="Correlation relationship not found in your organization.",
            )

        # SoD enforcement + INDEPENDENT transaction for DENIED audit durability (R-18-01)
        if (
            target_state == CorrelationState.VERIFIED
            and row.proposed_by_actor_id is not None
            and row.proposed_by_actor_id == actor.id
        ):
            self.append_denied_audit_independent(
                tenant_id=str(org_uuid),
                correlation_id=str(corr_uuid),
                actor=actor,
                action="CORRELATION_APPROVAL_BLOCKED_SOD",
                details="Blocked self-approval of proposed correlation relationship.",
            )
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message="Separation of duties violation: you cannot approve a correlation you proposed.",
            )

        current_state = CorrelationState(row.state)
        allowed = ALLOWED_CORRELATION_TRANSITIONS.get(current_state, set())
        if target_state not in allowed:
            raise ApiException(
                status_code=409,
                code="INVALID_STATE_TRANSITION",
                message=f"Correlation state cannot transition from {current_state.value} to {target_state.value}.",
            )

        now = _now_dt()
        next_seq = self._next_history_seq(org_uuid, corr_uuid)
        audit_uuid = uuid4()

        row.state = target_state.value
        row.reviewed_by_id = actor.id
        row.reviewed_by_name = actor.full_name
        row.reviewed_at = now
        row.resolution_reason = reason
        row.version_stamp = row.version_stamp + 1
        row.updated_at = now

        self.db.add(
            CrossSourceCorrelationHistoryORM(
                id=uuid4(),
                organization_id=org_uuid,
                correlation_id=corr_uuid,
                sequence_no=next_seq,
                previous_state=current_state.value,
                new_state=target_state.value,
                actor_id=actor.id,
                actor_name=actor.full_name,
                actor_role=actor.role,
                reason=reason,
                audit_reference=str(audit_uuid),
                idempotency_key_snapshot=row.idempotency_key,
                decided_at=now,
            )
        )
        self.db.add(
            CrossSourceCorrelationAuditORM(
                id=audit_uuid,
                organization_id=org_uuid,
                correlation_id=corr_uuid,
                actor_id=actor.id,
                actor_name=actor.full_name,
                actor_role=actor.role,
                action=action_name,
                outcome="SUCCESS",
                details=f"Transitioned {row.relationship_type}: {current_state.value} -> {target_state.value}.",
                created_at=now,
            )
        )
        self.db.flush()
        hist_rows = self._load_history(org_uuid, corr_uuid)
        self._maybe_commit()
        return _corr_orm_to_dto(row, hist_rows)

    # ── CorrelationRepository Protocol Methods ───────────────────────────────

    def save(self, record: CorrelationRecord) -> None:
        actor_id = record.reviewed_by_id or record.proposed_by_actor_id
        actor_name = record.reviewed_by_name or "Correlation Engine"
        self.upsert_correlation(
            record=record,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role="SYSTEM",
        )

    def get(self, *, tenant_id: str, correlation_id: str) -> Optional[CorrelationRecord]:
        org_uuid = self._bind_rls(tenant_id)
        corr_uuid = _try_uuid(correlation_id)
        if corr_uuid is None:
            return None
        row = self.db.execute(
            select(CrossSourceCorrelationORM).where(
                CrossSourceCorrelationORM.organization_id == org_uuid,
                CrossSourceCorrelationORM.id == corr_uuid,
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        hist_rows = self._load_history(org_uuid, corr_uuid)
        return _corr_orm_to_dto(row, hist_rows)

    def list_all(
        self,
        *,
        tenant_id: str,
        state: Optional[CorrelationState] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
    ) -> list[CorrelationRecord]:
        org_uuid = self._bind_rls(tenant_id)
        stmt = select(CrossSourceCorrelationORM).where(
            CrossSourceCorrelationORM.organization_id == org_uuid
        )
        if state is not None:
            stmt = stmt.where(CrossSourceCorrelationORM.state == state.value)
        if entity_type:
            et = entity_type.strip().upper()
            stmt = stmt.where(
                or_(
                    CrossSourceCorrelationORM.source_entity_type == et,
                    CrossSourceCorrelationORM.target_entity_type == et,
                )
            )
        if entity_id:
            eid = entity_id.strip()
            stmt = stmt.where(
                or_(
                    CrossSourceCorrelationORM.source_canonical_id == eid,
                    CrossSourceCorrelationORM.target_canonical_id == eid,
                    CrossSourceCorrelationORM.source_record_id == eid,
                    CrossSourceCorrelationORM.target_record_id == eid,
                )
            )
        stmt = stmt.order_by(
            CrossSourceCorrelationORM.relationship_type.asc(),
            CrossSourceCorrelationORM.source_record_id.asc(),
            CrossSourceCorrelationORM.target_record_id.asc(),
        )
        rows = list(self.db.execute(stmt).scalars())
        if not rows:
            return []
        corr_ids = [r.id for r in rows]
        all_hist = list(
            self.db.execute(
                select(CrossSourceCorrelationHistoryORM)
                .where(
                    CrossSourceCorrelationHistoryORM.organization_id == org_uuid,
                    CrossSourceCorrelationHistoryORM.correlation_id.in_(corr_ids),
                )
                .order_by(CrossSourceCorrelationHistoryORM.sequence_no.asc())
            ).scalars()
        )
        hist_by_corr: dict[UUID, list[CrossSourceCorrelationHistoryORM]] = {}
        for h in all_hist:
            hist_by_corr.setdefault(h.correlation_id, []).append(h)
        return [_corr_orm_to_dto(r, hist_by_corr.get(r.id, [])) for r in rows]

    def append_audit(self, event: CorrelationAuditEvent) -> None:
        org_uuid = self._bind_rls(event.tenant_id)
        row = CrossSourceCorrelationAuditORM(
            id=_try_uuid(event.audit_id) or uuid4(),
            organization_id=org_uuid,
            correlation_id=UUID(event.correlation_id),
            actor_id=_try_uuid(event.actor_id),
            actor_name=event.actor_name,
            actor_role=event.actor_role,
            action=event.action,
            outcome=event.outcome,
            details=event.details,
            created_at=_parse_iso(event.created_at_utc) or _now_dt(),
        )
        self.db.add(row)
        self.db.flush()
        self._maybe_commit()

    def list_audits(
        self, *, tenant_id: str, correlation_id: Optional[str] = None
    ) -> list[CorrelationAuditEvent]:
        org_uuid = self._bind_rls(tenant_id)
        stmt = select(CrossSourceCorrelationAuditORM).where(
            CrossSourceCorrelationAuditORM.organization_id == org_uuid
        )
        if correlation_id:
            cid = _try_uuid(correlation_id)
            if cid is None:
                return []
            stmt = stmt.where(CrossSourceCorrelationAuditORM.correlation_id == cid)
        stmt = stmt.order_by(CrossSourceCorrelationAuditORM.created_at.asc())
        rows = list(self.db.execute(stmt).scalars())
        return [_audit_orm_to_dto(r) for r in rows]
