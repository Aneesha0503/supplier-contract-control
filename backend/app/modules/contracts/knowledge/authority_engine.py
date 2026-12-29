"""Deterministic Contractual Authority & Precedence Engine.

Evaluates the 8-level contractual hierarchy for a given `as_of_date`:
  1. Executed original contract
  2. Executed and effective amendments
  3. Executed but not-yet-effective amendments (PENDING_EFFECTIVE_DATE)
  4. Approved but unsigned amendments (PENDING_EXECUTION)
  5. Unsigned drafts (PENDING_REVIEW / UNVERIFIED)
  6. Unverified supplier claims (UNVERIFIED)
  7. AI-extracted candidate obligations (PENDING_REVIEW)
  8. Human-reviewed authoritative obligations (AUTHORITATIVE)

Critical invariants:
  - Upload/ingestion timestamp (`uploaded_at` / `created_at`) is NEVER used for precedence.
  - Ambiguous or overlapping conflicting amendments are NEVER auto-resolved; they return CONFLICTED.
  - Every resolution is deterministic, explainable, and traceable to evidence provenance.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    AuthorityItemAssessment,
    AuthorityResolutionResult,
    AuthorityStatus,
    ConflictStatus,
    ContractAmendmentRecord,
    ContractClauseRecord,
    ContractConflictRecord,
    ContractKnowledgeRecord,
    ContractObligationRecord,
    ContractVersionRecord,
    EvidenceProvenance,
    ExecutionStatus,
    ObligationLifecycleState,
    OriginType,
    ReviewStatus,
)


def _assess_version(
    version: ContractVersionRecord, *, as_of_date: date
) -> AuthorityItemAssessment:
    if version.execution_status == ExecutionStatus.DRAFT:
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.PENDING_REVIEW,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason="Draft version is unsigned and cannot carry contractual authority.",
            evidence_references=version.provenance,
        )
    if version.execution_status == ExecutionStatus.APPROVED_UNSIGNED:
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.PENDING_EXECUTION,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason="Approved version awaits formal execution signature evidence.",
            evidence_references=version.provenance,
        )
    if version.execution_status == ExecutionStatus.SUPERSEDED or version.superseded_by_version_id:
        # Still check if it was effective historically on as_of_date
        if version.effective_date <= as_of_date and (
            version.expiry_date is None or as_of_date <= version.expiry_date
        ):
            return AuthorityItemAssessment(
                entity_type="CONTRACT_VERSION",
                entity_id=version.version_id,
                reference=version.version_number,
                authority_status=AuthorityStatus.SUPERSEDED,
                effective_date=version.effective_date,
                expiry_date=version.expiry_date,
                reason="Historical executed version was superseded by a newer version.",
                evidence_references=version.provenance,
            )
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.SUPERSEDED,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason="Version has been superseded.",
            evidence_references=version.provenance,
        )
    if version.execution_status in (ExecutionStatus.TERMINATED, ExecutionStatus.EXPIRED):
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.EXPIRED,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason=f"Version execution status is {version.execution_status.value}.",
            evidence_references=version.provenance,
        )
    if version.execution_status != ExecutionStatus.EXECUTED:
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.UNVERIFIED,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason=f"Version execution status '{version.execution_status.value}' is not executed.",
            evidence_references=version.provenance,
        )
    if version.effective_date > as_of_date:
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.PENDING_EFFECTIVE_DATE,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason=(
                f"Executed version is not yet effective until {version.effective_date.isoformat()} "
                f"(as_of_date={as_of_date.isoformat()})."
            ),
            evidence_references=version.provenance,
        )
    if version.expiry_date is not None and version.expiry_date < as_of_date:
        return AuthorityItemAssessment(
            entity_type="CONTRACT_VERSION",
            entity_id=version.version_id,
            reference=version.version_number,
            authority_status=AuthorityStatus.EXPIRED,
            effective_date=version.effective_date,
            expiry_date=version.expiry_date,
            reason=f"Executed version expired on {version.expiry_date.isoformat()}.",
            evidence_references=version.provenance,
        )
    return AuthorityItemAssessment(
        entity_type="CONTRACT_VERSION",
        entity_id=version.version_id,
        reference=version.version_number,
        authority_status=AuthorityStatus.AUTHORITATIVE,
        effective_date=version.effective_date,
        expiry_date=version.expiry_date,
        reason="Executed contract version is effective as of the evaluation date.",
        evidence_references=version.provenance,
    )


def _assess_amendment(
    amd: ContractAmendmentRecord, *, as_of_date: date
) -> AuthorityItemAssessment:
    if amd.origin_type == OriginType.SUPPLIER_CLAIM:
        return AuthorityItemAssessment(
            entity_type="SUPPLIER_CLAIM",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.UNVERIFIED,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason="Unverified supplier claim cannot modify contractual terms.",
            evidence_references=amd.evidence_references,
        )
    if amd.lifecycle_state in (
        AmendmentLifecycleState.DRAFT,
        AmendmentLifecycleState.SUBMITTED,
        AmendmentLifecycleState.UNDER_REVIEW,
    ):
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.PENDING_REVIEW,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason=f"Amendment is in state {amd.lifecycle_state.value} (unsigned draft/review).",
            evidence_references=amd.evidence_references,
        )
    if amd.lifecycle_state == AmendmentLifecycleState.APPROVED:
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.PENDING_EXECUTION,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason="Amendment is human-approved but unsigned; formal execution is required.",
            evidence_references=amd.evidence_references,
        )
    if amd.lifecycle_state in (
        AmendmentLifecycleState.REJECTED,
        AmendmentLifecycleState.WITHDRAWN,
    ):
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.UNVERIFIED,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason=f"Amendment was {amd.lifecycle_state.value} and carries no authority.",
            evidence_references=amd.evidence_references,
        )
    if amd.lifecycle_state == AmendmentLifecycleState.SUPERSEDED:
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.SUPERSEDED,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason="Amendment has been superseded by a subsequent executed amendment.",
            evidence_references=amd.evidence_references,
        )
    # EXECUTED or EFFECTIVE
    if not amd.executed_document_ref or not amd.executed_document_sha256:
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.PENDING_EXECUTION,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason="Executed amendment lacks verifiable signed document checksum.",
            evidence_references=amd.evidence_references,
        )
    if amd.effective_date > as_of_date:
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.PENDING_EFFECTIVE_DATE,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason=(
                f"Executed amendment takes effect on {amd.effective_date.isoformat()}, "
                f"which is after {as_of_date.isoformat()}."
            ),
            evidence_references=amd.evidence_references,
        )
    if amd.expiry_date is not None and amd.expiry_date < as_of_date:
        return AuthorityItemAssessment(
            entity_type="AMENDMENT",
            entity_id=amd.amendment_id,
            reference=amd.amendment_reference,
            authority_status=AuthorityStatus.EXPIRED,
            effective_date=amd.effective_date,
            expiry_date=amd.expiry_date,
            reason=f"Executed amendment expired on {amd.expiry_date.isoformat()}.",
            evidence_references=amd.evidence_references,
        )
    return AuthorityItemAssessment(
        entity_type="AMENDMENT",
        entity_id=amd.amendment_id,
        reference=amd.amendment_reference,
        authority_status=AuthorityStatus.AUTHORITATIVE,
        effective_date=amd.effective_date,
        expiry_date=amd.expiry_date,
        reason="Executed amendment is effective as of the evaluation date.",
        evidence_references=amd.evidence_references,
    )


def assess_obligation_authority(
    obl: ContractObligationRecord,
    *,
    contract_authority: AuthorityStatus,
    as_of_date: date,
) -> AuthorityItemAssessment:
    if obl.origin_type == OriginType.SUPPLIER_CLAIM:
        status = AuthorityStatus.UNVERIFIED
        reason = "Unverified supplier claim cannot establish an authoritative obligation."
    elif obl.lifecycle_state == ObligationLifecycleState.SUPERSEDED:
        status = AuthorityStatus.SUPERSEDED
        reason = f"Superseded by obligation {obl.superseded_by_obligation_id}."
    elif obl.lifecycle_state in (
        ObligationLifecycleState.REJECTED,
        ObligationLifecycleState.WITHDRAWN,
    ):
        status = AuthorityStatus.UNVERIFIED
        reason = f"Obligation is {obl.lifecycle_state.value}."
    elif obl.lifecycle_state == ObligationLifecycleState.EXPIRED or (
        obl.expiry_date is not None and obl.expiry_date < as_of_date
    ):
        status = AuthorityStatus.EXPIRED
        reason = "Obligation has expired."
    elif obl.origin_type == OriginType.AI_EXTRACTED and obl.review_status != ReviewStatus.APPROVED:
        status = AuthorityStatus.PENDING_REVIEW
        reason="AI-extracted obligation candidate requires human review and approval."
    elif contract_authority == AuthorityStatus.CONFLICTED:
        status = AuthorityStatus.CONFLICTED
        reason="Underlying contract has unresolved conflicts."
    elif contract_authority != AuthorityStatus.AUTHORITATIVE:
        status = contract_authority
        reason=f"Underlying contract authority is {contract_authority.value}."
    elif obl.start_date is not None and obl.start_date > as_of_date:
        status = AuthorityStatus.PENDING_EFFECTIVE_DATE
        reason=f"Obligation start date {obl.start_date.isoformat()} is in the future."
    elif obl.lifecycle_state in (
        ObligationLifecycleState.ACTIVE,
        ObligationLifecycleState.FULFILLED,
        ObligationLifecycleState.BREACHED,
        ObligationLifecycleState.APPROVED,
    ):
        status = AuthorityStatus.AUTHORITATIVE
        reason="Human-reviewed obligation backed by authoritative executed contract terms."
    else:
        status = AuthorityStatus.PENDING_REVIEW
        reason=f"Obligation in state {obl.lifecycle_state.value} is not yet approved/active."

    return AuthorityItemAssessment(
        entity_type="OBLIGATION",
        entity_id=obl.obligation_id,
        reference=f"{obl.category.value}:{obl.title}",
        authority_status=status,
        effective_date=obl.start_date,
        expiry_date=obl.expiry_date,
        reason=reason,
        evidence_references=obl.provenance,
    )


class ContractAuthorityEngine:
    """Stateless deterministic resolver for contractual authority & amendment precedence."""

    def resolve(
        self,
        *,
        contract: ContractKnowledgeRecord,
        versions: list[ContractVersionRecord],
        amendments: list[ContractAmendmentRecord],
        obligations: list[ContractObligationRecord],
        clauses: list[ContractClauseRecord],
        existing_conflicts: list[ContractConflictRecord],
        as_of_date: date,
    ) -> AuthorityResolutionResult:
        assessments: list[AuthorityItemAssessment] = []
        reasoning: list[str] = []
        evidence: list[EvidenceProvenance] = list(contract.provenance)
        detected_conflicts: list[ContractConflictRecord] = [
            c for c in existing_conflicts if c.status in (ConflictStatus.OPEN, ConflictStatus.UNDER_REVIEW)
        ]

        # 1. Assess all contract versions (NEVER sorted by uploaded_at; sorted by effective_date, sequence_number)
        ordered_versions = sorted(
            versions, key=lambda v: (v.effective_date, v.sequence_number)
        )
        effective_versions: list[ContractVersionRecord] = []
        for v in ordered_versions:
            assess = _assess_version(v, as_of_date=as_of_date)
            assessments.append(assess)
            if assess.authority_status == AuthorityStatus.AUTHORITATIVE:
                effective_versions.append(v)

        authoritative_version: ContractVersionRecord | None = None
        if effective_versions:
            # Precedence: highest sequence_number among executed effective versions
            authoritative_version = effective_versions[-1]
            reasoning.append(
                f"Base authoritative version selected: {authoritative_version.version_number} "
                f"(seq={authoritative_version.sequence_number}, effective={authoritative_version.effective_date.isoformat()}). "
                "Upload timestamp ignored."
            )
            evidence.extend(authoritative_version.provenance)
        else:
            reasoning.append(
                f"No executed effective contract version found for as_of_date={as_of_date.isoformat()}."
            )

        # 2. Assess all amendments (ordered by effective_date, amendment_number — NEVER uploaded_at)
        ordered_amendments = sorted(
            amendments, key=lambda a: (a.effective_date, a.amendment_number)
        )
        authoritative_amendments: list[ContractAmendmentRecord] = []
        for amd in ordered_amendments:
            assess = _assess_amendment(amd, as_of_date=as_of_date)
            assessments.append(assess)
            if assess.authority_status == AuthorityStatus.AUTHORITATIVE:
                authoritative_amendments.append(amd)
                evidence.extend(amd.evidence_references)

        # 3. Detect conflicting amendments: two authoritative amendments with the SAME
        #    effective_date modifying the same clause/term without an explicit supersession link
        superseded_ids = {
            a.supersedes_amendment_id
            for a in authoritative_amendments
            if a.supersedes_amendment_id
        }
        active_amendments = [
            a for a in authoritative_amendments if a.amendment_id not in superseded_ids
        ]

        # Check for resolved conflicts that already designate a winner
        resolved_pairs: dict[frozenset[str], str] = {}
        for c in existing_conflicts:
            if c.status == ConflictStatus.RESOLVED and c.winning_entity_id:
                resolved_pairs[frozenset(c.conflicting_entity_ids)] = c.winning_entity_id

        # Detect same-date overlapping term conflicts
        by_date: dict[date, list[ContractAmendmentRecord]] = {}
        for amd in active_amendments:
            by_date.setdefault(amd.effective_date, []).append(amd)

        conflicted_amendment_ids: set[str] = set()
        for eff_dt, group in by_date.items():
            if len(group) < 2:
                continue
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    a1, a2 = group[i], group[j]
                    # Explicit supersession resolves precedence cleanly
                    if (
                        a1.supersedes_amendment_id == a2.amendment_id
                        or a2.supersedes_amendment_id == a1.amendment_id
                    ):
                        continue
                    overlapping_clauses = set(a1.changed_clauses) & set(a2.changed_clauses)
                    overlapping_terms = set(a1.proposed_revised_terms.keys()) & set(
                        a2.proposed_revised_terms.keys()
                    )
                    # Only a conflict if they actually propose different values for an overlapping term/clause
                    conflicting_keys = [
                        k
                        for k in overlapping_terms
                        if a1.proposed_revised_terms.get(k) != a2.proposed_revised_terms.get(k)
                    ]
                    if overlapping_clauses or conflicting_keys:
                        pair_key = frozenset({a1.amendment_id, a2.amendment_id})
                        if pair_key in resolved_pairs:
                            winner = resolved_pairs[pair_key]
                            loser = a2.amendment_id if winner == a1.amendment_id else a1.amendment_id
                            superseded_ids.add(loser)
                            reasoning.append(
                                f"Conflict between {a1.amendment_reference} and {a2.amendment_reference} "
                                f"resolved by human decision in favor of {winner}."
                            )
                            continue
                        conflicted_amendment_ids.add(a1.amendment_id)
                        conflicted_amendment_ids.add(a2.amendment_id)
                        affected = ", ".join(sorted(overlapping_clauses | set(conflicting_keys)))
                        already_open = any(
                            set(c.conflicting_entity_ids) == {a1.amendment_id, a2.amendment_id}
                            for c in detected_conflicts
                        )
                        if not already_open:
                            detected_conflicts.append(
                                ContractConflictRecord(
                                    tenant_id=contract.tenant_id,
                                    contract_id=contract.contract_id,
                                    conflict_type="EFFECTIVE_DATE_COLLISION",
                                    affected_clause_or_term=affected or "CONTRACT_TERMS",
                                    conflicting_entity_ids=[a1.amendment_id, a2.amendment_id],
                                    description=(
                                        f"Executed amendments {a1.amendment_reference} and "
                                        f"{a2.amendment_reference} share effective_date "
                                        f"{eff_dt.isoformat()} and modify overlapping clauses/terms "
                                        f"({affected}) without an explicit supersession chain."
                                    ),
                                    evidence_references=a1.evidence_references + a2.evidence_references,
                                )
                            )
                        reasoning.append(
                            f"CONFLICTED: {a1.amendment_reference} vs {a2.amendment_reference} on "
                            f"{eff_dt.isoformat()} for [{affected}]. Human resolution required."
                        )

        # Mark conflicted assessments explicitly
        if conflicted_amendment_ids:
            for idx, item in enumerate(assessments):
                if item.entity_id in conflicted_amendment_ids:
                    assessments[idx] = item.model_copy(
                        update={
                            "authority_status": AuthorityStatus.CONFLICTED,
                            "reason": "Conflicting same-date executed amendment requires human conflict resolution.",
                        }
                    )

        # 4. Assess clauses (flag ambiguous clauses as PENDING_REVIEW / CONFLICTED)
        for cls in clauses:
            if cls.is_ambiguous and cls.review_status != ReviewStatus.APPROVED:
                cls_status = AuthorityStatus.PENDING_REVIEW
                cls_reason = "Ambiguous clause language cannot be auto-converted into deterministic rules."
            elif cls.review_status == ReviewStatus.REJECTED:
                cls_status = AuthorityStatus.UNVERIFIED
                cls_reason = "Clause was rejected during human review."
            elif cls.review_status == ReviewStatus.PENDING_REVIEW:
                cls_status = AuthorityStatus.PENDING_REVIEW
                cls_reason = "Extracted clause awaits human verification."
            elif authoritative_version and cls.contract_version_id == authoritative_version.version_id:
                cls_status = AuthorityStatus.AUTHORITATIVE
                cls_reason = "Human-verified clause on authoritative contract version."
            else:
                cls_status = AuthorityStatus.SUPERSEDED
                cls_reason = "Clause belongs to a non-current contract version."
            assessments.append(
                AuthorityItemAssessment(
                    entity_type="CLAUSE",
                    entity_id=cls.clause_id,
                    reference=f"{cls.clause_ref} ({cls.clause_category.value})",
                    authority_status=cls_status,
                    reason=cls_reason,
                    evidence_references=[cls.source_location] if cls.source_location else [],
                )
            )

        # 5. Compute merged effective terms deterministically (base -> non-conflicted executed effective amendments)
        effective_terms: dict[str, Any] = {}
        if authoritative_version is not None:
            effective_terms.update(authoritative_version.terms_snapshot)
        else:
            effective_terms.update(
                {
                    "governing_currency": contract.governing_currency,
                    "payment_terms": contract.payment_terms,
                    "delivery_terms": contract.delivery_terms,
                }
            )

        applied_amendment_ids: list[str] = []
        for amd in active_amendments:
            if amd.amendment_id in superseded_ids or amd.amendment_id in conflicted_amendment_ids:
                continue
            effective_terms.update(amd.proposed_revised_terms)
            applied_amendment_ids.append(amd.amendment_id)
            reasoning.append(
                f"Applied executed effective amendment {amd.amendment_reference} "
                f"(effective={amd.effective_date.isoformat()}, num={amd.amendment_number})."
            )

        # 6. Determine overall contract authority status
        if detected_conflicts:
            overall_status = AuthorityStatus.CONFLICTED
        elif authoritative_version is not None:
            overall_status = AuthorityStatus.AUTHORITATIVE
        elif any(
            a.entity_type == "CONTRACT_VERSION"
            and a.authority_status == AuthorityStatus.PENDING_EFFECTIVE_DATE
            for a in assessments
        ):
            overall_status = AuthorityStatus.PENDING_EFFECTIVE_DATE
        elif any(
            a.entity_type == "CONTRACT_VERSION"
            and a.authority_status == AuthorityStatus.PENDING_EXECUTION
            for a in assessments
        ):
            overall_status = AuthorityStatus.PENDING_EXECUTION
        elif any(
            a.entity_type == "CONTRACT_VERSION"
            and a.authority_status == AuthorityStatus.EXPIRED
            for a in assessments
        ):
            overall_status = AuthorityStatus.EXPIRED
        elif contract.execution_status == ExecutionStatus.EXECUTED:
            if contract.effective_date > as_of_date:
                overall_status = AuthorityStatus.PENDING_EFFECTIVE_DATE
            elif contract.expiry_date and contract.expiry_date < as_of_date:
                overall_status = AuthorityStatus.EXPIRED
            else:
                overall_status = AuthorityStatus.AUTHORITATIVE
        elif contract.execution_status == ExecutionStatus.APPROVED_UNSIGNED:
            overall_status = AuthorityStatus.PENDING_EXECUTION
        elif contract.execution_status == ExecutionStatus.DRAFT:
            overall_status = AuthorityStatus.PENDING_REVIEW
        else:
            overall_status = AuthorityStatus.UNVERIFIED

        # 7. Assess obligations against resolved contract authority
        for obl in obligations:
            assessments.append(
                assess_obligation_authority(
                    obl, contract_authority=overall_status, as_of_date=as_of_date
                )
            )

        return AuthorityResolutionResult(
            tenant_id=contract.tenant_id,
            contract_id=contract.contract_id,
            as_of_date=as_of_date,
            overall_authority_status=overall_status,
            authoritative_version_id=(
                authoritative_version.version_id if authoritative_version else None
            ),
            applied_amendment_ids=applied_amendment_ids,
            effective_terms=effective_terms,
            assessments=assessments,
            conflicts=detected_conflicts,
            reasoning=reasoning,
            evidence_references=evidence,
        )
