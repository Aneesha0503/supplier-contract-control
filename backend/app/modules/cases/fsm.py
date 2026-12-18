"""Deterministic Backend Case State Machine (Milestone 1).

Enforces strict lifecycle invariants:
- Explicitly separates POTENTIAL_EXCEPTION, EVIDENCE_INSUFFICIENT, and CONFIRMED_NON_COMPLIANCE.
- Missing or delayed evidence (EVIDENCE_INSUFFICIENT) can NEVER transition directly to
  CONFIRMED_NON_COMPLIANCE or RECOVERY_*.
- Returning from EVIDENCE_INSUFFICIENT -> UNDER_INVESTIGATION REQUIRES newly linked,
  human-verified supporting evidence recorded since evidence_insufficient_since.
- CONFIRMED_NON_COMPLIANCE requires at least one human-verified EvidenceItem and an authorized role.
- RECOVERY_APPROVED enforces RBAC + Segregation of Duties (approver != submitter).
- CLOSED enforces all 4 Verified Closure Gates.
- All invalid transitions return HTTP 409 Conflict.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Optional
from uuid import UUID

from app.core.schemas import ApiException
from app.core.security import CurrentUser


class CaseLifecycleState(StrEnum):
    POTENTIAL_EXCEPTION = "POTENTIAL_EXCEPTION"
    UNDER_INVESTIGATION = "UNDER_INVESTIGATION"
    EVIDENCE_INSUFFICIENT = "EVIDENCE_INSUFFICIENT"
    SUPPLIER_CLARIFICATION = "SUPPLIER_CLARIFICATION"
    CONFIRMED_NON_COMPLIANCE = "CONFIRMED_NON_COMPLIANCE"
    RECOVERY_PENDING_APPROVAL = "RECOVERY_PENDING_APPROVAL"
    RECOVERY_APPROVED = "RECOVERY_APPROVED"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"
    DISMISSED = "DISMISSED"


TERMINAL_STATES: set[CaseLifecycleState] = {
    CaseLifecycleState.CLOSED,
    CaseLifecycleState.DISMISSED,
}

VALID_TRANSITIONS: dict[CaseLifecycleState, set[CaseLifecycleState]] = {
    CaseLifecycleState.POTENTIAL_EXCEPTION: {
        CaseLifecycleState.UNDER_INVESTIGATION,
        CaseLifecycleState.EVIDENCE_INSUFFICIENT,
        CaseLifecycleState.DISMISSED,
    },
    CaseLifecycleState.UNDER_INVESTIGATION: {
        CaseLifecycleState.EVIDENCE_INSUFFICIENT,
        CaseLifecycleState.SUPPLIER_CLARIFICATION,
        CaseLifecycleState.CONFIRMED_NON_COMPLIANCE,
        CaseLifecycleState.DISMISSED,
    },
    # HARD INVARIANT: EVIDENCE_INSUFFICIENT can NEVER jump to CONFIRMED_NON_COMPLIANCE or RECOVERY_*
    CaseLifecycleState.EVIDENCE_INSUFFICIENT: {
        CaseLifecycleState.UNDER_INVESTIGATION,
        CaseLifecycleState.DISMISSED,
    },
    CaseLifecycleState.SUPPLIER_CLARIFICATION: {
        CaseLifecycleState.UNDER_INVESTIGATION,
        CaseLifecycleState.CONFIRMED_NON_COMPLIANCE,
        CaseLifecycleState.DISMISSED,
    },
    CaseLifecycleState.CONFIRMED_NON_COMPLIANCE: {
        CaseLifecycleState.RECOVERY_PENDING_APPROVAL,
    },
    CaseLifecycleState.RECOVERY_PENDING_APPROVAL: {
        CaseLifecycleState.CONFIRMED_NON_COMPLIANCE,
        CaseLifecycleState.RECOVERY_APPROVED,
    },
    CaseLifecycleState.RECOVERY_APPROVED: {
        CaseLifecycleState.RESOLVED,
    },
    CaseLifecycleState.RESOLVED: {
        CaseLifecycleState.CLOSED,
    },
    CaseLifecycleState.CLOSED: set(),
    CaseLifecycleState.DISMISSED: set(),
}

CONFIRM_BREACH_ALLOWED_ROLES: set[str] = {
    "VP_PROCUREMENT",
    "PROCUREMENT_LEAD",
    "COMPLIANCE_AUDITOR",
    "PLATFORM_ADMIN",
}

APPROVE_RECOVERY_ALLOWED_ROLES: set[str] = {
    "VP_PROCUREMENT",
    "FINANCE_CONTROLLER",
    "PLATFORM_ADMIN",
}

CLOSURE_ALLOWED_ROLES: set[str] = {
    "VP_PROCUREMENT",
    "FINANCE_CONTROLLER",
    "PLATFORM_ADMIN",
}


@dataclass(frozen=True)
class TransitionContext:
    current_state: CaseLifecycleState
    target_state: CaseLifecycleState
    actor: CurrentUser
    reason: str
    verified_evidence_count: int
    has_new_verified_evidence_since_insufficient: bool
    claim_amount: Decimal
    has_approved_workflow: bool
    latest_workflow_submitter_id: Optional[UUID]
    has_settled_recovery: bool
    capa_completed: bool


def derive_classification(state: CaseLifecycleState) -> str:
    if state == CaseLifecycleState.EVIDENCE_INSUFFICIENT:
        return "EVIDENCE_INSUFFICIENT"
    if state in {
        CaseLifecycleState.CONFIRMED_NON_COMPLIANCE,
        CaseLifecycleState.RECOVERY_PENDING_APPROVAL,
        CaseLifecycleState.RECOVERY_APPROVED,
        CaseLifecycleState.RESOLVED,
        CaseLifecycleState.CLOSED,
    }:
        return "CONFIRMED_NON_COMPLIANCE"
    if state == CaseLifecycleState.DISMISSED:
        return "DISMISSED"
    return "POTENTIAL_EXCEPTION"


def lifecycle_to_ui_status(state: str) -> str:
    mapping = {
        CaseLifecycleState.POTENTIAL_EXCEPTION: "Draft Evidence Pack",
        CaseLifecycleState.UNDER_INVESTIGATION: "Internal Review",
        CaseLifecycleState.EVIDENCE_INSUFFICIENT: "Draft Evidence Pack",
        CaseLifecycleState.SUPPLIER_CLARIFICATION: "Issued to Supplier",
        CaseLifecycleState.CONFIRMED_NON_COMPLIANCE: "Internal Review",
        CaseLifecycleState.RECOVERY_PENDING_APPROVAL: "Internal Review",
        CaseLifecycleState.RECOVERY_APPROVED: "Settlement Agreed",
        CaseLifecycleState.RESOLVED: "Settlement Agreed",
        CaseLifecycleState.CLOSED: "Closed - Recovered",
        CaseLifecycleState.DISMISSED: "Closed - Recovered",
    }
    return mapping.get(state, "Draft Evidence Pack")


def validate_case_transition(ctx: TransitionContext) -> str:
    """Validate transition against FSM graph + enterprise guards. Returns new classification."""
    if ctx.current_state in TERMINAL_STATES:
        raise ApiException(
            status_code=409,
            code="CASE_TERMINAL_STATE",
            message=(
                f"Case is in terminal state '{ctx.current_state.value}' and cannot transition "
                f"to '{ctx.target_state.value}'."
            ),
        )

    allowed_targets = VALID_TRANSITIONS.get(ctx.current_state, set())
    if ctx.target_state not in allowed_targets:
        if (
            ctx.current_state == CaseLifecycleState.EVIDENCE_INSUFFICIENT
            and ctx.target_state
            in {
                CaseLifecycleState.CONFIRMED_NON_COMPLIANCE,
                CaseLifecycleState.RECOVERY_PENDING_APPROVAL,
                CaseLifecycleState.RECOVERY_APPROVED,
            }
        ):
            raise ApiException(
                status_code=409,
                code="EVIDENCE_INSUFFICIENT_BREACH_BLOCKED",
                message=(
                    "Missing or incomplete evidence (EVIDENCE_INSUFFICIENT) cannot transition "
                    f"directly to '{ctx.target_state.value}'. Link and verify new supporting "
                    "evidence and return to UNDER_INVESTIGATION first."
                ),
            )
        raise ApiException(
            status_code=409,
            code="INVALID_CASE_TRANSITION",
            message=(
                f"Invalid case state transition: '{ctx.current_state.value}' -> "
                f"'{ctx.target_state.value}'. Allowed targets: "
                f"{sorted(s.value for s in allowed_targets)}."
            ),
        )

    # Guard 0: Exiting EVIDENCE_INSUFFICIENT -> UNDER_INVESTIGATION requires newly linked & verified evidence
    if (
        ctx.current_state == CaseLifecycleState.EVIDENCE_INSUFFICIENT
        and ctx.target_state == CaseLifecycleState.UNDER_INVESTIGATION
        and not ctx.has_new_verified_evidence_since_insufficient
    ):
        raise ApiException(
            status_code=409,
            code="NEW_VERIFIED_EVIDENCE_REQUIRED",
            message=(
                "Cannot return from EVIDENCE_INSUFFICIENT to UNDER_INVESTIGATION until newly "
                "linked supporting evidence has been verified by an authorized reviewer."
            ),
        )

    # Guard 1: Dismissal requires explicit justification
    if ctx.target_state == CaseLifecycleState.DISMISSED and len(ctx.reason.strip()) < 5:
        raise ApiException(
            status_code=422,
            code="DISMISSAL_REASON_REQUIRED",
            message="A documented reason (at least 5 characters) is required to dismiss a case.",
        )

    # Guard 2: CONFIRMED_NON_COMPLIANCE requires verified evidence + authorized role
    if ctx.target_state == CaseLifecycleState.CONFIRMED_NON_COMPLIANCE:
        if ctx.actor.role not in CONFIRM_BREACH_ALLOWED_ROLES:
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_CONFIRM_NON_COMPLIANCE",
                message=(
                    f"Role '{ctx.actor.role_label}' is not authorized to confirm contractual "
                    "non-compliance."
                ),
            )
        if ctx.verified_evidence_count < 1:
            raise ApiException(
                status_code=409,
                code="VERIFIED_EVIDENCE_REQUIRED",
                message=(
                    "Cannot transition to CONFIRMED_NON_COMPLIANCE without at least one "
                    "human-verified EvidenceItem."
                ),
            )

    # Guard 3: RECOVERY_PENDING_APPROVAL requires deterministic positive Decimal claim amount
    if ctx.target_state == CaseLifecycleState.RECOVERY_PENDING_APPROVAL:
        if ctx.claim_amount <= Decimal("0"):
            raise ApiException(
                status_code=422,
                code="POSITIVE_CLAIM_AMOUNT_REQUIRED",
                message="A positive Decimal claim amount is required before submitting recovery for approval.",
            )

    # Guard 4: RECOVERY_APPROVED enforces RBAC + Segregation of Duties
    if ctx.target_state == CaseLifecycleState.RECOVERY_APPROVED:
        if ctx.actor.role not in APPROVE_RECOVERY_ALLOWED_ROLES:
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_APPROVE_RECOVERY",
                message=(
                    f"Role '{ctx.actor.role_label}' cannot approve financial recovery claims."
                ),
            )
        if ctx.latest_workflow_submitter_id and ctx.latest_workflow_submitter_id == ctx.actor.id:
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message=(
                    "Segregation of Duties violation: the user who submitted this recovery "
                    "workflow cannot approve it."
                ),
            )

    # Guard 5: RESOLVED requires recorded settlement
    if ctx.target_state == CaseLifecycleState.RESOLVED:
        if not ctx.has_settled_recovery:
            raise ApiException(
                status_code=409,
                code="SETTLEMENT_EVIDENCE_REQUIRED",
                message=(
                    "Case cannot move to RESOLVED until a settled recovery claim (or verified "
                    "simulated credit memo settlement) is recorded."
                ),
            )

    # Guard 6: CLOSED requires all 4 Verified Closure Gates + authorized role
    if ctx.target_state == CaseLifecycleState.CLOSED:
        if ctx.actor.role not in CLOSURE_ALLOWED_ROLES:
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_VERIFIED_CLOSURE",
                message=f"Role '{ctx.actor.role_label}' is not authorized to execute Verified Closure.",
            )
        missing_gates: list[str] = []
        if ctx.verified_evidence_count < 1:
            missing_gates.append("evidence_verified")
        if not ctx.has_approved_workflow:
            missing_gates.append("approval_granted")
        if not ctx.capa_completed:
            missing_gates.append("capa_closed")
        if not ctx.has_settled_recovery:
            missing_gates.append("settlement_recorded")
        if missing_gates:
            raise ApiException(
                status_code=409,
                code="VERIFIED_CLOSURE_GATES_UNMET",
                message=(
                    "Cannot close case — all 4 Verified Closure Gates must pass. "
                    f"Unsatisfied gates: {', '.join(missing_gates)}."
                ),
            )

    return derive_classification(ctx.target_state)
