"""Thin FastAPI Router for Contract Versions, Amendments & Lifecycle Operations.

All domain invariants, SoD checks, and PostgreSQL 0008 SECURITY DEFINER
lifecycle invocations live in `app.modules.contracts.*`.
Preserves existing `/api/v1/contracts*` endpoints untouched.
"""
from __future__ import annotations

from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import make_response
from app.core.security import CurrentUser, get_current_user, require_permission
from app.modules.contracts.schemas import (
    AttachExecutedDocumentRequest,
    CreateAmendmentRequest,
    CreateCorrectionVersionRequest,
    ExecuteAmendmentRequest,
    SupersedeVersionRequest,
    TerminateVersionRequest,
    TransitionAmendmentRequest,
)
from app.modules.contracts.versioning_service import (
    activate_scheduled_contract_version,
    attach_executed_document_to_version,
    create_contract_amendment,
    create_correction_version,
    execute_contract_amendment,
    get_contract_amendment,
    get_contract_version,
    get_current_contract_version,
    list_contract_amendments,
    list_contract_versions,
    resolve_effective_version_for_date,
    supersede_contract_version,
    terminate_contract_version,
    transition_contract_amendment,
)

router = APIRouter(prefix="/contracts/{contract_id}", tags=["Contract Versioning & Amendments"])


# ── Contract Versions (Static segments before /{version_id}) ─────────────────


@router.get("/versions/current")
def api_get_current_contract_version(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        get_current_contract_version(
            db, organization_id=current_user.organization_id, contract_id=contract_id
        )
    )


@router.get("/versions/resolve")
def api_resolve_effective_contract_version(
    contract_id: UUID,
    reference_date: date = Query(..., alias="referenceDate"),
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        resolve_effective_version_for_date(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            reference_date=reference_date,
        )
    )


@router.post("/versions/correction", status_code=201)
def api_create_correction_version(
    contract_id: UUID,
    payload: CreateCorrectionVersionRequest,
    current_user: CurrentUser = Depends(require_permission("contract:verify_version")),
    db: Session = Depends(get_db),
):
    return make_response(
        create_correction_version(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            payload=payload,
            actor=current_user,
        )
    )


@router.get("/versions")
def api_list_contract_versions(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        list_contract_versions(
            db, organization_id=current_user.organization_id, contract_id=contract_id
        )
    )


@router.get("/versions/{version_id}")
def api_get_contract_version(
    contract_id: UUID,
    version_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        get_contract_version(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            version_id=version_id,
        )
    )


@router.post("/versions/{version_id}/attach-document")
def api_attach_executed_document(
    contract_id: UUID,
    version_id: UUID,
    payload: AttachExecutedDocumentRequest,
    current_user: CurrentUser = Depends(require_permission("contract:verify_version")),
    db: Session = Depends(get_db),
):
    return make_response(
        attach_executed_document_to_version(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            version_id=version_id,
            payload=payload,
            actor=current_user,
        )
    )


@router.post("/versions/{version_id}/supersede")
def api_supersede_contract_version(
    contract_id: UUID,
    version_id: UUID,
    payload: SupersedeVersionRequest,
    current_user: CurrentUser = Depends(require_permission("contract:verify_version")),
    db: Session = Depends(get_db),
):
    return make_response(
        supersede_contract_version(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            version_id=version_id,
            payload=payload,
            actor=current_user,
        )
    )


@router.post("/versions/{version_id}/activate")
def api_activate_scheduled_version(
    contract_id: UUID,
    version_id: UUID,
    current_user: CurrentUser = Depends(require_permission("contract:verify_version")),
    db: Session = Depends(get_db),
):
    return make_response(
        activate_scheduled_contract_version(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            version_id=version_id,
            actor=current_user,
        )
    )


@router.post("/versions/{version_id}/terminate")
def api_terminate_contract_version(
    contract_id: UUID,
    version_id: UUID,
    payload: TerminateVersionRequest = TerminateVersionRequest(),
    current_user: CurrentUser = Depends(require_permission("contract:verify_version")),
    db: Session = Depends(get_db),
):
    return make_response(
        terminate_contract_version(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            version_id=version_id,
            payload=payload,
            actor=current_user,
        )
    )


# ── Contract Amendments ──────────────────────────────────────────────────────


@router.get("/amendments")
def api_list_contract_amendments(
    contract_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        list_contract_amendments(
            db, organization_id=current_user.organization_id, contract_id=contract_id
        )
    )


@router.post("/amendments", status_code=201)
def api_create_contract_amendment(
    contract_id: UUID,
    payload: CreateAmendmentRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: CurrentUser = Depends(require_permission("contract:amend")),
    db: Session = Depends(get_db),
):
    return create_contract_amendment(
        db,
        organization_id=current_user.organization_id,
        contract_id=contract_id,
        payload=payload,
        actor=current_user,
        idempotency_key=idempotency_key,
    )


@router.get("/amendments/{amendment_id}")
def api_get_contract_amendment(
    contract_id: UUID,
    amendment_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        get_contract_amendment(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            amendment_id=amendment_id,
        )
    )


@router.post("/amendments/{amendment_id}/transition")
def api_transition_contract_amendment(
    contract_id: UUID,
    amendment_id: UUID,
    payload: TransitionAmendmentRequest,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return make_response(
        transition_contract_amendment(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            amendment_id=amendment_id,
            payload=payload,
            actor=current_user,
        )
    )


@router.post("/amendments/{amendment_id}/execute")
def api_execute_contract_amendment(
    contract_id: UUID,
    amendment_id: UUID,
    payload: ExecuteAmendmentRequest,
    current_user: CurrentUser = Depends(require_permission("contract:verify_version")),
    db: Session = Depends(get_db),
):
    return make_response(
        execute_contract_amendment(
            db,
            organization_id=current_user.organization_id,
            contract_id=contract_id,
            amendment_id=amendment_id,
            payload=payload,
            actor=current_user,
        )
    )
