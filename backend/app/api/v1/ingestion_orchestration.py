"""FastAPI Router for Durable Data Ingestion Pipeline & Connector Orchestration (Phase 1, Task 12).

Mounted at `/api/v1/integrations/ingestion`. Enforces tenant isolation, RBAC
(`integrations:sync` / `integrations:configure`), audit logging, and zero exposure
of credentials, encryption keys, or internal storage paths.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.modules.integrations.connectors.registry import (
    ConnectorRegistry,
    build_default_connector_registry,
)
from app.modules.correlation.engine import CrossSourceCorrelationEngine
from app.modules.correlation.postgres_repository import PostgresCorrelationRepository
from app.modules.integrations.orchestration.pipeline import IngestionProcessingPipeline
from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore


def build_production_ingestion_pipeline(
    db: Session, store: PostgresOrchestrationStore
) -> IngestionProcessingPipeline:
    """Build production IngestionProcessingPipeline sharing `db` with PostgresCorrelationRepository(auto_commit=False).

    Preserves Task 23B-R same-session ACID atomicity inside `store.atomic_batch()`.
    """
    corr_repo = PostgresCorrelationRepository(db, auto_commit=False)
    return IngestionProcessingPipeline(
        store=store,
        correlation_engine=CrossSourceCorrelationEngine(corr_repo),
    )
from app.modules.integrations.orchestration.schemas import (
    CreateIngestionJobRequest,
    IngestionJobDTO,
    IngestionJobState,
    SourceRetrievalAuditDTO,
)

router = APIRouter(
    prefix="/integrations/ingestion",
    tags=["Durable Ingestion Pipeline & Connector Orchestration"],
)


def get_orchestration_store(db: Session = Depends(get_db)) -> PostgresOrchestrationStore:
    """Production dependency returning the durable PostgreSQL orchestration store."""
    return PostgresOrchestrationStore(db)


def get_connector_registry() -> ConnectorRegistry:
    return build_default_connector_registry()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@router.get("/capabilities")
def api_list_connector_capabilities(
    connector_code: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    registry: ConnectorRegistry = Depends(get_connector_registry),
):
    manifests = registry.list_capabilities(connector_code=connector_code)
    return make_response([m.model_dump(mode="json") for m in manifests])


@router.post("/jobs", status_code=201)
def api_create_ingestion_job(
    payload: CreateIngestionJobRequest,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
    registry: ConnectorRegistry = Depends(get_connector_registry),
):
    code = payload.connector_code.strip().upper()
    et = payload.entity_type.strip().upper()
    manifest = registry.get(code).discover_capabilities()
    if et not in manifest.supported_entity_types:
        raise ApiException(
            status_code=422,
            code="UNSUPPORTED_ENTITY_TYPE",
            message=f"Connector '{code}' does not support entity_type '{et}'.",
        )
    now = _now_iso()
    job_id = str(uuid4())
    tenant_id = str(current_user.organization_id)
    job = IngestionJobDTO(
        job_id=job_id,
        tenant_id=tenant_id,
        connector_code=code,
        entity_type=et,
        mode=payload.mode,
        state=IngestionJobState.QUEUED if payload.queue_immediately else IngestionJobState.CREATED,
        created_by_id=str(current_user.id),
        created_by_name=current_user.full_name,
        created_at_utc=now,
        updated_at_utc=now,
        max_retries=payload.max_retries,
    )
    saved = store.create_job(job)
    store.append_audit(
        SourceRetrievalAuditDTO(
            audit_id=f"aud_ret_{uuid4().hex[:12]}",
            tenant_id=tenant_id,
            job_id=job_id,
            connector_code=code,
            entity_type=et,
            action="JOB_CREATED",
            actor_name=current_user.full_name,
            outcome="SUCCESS",
            details=f"Created ingestion job in state {saved.state.value} (mode={saved.mode}).",
            created_at_utc=now,
        )
    )
    return make_response(saved.model_dump(mode="json"))


@router.get("/jobs")
def api_list_ingestion_jobs(
    connector_code: Optional[str] = Query(default=None),
    state: Optional[IngestionJobState] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    jobs = store.list_jobs(
        tenant_id=str(current_user.organization_id),
        connector_code=connector_code,
        state=state,
    )
    return make_response([j.model_dump(mode="json") for j in jobs])


@router.get("/jobs/{job_id}")
def api_get_ingestion_job(
    job_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    job = store.get_job(tenant_id=str(current_user.organization_id), job_id=job_id)
    if job is None:
        raise ApiException(status_code=404, code="INGESTION_JOB_NOT_FOUND", message="Ingestion job not found.")
    return make_response(job.model_dump(mode="json"))


@router.get("/jobs/{job_id}/history")
def api_get_job_execution_history(
    job_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    tenant_id = str(current_user.organization_id)
    if store.get_job(tenant_id=tenant_id, job_id=job_id) is None:
        raise ApiException(status_code=404, code="INGESTION_JOB_NOT_FOUND", message="Ingestion job not found.")
    attempts = store.list_attempts(tenant_id=tenant_id, job_id=job_id)
    return make_response([a.model_dump(mode="json") for a in attempts])


@router.post("/jobs/{job_id}/cancel")
def api_cancel_ingestion_job(
    job_id: str,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    tenant_id = str(current_user.organization_id)
    job = store.get_job(tenant_id=tenant_id, job_id=job_id)
    if job is None:
        raise ApiException(status_code=404, code="INGESTION_JOB_NOT_FOUND", message="Ingestion job not found.")
    cancelled = store.transition_job(
        tenant_id=tenant_id,
        job_id=job_id,
        target_state=IngestionJobState.CANCELLED,
        cancellation_requested=True,
        claimed_by_worker_id=None,
        lease_expires_at_utc=None,
        completed_at_utc=_now_iso(),
    )
    store.append_audit(
        SourceRetrievalAuditDTO(
            audit_id=f"aud_ret_{uuid4().hex[:12]}",
            tenant_id=tenant_id,
            job_id=job_id,
            connector_code=cancelled.connector_code,
            entity_type=cancelled.entity_type,
            action="JOB_CANCELLED_BY_USER",
            actor_name=current_user.full_name,
            outcome="CANCELLED",
            details="Job cancelled by authorized operator.",
            created_at_utc=_now_iso(),
        )
    )
    return make_response(cancelled.model_dump(mode="json"))


@router.post("/jobs/{job_id}/retry")
def api_retry_failed_job(
    job_id: str,
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    tenant_id = str(current_user.organization_id)
    job = store.get_job(tenant_id=tenant_id, job_id=job_id)
    if job is None:
        raise ApiException(status_code=404, code="INGESTION_JOB_NOT_FOUND", message="Ingestion job not found.")
    requeued = store.transition_job(
        tenant_id=tenant_id,
        job_id=job_id,
        target_state=IngestionJobState.QUEUED,
        next_retry_at_utc=None,
        completed_at_utc=None,
    )
    store.append_audit(
        SourceRetrievalAuditDTO(
            audit_id=f"aud_ret_{uuid4().hex[:12]}",
            tenant_id=tenant_id,
            job_id=job_id,
            connector_code=requeued.connector_code,
            entity_type=requeued.entity_type,
            action="JOB_RETRIED_BY_USER",
            actor_name=current_user.full_name,
            outcome="SUCCESS",
            details="Failed job re-queued for execution.",
            created_at_utc=_now_iso(),
        )
    )
    return make_response(requeued.model_dump(mode="json"))


@router.get("/checkpoints")
def api_list_checkpoints(
    current_user: CurrentUser = Depends(get_current_user),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    cps = store.list_checkpoints(tenant_id=str(current_user.organization_id))
    return make_response([c.model_dump(mode="json") for c in cps])


@router.get("/errors")
def api_list_ingestion_errors(
    job_id: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    errs = store.list_dead_letters(tenant_id=str(current_user.organization_id), job_id=job_id)
    return make_response([e.model_dump(mode="json") for e in errs])


@router.post("/errors/{dead_letter_id}/replay")
def api_replay_dead_letter(
    dead_letter_id: str,
    reason: str = Query(default="Authorized operator replay"),
    current_user: CurrentUser = Depends(require_permission("integrations:sync")),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    if not hasattr(store, "replay_dead_letter"):
        raise ApiException(status_code=501, code="REPLAY_NOT_SUPPORTED", message="Dead-letter replay requires durable store.")
    try:
        replayed = store.replay_dead_letter(
            tenant_id=str(current_user.organization_id),
            dead_letter_id=dead_letter_id,
            actor_name=current_user.full_name,
            reason=reason,
        )
    except KeyError:
        raise ApiException(status_code=404, code="DEAD_LETTER_NOT_FOUND", message="Dead-letter record not found.")
    return make_response(replayed.model_dump(mode="json"))


@router.get("/audit")
def api_list_source_retrieval_audit(
    job_id: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    store: PostgresOrchestrationStore = Depends(get_orchestration_store),
):
    audits = store.list_audits(tenant_id=str(current_user.organization_id), job_id=job_id)
    return make_response([a.model_dump(mode="json") for a in audits])
