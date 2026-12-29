"""Contract Knowledge Service — Orchestration, Human Review Gate, RBAC, SoD & Audit.

Integrates:
  - Contract Knowledge Model & Immutable Version Management
  - 9-State Amendment Lifecycle
  - 12-State Obligation Lifecycle & Supersession
  - Deterministic Contractual Authority & Precedence Engine
  - Structured Clause & Term Knowledge
  - Task 8/8B ExtractionReviewService promotion bridge
  - Concurrency-safe approval & conflict resolution
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.modules.contracts.knowledge.amendment_fsm import (
    validate_knowledge_amendment_transition,
)
from app.modules.contracts.knowledge.authority_engine import ContractAuthorityEngine
from app.modules.contracts.knowledge.obligation_fsm import (
    validate_obligation_lifecycle_transition,
)
from app.modules.contracts.knowledge.repository import ContractKnowledgeRepository
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    AuthorityResolutionResult,
    AuthorityStatus,
    ClauseCategory,
    ConflictStatus,
    ContractAmendmentRecord,
    ContractClauseRecord,
    ContractConflictRecord,
    ContractKnowledgeAuditEvent,
    ContractKnowledgeRecord,
    ContractObligationRecord,
    ContractStatus,
    ContractType,
    ContractVersionRecord,
    ContractingParty,
    EvidenceProvenance,
    ExecutionStatus,
    ObligationCategory,
    ObligationLifecycleState,
    ObligationTransitionRecord,
    OriginType,
    ReviewStatus,
    SeverityLevel,
    VersionKind,
    utcnow,
)
from app.modules.doc_intel.extraction_schemas import ContractAuthorityStatus
from app.modules.doc_intel.review_schemas import (
    ObligationReviewStatus,
    PersistedObligationCandidateDTO,
)


class ContractKnowledgeService:
    def __init__(
        self,
        repository: Optional[ContractKnowledgeRepository] = None,
        authority_engine: Optional[ContractAuthorityEngine] = None,
    ) -> None:
        self.repo = repository or ContractKnowledgeRepository()
        self.authority_engine = authority_engine or ContractAuthorityEngine()

    def _commit_if_pg(self) -> None:
        if getattr(self.repo, "is_postgres", False):
            self.repo.commit()  # type: ignore[attr-defined]

    def _rollback_if_pg(self) -> None:
        if getattr(self.repo, "is_postgres", False):
            self.repo.rollback()  # type: ignore[attr-defined]

    def _tenant(self, actor: CurrentUser) -> str:
        return str(actor.organization_id)

    def _require_perm(self, actor: CurrentUser, permission: str) -> None:
        if not actor.has_permission(permission):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message=f"Role '{actor.role}' lacks required permission '{permission}'.",
            )

    def _audit(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        entity_type: str,
        entity_id: str,
        action: str,
        reason: str = "",
        previous_state: Optional[dict[str, Any]] = None,
        new_state: Optional[dict[str, Any]] = None,
    ) -> None:
        self.repo.append_audit(
            ContractKnowledgeAuditEvent(
                tenant_id=self._tenant(actor),
                contract_id=contract_id,
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                actor_id=str(actor.id),
                actor_role=actor.role,
                reason=reason,
                previous_state=previous_state,
                new_state=new_state,
            )
        )

    def _require_contract(self, *, actor: CurrentUser, contract_id: str) -> ContractKnowledgeRecord:
        rec = self.repo.get_contract(tenant_id=self._tenant(actor), contract_id=contract_id)
        if rec is None:
            raise ApiException(
                status_code=404,
                code="CONTRACT_NOT_FOUND",
                message=f"Contract '{contract_id}' not found in your tenant.",
            )
        return rec

    # ── Contract Registration & Retrieval ────────────────────────────────────

    def register_contract(
        self,
        *,
        actor: CurrentUser,
        supplier_id: str,
        supplier_name: str,
        contract_reference: str,
        title: str,
        contract_type: ContractType,
        effective_date: date,
        source_record_id: str,
        source_system: str = "ApexDMS",
        parent_contract_id: Optional[str] = None,
        contracting_parties: Optional[list[ContractingParty]] = None,
        execution_status: ExecutionStatus = ExecutionStatus.DRAFT,
        expiry_date: Optional[date] = None,
        renewal_date: Optional[date] = None,
        governing_currency: str = "USD",
        contract_value: Optional[Decimal] = None,
        payment_terms: str = "Net 45",
        delivery_terms: str = "",
        original_document_refs: Optional[list[str]] = None,
        provenance: Optional[list[EvidenceProvenance]] = None,
        initial_document_sha256: Optional[str] = None,
        initial_terms_snapshot: Optional[dict[str, Any]] = None,
    ) -> ContractKnowledgeRecord:
        self._require_perm(actor, "contract:create")
        tenant_id = self._tenant(actor)

        existing = [
            c
            for c in self.repo.list_contracts(tenant_id=tenant_id)
            if c.contract_reference.upper() == contract_reference.strip().upper()
        ]
        if existing:
            raise ApiException(
                status_code=409,
                code="CONTRACT_REFERENCE_EXISTS",
                message=f"Contract reference '{contract_reference}' already exists in this tenant.",
            )

        authority_status = (
            AuthorityStatus.AUTHORITATIVE
            if execution_status == ExecutionStatus.EXECUTED
            else (
                AuthorityStatus.PENDING_EXECUTION
                if execution_status == ExecutionStatus.APPROVED_UNSIGNED
                else AuthorityStatus.PENDING_REVIEW
            )
        )
        contract_status = (
            ContractStatus.ACTIVE
            if execution_status == ExecutionStatus.EXECUTED
            else ContractStatus.DRAFT
        )

        record = ContractKnowledgeRecord(
            tenant_id=tenant_id,
            organization_id=tenant_id,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            parent_contract_id=parent_contract_id,
            contract_reference=contract_reference.strip().upper(),
            title=title.strip(),
            contract_type=contract_type,
            contracting_parties=contracting_parties or [],
            execution_status=execution_status,
            effective_date=effective_date,
            expiry_date=expiry_date,
            renewal_date=renewal_date,
            governing_currency=governing_currency,
            contract_value=contract_value,
            payment_terms=payment_terms,
            delivery_terms=delivery_terms,
            contract_status=contract_status,
            authority_status=authority_status,
            source_system=source_system,
            source_record_id=source_record_id,
            original_document_refs=original_document_refs or [],
            provenance=provenance or [],
        )
        saved = self.repo.save_contract(record)

        # Register initial version v1.0
        terms = dict(initial_terms_snapshot or {})
        terms.setdefault("governing_currency", saved.governing_currency)
        terms.setdefault("payment_terms", saved.payment_terms)
        if saved.delivery_terms:
            terms.setdefault("delivery_terms", saved.delivery_terms)
        if saved.contract_value is not None:
            terms.setdefault("contract_value", str(saved.contract_value))

        v1 = ContractVersionRecord(
            tenant_id=tenant_id,
            contract_id=saved.contract_id,
            sequence_number=1,
            version_number="v1.0",
            version_kind=(
                VersionKind.EXECUTED
                if execution_status == ExecutionStatus.EXECUTED
                else VersionKind.ORIGINAL
            ),
            source_document_ref=(original_document_refs[0] if original_document_refs else None),
            document_sha256=initial_document_sha256,
            source_system=source_system,
            source_record_id=f"{source_record_id}:v1.0",
            execution_status=execution_status,
            effective_date=effective_date,
            expiry_date=expiry_date,
            approval_status=(
                ReviewStatus.APPROVED
                if execution_status == ExecutionStatus.EXECUTED
                else ReviewStatus.PENDING_REVIEW
            ),
            authority_status=authority_status,
            is_finalized=(execution_status == ExecutionStatus.EXECUTED),
            terms_snapshot=terms,
            provenance=provenance or [],
            created_by=str(actor.id),
        )
        self.repo.save_version(v1)

        self._audit(
            actor=actor,
            contract_id=saved.contract_id,
            entity_type="CONTRACT",
            entity_id=saved.contract_id,
            action="CONTRACT_REGISTERED",
            new_state={"contract_reference": saved.contract_reference, "execution_status": saved.execution_status.value},
        )
        self._commit_if_pg()
        return saved

    def list_contracts(self, *, actor: CurrentUser) -> list[ContractKnowledgeRecord]:
        return self.repo.list_contracts(tenant_id=self._tenant(actor))

    def get_contract_detail(
        self, *, actor: CurrentUser, contract_id: str, as_of_date: Optional[date] = None
    ) -> dict[str, Any]:
        contract = self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)
        eval_date = as_of_date or date.today()
        versions = self.repo.list_versions(tenant_id=tenant_id, contract_id=contract_id)
        amendments = self.repo.list_amendments(tenant_id=tenant_id, contract_id=contract_id)
        obligations = self.repo.list_obligations(tenant_id=tenant_id, contract_id=contract_id)
        clauses = self.repo.list_clauses(tenant_id=tenant_id, contract_id=contract_id)
        conflicts = self.repo.list_conflicts(tenant_id=tenant_id, contract_id=contract_id)
        authority = self.authority_engine.resolve(
            contract=contract,
            versions=versions,
            amendments=amendments,
            obligations=obligations,
            clauses=clauses,
            existing_conflicts=conflicts,
            as_of_date=eval_date,
        )
        return {
            "contract": contract.model_dump(mode="json"),
            "versions": [v.model_dump(mode="json") for v in versions],
            "amendments": [a.model_dump(mode="json") for a in amendments],
            "obligations": [o.model_dump(mode="json") for o in obligations],
            "clauses": [c.model_dump(mode="json") for c in clauses],
            "conflicts": [c.model_dump(mode="json") for c in conflicts],
            "authority": authority.model_dump(mode="json"),
            "auditHistory": [
                e.model_dump(mode="json")
                for e in self.repo.list_audit_events(tenant_id=tenant_id, contract_id=contract_id)
            ],
        }

    # ── Contract Version Management ──────────────────────────────────────────

    def add_contract_version(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        version_number: str,
        version_kind: VersionKind,
        effective_date: date,
        source_record_id: str,
        execution_status: ExecutionStatus = ExecutionStatus.DRAFT,
        expiry_date: Optional[date] = None,
        source_document_ref: Optional[str] = None,
        document_sha256: Optional[str] = None,
        supersedes_version_id: Optional[str] = None,
        amendment_id: Optional[str] = None,
        terms_snapshot: Optional[dict[str, Any]] = None,
        provenance: Optional[list[EvidenceProvenance]] = None,
        uploaded_at: Optional[Any] = None,
    ) -> ContractVersionRecord:
        self._require_perm(actor, "contract:amend")
        contract = self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)

        if execution_status == ExecutionStatus.EXECUTED:
            self._require_perm(actor, "contract:verify_version")

        versions = self.repo.list_versions(tenant_id=tenant_id, contract_id=contract_id)
        if any(v.version_number == version_number for v in versions):
            raise ApiException(
                status_code=409,
                code="VERSION_NUMBER_EXISTS",
                message=f"Version '{version_number}' already exists for contract '{contract.contract_reference}'.",
            )

        next_seq = max((v.sequence_number for v in versions), default=0) + 1
        version = ContractVersionRecord(
            tenant_id=tenant_id,
            contract_id=contract_id,
            sequence_number=next_seq,
            version_number=version_number,
            version_kind=version_kind,
            amendment_id=amendment_id,
            source_document_ref=source_document_ref,
            document_sha256=document_sha256,
            source_system=contract.source_system,
            source_record_id=source_record_id,
            execution_status=execution_status,
            effective_date=effective_date,
            expiry_date=expiry_date,
            supersedes_version_id=supersedes_version_id,
            approval_status=(
                ReviewStatus.APPROVED
                if execution_status == ExecutionStatus.EXECUTED
                else ReviewStatus.PENDING_REVIEW
            ),
            authority_status=(
                AuthorityStatus.AUTHORITATIVE
                if execution_status == ExecutionStatus.EXECUTED
                else AuthorityStatus.PENDING_REVIEW
            ),
            is_finalized=(execution_status == ExecutionStatus.EXECUTED),
            terms_snapshot=terms_snapshot or {},
            provenance=provenance or [],
            uploaded_at=uploaded_at or utcnow(),
            created_by=str(actor.id),
        )
        saved = self.repo.save_version(version)

        # Link predecessor supersession pointer without mutating historical snapshot terms
        if supersedes_version_id:
            prev = self.repo.get_version(tenant_id=tenant_id, version_id=supersedes_version_id)
            if prev is not None:
                updated_prev = prev.model_copy(
                    update={
                        "superseded_by_version_id": saved.version_id,
                        "execution_status": ExecutionStatus.SUPERSEDED,
                        "authority_status": AuthorityStatus.SUPERSEDED,
                    }
                )
                self.repo.save_version(updated_prev)

        self._audit(
            actor=actor,
            contract_id=contract_id,
            entity_type="CONTRACT_VERSION",
            entity_id=saved.version_id,
            action="CONTRACT_VERSION_REGISTERED",
            new_state={"version_number": saved.version_number, "execution_status": saved.execution_status.value},
        )
        self._commit_if_pg()
        return saved

    def list_versions(self, *, actor: CurrentUser, contract_id: str) -> list[ContractVersionRecord]:
        self._require_contract(actor=actor, contract_id=contract_id)
        return self.repo.list_versions(tenant_id=self._tenant(actor), contract_id=contract_id)

    # ── Amendment Lifecycle ──────────────────────────────────────────────────

    def create_amendment(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        amendment_reference: str,
        amendment_number: int,
        title: str,
        effective_date: date,
        changed_clauses: list[str],
        original_terms: dict[str, Any],
        proposed_revised_terms: dict[str, Any],
        expiry_date: Optional[date] = None,
        source_document_ref: Optional[str] = None,
        document_sha256: Optional[str] = None,
        origin_type: OriginType = OriginType.INTEGRATION,
        supersedes_amendment_id: Optional[str] = None,
        evidence_references: Optional[list[EvidenceProvenance]] = None,
        uploaded_at: Optional[Any] = None,
    ) -> ContractAmendmentRecord:
        self._require_perm(actor, "contract:amend")
        self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)

        amd = ContractAmendmentRecord(
            tenant_id=tenant_id,
            contract_id=contract_id,
            amendment_reference=amendment_reference.strip().upper(),
            amendment_number=amendment_number,
            title=title.strip(),
            source_document_ref=source_document_ref,
            document_sha256=document_sha256,
            changed_clauses=changed_clauses,
            original_terms=original_terms,
            proposed_revised_terms=proposed_revised_terms,
            lifecycle_state=AmendmentLifecycleState.DRAFT,
            approval_status=ReviewStatus.PENDING_REVIEW,
            execution_status=ExecutionStatus.DRAFT,
            authority_status=AuthorityStatus.PENDING_REVIEW,
            origin_type=origin_type,
            effective_date=effective_date,
            expiry_date=expiry_date,
            supersedes_amendment_id=supersedes_amendment_id,
            submitted_by=str(actor.id),
            evidence_references=evidence_references or [],
            uploaded_at=uploaded_at or utcnow(),
        )
        saved = self.repo.save_amendment(amd)
        self._audit(
            actor=actor,
            contract_id=contract_id,
            entity_type="AMENDMENT",
            entity_id=saved.amendment_id,
            action="AMENDMENT_CREATED",
            new_state={"amendment_reference": saved.amendment_reference, "state": saved.lifecycle_state.value},
        )
        self._commit_if_pg()
        return saved

    def transition_amendment(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        amendment_id: str,
        target_state: AmendmentLifecycleState,
        reason: str = "",
        executed_document_ref: Optional[str] = None,
        executed_document_sha256: Optional[str] = None,
    ) -> ContractAmendmentRecord:
        self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)

        with self.repo.entity_lock(f"amd:{tenant_id}:{amendment_id}"):
            amd = self.repo.get_amendment(
                tenant_id=tenant_id, amendment_id=amendment_id, for_update=True
            )
            if amd is None or amd.contract_id != contract_id:
                self._rollback_if_pg()
                raise ApiException(
                    status_code=404,
                    code="AMENDMENT_NOT_FOUND",
                    message=f"Amendment '{amendment_id}' not found on contract '{contract_id}'.",
                )

            exec_doc_ref = executed_document_ref or amd.executed_document_ref
            exec_doc_sha = executed_document_sha256 or amd.executed_document_sha256
            has_exec_doc = bool(exec_doc_ref and exec_doc_sha)

            try:
                validate_knowledge_amendment_transition(
                    current_state=amd.lifecycle_state,
                    target_state=target_state,
                    actor=actor,
                    submitted_by=amd.submitted_by,
                    origin_type=amd.origin_type,
                    has_executed_document=has_exec_doc,
                )
            except Exception:
                self._rollback_if_pg()
                raise

            updates: dict[str, Any] = {
                "lifecycle_state": target_state,
                "review_reason": reason or amd.review_reason,
                "updated_at": utcnow(),
            }
            if target_state == AmendmentLifecycleState.APPROVED:
                updates.update(
                    {
                        "approval_status": ReviewStatus.APPROVED,
                        "execution_status": ExecutionStatus.APPROVED_UNSIGNED,
                        "authority_status": AuthorityStatus.PENDING_EXECUTION,
                        "approved_by": str(actor.id),
                        "human_review_decision": "APPROVED",
                    }
                )
            elif target_state == AmendmentLifecycleState.REJECTED:
                updates.update(
                    {
                        "approval_status": ReviewStatus.REJECTED,
                        "authority_status": AuthorityStatus.UNVERIFIED,
                        "human_review_decision": "REJECTED",
                    }
                )
            elif target_state == AmendmentLifecycleState.EXECUTED:
                updates.update(
                    {
                        "execution_status": ExecutionStatus.EXECUTED,
                        "authority_status": AuthorityStatus.PENDING_EFFECTIVE_DATE,
                        "executed_by": str(actor.id),
                        "executed_document_ref": exec_doc_ref,
                        "executed_document_sha256": exec_doc_sha,
                    }
                )
            elif target_state == AmendmentLifecycleState.EFFECTIVE:
                updates.update(
                    {
                        "execution_status": ExecutionStatus.EXECUTED,
                        "authority_status": AuthorityStatus.AUTHORITATIVE,
                    }
                )
            elif target_state == AmendmentLifecycleState.SUPERSEDED:
                updates.update(
                    {
                        "execution_status": ExecutionStatus.SUPERSEDED,
                        "authority_status": AuthorityStatus.SUPERSEDED,
                    }
                )
            elif target_state == AmendmentLifecycleState.WITHDRAWN:
                updates.update({"authority_status": AuthorityStatus.UNVERIFIED})

            updated = self.repo.save_amendment(amd.model_copy(update=updates))

            # Persist any newly detected conflicts when an amendment reaches EXECUTED/EFFECTIVE
            if target_state in (
                AmendmentLifecycleState.EXECUTED,
                AmendmentLifecycleState.EFFECTIVE,
            ):
                self.resolve_authority(
                    actor=actor,
                    contract_id=contract_id,
                    as_of_date=updated.effective_date,
                    record_history=False,
                )

            self._audit(
                actor=actor,
                contract_id=contract_id,
                entity_type="AMENDMENT",
                entity_id=updated.amendment_id,
                action=f"AMENDMENT_TRANSITION_{target_state.value}",
                reason=reason,
                previous_state={"state": amd.lifecycle_state.value},
                new_state={"state": updated.lifecycle_state.value, "authority_status": updated.authority_status.value},
            )
            self._commit_if_pg()
            return updated

    def list_amendments(
        self, *, actor: CurrentUser, contract_id: str
    ) -> list[ContractAmendmentRecord]:
        self._require_contract(actor=actor, contract_id=contract_id)
        return self.repo.list_amendments(tenant_id=self._tenant(actor), contract_id=contract_id)

    # ── Authority Resolution ─────────────────────────────────────────────────

    def resolve_authority(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        as_of_date: Optional[date] = None,
        record_history: bool = True,
    ) -> AuthorityResolutionResult:
        contract = self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)
        eval_date = as_of_date or date.today()
        result = self.authority_engine.resolve(
            contract=contract,
            versions=self.repo.list_versions(tenant_id=tenant_id, contract_id=contract_id),
            amendments=self.repo.list_amendments(tenant_id=tenant_id, contract_id=contract_id),
            obligations=self.repo.list_obligations(tenant_id=tenant_id, contract_id=contract_id),
            clauses=self.repo.list_clauses(tenant_id=tenant_id, contract_id=contract_id),
            existing_conflicts=self.repo.list_conflicts(tenant_id=tenant_id, contract_id=contract_id),
            as_of_date=eval_date,
        )
        # Persist newly detected conflicts so they can be reviewed & resolved via API
        existing_pairs = {
            frozenset(c.conflicting_entity_ids)
            for c in self.repo.list_conflicts(tenant_id=tenant_id, contract_id=contract_id)
        }
        for cnf in result.conflicts:
            if frozenset(cnf.conflicting_entity_ids) not in existing_pairs:
                self.repo.save_conflict(cnf)
                existing_pairs.add(frozenset(cnf.conflicting_entity_ids))

        if record_history:
            self.repo.append_authority_resolution(result)
            self._commit_if_pg()
        return result

    def list_authority_history(
        self, *, actor: CurrentUser, contract_id: str
    ) -> list[AuthorityResolutionResult]:
        self._require_contract(actor=actor, contract_id=contract_id)
        return self.repo.list_authority_history(
            tenant_id=self._tenant(actor), contract_id=contract_id
        )

    # ── Obligations & Task 8/8B Human Review Integration ─────────────────────

    def register_obligation(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        category: ObligationCategory,
        title: str,
        responsible_party: str,
        beneficiary: str,
        expected_action: str,
        description: str = "",
        contract_version_id: Optional[str] = None,
        amendment_reference: Optional[str] = None,
        trigger_condition: str = "",
        expected_quantity: Optional[Decimal] = None,
        expected_value: Optional[Decimal] = None,
        currency: Optional[str] = None,
        unit_of_measurement: Optional[str] = None,
        frequency: str = "PER_ORDER",
        start_date: Optional[date] = None,
        due_date: Optional[date] = None,
        recurring_schedule: Optional[str] = None,
        expiry_date: Optional[date] = None,
        tolerance_threshold: Optional[str] = None,
        severity: SeverityLevel = SeverityLevel.MEDIUM,
        is_mandatory: bool = True,
        origin_type: OriginType = OriginType.AI_EXTRACTED,
        source_document_ref: Optional[str] = None,
        provenance: Optional[list[EvidenceProvenance]] = None,
        extraction_run_id: Optional[str] = None,
        extraction_candidate_id: Optional[str] = None,
        supersedes_obligation_id: Optional[str] = None,
    ) -> ContractObligationRecord:
        contract = self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)

        initial_state = (
            ObligationLifecycleState.PENDING_REVIEW
            if origin_type == OriginType.AI_EXTRACTED
            else ObligationLifecycleState.PENDING_REVIEW
        )
        obl = ContractObligationRecord(
            tenant_id=tenant_id,
            contract_id=contract_id,
            contract_version_id=contract_version_id,
            amendment_reference=amendment_reference,
            supplier_id=contract.supplier_id,
            category=category,
            title=title.strip(),
            description=description,
            responsible_party=responsible_party,
            beneficiary=beneficiary,
            trigger_condition=trigger_condition,
            expected_action=expected_action,
            expected_quantity=expected_quantity,
            expected_value=expected_value,
            currency=currency,
            unit_of_measurement=unit_of_measurement,
            frequency=frequency,
            start_date=start_date or contract.effective_date,
            due_date=due_date,
            recurring_schedule=recurring_schedule,
            expiry_date=expiry_date or contract.expiry_date,
            tolerance_threshold=tolerance_threshold,
            severity=severity,
            is_mandatory=is_mandatory,
            origin_type=origin_type,
            lifecycle_state=initial_state,
            authority_status=AuthorityStatus.PENDING_REVIEW,
            review_status=ReviewStatus.PENDING_REVIEW,
            source_document_ref=source_document_ref,
            provenance=provenance or [],
            extraction_run_id=extraction_run_id,
            extraction_candidate_id=extraction_candidate_id,
            proposed_by=str(actor.id),
            supersedes_obligation_id=supersedes_obligation_id,
        )
        saved = self.repo.save_obligation(obl)
        self.repo.append_obligation_transition(
            ObligationTransitionRecord(
                tenant_id=tenant_id,
                obligation_id=saved.obligation_id,
                previous_state=ObligationLifecycleState.EXTRACTED,
                new_state=initial_state,
                actor_id=str(actor.id),
                actor_role=actor.role,
                reason="Obligation registered into Contract Knowledge review queue.",
                evidence_references=saved.provenance,
            )
        )
        self._audit(
            actor=actor,
            contract_id=contract_id,
            entity_type="OBLIGATION",
            entity_id=saved.obligation_id,
            action="OBLIGATION_REGISTERED",
            new_state={"state": saved.lifecycle_state.value, "category": saved.category.value},
        )
        self._commit_if_pg()
        return saved

    def promote_from_extraction_candidate(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        candidate: PersistedObligationCandidateDTO,
        category: ObligationCategory,
        responsible_party: str,
        beneficiary: str,
        expected_action: str,
        contract_version_id: Optional[str] = None,
    ) -> ContractObligationRecord:
        """Promote an eligible Task 8/8B human-approved extraction candidate without bypassing AI_REVIEW_GATE_REQUIRED."""
        self._require_perm(actor, "doc_intel:approve_obligation")
        if candidate.tenant_id != self._tenant(actor):
            raise ApiException(
                status_code=403,
                code="TENANT_MISMATCH",
                message="Cross-tenant obligation candidate promotion is prohibited.",
            )
        if candidate.review_status not in (
            ObligationReviewStatus.APPROVED_CANDIDATE,
            ObligationReviewStatus.PROMOTED_TO_OBLIGATION,
        ):
            raise ApiException(
                status_code=409,
                code="AI_REVIEW_GATE_REQUIRED",
                message=(
                    f"Extraction candidate in status '{candidate.review_status.value}' cannot be "
                    "promoted until human review approval is recorded."
                ),
            )
        if candidate.authority_status == ContractAuthorityStatus.UNSIGNED_DRAFT:
            raise ApiException(
                status_code=409,
                code="UNSIGNED_CONTRACT_OBLIGATION_BLOCKED",
                message="Obligations extracted from an UNSIGNED_DRAFT cannot become authoritative.",
            )
        if candidate.reviewed_by_id and candidate.reviewed_by_id == str(actor.id):
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message="Segregation of Duties violation: promotion requires a second authorized reviewer.",
            )

        # Duplicate promotion prevention (unified across Task 8B and Task 13B)
        existing_promoted = self.repo.find_obligation_by_candidate(
            tenant_id=self._tenant(actor), extraction_candidate_id=candidate.candidate_id
        )
        if existing_promoted is not None:
            raise ApiException(
                status_code=409,
                code="DUPLICATE_OBLIGATION_PROMOTION",
                message=(
                    f"Extraction candidate '{candidate.candidate_id}' has already been promoted "
                    f"to authoritative obligation '{existing_promoted.obligation_id}'."
                ),
            )

        prov = [
            EvidenceProvenance(
                source_system="DocIntel",
                source_record_id=candidate.candidate_id,
                document_id=candidate.document_id,
                extraction_run_id=candidate.run_id,
                excerpt=candidate.clause_reference or candidate.summary,
            )
        ]
        obl = self.register_obligation(
            actor=actor,
            contract_id=contract_id,
            contract_version_id=contract_version_id,
            category=category,
            title=candidate.summary[:255],
            description=candidate.summary,
            responsible_party=responsible_party,
            beneficiary=beneficiary,
            expected_action=expected_action,
            tolerance_threshold=candidate.threshold_or_target,
            origin_type=OriginType.AI_EXTRACTED,
            source_document_ref=candidate.document_id,
            provenance=prov,
            extraction_run_id=candidate.run_id,
            extraction_candidate_id=candidate.candidate_id,
        )
        # Record human approval metadata from Task 8/8B review
        approved = self.repo.save_obligation(
            obl.model_copy(
                update={
                    "lifecycle_state": ObligationLifecycleState.APPROVED,
                    "review_status": ReviewStatus.APPROVED,
                    "approved_by": str(actor.id),
                    "approved_at": utcnow(),
                    "approval_rationale": "Promoted from Task 8/8B human-approved extraction candidate.",
                    "updated_at": utcnow(),
                }
            )
        )
        self.repo.append_obligation_transition(
            ObligationTransitionRecord(
                tenant_id=self._tenant(actor),
                obligation_id=approved.obligation_id,
                previous_state=ObligationLifecycleState.PENDING_REVIEW,
                new_state=ObligationLifecycleState.APPROVED,
                actor_id=str(actor.id),
                actor_role=actor.role,
                reason="Promoted from Task 8/8B approved extraction candidate.",
                evidence_references=prov,
            )
        )
        self._commit_if_pg()
        return approved

    def review_obligation(
        self,
        *,
        actor: CurrentUser,
        obligation_id: str,
        decision: str,
        rationale: str,
        evidence_references: Optional[list[EvidenceProvenance]] = None,
        is_ai_actor: bool = False,
    ) -> ContractObligationRecord:
        """Approve or reject an obligation with concurrency lock, RBAC, and SoD."""
        decision_upper = decision.strip().upper()
        if decision_upper not in ("APPROVE", "REJECT"):
            raise ApiException(
                status_code=422,
                code="INVALID_REVIEW_DECISION",
                message="Review decision must be APPROVE or REJECT.",
            )
        target = (
            ObligationLifecycleState.APPROVED
            if decision_upper == "APPROVE"
            else ObligationLifecycleState.REJECTED
        )
        return self.transition_obligation(
            actor=actor,
            obligation_id=obligation_id,
            target_state=target,
            reason=rationale or f"Human review decision: {decision_upper}",
            evidence_references=evidence_references,
            is_ai_actor=is_ai_actor,
        )

    def correct_obligation(
        self,
        *,
        actor: CurrentUser,
        obligation_id: str,
        corrections: dict[str, Any],
        reason: str,
    ) -> ContractObligationRecord:
        self._require_perm(actor, "doc_intel:submit_correction")
        tenant_id = self._tenant(actor)

        # Explicitly block arbitrary lifecycle_state changes via correction endpoint
        forbidden = {"lifecycle_state", "authority_status", "approved_by", "review_status"}
        attempted_forbidden = forbidden.intersection(corrections.keys())
        if attempted_forbidden:
            raise ApiException(
                status_code=409,
                code="ARBITRARY_STATE_CHANGE_FORBIDDEN",
                message=(
                    f"Cannot modify protected lifecycle fields {sorted(attempted_forbidden)} "
                    "via generic correction. Use explicit transition/review APIs."
                ),
            )

        with self.repo.entity_lock(f"obl:{tenant_id}:{obligation_id}"):
            obl = self.repo.get_obligation(tenant_id=tenant_id, obligation_id=obligation_id)
            if obl is None:
                raise ApiException(
                    status_code=404,
                    code="OBLIGATION_NOT_FOUND",
                    message=f"Obligation '{obligation_id}' not found in your tenant.",
                )
            allowed_fields = {
                "title",
                "description",
                "expected_action",
                "expected_quantity",
                "expected_value",
                "currency",
                "unit_of_measurement",
                "tolerance_threshold",
                "due_date",
                "frequency",
                "severity",
            }
            before = {}
            updates: dict[str, Any] = {}
            for k, v in corrections.items():
                if k in allowed_fields:
                    before[k] = getattr(obl, k)
                    updates[k] = v

            history = list(obl.correction_history)
            history.append(
                {
                    "actor_id": str(actor.id),
                    "actor_role": actor.role,
                    "reason": reason,
                    "before": {k: str(v) if isinstance(v, (Decimal, date)) else v for k, v in before.items()},
                    "after": {k: str(v) if isinstance(v, (Decimal, date)) else v for k, v in updates.items()},
                    "timestamp": utcnow().isoformat(),
                }
            )
            updates["correction_history"] = history
            updates["updated_at"] = utcnow()
            updated = self.repo.save_obligation(obl.model_copy(update=updates))
            self._audit(
                actor=actor,
                contract_id=obl.contract_id,
                entity_type="OBLIGATION",
                entity_id=obl.obligation_id,
                action="OBLIGATION_FACT_CORRECTED",
                reason=reason,
                previous_state=before,
                new_state={k: str(v) if isinstance(v, (Decimal, date)) else v for k, v in updates.items() if k != "correction_history"},
            )
            return updated

    def transition_obligation(
        self,
        *,
        actor: CurrentUser,
        obligation_id: str,
        target_state: ObligationLifecycleState,
        reason: str,
        comments: str = "",
        evidence_references: Optional[list[EvidenceProvenance]] = None,
        as_of_date: Optional[date] = None,
        superseded_by_obligation_id: Optional[str] = None,
        is_ai_actor: bool = False,
    ) -> ContractObligationRecord:
        tenant_id = self._tenant(actor)
        eval_date = as_of_date or date.today()

        with self.repo.entity_lock(f"obl:{tenant_id}:{obligation_id}"):
            obl = self.repo.get_obligation(
                tenant_id=tenant_id, obligation_id=obligation_id, for_update=True
            )
            if obl is None:
                self._rollback_if_pg()
                raise ApiException(
                    status_code=404,
                    code="OBLIGATION_NOT_FOUND",
                    message=f"Obligation '{obligation_id}' not found in your tenant.",
                )

            # Resolve live contractual authority before activating
            auth_res = self.resolve_authority(
                actor=actor,
                contract_id=obl.contract_id,
                as_of_date=eval_date,
                record_history=False,
            )

            try:
                validate_obligation_lifecycle_transition(
                    current_state=obl.lifecycle_state,
                    target_state=target_state,
                    actor=actor,
                    origin_type=obl.origin_type,
                    proposed_by=obl.proposed_by,
                    approved_by=obl.approved_by,
                    contract_authority_status=auth_res.overall_authority_status,
                    start_date=obl.start_date,
                    expiry_date=obl.expiry_date,
                    as_of_date=eval_date,
                    superseded_by_obligation_id=superseded_by_obligation_id,
                    is_ai_actor=is_ai_actor,
                )
            except Exception:
                self._rollback_if_pg()
                raise

            if superseded_by_obligation_id:
                replacement = self.repo.get_obligation(
                    tenant_id=tenant_id, obligation_id=superseded_by_obligation_id
                )
                if replacement is None or replacement.contract_id != obl.contract_id:
                    raise ApiException(
                        status_code=404,
                        code="REPLACEMENT_OBLIGATION_NOT_FOUND",
                        message="Superseding obligation must exist on the same contract in the same tenant.",
                    )

            updates: dict[str, Any] = {
                "lifecycle_state": target_state,
                "updated_at": utcnow(),
            }
            if target_state == ObligationLifecycleState.APPROVED:
                updates.update(
                    {
                        "review_status": ReviewStatus.APPROVED,
                        "approved_by": str(actor.id),
                        "approved_at": utcnow(),
                        "approval_rationale": reason,
                        "authority_status": (
                            AuthorityStatus.AUTHORITATIVE
                            if auth_res.overall_authority_status == AuthorityStatus.AUTHORITATIVE
                            else auth_res.overall_authority_status
                        ),
                    }
                )
            elif target_state == ObligationLifecycleState.REJECTED:
                updates.update(
                    {
                        "review_status": ReviewStatus.REJECTED,
                        "authority_status": AuthorityStatus.UNVERIFIED,
                        "approval_rationale": reason,
                    }
                )
            elif target_state == ObligationLifecycleState.ACTIVE:
                updates["authority_status"] = AuthorityStatus.AUTHORITATIVE
            elif target_state == ObligationLifecycleState.SUPERSEDED:
                updates["authority_status"] = AuthorityStatus.SUPERSEDED
                updates["superseded_by_obligation_id"] = superseded_by_obligation_id
            elif target_state == ObligationLifecycleState.EXPIRED:
                updates["authority_status"] = AuthorityStatus.EXPIRED

            updated = self.repo.save_obligation(obl.model_copy(update=updates))
            self.repo.append_obligation_transition(
                ObligationTransitionRecord(
                    tenant_id=tenant_id,
                    obligation_id=obl.obligation_id,
                    previous_state=obl.lifecycle_state,
                    new_state=target_state,
                    actor_id=str(actor.id),
                    actor_role=actor.role,
                    reason=reason,
                    comments=comments,
                    evidence_references=evidence_references or obl.provenance,
                )
            )
            self._audit(
                actor=actor,
                contract_id=obl.contract_id,
                entity_type="OBLIGATION",
                entity_id=obl.obligation_id,
                action=f"OBLIGATION_TRANSITION_{target_state.value}",
                reason=reason,
                previous_state={"state": obl.lifecycle_state.value},
                new_state={"state": updated.lifecycle_state.value, "authority_status": updated.authority_status.value},
            )
            self._commit_if_pg()
            return updated

    def list_obligations(
        self, *, actor: CurrentUser, contract_id: Optional[str] = None
    ) -> list[ContractObligationRecord]:
        if contract_id is not None:
            self._require_contract(actor=actor, contract_id=contract_id)
        return self.repo.list_obligations(tenant_id=self._tenant(actor), contract_id=contract_id)

    def get_obligation(self, *, actor: CurrentUser, obligation_id: str) -> ContractObligationRecord:
        obl = self.repo.get_obligation(tenant_id=self._tenant(actor), obligation_id=obligation_id)
        if obl is None:
            raise ApiException(
                status_code=404,
                code="OBLIGATION_NOT_FOUND",
                message=f"Obligation '{obligation_id}' not found in your tenant.",
            )
        return obl

    def list_obligation_history(
        self, *, actor: CurrentUser, obligation_id: str
    ) -> list[ObligationTransitionRecord]:
        self.get_obligation(actor=actor, obligation_id=obligation_id)
        return self.repo.list_obligation_transitions(
            tenant_id=self._tenant(actor), obligation_id=obligation_id
        )

    # ── Structured Clauses & Terms ───────────────────────────────────────────

    def register_clause(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        contract_version_id: str,
        clause_ref: str,
        clause_category: ClauseCategory,
        original_clause_text: str,
        normalized_terms: dict[str, Any],
        is_ambiguous: bool = False,
        ambiguity_note: Optional[str] = None,
        source_location: Optional[EvidenceProvenance] = None,
        extraction_run_id: Optional[str] = None,
    ) -> ContractClauseRecord:
        self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)
        ver = self.repo.get_version(tenant_id=tenant_id, version_id=contract_version_id)
        if ver is None or ver.contract_id != contract_id:
            raise ApiException(
                status_code=404,
                code="CONTRACT_VERSION_NOT_FOUND",
                message=f"Contract version '{contract_version_id}' not found on contract '{contract_id}'.",
            )

        # Do not auto-convert ambiguous language into deterministic rules
        safe_normalized = {} if is_ambiguous else dict(normalized_terms)

        clause = ContractClauseRecord(
            tenant_id=tenant_id,
            contract_id=contract_id,
            contract_version_id=contract_version_id,
            clause_ref=clause_ref.strip(),
            clause_category=clause_category,
            original_clause_text=original_clause_text,
            normalized_terms=safe_normalized,
            is_ambiguous=is_ambiguous,
            ambiguity_note=ambiguity_note,
            source_location=source_location,
            extraction_run_id=extraction_run_id,
            review_status=ReviewStatus.PENDING_REVIEW,
            authority_status=AuthorityStatus.PENDING_REVIEW,
        )
        saved = self.repo.save_clause(clause)
        self._audit(
            actor=actor,
            contract_id=contract_id,
            entity_type="CLAUSE",
            entity_id=saved.clause_id,
            action="CLAUSE_REGISTERED",
            new_state={"clause_ref": saved.clause_ref, "is_ambiguous": saved.is_ambiguous},
        )
        self._commit_if_pg()
        return saved

    def get_clause(self, *, actor: CurrentUser, clause_id: str) -> ContractClauseRecord:
        cls = self.repo.get_clause(tenant_id=self._tenant(actor), clause_id=clause_id)
        if cls is None:
            raise ApiException(
                status_code=404,
                code="CLAUSE_NOT_FOUND",
                message=f"Clause '{clause_id}' not found in your tenant.",
            )
        return cls

    def list_clauses(self, *, actor: CurrentUser, contract_id: str) -> list[ContractClauseRecord]:
        self._require_contract(actor=actor, contract_id=contract_id)
        return self.repo.list_clauses(tenant_id=self._tenant(actor), contract_id=contract_id)

    # ── Conflict Resolution ──────────────────────────────────────────────────

    def resolve_conflict(
        self,
        *,
        actor: CurrentUser,
        contract_id: str,
        conflict_id: str,
        winning_entity_id: str,
        resolution_rationale: str,
    ) -> ContractConflictRecord:
        self._require_perm(actor, "contract:review_amendment")
        self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)

        with self.repo.entity_lock(f"cnf:{tenant_id}:{conflict_id}"):
            cnf = self.repo.get_conflict(
                tenant_id=tenant_id, conflict_id=conflict_id, for_update=True
            )
            if cnf is None or cnf.contract_id != contract_id:
                self._rollback_if_pg()
                raise ApiException(
                    status_code=404,
                    code="CONFLICT_NOT_FOUND",
                    message=f"Conflict '{conflict_id}' not found on contract '{contract_id}'.",
                )
            if cnf.status == ConflictStatus.RESOLVED:
                self._rollback_if_pg()
                raise ApiException(
                    status_code=409,
                    code="CONFLICT_ALREADY_RESOLVED",
                    message=f"Conflict '{conflict_id}' has already been resolved.",
                )
            if winning_entity_id not in cnf.conflicting_entity_ids:
                self._rollback_if_pg()
                raise ApiException(
                    status_code=422,
                    code="INVALID_WINNING_ENTITY",
                    message="winning_entity_id must be one of the conflicting_entity_ids.",
                )

            updated = self.repo.save_conflict(
                cnf.model_copy(
                    update={
                        "status": ConflictStatus.RESOLVED,
                        "winning_entity_id": winning_entity_id,
                        "resolution_rationale": resolution_rationale,
                        "resolved_by": str(actor.id),
                        "resolved_at": utcnow(),
                    }
                )
            )
            self._audit(
                actor=actor,
                contract_id=contract_id,
                entity_type="CONFLICT",
                entity_id=updated.conflict_id,
                action="CONFLICT_RESOLVED",
                reason=resolution_rationale,
                previous_state={"status": cnf.status.value},
                new_state={"status": updated.status.value, "winning_entity_id": winning_entity_id},
            )
            self._commit_if_pg()
            return updated

    # ── Evidence & Provenance Aggregation ────────────────────────────────────

    def get_contract_evidence(self, *, actor: CurrentUser, contract_id: str) -> dict[str, Any]:
        contract = self._require_contract(actor=actor, contract_id=contract_id)
        tenant_id = self._tenant(actor)
        versions = self.repo.list_versions(tenant_id=tenant_id, contract_id=contract_id)
        amendments = self.repo.list_amendments(tenant_id=tenant_id, contract_id=contract_id)
        obligations = self.repo.list_obligations(tenant_id=tenant_id, contract_id=contract_id)
        clauses = self.repo.list_clauses(tenant_id=tenant_id, contract_id=contract_id)

        evidence_items: list[dict[str, Any]] = []
        for p in contract.provenance:
            evidence_items.append({"scope": "CONTRACT", "entityId": contract.contract_id, **p.model_dump(mode="json")})
        for v in versions:
            for p in v.provenance:
                evidence_items.append({"scope": "VERSION", "entityId": v.version_id, **p.model_dump(mode="json")})
        for a in amendments:
            for p in a.evidence_references:
                evidence_items.append({"scope": "AMENDMENT", "entityId": a.amendment_id, **p.model_dump(mode="json")})
        for o in obligations:
            for p in o.provenance:
                evidence_items.append({"scope": "OBLIGATION", "entityId": o.obligation_id, **p.model_dump(mode="json")})
        for c in clauses:
            if c.source_location:
                evidence_items.append({"scope": "CLAUSE", "entityId": c.clause_id, **c.source_location.model_dump(mode="json")})

        return {
            "contractId": contract.contract_id,
            "contractReference": contract.contract_reference,
            "originalDocumentRefs": contract.original_document_refs,
            "evidenceCount": len(evidence_items),
            "evidence": evidence_items,
        }


_DEFAULT_SERVICE: Optional[ContractKnowledgeService] = None


def get_contract_knowledge_service() -> ContractKnowledgeService:
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = ContractKnowledgeService()
    return _DEFAULT_SERVICE
