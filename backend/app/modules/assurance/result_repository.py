"""Tenant-Scoped Persistence & Retrieval Repository for Financial Assurance Evaluations (Task 2C.3).

Persists evaluation runs into the existing RLS-enforced `assurance_runs` and `assurance_checks`
tables (extended additively by Migration `0004_financial_assurance`).
- NEVER calls `set_rls_bypass`.
- NEVER modifies canonical ERP/QMS/Email/DMS source records.
- NEVER creates `AssuranceCase` rows automatically.
- Preserves full evaluation history: re-running against unchanged evidence + same rule version
  reuses the existing deterministic evaluation by `evidence_fingerprint` (unless `force_new_run=True`),
  while any source record change or rule version change produces a new traceable evaluation record!
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.models.entities import AssuranceCheck, AssuranceRun
from app.modules.assurance.models import AssuranceEvaluationResult, ZERO


def find_existing_evaluation_by_fingerprint(
    db: Session,
    *,
    organization_id: UUID,
    evidence_fingerprint: str,
    evaluation_scope: str,
    rule_version: str,
) -> Optional[AssuranceRun]:
    set_rls_org_context(db, organization_id)
    return (
        db.execute(
            select(AssuranceRun)
            .where(
                AssuranceRun.organization_id == organization_id,
                AssuranceRun.evidence_fingerprint == evidence_fingerprint,
                AssuranceRun.evaluation_scope == evaluation_scope,
                AssuranceRun.rule_version == rule_version,
            )
            .order_by(AssuranceRun.executed_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def save_evaluation_run(
    db: Session,
    *,
    result: AssuranceEvaluationResult,
    initiated_by: str,
    period_start: date,
    period_end: date,
    entry_point: str = "On-demand Investigation",
) -> AssuranceRun:
    set_rls_org_context(db, result.organization_id)
    exp = result.exposure
    rec_payable = exp.supported_payable if exp else ZERO
    rec_hold = exp.total_recommended_hold if exp else ZERO
    calc_exposure = (
        rec_hold
        if rec_hold > ZERO
        else (exp.potential_recovery_amount if exp else ZERO)
    )

    run_dedupe = f"{result.evaluation_scope}:{result.evidence_fingerprint[:32]}:{uuid4().hex[:8]}"
    snapshot = result.to_snapshot_dict()

    run = AssuranceRun(
        id=result.evaluation_id,
        organization_id=result.organization_id,
        supplier_id=result.supplier_id,
        contract_id=result.contract_id,
        contract_version_id=result.contract_version_id,
        purchase_order_id=result.purchase_order_id,
        invoice_id=result.invoice_id,
        run_code=result.run_code,
        entry_point=entry_point,
        business_module="Goods Assurance",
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
        chk = AssuranceCheck(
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
        db.add(chk)
    db.flush()
    return run


def list_evaluation_runs(
    db: Session,
    *,
    organization_id: UUID,
    purchase_order_id: Optional[UUID] = None,
    invoice_id: Optional[UUID] = None,
    evaluation_scope: Optional[str] = None,
    limit: int = 50,
) -> list[AssuranceRun]:
    set_rls_org_context(db, organization_id)
    stmt = (
        select(AssuranceRun)
        .where(
            AssuranceRun.organization_id == organization_id,
            AssuranceRun.evaluation_scope.in_(("PURCHASE_ORDER", "INVOICE", "PO_INVOICES")),
        )
        .order_by(AssuranceRun.executed_at.desc())
        .limit(limit)
    )
    if purchase_order_id is not None:
        stmt = stmt.where(AssuranceRun.purchase_order_id == purchase_order_id)
    if invoice_id is not None:
        stmt = stmt.where(AssuranceRun.invoice_id == invoice_id)
    if evaluation_scope and evaluation_scope != "ALL":
        stmt = stmt.where(AssuranceRun.evaluation_scope == evaluation_scope.upper())
    return list(db.execute(stmt).scalars().all())


def get_evaluation_run(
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
        )
    ).scalar_one_or_none()
    if run is None:
        raise ApiException(
            status_code=404,
            code="ASSURANCE_EVALUATION_NOT_FOUND",
            message=f"Assurance evaluation '{evaluation_id}' was not found in your organization.",
        )
    return run


def get_evaluation_checks(
    db: Session,
    *,
    organization_id: UUID,
    evaluation_id: UUID,
) -> list[AssuranceCheck]:
    set_rls_org_context(db, organization_id)
    # Prove run exists in tenant first
    get_evaluation_run(db, organization_id=organization_id, evaluation_id=evaluation_id)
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
