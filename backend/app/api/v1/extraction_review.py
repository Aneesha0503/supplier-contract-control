"""FastAPI Router for Document Extraction Persistence & Human Review (Phase 1, Task 8B).

Provides tenant-scoped, RBAC-protected, SoD-enforced review endpoints backed by
durable PostgreSQL persistence (`PostgresExtractionReviewRepository`) under
Migration `0009_document_extraction_history`.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.modules.doc_intel.postgres_review_repository import PostgresExtractionReviewRepository
from app.modules.doc_intel.review_schemas import (
    EscalateReviewRequest,
    FactDecisionRequest,
    ObligationDecisionRequest,
    ReviewCorrectionRequest,
    ReviewDecisionStatus,
    SubmitCorrectionRequest,
)
from app.modules.doc_intel.review_workflow import ExtractionReviewService

router = APIRouter(prefix="/doc-intel/review", tags=["Document Extraction Review"])


def get_extraction_review_service(db: Session = Depends(get_db)) -> ExtractionReviewService:
    return ExtractionReviewService(PostgresExtractionReviewRepository(db))


def _commit_if_postgres(service: ExtractionReviewService) -> None:
    db = getattr(service.repo, "db", None)
    if db is not None:
        db.commit()


@router.get("/pending")
def api_list_pending_documents(
    current_user: CurrentUser = Depends(require_permission("doc_intel:view_extractions")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    items = service.list_pending_documents(actor=current_user)
    return make_response([item.model_dump(mode="json") for item in items])


@router.get("/runs")
def api_list_extraction_runs(
    document_id: Optional[str] = Query(default=None),
    review_status: Optional[ReviewDecisionStatus] = Query(default=None),
    current_user: CurrentUser = Depends(require_permission("doc_intel:view_extractions")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    runs = service.list_runs(
        actor=current_user, document_id=document_id, review_status=review_status
    )
    return make_response([r.model_dump(mode="json") for r in runs])


@router.get("/runs/{run_id}")
def api_get_extraction_run_detail(
    run_id: str,
    current_user: CurrentUser = Depends(require_permission("doc_intel:view_extractions")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    detail = service.get_run_detail(actor=current_user, run_id=run_id)
    return make_response(detail.model_dump(mode="json"))


@router.get("/runs/{run_id}/facts")
def api_list_run_facts(
    run_id: str,
    current_user: CurrentUser = Depends(require_permission("doc_intel:view_extractions")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    facts = service.list_facts(actor=current_user, run_id=run_id)
    return make_response([f.model_dump(mode="json") for f in facts])


@router.get("/facts/{fact_id}/evidence")
def api_get_fact_evidence(
    fact_id: str,
    current_user: CurrentUser = Depends(require_permission("doc_intel:view_extractions")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    ev = service.get_fact_evidence(actor=current_user, fact_id=fact_id)
    return make_response(ev.model_dump(mode="json") if ev is not None else None)


@router.post("/facts/{fact_id}/approve")
def api_approve_fact(
    fact_id: str,
    payload: FactDecisionRequest,
    current_user: CurrentUser = Depends(require_permission("doc_intel:review_facts")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    fact = service.approve_fact(actor=current_user, fact_id=fact_id, reason=payload.reason)
    _commit_if_postgres(service)
    return make_response(fact.model_dump(mode="json"))


@router.post("/facts/{fact_id}/reject")
def api_reject_fact(
    fact_id: str,
    payload: FactDecisionRequest,
    current_user: CurrentUser = Depends(require_permission("doc_intel:review_facts")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    fact = service.reject_fact(actor=current_user, fact_id=fact_id, reason=payload.reason)
    _commit_if_postgres(service)
    return make_response(fact.model_dump(mode="json"))


@router.post("/facts/{fact_id}/request-correction")
def api_request_fact_correction(
    fact_id: str,
    payload: FactDecisionRequest,
    current_user: CurrentUser = Depends(require_permission("doc_intel:review_facts")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    fact = service.request_fact_correction(
        actor=current_user, fact_id=fact_id, reason=payload.reason
    )
    _commit_if_postgres(service)
    return make_response(fact.model_dump(mode="json"))


@router.post("/facts/{fact_id}/corrections", status_code=201)
def api_submit_fact_correction(
    fact_id: str,
    payload: SubmitCorrectionRequest,
    current_user: CurrentUser = Depends(require_permission("doc_intel:submit_correction")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    corr = service.submit_correction(
        actor=current_user,
        fact_id=fact_id,
        corrected_value=payload.corrected_value,
        reason=payload.reason,
    )
    _commit_if_postgres(service)
    return make_response(corr.model_dump(mode="json"))


@router.get("/facts/{fact_id}/corrections")
def api_list_fact_corrections(
    fact_id: str,
    current_user: CurrentUser = Depends(require_permission("doc_intel:view_extractions")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    history = service.list_correction_history(actor=current_user, fact_id=fact_id)
    return make_response([c.model_dump(mode="json") for c in history])


@router.post("/corrections/{correction_id}/decision")
def api_decide_correction(
    correction_id: str,
    payload: ReviewCorrectionRequest,
    current_user: CurrentUser = Depends(require_permission("doc_intel:approve_correction")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    corr = service.decide_correction(
        actor=current_user,
        correction_id=correction_id,
        decision=payload.decision,
        note=payload.note,
    )
    _commit_if_postgres(service)
    return make_response(corr.model_dump(mode="json"))


@router.post("/obligations/{obligation_id}/decision")
def api_decide_obligation_candidate(
    obligation_id: str,
    payload: ObligationDecisionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    ob = service.decide_obligation_candidate(
        actor=current_user,
        obligation_id=obligation_id,
        decision=payload.decision,
        reason=payload.reason,
        contract_id=payload.contract_id,
        contract_version_id=payload.contract_version_id,
    )
    _commit_if_postgres(service)
    return make_response(ob.model_dump(mode="json"))


@router.post("/runs/{run_id}/escalate")
def api_escalate_extraction_run(
    run_id: str,
    payload: EscalateReviewRequest,
    current_user: CurrentUser = Depends(require_permission("doc_intel:escalate_review")),
    service: ExtractionReviewService = Depends(get_extraction_review_service),
):
    run = service.escalate_run(
        actor=current_user,
        run_id=run_id,
        reason=payload.reason,
        clause_reference=payload.clause_reference,
    )
    _commit_if_postgres(service)
    return make_response(run.model_dump(mode="json"))
