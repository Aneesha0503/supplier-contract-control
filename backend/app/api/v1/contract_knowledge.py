"""Tenant-protected FastAPI Router for Contract Knowledge Model & Obligation Lifecycle.

Mounted at `/api/v1/contract-knowledge` without modifying existing `/api/v1/contracts*`
or `/api/v1/contracts/{id}/versions*` routes.
Enforces authentication, RBAC, Segregation of Duties, validation, and append-only audit logging.
Never exposes credentials, internal storage paths, or sensitive connector configuration.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.schemas import ApiModel, make_response
from app.core.security import CurrentUser, get_current_user
from app.modules.contracts.knowledge.postgres_repository import (
    PostgresContractKnowledgeRepository,
)
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    ClauseCategory,
    ContractType,
    ContractingParty,
    EvidenceProvenance,
    ExecutionStatus,
    ObligationCategory,
    ObligationLifecycleState,
    OriginType,
    SeverityLevel,
    VersionKind,
)
from app.modules.contracts.knowledge.service import ContractKnowledgeService
from app.modules.contracts.schemas import parse_decimal_4

router = APIRouter(prefix="/contract-knowledge", tags=["Contract Knowledge & Obligations"])


def get_contract_knowledge_service(
    db: Session = Depends(get_db),
) -> ContractKnowledgeService:
    """Production dependency: always uses durable PostgreSQL persistence (never in-memory)."""
    return ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))


# ── Request DTOs ─────────────────────────────────────────────────────────────


class RegisterContractRequest(ApiModel):
    supplier_id: str = Field(min_length=1, max_length=120)
    supplier_name: str = Field(default="", max_length=255)
    contract_reference: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=2, max_length=255)
    contract_type: ContractType
    effective_date: date
    source_record_id: str = Field(min_length=1, max_length=160)
    source_system: str = Field(default="ApexDMS", max_length=80)
    parent_contract_id: Optional[str] = None
    contracting_parties: list[ContractingParty] = Field(default_factory=list)
    execution_status: ExecutionStatus = ExecutionStatus.DRAFT
    expiry_date: Optional[date] = None
    renewal_date: Optional[date] = None
    governing_currency: str = Field(default="USD", min_length=3, max_length=8)
    contract_value: Optional[Decimal] = None
    payment_terms: str = Field(default="Net 45", max_length=120)
    delivery_terms: str = Field(default="", max_length=255)
    original_document_refs: list[str] = Field(default_factory=list)
    provenance: list[EvidenceProvenance] = Field(default_factory=list)
    initial_document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    initial_terms_snapshot: dict[str, Any] = Field(default_factory=dict)

    @field_validator("contract_value", mode="before")
    @classmethod
    def _v_val(cls, v: Any) -> Optional[Decimal]:
        if v is None:
            return None
        return parse_decimal_4(v, field_name="contractValue")


class RegisterVersionRequest(ApiModel):
    version_number: str = Field(min_length=1, max_length=40)
    version_kind: VersionKind = VersionKind.REVISED
    effective_date: date
    source_record_id: str = Field(min_length=1, max_length=160)
    execution_status: ExecutionStatus = ExecutionStatus.DRAFT
    expiry_date: Optional[date] = None
    source_document_ref: Optional[str] = None
    document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    supersedes_version_id: Optional[str] = None
    amendment_id: Optional[str] = None
    terms_snapshot: dict[str, Any] = Field(default_factory=dict)
    provenance: list[EvidenceProvenance] = Field(default_factory=list)


class CreateKnowledgeAmendmentRequest(ApiModel):
    amendment_reference: str = Field(min_length=2, max_length=120)
    amendment_number: int = Field(ge=1)
    title: str = Field(min_length=2, max_length=255)
    effective_date: date
    expiry_date: Optional[date] = None
    changed_clauses: list[str] = Field(default_factory=list)
    original_terms: dict[str, Any] = Field(default_factory=dict)
    proposed_revised_terms: dict[str, Any] = Field(default_factory=dict)
    source_document_ref: Optional[str] = None
    document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    origin_type: OriginType = OriginType.INTEGRATION
    supersedes_amendment_id: Optional[str] = None
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)


class TransitionKnowledgeAmendmentRequest(ApiModel):
    target_state: AmendmentLifecycleState
    reason: str = ""
    executed_document_ref: Optional[str] = None
    executed_document_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)


class RegisterObligationRequest(ApiModel):
    category: ObligationCategory
    title: str = Field(min_length=2, max_length=255)
    description: str = ""
    responsible_party: str = Field(min_length=1, max_length=160)
    beneficiary: str = Field(min_length=1, max_length=160)
    expected_action: str = Field(min_length=1, max_length=500)
    contract_version_id: Optional[str] = None
    amendment_reference: Optional[str] = None
    trigger_condition: str = ""
    expected_quantity: Optional[Decimal] = None
    expected_value: Optional[Decimal] = None
    currency: Optional[str] = None
    unit_of_measurement: Optional[str] = None
    frequency: str = "PER_ORDER"
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    recurring_schedule: Optional[str] = None
    expiry_date: Optional[date] = None
    tolerance_threshold: Optional[str] = None
    severity: SeverityLevel = SeverityLevel.MEDIUM
    is_mandatory: bool = True
    origin_type: OriginType = OriginType.AI_EXTRACTED
    source_document_ref: Optional[str] = None
    provenance: list[EvidenceProvenance] = Field(default_factory=list)
    extraction_run_id: Optional[str] = None
    extraction_candidate_id: Optional[str] = None
    supersedes_obligation_id: Optional[str] = None

    @field_validator("expected_quantity", "expected_value", mode="before")
    @classmethod
    def _v_num(cls, v: Any) -> Optional[Decimal]:
        if v is None:
            return None
        return parse_decimal_4(v, field_name="expectedValue")


class ReviewObligationRequest(ApiModel):
    decision: Literal["APPROVE", "REJECT"]
    rationale: str = Field(min_length=3, max_length=1000)
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)


class CorrectObligationRequest(ApiModel):
    corrections: dict[str, Any]
    reason: str = Field(min_length=3, max_length=1000)


class TransitionObligationRequest(ApiModel):
    target_state: ObligationLifecycleState
    reason: str = Field(min_length=3, max_length=1000)
    comments: str = ""
    as_of_date: Optional[date] = None
    superseded_by_obligation_id: Optional[str] = None
    evidence_references: list[EvidenceProvenance] = Field(default_factory=list)


class RegisterClauseRequest(ApiModel):
    contract_version_id: str = Field(min_length=1, max_length=120)
    clause_ref: str = Field(min_length=1, max_length=80)
    clause_category: ClauseCategory
    original_clause_text: str = Field(min_length=1, max_length=8000)
    normalized_terms: dict[str, Any] = Field(default_factory=dict)
    is_ambiguous: bool = False
    ambiguity_note: Optional[str] = None
    source_location: Optional[EvidenceProvenance] = None
    extraction_run_id: Optional[str] = None


class ResolveConflictRequest(ApiModel):
    winning_entity_id: str = Field(min_length=1, max_length=120)
    resolution_rationale: str = Field(min_length=5, max_length=2000)


# ── Contracts ────────────────────────────────────────────────────────────────


@router.post("/contracts", status_code=201)
def api_register_contract(
    payload: RegisterContractRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    rec = svc.register_contract(
        actor=current_user,
        supplier_id=payload.supplier_id,
        supplier_name=payload.supplier_name,
        contract_reference=payload.contract_reference,
        title=payload.title,
        contract_type=payload.contract_type,
        effective_date=payload.effective_date,
        source_record_id=payload.source_record_id,
        source_system=payload.source_system,
        parent_contract_id=payload.parent_contract_id,
        contracting_parties=payload.contracting_parties,
        execution_status=payload.execution_status,
        expiry_date=payload.expiry_date,
        renewal_date=payload.renewal_date,
        governing_currency=payload.governing_currency,
        contract_value=payload.contract_value,
        payment_terms=payload.payment_terms,
        delivery_terms=payload.delivery_terms,
        original_document_refs=payload.original_document_refs,
        provenance=payload.provenance,
        initial_document_sha256=payload.initial_document_sha256,
        initial_terms_snapshot=payload.initial_terms_snapshot,
    )
    return make_response(rec.model_dump(mode="json"))


@router.get("/contracts")
def api_list_contracts(
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_contracts(actor=current_user)
    return make_response([c.model_dump(mode="json") for c in items])


@router.get("/contracts/{contract_id}")
def api_get_contract_detail(
    contract_id: str,
    as_of_date: Optional[date] = Query(default=None, alias="asOfDate"),
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    return make_response(
        svc.get_contract_detail(
            actor=current_user, contract_id=contract_id, as_of_date=as_of_date
        )
    )


# ── Versions ─────────────────────────────────────────────────────────────────


@router.get("/contracts/{contract_id}/versions")
def api_list_versions(
    contract_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_versions(actor=current_user, contract_id=contract_id)
    return make_response([v.model_dump(mode="json") for v in items])


@router.post("/contracts/{contract_id}/versions", status_code=201)
def api_add_version(
    contract_id: str,
    payload: RegisterVersionRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    ver = svc.add_contract_version(
        actor=current_user,
        contract_id=contract_id,
        version_number=payload.version_number,
        version_kind=payload.version_kind,
        effective_date=payload.effective_date,
        source_record_id=payload.source_record_id,
        execution_status=payload.execution_status,
        expiry_date=payload.expiry_date,
        source_document_ref=payload.source_document_ref,
        document_sha256=payload.document_sha256,
        supersedes_version_id=payload.supersedes_version_id,
        amendment_id=payload.amendment_id,
        terms_snapshot=payload.terms_snapshot,
        provenance=payload.provenance,
    )
    return make_response(ver.model_dump(mode="json"))


# ── Amendments ───────────────────────────────────────────────────────────────


@router.get("/contracts/{contract_id}/amendments")
def api_list_amendments(
    contract_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_amendments(actor=current_user, contract_id=contract_id)
    return make_response([a.model_dump(mode="json") for a in items])


@router.post("/contracts/{contract_id}/amendments", status_code=201)
def api_create_amendment(
    contract_id: str,
    payload: CreateKnowledgeAmendmentRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    amd = svc.create_amendment(
        actor=current_user,
        contract_id=contract_id,
        amendment_reference=payload.amendment_reference,
        amendment_number=payload.amendment_number,
        title=payload.title,
        effective_date=payload.effective_date,
        expiry_date=payload.expiry_date,
        changed_clauses=payload.changed_clauses,
        original_terms=payload.original_terms,
        proposed_revised_terms=payload.proposed_revised_terms,
        source_document_ref=payload.source_document_ref,
        document_sha256=payload.document_sha256,
        origin_type=payload.origin_type,
        supersedes_amendment_id=payload.supersedes_amendment_id,
        evidence_references=payload.evidence_references,
    )
    return make_response(amd.model_dump(mode="json"))


@router.post("/contracts/{contract_id}/amendments/{amendment_id}/transition")
def api_transition_amendment(
    contract_id: str,
    amendment_id: str,
    payload: TransitionKnowledgeAmendmentRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    amd = svc.transition_amendment(
        actor=current_user,
        contract_id=contract_id,
        amendment_id=amendment_id,
        target_state=payload.target_state,
        reason=payload.reason,
        executed_document_ref=payload.executed_document_ref,
        executed_document_sha256=payload.executed_document_sha256,
    )
    return make_response(amd.model_dump(mode="json"))


# ── Authority & Precedence ───────────────────────────────────────────────────


@router.get("/contracts/{contract_id}/authoritative-terms")
def api_get_authoritative_terms(
    contract_id: str,
    as_of_date: Optional[date] = Query(default=None, alias="asOfDate"),
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    res = svc.resolve_authority(
        actor=current_user, contract_id=contract_id, as_of_date=as_of_date
    )
    return make_response(res.model_dump(mode="json"))


@router.get("/contracts/{contract_id}/authority-history")
def api_get_authority_history(
    contract_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_authority_history(actor=current_user, contract_id=contract_id)
    return make_response([r.model_dump(mode="json") for r in items])


# ── Obligations ──────────────────────────────────────────────────────────────


@router.get("/obligations")
def api_list_obligations(
    contract_id: Optional[str] = Query(default=None, alias="contractId"),
    lifecycle_state: Optional[str] = Query(default=None, alias="lifecycleState"),
    authority_status: Optional[str] = Query(default=None, alias="authorityStatus"),
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_obligations(actor=current_user, contract_id=contract_id)
    if lifecycle_state:
        items = [o for o in items if o.lifecycle_state.value == lifecycle_state]
    if authority_status:
        items = [o for o in items if o.authority_status.value == authority_status]
    return make_response([o.model_dump(mode="json") for o in items])


@router.post("/contracts/{contract_id}/obligations", status_code=201)
def api_register_obligation(
    contract_id: str,
    payload: RegisterObligationRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    obl = svc.register_obligation(
        actor=current_user,
        contract_id=contract_id,
        category=payload.category,
        title=payload.title,
        description=payload.description,
        responsible_party=payload.responsible_party,
        beneficiary=payload.beneficiary,
        expected_action=payload.expected_action,
        contract_version_id=payload.contract_version_id,
        amendment_reference=payload.amendment_reference,
        trigger_condition=payload.trigger_condition,
        expected_quantity=payload.expected_quantity,
        expected_value=payload.expected_value,
        currency=payload.currency,
        unit_of_measurement=payload.unit_of_measurement,
        frequency=payload.frequency,
        start_date=payload.start_date,
        due_date=payload.due_date,
        recurring_schedule=payload.recurring_schedule,
        expiry_date=payload.expiry_date,
        tolerance_threshold=payload.tolerance_threshold,
        severity=payload.severity,
        is_mandatory=payload.is_mandatory,
        origin_type=payload.origin_type,
        source_document_ref=payload.source_document_ref,
        provenance=payload.provenance,
        extraction_run_id=payload.extraction_run_id,
        extraction_candidate_id=payload.extraction_candidate_id,
        supersedes_obligation_id=payload.supersedes_obligation_id,
    )
    return make_response(obl.model_dump(mode="json"))


@router.get("/obligations/{obligation_id}")
def api_get_obligation(
    obligation_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    obl = svc.get_obligation(actor=current_user, obligation_id=obligation_id)
    return make_response(obl.model_dump(mode="json"))


@router.post("/obligations/{obligation_id}/review")
def api_review_obligation(
    obligation_id: str,
    payload: ReviewObligationRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    obl = svc.review_obligation(
        actor=current_user,
        obligation_id=obligation_id,
        decision=payload.decision,
        rationale=payload.rationale,
        evidence_references=payload.evidence_references,
    )
    return make_response(obl.model_dump(mode="json"))


@router.post("/obligations/{obligation_id}/correct")
def api_correct_obligation(
    obligation_id: str,
    payload: CorrectObligationRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    obl = svc.correct_obligation(
        actor=current_user,
        obligation_id=obligation_id,
        corrections=payload.corrections,
        reason=payload.reason,
    )
    return make_response(obl.model_dump(mode="json"))


@router.post("/obligations/{obligation_id}/transition")
def api_transition_obligation(
    obligation_id: str,
    payload: TransitionObligationRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    obl = svc.transition_obligation(
        actor=current_user,
        obligation_id=obligation_id,
        target_state=payload.target_state,
        reason=payload.reason,
        comments=payload.comments,
        as_of_date=payload.as_of_date,
        superseded_by_obligation_id=payload.superseded_by_obligation_id,
        evidence_references=payload.evidence_references,
    )
    return make_response(obl.model_dump(mode="json"))


@router.get("/obligations/{obligation_id}/history")
def api_obligation_history(
    obligation_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_obligation_history(actor=current_user, obligation_id=obligation_id)
    return make_response([t.model_dump(mode="json") for t in items])


# ── Clauses, Conflicts & Evidence ────────────────────────────────────────────


@router.get("/contracts/{contract_id}/clauses")
def api_list_clauses(
    contract_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    items = svc.list_clauses(actor=current_user, contract_id=contract_id)
    return make_response([c.model_dump(mode="json") for c in items])


@router.post("/contracts/{contract_id}/clauses", status_code=201)
def api_register_clause(
    contract_id: str,
    payload: RegisterClauseRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    cls = svc.register_clause(
        actor=current_user,
        contract_id=contract_id,
        contract_version_id=payload.contract_version_id,
        clause_ref=payload.clause_ref,
        clause_category=payload.clause_category,
        original_clause_text=payload.original_clause_text,
        normalized_terms=payload.normalized_terms,
        is_ambiguous=payload.is_ambiguous,
        ambiguity_note=payload.ambiguity_note,
        source_location=payload.source_location,
        extraction_run_id=payload.extraction_run_id,
    )
    return make_response(cls.model_dump(mode="json"))


@router.get("/clauses/{clause_id}")
def api_get_clause(
    clause_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    cls = svc.get_clause(actor=current_user, clause_id=clause_id)
    return make_response(cls.model_dump(mode="json"))


@router.post("/contracts/{contract_id}/conflicts/{conflict_id}/resolve")
def api_resolve_conflict(
    contract_id: str,
    conflict_id: str,
    payload: ResolveConflictRequest,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    cnf = svc.resolve_conflict(
        actor=current_user,
        contract_id=contract_id,
        conflict_id=conflict_id,
        winning_entity_id=payload.winning_entity_id,
        resolution_rationale=payload.resolution_rationale,
    )
    return make_response(cnf.model_dump(mode="json"))


@router.get("/contracts/{contract_id}/evidence")
def api_get_contract_evidence(
    contract_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    svc: ContractKnowledgeService = Depends(get_contract_knowledge_service),
):
    return make_response(
        svc.get_contract_evidence(actor=current_user, contract_id=contract_id)
    )
