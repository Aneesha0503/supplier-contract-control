"""Tenant-Scoped Persistence & Retrieval Repository for Services Assurance (Task 2D.2b).

Reuses the existing RLS-enforced `assurance_runs` and `assurance_checks` tables
(already extended by Migration `0005_services_assurance` with `work_order_id`,
`service_entry_sheet_id`, and `SERVICE_*` `evaluation_scope` values).
- NEVER calls `set_rls_bypass`.
- NEVER modifies canonical ERP/CMMS/Email/DMS source records.
- NEVER creates `AssuranceCase` rows automatically.
"""
from __future__ import annotations

from datetime import date
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.models.entities import AssuranceCheck, AssuranceRun
from app.modules.assurance.models import ZERO
from app.modules.assurance.services.schemas import ServiceAssuranceEvaluationResult

SERVICE_EVALUATION_SCOPES: tuple[str, ...] = (
    "SERVICE_WORK_ORDER",
    "SERVICE_ENTRY_SHEET",
    "SERVICE_INVOICE",
    "SERVICE_PERIOD",
)


def save_service_evaluation_run(
    db: Session,
    *,
    result: ServiceAssuranceEvaluationResult,
    initiated_by: str,
    period_start: date,
    period_end: date,
    entry_point: str = "On-demand Investigation",
) -> AssuranceRun:
    set_rls_org_context(db, result.organization_id)
    exp = result.exposure
    rec_payable = exp.supported_invoice_amount if exp else ZERO
    rec_hold = exp.total_recommended_hold if exp else ZERO
    calc_exposure = (
        rec_hold
        if rec_hold > ZERO
        else (exp.potential_recovery_exposure if exp and exp.potential_recovery_exposure > ZERO else (exp.potential_sla_credit if exp else ZERO))
    )

    run_dedupe = f"{result.evaluation_scope}:{result.evidence_fingerprint[:32]}:{uuid4().hex[:8]}"
    snapshot = result.to_snapshot_dict()

    run = AssuranceRun(
        id=result.evaluation_id,
        organization_id=result.organization_id,
        supplier_id=result.supplier_id,
        contract_id=result.contract_id,
        purchase_order_id=result.purchase_order_id,
        work_order_id=result.work_order_id,
        service_entry_sheet_id=result.service_entry_sheet_id,
        invoice_id=result.invoice_id,
        run_code=result.run_code,
        entry_point=entry_point,
        business_module="Services Assurance",
        period_start=period_start,
        period_end=period_end,
        initiated_by=initiated_by,
        outcome=result.overall_outcome,
        calculated_exposure=calc_exposure,
        summary=result.summary,
        dedupe_key=run_dedupe,
        executed_at=result.executed_at,
        evaluation_scope=result.evaluation_scope,
        rule_version=result.rule_version,
        evidence_fingerprint=result.evidence_fingerprint,
        currency=result.currency,
        recommended_payable=rec_payable,
        recommended_hold=rec_hold,
        evidence_completeness_pct=result.evidence_completeness_pct,
        result_payload=snapshot,
    )
    db.add(run)
    db.flush()

    for rr in result.rule_results:
        db.add(
            AssuranceCheck(
                organization_id=result.organization_id,
                run_id=run.id,
                obligation_id=None,
                rule_code=rr.rule_id,
                decision_outcome=rr.status,
                calculated_exposure=rr.calculated_exposure,
                missing_evidence=rr.missing_evidence,
                dedupe_key=f"{run.id}:{rr.rule_id}",
                rule_version=rr.rule_version,
                severity=rr.severity,
                explanation=rr.explanation,
                evidence_refs=[ref.to_dict() for ref in rr.evidence_refs],
            )
        )
    db.flush()
    return run


def list_service_evaluation_runs(
    db: Session,
    *,
    organization_id: UUID,
    work_order_id: Optional[UUID] = None,
    service_entry_sheet_id: Optional[UUID] = None,
    invoice_id: Optional[UUID] = None,
    evaluation_scope: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AssuranceRun], int]:
    set_rls_org_context(db, organization_id)
    base_where = [
        AssuranceRun.organization_id == organization_id,
        AssuranceRun.evaluation_scope.in_(SERVICE_EVALUATION_SCOPES),
    ]
    if work_order_id is not None:
        base_where.append(AssuranceRun.work_order_id == work_order_id)
    if service_entry_sheet_id is not None:
        base_where.append(AssuranceRun.service_entry_sheet_id == service_entry_sheet_id)
    if invoice_id is not None:
        base_where.append(AssuranceRun.invoice_id == invoice_id)
    if evaluation_scope and evaluation_scope != "ALL":
        base_where.append(AssuranceRun.evaluation_scope == evaluation_scope.upper())

    total = db.execute(select(func.count(AssuranceRun.id)).where(*base_where)).scalar_one()
    rows = list(
        db.execute(
            select(AssuranceRun)
            .where(*base_where)
            .order_by(AssuranceRun.executed_at.desc(), AssuranceRun.id.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return rows, int(total)


def get_service_evaluation_run(
    db: Session,
    *,
    organization_id: UUID,
    evaluation_id: UUID,
) -> AssuranceRun:
    set_rls_org_context(db, organization_id)
    run = db.execute(
        select(AssuranceRun).where(
            AssuranceRun.organization_id == organization_id,
            AssuranceRun.id == evaluation_id,
            AssuranceRun.evaluation_scope.in_(SERVICE_EVALUATION_SCOPES),
        )
    ).scalar_one_or_none()
    if run is None:
        raise ApiException(
            status_code=404,
            code="SERVICE_ASSURANCE_EVALUATION_NOT_FOUND",
            message=f"Services assurance evaluation '{evaluation_id}' was not found in your organization.",
        )
    return run


def get_service_evaluation_checks(
    db: Session,
    *,
    organization_id: UUID,
    evaluation_id: UUID,
) -> list[AssuranceCheck]:
    set_rls_org_context(db, organization_id)
    get_service_evaluation_run(db, organization_id=organization_id, evaluation_id=evaluation_id)
    return list(
        db.execute(
            select(AssuranceCheck)
            .where(
                AssuranceCheck.organization_id == organization_id,
                AssuranceCheck.run_id == evaluation_id,
            )
            .order_by(AssuranceCheck.rule_code.asc())
        )
        .scalars()
        .all()
    )
