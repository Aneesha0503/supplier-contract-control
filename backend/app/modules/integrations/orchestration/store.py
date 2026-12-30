"""Tenant-Isolated Durable Ingestion Store, Idempotency & Worker Lease Manager (Phase 1, Task 12).

Provides:
- `InMemoryOrchestrationStore`: Thread-safe store with lease claiming, quota checks,
  version-aware idempotency receipts, out-of-order detection, checkpoints, dead letters,
  and retrieval audit logs.
- `PostgresDisposableOrchestrationStore`: Real PostgreSQL-backed store using
  `SELECT ... FOR UPDATE SKIP LOCKED` for multi-worker concurrency and crash-recovery
  testing on disposable PostgreSQL databases (without modifying migrations 0001-0009).
"""
from __future__ import annotations

import copy
import hashlib
import logging
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.integrations.orchestration.job_fsm import ACTIVE_JOB_STATES, validate_job_transition
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IdempotencyReceiptDTO,
    IngestionCheckpointDTO,
    IngestionJobDTO,
    IngestionJobState,
    JobAttemptDTO,
    SourceRetrievalAuditDTO,
    StaleWorkerLeaseError,
)

logger = logging.getLogger(__name__)


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_dt().isoformat().replace("+00:00", "Z")


def compute_durable_idempotency_key(
    *,
    tenant_id: str,
    source_system: str,
    entity_type: str,
    source_record_id: str,
    source_record_version: str,
    original_payload_sha256: str,
    normalizer_version: str,
    pipeline_version: str,
) -> str:
    raw = (
        f"{tenant_id}|{source_system}|{entity_type}|{source_record_id}|"
        f"{source_record_version}|{original_payload_sha256}|{normalizer_version}|{pipeline_version}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class InMemoryOrchestrationStore:
    """Thread-safe, tenant-isolated orchestration store with quotas, leases, and idempotency."""

    def __init__(
        self,
        *,
        max_concurrent_per_tenant: int = 4,
        max_concurrent_per_connector: int = 2,
    ) -> None:
        self._lock = threading.RLock()
        self.max_concurrent_per_tenant = max_concurrent_per_tenant
        self.max_concurrent_per_connector = max_concurrent_per_connector
        self._jobs: dict[str, IngestionJobDTO] = {}
        self._attempts: list[JobAttemptDTO] = []
        self._checkpoints: dict[tuple[str, str, str], IngestionCheckpointDTO] = {}
        self._receipts: dict[str, IdempotencyReceiptDTO] = {}
        self._record_versions: dict[tuple[str, str, str, str], list[IdempotencyReceiptDTO]] = {}
        self._dead_letters: list[DeadLetterRecordDTO] = []
        self._audits: list[SourceRetrievalAuditDTO] = []

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()
            self._attempts.clear()
            self._checkpoints.clear()
            self._receipts.clear()
            self._record_versions.clear()
            self._dead_letters.clear()
            self._audits.clear()

    # ── Jobs ─────────────────────────────────────────────────────────────────

    def create_job(self, job: IngestionJobDTO) -> IngestionJobDTO:
        with self._lock:
            self._jobs[job.job_id] = job.model_copy(deep=True)
            return job.model_copy(deep=True)

    def get_job(self, *, tenant_id: str, job_id: str) -> Optional[IngestionJobDTO]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.tenant_id != tenant_id:
                return None
            return job.model_copy(deep=True)

    def list_jobs(
        self,
        *,
        tenant_id: str,
        connector_code: Optional[str] = None,
        state: Optional[IngestionJobState] = None,
    ) -> list[IngestionJobDTO]:
        with self._lock:
            items = [j.model_copy(deep=True) for j in self._jobs.values() if j.tenant_id == tenant_id]
            if connector_code:
                items = [j for j in items if j.connector_code == connector_code.upper()]
            if state is not None:
                items = [j for j in items if j.state == state]
            items.sort(key=lambda j: j.created_at_utc, reverse=True)
            return items

    def update_job(self, job: IngestionJobDTO) -> IngestionJobDTO:
        with self._lock:
            self._jobs[job.job_id] = job.model_copy(deep=True)
            return job.model_copy(deep=True)

    @contextmanager
    def atomic_batch(self, *, tenant_id: str) -> Iterator[None]:
        """Transactional rollback boundary mirroring PostgresOrchestrationStore.atomic_batch()."""
        with self._lock:
            snap_jobs = copy.deepcopy(self._jobs)
            snap_attempts = copy.deepcopy(self._attempts)
            snap_checkpoints = copy.deepcopy(self._checkpoints)
            snap_receipts = copy.deepcopy(self._receipts)
            snap_versions = copy.deepcopy(self._record_versions)
            snap_dlq = copy.deepcopy(self._dead_letters)
            snap_audits = copy.deepcopy(self._audits)
            try:
                yield
            except Exception:
                self._jobs = snap_jobs
                self._attempts = snap_attempts
                self._checkpoints = snap_checkpoints
                self._receipts = snap_receipts
                self._record_versions = snap_versions
                self._dead_letters = snap_dlq
                self._audits = snap_audits
                raise

    def _validate_worker_lease(
        self,
        job: IngestionJobDTO,
        *,
        expected_worker_id: Optional[str],
        expected_attempt_count: Optional[int],
        require_active_lease: bool,
        ts: datetime,
    ) -> None:
        exp = (
            datetime.fromisoformat(job.lease_expires_at_utc.replace("Z", "+00:00"))
            if job.lease_expires_at_utc
            else None
        )
        is_expired = exp is None or exp <= ts
        wrong_worker = expected_worker_id is not None and job.claimed_by_worker_id != expected_worker_id
        stale_attempt = expected_attempt_count is not None and job.attempt_count != expected_attempt_count
        inactive_state = require_active_lease and job.state not in ACTIVE_JOB_STATES
        check_expiry = require_active_lease or expected_worker_id is not None
        if wrong_worker or stale_attempt or inactive_state or (check_expiry and is_expired):
            msg = (
                f"Stale worker lease rejected for job '{job.job_id}' "
                f"(expected=({expected_worker_id}, {expected_attempt_count}), "
                f"actual=({job.claimed_by_worker_id}, {job.attempt_count}), state={job.state.value}, expired={is_expired})."
            )
            logger.warning("ingestion_stale_worker_lease_rejected", extra={"job_id": job.job_id})
            raise StaleWorkerLeaseError(
                msg,
                job_id=job.job_id,
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                actual_worker_id=job.claimed_by_worker_id,
                actual_attempt_count=job.attempt_count,
                actual_state=job.state.value,
                lease_expired=is_expired,
            )

    def transition_job(
        self,
        *,
        tenant_id: str,
        job_id: str,
        target_state: IngestionJobState,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
        **updates,
    ) -> IngestionJobDTO:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.tenant_id != tenant_id:
                raise KeyError(f"Job '{job_id}' not found for tenant '{tenant_id}'.")
            ts = now or _now_dt()
            if expected_worker_id is not None or expected_attempt_count is not None or require_active_lease:
                self._validate_worker_lease(
                    job,
                    expected_worker_id=expected_worker_id,
                    expected_attempt_count=expected_attempt_count,
                    require_active_lease=require_active_lease,
                    ts=ts,
                )
            validate_job_transition(job.state, target_state)
            updates["state"] = target_state
            updates["updated_at_utc"] = ts.isoformat().replace("+00:00", "Z")
            updated = job.model_copy(update=updates)
            self._jobs[job_id] = updated
            return updated.model_copy(deep=True)

    # ── Multi-Worker Safe Claim, Heartbeat & Abandoned Lease Recovery ────────

    def claim_next_job(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 30,
        now: Optional[datetime] = None,
    ) -> Optional[IngestionJobDTO]:
        with self._lock:
            ts = now or _now_dt()
            active_by_tenant: dict[str, int] = {}
            active_by_connector: dict[tuple[str, str], int] = {}
            for j in self._jobs.values():
                if j.state in ACTIVE_JOB_STATES:
                    active_by_tenant[j.tenant_id] = active_by_tenant.get(j.tenant_id, 0) + 1
                    k = (j.tenant_id, j.connector_code)
                    active_by_connector[k] = active_by_connector.get(k, 0) + 1

            candidates = [
                j
                for j in self._jobs.values()
                if (
                    j.state == IngestionJobState.QUEUED
                    or (
                        j.state == IngestionJobState.RETRY_PENDING
                        and (
                            j.next_retry_at_utc is None
                            or datetime.fromisoformat(j.next_retry_at_utc.replace("Z", "+00:00")) <= ts
                        )
                    )
                )
                and not j.cancellation_requested
            ]
            candidates.sort(key=lambda j: j.created_at_utc)

            for job in candidates:
                if active_by_tenant.get(job.tenant_id, 0) >= self.max_concurrent_per_tenant:
                    continue
                if active_by_connector.get((job.tenant_id, job.connector_code), 0) >= self.max_concurrent_per_connector:
                    continue
                lease_exp = (ts + timedelta(seconds=lease_seconds)).isoformat().replace("+00:00", "Z")
                now_iso = ts.isoformat().replace("+00:00", "Z")
                claimed = job.model_copy(
                    update={
                        "state": IngestionJobState.RUNNING,
                        "claimed_by_worker_id": worker_id,
                        "lease_expires_at_utc": lease_exp,
                        "heartbeat_at_utc": now_iso,
                        "attempt_count": job.attempt_count + 1,
                        "updated_at_utc": now_iso,
                    }
                )
                self._jobs[job.job_id] = claimed
                return claimed.model_copy(deep=True)
            return None

    def heartbeat(
        self,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        lease_seconds: int = 30,
        now: Optional[datetime] = None,
        expected_attempt_count: Optional[int] = None,
        raise_on_stale: bool = False,
    ) -> Optional[IngestionJobDTO]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.tenant_id != tenant_id:
                return None
            ts = now or _now_dt()
            try:
                self._validate_worker_lease(
                    job,
                    expected_worker_id=worker_id,
                    expected_attempt_count=expected_attempt_count,
                    require_active_lease=True,
                    ts=ts,
                )
            except StaleWorkerLeaseError:
                if raise_on_stale or expected_attempt_count is not None:
                    raise
                return None
            updated = job.model_copy(
                update={
                    "heartbeat_at_utc": ts.isoformat().replace("+00:00", "Z"),
                    "lease_expires_at_utc": (ts + timedelta(seconds=lease_seconds)).isoformat().replace("+00:00", "Z"),
                    "updated_at_utc": ts.isoformat().replace("+00:00", "Z"),
                }
            )
            self._jobs[job_id] = updated
            return updated.model_copy(deep=True)

    def recover_abandoned_jobs(self, *, now: Optional[datetime] = None) -> list[IngestionJobDTO]:
        """Reclaim jobs whose worker lease has expired (crash/restart recovery)."""
        with self._lock:
            ts = now or _now_dt()
            recovered: list[IngestionJobDTO] = []
            for job_id, job in list(self._jobs.items()):
                if job.state not in ACTIVE_JOB_STATES or not job.lease_expires_at_utc:
                    continue
                exp = datetime.fromisoformat(job.lease_expires_at_utc.replace("Z", "+00:00"))
                if exp <= ts:
                    # Re-queue if retries remain, otherwise mark FAILED & dead-letter
                    if job.attempt_count <= job.max_retries:
                        next_state = IngestionJobState.RETRY_PENDING
                    else:
                        next_state = IngestionJobState.FAILED
                    updated = job.model_copy(
                        update={
                            "state": next_state,
                            "claimed_by_worker_id": None,
                            "lease_expires_at_utc": None,
                            "next_retry_at_utc": ts.isoformat().replace("+00:00", "Z"),
                            "last_error_code": "WORKER_LEASE_EXPIRED",
                            "last_error_message": f"Worker '{job.claimed_by_worker_id}' lease expired; recovered for retry.",
                            "updated_at_utc": ts.isoformat().replace("+00:00", "Z"),
                        }
                    )
                    self._jobs[job_id] = updated
                    recovered.append(updated.model_copy(deep=True))
            return recovered

    def _assert_fenced_job(
        self,
        *,
        tenant_id: str,
        job_id: str,
        expected_worker_id: Optional[str],
        expected_attempt_count: Optional[int],
        require_active_lease: bool,
        now: Optional[datetime] = None,
    ) -> None:
        if expected_worker_id is None and expected_attempt_count is None and not require_active_lease:
            return
        job = self._jobs.get(job_id)
        if job is None or job.tenant_id != tenant_id:
            raise KeyError(f"Job '{job_id}' not found for tenant '{tenant_id}'.")
        self._validate_worker_lease(
            job,
            expected_worker_id=expected_worker_id,
            expected_attempt_count=expected_attempt_count,
            require_active_lease=require_active_lease,
            ts=now or _now_dt(),
        )

    def assert_active_lease(
        self,
        *,
        tenant_id: str,
        job_id: str,
        expected_worker_id: str,
        expected_attempt_count: int,
        now: Optional[datetime] = None,
    ) -> None:
        """Public fenced lease guard mirroring PostgresOrchestrationStore.assert_active_lease()."""
        with self._lock:
            self._assert_fenced_job(
                tenant_id=tenant_id,
                job_id=job_id,
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                require_active_lease=True,
                now=now,
            )

    # ── Attempts, Checkpoints, Idempotency, Dead Letters, Audits ─────────────

    def save_attempt(
        self,
        attempt: JobAttemptDTO,
        *,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
    ) -> None:
        with self._lock:
            self._assert_fenced_job(
                tenant_id=attempt.tenant_id,
                job_id=attempt.job_id,
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                require_active_lease=require_active_lease,
                now=now,
            )
            self._attempts = [a for a in self._attempts if a.attempt_id != attempt.attempt_id]
            self._attempts.append(attempt.model_copy(deep=True))

    def list_attempts(self, *, tenant_id: str, job_id: str) -> list[JobAttemptDTO]:
        with self._lock:
            items = [
                a.model_copy(deep=True)
                for a in self._attempts
                if a.tenant_id == tenant_id and a.job_id == job_id
            ]
            items.sort(key=lambda a: a.attempt_number)
            return items

    def get_checkpoint(
        self, *, tenant_id: str, connector_code: str, entity_type: str
    ) -> Optional[IngestionCheckpointDTO]:
        with self._lock:
            cp = self._checkpoints.get((tenant_id, connector_code.upper(), entity_type.upper()))
            return cp.model_copy(deep=True) if cp else None

    def upsert_checkpoint(self, cp: IngestionCheckpointDTO) -> None:
        with self._lock:
            self._checkpoints[(cp.tenant_id, cp.connector_code.upper(), cp.entity_type.upper())] = cp.model_copy(deep=True)

    def list_checkpoints(self, *, tenant_id: str) -> list[IngestionCheckpointDTO]:
        with self._lock:
            return [c.model_copy(deep=True) for c in self._checkpoints.values() if c.tenant_id == tenant_id]

    def check_and_record_idempotency(
        self,
        *,
        tenant_id: str,
        source_system: str,
        entity_type: str,
        source_record_id: str,
        source_record_version: str,
        source_updated_at_utc: Optional[str],
        original_payload_sha256: str,
        normalizer_version: str,
        pipeline_version: str,
        canonical_id: Optional[str],
    ) -> tuple[str, IdempotencyReceiptDTO]:
        """Return `(classification, receipt)` where classification is NEW | DUPLICATE | VERSION_UPDATED | OUT_OF_ORDER."""
        with self._lock:
            idem_key = compute_durable_idempotency_key(
                tenant_id=tenant_id,
                source_system=source_system,
                entity_type=entity_type,
                source_record_id=source_record_id,
                source_record_version=source_record_version,
                original_payload_sha256=original_payload_sha256,
                normalizer_version=normalizer_version,
                pipeline_version=pipeline_version,
            )
            if idem_key in self._receipts:
                return "DUPLICATE", self._receipts[idem_key].model_copy(deep=True)

            rec_key = (tenant_id, source_system, entity_type, source_record_id)
            prior_versions = self._record_versions.get(rec_key, [])

            # Out-of-order check: if an already applied receipt has a strictly newer source_updated_at_utc
            if source_updated_at_utc and prior_versions:
                latest_ts = max(
                    (p.source_updated_at_utc for p in prior_versions if p.source_updated_at_utc),
                    default=None,
                )
                if latest_ts and source_updated_at_utc < latest_ts:
                    receipt = IdempotencyReceiptDTO(
                        receipt_id=str(uuid4()),
                        tenant_id=tenant_id,
                        source_system=source_system,
                        entity_type=entity_type,
                        source_record_id=source_record_id,
                        source_record_version=source_record_version,
                        source_updated_at_utc=source_updated_at_utc,
                        original_payload_sha256=original_payload_sha256,
                        normalizer_version=normalizer_version,
                        pipeline_version=pipeline_version,
                        idempotency_key=idem_key,
                        canonical_id=canonical_id,
                        status="OUT_OF_ORDER_IGNORED",
                        recorded_at_utc=_now_iso(),
                    )
                    self._receipts[idem_key] = receipt
                    return "OUT_OF_ORDER", receipt.model_copy(deep=True)

            classification = "VERSION_UPDATED" if prior_versions else "NEW"
            receipt = IdempotencyReceiptDTO(
                receipt_id=str(uuid4()),
                tenant_id=tenant_id,
                source_system=source_system,
                entity_type=entity_type,
                source_record_id=source_record_id,
                source_record_version=source_record_version,
                source_updated_at_utc=source_updated_at_utc,
                original_payload_sha256=original_payload_sha256,
                normalizer_version=normalizer_version,
                pipeline_version=pipeline_version,
                idempotency_key=idem_key,
                canonical_id=canonical_id,
                status="APPLIED",
                recorded_at_utc=_now_iso(),
            )
            self._receipts[idem_key] = receipt
            self._record_versions.setdefault(rec_key, []).append(receipt)
            return classification, receipt.model_copy(deep=True)

    def append_dead_letter(
        self,
        rec: DeadLetterRecordDTO,
        *,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
    ) -> None:
        with self._lock:
            self._assert_fenced_job(
                tenant_id=rec.tenant_id,
                job_id=rec.job_id,
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                require_active_lease=require_active_lease,
                now=now,
            )
            self._dead_letters.append(rec.model_copy(deep=True))

    def list_dead_letters(self, *, tenant_id: str, job_id: Optional[str] = None) -> list[DeadLetterRecordDTO]:
        with self._lock:
            items = [d.model_copy(deep=True) for d in self._dead_letters if d.tenant_id == tenant_id]
            if job_id:
                items = [d for d in items if d.job_id == job_id]
            return items

    def append_audit(
        self,
        event: SourceRetrievalAuditDTO,
        *,
        expected_worker_id: Optional[str] = None,
        expected_attempt_count: Optional[int] = None,
        require_active_lease: bool = False,
        now: Optional[datetime] = None,
    ) -> None:
        with self._lock:
            self._assert_fenced_job(
                tenant_id=event.tenant_id,
                job_id=event.job_id,
                expected_worker_id=expected_worker_id,
                expected_attempt_count=expected_attempt_count,
                require_active_lease=require_active_lease,
                now=now,
            )
            self._audits.append(event.model_copy(deep=True))

    def list_audits(self, *, tenant_id: str, job_id: Optional[str] = None) -> list[SourceRetrievalAuditDTO]:
        with self._lock:
            items = [a.model_copy(deep=True) for a in self._audits if a.tenant_id == tenant_id]
            if job_id:
                items = [a for a in items if a.job_id == job_id]
            return items


class PostgresDisposableQueueHelper:
    """Demonstrates real PostgreSQL `FOR UPDATE SKIP LOCKED` job claiming & durable idempotency
    on a disposable test PostgreSQL database without touching migrations 0001-0009.
    """

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def init_disposable_tables(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS tmp_p1t12_jobs (
                        job_id TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        connector_code TEXT NOT NULL,
                        state TEXT NOT NULL,
                        claimed_by TEXT NULL,
                        lease_expires_at TIMESTAMPTZ NULL,
                        cursor_token TEXT NULL,
                        records_committed INT NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS tmp_p1t12_idempotency (
                        idempotency_key TEXT PRIMARY KEY,
                        tenant_id TEXT NOT NULL,
                        source_record_id TEXT NOT NULL,
                        source_version TEXT NOT NULL,
                        committed_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    """
                )
            )

    def enqueue_job(self, *, job_id: str, tenant_id: str, connector_code: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tmp_p1t12_jobs (job_id, tenant_id, connector_code, state) "
                    "VALUES (:jid, :tid, :cc, 'QUEUED')"
                ),
                {"jid": job_id, "tid": tenant_id, "cc": connector_code},
            )

    def claim_job_skip_locked(self, *, worker_id: str, lease_seconds: int = 30) -> Optional[str]:
        with self.engine.begin() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT job_id FROM tmp_p1t12_jobs
                    WHERE state = 'QUEUED'
                       OR (state = 'RUNNING' AND lease_expires_at <= now())
                    ORDER BY job_id ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """
                )
            ).fetchone()
            if row is None:
                return None
            jid = str(row[0])
            conn.execute(
                text(
                    """
                    UPDATE tmp_p1t12_jobs
                    SET state = 'RUNNING',
                        claimed_by = :wid,
                        lease_expires_at = now() + (:sec || ' seconds')::interval
                    WHERE job_id = :jid
                    """
                ),
                {"wid": worker_id, "sec": lease_seconds, "jid": jid},
            )
            return jid

    def commit_record_idempotently(
        self, *, job_id: str, tenant_id: str, idempotency_key: str, source_record_id: str, source_version: str, cursor_token: str
    ) -> bool:
        """Atomically record idempotency key + advance job cursor & count in one PG transaction."""
        with self.engine.begin() as conn:
            res = conn.execute(
                text(
                    """
                    INSERT INTO tmp_p1t12_idempotency (idempotency_key, tenant_id, source_record_id, source_version)
                    VALUES (:ik, :tid, :rid, :ver)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    """
                ),
                {"ik": idempotency_key, "tid": tenant_id, "rid": source_record_id, "ver": source_version},
            )
            inserted = (res.rowcount or 0) > 0
            if inserted:
                conn.execute(
                    text(
                        """
                        UPDATE tmp_p1t12_jobs
                        SET records_committed = records_committed + 1,
                            cursor_token = :cur
                        WHERE job_id = :jid
                        """
                    ),
                    {"cur": cursor_token, "jid": job_id},
                )
            return inserted


default_orchestration_store = InMemoryOrchestrationStore()
