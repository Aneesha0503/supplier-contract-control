"""Authoritative Contract Versioning & Lifecycle Service (Task 2D.4.5C Step 2).

All `contract_versions` lifecycle state mutations (`attach-document`, `supersede`,
`activate`, `terminate`) MUST execute through the hardened Migration 0008
PostgreSQL `SECURITY DEFINER` procedures owned by `scc_lifecycle_owner`.
This service never performs direct `UPDATE` or `DELETE` on `contract_versions`.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import (
    lookup_idempotent_response,
    store_idempotent_response,
    write_audit_log,
)
from app.core.database import set_rls_org_context
from app.core.schemas import ApiException, make_response
from app.core.security import CurrentUser
from app.models.entities import Contract, ContractAmendment, ContractVersion, Document
from app.modules.contracts.amendment_fsm import (
    ContractAmendmentState,
    validate_amendment_transition,
)
from app.modules.contracts.schemas import (
    DECIMAL_4_PLACES,
    AttachExecutedDocumentRequest,
    CreateAmendmentRequest,
    CreateCorrectionVersionRequest,
    ExecuteAmendmentRequest,
    SupersedeVersionRequest,
    TerminateVersionRequest,
    TransitionAmendmentRequest,
    parse_decimal_4,
    serialize_contract_amendment,
    serialize_contract_version,
    validate_iso4217,
)


def _extract_pg_diag(exc: DBAPIError) -> tuple[Optional[str], str]:
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    diag = getattr(orig, "diag", None)
    primary = getattr(diag, "message_primary", None) or ""
    return sqlstate, primary


def _map_lifecycle_db_error(sqlstate: Optional[str], primary_msg: str) -> tuple[int, str, str]:
    """Translate PostgreSQL SQLSTATE & primary diagnostic into sanitized HTTP domain errors."""
    msg_low = primary_msg.lower()

    if sqlstate == "42501":
        return (
            403,
            "LIFECYCLE_AUTHORIZATION_DENIED",
            "Database authorization or tenant context boundary denied this contract version operation.",
        )

    if sqlstate == "55000":
        if "before effective_from" in msg_low or "prior to effective_from" in msg_low:
            return (
                409,
                "PREMATURE_ACTIVATION_REJECTED",
                "Scheduled contract version cannot be activated before its effectiveFrom date in the organization timezone.",
            )
        if "cannot be replaced or removed" in msg_low or "already set" in msg_low:
            return (
                409,
                "EXECUTED_DOCUMENT_IMMUTABLE",
                "Executed document is already attached to this contract version and cannot be replaced or removed.",
            )
        if (
            "approved executed contract evidence role" in msg_low
            or "lacks contract, version, or amendment context" in msg_low
            or "belongs to a different" in msg_low
            or "bound to a different" in msg_low
            or "sha-256" in msg_low
            or "sha256" in msg_low
            or "executed_at" in msg_low
            or "without verified executed_document_id" in msg_low
            or "not found in organization" in msg_low
        ):
            return (
                409,
                "INVALID_EXECUTED_DOCUMENT",
                "Executed document failed role, context linkage, SHA-256 parity, or execution timestamp validation.",
            )
        if (
            "closed effective_to" in msg_low
            or "cannot precede effective_from" in msg_low
            or "while leaving version_status" in msg_low
            or "p_effective_to" in msg_low
            or "scheduled cancellation must close" in msg_low
        ):
            return (
                409,
                "INVALID_EFFECTIVE_INTERVAL",
                "Effective interval closure must accompany a valid transition and cannot reopen or alter closed dates.",
            )
        if (
            "overlaps" in msg_low
            or "superseded or terminated before activating" in msg_low
            or "must be closed" in msg_low
        ):
            return (
                409,
                "VERSION_PREDECESSOR_OR_OVERLAP_CONFLICT",
                "Operation conflicts with an active, open, or overlapping contract version interval.",
            )
        return (
            409,
            "INVALID_LIFECYCLE_TRANSITION",
            "Contract version lifecycle invariant or transition rule rejected the operation.",
        )

    if sqlstate == "23505":
        return (
            409,
            "DUPLICATE_VERSION_OR_CODE",
            "A contract version or amendment with that identifier, version number, or sequence already exists.",
        )
    if sqlstate in ("23503", "23514"):
        return (
            409,
            "CONTRACT_VERSION_CONSTRAINT_VIOLATION",
            "Contract version constraint or cross-entity reference check failed.",
        )

    return (
        409,
        "LIFECYCLE_OPERATION_FAILED",
        "Contract version lifecycle operation failed due to database integrity rules.",
    )


def _record_failure_and_raise(
    db: Session,
    *,
    organization_id: UUID,
    actor: CurrentUser,
    action: str,
    entity_type: str,
    entity_ref: str,
    exc: DBAPIError,
) -> None:
    """Roll back failed transaction, record append-only failure audit, and raise sanitized ApiException."""
    sqlstate, primary = _extract_pg_diag(exc)
    status_code, err_code, clean_msg = _map_lifecycle_db_error(sqlstate, primary)
    db.rollback()
    set_rls_org_context(db, organization_id)
    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Contracts",
        action=action,
        entity_type=entity_type,
        entity_ref=entity_ref,
        outcome="Rejected",
        details=clean_msg,
        after_state={"errorCode": err_code, "sqlstate": sqlstate},
    )
    db.commit()
    raise ApiException(status_code=status_code, code=err_code, message=clean_msg) from exc


def _org_business_date(db: Session, organization_id: UUID) -> date:
    """Compute today's calendar date in the organization's authoritative timezone."""
    set_rls_org_context(db, organization_id)
    return db.execute(
        text(
            "SELECT (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(default_timezone, ''), 'America/Chicago'))::date "
            "FROM public.organizations WHERE id = :org"
        ),
        {"org": organization_id},
    ).scalar_one()


def _require_contract(db: Session, organization_id: UUID, contract_id: UUID) -> Contract:
    set_rls_org_context(db, organization_id)
    contract = db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if contract is None:
        raise ApiException(
            status_code=404,
            code="CONTRACT_NOT_FOUND",
            message=f"Contract '{contract_id}' was not found in your organization.",
        )
    return contract


def _require_version(
    db: Session,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
) -> ContractVersion:
    set_rls_org_context(db, organization_id)
    ver = db.execute(
        select(ContractVersion).where(
            ContractVersion.id == version_id,
            ContractVersion.contract_id == contract_id,
            ContractVersion.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if ver is None:
        raise ApiException(
            status_code=404,
            code="CONTRACT_VERSION_NOT_FOUND",
            message=f"Contract version '{version_id}' was not found for contract '{contract_id}'.",
        )
    return ver


def _require_amendment(
    db: Session,
    organization_id: UUID,
    contract_id: UUID,
    amendment_id: UUID,
) -> ContractAmendment:
    set_rls_org_context(db, organization_id)
    amd = db.execute(
        select(ContractAmendment).where(
            ContractAmendment.id == amendment_id,
            ContractAmendment.contract_id == contract_id,
            ContractAmendment.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if amd is None:
        raise ApiException(
            status_code=404,
            code="AMENDMENT_NOT_FOUND",
            message=f"Contract amendment '{amendment_id}' was not found for contract '{contract_id}'.",
        )
    return amd


def _invoke_attach_document(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    document_id: UUID,
    executed_at: datetime,
) -> None:
    set_rls_org_context(db, organization_id)
    db.execute(
        text(
            "SELECT public.scc_attach_contract_version_document("
            ":org_id, :contract_id, :version_id, :doc_id, :exec_at)"
        ),
        {
            "org_id": organization_id,
            "contract_id": contract_id,
            "version_id": version_id,
            "doc_id": document_id,
            "exec_at": executed_at,
        },
    )


def _invoke_supersede_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    effective_to: date,
) -> None:
    set_rls_org_context(db, organization_id)
    db.execute(
        text(
            "SELECT public.scc_supersede_contract_version("
            ":org_id, :contract_id, :version_id, :eff_to)"
        ),
        {
            "org_id": organization_id,
            "contract_id": contract_id,
            "version_id": version_id,
            "eff_to": effective_to,
        },
    )


def _invoke_activate_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
) -> None:
    set_rls_org_context(db, organization_id)
    db.execute(
        text(
            "SELECT public.scc_activate_scheduled_contract_version("
            ":org_id, :contract_id, :version_id)"
        ),
        {
            "org_id": organization_id,
            "contract_id": contract_id,
            "version_id": version_id,
        },
    )


def _invoke_terminate_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    effective_to: Optional[date],
) -> None:
    set_rls_org_context(db, organization_id)
    db.execute(
        text(
            "SELECT public.scc_terminate_contract_version("
            ":org_id, :contract_id, :version_id, :eff_to)"
        ),
        {
            "org_id": organization_id,
            "contract_id": contract_id,
            "version_id": version_id,
            "eff_to": effective_to,
        },
    )


# ── Version Reads & Point-in-Time Resolution ─────────────────────────────────


def get_current_contract_version(
    db: Session, *, organization_id: UUID, contract_id: UUID
) -> dict[str, Any]:
    contract = _require_contract(db, organization_id, contract_id)
    if contract.current_version_id is None:
        raise ApiException(
            status_code=404,
            code="CURRENT_VERSION_NOT_ACTIVE",
            message=f"Contract '{contract.contract_number}' has no active current version.",
        )

    ver = db.execute(
        select(ContractVersion).where(
            ContractVersion.id == contract.current_version_id,
            ContractVersion.organization_id == organization_id,
            ContractVersion.contract_id == contract_id,
            ContractVersion.is_current.is_(True),
            ContractVersion.version_status == "EFFECTIVE",
        )
    ).scalar_one_or_none()
    if ver is None:
        raise ApiException(
            status_code=404,
            code="CURRENT_VERSION_NOT_ACTIVE",
            message=f"Contract '{contract.contract_number}' has no active EFFECTIVE current version.",
        )
    return serialize_contract_version(ver)


def list_contract_versions(
    db: Session, *, organization_id: UUID, contract_id: UUID
) -> list[dict[str, Any]]:
    _require_contract(db, organization_id, contract_id)
    versions = (
        db.execute(
            select(ContractVersion)
            .where(
                ContractVersion.organization_id == organization_id,
                ContractVersion.contract_id == contract_id,
            )
            .order_by(ContractVersion.sequence_number.asc(), ContractVersion.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [serialize_contract_version(v) for v in versions]


def get_contract_version(
    db: Session, *, organization_id: UUID, contract_id: UUID, version_id: UUID
) -> dict[str, Any]:
    _require_contract(db, organization_id, contract_id)
    ver = _require_version(db, organization_id, contract_id, version_id)
    return serialize_contract_version(ver)


def resolve_effective_version_for_date(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    reference_date: date,
) -> dict[str, Any]:
    """Resolve effective contract version over half-open `[effective_from, effective_to)`.

    Never guesses from the mutable contract header and excludes `TERMINATED` rows.
    """
    _require_contract(db, organization_id, contract_id)
    matches = (
        db.execute(
            select(ContractVersion)
            .where(
                ContractVersion.organization_id == organization_id,
                ContractVersion.contract_id == contract_id,
                ContractVersion.version_status.in_(["EFFECTIVE", "SUPERSEDED"]),
                ContractVersion.effective_from <= reference_date,
                or_(
                    ContractVersion.effective_to.is_(None),
                    ContractVersion.effective_to > reference_date,
                ),
            )
            .order_by(ContractVersion.sequence_number.asc(), ContractVersion.id.asc())
        )
        .scalars()
        .all()
    )

    if len(matches) == 1:
        return {
            "contractId": str(contract_id),
            "referenceDate": reference_date.isoformat(),
            "resolutionStatus": "RESOLVED",
            "blocksPayable": False,
            "conditionCode": None,
            "candidateCount": 1,
            "contractVersion": serialize_contract_version(matches[0]),
        }

    if len(matches) > 1:
        return {
            "contractId": str(contract_id),
            "referenceDate": reference_date.isoformat(),
            "resolutionStatus": "AMBIGUOUS_OVERLAP",
            "blocksPayable": True,
            "conditionCode": "COND-AMBIGUOUS-CONTRACT-VERSION",
            "candidateCount": len(matches),
            "contractVersion": None,
        }

    return {
        "contractId": str(contract_id),
        "referenceDate": reference_date.isoformat(),
        "resolutionStatus": "UNRESOLVED_GAP",
        "blocksPayable": True,
        "conditionCode": "COND-NO-CONTRACT-VERSION-FOR-DATE",
        "candidateCount": 0,
        "contractVersion": None,
    }


# ── Lifecycle Mutations (via PostgreSQL 0008 Functions Only) ─────────────────


def attach_executed_document_to_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    payload: AttachExecutedDocumentRequest,
    actor: CurrentUser,
) -> dict[str, Any]:
    contract = _require_contract(db, organization_id, contract_id)
    ver = _require_version(db, organization_id, contract_id, version_id)
    entity_ref = f"{contract.contract_number}:{ver.version_number}"

    try:
        _invoke_attach_document(
            db,
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            document_id=payload.document_id,
            executed_at=payload.executed_at,
        )
        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="CONTRACT_VERSION_EXECUTED_DOC_ATTACHED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            details=(
                f"Attached executed document '{payload.document_id}' to version "
                f"{ver.version_number} ({ver.id})."
            ),
            after_state={
                "contractId": str(contract_id),
                "versionId": str(version_id),
                "executedDocumentId": str(payload.document_id),
                "executedAt": payload.executed_at.isoformat(),
            },
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="CONTRACT_VERSION_EXECUTED_DOC_FAILED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.expire_all()
    return get_contract_version(
        db, organization_id=organization_id, contract_id=contract_id, version_id=version_id
    )


def supersede_contract_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    payload: SupersedeVersionRequest,
    actor: CurrentUser,
) -> dict[str, Any]:
    contract = _require_contract(db, organization_id, contract_id)
    ver = _require_version(db, organization_id, contract_id, version_id)
    before_state = {
        "versionStatus": ver.version_status,
        "isCurrent": ver.is_current,
        "effectiveTo": ver.effective_to.isoformat() if ver.effective_to else None,
    }
    orig_amd_id = ver.originating_amendment_id
    entity_ref = f"{contract.contract_number}:{ver.version_number}"
    ver_num = ver.version_number

    try:
        _invoke_supersede_version(
            db,
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            effective_to=payload.effective_to,
        )
        if orig_amd_id is not None:
            orig_amd = db.execute(
                select(ContractAmendment).where(
                    ContractAmendment.id == orig_amd_id,
                    ContractAmendment.organization_id == organization_id,
                )
            ).scalar_one_or_none()
            if orig_amd is not None and orig_amd.amendment_state in ("EFFECTIVE", "SCHEDULED"):
                orig_amd.amendment_state = "SUPERSEDED"
                orig_amd.updated_at = datetime.now(timezone.utc)

        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="CONTRACT_VERSION_SUPERSEDED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            details=payload.reason or (
                f"Superseded version {ver_num} closing interval at {payload.effective_to.isoformat()}."
            ),
            before_state=before_state,
            after_state={
                "contractId": str(contract_id),
                "versionId": str(version_id),
                "versionStatus": "SUPERSEDED",
                "isCurrent": False,
                "effectiveTo": payload.effective_to.isoformat(),
            },
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="CONTRACT_VERSION_SUPERSEDE_FAILED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.expire_all()
    return get_contract_version(
        db, organization_id=organization_id, contract_id=contract_id, version_id=version_id
    )


def activate_scheduled_contract_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    actor: CurrentUser,
) -> dict[str, Any]:
    contract = _require_contract(db, organization_id, contract_id)
    ver = _require_version(db, organization_id, contract_id, version_id)
    before_state = {
        "versionStatus": ver.version_status,
        "isCurrent": ver.is_current,
        "effectiveFrom": ver.effective_from.isoformat(),
    }
    orig_amd_id = ver.originating_amendment_id
    entity_ref = f"{contract.contract_number}:{ver.version_number}"
    ver_num = ver.version_number
    ver_eff_from = ver.effective_from

    try:
        _invoke_activate_version(
            db,
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
        )
        if orig_amd_id is not None:
            orig_amd = db.execute(
                select(ContractAmendment).where(
                    ContractAmendment.id == orig_amd_id,
                    ContractAmendment.organization_id == organization_id,
                )
            ).scalar_one_or_none()
            if orig_amd is not None and orig_amd.amendment_state in ("EXECUTED", "SCHEDULED"):
                orig_amd.amendment_state = "EFFECTIVE"
                orig_amd.updated_at = datetime.now(timezone.utc)

        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="CONTRACT_VERSION_ACTIVATED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            details=f"Activated scheduled version {ver_num} effective {ver_eff_from.isoformat()}.",
            before_state=before_state,
            after_state={
                "contractId": str(contract_id),
                "versionId": str(version_id),
                "versionStatus": "EFFECTIVE",
                "isCurrent": True,
            },
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="CONTRACT_VERSION_ACTIVATE_FAILED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.expire_all()
    return get_contract_version(
        db, organization_id=organization_id, contract_id=contract_id, version_id=version_id
    )


def terminate_contract_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    version_id: UUID,
    payload: TerminateVersionRequest,
    actor: CurrentUser,
) -> dict[str, Any]:
    contract = _require_contract(db, organization_id, contract_id)
    ver = _require_version(db, organization_id, contract_id, version_id)
    before_state = {
        "versionStatus": ver.version_status,
        "isCurrent": ver.is_current,
        "effectiveTo": ver.effective_to.isoformat() if ver.effective_to else None,
    }
    orig_amd_id = ver.originating_amendment_id
    entity_ref = f"{contract.contract_number}:{ver.version_number}"
    ver_num = ver.version_number

    try:
        _invoke_terminate_version(
            db,
            organization_id=organization_id,
            contract_id=contract_id,
            version_id=version_id,
            effective_to=payload.effective_to,
        )
        if orig_amd_id is not None:
            orig_amd = db.execute(
                select(ContractAmendment).where(
                    ContractAmendment.id == orig_amd_id,
                    ContractAmendment.organization_id == organization_id,
                )
            ).scalar_one_or_none()
            if orig_amd is not None and orig_amd.amendment_state == "SCHEDULED":
                orig_amd.amendment_state = "WITHDRAWN"
                orig_amd.decision_reason = payload.reason or "Scheduled contract version terminated prior to activation."
                orig_amd.updated_at = datetime.now(timezone.utc)

        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="CONTRACT_VERSION_TERMINATED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            details=payload.reason or f"Terminated version {ver_num} ({version_id}).",
            before_state=before_state,
            after_state={
                "contractId": str(contract_id),
                "versionId": str(version_id),
                "versionStatus": "TERMINATED",
                "isCurrent": False,
                "effectiveTo": payload.effective_to.isoformat() if payload.effective_to else None,
            },
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="CONTRACT_VERSION_TERMINATE_FAILED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.expire_all()
    return get_contract_version(
        db, organization_id=organization_id, contract_id=contract_id, version_id=version_id
    )


def create_correction_version(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    payload: CreateCorrectionVersionRequest,
    actor: CurrentUser,
) -> dict[str, Any]:
    """Create an immutable `CORRECTION` version (new sequence, full snapshot) and activate if eligible."""
    contract = _require_contract(db, organization_id, contract_id)
    _require_version(db, organization_id, contract_id, payload.supersedes_version_id)

    doc = db.execute(
        select(Document).where(
            Document.id == payload.executed_document_id,
            Document.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise ApiException(
            status_code=404,
            code="DOCUMENT_NOT_FOUND",
            message=f"Executed document '{payload.executed_document_id}' was not found in your organization.",
        )

    max_seq = db.execute(
        select(func.coalesce(func.max(ContractVersion.sequence_number), 0)).where(
            ContractVersion.organization_id == organization_id,
            ContractVersion.contract_id == contract_id,
        )
    ).scalar_one()
    next_seq = int(max_seq) + 1

    new_ver_id = uuid4()
    new_ver = ContractVersion(
        id=new_ver_id,
        organization_id=organization_id,
        contract_id=contract_id,
        sequence_number=next_seq,
        version_number=payload.version_number.strip(),
        amendment_code=payload.amendment_code.strip(),
        version_kind="CORRECTION",
        version_status="SCHEDULED",
        is_current=False,
        supersedes_version_id=payload.supersedes_version_id,
        title=payload.title.strip(),
        status="Executed Active",
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        commercial_delta=payload.commercial_delta,
        clause_summary=payload.clause_summary,
        executed_document_id=payload.executed_document_id,
        legal_approver=payload.legal_approver,
        executed_at=payload.executed_at,
        modified_clauses=payload.modified_clauses,
        currency=payload.currency,
        total_contract_value_snapshot=payload.total_contract_value_snapshot,
        payment_terms_snapshot=payload.payment_terms_snapshot,
        covered_plants_snapshot=payload.covered_plants_snapshot,
        price_schedule_snapshot=payload.price_schedule_snapshot,
        sla_terms_snapshot=payload.sla_terms_snapshot,
        header_terms_snapshot=payload.header_terms_snapshot,
        obligations_snapshot=payload.obligations_snapshot,
        snapshot_provenance="SOURCE_VERIFIED",
        record_origin="MANUAL",
        created_by_id=actor.id,
    )

    entity_ref = f"{contract.contract_number}:{payload.version_number}"

    try:
        db.add(new_ver)
        db.flush()

        business_date = _org_business_date(db, organization_id)
        activated = False
        if payload.activate_if_eligible and payload.effective_from <= business_date:
            _invoke_activate_version(
                db,
                organization_id=organization_id,
                contract_id=contract_id,
                version_id=new_ver_id,
            )
            activated = True

        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="CONTRACT_CORRECTION_VERSION_CREATED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            details=payload.reason or (
                f"Created immutable CORRECTION version {payload.version_number} (seq={next_seq}) "
                f"effective {payload.effective_from.isoformat()} (activated={activated})."
            ),
            after_state={
                "contractId": str(contract_id),
                "versionId": str(new_ver_id),
                "sequenceNumber": next_seq,
                "versionKind": "CORRECTION",
                "supersedesVersionId": str(payload.supersedes_version_id),
                "effectiveFrom": payload.effective_from.isoformat(),
                "activated": activated,
            },
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="CONTRACT_CORRECTION_VERSION_FAILED",
            entity_type="ContractVersion",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.expire_all()
    return get_contract_version(
        db, organization_id=organization_id, contract_id=contract_id, version_id=new_ver_id
    )


# ── Amendment Workflow Operations ────────────────────────────────────────────


def list_contract_amendments(
    db: Session, *, organization_id: UUID, contract_id: UUID
) -> list[dict[str, Any]]:
    _require_contract(db, organization_id, contract_id)
    rows = (
        db.execute(
            select(ContractAmendment)
            .where(
                ContractAmendment.organization_id == organization_id,
                ContractAmendment.contract_id == contract_id,
            )
            .order_by(ContractAmendment.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [serialize_contract_amendment(a) for a in rows]


def get_contract_amendment(
    db: Session, *, organization_id: UUID, contract_id: UUID, amendment_id: UUID
) -> dict[str, Any]:
    _require_contract(db, organization_id, contract_id)
    amd = _require_amendment(db, organization_id, contract_id, amendment_id)
    return serialize_contract_amendment(amd)


def create_contract_amendment(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    payload: CreateAmendmentRequest,
    actor: CurrentUser,
    idempotency_key: Optional[str] = None,
) -> dict[str, Any]:
    endpoint = f"POST /api/v1/contracts/{contract_id}/amendments"
    payload_dict = payload.model_dump(mode="json")
    set_rls_org_context(db, organization_id)
    cached = lookup_idempotent_response(
        db,
        organization_id=organization_id,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        request_payload=payload_dict,
    )
    if cached is not None:
        return cached

    contract = _require_contract(db, organization_id, contract_id)
    if payload.target_base_version_id is not None:
        _require_version(db, organization_id, contract_id, payload.target_base_version_id)

    if payload.source_document_id is not None:
        doc = db.execute(
            select(Document).where(
                Document.id == payload.source_document_id,
                Document.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if doc is None:
            raise ApiException(
                status_code=404,
                code="DOCUMENT_NOT_FOUND",
                message=f"Source document '{payload.source_document_id}' was not found in your organization.",
            )

    existing_code = db.execute(
        select(ContractAmendment).where(
            ContractAmendment.organization_id == organization_id,
            ContractAmendment.contract_id == contract_id,
            ContractAmendment.amendment_code == payload.amendment_code.strip(),
        )
    ).scalar_one_or_none()
    if existing_code is not None:
        raise ApiException(
            status_code=409,
            code="AMENDMENT_CODE_EXISTS",
            message=f"Amendment code '{payload.amendment_code}' already exists for contract '{contract.contract_number}'.",
        )

    initial_state = (
        ContractAmendmentState.UNDER_REVIEW.value
        if payload.submit_immediately
        else (
            ContractAmendmentState.DRAFT.value
            if payload.origin_type == "MANUAL_FALLBACK"
            else ContractAmendmentState.RECEIVED.value
        )
    )
    now = datetime.now(timezone.utc)
    amd = ContractAmendment(
        organization_id=organization_id,
        contract_id=contract_id,
        target_base_version_id=payload.target_base_version_id,
        amendment_code=payload.amendment_code.strip(),
        proposed_version_number=payload.proposed_version_number.strip(),
        amendment_kind=payload.amendment_kind,
        amendment_state=initial_state,
        title=payload.title.strip(),
        change_summary=payload.change_summary,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        commercial_delta=payload.commercial_delta,
        currency=payload.currency,
        modified_clauses=payload.modified_clauses,
        proposed_terms_delta=payload.proposed_terms_delta,
        origin_type=payload.origin_type,
        source_document_id=payload.source_document_id,
        submitted_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )

    contract_num = contract.contract_number
    amd_code_clean = payload.amendment_code.strip()
    entity_ref = f"{contract_num}:{amd_code_clean}"

    try:
        db.add(amd)
        db.flush()
        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="AMENDMENT_SUBMITTED" if payload.submit_immediately else "AMENDMENT_CREATED",
            entity_type="ContractAmendment",
            entity_ref=entity_ref,
            details=(
                f"Created contract amendment {amd.amendment_code} ({amd.amendment_kind}, "
                f"state={amd.amendment_state}, delta={amd.commercial_delta} {amd.currency})."
            ),
            after_state={
                "amendmentId": str(amd.id),
                "contractId": str(contract_id),
                "amendmentState": amd.amendment_state,
                "commercialDelta": str(amd.commercial_delta),
                "currency": amd.currency,
            },
        )
        envelope = make_response(serialize_contract_amendment(amd))
        store_idempotent_response(
            db,
            organization_id=organization_id,
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            request_payload=payload_dict,
            status_code=201,
            response_body=envelope,
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="AMENDMENT_CREATE_FAILED",
            entity_type="ContractAmendment",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.refresh(amd)
    return make_response(serialize_contract_amendment(amd))


def transition_contract_amendment(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    amendment_id: UUID,
    payload: TransitionAmendmentRequest,
    actor: CurrentUser,
) -> dict[str, Any]:
    contract = _require_contract(db, organization_id, contract_id)
    amd = _require_amendment(db, organization_id, contract_id, amendment_id)
    target = ContractAmendmentState(payload.target_state)

    try:
        cur, target = validate_amendment_transition(
            current_state=amd.amendment_state,
            target_state=target,
            actor=actor,
            submitted_by_id=amd.submitted_by_id,
            origin_type=amd.origin_type,
        )
    except ApiException as exc:
        if exc.code == "SOD_VIOLATION":
            write_audit_log(
                db,
                organization_id=organization_id,
                actor=actor,
                module="Contracts",
                action="AMENDMENT_SOD_VIOLATION_BLOCKED",
                entity_type="ContractAmendment",
                entity_ref=f"{contract.contract_number}:{amd.amendment_code}",
                outcome="Flagged",
                details=exc.message,
                after_state={"amendmentId": str(amd.id), "targetState": payload.target_state},
            )
            db.commit()
        raise

    now = datetime.now(timezone.utc)
    before_state = {"amendmentState": cur.value}
    resulting_ver_id = amd.resulting_version_id
    eff_from = amd.effective_from
    entity_ref = f"{contract.contract_number}:{amd.amendment_code}"
    amd_code_str = amd.amendment_code

    try:
        # If withdrawing a SCHEDULED amendment whose ContractVersion was already minted,
        # cancel that scheduled version atomically via scc_terminate_contract_version
        # without reopening any superseded predecessor.
        if cur == ContractAmendmentState.SCHEDULED and target == ContractAmendmentState.WITHDRAWN:
            if resulting_ver_id is not None:
                _invoke_terminate_version(
                    db,
                    organization_id=organization_id,
                    contract_id=contract_id,
                    version_id=resulting_ver_id,
                    effective_to=eff_from,
                )

        amd.amendment_state = target.value
        amd.decision_reason = payload.reason.strip() or amd.decision_reason
        amd.updated_at = now
        if target == ContractAmendmentState.UNDER_REVIEW:
            amd.submitted_by_id = amd.submitted_by_id or actor.id
        elif target == ContractAmendmentState.APPROVED:
            amd.reviewed_by_id = amd.reviewed_by_id or actor.id
            amd.reviewed_at = amd.reviewed_at or now
            amd.approved_by_id = actor.id
            amd.approved_at = now
            if payload.legal_approver:
                amd.legal_approver = payload.legal_approver.strip()
        elif target == ContractAmendmentState.REJECTED:
            amd.reviewed_by_id = actor.id
            amd.reviewed_at = now

        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action=f"AMENDMENT_{target.value}",
            entity_type="ContractAmendment",
            entity_ref=entity_ref,
            details=payload.reason or f"Transitioned amendment {amd_code_str} from {cur.value} to {target.value}.",
            before_state=before_state,
            after_state={
                "amendmentId": str(amd.id),
                "amendmentState": target.value,
                "resultingVersionId": str(resulting_ver_id) if resulting_ver_id else None,
            },
        )
        db.commit()
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="AMENDMENT_TRANSITION_FAILED",
            entity_type="ContractAmendment",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.refresh(amd)
    return serialize_contract_amendment(amd)


def execute_contract_amendment(
    db: Session,
    *,
    organization_id: UUID,
    contract_id: UUID,
    amendment_id: UUID,
    payload: ExecuteAmendmentRequest,
    actor: CurrentUser,
) -> dict[str, Any]:
    """Execute an APPROVED amendment into an immutable ContractVersion.

    Invokes PostgreSQL lifecycle procedures for predecessor supersession and
    scheduled/effective promotion in a single ACID transaction.
    """
    contract = _require_contract(db, organization_id, contract_id)
    amd = _require_amendment(db, organization_id, contract_id, amendment_id)

    try:
        validate_amendment_transition(
            current_state=amd.amendment_state,
            target_state=ContractAmendmentState.EXECUTED,
            actor=actor,
            submitted_by_id=amd.submitted_by_id,
            origin_type=amd.origin_type,
        )
    except ApiException as exc:
        if exc.code == "SOD_VIOLATION":
            write_audit_log(
                db,
                organization_id=organization_id,
                actor=actor,
                module="Contracts",
                action="AMENDMENT_SOD_EXECUTION_BLOCKED",
                entity_type="ContractAmendment",
                entity_ref=f"{contract.contract_number}:{amd.amendment_code}",
                outcome="Flagged",
                details=exc.message,
                after_state={"amendmentId": str(amd.id)},
            )
            db.commit()
        raise

    doc = db.execute(
        select(Document).where(
            Document.id == payload.executed_document_id,
            Document.organization_id == organization_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise ApiException(
            status_code=404,
            code="DOCUMENT_NOT_FOUND",
            message=f"Executed document '{payload.executed_document_id}' was not found in your organization.",
        )

    # Resolve base snapshot source from target_base_version -> current_version -> latest non-terminated
    base_ver: Optional[ContractVersion] = None
    if amd.target_base_version_id is not None:
        base_ver = _require_version(db, organization_id, contract_id, amd.target_base_version_id)
    elif contract.current_version_id is not None:
        base_ver = db.execute(
            select(ContractVersion).where(
                ContractVersion.id == contract.current_version_id,
                ContractVersion.organization_id == organization_id,
            )
        ).scalar_one_or_none()
    if base_ver is None:
        base_ver = (
            db.execute(
                select(ContractVersion)
                .where(
                    ContractVersion.organization_id == organization_id,
                    ContractVersion.contract_id == contract_id,
                    ContractVersion.version_status != "TERMINATED",
                )
                .order_by(ContractVersion.sequence_number.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )

    if base_ver is not None:
        base_tcv = base_ver.total_contract_value_snapshot
        base_currency = base_ver.currency
        base_payment_terms = base_ver.payment_terms_snapshot
        base_plants = list(base_ver.covered_plants_snapshot or [])
        base_price_schedule = list(base_ver.price_schedule_snapshot or [])
        base_sla_terms = list(base_ver.sla_terms_snapshot or [])
        base_header_terms = dict(base_ver.header_terms_snapshot or {})
        base_obligations = list(base_ver.obligations_snapshot or [])
        supersedes_id: Optional[UUID] = base_ver.id
    else:
        base_tcv = contract.total_contract_value
        base_currency = contract.currency
        base_payment_terms = contract.payment_terms
        base_plants = list(contract.covered_plants or [])
        base_price_schedule = list(contract.price_schedule or [])
        base_sla_terms = list(contract.sla_terms or [])
        base_header_terms = {}
        base_obligations = []
        supersedes_id = None

    delta = amd.proposed_terms_delta or {}
    target_currency = str(delta.get("currency") or amd.currency or base_currency).strip().upper()
    try:
        target_currency = validate_iso4217(target_currency)
    except ValueError as exc:
        raise ApiException(status_code=422, code="INVALID_CURRENCY", message=str(exc)) from exc

    if delta.get("totalContractValueSnapshot") is not None:
        try:
            new_tcv = parse_decimal_4(
                delta["totalContractValueSnapshot"], field_name="totalContractValueSnapshot"
            )
        except ValueError as exc:
            raise ApiException(status_code=422, code="INVALID_COMMERCIAL_VALUE", message=str(exc)) from exc
    else:
        new_tcv = (base_tcv + amd.commercial_delta).quantize(DECIMAL_4_PLACES)

    if new_tcv < Decimal("0.0000"):
        raise ApiException(
            status_code=422,
            code="INVALID_COMMERCIAL_VALUE",
            message="Resulting totalContractValueSnapshot cannot be negative.",
        )

    max_seq = db.execute(
        select(func.coalesce(func.max(ContractVersion.sequence_number), 0)).where(
            ContractVersion.organization_id == organization_id,
            ContractVersion.contract_id == contract_id,
        )
    ).scalar_one()
    next_seq = int(max_seq) + 1

    new_ver_id = uuid4()
    new_ver = ContractVersion(
        id=new_ver_id,
        organization_id=organization_id,
        contract_id=contract_id,
        sequence_number=next_seq,
        version_number=amd.proposed_version_number,
        amendment_code=amd.amendment_code,
        version_kind=amd.amendment_kind,
        version_status="SCHEDULED",
        is_current=False,
        supersedes_version_id=supersedes_id,
        originating_amendment_id=amd.id,
        title=amd.title,
        status=payload.status_label.strip(),
        effective_from=amd.effective_from,
        effective_to=amd.effective_to,
        commercial_delta=amd.commercial_delta,
        clause_summary=payload.clause_summary if payload.clause_summary is not None else amd.change_summary,
        executed_document_id=payload.executed_document_id,
        legal_approver=payload.legal_approver or amd.legal_approver,
        executed_at=payload.executed_at,
        modified_clauses=list(amd.modified_clauses or []),
        currency=target_currency,
        total_contract_value_snapshot=new_tcv,
        payment_terms_snapshot=str(delta.get("paymentTerms") or base_payment_terms),
        covered_plants_snapshot=list(delta.get("coveredPlants", base_plants)),
        price_schedule_snapshot=list(delta.get("priceSchedule", base_price_schedule)),
        sla_terms_snapshot=list(delta.get("slaTerms", base_sla_terms)),
        header_terms_snapshot=dict(delta.get("headerTerms", base_header_terms)),
        obligations_snapshot=list(delta.get("obligations", base_obligations)),
        snapshot_provenance="SOURCE_VERIFIED",
        record_origin="MANUAL" if amd.origin_type == "MANUAL_FALLBACK" else "INTEGRATED",
        created_by_id=actor.id,
    )

    entity_ref = f"{contract.contract_number}:{amd.amendment_code}"
    amd_code_str = amd.amendment_code
    proposed_ver_num = amd.proposed_version_number

    try:
        db.add(new_ver)
        db.flush()

        business_date = _org_business_date(db, organization_id)
        if amd.effective_from > business_date:
            final_state = ContractAmendmentState.SCHEDULED.value
        else:
            # Close any currently active/open EFFECTIVE predecessor cleanly before promotion
            active_preds = (
                db.execute(
                    select(ContractVersion).where(
                        ContractVersion.organization_id == organization_id,
                        ContractVersion.contract_id == contract_id,
                        ContractVersion.id != new_ver_id,
                        or_(
                            ContractVersion.is_current.is_(True),
                            ContractVersion.version_status == "EFFECTIVE",
                        ),
                    )
                )
                .scalars()
                .all()
            )
            for active_pred in active_preds:
                if not payload.supersede_open_predecessor:
                    raise ApiException(
                        status_code=409,
                        code="PREDECESSOR_STILL_ACTIVE",
                        message="Active predecessor contract version must be superseded before activating the new version.",
                    )
                pred_amd_id = active_pred.originating_amendment_id
                _invoke_supersede_version(
                    db,
                    organization_id=organization_id,
                    contract_id=contract_id,
                    version_id=active_pred.id,
                    effective_to=amd.effective_from,
                )
                if pred_amd_id is not None:
                    pred_amd = db.execute(
                        select(ContractAmendment).where(
                            ContractAmendment.id == pred_amd_id,
                            ContractAmendment.organization_id == organization_id,
                        )
                    ).scalar_one_or_none()
                    if pred_amd is not None and pred_amd.amendment_state == "EFFECTIVE":
                        pred_amd.amendment_state = "SUPERSEDED"
                        pred_amd.updated_at = datetime.now(timezone.utc)

            _invoke_activate_version(
                db,
                organization_id=organization_id,
                contract_id=contract_id,
                version_id=new_ver_id,
            )
            final_state = ContractAmendmentState.EFFECTIVE.value

        now = datetime.now(timezone.utc)
        amd.resulting_version_id = new_ver_id
        amd.executed_document_id = payload.executed_document_id
        amd.executed_by_id = actor.id
        amd.executed_at = payload.executed_at
        if payload.legal_approver:
            amd.legal_approver = payload.legal_approver.strip()
        amd.amendment_state = final_state
        amd.updated_at = now

        write_audit_log(
            db,
            organization_id=organization_id,
            actor=actor,
            module="Contracts",
            action="AMENDMENT_EXECUTED",
            entity_type="ContractAmendment",
            entity_ref=entity_ref,
            details=(
                f"Executed amendment {amd_code_str} creating immutable version "
                f"{proposed_ver_num} (seq={next_seq}, state={final_state})."
            ),
            before_state={"amendmentState": "APPROVED"},
            after_state={
                "amendmentId": str(amd.id),
                "amendmentState": final_state,
                "resultingVersionId": str(new_ver_id),
                "sequenceNumber": next_seq,
                "totalContractValueSnapshot": str(new_tcv),
                "currency": target_currency,
            },
        )
        db.commit()
    except ApiException:
        db.rollback()
        raise
    except DBAPIError as exc:
        _record_failure_and_raise(
            db,
            organization_id=organization_id,
            actor=actor,
            action="AMENDMENT_EXECUTION_FAILED",
            entity_type="ContractAmendment",
            entity_ref=entity_ref,
            exc=exc,
        )

    set_rls_org_context(db, organization_id)
    db.expire_all()
    return {
        "amendment": get_contract_amendment(
            db, organization_id=organization_id, contract_id=contract_id, amendment_id=amendment_id
        ),
        "version": get_contract_version(
            db, organization_id=organization_id, contract_id=contract_id, version_id=new_ver_id
        ),
    }
