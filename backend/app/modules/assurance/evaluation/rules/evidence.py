"""Email, Unverified Supplier Claims & Conflicting Evidence Rules (EVAL-EVD-01..02)."""
from __future__ import annotations

from app.modules.assurance.evaluation.findings import build_finding
from app.modules.assurance.evaluation.rules.contractual import AuthoritativeContractContext
from app.modules.assurance.evaluation.schemas import (
    AssuranceFinding,
    EvidencePointer,
    FindingCategory,
    FindingClassification,
    FindingSeverity,
)
from app.modules.correlation.schemas import CorrelationRecord, CorrelationState
from app.modules.normalization.schemas import NormalizedRecordResult

_CLAIM_KEYWORDS = (
    "dispute",
    "resolved",
    "corrected",
    "delivered in full",
    "full quantity",
    "approved verbally",
    "new price",
    "price increase",
    "already shipped",
    "waive",
)


def evaluate_evidence_rules(
    *,
    tenant_id: str,
    evaluation_id: str,
    evaluation_version: int,
    evaluated_at_utc: str,
    ctr_ctx: AuthoritativeContractContext,
    email_threads: list[NormalizedRecordResult],
    email_messages: list[NormalizedRecordResult],
    correlations: list[CorrelationRecord],
) -> list[AssuranceFinding]:
    findings: list[AssuranceFinding] = []

    # EVAL-EVD-01: Unanswered supplier clarification threads -> INSUFFICIENT_EVIDENCE
    for thread in email_threads:
        tp = thread.canonical_payload or {}
        if tp.get("supplier_responded") is False:
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-EVD-01",
                    discriminator=f"NO_RESPONSE:{tp.get('thread_key') or thread.source_record_id}",
                    category=FindingCategory.EVIDENCE,
                    classification=FindingClassification.INSUFFICIENT_EVIDENCE,
                    severity=FindingSeverity.MEDIUM,
                    supplier_code=tp.get("supplier_code"),
                    contract_number=tp.get("contract_number") or ctr_ctx.contract_number,
                    po_number=tp.get("po_number"),
                    invoice_number=tp.get("invoice_number"),
                    explanation=(
                        f"Email thread '{tp.get('subject')}' ({tp.get('thread_key')}) has no supplier clarification response yet. "
                        "Classified as INSUFFICIENT_EVIDENCE pending supplier documentation."
                    ),
                    expected_value="Verified supplier clarification response",
                    observed_value="supplier_responded=False",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=thread.source_system.value,
                            entity_type=thread.entity_type.value,
                            source_record_id=thread.source_record_id,
                            canonical_id=thread.canonical_id,
                            evidence_role="OPERATIONAL",
                        )
                    ],
                    missing_evidence=[f"Supplier response on thread {tp.get('thread_key')}"],
                    recommended_next_action="Follow up with supplier via authorized channel before making a compliance determination.",
                )
            )

    # EVAL-EVD-02: Supplier email claims tagged SUPPLIER_CLAIM_UNVERIFIED + conflicting correlations
    for msg in email_messages:
        mp = msg.canonical_payload or {}
        direction = str(mp.get("direction") or "").upper()
        body_lower = f"{mp.get('subject') or ''} {mp.get('body_text') or ''}".lower()
        matched_kw = [kw for kw in _CLAIM_KEYWORDS if kw in body_lower]
        if direction == "INBOUND" and matched_kw:
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-EVD-02",
                    discriminator=f"EMAIL_CLAIM:{mp.get('message_id') or msg.source_record_id}",
                    category=FindingCategory.EVIDENCE,
                    classification=FindingClassification.CONFLICTING_EVIDENCE,
                    severity=FindingSeverity.MEDIUM,
                    supplier_code=mp.get("supplier_code"),
                    contract_number=mp.get("contract_number") or ctr_ctx.contract_number,
                    po_number=mp.get("po_number"),
                    invoice_number=mp.get("invoice_number"),
                    explanation=(
                        f"Inbound supplier email '{mp.get('subject')}' contains unverified supplier claim(s) "
                        f"({', '.join(matched_kw[:3])}). Email content is supporting evidence only, never contractual authority."
                    ),
                    expected_value="Independent ERP/QMS/signed-contract verification",
                    observed_value=f"Unverified supplier email claim ({mp.get('message_id')})",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=msg.source_system.value,
                            entity_type=msg.entity_type.value,
                            source_record_id=msg.source_record_id,
                            canonical_id=msg.canonical_id,
                            evidence_role="SUPPLIER_CLAIM_UNVERIFIED",
                            excerpt=str(mp.get("body_text") or "")[:200],
                        )
                    ],
                    conflicting_evidence=[f"Unverified supplier claim in email {mp.get('message_id')}"],
                    recommended_next_action="Reconcile supplier email claim against authoritative ERP, QMS, and signed contract records.",
                )
            )

    # Surface ambiguous or conflicting correlations explicitly
    for corr in correlations:
        if corr.state == CorrelationState.AMBIGUOUS or corr.conflicting_evidence:
            findings.append(
                build_finding(
                    tenant_id=tenant_id,
                    evaluation_id=evaluation_id,
                    evaluation_version=evaluation_version,
                    evaluated_at_utc=evaluated_at_utc,
                    rule_id="EVAL-EVD-02",
                    discriminator=f"CORR_CONFLICT:{corr.correlation_id}",
                    category=FindingCategory.EVIDENCE,
                    classification=FindingClassification.CONFLICTING_EVIDENCE,
                    severity=FindingSeverity.HIGH if corr.state == CorrelationState.AMBIGUOUS else FindingSeverity.MEDIUM,
                    explanation=(
                        f"Cross-source correlation {corr.relationship_type.value} ({corr.source_record_id} <-> {corr.target_record_id}) "
                        f"is in state {corr.state.value} with {len(corr.conflicting_evidence)} conflict(s)."
                    ),
                    expected_value="Unambiguous VERIFIED cross-source correlation",
                    observed_value=f"{corr.state.value} ({corr.rule_id})",
                    supporting_evidence=[
                        EvidencePointer(
                            source_system=corr.source_system,
                            entity_type=corr.source_entity_type,
                            source_record_id=corr.source_record_id,
                            canonical_id=corr.source_canonical_id,
                            correlation_id=corr.correlation_id,
                            correlation_state=corr.state.value,
                            evidence_role="CONFLICTING",
                        )
                    ],
                    correlation_states=[corr.state.value],
                    conflicting_evidence=[c.description for c in corr.conflicting_evidence]
                    or [f"Ambiguous correlation {corr.correlation_id}"],
                    recommended_next_action="Resolve correlation ambiguity or conflict via human review prior to compliance action.",
                )
            )

    return findings
