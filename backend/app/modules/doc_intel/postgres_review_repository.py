"""Durable PostgreSQL SQLAlchemy Repository for Extraction Review (Phase 1, Task 8B).

Implements `ExtractionReviewRepository` over the 5 Migration 0009 tables:
  - document_extraction_runs
  - document_extracted_facts
  - document_obligation_candidates
  - document_fact_corrections
  - document_review_decisions

Guarantees:
  - Transaction-local PostgreSQL RLS compatibility (never bypasses RLS).
  - Row-level `SELECT ... FOR UPDATE` locking on mutating reads to prevent duplicate
    review decisions under concurrent requests.
  - Real append-only `audit_logs` persistence via `write_audit_log`.
  - Real `obligations` promotion with composite FK integrity when promoting an approved
    obligation candidate.
  - Zero exposure of internal object storage keys or credentials.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.doc_intel_persistence import (
    DocumentExtractedFact,
    DocumentExtractionRun,
    DocumentFactCorrection,
    DocumentObligationCandidate,
    DocumentReviewDecision,
)
from app.models.entities import AuditLog, Obligation
from app.modules.doc_intel.extraction_schemas import (
    ContractAuthorityStatus,
    EvidenceReference,
    FieldExtractionStatus,
    FieldValidationStatus,
)
from app.modules.doc_intel.review_schemas import (
    CorrectionApprovalStatus,
    ExtractionAuditEventDTO,
    HumanCorrectionDTO,
    ObligationReviewStatus,
    PersistedExtractedFactDTO,
    PersistedExtractionRunDTO,
    PersistedObligationCandidateDTO,
    PersistedValidationSummaryDTO,
    ReviewDecisionRecordDTO,
    ReviewDecisionStatus,
)


def _as_uuid(val: str, field_name: str = "id") -> UUID:
    try:
        return UUID(str(val))
    except (ValueError, TypeError) as exc:
        raise ApiException(
            status_code=404,
            code="INVALID_IDENTIFIER",
            message=f"Invalid UUID for {field_name}.",
        ) from exc


def _parse_iso(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _to_run_dto(row: DocumentExtractionRun) -> PersistedExtractionRunDTO:
    return PersistedExtractionRunDTO(
        run_id=str(row.id),
        tenant_id=str(row.organization_id),
        document_id=str(row.document_id),
        document_name=row.document_name,
        document_version=row.document_version,
        document_checksum=row.document_checksum,
        document_preview_excerpt=row.document_preview_excerpt,
        classification_category=row.classification_category,
        classification_confidence=float(row.classification_confidence),
        classification_method=row.classification_method,
        extraction_status=row.extraction_status,  # type: ignore[arg-type]
        parser_name=row.parser_name,
        parser_version=row.parser_version,
        ocr_engine=row.ocr_engine,
        ocr_version=row.ocr_version,
        model_name=row.model_name,
        model_version=row.model_version,
        prompt_version=row.prompt_version,
        schema_version=row.schema_version,
        extracted_at=row.extracted_at.isoformat(),
        validation_summary=PersistedValidationSummaryDTO.model_validate(row.validation_summary),
        processing_errors=list(row.processing_errors or []),
        prompt_injection_detected=bool(row.prompt_injection_detected),
        review_status=ReviewDecisionStatus(row.review_status),
        fact_count=int(row.fact_count),
        pending_fact_count=int(row.pending_fact_count),
        obligation_candidate_count=int(row.obligation_candidate_count),
    )


def _to_fact_dto(row: DocumentExtractedFact) -> PersistedExtractedFactDTO:
    return PersistedExtractedFactDTO(
        fact_id=str(row.id),
        run_id=str(row.extraction_run_id),
        tenant_id=str(row.organization_id),
        document_id=str(row.document_id),
        field_name=row.field_name,
        original_extracted_value=row.original_extracted_value,
        original_normalized_value=row.original_normalized_value,
        effective_value=row.effective_value,
        active_correction_id=str(row.active_correction_id) if row.active_correction_id else None,
        data_type=row.data_type,
        confidence=float(row.confidence),
        extraction_status=FieldExtractionStatus(row.extraction_status),
        validation_status=FieldValidationStatus(row.validation_status),
        evidence=EvidenceReference.model_validate(row.evidence_reference) if row.evidence_reference else None,
        reviewer_status=ReviewDecisionStatus(row.reviewer_status),
        last_reviewed_by_id=str(row.last_reviewed_by_id) if row.last_reviewed_by_id else None,
        last_reviewed_by_name=row.last_reviewed_by_name,
        last_reviewed_at=row.last_reviewed_at.isoformat() if row.last_reviewed_at else None,
        last_submitted_correction_by_id=str(row.last_submitted_correction_by_id)
        if row.last_submitted_correction_by_id
        else None,
    )


def _to_obligation_dto(row: DocumentObligationCandidate) -> PersistedObligationCandidateDTO:
    return PersistedObligationCandidateDTO(
        candidate_id=str(row.id),
        run_id=str(row.extraction_run_id),
        tenant_id=str(row.organization_id),
        document_id=str(row.document_id),
        contract_id=str(row.contract_id) if row.contract_id else None,
        contract_version_id=str(row.contract_version_id) if row.contract_version_id else None,
        authority_status=ContractAuthorityStatus(row.authority_status),
        category=row.category,
        clause_reference=row.clause_reference,
        summary=row.summary,
        responsible_party=row.responsible_party,
        threshold_or_target=row.threshold_or_target,
        penalty_or_remedy=row.penalty_or_remedy,
        confidence=float(row.confidence),
        evidence=EvidenceReference.model_validate(row.evidence_reference) if row.evidence_reference else None,
        review_status=ObligationReviewStatus(row.review_status),
        reviewed_by_id=str(row.reviewed_by_id) if row.reviewed_by_id else None,
        reviewed_by_name=row.reviewed_by_name,
        reviewed_at=row.reviewed_at.isoformat() if row.reviewed_at else None,
        promoted_obligation_id=str(row.promoted_obligation_id) if row.promoted_obligation_id else None,
        escalation_reason=row.escalation_reason,
    )


def _to_correction_dto(row: DocumentFactCorrection) -> HumanCorrectionDTO:
    return HumanCorrectionDTO(
        correction_id=str(row.id),
        tenant_id=str(row.organization_id),
        run_id=str(row.extraction_run_id),
        fact_id=str(row.fact_id),
        document_id=str(row.document_id),
        field_name=row.field_name,
        original_value=row.original_value,
        corrected_value=row.corrected_value,
        reviewer_id=str(row.reviewer_id),
        reviewer_name=row.reviewer_name,
        reviewer_role=row.reviewer_role,
        reason=row.reason,
        submitted_at=row.submitted_at.isoformat(),
        approval_status=CorrectionApprovalStatus(row.approval_status),
        approved_by_id=str(row.approved_by_id) if row.approved_by_id else None,
        approved_by_name=row.approved_by_name,
        approved_at=row.approved_at.isoformat() if row.approved_at else None,
        approval_note=row.approval_note,
        audit_reference=row.audit_reference,
    )


def _to_decision_dto(row: DocumentReviewDecision) -> ReviewDecisionRecordDTO:
    return ReviewDecisionRecordDTO(
        decision_id=str(row.id),
        tenant_id=str(row.organization_id),
        target_type=row.target_type,  # type: ignore[arg-type]
        target_id=str(row.target_id),
        previous_status=row.previous_status,
        new_status=row.new_status,
        actor_id=str(row.actor_id),
        actor_name=row.actor_name,
        actor_role=row.actor_role,
        reason=row.reason,
        decided_at=row.decided_at.isoformat(),
        audit_reference=row.audit_reference,
    )


class PostgresExtractionReviewRepository:
    """Durable PostgreSQL repository with row locking, RLS compatibility, and AuditLog writes."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def save_run(self, run: PersistedExtractionRunDTO) -> None:
        org_id = _as_uuid(run.tenant_id, "tenant_id")
        run_id = _as_uuid(run.run_id, "run_id")
        existing = self.db.execute(
            select(DocumentExtractionRun).where(
                DocumentExtractionRun.organization_id == org_id,
                DocumentExtractionRun.id == run_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            row = DocumentExtractionRun(
                id=run_id,
                organization_id=org_id,
                document_id=_as_uuid(run.document_id, "document_id"),
                document_name=run.document_name,
                document_version=run.document_version,
                document_checksum=run.document_checksum,
                document_preview_excerpt=run.document_preview_excerpt,
                classification_category=run.classification_category,
                classification_confidence=run.classification_confidence,
                classification_method=run.classification_method,
                extraction_status=run.extraction_status,
                parser_name=run.parser_name,
                parser_version=run.parser_version,
                ocr_engine=run.ocr_engine,
                ocr_version=run.ocr_version,
                model_name=run.model_name,
                model_version=run.model_version,
                prompt_version=run.prompt_version,
                schema_version=run.schema_version,
                extracted_at=_parse_iso(run.extracted_at) or datetime.now(timezone.utc),
                validation_summary=run.validation_summary.model_dump(mode="json"),
                processing_errors=list(run.processing_errors),
                prompt_injection_detected=run.prompt_injection_detected,
                review_status=run.review_status.value,
                fact_count=run.fact_count,
                pending_fact_count=run.pending_fact_count,
                obligation_candidate_count=run.obligation_candidate_count,
            )
            self.db.add(row)
        else:
            existing.review_status = run.review_status.value
            existing.fact_count = run.fact_count
            existing.pending_fact_count = run.pending_fact_count
            existing.obligation_candidate_count = run.obligation_candidate_count
        self.db.flush()

    def get_run(self, *, tenant_id: str, run_id: str) -> Optional[PersistedExtractionRunDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        rid = _as_uuid(run_id, "run_id")
        stmt = (
            select(DocumentExtractionRun)
            .where(
                DocumentExtractionRun.organization_id == org_id,
                DocumentExtractionRun.id == rid,
            )
            .with_for_update()
        )
        row = self.db.execute(stmt).scalar_one_or_none()
        return _to_run_dto(row) if row is not None else None

    def list_runs(
        self,
        *,
        tenant_id: str,
        document_id: Optional[str] = None,
        review_status: Optional[ReviewDecisionStatus] = None,
    ) -> list[PersistedExtractionRunDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        stmt = select(DocumentExtractionRun).where(DocumentExtractionRun.organization_id == org_id)
        if document_id:
            stmt = stmt.where(DocumentExtractionRun.document_id == _as_uuid(document_id, "document_id"))
        if review_status:
            stmt = stmt.where(DocumentExtractionRun.review_status == review_status.value)
        stmt = stmt.order_by(DocumentExtractionRun.extracted_at.desc())
        rows = self.db.execute(stmt).scalars().all()
        return [_to_run_dto(r) for r in rows]

    def save_fact(self, fact: PersistedExtractedFactDTO) -> None:
        org_id = _as_uuid(fact.tenant_id, "tenant_id")
        fid = _as_uuid(fact.fact_id, "fact_id")
        existing = self.db.execute(
            select(DocumentExtractedFact).where(
                DocumentExtractedFact.organization_id == org_id,
                DocumentExtractedFact.id == fid,
            )
        ).scalar_one_or_none()
        if existing is None:
            row = DocumentExtractedFact(
                id=fid,
                organization_id=org_id,
                extraction_run_id=_as_uuid(fact.run_id, "run_id"),
                document_id=_as_uuid(fact.document_id, "document_id"),
                field_name=fact.field_name,
                original_extracted_value=fact.original_extracted_value,
                original_normalized_value=fact.original_normalized_value,
                effective_value=fact.effective_value,
                active_correction_id=_as_uuid(fact.active_correction_id, "active_correction_id")
                if fact.active_correction_id
                else None,
                data_type=fact.data_type,
                confidence=fact.confidence,
                extraction_status=fact.extraction_status.value,
                validation_status=fact.validation_status.value,
                evidence_reference=fact.evidence.model_dump(mode="json") if fact.evidence else None,
                reviewer_status=fact.reviewer_status.value,
                last_reviewed_by_id=_as_uuid(fact.last_reviewed_by_id, "last_reviewed_by_id")
                if fact.last_reviewed_by_id
                else None,
                last_reviewed_by_name=fact.last_reviewed_by_name,
                last_reviewed_at=_parse_iso(fact.last_reviewed_at),
                last_submitted_correction_by_id=_as_uuid(
                    fact.last_submitted_correction_by_id, "last_submitted_correction_by_id"
                )
                if fact.last_submitted_correction_by_id
                else None,
            )
            self.db.add(row)
        else:
            # Update ONLY mutable review/effective columns; original AI fields stay untouched
            existing.effective_value = fact.effective_value
            existing.active_correction_id = (
                _as_uuid(fact.active_correction_id, "active_correction_id")
                if fact.active_correction_id
                else None
            )
            existing.validation_status = fact.validation_status.value
            existing.reviewer_status = fact.reviewer_status.value
            existing.last_reviewed_by_id = (
                _as_uuid(fact.last_reviewed_by_id, "last_reviewed_by_id")
                if fact.last_reviewed_by_id
                else None
            )
            existing.last_reviewed_by_name = fact.last_reviewed_by_name
            existing.last_reviewed_at = _parse_iso(fact.last_reviewed_at)
            existing.last_submitted_correction_by_id = (
                _as_uuid(fact.last_submitted_correction_by_id, "last_submitted_correction_by_id")
                if fact.last_submitted_correction_by_id
                else None
            )
        self.db.flush()

    def get_fact(self, *, tenant_id: str, fact_id: str) -> Optional[PersistedExtractedFactDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        fid = _as_uuid(fact_id, "fact_id")
        stmt = (
            select(DocumentExtractedFact)
            .where(
                DocumentExtractedFact.organization_id == org_id,
                DocumentExtractedFact.id == fid,
            )
            .with_for_update()
        )
        row = self.db.execute(stmt).scalar_one_or_none()
        return _to_fact_dto(row) if row is not None else None

    def list_facts(self, *, tenant_id: str, run_id: str) -> list[PersistedExtractedFactDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        rid = _as_uuid(run_id, "run_id")
        rows = (
            self.db.execute(
                select(DocumentExtractedFact)
                .where(
                    DocumentExtractedFact.organization_id == org_id,
                    DocumentExtractedFact.extraction_run_id == rid,
                )
                .order_by(DocumentExtractedFact.field_name.asc())
            )
            .scalars()
            .all()
        )
        return [_to_fact_dto(r) for r in rows]

    def save_obligation(self, obligation: PersistedObligationCandidateDTO) -> None:
        org_id = _as_uuid(obligation.tenant_id, "tenant_id")
        oid = _as_uuid(obligation.candidate_id, "candidate_id")
        existing = self.db.execute(
            select(DocumentObligationCandidate).where(
                DocumentObligationCandidate.organization_id == org_id,
                DocumentObligationCandidate.id == oid,
            )
        ).scalar_one_or_none()
        if existing is None:
            row = DocumentObligationCandidate(
                id=oid,
                organization_id=org_id,
                extraction_run_id=_as_uuid(obligation.run_id, "run_id"),
                document_id=_as_uuid(obligation.document_id, "document_id"),
                contract_id=_as_uuid(obligation.contract_id, "contract_id")
                if obligation.contract_id
                else None,
                contract_version_id=_as_uuid(obligation.contract_version_id, "contract_version_id")
                if obligation.contract_version_id
                else None,
                authority_status=obligation.authority_status.value,
                category=obligation.category,
                clause_reference=obligation.clause_reference,
                summary=obligation.summary,
                responsible_party=obligation.responsible_party,
                threshold_or_target=obligation.threshold_or_target,
                penalty_or_remedy=obligation.penalty_or_remedy,
                confidence=obligation.confidence,
                evidence_reference=obligation.evidence.model_dump(mode="json")
                if obligation.evidence
                else None,
                review_status=obligation.review_status.value,
                reviewed_by_id=_as_uuid(obligation.reviewed_by_id, "reviewed_by_id")
                if obligation.reviewed_by_id
                else None,
                reviewed_by_name=obligation.reviewed_by_name,
                reviewed_at=_parse_iso(obligation.reviewed_at),
                promoted_obligation_id=_as_uuid(obligation.promoted_obligation_id, "promoted_obligation_id")
                if obligation.promoted_obligation_id
                else None,
                escalation_reason=obligation.escalation_reason,
            )
            self.db.add(row)
        else:
            existing.contract_id = (
                _as_uuid(obligation.contract_id, "contract_id") if obligation.contract_id else None
            )
            existing.contract_version_id = (
                _as_uuid(obligation.contract_version_id, "contract_version_id")
                if obligation.contract_version_id
                else None
            )
            existing.review_status = obligation.review_status.value
            existing.reviewed_by_id = (
                _as_uuid(obligation.reviewed_by_id, "reviewed_by_id")
                if obligation.reviewed_by_id
                else None
            )
            existing.reviewed_by_name = obligation.reviewed_by_name
            existing.reviewed_at = _parse_iso(obligation.reviewed_at)
            existing.promoted_obligation_id = (
                _as_uuid(obligation.promoted_obligation_id, "promoted_obligation_id")
                if obligation.promoted_obligation_id
                else None
            )
            existing.escalation_reason = obligation.escalation_reason
        self.db.flush()

    def get_obligation(
        self, *, tenant_id: str, obligation_id: str
    ) -> Optional[PersistedObligationCandidateDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        oid = _as_uuid(obligation_id, "obligation_id")
        stmt = (
            select(DocumentObligationCandidate)
            .where(
                DocumentObligationCandidate.organization_id == org_id,
                DocumentObligationCandidate.id == oid,
            )
            .with_for_update()
        )
        row = self.db.execute(stmt).scalar_one_or_none()
        return _to_obligation_dto(row) if row is not None else None

    def list_obligations(
        self, *, tenant_id: str, run_id: str
    ) -> list[PersistedObligationCandidateDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        rid = _as_uuid(run_id, "run_id")
        rows = (
            self.db.execute(
                select(DocumentObligationCandidate).where(
                    DocumentObligationCandidate.organization_id == org_id,
                    DocumentObligationCandidate.extraction_run_id == rid,
                )
            )
            .scalars()
            .all()
        )
        return [_to_obligation_dto(r) for r in rows]

    def create_promoted_obligation(
        self,
        *,
        tenant_id: str,
        candidate: PersistedObligationCandidateDTO,
        actor: CurrentUser,
        contract_id: Optional[str],
        contract_version_id: Optional[str],
    ) -> str:
        """Create the authoritative `obligations` record with composite FK integrity."""
        if not contract_id:
            raise ApiException(
                status_code=422,
                code="CONTRACT_LINK_REQUIRED_FOR_PROMOTION",
                message="A valid contract_id is required to promote an obligation candidate into authoritative obligations.",
            )
        org_id = _as_uuid(tenant_id, "tenant_id")
        ctr_uuid = _as_uuid(contract_id, "contract_id")
        ver_uuid = _as_uuid(contract_version_id, "contract_version_id") if contract_version_id else None

        # Unified Task 8B + Task 13B path: when Migration 0013 is present, prevent duplicate
        # promotion and persist full lifecycle + transition ledger atomically.
        from sqlalchemy import inspect as sa_inspect, text as sa_text
        import json as _json

        if sa_inspect(self.db.get_bind()).has_table("obligation_state_transitions"):
            existing = self.db.execute(
                sa_text(
                    "SELECT id FROM public.obligations "
                    "WHERE organization_id = :org_id AND extraction_candidate_id = :cand_id "
                    "FOR UPDATE"
                ),
                {"org_id": org_id, "cand_id": candidate.candidate_id},
            ).fetchone()
            if existing is not None:
                raise ApiException(
                    status_code=409,
                    code="DUPLICATE_OBLIGATION_PROMOTION",
                    message=f"Extraction candidate '{candidate.candidate_id}' has already been promoted to an authoritative obligation.",
                )

            new_ob_id = uuid4()
            now_dt = datetime.now(timezone.utc)
            prov_payload = [
                {
                    "source_system": "DocIntel",
                    "source_record_id": candidate.candidate_id,
                    "document_id": candidate.document_id,
                    "extraction_run_id": candidate.run_id,
                    "excerpt": candidate.clause_reference or candidate.summary,
                }
            ]
            self.db.execute(
                sa_text(
                    """
                    INSERT INTO public.obligations (
                        id, organization_id, contract_id, contract_version_id,
                        clause_ref, title, category, threshold, actual_performance,
                        verification_frequency, financial_penalty_rule, activation_state,
                        compliance_status, estimated_exposure, verified_by_id, verified_by_name,
                        verified_at, lifecycle_state, authority_status, review_status,
                        origin_type, responsible_party, beneficiary, expected_action,
                        description, source_document_ref, extraction_run_id,
                        extraction_candidate_id, provenance_json, approval_rationale, updated_at
                    ) VALUES (
                        :id, :org_id, :ctr_id, :ver_id,
                        :clause_ref, :title, :category, :threshold, 'Pending baseline',
                        'Monthly', :penalty, 'VERIFIED_ACTIVE',
                        'Active — Verified', 0.0000, :ver_by_id, :ver_by_name,
                        :ver_at, 'APPROVED', 'AUTHORITATIVE', 'APPROVED',
                        'AI_EXTRACTED', :resp_party, 'Buyer', :exp_action,
                        :desc, :doc_ref, :run_id,
                        :cand_id, CAST(:prov_json AS jsonb),
                        'Promoted via unified Task 8B/13B human review gate.', :ver_at
                    )
                    """
                ),
                {
                    "id": new_ob_id,
                    "org_id": org_id,
                    "ctr_id": ctr_uuid,
                    "ver_id": ver_uuid,
                    "clause_ref": (candidate.clause_reference or candidate.category)[:64],
                    "title": candidate.summary[:255],
                    "category": candidate.category[:100],
                    "threshold": (candidate.threshold_or_target or "Contractual requirement")[:255],
                    "penalty": candidate.penalty_or_remedy or "",
                    "ver_by_id": actor.id,
                    "ver_by_name": actor.full_name,
                    "ver_at": now_dt,
                    "resp_party": (candidate.responsible_party or "Supplier")[:160],
                    "exp_action": candidate.threshold_or_target or candidate.summary,
                    "desc": candidate.summary,
                    "doc_ref": candidate.document_id,
                    "run_id": candidate.run_id,
                    "cand_id": candidate.candidate_id,
                    "prov_json": _json.dumps(prov_payload),
                },
            )
            self.db.execute(
                sa_text(
                    """
                    INSERT INTO public.obligation_state_transitions (
                        id, organization_id, obligation_id, previous_state, new_state,
                        actor_id, actor_role, reason, comments, evidence_references_json, created_at
                    ) VALUES (
                        :tid, :org_id, :obl_id, 'PENDING_REVIEW', 'APPROVED',
                        :actor_id, :actor_role, 'Promoted via Task 8B Extraction Review gate.',
                        '', CAST(:prov_json AS jsonb), :ts
                    )
                    """
                ),
                {
                    "tid": uuid4(),
                    "org_id": org_id,
                    "obl_id": new_ob_id,
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "prov_json": _json.dumps(prov_payload),
                    "ts": now_dt,
                },
            )
            self.db.flush()
            return str(new_ob_id)

        new_ob_id = uuid4()
        ob_row = Obligation(
            id=new_ob_id,
            organization_id=org_id,
            contract_id=ctr_uuid,
            contract_version_id=ver_uuid,
            clause_ref=(candidate.clause_reference or candidate.category)[:64],
            title=candidate.summary[:255],
            category=candidate.category[:100],
            threshold=(candidate.threshold_or_target or "Contractual requirement")[:255],
            financial_penalty_rule=candidate.penalty_or_remedy or "",
            activation_state="VERIFIED_ACTIVE",
            compliance_status="Active — Verified",
            verified_by_id=actor.id,
            verified_by_name=actor.full_name,
            verified_at=datetime.now(timezone.utc),
        )
        self.db.add(ob_row)
        self.db.flush()
        return str(new_ob_id)

    def append_correction(self, correction: HumanCorrectionDTO) -> None:
        row = DocumentFactCorrection(
            id=_as_uuid(correction.correction_id, "correction_id"),
            organization_id=_as_uuid(correction.tenant_id, "tenant_id"),
            extraction_run_id=_as_uuid(correction.run_id, "run_id"),
            fact_id=_as_uuid(correction.fact_id, "fact_id"),
            document_id=_as_uuid(correction.document_id, "document_id"),
            field_name=correction.field_name,
            original_value=correction.original_value,
            corrected_value=correction.corrected_value,
            reviewer_id=_as_uuid(correction.reviewer_id, "reviewer_id"),
            reviewer_name=correction.reviewer_name,
            reviewer_role=correction.reviewer_role,
            reason=correction.reason,
            submitted_at=_parse_iso(correction.submitted_at) or datetime.now(timezone.utc),
            approval_status=correction.approval_status.value,
            approved_by_id=_as_uuid(correction.approved_by_id, "approved_by_id")
            if correction.approved_by_id
            else None,
            approved_by_name=correction.approved_by_name,
            approved_at=_parse_iso(correction.approved_at),
            approval_note=correction.approval_note,
            audit_reference=correction.audit_reference,
        )
        self.db.add(row)
        self.db.flush()

    def get_correction(
        self, *, tenant_id: str, correction_id: str
    ) -> Optional[HumanCorrectionDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        cid = _as_uuid(correction_id, "correction_id")
        stmt = (
            select(DocumentFactCorrection)
            .where(
                DocumentFactCorrection.organization_id == org_id,
                DocumentFactCorrection.id == cid,
            )
            .with_for_update()
        )
        row = self.db.execute(stmt).scalar_one_or_none()
        return _to_correction_dto(row) if row is not None else None

    def update_correction_approval(self, correction: HumanCorrectionDTO) -> None:
        org_id = _as_uuid(correction.tenant_id, "tenant_id")
        cid = _as_uuid(correction.correction_id, "correction_id")
        row = self.db.execute(
            select(DocumentFactCorrection)
            .where(
                DocumentFactCorrection.organization_id == org_id,
                DocumentFactCorrection.id == cid,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            raise ApiException(status_code=404, code="CORRECTION_NOT_FOUND", message="Correction not found.")
        if row.approval_status != CorrectionApprovalStatus.PENDING_APPROVAL.value:
            raise ApiException(
                status_code=409,
                code="CORRECTION_ALREADY_DECIDED",
                message="Correction approval decision is immutable once finalized.",
            )
        row.approval_status = correction.approval_status.value
        row.approved_by_id = (
            _as_uuid(correction.approved_by_id, "approved_by_id")
            if correction.approved_by_id
            else None
        )
        row.approved_by_name = correction.approved_by_name
        row.approved_at = _parse_iso(correction.approved_at)
        row.approval_note = correction.approval_note
        self.db.flush()

    def list_corrections_for_fact(
        self, *, tenant_id: str, fact_id: str
    ) -> list[HumanCorrectionDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        fid = _as_uuid(fact_id, "fact_id")
        rows = (
            self.db.execute(
                select(DocumentFactCorrection)
                .where(
                    DocumentFactCorrection.organization_id == org_id,
                    DocumentFactCorrection.fact_id == fid,
                )
                .order_by(DocumentFactCorrection.submitted_at.asc())
            )
            .scalars()
            .all()
        )
        return [_to_correction_dto(r) for r in rows]

    def list_corrections_for_run(
        self, *, tenant_id: str, run_id: str
    ) -> list[HumanCorrectionDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        rid = _as_uuid(run_id, "run_id")
        rows = (
            self.db.execute(
                select(DocumentFactCorrection)
                .where(
                    DocumentFactCorrection.organization_id == org_id,
                    DocumentFactCorrection.extraction_run_id == rid,
                )
                .order_by(DocumentFactCorrection.submitted_at.asc())
            )
            .scalars()
            .all()
        )
        return [_to_correction_dto(r) for r in rows]

    def append_decision(self, decision: ReviewDecisionRecordDTO) -> None:
        row = DocumentReviewDecision(
            id=_as_uuid(decision.decision_id, "decision_id"),
            organization_id=_as_uuid(decision.tenant_id, "tenant_id"),
            target_type=decision.target_type,
            target_id=_as_uuid(decision.target_id, "target_id"),
            previous_status=decision.previous_status,
            new_status=decision.new_status,
            actor_id=_as_uuid(decision.actor_id, "actor_id"),
            actor_name=decision.actor_name,
            actor_role=decision.actor_role,
            reason=decision.reason,
            decided_at=_parse_iso(decision.decided_at) or datetime.now(timezone.utc),
            audit_reference=decision.audit_reference,
        )
        self.db.add(row)
        self.db.flush()

    def list_decisions_for_run(
        self, *, tenant_id: str, run_id: str, fact_ids: set[str], obligation_ids: set[str]
    ) -> list[ReviewDecisionRecordDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        rid = _as_uuid(run_id, "run_id")
        corr_ids = {
            c.correction_id
            for c in self.list_corrections_for_run(tenant_id=tenant_id, run_id=run_id)
        }
        target_uuids = {rid}
        for raw in fact_ids | obligation_ids | corr_ids:
            try:
                target_uuids.add(UUID(str(raw)))
            except ValueError:
                pass
        rows = (
            self.db.execute(
                select(DocumentReviewDecision)
                .where(
                    DocumentReviewDecision.organization_id == org_id,
                    DocumentReviewDecision.target_id.in_(target_uuids),
                )
                .order_by(DocumentReviewDecision.decided_at.asc())
            )
            .scalars()
            .all()
        )
        return [_to_decision_dto(r) for r in rows]

    def append_audit(self, event: ExtractionAuditEventDTO) -> None:
        org_id = _as_uuid(event.tenant_id, "tenant_id")
        actor_uuid = _as_uuid(event.actor_id, "actor_id")
        entry = AuditLog(
            organization_id=org_id,
            actor_id=actor_uuid,
            actor_name=event.actor_name,
            actor_role=event.actor_role,
            module=event.module,
            action=event.action,
            entity_type=event.entity_type,
            entity_ref=event.entity_id,
            plant="Global",
            outcome="Success" if event.outcome == "SUCCESS" else event.outcome.title(),
            details=event.details,
            request_id=event.audit_id,
        )
        self.db.add(entry)
        self.db.flush()

    def list_audits(self, *, tenant_id: str) -> list[ExtractionAuditEventDTO]:
        org_id = _as_uuid(tenant_id, "tenant_id")
        rows = (
            self.db.execute(
                select(AuditLog)
                .where(
                    AuditLog.organization_id == org_id,
                    AuditLog.module == "DOCUMENT_INTELLIGENCE",
                )
                .order_by(AuditLog.created_at.asc())
            )
            .scalars()
            .all()
        )
        return [
            ExtractionAuditEventDTO(
                audit_id=r.request_id,
                tenant_id=str(r.organization_id),
                actor_id=str(r.actor_id) if r.actor_id else "",
                actor_name=r.actor_name,
                actor_role=r.actor_role,
                module=r.module,
                action=r.action,
                entity_type=r.entity_type,
                entity_id=r.entity_ref,
                outcome="SUCCESS" if r.outcome.upper() == "SUCCESS" else "DENIED",
                details=r.details,
                created_at=r.created_at.isoformat(),
            )
            for r in rows
        ]
