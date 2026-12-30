"""Durable Multi-Worker Ingestion Orchestrator (Phase 1, Task 12).

Supports safe job claiming, lease expiration, worker heartbeat, abandoned job recovery,
per-tenant & per-connector concurrency quotas, retry scheduling, dead-letter routing,
and cooperative cancellation without requiring Redis, Kafka, or Temporal.
"""
from __future__ import annotations

import logging
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import uuid4

from app.modules.integrations.connectors.registry import ConnectorRegistry
from app.modules.integrations.connectors.retry import (
    CancellationToken,
    ConnectorError,
    JobCancelledError,
)
from app.modules.integrations.orchestration.pipeline import IngestionProcessingPipeline
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IngestionJobDTO,
    IngestionJobState,
    JobAttemptDTO,
    SourceRetrievalAuditDTO,
    StaleWorkerLeaseError,
)
from app.modules.integrations.orchestration.store import InMemoryOrchestrationStore

logger = logging.getLogger(__name__)


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_dt().isoformat().replace("+00:00", "Z")


class IngestionWorkerOrchestrator:
    """Claims queued/retry-eligible jobs, runs the 10-step pipeline, and handles retries/dead-letters."""

    def __init__(
        self,
        *,
        worker_id: str,
        store: Any,
        connector_registry: ConnectorRegistry,
        pipeline: IngestionProcessingPipeline,
        lease_seconds: int = 30,
    ) -> None:
        self.worker_id = worker_id
        self.store = store
        self.connector_registry = connector_registry
        self.pipeline = pipeline
        self.lease_seconds = lease_seconds

    def run_once(
        self,
        *,
        cancellation: Optional[CancellationToken] = None,
        now: Optional[datetime] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[IngestionJobDTO]:
        # Reclaim any abandoned jobs whose worker leases expired
        if tenant_id is not None:
            self.store.recover_abandoned_jobs(now=now, tenant_id=tenant_id)
            claimed = self.store.claim_next_job(
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
                now=now,
                tenant_id=tenant_id,
            )
        else:
            self.store.recover_abandoned_jobs(now=now)
            claimed = self.store.claim_next_job(
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
                now=now,
            )
        if claimed is None:
            return None

        attempt_id = str(uuid4())
        attempt = JobAttemptDTO(
            attempt_id=attempt_id,
            job_id=claimed.job_id,
            tenant_id=claimed.tenant_id,
            attempt_number=claimed.attempt_count,
            worker_id=self.worker_id,
            started_at_utc=_now_iso(),
            cursor_before=claimed.cursor_token,
        )
        fence_kwargs = {
            "expected_worker_id": self.worker_id,
            "expected_attempt_count": claimed.attempt_count,
            "require_active_lease": True,
        }

        def _atomic_ctx():
            return (
                self.store.atomic_batch(tenant_id=claimed.tenant_id)
                if hasattr(self.store, "atomic_batch")
                else nullcontext()
            )

        try:
            # F-23A-01: Fence initial attempt persistence against immediate lease loss
            self.store.save_attempt(attempt, **fence_kwargs)
            connector = self.connector_registry.get(claimed.connector_code)
            finished = self.pipeline.execute_job(
                job=claimed,
                connector=connector,
                cancellation=cancellation,
            )
            self.store.save_attempt(
                attempt.model_copy(
                    update={
                        "finished_at_utc": _now_iso(),
                        "outcome": (
                            "SUCCEEDED_WITH_WARNINGS"
                            if finished.state == IngestionJobState.COMPLETED_WITH_WARNINGS
                            else "SUCCEEDED"
                        ),
                        "cursor_after": finished.cursor_token,
                    }
                ),
                expected_attempt_count=claimed.attempt_count,
            )
            return finished

        except StaleWorkerLeaseError:
            logger.warning(
                "ingestion_worker_aborted_stale_lease",
                extra={
                    "job_id": claimed.job_id,
                    "worker_id": self.worker_id,
                    "attempt_number": claimed.attempt_count,
                },
            )
            raise

        except JobCancelledError as exc:
            with _atomic_ctx():
                cancelled = self.store.transition_job(
                    tenant_id=claimed.tenant_id,
                    job_id=claimed.job_id,
                    target_state=IngestionJobState.CANCELLED,
                    claimed_by_worker_id=None,
                    lease_expires_at_utc=None,
                    last_error_code=exc.code,
                    last_error_message=exc.message,
                    completed_at_utc=_now_iso(),
                    **fence_kwargs,
                )
                self.store.save_attempt(
                    attempt.model_copy(
                        update={
                            "finished_at_utc": _now_iso(),
                            "outcome": "CANCELLED",
                            "error_code": exc.code,
                            "error_message": exc.message,
                        }
                    )
                )
                self.store.append_audit(
                    SourceRetrievalAuditDTO(
                        audit_id=f"aud_ret_{uuid4().hex[:12]}",
                        tenant_id=claimed.tenant_id,
                        job_id=claimed.job_id,
                        connector_code=claimed.connector_code,
                        entity_type=claimed.entity_type,
                        action="JOB_CANCELLED",
                        actor_name=self.worker_id,
                        outcome="CANCELLED",
                        details=exc.message,
                        created_at_utc=_now_iso(),
                    )
                )
            return cancelled

        except ConnectorError as exc:
            can_retry = exc.retryable and claimed.attempt_count <= claimed.max_retries
            if can_retry:
                backoff_sec = min(5 * (2 ** max(0, claimed.attempt_count - 1)), 300)
                next_retry = (_now_dt() + timedelta(seconds=backoff_sec)).isoformat().replace("+00:00", "Z")
                with _atomic_ctx():
                    updated = self.store.transition_job(
                        tenant_id=claimed.tenant_id,
                        job_id=claimed.job_id,
                        target_state=IngestionJobState.RETRY_PENDING,
                        claimed_by_worker_id=None,
                        lease_expires_at_utc=None,
                        next_retry_at_utc=next_retry,
                        last_error_code=exc.code,
                        last_error_message=exc.message,
                        **fence_kwargs,
                    )
                    self.store.save_attempt(
                        attempt.model_copy(
                            update={
                                "finished_at_utc": _now_iso(),
                                "outcome": "RETRY_SCHEDULED",
                                "error_code": exc.code,
                                "error_message": exc.message,
                            }
                        )
                    )
                return updated

            # Terminal failure: job FAILED + attempt FAILED + DLQ MUST commit atomically (R-03)
            # and enforce worker lease fencing (R-01).
            try:
                with _atomic_ctx():
                    failed = self.store.transition_job(
                        tenant_id=claimed.tenant_id,
                        job_id=claimed.job_id,
                        target_state=IngestionJobState.FAILED,
                        claimed_by_worker_id=None,
                        lease_expires_at_utc=None,
                        last_error_code=exc.code,
                        last_error_message=exc.message,
                        completed_at_utc=_now_iso(),
                        **fence_kwargs,
                    )
                    self.store.save_attempt(
                        attempt.model_copy(
                            update={
                                "finished_at_utc": _now_iso(),
                                "outcome": "FAILED",
                                "error_code": exc.code,
                                "error_message": exc.message,
                            }
                        )
                    )
                    self.store.append_dead_letter(
                        DeadLetterRecordDTO(
                            dead_letter_id=str(uuid4()),
                            tenant_id=claimed.tenant_id,
                            job_id=claimed.job_id,
                            connector_code=claimed.connector_code,
                            entity_type=claimed.entity_type,
                            error_code=exc.code,
                            error_message=exc.message,
                            attempt_count=claimed.attempt_count,
                            created_at_utc=_now_iso(),
                        )
                    )
                return failed
            except StaleWorkerLeaseError:
                logger.warning(
                    "ingestion_worker_stale_lease_blocked_terminal_failure",
                    extra={
                        "job_id": claimed.job_id,
                        "worker_id": self.worker_id,
                        "attempt_number": claimed.attempt_count,
                    },
                )
                raise
            except Exception:
                logger.error(
                    "ingestion_worker_atomic_failure_persistence_rolled_back",
                    extra={
                        "job_id": claimed.job_id,
                        "worker_id": self.worker_id,
                        "attempt_number": claimed.attempt_count,
                    },
                )
                raise
