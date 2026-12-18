from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import (
    lookup_idempotent_response,
    store_idempotent_response,
    write_audit_log,
)
from app.core.database import get_db
from app.core.money import compute_price_variance, quantize_ledger, to_decimal
from app.core.schemas import ApiException, ApiModel, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.entities import (
    AssuranceCase,
    Contract,
    ContractVersion,
    Document,
    Obligation,
    RecoveryClaim,
    Supplier,
)
from app.modules.cases.fsm import lifecycle_to_ui_status

router = APIRouter(tags=["Contracts & Obligations"])


class CreateContractRequest(ApiModel):
    contract_number: str = Field(min_length=3, max_length=100)
    title: str = Field(min_length=3, max_length=255)
    supplier_id: UUID
    contract_type: str = Field(min_length=2, max_length=100)
    total_contract_value_usd: Decimal = Field(gt=Decimal("0"))
    effective_date: date
    expiration_date: date
    renewal_notice_days: int = Field(ge=0, le=365, default=60)
    auto_renew: bool = False
    payment_terms: str = Field(default="Net 45")
    covered_plants: list[str] = Field(default_factory=list)
    contract_owner: str = Field(min_length=2, max_length=200)
    legal_reviewer: str = Field(min_length=2, max_length=200)
    summary: str = ""


class VerifyObligationRequest(ApiModel):
    verification_note: str = ""


def _activation_label(state: str) -> str:
    if state == "VERIFIED_ACTIVE":
        return "Verified Active"
    return "AI Draft — Pending Verification"


def serialize_obligation(obl: Obligation) -> dict:
    return {
        "id": str(obl.id),
        "clauseRef": obl.clause_ref,
        "title": obl.title,
        "category": obl.category,
        "threshold": obl.threshold,
        "actualPerformance": obl.actual_performance,
        "verificationFrequency": obl.verification_frequency,
        "status": obl.compliance_status,
        "financialPenaltyRule": obl.financial_penalty_rule,
        "estimatedExposureUsd": float(obl.estimated_exposure),
        "lastVerifiedAt": (obl.verified_at or obl.created_at).date().isoformat(),
        "activationState": _activation_label(obl.activation_state),
        "activationCode": obl.activation_state,
        "verifiedBy": obl.verified_by_name,
    }


def serialize_contract(db: Session, contract: Contract, supplier: Supplier) -> dict:
    obligations = db.execute(
        select(Obligation)
        .where(
            Obligation.organization_id == contract.organization_id,
            Obligation.contract_id == contract.id,
        )
        .order_by(Obligation.clause_ref)
    ).scalars().all()

    open_cases = db.execute(
        select(AssuranceCase).where(
            AssuranceCase.organization_id == contract.organization_id,
            AssuranceCase.contract_id == contract.id,
            AssuranceCase.lifecycle_state.notin_(["CLOSED", "DISMISSED"]),
        )
    ).scalars().all()

    identified_exposure = sum((c.claim_amount for c in open_cases), Decimal("0.00"))
    recovered = sum((c.agreed_recovery for c in open_cases), Decimal("0.00"))

    return {
        "id": str(contract.id),
        "contractNumber": contract.contract_number,
        "title": contract.title,
        "supplierId": str(contract.supplier_id),
        "supplierName": supplier.legal_name,
        "supplierCode": supplier.code,
        "contractType": contract.contract_type,
        "status": contract.status,
        "currency": contract.currency,
        "totalContractValueUsd": float(contract.total_contract_value),
        "ytdInvoicedSpendUsd": float(contract.ytd_invoiced_spend),
        "effectiveDate": contract.effective_date.isoformat(),
        "expirationDate": contract.expiration_date.isoformat() if contract.expiration_date else None,
        "renewalNoticeDays": contract.renewal_notice_days,
        "autoRenew": contract.auto_renew,
        "paymentTerms": contract.payment_terms,
        "coveredPlants": contract.covered_plants,
        "contractOwner": contract.contract_owner,
        "legalReviewer": contract.legal_reviewer,
        "complianceScorePct": float(contract.compliance_score_pct),
        "openExceptionCount": len(open_cases),
        "identifiedExposureUsd": float(identified_exposure),
        "recoveredToDateUsd": float(recovered),
        "obligations": [serialize_obligation(o) for o in obligations],
        "priceSchedule": contract.price_schedule,
        "slaTerms": contract.sla_terms,
        "summary": contract.summary,
    }


@router.get("/contracts")
def list_contracts(
    search: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    contract_type: Optional[str] = Query(default=None),
    supplier_id: Optional[UUID] = Query(default=None),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Contract, Supplier)
        .join(Supplier, Contract.supplier_id == Supplier.id)
        .where(Contract.organization_id == current_user.organization_id)
        .order_by(Contract.contract_number)
    )
    if status and status != "ALL":
        stmt = stmt.where(Contract.status == status)
    if contract_type and contract_type != "ALL":
        stmt = stmt.where(Contract.contract_type == contract_type)
    if supplier_id:
        stmt = stmt.where(Contract.supplier_id == supplier_id)

    rows = db.execute(stmt).all()
    if search:
        needle = search.strip().lower()
        rows = [
            (c, s)
            for c, s in rows
            if needle
            in f"{c.contract_number} {c.title} {s.legal_name} {c.contract_owner}".lower()
        ]

    return make_response([serialize_contract(db, c, s) for c, s in rows])


@router.post("/contracts", status_code=201)
def create_contract(
    payload: CreateContractRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    if payload.expiration_date <= payload.effective_date:
        raise ApiException(
            status_code=422,
            code="INVALID_CONTRACT_DATES",
            message="Contract expirationDate must be after effectiveDate.",
        )

    payload_dict = payload.model_dump(mode="json")
    cached = lookup_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/contracts",
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    supplier = db.execute(
        select(Supplier).where(
            Supplier.id == payload.supplier_id,
            Supplier.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if supplier is None:
        raise ApiException(
            status_code=404,
            code="SUPPLIER_NOT_FOUND",
            message="Selected supplier does not exist in your organization.",
        )

    existing = db.execute(
        select(Contract).where(
            Contract.organization_id == current_user.organization_id,
            Contract.contract_number == payload.contract_number.strip().upper(),
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ApiException(
            status_code=409,
            code="CONTRACT_NUMBER_EXISTS",
            message=f"Contract number '{payload.contract_number}' already exists.",
        )

    contract = Contract(
        organization_id=current_user.organization_id,
        supplier_id=supplier.id,
        contract_number=payload.contract_number.strip().upper(),
        title=payload.title.strip(),
        contract_type=payload.contract_type,
        status="Active",
        currency="USD",
        total_contract_value=payload.total_contract_value_usd,
        ytd_invoiced_spend=Decimal("0.0000"),
        effective_date=payload.effective_date,
        expiration_date=payload.expiration_date,
        renewal_notice_days=payload.renewal_notice_days,
        auto_renew=payload.auto_renew,
        payment_terms=payload.payment_terms,
        covered_plants=payload.covered_plants,
        contract_owner=payload.contract_owner.strip(),
        legal_reviewer=payload.legal_reviewer.strip(),
        summary=payload.summary,
    )
    db.add(contract)
    db.flush()

    v1 = ContractVersion(
        organization_id=current_user.organization_id,
        contract_id=contract.id,
        version_number="v1.0",
        amendment_code="BASE",
        title="Executed Base Agreement",
        status="Executed Active",
        effective_from=contract.effective_date,
        effective_to=contract.expiration_date,
        commercial_delta=Decimal("0.0000"),
        clause_summary="Initial baseline version registered in Milestone 1.",
    )
    db.add(v1)
    db.flush()

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Contracts",
        action="CONTRACT_REGISTERED",
        entity_type="Contract",
        entity_ref=contract.contract_number,
        plant=contract.covered_plants[0] if contract.covered_plants else "Global",
        details=f"Registered contract {contract.contract_number} for {supplier.legal_name} (${contract.total_contract_value}).",
        after_state={"id": str(contract.id), "contractNumber": contract.contract_number},
    )

    response = make_response(serialize_contract(db, contract, supplier))
    store_idempotent_response(
        db,
        organization_id=current_user.organization_id,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/contracts",
        request_payload=payload_dict,
        status_code=201,
        response_body=response,
    )
    db.commit()
    return response


@router.get("/contracts/{contract_id}")
def get_contract_detail(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.execute(
        select(Contract, Supplier)
        .join(Supplier, Contract.supplier_id == Supplier.id)
        .where(
            Contract.id == contract_id,
            Contract.organization_id == current_user.organization_id,
        )
    ).one_or_none()
    if row is None:
        raise ApiException(
            status_code=404,
            code="CONTRACT_NOT_FOUND",
            message=f"Contract '{contract_id}' was not found.",
        )

    contract, supplier = row
    utilization_pct = (
        (contract.ytd_invoiced_spend / contract.total_contract_value * Decimal("100")).quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )
        if contract.total_contract_value > Decimal("0")
        else Decimal("0.0")
    )
    days_until_exp = (contract.expiration_date - date.today()).days if contract.expiration_date else None

    enriched_price_schedule = []
    for item in contract.price_schedule:
        contracted = to_decimal(item.get("contractedUnitPriceUsd", 0), field_name="contractedUnitPriceUsd")
        invoiced = to_decimal(item.get("latestInvoicedUnitPriceUsd", 0), field_name="latestInvoicedUnitPriceUsd")
        qty = to_decimal(item.get("ytdReceivedQty", 0), field_name="ytdReceivedQty")
        max_var = to_decimal(item.get("maxAllowedVariancePct", 0), field_name="maxAllowedVariancePct")
        unit_delta, variance_pct, impact = compute_price_variance(
            contracted_unit_price=contracted,
            invoiced_unit_price=invoiced,
            quantity=qty,
        )
        enriched_price_schedule.append(
            {
                **item,
                "unitDeltaUsd": float(unit_delta),
                "variancePct": float(variance_pct),
                "exceedsTolerance": variance_pct > max_var,
                "estimatedImpactUsd": float(impact),
            }
        )

    versions = db.execute(
        select(ContractVersion)
        .where(
            ContractVersion.organization_id == current_user.organization_id,
            ContractVersion.contract_id == contract.id,
        )
        .order_by(ContractVersion.sequence_number.desc(), ContractVersion.effective_from.desc())
    ).scalars().all()

    docs = db.execute(
        select(Document)
        .where(
            Document.organization_id == current_user.organization_id,
            Document.contract_id == contract.id,
        )
        .order_by(Document.uploaded_at.desc())
    ).scalars().all()

    cases = db.execute(
        select(AssuranceCase)
        .where(
            AssuranceCase.organization_id == current_user.organization_id,
            AssuranceCase.contract_id == contract.id,
        )
        .order_by(AssuranceCase.opened_at.desc())
    ).scalars().all()

    return make_response(
        {
            "contract": serialize_contract(db, contract, supplier),
            "utilizationPct": float(utilization_pct),
            "daysUntilExpiration": days_until_exp,
            "enrichedPriceSchedule": enriched_price_schedule,
            "amendments": [
                {
                    "id": str(v.id),
                    "contractId": str(v.contract_id),
                    "version": v.version_number,
                    "amendmentCode": v.amendment_code,
                    "title": v.title,
                    "effectiveDate": v.effective_from.isoformat(),
                    "commercialDeltaUsd": float(v.commercial_delta),
                    "status": v.status,
                    "summary": v.clause_summary,
                }
                for v in versions
            ],
            "exceptions": [],
            "goodsReceipts": [],
            "workOrders": [],
            "assuranceCases": [
                {
                    "id": str(ac.id),
                    "caseNumber": ac.case_number,
                    "title": ac.title,
                    "supplierId": str(ac.supplier_id),
                    "supplierName": supplier.legal_name,
                    "contractId": str(ac.contract_id),
                    "contractNumber": contract.contract_number,
                    "domain": ac.business_module,
                    "severity": ac.priority,
                    "status": lifecycle_to_ui_status(ac.lifecycle_state),
                    "lifecycleState": ac.lifecycle_state,
                    "classification": ac.classification,
                    "claimAmountUsd": float(ac.claim_amount),
                    "agreedRecoveryUsd": float(ac.agreed_recovery),
                    "openedDate": ac.opened_at.date().isoformat(),
                    "targetResolutionDate": ac.target_resolution_date.isoformat(),
                    "owner": ac.owner_name,
                    "linkedExceptionIds": [],
                    "evidenceCount": len(ac.evidence_items),
                    "clauseCitations": ac.clause_citations,
                    "nextAction": ac.next_action,
                }
                for ac in cases
            ],
            "documents": [
                {
                    "id": str(d.id),
                    "documentCode": d.document_code,
                    "fileName": d.file_name,
                    "category": d.category,
                    "supplierId": str(d.supplier_id),
                    "supplierName": supplier.legal_name,
                    "contractId": str(d.contract_id) if d.contract_id else None,
                    "contractNumber": contract.contract_number,
                    "plant": d.plant,
                    "uploadedBy": d.uploaded_by,
                    "uploadedAt": d.uploaded_at.isoformat(),
                    "fileSizeKb": d.file_size_kb,
                    "version": d.version,
                    "verificationState": d.verification_state,
                    "extractedClausesCount": d.extracted_clauses_count,
                }
                for d in docs
            ],
        }
    )


@router.post("/contracts/{contract_id}/obligations/{obligation_id}/verify")
def verify_and_activate_obligation(
    contract_id: UUID,
    obligation_id: UUID,
    payload: VerifyObligationRequest = VerifyObligationRequest(),
    current_user: CurrentUser = Depends(require_permission("obligation:verify_activate")),
    db: Session = Depends(get_db),
):
    """Human Obligation Verification Gate: AI-extracted draft obligations require authorized human activation."""
    obl = db.execute(
        select(Obligation).where(
            Obligation.id == obligation_id,
            Obligation.contract_id == contract_id,
            Obligation.organization_id == current_user.organization_id,
        )
    ).scalar_one_or_none()
    if obl is None:
        raise ApiException(
            status_code=404,
            code="OBLIGATION_NOT_FOUND",
            message="Obligation not found for this contract in your organization.",
        )

    before = {
        "activationState": obl.activation_state,
        "complianceStatus": obl.compliance_status,
    }
    obl.activation_state = "VERIFIED_ACTIVE"
    if obl.compliance_status == "Pending Verification":
        obl.compliance_status = "Compliant"
    obl.verified_by_id = current_user.id
    obl.verified_by_name = current_user.full_name
    obl.verified_at = datetime.now(timezone.utc)

    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="Contracts",
        action="OBLIGATION_VERIFIED_ACTIVATED",
        entity_type="Obligation",
        entity_ref=f"{obl.clause_ref}",
        details=payload.verification_note
        or f"Verified and activated contractual obligation {obl.clause_ref} ({obl.title}).",
        before_state=before,
        after_state={
            "activationState": obl.activation_state,
            "verifiedBy": current_user.full_name,
        },
    )
    db.commit()
    db.refresh(obl)
    return make_response(serialize_obligation(obl))
