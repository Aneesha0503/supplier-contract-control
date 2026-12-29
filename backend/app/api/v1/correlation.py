"""FastAPI Router for Cross-Source Evidence Correlation Engine (Phase 1, Task 10).

Mounted at `/api/v1/correlation`. Enforces tenant scope, RBAC (`case:verify_evidence`),
SoD, immutable review history, and zero exposure of internal storage keys or credentials.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.modules.correlation.engine import CrossSourceCorrelationEngine
from app.modules.correlation.postgres_repository import PostgresCorrelationRepository
from app.modules.correlation.repository import (
    CorrelationReviewService,
)
from app.modules.correlation.schemas import (
    CorrelateRecordsRequest,
    CorrelationDecisionRequest,
    CorrelationState,
    RevokeCorrelationRequest,
)
from app.modules.normalization.schemas import NormalizedRecordResult

router = APIRouter(prefix="/correlation", tags=["Cross-Source Evidence Correlation"])


def get_correlation_repository(db: Session = Depends(get_db)) -> PostgresCorrelationRepository:
    """Production dependency returning the durable PostgreSQL correlation repository."""
    return PostgresCorrelationRepository(db)


def get_correlation_review_service(
    repo: PostgresCorrelationRepository = Depends(get_correlation_repository),
) -> CorrelationReviewService:
    return CorrelationReviewService(repo)


def get_correlation_engine(
    repo: PostgresCorrelationRepository = Depends(get_correlation_repository),
) -> CrossSourceCorrelationEngine:
    return CrossSourceCorrelationEngine(repo)


@router.post("/correlate")
def api_correlate_normalized_records(
    payload: CorrelateRecordsRequest,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    engine: CrossSourceCorrelationEngine = Depends(get_correlation_engine),
):
    parsed_records = [NormalizedRecordResult.model_validate(r) for r in payload.normalized_records]
    batch = engine.correlate(
        tenant_id=str(current_user.organization_id),
        normalized_records=parsed_records,
        actor_id=str(current_user.id),
        actor_name=current_user.full_name,
        actor_role=current_user.role,
    )
    return make_response(batch.model_dump(mode="json"))


@router.get("/relationships")
def api_list_relationships(
    state: Optional[CorrelationState] = Query(default=None),
    entity_type: Optional[str] = Query(default=None),
    entity_id: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    items = service.list_relationships(
        actor=current_user, state=state, entity_type=entity_type, entity_id=entity_id
    )
    return make_response([item.model_dump(mode="json") for item in items])


@router.get("/relationships/pending")
def api_list_pending_relationships(
    current_user: CurrentUser = Depends(get_current_user),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    items = service.list_pending_review(actor=current_user)
    return make_response([item.model_dump(mode="json") for item in items])


@router.get("/relationships/{correlation_id}")
def api_get_relationship_detail(
    correlation_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    rec = service.get_relationship(actor=current_user, correlation_id=correlation_id)
    return make_response(rec.model_dump(mode="json"))


@router.get("/relationships/{correlation_id}/history")
def api_get_relationship_history(
    correlation_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    hist = service.get_history(actor=current_user, correlation_id=correlation_id)
    return make_response([h.model_dump(mode="json") for h in hist])


@router.post("/relationships/{correlation_id}/approve")
def api_approve_relationship(
    correlation_id: str,
    payload: CorrelationDecisionRequest,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    rec = service.approve_relationship(
        actor=current_user, correlation_id=correlation_id, reason=payload.reason
    )
    return make_response(rec.model_dump(mode="json"))


@router.post("/relationships/{correlation_id}/reject")
def api_reject_relationship(
    correlation_id: str,
    payload: CorrelationDecisionRequest,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    rec = service.reject_relationship(
        actor=current_user, correlation_id=correlation_id, reason=payload.reason
    )
    return make_response(rec.model_dump(mode="json"))


@router.post("/relationships/{correlation_id}/revoke")
def api_revoke_relationship(
    correlation_id: str,
    payload: RevokeCorrelationRequest,
    current_user: CurrentUser = Depends(require_permission("case:verify_evidence")),
    service: CorrelationReviewService = Depends(get_correlation_review_service),
):
    rec = service.revoke_relationship(
        actor=current_user, correlation_id=correlation_id, reason=payload.reason
    )
    return make_response(rec.model_dump(mode="json"))
