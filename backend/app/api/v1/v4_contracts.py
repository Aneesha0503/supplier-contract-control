"""FastAPI Router for SCC V4 Wave 3 — Multi-Party Contracts, Unified Lines (X03),
Effective-Dated Pricing (C01/L-04), Typed Amendment Changes (D05), Signatories (A03) & Document Versions (X12).

Mounted at `/api/v1/v4/contracts`. Backed 100% by PostgreSQL with tenant RLS (`app.current_tenant_id`).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import get_db, set_rls_org_context
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.models.v4_canonical_schemas import (
    CanonicalContract,
    CanonicalContractAmendment,
    CanonicalContractVersion,
)
from app.models.v4_contracts_docs import (
    V4AmendmentChangeORM,
    V4AmendmentSignatoryORM,
    V4ContractLineORM,
    V4ContractPartyORM,
    V4ContractPricingTermORM,
    V4DocumentVersionORM,
)

router = APIRouter(
    prefix="/v4/contracts",
    tags=["V4 Multi-Party Contracts, Unified Lines & Document Versions"],
)


class CreateContractPartyRequest(BaseModel):
    party_role: str = Field(..., pattern="^(BUYER|SUPPLIER|GUARANTOR|CONSORTIUM_LEAD|SUBCONTRACTOR|DISTRIBUTOR|AGENT)$")
    supplier_legal_entity_id: Optional[UUID] = None
    corporate_org_id: Optional[UUID] = None
    is_primary: bool = False
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None


class CreateContractLineRequest(BaseModel):
    line_number: int = Field(..., ge=1)
    line_type: str = Field(default="GOODS", pattern="^(GOODS|RECURRING_SERVICE|MILESTONE_SERVICE|SUBSCRIPTION|CAPACITY|HYBRID_BUNDLE)$")
    item_code: str = Field(..., min_length=1, max_length=80)
    description: str = Field(..., min_length=2)
    uom_code: str = Field(default="EA", max_length=16)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    contracted_quantity: Optional[Decimal] = None
    unit_price: Decimal = Field(..., ge=0)
    line_cap_amount: Optional[Decimal] = None


class CreatePricingTermRequest(BaseModel):
    contract_version_id: Optional[UUID] = None
    pricing_model: str = Field(default="FIXED_UNIT", max_length=32)
    unit_price: Decimal = Field(..., ge=0)
    currency_code: str = Field(default="USD", min_length=3, max_length=3)
    valid_from: date
    valid_to: Optional[date] = None


class CreateAmendmentChangeRequest(BaseModel):
    contract_line_id: Optional[UUID] = None
    change_type: str = Field(..., pattern="^(PRICE_CHANGE|SCOPE_CHANGE|TERM_EXTENSION|SLA_CHANGE|PARTY_CHANGE|TERMINATION|OTHER)$")
    field_path: str = Field(..., min_length=1, max_length=160)
    previous_value_json: Optional[dict] = None
    new_value_json: dict = Field(default_factory=dict)
    effective_date: date


class CreateAmendmentSignatoryRequest(BaseModel):
    signatory_name: str = Field(..., min_length=2, max_length=200)
    signatory_title: str = Field(..., min_length=2, max_length=160)
    party_side: str = Field(..., pattern="^(BUYER|SUPPLIER|THIRD_PARTY)$")
    authority_verified: bool = False
    doa_limit_amount: Optional[Decimal] = None


@router.get("/{contract_id}/v4-overview")
def api_get_v4_contract_overview(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    parties = db.scalars(
        select(V4ContractPartyORM).where(
            V4ContractPartyORM.organization_id == current_user.organization_id,
            V4ContractPartyORM.contract_id == contract_id,
        )
    ).all()
    lines = db.scalars(
        select(V4ContractLineORM)
        .where(
            V4ContractLineORM.organization_id == current_user.organization_id,
            V4ContractLineORM.contract_id == contract_id,
        )
        .order_by(V4ContractLineORM.line_number)
    ).all()
    canon_contract = db.scalar(select(CanonicalContract).where(CanonicalContract.id == contract_id))
    canon_versions = db.scalars(
        select(CanonicalContractVersion)
        .where(CanonicalContractVersion.contract_id == contract_id)
        .order_by(CanonicalContractVersion.version_no)
    ).all()
    canon_amendments = db.scalars(
        select(CanonicalContractAmendment)
        .where(CanonicalContractAmendment.contract_id == contract_id)
        .order_by(CanonicalContractAmendment.proposed_effective_date)
    ).all()
    return make_response(
        {
            "contractId": str(contract_id),
            "canonicalContract": (
                {
                    "id": str(canon_contract.id),
                    "contractNumber": canon_contract.contract_number,
                    "title": canon_contract.title,
                    "contractFamily": canon_contract.contract_family,
                    "currency": canon_contract.currency,
                    "status": canon_contract.status,
                }
                if canon_contract
                else None
            ),
            "canonicalVersions": [
                {
                    "id": str(cv.id),
                    "versionNo": cv.version_no,
                    "signatureStatus": cv.signature_status,
                    "validFrom": cv.valid_from.isoformat(),
                    "validTo": cv.valid_to.isoformat() if cv.valid_to else None,
                }
                for cv in canon_versions
            ],
            "canonicalAmendments": [
                {
                    "id": str(ca.id),
                    "amendmentNumber": ca.amendment_number,
                    "amendmentType": ca.amendment_type,
                    "status": ca.status,
                    "proposedEffectiveDate": ca.proposed_effective_date.isoformat(),
                }
                for ca in canon_amendments
            ],
            "parties": [
                {
                    "id": str(p.id),
                    "partyRole": p.party_role,
                    "supplierLegalEntityId": str(p.supplier_legal_entity_id) if p.supplier_legal_entity_id else None,
                    "corporateOrgId": str(p.corporate_org_id) if p.corporate_org_id else None,
                    "isPrimary": p.is_primary,
                }
                for p in parties
            ],
            "lines": [
                {
                    "id": str(l.id),
                    "lineNumber": l.line_number,
                    "lineType": l.line_type,
                    "itemCode": l.item_code,
                    "description": l.description,
                    "uomCode": l.uom_code,
                    "currencyCode": l.currency_code,
                    "contractedQuantity": str(l.contracted_quantity) if l.contracted_quantity is not None else None,
                    "unitPrice": str(l.unit_price),
                    "status": l.status,
                }
                for l in lines
            ],
        }
    )


@router.post("/{contract_id}/parties", status_code=201)
def api_add_v4_contract_party(
    contract_id: UUID,
    payload: CreateContractPartyRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    if (payload.supplier_legal_entity_id is not None) == (payload.corporate_org_id is not None):
        raise ApiException(
            status_code=422,
            code="EXCLUSIVE_PARTY_ARC_VIOLATION",
            message="Provide exactly one of supplier_legal_entity_id or corporate_org_id (V4 Rule 12).",
        )
    row = V4ContractPartyORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        contract_id=contract_id,
        party_role=payload.party_role,
        supplier_legal_entity_id=payload.supplier_legal_entity_id,
        corporate_org_id=payload.corporate_org_id,
        is_primary=payload.is_primary,
        effective_from=payload.effective_from or date.today(),
        effective_to=payload.effective_to,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_CONTRACTS",
        action="V4_CONTRACT_PARTY_ADDED",
        entity_type="v4_contract_parties",
        entity_ref=str(row.id),
        details=f"Added {row.party_role} party to contract {contract_id}",
        after_state={"id": str(row.id), "contract_id": str(contract_id), "party_role": row.party_role},
    )
    db.commit()
    return make_response({"id": str(row.id), "partyRole": row.party_role})


@router.post("/{contract_id}/lines", status_code=201)
def api_add_v4_contract_line(
    contract_id: UUID,
    payload: CreateContractLineRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4ContractLineORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        contract_id=contract_id,
        line_number=payload.line_number,
        line_type=payload.line_type,
        item_code=payload.item_code,
        description=payload.description,
        uom_code=payload.uom_code.upper(),
        currency_code=payload.currency_code.upper(),
        contracted_quantity=payload.contracted_quantity,
        unit_price=payload.unit_price,
        line_cap_amount=payload.line_cap_amount,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_CONTRACTS",
        action="V4_CONTRACT_LINE_ADDED",
        entity_type="v4_contract_lines",
        entity_ref=f"{contract_id}:{row.line_number}",
        details=f"Added V4 contract line #{row.line_number} ({row.item_code}, unit_price={row.unit_price})",
        after_state={"id": str(row.id), "line_number": row.line_number, "unit_price": str(row.unit_price)},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "lineNumber": row.line_number,
            "lineType": row.line_type,
            "itemCode": row.item_code,
            "unitPrice": str(row.unit_price),
        }
    )


@router.post("/lines/{line_id}/pricing-terms", status_code=201)
def api_add_v4_pricing_term(
    line_id: UUID,
    payload: CreatePricingTermRequest,
    current_user: CurrentUser = Depends(require_permission("contract:create")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4ContractPricingTermORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        contract_line_id=line_id,
        contract_version_id=payload.contract_version_id,
        pricing_model=payload.pricing_model,
        unit_price=payload.unit_price,
        currency_code=payload.currency_code.upper(),
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_CONTRACTS",
        action="V4_PRICING_TERM_ADDED",
        entity_type="v4_contract_pricing_terms",
        entity_ref=str(row.id),
        details=f"Added pricing term on line {line_id}: {row.unit_price} {row.currency_code} [{row.valid_from}, {row.valid_to})",
        after_state={"id": str(row.id), "unit_price": str(row.unit_price), "valid_from": row.valid_from.isoformat()},
    )
    db.commit()
    return make_response(
        {
            "id": str(row.id),
            "unitPrice": str(row.unit_price),
            "validFrom": row.valid_from.isoformat(),
            "validTo": row.valid_to.isoformat() if row.valid_to else None,
        }
    )


@router.get("/lines/{line_id}/resolve-price")
def api_resolve_v4_line_price(
    line_id: UUID,
    as_of: date = Query(...),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deterministic half-open [valid_from, valid_to) point-in-time price resolution (C01 / X05 / L-04)."""
    set_rls_org_context(db, current_user.organization_id)
    term = db.scalar(
        select(V4ContractPricingTermORM)
        .where(
            V4ContractPricingTermORM.organization_id == current_user.organization_id,
            V4ContractPricingTermORM.contract_line_id == line_id,
            V4ContractPricingTermORM.valid_from <= as_of,
            or_(V4ContractPricingTermORM.valid_to.is_(None), V4ContractPricingTermORM.valid_to > as_of),
        )
        .order_by(V4ContractPricingTermORM.valid_from.desc())
    )
    if term is None:
        raise ApiException(status_code=404, code="NO_EFFECTIVE_PRICE", message=f"No effective pricing term on {as_of.isoformat()}.")
    return make_response(
        {
            "pricingTermId": str(term.id),
            "contractLineId": str(line_id),
            "asOf": as_of.isoformat(),
            "unitPrice": str(term.unit_price),
            "currencyCode": term.currency_code,
            "validFrom": term.valid_from.isoformat(),
            "validTo": term.valid_to.isoformat() if term.valid_to else None,
        }
    )


@router.post("/amendments/{amendment_id}/changes", status_code=201)
def api_add_v4_amendment_change(
    amendment_id: UUID,
    payload: CreateAmendmentChangeRequest,
    current_user: CurrentUser = Depends(require_permission("contract:amend")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4AmendmentChangeORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        amendment_id=amendment_id,
        contract_line_id=payload.contract_line_id,
        change_type=payload.change_type,
        field_path=payload.field_path,
        previous_value_json=payload.previous_value_json,
        new_value_json=payload.new_value_json,
        effective_date=payload.effective_date,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_CONTRACTS",
        action="V4_AMENDMENT_CHANGE_ADDED",
        entity_type="v4_amendment_changes",
        entity_ref=str(row.id),
        details=f"Recorded amendment change {row.change_type} on {row.field_path} (amendment={amendment_id})",
        after_state={"id": str(row.id), "change_type": row.change_type, "field_path": row.field_path},
    )
    db.commit()
    return make_response({"id": str(row.id), "changeType": row.change_type, "fieldPath": row.field_path})


@router.post("/amendments/{amendment_id}/signatories", status_code=201)
def api_add_v4_amendment_signatory(
    amendment_id: UUID,
    payload: CreateAmendmentSignatoryRequest,
    current_user: CurrentUser = Depends(require_permission("contract:amend")),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    row = V4AmendmentSignatoryORM(
        id=uuid4(),
        organization_id=current_user.organization_id,
        amendment_id=amendment_id,
        signatory_name=payload.signatory_name,
        signatory_title=payload.signatory_title,
        party_side=payload.party_side,
        authority_verified=payload.authority_verified,
        doa_limit_amount=payload.doa_limit_amount,
    )
    db.add(row)
    write_audit_log(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        module="V4_CONTRACTS",
        action="V4_AMENDMENT_SIGNATORY_ADDED",
        entity_type="v4_amendment_signatories",
        entity_ref=str(row.id),
        details=f"Recorded signatory {row.signatory_name} ({row.party_side}, verified={row.authority_verified})",
        after_state={"id": str(row.id), "signatory_name": row.signatory_name, "authority_verified": row.authority_verified},
    )
    db.commit()
    return make_response(
        {"id": str(row.id), "signatoryName": row.signatory_name, "authorityVerified": row.authority_verified}
    )


@router.get("/documents/{document_id}/versions")
def api_list_v4_document_versions(
    document_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    set_rls_org_context(db, current_user.organization_id)
    rows = db.scalars(
        select(V4DocumentVersionORM)
        .where(
            V4DocumentVersionORM.organization_id == current_user.organization_id,
            V4DocumentVersionORM.document_id == document_id,
        )
        .order_by(V4DocumentVersionORM.version_number.desc())
    ).all()
    return make_response(
        [
            {
                "id": str(r.id),
                "documentId": str(r.document_id),
                "versionNumber": r.version_number,
                "storageUri": r.storage_uri,
                "sha256Checksum": r.sha256_checksum,
                "mimeType": r.mime_type,
                "byteSize": r.byte_size,
                "isCurrent": r.is_current,
            }
            for r in rows
        ]
    )
