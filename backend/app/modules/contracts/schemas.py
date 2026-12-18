"""Pydantic DTOs and serializers for Contract Versioning & Amendment APIs.

Financial values use strict Decimal parsing (no float inputs) and serialize as
decimal strings (`str(Decimal)`) at API boundaries. Nullable values remain None.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.core.schemas import ApiModel
from app.models.canonical import ISO_4217_CURRENCY_SET
from app.models.entities import ContractAmendment, ContractVersion

DECIMAL_4_PLACES = Decimal("0.0001")


def parse_decimal_4(value: Any, *, field_name: str = "amount") -> Decimal:
    """Strictly parse Decimal without accepting float or boolean values."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be a boolean.")
    if isinstance(value, float):
        raise ValueError(f"{field_name} must be passed as a decimal string or integer, never float.")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, (int, str)):
        raw = str(value).strip()
        if not raw:
            raise ValueError(f"{field_name} must not be empty.")
        try:
            dec = Decimal(raw)
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} is not a valid decimal value.") from exc
    else:
        raise ValueError(f"{field_name} must be a decimal string or integer.")
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be a finite decimal value.")
    return dec.quantize(DECIMAL_4_PLACES, rounding=ROUND_HALF_UP)


def validate_iso4217(code: str) -> str:
    cleaned = code.strip().upper()
    if cleaned not in ISO_4217_CURRENCY_SET:
        raise ValueError(f"Unsupported currency code '{code}'. Must be a valid active ISO-4217 code.")
    return cleaned


def validate_tz_aware(dt: datetime, *, field_name: str = "timestamp") -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware (include explicit UTC or offset).")
    return dt


def _dec_str(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    return str(value)


def serialize_contract_version(v: ContractVersion) -> dict[str, Any]:
    """Serialize an immutable ContractVersion ORM snapshot without float conversions."""
    return {
        "id": str(v.id),
        "organizationId": str(v.organization_id),
        "contractId": str(v.contract_id),
        "sequenceNumber": v.sequence_number,
        "versionNumber": v.version_number,
        "amendmentCode": v.amendment_code,
        "versionKind": v.version_kind,
        "versionStatus": v.version_status,
        "isCurrent": v.is_current,
        "supersedesVersionId": str(v.supersedes_version_id) if v.supersedes_version_id else None,
        "originatingAmendmentId": (
            str(v.originating_amendment_id) if v.originating_amendment_id else None
        ),
        "title": v.title,
        "status": v.status,
        "effectiveFrom": v.effective_from.isoformat(),
        "effectiveTo": v.effective_to.isoformat() if v.effective_to else None,
        "commercialDelta": _dec_str(v.commercial_delta),
        "currency": v.currency,
        "totalContractValueSnapshot": _dec_str(v.total_contract_value_snapshot),
        "paymentTermsSnapshot": v.payment_terms_snapshot,
        "coveredPlantsSnapshot": v.covered_plants_snapshot,
        "priceScheduleSnapshot": v.price_schedule_snapshot,
        "slaTermsSnapshot": v.sla_terms_snapshot,
        "headerTermsSnapshot": v.header_terms_snapshot,
        "obligationsSnapshot": v.obligations_snapshot,
        "modifiedClauses": v.modified_clauses,
        "clauseSummary": v.clause_summary,
        "executedDocumentId": str(v.executed_document_id) if v.executed_document_id else None,
        "executedDocumentSha256": v.executed_document_sha256,
        "legalApprover": v.legal_approver,
        "executedAt": v.executed_at.isoformat() if v.executed_at else None,
        "snapshotProvenance": v.snapshot_provenance,
        "recordOrigin": v.record_origin,
        "sourceSystemId": str(v.source_system_id) if v.source_system_id else None,
        "externalRecordId": v.external_record_id,
        "externalVersion": v.external_version,
        "sourceUpdatedAt": v.source_updated_at.isoformat() if v.source_updated_at else None,
        "createdById": str(v.created_by_id) if v.created_by_id else None,
        "createdAt": v.created_at.isoformat(),
    }


def serialize_contract_amendment(a: ContractAmendment) -> dict[str, Any]:
    """Serialize a ContractAmendment workflow record preserving nullable & Decimal string fidelity."""
    return {
        "id": str(a.id),
        "organizationId": str(a.organization_id),
        "contractId": str(a.contract_id),
        "targetBaseVersionId": str(a.target_base_version_id) if a.target_base_version_id else None,
        "resultingVersionId": str(a.resulting_version_id) if a.resulting_version_id else None,
        "amendmentCode": a.amendment_code,
        "proposedVersionNumber": a.proposed_version_number,
        "amendmentKind": a.amendment_kind,
        "amendmentState": a.amendment_state,
        "title": a.title,
        "changeSummary": a.change_summary,
        "effectiveFrom": a.effective_from.isoformat(),
        "effectiveTo": a.effective_to.isoformat() if a.effective_to else None,
        "commercialDelta": _dec_str(a.commercial_delta),
        "currency": a.currency,
        "modifiedClauses": a.modified_clauses,
        "proposedTermsDelta": a.proposed_terms_delta,
        "originType": a.origin_type,
        "sourceSystemId": str(a.source_system_id) if a.source_system_id else None,
        "externalRecordId": a.external_record_id,
        "externalVersion": a.external_version,
        "sourceUpdatedAt": a.source_updated_at.isoformat() if a.source_updated_at else None,
        "sourceDocumentId": str(a.source_document_id) if a.source_document_id else None,
        "executedDocumentId": str(a.executed_document_id) if a.executed_document_id else None,
        "submittedById": str(a.submitted_by_id) if a.submitted_by_id else None,
        "reviewedById": str(a.reviewed_by_id) if a.reviewed_by_id else None,
        "approvedById": str(a.approved_by_id) if a.approved_by_id else None,
        "executedById": str(a.executed_by_id) if a.executed_by_id else None,
        "legalApprover": a.legal_approver,
        "reviewedAt": a.reviewed_at.isoformat() if a.reviewed_at else None,
        "approvedAt": a.approved_at.isoformat() if a.approved_at else None,
        "executedAt": a.executed_at.isoformat() if a.executed_at else None,
        "decisionReason": a.decision_reason,
        "createdAt": a.created_at.isoformat(),
        "updatedAt": a.updated_at.isoformat(),
    }


# ── Request DTOs ─────────────────────────────────────────────────────────────


class CreateAmendmentRequest(ApiModel):
    amendment_code: str = Field(min_length=2, max_length=64)
    proposed_version_number: str = Field(min_length=1, max_length=32)
    amendment_kind: Literal["AMENDMENT", "RENEWAL", "TERMINATION", "CORRECTION"] = "AMENDMENT"
    origin_type: Literal["MANUAL_FALLBACK", "INTEGRATION", "AI_EXTRACTED"] = "MANUAL_FALLBACK"
    title: str = Field(min_length=3, max_length=255)
    change_summary: str = ""
    target_base_version_id: Optional[UUID] = None
    effective_from: date
    effective_to: Optional[date] = None
    commercial_delta: Decimal = Field(default=Decimal("0.0000"))
    currency: str = Field(default="USD", min_length=3, max_length=8)
    modified_clauses: list[dict[str, Any]] = Field(default_factory=list)
    proposed_terms_delta: dict[str, Any] = Field(default_factory=dict)
    source_document_id: Optional[UUID] = None
    submit_immediately: bool = False

    @field_validator("commercial_delta", mode="before")
    @classmethod
    def _v_delta(cls, v: Any) -> Decimal:
        return parse_decimal_4(v, field_name="commercialDelta")

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return validate_iso4217(v)

    @model_validator(mode="after")
    def _v_dates(self) -> "CreateAmendmentRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effectiveTo cannot precede effectiveFrom.")
        return self


class TransitionAmendmentRequest(ApiModel):
    target_state: Literal["UNDER_REVIEW", "APPROVED", "REJECTED", "WITHDRAWN"]
    reason: str = ""
    legal_approver: Optional[str] = Field(default=None, max_length=200)


class ExecuteAmendmentRequest(ApiModel):
    executed_document_id: UUID
    executed_at: datetime
    legal_approver: Optional[str] = Field(default=None, max_length=200)
    status_label: str = Field(default="Executed Active", min_length=2, max_length=64)
    clause_summary: Optional[str] = None
    supersede_open_predecessor: bool = True

    @field_validator("executed_at")
    @classmethod
    def _v_exec_at(cls, v: datetime) -> datetime:
        return validate_tz_aware(v, field_name="executedAt")


class AttachExecutedDocumentRequest(ApiModel):
    document_id: UUID
    executed_at: datetime

    @field_validator("executed_at")
    @classmethod
    def _v_exec_at(cls, v: datetime) -> datetime:
        return validate_tz_aware(v, field_name="executedAt")


class SupersedeVersionRequest(ApiModel):
    effective_to: date
    reason: str = ""


class TerminateVersionRequest(ApiModel):
    effective_to: Optional[date] = None
    reason: str = ""


class CreateCorrectionVersionRequest(ApiModel):
    supersedes_version_id: UUID
    version_number: str = Field(min_length=1, max_length=32)
    amendment_code: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    effective_from: date
    effective_to: Optional[date] = None
    currency: str = Field(min_length=3, max_length=8)
    total_contract_value_snapshot: Decimal
    commercial_delta: Decimal = Field(default=Decimal("0.0000"))
    payment_terms_snapshot: str = Field(default="Net 45", min_length=1, max_length=64)
    covered_plants_snapshot: list[Any] = Field(default_factory=list)
    price_schedule_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    sla_terms_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    header_terms_snapshot: dict[str, Any] = Field(default_factory=dict)
    obligations_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    modified_clauses: list[dict[str, Any]] = Field(default_factory=list)
    clause_summary: str = ""
    executed_document_id: UUID
    executed_at: datetime
    legal_approver: Optional[str] = Field(default=None, max_length=200)
    activate_if_eligible: bool = True
    reason: str = ""

    @field_validator("total_contract_value_snapshot", mode="before")
    @classmethod
    def _v_tcv(cls, v: Any) -> Decimal:
        dec = parse_decimal_4(v, field_name="totalContractValueSnapshot")
        if dec < Decimal("0.0000"):
            raise ValueError("totalContractValueSnapshot must be non-negative.")
        return dec

    @field_validator("commercial_delta", mode="before")
    @classmethod
    def _v_delta(cls, v: Any) -> Decimal:
        return parse_decimal_4(v, field_name="commercialDelta")

    @field_validator("currency")
    @classmethod
    def _v_currency(cls, v: str) -> str:
        return validate_iso4217(v)

    @field_validator("executed_at")
    @classmethod
    def _v_exec_at(cls, v: datetime) -> datetime:
        return validate_tz_aware(v, field_name="executedAt")

    @model_validator(mode="after")
    def _v_dates(self) -> "CreateCorrectionVersionRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effectiveTo cannot precede effectiveFrom.")
        return self
