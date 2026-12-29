"""12-State Durable Ingestion Job State Machine (Phase 1, Task 12)."""
from __future__ import annotations

from app.core.schemas import ApiException
from app.modules.integrations.orchestration.schemas import IngestionJobState

ALLOWED_JOB_TRANSITIONS: dict[IngestionJobState, set[IngestionJobState]] = {
    IngestionJobState.CREATED: {IngestionJobState.QUEUED, IngestionJobState.CANCELLED},
    IngestionJobState.QUEUED: {IngestionJobState.RUNNING, IngestionJobState.CANCELLED},
    IngestionJobState.RUNNING: {
        IngestionJobState.RETRIEVING,
        IngestionJobState.FAILED,
        IngestionJobState.RETRY_PENDING,
        IngestionJobState.CANCELLED,
    },
    IngestionJobState.RETRIEVING: {
        IngestionJobState.VALIDATING,
        IngestionJobState.COMPLETED,
        IngestionJobState.FAILED,
        IngestionJobState.RETRY_PENDING,
        IngestionJobState.CANCELLED,
    },
    IngestionJobState.VALIDATING: {
        IngestionJobState.NORMALIZING,
        IngestionJobState.PERSISTING,
        IngestionJobState.FAILED,
        IngestionJobState.RETRY_PENDING,
        IngestionJobState.CANCELLED,
    },
    IngestionJobState.NORMALIZING: {
        IngestionJobState.PERSISTING,
        IngestionJobState.FAILED,
        IngestionJobState.RETRY_PENDING,
        IngestionJobState.CANCELLED,
    },
    IngestionJobState.PERSISTING: {
        IngestionJobState.RETRIEVING,  # Next page in paginated loop
        IngestionJobState.COMPLETED,
        IngestionJobState.COMPLETED_WITH_WARNINGS,
        IngestionJobState.FAILED,
        IngestionJobState.RETRY_PENDING,
        IngestionJobState.CANCELLED,
    },
    IngestionJobState.RETRY_PENDING: {
        IngestionJobState.QUEUED,
        IngestionJobState.RUNNING,
        IngestionJobState.FAILED,
        IngestionJobState.CANCELLED,
    },
    IngestionJobState.FAILED: {
        IngestionJobState.QUEUED,  # Explicit operator retry of eligible failed job
    },
    IngestionJobState.COMPLETED: set(),
    IngestionJobState.COMPLETED_WITH_WARNINGS: set(),
    IngestionJobState.CANCELLED: set(),
}

ACTIVE_JOB_STATES: set[IngestionJobState] = {
    IngestionJobState.RUNNING,
    IngestionJobState.RETRIEVING,
    IngestionJobState.VALIDATING,
    IngestionJobState.NORMALIZING,
    IngestionJobState.PERSISTING,
}


def validate_job_transition(current: IngestionJobState, target: IngestionJobState) -> None:
    if target not in ALLOWED_JOB_TRANSITIONS.get(current, set()):
        raise ApiException(
            status_code=409,
            code="INVALID_JOB_TRANSITION",
            message=f"Ingestion job cannot transition from {current.value} to {target.value}.",
        )
