"""12-State Contractual Obligation Lifecycle State Machine.

States:
  DETECTED, EXTRACTED, PENDING_REVIEW, APPROVED, ACTIVE, SUSPENDED,
  FULFILLED, BREACHED, EXPIRED, SUPERSEDED, REJECTED, WITHDRAWN.

Key invariants:
  - AI-extracted obligations cannot become APPROVED or ACTIVE without human review.
  - APPROVED -> ACTIVE requires AUTHORITATIVE contractual authority & effective-date satisfaction.
  - BREACHED cannot silently transition to FULFILLED.
  - SUPERSEDED requires a replacement obligation ID.
  - No arbitrary state mutation outside this FSM.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.modules.contracts.knowledge.schemas import (
    AuthorityStatus,
    ObligationLifecycleState,
    OriginType,
)


VALID_OBLIGATION_LIFECYCLE_TRANSITIONS: dict[
    ObligationLifecycleState, set[ObligationLifecycleState]
] = {
    ObligationLifecycleState.DETECTED: {
        ObligationLifecycleState.EXTRACTED,
        ObligationLifecycleState.PENDING_REVIEW,
        ObligationLifecycleState.REJECTED,
        ObligationLifecycleState.WITHDRAWN,
    },
    ObligationLifecycleState.EXTRACTED: {
        ObligationLifecycleState.PENDING_REVIEW,
        ObligationLifecycleState.REJECTED,
        ObligationLifecycleState.WITHDRAWN,
    },
    ObligationLifecycleState.PENDING_REVIEW: {
        ObligationLifecycleState.APPROVED,
        ObligationLifecycleState.REJECTED,
        ObligationLifecycleState.WITHDRAWN,
    },
    ObligationLifecycleState.APPROVED: {
        ObligationLifecycleState.ACTIVE,
        ObligationLifecycleState.SUPERSEDED,
        ObligationLifecycleState.WITHDRAWN,
        ObligationLifecycleState.REJECTED,
    },
    ObligationLifecycleState.ACTIVE: {
        ObligationLifecycleState.SUSPENDED,
        ObligationLifecycleState.FULFILLED,
        ObligationLifecycleState.BREACHED,
        ObligationLifecycleState.EXPIRED,
        ObligationLifecycleState.SUPERSEDED,
        ObligationLifecycleState.WITHDRAWN,
    },
    ObligationLifecycleState.SUSPENDED: {
        ObligationLifecycleState.ACTIVE,
        ObligationLifecycleState.EXPIRED,
        ObligationLifecycleState.SUPERSEDED,
        ObligationLifecycleState.WITHDRAWN,
    },
    ObligationLifecycleState.BREACHED: {
        # BREACHED must NEVER silently become FULFILLED
        ObligationLifecycleState.SUPERSEDED,
        ObligationLifecycleState.EXPIRED,
    },
    ObligationLifecycleState.FULFILLED: set(),
    ObligationLifecycleState.EXPIRED: set(),
    ObligationLifecycleState.SUPERSEDED: set(),
    ObligationLifecycleState.REJECTED: set(),
    ObligationLifecycleState.WITHDRAWN: set(),
}


def validate_obligation_lifecycle_transition(
    *,
    current_state: ObligationLifecycleState,
    target_state: ObligationLifecycleState,
    actor: CurrentUser,
    origin_type: OriginType,
    proposed_by: Optional[str],
    approved_by: Optional[str],
    contract_authority_status: AuthorityStatus,
    start_date: Optional[date],
    expiry_date: Optional[date],
    as_of_date: date,
    superseded_by_obligation_id: Optional[str],
    is_ai_actor: bool = False,
) -> None:
    """Enforce all lifecycle, authority, RBAC, SoD, and non-erasure invariants."""
    # Explicit non-erasure guard for BREACHED -> FULFILLED
    if (
        current_state == ObligationLifecycleState.BREACHED
        and target_state == ObligationLifecycleState.FULFILLED
    ):
        raise ApiException(
            status_code=409,
            code="BREACHED_OBLIGATION_CANNOT_BECOME_FULFILLED",
            message=(
                "A breached obligation cannot be silently changed to FULFILLED. "
                "Breach history must be preserved; use supersession if replaced by a new obligation."
            ),
        )

    # AI must never approve or activate its own extracted obligations
    if is_ai_actor and target_state in (
        ObligationLifecycleState.APPROVED,
        ObligationLifecycleState.ACTIVE,
    ):
        raise ApiException(
            status_code=403,
            code="AI_REVIEW_GATE_REQUIRED",
            message="AI agents cannot approve or activate extracted obligations. Human approval is mandatory.",
        )

    # AI-extracted obligations cannot jump directly to ACTIVE without passing human APPROVED
    if (
        origin_type == OriginType.AI_EXTRACTED
        and target_state == ObligationLifecycleState.ACTIVE
        and current_state not in (ObligationLifecycleState.APPROVED, ObligationLifecycleState.SUSPENDED)
    ):
        raise ApiException(
            status_code=409,
            code="AI_REVIEW_GATE_REQUIRED",
            message=(
                f"AI-extracted obligation in state '{current_state.value}' must be human-reviewed "
                "and APPROVED before activation."
            ),
        )

    allowed = VALID_OBLIGATION_LIFECYCLE_TRANSITIONS.get(current_state, set())
    if target_state not in allowed:
        raise ApiException(
            status_code=409,
            code="INVALID_OBLIGATION_TRANSITION",
            message=(
                f"Obligation cannot transition from '{current_state.value}' "
                f"to '{target_state.value}'."
            ),
        )

    # RBAC checks
    if target_state in (ObligationLifecycleState.APPROVED, ObligationLifecycleState.REJECTED):
        if not (
            actor.has_permission("doc_intel:approve_obligation")
            or actor.has_permission("obligation:verify_activate")
        ):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks permission to approve or reject contractual obligations.",
            )
    elif target_state in (
        ObligationLifecycleState.ACTIVE,
        ObligationLifecycleState.SUSPENDED,
        ObligationLifecycleState.SUPERSEDED,
        ObligationLifecycleState.FULFILLED,
        ObligationLifecycleState.BREACHED,
        ObligationLifecycleState.EXPIRED,
        ObligationLifecycleState.WITHDRAWN,
    ):
        if not (
            actor.has_permission("obligation:verify_activate")
            or actor.has_permission("contract:verify_version")
        ):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'obligation:verify_activate' permission for lifecycle transitions.",
            )
    elif target_state in (
        ObligationLifecycleState.EXTRACTED,
        ObligationLifecycleState.PENDING_REVIEW,
    ):
        if not (
            actor.has_permission("doc_intel:review_facts")
            or actor.has_permission("contract:amend")
            or actor.has_permission("obligation:verify_activate")
        ):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks permission to advance obligation into review.",
            )

    # Segregation of Duties: proposer cannot approve own obligation
    if target_state == ObligationLifecycleState.APPROVED:
        if proposed_by and proposed_by == str(actor.id):
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message="Segregation of Duties violation: the proposer cannot approve their own obligation.",
            )

    # Activation authority & effective-date gates
    if target_state == ObligationLifecycleState.ACTIVE:
        if origin_type == OriginType.AI_EXTRACTED and not approved_by:
            raise ApiException(
                status_code=409,
                code="AI_REVIEW_GATE_REQUIRED",
                message="Obligation lacks human approval metadata and cannot be activated.",
            )
        if contract_authority_status != AuthorityStatus.AUTHORITATIVE:
            raise ApiException(
                status_code=409,
                code="CONTRACT_NOT_AUTHORITATIVE",
                message=(
                    "Obligation cannot become ACTIVE because underlying contractual authority "
                    f"is '{contract_authority_status.value}', not AUTHORITATIVE."
                ),
            )
        if start_date is not None and start_date > as_of_date:
            raise ApiException(
                status_code=409,
                code="OBLIGATION_NOT_YET_EFFECTIVE",
                message=(
                    f"Obligation start_date ({start_date.isoformat()}) is in the future "
                    f"relative to {as_of_date.isoformat()}."
                ),
            )
        if expiry_date is not None and expiry_date < as_of_date:
            raise ApiException(
                status_code=409,
                code="OBLIGATION_EXPIRED",
                message=(
                    f"Obligation expiry_date ({expiry_date.isoformat()}) has already passed "
                    f"relative to {as_of_date.isoformat()}."
                ),
            )

    # Supersession must retain link to replacement obligation
    if target_state == ObligationLifecycleState.SUPERSEDED and not superseded_by_obligation_id:
        raise ApiException(
            status_code=422,
            code="SUPERSEDING_OBLIGATION_REQUIRED",
            message="Transitioning an obligation to SUPERSEDED requires superseded_by_obligation_id.",
        )
