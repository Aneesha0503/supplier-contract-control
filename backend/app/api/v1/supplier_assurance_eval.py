"""FastAPI Router for Read-Only Supplier Assurance Evaluation Engine (Phase 1, Task 11).

Mounted at `/api/v1/assurance/supplier-evaluations`. Preserves all existing
`/api/v1/assurance/*` Goods & Services endpoints untouched. Strictly read-only:
never creates cases, payment holds, invoice adjustments, or supplier emails.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.modules.assurance.evaluation.evaluation_engine import SupplierAssuranceEvaluationEngine
from app.modules.assurance.evaluation.postgres_repository import PostgresV4EvaluationRepository
from app.modules.assurance.evaluation.repository import SupplierAssuranceEvaluationRepository
from app.modules.assurance.evaluation.rule_registry import EVALUATION_RULE_CATALOGUE
from app.modules.assurance.evaluation.schemas import (
    EvaluationScope,
    RunSupplierAssuranceEvalRequest,
)
from app.modules.correlation.schemas import CorrelationRecord
from app.modules.normalization.schemas import NormalizedRecordResult

router = APIRouter(
    prefix="/assurance/supplier-evaluations",
    tags=["Supplier Assurance Evaluation Engine (Read-Only)"],
)


def get_eval_repository(db: Session = Depends(get_db)) -> SupplierAssuranceEvaluationRepository:
    return PostgresV4EvaluationRepository(db)


def get_eval_engine(
    repo: SupplierAssuranceEvaluationRepository = Depends(get_eval_repository),
) -> SupplierAssuranceEvaluationEngine:
    return SupplierAssuranceEvaluationEngine(repo)


def _run_scoped_eval(
    *,
    scope: EvaluationScope,
    target_identifier: str,
    payload: RunSupplierAssuranceEvalRequest,
    current_user: CurrentUser,
    engine: SupplierAssuranceEvaluationEngine,
) -> dict:
    recs = [NormalizedRecordResult.model_validate(r) for r in payload.normalized_records]
    corrs = [CorrelationRecord.model_validate(c) for c in payload.correlations]
    result = engine.evaluate(
        tenant_id=str(current_user.organization_id),
        scope=scope,
        target_identifier=target_identifier,
        normalized_records=recs,
        correlations=corrs,
        as_of_date=payload.as_of_date,
        actor_id=str(current_user.id),
        actor_name=current_user.full_name,
        actor_role=current_user.role,
    )
    return result.model_dump(mode="json")


@router.get("/rules")
def api_list_evaluation_rules(
    current_user: CurrentUser = Depends(get_current_user),
):
    return make_response([r.to_dict() for r in EVALUATION_RULE_CATALOGUE])


@router.post("/evaluate/suppliers/{supplier_code}")
def api_evaluate_supplier(
    supplier_code: str,
    payload: RunSupplierAssuranceEvalRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    engine: SupplierAssuranceEvaluationEngine = Depends(get_eval_engine),
):
    return make_response(
        _run_scoped_eval(
            scope=EvaluationScope.SUPPLIER,
            target_identifier=supplier_code,
            payload=payload,
            current_user=current_user,
            engine=engine,
        )
    )


@router.post("/evaluate/purchase-orders/{po_number}")
def api_evaluate_po(
    po_number: str,
    payload: RunSupplierAssuranceEvalRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    engine: SupplierAssuranceEvaluationEngine = Depends(get_eval_engine),
):
    return make_response(
        _run_scoped_eval(
            scope=EvaluationScope.PURCHASE_ORDER,
            target_identifier=po_number,
            payload=payload,
            current_user=current_user,
            engine=engine,
        )
    )


@router.post("/evaluate/invoices/{invoice_number}")
def api_evaluate_invoice_read_only(
    invoice_number: str,
    payload: RunSupplierAssuranceEvalRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    engine: SupplierAssuranceEvaluationEngine = Depends(get_eval_engine),
):
    return make_response(
        _run_scoped_eval(
            scope=EvaluationScope.INVOICE,
            target_identifier=invoice_number,
            payload=payload,
            current_user=current_user,
            engine=engine,
        )
    )


@router.post("/evaluate/contracts/{contract_number}")
def api_evaluate_contract(
    contract_number: str,
    payload: RunSupplierAssuranceEvalRequest,
    current_user: CurrentUser = Depends(require_permission("investigation:run_on_demand")),
    engine: SupplierAssuranceEvaluationEngine = Depends(get_eval_engine),
):
    return make_response(
        _run_scoped_eval(
            scope=EvaluationScope.CONTRACT,
            target_identifier=contract_number,
            payload=payload,
            current_user=current_user,
            engine=engine,
        )
    )


@router.get("/history")
def api_list_evaluation_history(
    scope: Optional[EvaluationScope] = Query(default=None),
    target_identifier: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    repo: SupplierAssuranceEvaluationRepository = Depends(get_eval_repository),
):
    items = repo.list_history(
        tenant_id=str(current_user.organization_id),
        scope=scope,
        target_identifier=target_identifier,
    )
    return make_response([i.model_dump(mode="json") for i in items])


@router.get("/findings")
def api_list_findings(
    evaluation_id: Optional[str] = Query(default=None),
    supplier_code: Optional[str] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    repo: SupplierAssuranceEvaluationRepository = Depends(get_eval_repository),
):
    items = repo.list_findings(
        tenant_id=str(current_user.organization_id),
        evaluation_id=evaluation_id,
        supplier_code=supplier_code,
    )
    return make_response([f.model_dump(mode="json") for f in items])


@router.get("/findings/{finding_id}")
def api_get_finding_detail(
    finding_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    repo: SupplierAssuranceEvaluationRepository = Depends(get_eval_repository),
):
    finding = repo.get_finding(tenant_id=str(current_user.organization_id), finding_id=finding_id)
    if finding is None:
        raise ApiException(status_code=404, code="FINDING_NOT_FOUND", message="Finding not found.")
    return make_response(finding.model_dump(mode="json"))


@router.get("/findings/{finding_id}/evidence")
def api_get_finding_evidence(
    finding_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    repo: SupplierAssuranceEvaluationRepository = Depends(get_eval_repository),
):
    finding = repo.get_finding(tenant_id=str(current_user.organization_id), finding_id=finding_id)
    if finding is None:
        raise ApiException(status_code=404, code="FINDING_NOT_FOUND", message="Finding not found.")
    return make_response([e.model_dump(mode="json") for e in finding.supporting_evidence])


@router.get("/{evaluation_id}")
def api_get_evaluation_result(
    evaluation_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    repo: SupplierAssuranceEvaluationRepository = Depends(get_eval_repository),
):
    rec = repo.get(tenant_id=str(current_user.organization_id), evaluation_id=evaluation_id)
    if rec is None:
        raise ApiException(status_code=404, code="EVALUATION_NOT_FOUND", message="Evaluation not found.")
    return make_response(rec.model_dump(mode="json"))
