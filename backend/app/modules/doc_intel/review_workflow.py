"""Service-Level Extraction Persistence, Review Workflow FSM & SoD Guards (Phase 1, Task 8).

Implements the complete human-review state machine, immutable correction history,
contract obligation promotion gate, tenant isolation, RBAC, and Separation of Duties
without requiring Migration 0009 to be applied yet.

Once Migration 0009 (`0009_document_extraction_history`) is approved and applied,
a PostgreSQL SQLAlchemy implementation of `ExtractionReviewRepository` can be swapped
in behind the exact same service interface.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional, Protocol
from uuid import uuid4

from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.modules.doc_intel.extraction_engine import ExtractionRunRecord
from app.modules.doc_intel.extraction_schemas import (
    ContractAuthorityStatus,
    EvidenceReference,
    FieldExtractionStatus,
    FieldValidationStatus,
)
from app.modules.doc_intel.review_schemas import (
    CorrectionApprovalStatus,
    ExtractionAuditEventDTO,
    ExtractionRunDetailResponseDTO,
    HumanCorrectionDTO,
    ObligationReviewStatus,
    PendingDocumentReviewSummaryDTO,
    PersistedExtractedFactDTO,
    PersistedExtractionRunDTO,
    PersistedObligationCandidateDTO,
    PersistedValidationSummaryDTO,
    ReviewDecisionRecordDTO,
    ReviewDecisionStatus,
)

# ── Explicit Review Workflow State Machine ───────────────────────────────────

ALLOWED_REVIEW_TRANSITIONS: dict[ReviewDecisionStatus, set[ReviewDecisionStatus]] = {
    ReviewDecisionStatus.PENDING_REVIEW: {
        ReviewDecisionStatus.APPROVED,
        ReviewDecisionStatus.REJECTED,
        ReviewDecisionStatus.NEEDS_CORRECTION,
        ReviewDecisionStatus.ESCALATED,
    },
    ReviewDecisionStatus.NEEDS_CORRECTION: {
        ReviewDecisionStatus.PENDING_REVIEW,
        ReviewDecisionStatus.ESCALATED,
    },
    ReviewDecisionStatus.ESCALATED: {
        ReviewDecisionStatus.APPROVED,
        ReviewDecisionStatus.REJECTED,
        ReviewDecisionStatus.NEEDS_CORRECTION,
    },
    ReviewDecisionStatus.APPROVED: set(),
    ReviewDecisionStatus.REJECTED: set(),
}

ALLOWED_OBLIGATION_TRANSITIONS: dict[ObligationReviewStatus, set[ObligationReviewStatus]] = {
    ObligationReviewStatus.PENDING_REVIEW: {
        ObligationReviewStatus.APPROVED_CANDIDATE,
        ObligationReviewStatus.REJECTED,
        ObligationReviewStatus.ESCALATED,
    },
    ObligationReviewStatus.ESCALATED: {
        ObligationReviewStatus.APPROVED_CANDIDATE,
        ObligationReviewStatus.REJECTED,
    },
    ObligationReviewStatus.APPROVED_CANDIDATE: {
        ObligationReviewStatus.PROMOTED_TO_OBLIGATION,
        ObligationReviewStatus.REJECTED,
    },
    ObligationReviewStatus.PROMOTED_TO_OBLIGATION: set(),
    ObligationReviewStatus.REJECTED: set(),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_review_transition(
    current: ReviewDecisionStatus, target: ReviewDecisionStatus
) -> None:
    if target not in ALLOWED_REVIEW_TRANSITIONS.get(current, set()):
        raise ApiException(
            status_code=409,
            code="INVALID_REVIEW_TRANSITION",
            message=f"Review status cannot transition from {current.value} to {target.value}.",
        )


def validate_obligation_transition(
    current: ObligationReviewStatus, target: ObligationReviewStatus
) -> None:
    if target not in ALLOWED_OBLIGATION_TRANSITIONS.get(current, set()):
        raise ApiException(
            status_code=409,
            code="INVALID_OBLIGATION_TRANSITION",
            message=f"Obligation review status cannot transition from {current.value} to {target.value}.",
        )


# ── Repository Protocol & In-Memory Implementation ───────────────────────────


class ExtractionReviewRepository(Protocol):
    def save_run(self, run: PersistedExtractionRunDTO) -> None: ...
    def get_run(self, *, tenant_id: str, run_id: str) -> Optional[PersistedExtractionRunDTO]: ...
    def list_runs(
        self,
        *,
        tenant_id: str,
        document_id: Optional[str] = None,
        review_status: Optional[ReviewDecisionStatus] = None,
    ) -> list[PersistedExtractionRunDTO]: ...
    def save_fact(self, fact: PersistedExtractedFactDTO) -> None: ...
    def get_fact(self, *, tenant_id: str, fact_id: str) -> Optional[PersistedExtractedFactDTO]: ...
    def list_facts(self, *, tenant_id: str, run_id: str) -> list[PersistedExtractedFactDTO]: ...
    def save_obligation(self, obligation: PersistedObligationCandidateDTO) -> None: ...
    def get_obligation(
        self, *, tenant_id: str, obligation_id: str
    ) -> Optional[PersistedObligationCandidateDTO]: ...
    def list_obligations(
        self, *, tenant_id: str, run_id: str
    ) -> list[PersistedObligationCandidateDTO]: ...
    def append_correction(self, correction: HumanCorrectionDTO) -> None: ...
    def get_correction(
        self, *, tenant_id: str, correction_id: str
    ) -> Optional[HumanCorrectionDTO]: ...
    def update_correction_approval(self, correction: HumanCorrectionDTO) -> None: ...
    def list_corrections_for_fact(
        self, *, tenant_id: str, fact_id: str
    ) -> list[HumanCorrectionDTO]: ...
    def list_corrections_for_run(
        self, *, tenant_id: str, run_id: str
    ) -> list[HumanCorrectionDTO]: ...
    def append_decision(self, decision: ReviewDecisionRecordDTO) -> None: ...
    def list_decisions_for_run(
        self, *, tenant_id: str, run_id: str, fact_ids: set[str], obligation_ids: set[str]
    ) -> list[ReviewDecisionRecordDTO]: ...
    def append_audit(self, event: ExtractionAuditEventDTO) -> None: ...
    def list_audits(self, *, tenant_id: str) -> list[ExtractionAuditEventDTO]: ...


class InMemoryExtractionReviewStore:
    """Tenant-isolated in-memory store for pre-migration operation and isolated tests."""

    def __init__(self) -> None:
        self._runs: dict[str, PersistedExtractionRunDTO] = {}
        self._facts: dict[str, PersistedExtractedFactDTO] = {}
        self._obligations: dict[str, PersistedObligationCandidateDTO] = {}
        self._corrections: dict[str, HumanCorrectionDTO] = {}
        self._decisions: list[ReviewDecisionRecordDTO] = []
        self._audits: list[ExtractionAuditEventDTO] = []

    def clear(self) -> None:
        self._runs.clear()
        self._facts.clear()
        self._obligations.clear()
        self._corrections.clear()
        self._decisions.clear()
        self._audits.clear()

    def save_run(self, run: PersistedExtractionRunDTO) -> None:
        self._runs[run.run_id] = run.model_copy(deep=True)

    def get_run(self, *, tenant_id: str, run_id: str) -> Optional[PersistedExtractionRunDTO]:
        run = self._runs.get(run_id)
        if run is None or run.tenant_id != tenant_id:
            return None
        return run.model_copy(deep=True)

    def list_runs(
        self,
        *,
        tenant_id: str,
        document_id: Optional[str] = None,
        review_status: Optional[ReviewDecisionStatus] = None,
    ) -> list[PersistedExtractionRunDTO]:
        items = [r.model_copy(deep=True) for r in self._runs.values() if r.tenant_id == tenant_id]
        if document_id:
            items = [r for r in items if r.document_id == document_id]
        if review_status:
            items = [r for r in items if r.review_status == review_status]
        items.sort(key=lambda r: r.extracted_at, reverse=True)
        return items

    def save_fact(self, fact: PersistedExtractedFactDTO) -> None:
        self._facts[fact.fact_id] = fact.model_copy(deep=True)

    def get_fact(self, *, tenant_id: str, fact_id: str) -> Optional[PersistedExtractedFactDTO]:
        fact = self._facts.get(fact_id)
        if fact is None or fact.tenant_id != tenant_id:
            return None
        return fact.model_copy(deep=True)

    def list_facts(self, *, tenant_id: str, run_id: str) -> list[PersistedExtractedFactDTO]:
        items = [
            f.model_copy(deep=True)
            for f in self._facts.values()
            if f.tenant_id == tenant_id and f.run_id == run_id
        ]
        items.sort(key=lambda f: f.field_name)
        return items

    def save_obligation(self, obligation: PersistedObligationCandidateDTO) -> None:
        self._obligations[obligation.candidate_id] = obligation.model_copy(deep=True)

    def get_obligation(
        self, *, tenant_id: str, obligation_id: str
    ) -> Optional[PersistedObligationCandidateDTO]:
        ob = self._obligations.get(obligation_id)
        if ob is None or ob.tenant_id != tenant_id:
            return None
        return ob.model_copy(deep=True)

    def list_obligations(
        self, *, tenant_id: str, run_id: str
    ) -> list[PersistedObligationCandidateDTO]:
        return [
            o.model_copy(deep=True)
            for o in self._obligations.values()
            if o.tenant_id == tenant_id and o.run_id == run_id
        ]

    def append_correction(self, correction: HumanCorrectionDTO) -> None:
        if correction.correction_id in self._corrections:
            raise ApiException(
                status_code=409,
                code="CORRECTION_IMMUTABLE",
                message="Correction records are append-only and cannot be overwritten.",
            )
        self._corrections[correction.correction_id] = correction.model_copy(deep=True)

    def get_correction(
        self, *, tenant_id: str, correction_id: str
    ) -> Optional[HumanCorrectionDTO]:
        corr = self._corrections.get(correction_id)
        if corr is None or corr.tenant_id != tenant_id:
            return None
        return corr.model_copy(deep=True)

    def update_correction_approval(self, correction: HumanCorrectionDTO) -> None:
        existing = self._corrections.get(correction.correction_id)
        if existing is None or existing.tenant_id != correction.tenant_id:
            raise ApiException(status_code=404, code="CORRECTION_NOT_FOUND", message="Correction not found.")
        if existing.approval_status != CorrectionApprovalStatus.PENDING_APPROVAL:
            raise ApiException(
                status_code=409,
                code="CORRECTION_ALREADY_DECIDED",
                message="Correction approval decision is immutable once finalized.",
            )
        # Preserve original_value, corrected_value, reason, reviewer_id immutably
        updated = existing.model_copy(
            update={
                "approval_status": correction.approval_status,
                "approved_by_id": correction.approved_by_id,
                "approved_by_name": correction.approved_by_name,
                "approved_at": correction.approved_at,
                "approval_note": correction.approval_note,
            }
        )
        self._corrections[correction.correction_id] = updated

    def list_corrections_for_fact(
        self, *, tenant_id: str, fact_id: str
    ) -> list[HumanCorrectionDTO]:
        items = [
            c.model_copy(deep=True)
            for c in self._corrections.values()
            if c.tenant_id == tenant_id and c.fact_id == fact_id
        ]
        items.sort(key=lambda c: c.submitted_at)
        return items

    def list_corrections_for_run(
        self, *, tenant_id: str, run_id: str
    ) -> list[HumanCorrectionDTO]:
        items = [
            c.model_copy(deep=True)
            for c in self._corrections.values()
            if c.tenant_id == tenant_id and c.run_id == run_id
        ]
        items.sort(key=lambda c: c.submitted_at)
        return items

    def append_decision(self, decision: ReviewDecisionRecordDTO) -> None:
        self._decisions.append(decision.model_copy(deep=True))

    def list_decisions_for_run(
        self, *, tenant_id: str, run_id: str, fact_ids: set[str], obligation_ids: set[str]
    ) -> list[ReviewDecisionRecordDTO]:
        return [
            d.model_copy(deep=True)
            for d in self._decisions
            if d.tenant_id == tenant_id
            and (
                (d.target_type == "EXTRACTION_RUN" and d.target_id == run_id)
                or (d.target_type == "EXTRACTED_FACT" and d.target_id in fact_ids)
                or (d.target_type == "OBLIGATION_CANDIDATE" and d.target_id in obligation_ids)
                or (d.target_type == "CORRECTION" and d.target_id in {
                    c.correction_id for c in self._corrections.values() if c.run_id == run_id
                })
            )
        ]

    def append_audit(self, event: ExtractionAuditEventDTO) -> None:
        self._audits.append(event.model_copy(deep=True))

    def list_audits(self, *, tenant_id: str) -> list[ExtractionAuditEventDTO]:
        return [a.model_copy(deep=True) for a in self._audits if a.tenant_id == tenant_id]


# ── Serialization from Task 7 ExtractionRunRecord ────────────────────────────


def _flatten_extracted_fields(payload: dict[str, Any], prefix: str = "") -> list[tuple[str, dict[str, Any]]]:
    """Flatten Task 7 ExtractedField dicts (including line_items) into individual persistable facts."""
    results: list[tuple[str, dict[str, Any]]] = []
    for key, val in payload.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict) and "extraction_status" in val and "validation_status" in val:
            results.append((path, val))
        elif isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    results.extend(_flatten_extracted_fields(item, prefix=f"{path}[{idx}]"))
    return results


def _validate_evidence_reference(
    evidence_raw: Optional[dict[str, Any]], *, tenant_id: str, document_id: str, checksum: str
) -> Optional[EvidenceReference]:
    if not evidence_raw:
        return None
    ref = EvidenceReference.model_validate(evidence_raw)
    if ref.tenant_id != tenant_id:
        raise ApiException(
            status_code=403,
            code="CROSS_TENANT_EVIDENCE_REJECTED",
            message="Evidence reference tenant does not match extraction run tenant.",
        )
    if ref.document_id != document_id:
        raise ApiException(
            status_code=422,
            code="EVIDENCE_DOCUMENT_MISMATCH",
            message="Evidence reference document_id does not match extraction run document_id.",
        )
    if ref.sha256 != checksum:
        raise ApiException(
            status_code=422,
            code="EVIDENCE_CHECKSUM_MISMATCH",
            message="Evidence reference SHA-256 checksum does not match document checksum.",
        )
    return ref


# ── Human Review Service ─────────────────────────────────────────────────────


class ExtractionReviewService:
    """Authoritative service layer for Extraction Persistence & Human Review."""

    def __init__(self, repo: ExtractionReviewRepository) -> None:
        self.repo = repo

    def _audit(
        self,
        *,
        tenant_id: str,
        actor: CurrentUser,
        action: str,
        entity_type: str,
        entity_id: str,
        details: str,
        outcome: str = "SUCCESS",
    ) -> str:
        audit_id = f"aud_doc_{uuid4().hex[:12]}"
        self.repo.append_audit(
            ExtractionAuditEventDTO(
                audit_id=audit_id,
                tenant_id=tenant_id,
                actor_id=str(actor.id),
                actor_name=actor.full_name,
                actor_role=actor.role,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                outcome=outcome,  # type: ignore[arg-type]
                details=details,
                created_at=_now_iso(),
            )
        )
        return audit_id

    def _require_perm(self, actor: CurrentUser, permission: str) -> None:
        if not actor.has_permission(permission):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN",
                message=f"Role '{actor.role_label}' lacks required permission '{permission}'.",
            )

    def _recompute_run_counts_and_status(self, *, tenant_id: str, run_id: str) -> PersistedExtractionRunDTO:
        run = self.repo.get_run(tenant_id=tenant_id, run_id=run_id)
        if run is None:
            raise ApiException(status_code=404, code="EXTRACTION_RUN_NOT_FOUND", message="Extraction run not found.")
        facts = self.repo.list_facts(tenant_id=tenant_id, run_id=run_id)
        obligations = self.repo.list_obligations(tenant_id=tenant_id, run_id=run_id)
        pending_facts = sum(
            1
            for f in facts
            if f.reviewer_status in {ReviewDecisionStatus.PENDING_REVIEW, ReviewDecisionStatus.NEEDS_CORRECTION}
        )
        run = run.model_copy(
            update={
                "fact_count": len(facts),
                "pending_fact_count": pending_facts,
                "obligation_candidate_count": len(obligations),
            }
        )
        self.repo.save_run(run)
        return run

    def persist_extraction_run(
        self,
        record: ExtractionRunRecord,
        *,
        document_name: str,
        document_preview_excerpt: Optional[str] = None,
        ocr_engine: Optional[str] = None,
        ocr_version: Optional[str] = None,
    ) -> ExtractionRunDetailResponseDTO:
        """Persist a Task 7 ExtractionRunRecord into immutable run, fact, and obligation rows."""
        initial_review_status = (
            ReviewDecisionStatus.PENDING_REVIEW
            if record.validation.human_review_required or record.review_status != "AUTO_ACCEPTED"
            else ReviewDecisionStatus.APPROVED
        )
        extraction_status = "FAILED" if record.review_status == "EXTRACTION_FAILED" else (
            "PARTIAL" if record.errors else "SUCCEEDED"
        )

        run_dto = PersistedExtractionRunDTO(
            run_id=record.run_id,
            tenant_id=record.tenant_id,
            document_id=record.document_id,
            document_name=document_name,
            document_version=record.document_version,
            document_checksum=record.file_sha256,
            document_preview_excerpt=document_preview_excerpt,
            classification_category=record.classification.category.value,
            classification_confidence=record.classification.confidence,
            classification_method=record.classification.method,
            extraction_status=extraction_status,  # type: ignore[arg-type]
            parser_name=record.parser_name,
            parser_version=record.parser_version,
            ocr_engine=ocr_engine,
            ocr_version=ocr_version,
            model_name=record.model_name,
            model_version=record.model_version,
            prompt_version=record.prompt_version,
            schema_version=record.schema_version,
            extracted_at=record.created_at,
            validation_summary=PersistedValidationSummaryDTO(
                mean_extraction_confidence=record.validation.mean_extraction_confidence,
                structural_valid=record.validation.structural_valid,
                evidence_complete=record.validation.evidence_complete,
                cross_field_consistent=record.validation.cross_field_consistent,
                human_review_required=record.validation.human_review_required,
                review_reasons=list(record.validation.review_reasons),
                structural_errors=list(record.validation.structural_errors),
                consistency_warnings=list(record.validation.consistency_warnings),
            ),
            processing_errors=list(record.errors),
            prompt_injection_detected=record.prompt_injection_detected,
            review_status=initial_review_status,
            fact_count=0,
            pending_fact_count=0,
            obligation_candidate_count=0,
        )
        # Save parent run FIRST so PostgreSQL composite FKs from facts & obligations succeed
        self.repo.save_run(run_dto)

        facts: list[PersistedExtractedFactDTO] = []
        if record.extracted_payload:
            for field_name, fdict in _flatten_extracted_fields(record.extracted_payload):
                ev = _validate_evidence_reference(
                    fdict.get("evidence"),
                    tenant_id=record.tenant_id,
                    document_id=record.document_id,
                    checksum=record.file_sha256,
                )
                fact = PersistedExtractedFactDTO(
                    fact_id=str(uuid4()),
                    run_id=record.run_id,
                    tenant_id=record.tenant_id,
                    document_id=record.document_id,
                    field_name=field_name,
                    original_extracted_value=fdict.get("original_value"),
                    original_normalized_value=fdict.get("normalized_value"),
                    effective_value=fdict.get("normalized_value")
                    if fdict.get("normalized_value") is not None
                    else fdict.get("original_value"),
                    data_type=str(fdict.get("data_type", "STRING")),
                    confidence=float(fdict.get("confidence", 0.0)),
                    extraction_status=FieldExtractionStatus(fdict["extraction_status"]),
                    validation_status=FieldValidationStatus(fdict["validation_status"]),
                    evidence=ev,
                    reviewer_status=ReviewDecisionStatus.PENDING_REVIEW,
                )
                self.repo.save_fact(fact)
                facts.append(fact)

        obligations: list[PersistedObligationCandidateDTO] = []
        authority_raw = (record.extracted_payload or {}).get("authority_status")
        try:
            authority_status = ContractAuthorityStatus(authority_raw) if authority_raw else ContractAuthorityStatus.CONFLICTING_UNCLEAR
        except ValueError:
            authority_status = ContractAuthorityStatus.CONFLICTING_UNCLEAR

        for ob_raw in record.obligations:
            ev = _validate_evidence_reference(
                ob_raw.get("evidence"),
                tenant_id=record.tenant_id,
                document_id=record.document_id,
                checksum=record.file_sha256,
            )
            raw_ob_id = ob_raw.get("obligation_id")
            try:
                from uuid import UUID as _UUID
                _UUID(str(raw_ob_id))
                cand_id = str(raw_ob_id)
            except Exception:
                cand_id = str(uuid4())
            ob = PersistedObligationCandidateDTO(
                candidate_id=cand_id,
                run_id=record.run_id,
                tenant_id=record.tenant_id,
                document_id=record.document_id,
                authority_status=authority_status,
                category=str(ob_raw.get("category", "OTHER")),
                clause_reference=ob_raw.get("clause_reference") or ob_raw.get("source_clause"),
                summary=str(ob_raw.get("summary") or ob_raw.get("description") or ""),
                responsible_party=str(ob_raw.get("responsible_party", "SUPPLIER")),
                threshold_or_target=ob_raw.get("threshold_or_target")
                or (
                    f"{ob_raw.get('value_numeric')} {ob_raw.get('unit') or ''}".strip()
                    if ob_raw.get("value_numeric") is not None
                    else None
                ),
                penalty_or_remedy=ob_raw.get("penalty_or_remedy") or ob_raw.get("required_action"),
                confidence=float(
                    ob_raw.get("confidence")
                    if ob_raw.get("confidence") is not None
                    else ob_raw.get("confidence_score", 0.0)
                ),
                evidence=ev,
                review_status=ObligationReviewStatus.PENDING_REVIEW,
            )
            self.repo.save_obligation(ob)
            obligations.append(ob)

        run_dto = run_dto.model_copy(
            update={
                "fact_count": len(facts),
                "pending_fact_count": len(facts),
                "obligation_candidate_count": len(obligations),
            }
        )
        self.repo.save_run(run_dto)

        return ExtractionRunDetailResponseDTO(
            run=run_dto,
            facts=facts,
            obligations=obligations,
            corrections=[],
            review_history=[],
        )

    # ── Read Endpoints ───────────────────────────────────────────────────────

    def list_pending_documents(self, *, actor: CurrentUser) -> list[PendingDocumentReviewSummaryDTO]:
        self._require_perm(actor, "doc_intel:view_extractions")
        tenant_id = str(actor.organization_id)
        runs = self.repo.list_runs(tenant_id=tenant_id)
        pending_statuses = {
            ReviewDecisionStatus.PENDING_REVIEW,
            ReviewDecisionStatus.NEEDS_CORRECTION,
            ReviewDecisionStatus.ESCALATED,
        }
        return [
            PendingDocumentReviewSummaryDTO(
                run_id=r.run_id,
                document_id=r.document_id,
                document_name=r.document_name,
                document_version=r.document_version,
                document_checksum=r.document_checksum,
                classification_category=r.classification_category,
                review_status=r.review_status,
                mean_confidence=r.validation_summary.mean_extraction_confidence,
                human_review_required=r.validation_summary.human_review_required,
                review_reasons=r.validation_summary.review_reasons,
                total_facts=r.fact_count,
                pending_facts=r.pending_fact_count,
                obligation_candidates=r.obligation_candidate_count,
                extracted_at=r.extracted_at,
            )
            for r in runs
            if r.review_status in pending_statuses or r.pending_fact_count > 0
        ]

    def list_runs(
        self,
        *,
        actor: CurrentUser,
        document_id: Optional[str] = None,
        review_status: Optional[ReviewDecisionStatus] = None,
    ) -> list[PersistedExtractionRunDTO]:
        self._require_perm(actor, "doc_intel:view_extractions")
        return self.repo.list_runs(
            tenant_id=str(actor.organization_id),
            document_id=document_id,
            review_status=review_status,
        )

    def get_run_detail(self, *, actor: CurrentUser, run_id: str) -> ExtractionRunDetailResponseDTO:
        self._require_perm(actor, "doc_intel:view_extractions")
        tenant_id = str(actor.organization_id)
        run = self.repo.get_run(tenant_id=tenant_id, run_id=run_id)
        if run is None:
            raise ApiException(status_code=404, code="EXTRACTION_RUN_NOT_FOUND", message="Extraction run not found.")
        facts = self.repo.list_facts(tenant_id=tenant_id, run_id=run_id)
        obligations = self.repo.list_obligations(tenant_id=tenant_id, run_id=run_id)
        corrections = self.repo.list_corrections_for_run(tenant_id=tenant_id, run_id=run_id)
        history = self.repo.list_decisions_for_run(
            tenant_id=tenant_id,
            run_id=run_id,
            fact_ids={f.fact_id for f in facts},
            obligation_ids={o.candidate_id for o in obligations},
        )
        return ExtractionRunDetailResponseDTO(
            run=run,
            facts=facts,
            obligations=obligations,
            corrections=corrections,
            review_history=history,
        )

    def list_facts(self, *, actor: CurrentUser, run_id: str) -> list[PersistedExtractedFactDTO]:
        self._require_perm(actor, "doc_intel:view_extractions")
        tenant_id = str(actor.organization_id)
        if self.repo.get_run(tenant_id=tenant_id, run_id=run_id) is None:
            raise ApiException(status_code=404, code="EXTRACTION_RUN_NOT_FOUND", message="Extraction run not found.")
        return self.repo.list_facts(tenant_id=tenant_id, run_id=run_id)

    def get_fact_evidence(self, *, actor: CurrentUser, fact_id: str) -> Optional[EvidenceReference]:
        self._require_perm(actor, "doc_intel:view_extractions")
        tenant_id = str(actor.organization_id)
        fact = self.repo.get_fact(tenant_id=tenant_id, fact_id=fact_id)
        if fact is None:
            raise ApiException(status_code=404, code="EXTRACTED_FACT_NOT_FOUND", message="Extracted fact not found.")
        return fact.evidence

    # ── Fact Review Actions ──────────────────────────────────────────────────

    def _transition_fact(
        self,
        *,
        actor: CurrentUser,
        fact_id: str,
        target_status: ReviewDecisionStatus,
        reason: str,
        action_name: str,
    ) -> PersistedExtractedFactDTO:
        self._require_perm(actor, "doc_intel:review_facts")
        tenant_id = str(actor.organization_id)
        fact = self.repo.get_fact(tenant_id=tenant_id, fact_id=fact_id)
        if fact is None:
            raise ApiException(status_code=404, code="EXTRACTED_FACT_NOT_FOUND", message="Extracted fact not found.")

        # Separation of duties: actor who submitted the latest correction on this fact cannot self-approve it
        if (
            target_status == ReviewDecisionStatus.APPROVED
            and fact.last_submitted_correction_by_id is not None
            and fact.last_submitted_correction_by_id == str(actor.id)
        ):
            self._audit(
                tenant_id=tenant_id,
                actor=actor,
                action="FACT_APPROVAL_BLOCKED_SOD",
                entity_type="EXTRACTED_FACT",
                entity_id=fact.fact_id,
                details="Blocked self-approval of a fact modified by the same reviewer.",
                outcome="DENIED",
            )
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message="Separation of duties violation: you cannot approve a fact you submitted a correction for.",
            )

        # Evidence integrity gate: cannot approve a non-missing fact with missing evidence
        if (
            target_status == ReviewDecisionStatus.APPROVED
            and fact.extraction_status != FieldExtractionStatus.MISSING
            and fact.evidence is None
        ):
            raise ApiException(
                status_code=422,
                code="MISSING_EVIDENCE_REFERENCE",
                message="Cannot approve an extracted fact without a traceable evidence reference.",
            )

        validate_review_transition(fact.reviewer_status, target_status)
        previous = fact.reviewer_status
        now = _now_iso()

        new_validation = fact.validation_status
        if target_status == ReviewDecisionStatus.APPROVED:
            new_validation = (
                FieldValidationStatus.HUMAN_CORRECTED
                if fact.active_correction_id
                else FieldValidationStatus.HUMAN_VERIFIED
            )

        audit_ref = self._audit(
            tenant_id=tenant_id,
            actor=actor,
            action=action_name,
            entity_type="EXTRACTED_FACT",
            entity_id=fact.fact_id,
            details=f"Fact '{fact.field_name}' transitioned {previous.value} -> {target_status.value}.",
        )
        self.repo.append_decision(
            ReviewDecisionRecordDTO(
                decision_id=str(uuid4()),
                tenant_id=tenant_id,
                target_type="EXTRACTED_FACT",
                target_id=fact.fact_id,
                previous_status=previous.value,
                new_status=target_status.value,
                actor_id=str(actor.id),
                actor_name=actor.full_name,
                actor_role=actor.role,
                reason=reason,
                decided_at=now,
                audit_reference=audit_ref,
            )
        )

        # Immutable original_extracted_value & original_normalized_value preserved untouched
        updated_fact = fact.model_copy(
            update={
                "reviewer_status": target_status,
                "validation_status": new_validation,
                "last_reviewed_by_id": str(actor.id),
                "last_reviewed_by_name": actor.full_name,
                "last_reviewed_at": now,
            }
        )
        self.repo.save_fact(updated_fact)
        self._recompute_run_counts_and_status(tenant_id=tenant_id, run_id=fact.run_id)
        return updated_fact

    def approve_fact(self, *, actor: CurrentUser, fact_id: str, reason: str) -> PersistedExtractedFactDTO:
        return self._transition_fact(
            actor=actor,
            fact_id=fact_id,
            target_status=ReviewDecisionStatus.APPROVED,
            reason=reason,
            action_name="FACT_APPROVED",
        )

    def reject_fact(self, *, actor: CurrentUser, fact_id: str, reason: str) -> PersistedExtractedFactDTO:
        return self._transition_fact(
            actor=actor,
            fact_id=fact_id,
            target_status=ReviewDecisionStatus.REJECTED,
            reason=reason,
            action_name="FACT_REJECTED",
        )

    def request_fact_correction(
        self, *, actor: CurrentUser, fact_id: str, reason: str
    ) -> PersistedExtractedFactDTO:
        return self._transition_fact(
            actor=actor,
            fact_id=fact_id,
            target_status=ReviewDecisionStatus.NEEDS_CORRECTION,
            reason=reason,
            action_name="FACT_CORRECTION_REQUESTED",
        )

    # ── Non-Destructive Human Corrections ────────────────────────────────────

    def submit_correction(
        self,
        *,
        actor: CurrentUser,
        fact_id: str,
        corrected_value: Any,
        reason: str,
    ) -> HumanCorrectionDTO:
        self._require_perm(actor, "doc_intel:submit_correction")
        tenant_id = str(actor.organization_id)
        fact = self.repo.get_fact(tenant_id=tenant_id, fact_id=fact_id)
        if fact is None:
            raise ApiException(status_code=404, code="EXTRACTED_FACT_NOT_FOUND", message="Extracted fact not found.")

        if fact.reviewer_status in {ReviewDecisionStatus.APPROVED, ReviewDecisionStatus.REJECTED}:
            raise ApiException(
                status_code=409,
                code="INVALID_REVIEW_TRANSITION",
                message=f"Cannot submit correction on finalized fact in state {fact.reviewer_status.value}.",
            )

        now = _now_iso()
        corr_id = str(uuid4())
        audit_ref = self._audit(
            tenant_id=tenant_id,
            actor=actor,
            action="FACT_CORRECTION_SUBMITTED",
            entity_type="CORRECTION",
            entity_id=corr_id,
            details=f"Correction submitted for fact '{fact.field_name}' (pending independent approval).",
        )
        correction = HumanCorrectionDTO(
            correction_id=corr_id,
            tenant_id=tenant_id,
            run_id=fact.run_id,
            fact_id=fact.fact_id,
            document_id=fact.document_id,
            field_name=fact.field_name,
            original_value=fact.original_normalized_value
            if fact.original_normalized_value is not None
            else fact.original_extracted_value,
            corrected_value=corrected_value,
            reviewer_id=str(actor.id),
            reviewer_name=actor.full_name,
            reviewer_role=actor.role,
            reason=reason,
            submitted_at=now,
            approval_status=CorrectionApprovalStatus.PENDING_APPROVAL,
            audit_reference=audit_ref,
        )
        self.repo.append_correction(correction)

        # If fact was NEEDS_CORRECTION, transition back to PENDING_REVIEW per FSM
        previous_status = fact.reviewer_status
        next_status = fact.reviewer_status
        if fact.reviewer_status == ReviewDecisionStatus.NEEDS_CORRECTION:
            validate_review_transition(fact.reviewer_status, ReviewDecisionStatus.PENDING_REVIEW)
            next_status = ReviewDecisionStatus.PENDING_REVIEW
            self.repo.append_decision(
                ReviewDecisionRecordDTO(
                    decision_id=f"dec_{uuid4().hex[:12]}",
                    tenant_id=tenant_id,
                    target_type="EXTRACTED_FACT",
                    target_id=fact.fact_id,
                    previous_status=previous_status.value,
                    new_status=next_status.value,
                    actor_id=str(actor.id),
                    actor_name=actor.full_name,
                    actor_role=actor.role,
                    reason=f"Correction {corr_id} submitted: {reason}",
                    decided_at=now,
                    audit_reference=audit_ref,
                )
            )

        updated_fact = fact.model_copy(
            update={
                "reviewer_status": next_status,
                "last_submitted_correction_by_id": str(actor.id),
            }
        )
        self.repo.save_fact(updated_fact)
        self._recompute_run_counts_and_status(tenant_id=tenant_id, run_id=fact.run_id)
        return correction

    def list_correction_history(self, *, actor: CurrentUser, fact_id: str) -> list[HumanCorrectionDTO]:
        self._require_perm(actor, "doc_intel:view_extractions")
        tenant_id = str(actor.organization_id)
        if self.repo.get_fact(tenant_id=tenant_id, fact_id=fact_id) is None:
            raise ApiException(status_code=404, code="EXTRACTED_FACT_NOT_FOUND", message="Extracted fact not found.")
        return self.repo.list_corrections_for_fact(tenant_id=tenant_id, fact_id=fact_id)

    def decide_correction(
        self,
        *,
        actor: CurrentUser,
        correction_id: str,
        decision: str,
        note: str,
    ) -> HumanCorrectionDTO:
        self._require_perm(actor, "doc_intel:approve_correction")
        tenant_id = str(actor.organization_id)
        correction = self.repo.get_correction(tenant_id=tenant_id, correction_id=correction_id)
        if correction is None:
            raise ApiException(status_code=404, code="CORRECTION_NOT_FOUND", message="Correction not found.")

        # Strict Separation of Duties: submitter cannot approve or reject their own correction
        if correction.reviewer_id == str(actor.id):
            self._audit(
                tenant_id=tenant_id,
                actor=actor,
                action="CORRECTION_APPROVAL_BLOCKED_SOD",
                entity_type="CORRECTION",
                entity_id=correction.correction_id,
                details="Blocked self-approval of submitted human correction.",
                outcome="DENIED",
            )
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message="Separation of duties violation: a reviewer cannot approve or reject their own correction.",
            )

        target_approval = (
            CorrectionApprovalStatus.APPROVED
            if decision == "APPROVE"
            else CorrectionApprovalStatus.REJECTED
        )
        now = _now_iso()
        audit_ref = self._audit(
            tenant_id=tenant_id,
            actor=actor,
            action=f"FACT_CORRECTION_{target_approval.value}",
            entity_type="CORRECTION",
            entity_id=correction.correction_id,
            details=f"Correction for '{correction.field_name}' marked {target_approval.value}.",
        )

        updated_corr = correction.model_copy(
            update={
                "approval_status": target_approval,
                "approved_by_id": str(actor.id),
                "approved_by_name": actor.full_name,
                "approved_at": now,
                "approval_note": note,
            }
        )
        self.repo.update_correction_approval(updated_corr)
        self.repo.append_decision(
            ReviewDecisionRecordDTO(
                decision_id=str(uuid4()),
                tenant_id=tenant_id,
                target_type="CORRECTION",
                target_id=correction.correction_id,
                previous_status=correction.approval_status.value,
                new_status=target_approval.value,
                actor_id=str(actor.id),
                actor_name=actor.full_name,
                actor_role=actor.role,
                reason=note,
                decided_at=now,
                audit_reference=audit_ref,
            )
        )

        # If approved, update fact's effective_value while leaving original_extracted_value immutable
        if target_approval == CorrectionApprovalStatus.APPROVED:
            fact = self.repo.get_fact(tenant_id=tenant_id, fact_id=correction.fact_id)
            if fact is not None:
                updated_fact = fact.model_copy(
                    update={
                        "effective_value": correction.corrected_value,
                        "active_correction_id": correction.correction_id,
                        "validation_status": FieldValidationStatus.HUMAN_CORRECTED,
                        "reviewer_status": ReviewDecisionStatus.APPROVED,
                        "last_reviewed_by_id": str(actor.id),
                        "last_reviewed_by_name": actor.full_name,
                        "last_reviewed_at": now,
                    }
                )
                self.repo.save_fact(updated_fact)
                self._recompute_run_counts_and_status(tenant_id=tenant_id, run_id=fact.run_id)

        return self.repo.get_correction(tenant_id=tenant_id, correction_id=correction_id) or updated_corr

    # ── Contract Obligation Candidate Approval & Promotion Gate ──────────────

    def decide_obligation_candidate(
        self,
        *,
        actor: CurrentUser,
        obligation_id: str,
        decision: str,
        reason: str,
        contract_id: Optional[str] = None,
        contract_version_id: Optional[str] = None,
    ) -> PersistedObligationCandidateDTO:
        if decision == "ESCALATE":
            self._require_perm(actor, "doc_intel:escalate_review")
        else:
            self._require_perm(actor, "doc_intel:approve_obligation")

        tenant_id = str(actor.organization_id)
        ob = self.repo.get_obligation(tenant_id=tenant_id, obligation_id=obligation_id)
        if ob is None:
            raise ApiException(
                status_code=404,
                code="OBLIGATION_CANDIDATE_NOT_FOUND",
                message="Extracted obligation candidate not found.",
            )

        decision_map = {
            "APPROVE": ObligationReviewStatus.APPROVED_CANDIDATE,
            "REJECT": ObligationReviewStatus.REJECTED,
            "ESCALATE": ObligationReviewStatus.ESCALATED,
            "PROMOTE": ObligationReviewStatus.PROMOTED_TO_OBLIGATION,
        }
        target_status = decision_map[decision]

        # Strict obligation promotion gate: unreviewed/rejected/escalated cannot become authoritative
        if target_status == ObligationReviewStatus.PROMOTED_TO_OBLIGATION:
            if ob.review_status != ObligationReviewStatus.APPROVED_CANDIDATE:
                raise ApiException(
                    status_code=409,
                    code="OBLIGATION_APPROVAL_GATE_BLOCKED",
                    message=(
                        f"Obligation candidate in state {ob.review_status.value} cannot be promoted "
                        "to an authoritative obligation. Human approval is required first."
                    ),
                )
            if ob.authority_status == ContractAuthorityStatus.UNSIGNED_DRAFT:
                raise ApiException(
                    status_code=409,
                    code="UNSIGNED_CONTRACT_OBLIGATION_BLOCKED",
                    message="Obligations from an UNSIGNED_DRAFT agreement cannot become authoritative.",
                )
            if ob.evidence is None:
                raise ApiException(
                    status_code=422,
                    code="MISSING_EVIDENCE_REFERENCE",
                    message="Cannot promote an obligation candidate without traceable clause evidence.",
                )
            if ob.reviewed_by_id == str(actor.id):
                raise ApiException(
                    status_code=403,
                    code="SOD_VIOLATION",
                    message="Separation of duties violation: promotion to authoritative obligation requires a second authorized reviewer.",
                )

        validate_obligation_transition(ob.review_status, target_status)
        previous = ob.review_status
        now = _now_iso()
        effective_contract_id = contract_id or ob.contract_id
        effective_version_id = contract_version_id or ob.contract_version_id
        if target_status == ObligationReviewStatus.PROMOTED_TO_OBLIGATION:
            promoter = getattr(self.repo, "create_promoted_obligation", None)
            if callable(promoter):
                promoted_id = promoter(
                    tenant_id=tenant_id,
                    candidate=ob,
                    actor=actor,
                    contract_id=effective_contract_id,
                    contract_version_id=effective_version_id,
                )
            else:
                promoted_id = str(uuid4())
        else:
            promoted_id = ob.promoted_obligation_id

        audit_ref = self._audit(
            tenant_id=tenant_id,
            actor=actor,
            action=f"OBLIGATION_CANDIDATE_{target_status.value}",
            entity_type="OBLIGATION_CANDIDATE",
            entity_id=ob.candidate_id,
            details=f"Obligation candidate transitioned {previous.value} -> {target_status.value}.",
        )
        self.repo.append_decision(
            ReviewDecisionRecordDTO(
                decision_id=str(uuid4()),
                tenant_id=tenant_id,
                target_type="OBLIGATION_CANDIDATE",
                target_id=ob.candidate_id,
                previous_status=previous.value,
                new_status=target_status.value,
                actor_id=str(actor.id),
                actor_name=actor.full_name,
                actor_role=actor.role,
                reason=reason,
                decided_at=now,
                audit_reference=audit_ref,
            )
        )

        updated = ob.model_copy(
            update={
                "review_status": target_status,
                "reviewed_by_id": str(actor.id),
                "reviewed_by_name": actor.full_name,
                "reviewed_at": now,
                "contract_id": contract_id or ob.contract_id,
                "contract_version_id": contract_version_id or ob.contract_version_id,
                "promoted_obligation_id": promoted_id,
                "escalation_reason": reason if target_status == ObligationReviewStatus.ESCALATED else ob.escalation_reason,
            }
        )
        self.repo.save_obligation(updated)
        return updated

    # ── Escalate Ambiguous Contractual Interpretation ────────────────────────

    def escalate_run(
        self,
        *,
        actor: CurrentUser,
        run_id: str,
        reason: str,
        clause_reference: Optional[str] = None,
    ) -> PersistedExtractionRunDTO:
        self._require_perm(actor, "doc_intel:escalate_review")
        tenant_id = str(actor.organization_id)
        run = self.repo.get_run(tenant_id=tenant_id, run_id=run_id)
        if run is None:
            raise ApiException(status_code=404, code="EXTRACTION_RUN_NOT_FOUND", message="Extraction run not found.")

        validate_review_transition(run.review_status, ReviewDecisionStatus.ESCALATED)
        previous = run.review_status
        now = _now_iso()
        clause_note = f" (Clause {clause_reference})" if clause_reference else ""
        audit_ref = self._audit(
            tenant_id=tenant_id,
            actor=actor,
            action="EXTRACTION_RUN_ESCALATED",
            entity_type="EXTRACTION_RUN",
            entity_id=run.run_id,
            details=f"Extraction run escalated for legal/contractual review{clause_note}.",
        )
        self.repo.append_decision(
            ReviewDecisionRecordDTO(
                decision_id=str(uuid4()),
                tenant_id=tenant_id,
                target_type="EXTRACTION_RUN",
                target_id=run.run_id,
                previous_status=previous.value,
                new_status=ReviewDecisionStatus.ESCALATED.value,
                actor_id=str(actor.id),
                actor_name=actor.full_name,
                actor_role=actor.role,
                reason=f"{reason}{clause_note}",
                decided_at=now,
                audit_reference=audit_ref,
            )
        )
        updated = run.model_copy(update={"review_status": ReviewDecisionStatus.ESCALATED})
        self.repo.save_run(updated)
        return updated


# Module-level default store (pre-migration runtime; swapped with DB repo after Migration 0009 approval)
default_extraction_review_store = InMemoryExtractionReviewStore()
default_extraction_review_service = ExtractionReviewService(default_extraction_review_store)
