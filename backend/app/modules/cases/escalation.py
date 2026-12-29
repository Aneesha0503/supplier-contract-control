"""Task 16B — Idempotent, Transactionally Safe Finding-to-Case Escalation Service.

Reuses existing PostgreSQL `0011` tables exclusively (zero migrations):
  - `assurance_runs`
  - `assurance_checks`
  - `assurance_cases` (linked via `check_id`, `supplier_id`, `contract_id`)
  - `evidence_items` (linked via `case_id`)
  - `correlation_links` (updates `assurance_case_id` where a valid canonical link exists)
  - `audit_logs` (append-only audit trail)

Guarantees:
- Enforces transaction-local RLS (`set_rls_org_context`) and RBAC (`case:create`).
- Idempotent per `(organization_id, check_id)`: repeated escalation returns the existing
  `AssuranceCase` (`created=False`) without creating duplicate cases, evidence, or creation audits.
- Transactionally atomic via `db.begin_nested()` savepoint: any failure while creating evidence,
  linking correlations, or writing audit logs rolls back cleanly with zero partial case left behind.
- Uses exact Python `Decimal` / string serialization (never floating-point arithmetic).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Callable, Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import set_rls_org_context
from app.core.money import quantize_ledger
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import CorrelationLink
from app.models.entities import AssuranceCase, AssuranceCheck, AssuranceRun, Contract, EvidenceItem, Supplier
from app.modules.cases.fsm import CaseLifecycleState, lifecycle_to_ui_status

_ESCALATABLE_OUTCOMES: frozenset[str] = frozenset({"FAIL", "REVIEW_REQUIRED", "WARNING"})

_SEVERITY_TO_PRIORITY: dict[str, str] = {
    "CRITICAL": "Critical",
    "HIGH": "High",
    "MEDIUM": "Medium",
    "LOW": "Low",
    "INFO": "Low",
}


@dataclass(frozen=True)
class CaseEscalationResult:
    case_id: UUID
    case_number: str
    created: bool
    evaluation_id: UUID
    check_id: UUID
    contract_version_id: Optional[UUID]
    claim_amount: Decimal
    currency: str
    evidence_count: int
    linked_correlation_count: int
    payload: dict[str, Any]


def _extract_price_expectation_and_observed(
    run: AssuranceRun, check: AssuranceCheck
) -> tuple[str, str, Optional[str], list[str]]:
    """Extract human-readable contract expectation, observed value, tx_date, and clause citations."""
    snap = run.result_payload or {}
    ta = snap.get("temporalAuthority") or {}
    tx_date: Optional[str] = ta.get("transactionDate")
    tx_src: Optional[str] = ta.get("transactionDateSource")
    ver_num: Optional[str] = ta.get("authoritativeVersionNumber")
    applied_amds: list[str] = list(ta.get("appliedAmendmentRefs") or [])

    citations: list[str] = []
    if ver_num:
        citations.append(f"Version {ver_num}")
    for ref in applied_amds:
        citations.append(f"Amendment {ref}")
    citations.append(f"Rule {check.rule_code} ({check.rule_version})")

    line_prices = snap.get("linePrices") or []
    inv_evals = snap.get("invoiceEvaluations") or []

    # Build expectation & observed strings from exact decimal strings in snapshot
    expectation_parts: list[str] = []
    observed_parts: list[str] = []
    if line_prices:
        lp = line_prices[0]
        sku = lp.get("materialSku", "SKU")
        ccy = lp.get("currency") or run.currency
        c_price = lp.get("contractUnitPrice") or lp.get("authoritativeUnitPrice")
        basis = lp.get("priceBasis", "CONTRACT")
        if c_price is not None:
            expectation_parts.append(f"{sku}: {c_price} {ccy} ({basis})")
        if tx_date:
            expectation_parts.append(f"as_of={tx_date} ({tx_src or 'tx'})")
    if inv_evals:
        ie = inv_evals[0]
        inv_num = ie.get("invoiceNumber", "INV")
        lines = ie.get("lines") or []
        if lines:
            il = lines[0]
            b_price = il.get("billedUnitPrice")
            var_amt = il.get("unitPriceVariance")
            var_pct = il.get("priceVariancePct")
            observed_parts.append(f"{inv_num}: billed {b_price} {run.currency} (delta={var_amt}, {var_pct}%)")
        else:
            observed_parts.append(f"{inv_num}: total={ie.get('signedTotalAmount')} {run.currency}")

    expectation = "; ".join(expectation_parts) if expectation_parts else (
        f"Contractual terms under {ver_num or 'governing contract'} ({run.currency})"
    )
    observed = "; ".join(observed_parts) if observed_parts else (
        f"{check.rule_code} variance exposure={quantize_ledger(check.calculated_exposure)} {run.currency}"
    )
    return expectation[:255], observed[:255], tx_date, citations


def _serialize_escalated_case(
    ac: AssuranceCase,
    *,
    supplier: Supplier,
    contract: Contract,
    run: AssuranceRun,
    check: AssuranceCheck,
    evidence_count: int,
    linked_correlation_count: int,
    created: bool,
    transaction_date: Optional[str],
) -> dict[str, Any]:
    return {
        "id": str(ac.id),
        "caseNumber": ac.case_number,
        "created": created,
        "title": ac.title,
        "supplierId": str(ac.supplier_id),
        "supplierName": supplier.legal_name,
        "contractId": str(ac.contract_id),
        "contractNumber": contract.contract_number,
        "contractVersionId": str(run.contract_version_id) if run.contract_version_id else None,
        "evaluationId": str(run.id),
        "runCode": run.run_code,
        "checkId": str(check.id),
        "ruleCode": check.rule_code,
        "domain": ac.business_module,
        "severity": ac.priority,
        "status": lifecycle_to_ui_status(ac.lifecycle_state),
        "lifecycleState": ac.lifecycle_state,
        "classification": ac.classification,
        "claimAmount": str(quantize_ledger(ac.claim_amount)),
        "currency": run.currency,
        "transactionDate": transaction_date,
        "openedDate": ac.opened_at.date().isoformat(),
        "targetResolutionDate": ac.target_resolution_date.isoformat(),
        "owner": ac.owner_name,
        "evidenceCount": evidence_count,
        "linkedCorrelationCount": linked_correlation_count,
        "clauseCitations": ac.clause_citations,
        "nextAction": ac.next_action,
    }


def escalate_check_to_case(
    db: Session,
    *,
    actor: CurrentUser,
    evaluation_id: UUID,
    check_id: UUID,
    owner_name: Optional[str] = None,
    target_resolution_date: Optional[date] = None,
    auto_commit: bool = True,
    _post_case_hook: Optional[Callable[[], None]] = None,
) -> CaseEscalationResult:
    """Idempotently and atomically escalate an assurance check into an `AssuranceCase`.

    `_post_case_hook` is an optional test-only seam invoked inside the nested savepoint
    after inserting `AssuranceCase` (before commit) to prove transactional rollback safety.
    """
    if not actor.has_permission("case:create"):
        raise ApiException(
            status_code=403,
            code="FORBIDDEN",
            message="User lacks required permission 'case:create' to escalate assurance checks.",
        )

    org_id = actor.organization_id
    set_rls_org_context(db, org_id)

    run = db.execute(
        select(AssuranceRun).where(
            AssuranceRun.organization_id == org_id,
            AssuranceRun.id == evaluation_id,
        )
    ).scalar_one_or_none()
    if run is None:
        raise ApiException(
            status_code=404,
            code="ASSURANCE_EVALUATION_NOT_FOUND",
            message=f"Assurance evaluation '{evaluation_id}' was not found in your organization.",
        )

    check = db.execute(
        select(AssuranceCheck)
        .where(
            AssuranceCheck.organization_id == org_id,
            AssuranceCheck.run_id == run.id,
            AssuranceCheck.id == check_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if check is None:
        raise ApiException(
            status_code=404,
            code="ASSURANCE_CHECK_NOT_FOUND",
            message=f"Assurance check '{check_id}' was not found on evaluation '{evaluation_id}'.",
        )

    if check.decision_outcome not in _ESCALATABLE_OUTCOMES:
        raise ApiException(
            status_code=422,
            code="CHECK_NOT_ESCALATABLE",
            message=(
                f"Check '{check.rule_code}' has outcome '{check.decision_outcome}' "
                "and cannot be escalated to a Supplier Assurance Case."
            ),
        )

    if run.contract_id is None:
        raise ApiException(
            status_code=422,
            code="MISSING_CONTRACT_FOR_CASE",
            message="Cannot escalate check to AssuranceCase because the evaluation has no governing contract_id.",
        )

    supplier = db.execute(
        select(Supplier).where(
            Supplier.organization_id == org_id,
            Supplier.id == run.supplier_id,
        )
    ).scalar_one()
    contract = db.execute(
        select(Contract).where(
            Contract.organization_id == org_id,
            Contract.id == run.contract_id,
        )
    ).scalar_one()

    expectation, observed, tx_date, citations = _extract_price_expectation_and_observed(run, check)

    # Idempotency check: reuse existing AssuranceCase linked to this check_id
    existing_case = db.execute(
        select(AssuranceCase)
        .where(
            AssuranceCase.organization_id == org_id,
            AssuranceCase.check_id == check.id,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if existing_case is not None:
        ev_cnt = int(
            db.execute(
                select(func.count(EvidenceItem.id)).where(
                    EvidenceItem.organization_id == org_id,
                    EvidenceItem.case_id == existing_case.id,
                )
            ).scalar_one()
        )
        corr_cnt = int(
            db.execute(
                select(func.count(CorrelationLink.id)).where(
                    CorrelationLink.organization_id == org_id,
                    CorrelationLink.assurance_case_id == existing_case.id,
                )
            ).scalar_one()
        )
        payload = _serialize_escalated_case(
            existing_case,
            supplier=supplier,
            contract=contract,
            run=run,
            check=check,
            evidence_count=ev_cnt,
            linked_correlation_count=corr_cnt,
            created=False,
            transaction_date=tx_date,
        )
        return CaseEscalationResult(
            case_id=existing_case.id,
            case_number=existing_case.case_number,
            created=False,
            evaluation_id=run.id,
            check_id=check.id,
            contract_version_id=run.contract_version_id,
            claim_amount=quantize_ledger(existing_case.claim_amount),
            currency=run.currency,
            evidence_count=ev_cnt,
            linked_correlation_count=corr_cnt,
            payload=payload,
        )

    # Atomic savepoint: Case + EvidenceItem + CorrelationLink update + AuditLog
    with db.begin_nested():
        existing_count = int(
            db.execute(
                select(func.count(AssuranceCase.id)).where(
                    AssuranceCase.organization_id == org_id
                )
            ).scalar_one()
        )
        case_number = f"SAC-2026-{existing_count + 101:03d}"
        claim_amt = quantize_ledger(
            check.calculated_exposure
            if check.calculated_exposure > Decimal("0")
            else run.recommended_hold
        )
        priority = _SEVERITY_TO_PRIORITY.get(check.severity.upper(), "High")
        resolution_dt = target_resolution_date or (date.today() + timedelta(days=14))
        case_title = f"[{check.rule_code}] {contract.contract_number} — Price/Assurance Variance Review ({run.run_code})"

        ac = AssuranceCase(
            organization_id=org_id,
            supplier_id=supplier.id,
            contract_id=contract.id,
            obligation_id=check.obligation_id,
            check_id=check.id,
            case_number=case_number,
            title=case_title[:255],
            business_module=run.business_module or "Goods Assurance",
            lifecycle_state=CaseLifecycleState.POTENTIAL_EXCEPTION.value,
            classification="POTENTIAL_EXCEPTION",
            priority=priority,
            claim_amount=claim_amt,
            agreed_recovery=Decimal("0.0000"),
            owner_id=actor.id,
            owner_name=(owner_name or actor.full_name).strip(),
            target_resolution_date=resolution_dt,
            clause_citations=citations,
            next_action=(
                f"Review temporal contract authority ({run.contract_version_id or 'base'}) "
                f"and verify {check.rule_code} variance ({claim_amt} {run.currency})."
            ),
        )
        db.add(ac)
        db.flush()

        if _post_case_hook is not None:
            _post_case_hook()

        # Primary evidence item capturing exact contract expectation vs observed invoice & provenance
        source_ref = f"{run.run_code}:{check.rule_code}"
        prov_material = (
            f"{org_id}:{ac.id}:{run.id}:{check.id}:{run.contract_version_id}:"
            f"{run.evidence_fingerprint}:{expectation}:{observed}"
        )
        prov_hash = hashlib.sha256(prov_material.encode("utf-8")).hexdigest()

        primary_ev = EvidenceItem(
            organization_id=org_id,
            case_id=ac.id,
            field_label=f"{check.rule_code} — Contractual Expectation vs Observed Value",
            contract_expectation=expectation,
            observed_value=observed,
            source_system="SCC Financial Assurance Engine",
            source_ref=source_ref[:120],
            provenance_hash=prov_hash,
            verified_by_human=False,
        )
        db.add(primary_ev)
        db.flush()

        # Link any existing canonical correlation_links for this PO or Contract to the new case
        corr_filters = []
        if run.purchase_order_id is not None:
            corr_filters.append(CorrelationLink.anchor_po_id == run.purchase_order_id)
        if run.contract_id is not None:
            corr_filters.append(CorrelationLink.anchor_contract_id == run.contract_id)
        linked_corr = 0
        if corr_filters:
            links = list(
                db.execute(
                    select(CorrelationLink).where(
                        CorrelationLink.organization_id == org_id,
                        CorrelationLink.assurance_case_id.is_(None),
                        or_(*corr_filters),
                    )
                )
                .scalars()
                .all()
            )
            for link in links:
                link.assurance_case_id = ac.id
                linked_corr += 1
            if linked_corr:
                db.flush()

        write_audit_log(
            db,
            organization_id=org_id,
            actor=actor,
            module="Assurance Cases",
            action="ASSURANCE_CHECK_ESCALATED_TO_CASE",
            entity_type="AssuranceCase",
            entity_ref=ac.case_number,
            details=(
                f"Escalated check {check.rule_code} from evaluation {run.run_code} "
                f"to case {ac.case_number} (claim={claim_amt} {run.currency}, "
                f"contract_version_id={run.contract_version_id}, tx_date={tx_date or 'N/A'})."
            ),
            after_state={
                "caseId": str(ac.id),
                "caseNumber": ac.case_number,
                "evaluationId": str(run.id),
                "checkId": str(check.id),
                "ruleCode": check.rule_code,
                "contractVersionId": str(run.contract_version_id) if run.contract_version_id else None,
                "claimAmount": str(claim_amt),
                "currency": run.currency,
                "transactionDate": tx_date,
                "evidenceItemId": str(primary_ev.id),
                "linkedCorrelationCount": linked_corr,
            },
        )
        db.flush()

    if auto_commit:
        db.commit()

    payload = _serialize_escalated_case(
        ac,
        supplier=supplier,
        contract=contract,
        run=run,
        check=check,
        evidence_count=1,
        linked_correlation_count=linked_corr,
        created=True,
        transaction_date=tx_date,
    )
    return CaseEscalationResult(
        case_id=ac.id,
        case_number=ac.case_number,
        created=True,
        evaluation_id=run.id,
        check_id=check.id,
        contract_version_id=run.contract_version_id,
        claim_amount=claim_amt,
        currency=run.currency,
        evidence_count=1,
        linked_correlation_count=linked_corr,
        payload=payload,
    )
