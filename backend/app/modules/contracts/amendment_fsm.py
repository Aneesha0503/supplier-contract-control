"""Contract Amendment 10-state State Machine & SoD Guards.

Mirrors the PostgreSQL `ck_amd_state` and `ck_amd_sod_exec_submitter` constraints
established in Migration 0007 and enforces FastAPI RBAC + Segregation of Duties.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Optional
from uuid import UUID

from app.core.schemas import ApiException
from app.core.security import CurrentUser


class ContractAmendmentState(StrEnum):
    DRAFT = "DRAFT"
    RECEIVED = "RECEIVED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    EXECUTED = "EXECUTED"
    SCHEDULED = "SCHEDULED"
    EFFECTIVE = "EFFECTIVE"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


TERMINAL_AMENDMENT_STATES: set[ContractAmendmentState] = {
    ContractAmendmentState.SUPERSEDED,
    ContractAmendmentState.REJECTED,
    ContractAmendmentState.WITHDRAWN,
}

VALID_AMENDMENT_TRANSITIONS: dict[ContractAmendmentState, set[ContractAmendmentState]] = {
    ContractAmendmentState.DRAFT: {
        ContractAmendmentState.UNDER_REVIEW,
        ContractAmendmentState.WITHDRAWN,
    },
    ContractAmendmentState.RECEIVED: {
        ContractAmendmentState.UNDER_REVIEW,
        ContractAmendmentState.REJECTED,
        ContractAmendmentState.WITHDRAWN,
    },
    ContractAmendmentState.UNDER_REVIEW: {
        ContractAmendmentState.APPROVED,
        ContractAmendmentState.REJECTED,
        ContractAmendmentState.WITHDRAWN,
    },
    ContractAmendmentState.APPROVED: {
        ContractAmendmentState.EXECUTED,
        ContractAmendmentState.REJECTED,
        ContractAmendmentState.WITHDRAWN,
    },
    ContractAmendmentState.EXECUTED: {
        ContractAmendmentState.SCHEDULED,
        ContractAmendmentState.EFFECTIVE,
    },
    ContractAmendmentState.SCHEDULED: {
        ContractAmendmentState.EFFECTIVE,
        ContractAmendmentState.SUPERSEDED,
        ContractAmendmentState.WITHDRAWN,
    },
    ContractAmendmentState.EFFECTIVE: {
        ContractAmendmentState.SUPERSEDED,
    },
    ContractAmendmentState.SUPERSEDED: set(),
    ContractAmendmentState.REJECTED: set(),
    ContractAmendmentState.WITHDRAWN: set(),
}


def validate_amendment_transition(
    *,
    current_state: str,
    target_state: ContractAmendmentState,
    actor: CurrentUser,
    submitted_by_id: Optional[UUID],
    origin_type: str,
) -> tuple[ContractAmendmentState, ContractAmendmentState]:
    """Validate amendment state transition, RBAC permission, and Segregation of Duties."""
    try:
        cur = ContractAmendmentState(current_state)
    except ValueError as exc:
        raise ApiException(
            status_code=409,
            code="INVALID_AMENDMENT_STATE",
            message=f"Unknown current amendment state '{current_state}'.",
        ) from exc

    allowed = VALID_AMENDMENT_TRANSITIONS.get(cur, set())
    if target_state not in allowed:
        raise ApiException(
            status_code=409,
            code="INVALID_AMENDMENT_TRANSITION",
            message=f"Transition from '{cur.value}' to '{target_state.value}' is not permitted.",
        )

    # RBAC gating per transition action
    if target_state == ContractAmendmentState.UNDER_REVIEW:
        if not (actor.has_permission("contract:amend") or actor.has_permission("contract:review_amendment")):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'contract:amend' permission to submit amendment for review.",
            )
    elif target_state in (ContractAmendmentState.APPROVED, ContractAmendmentState.REJECTED):
        if not actor.has_permission("contract:review_amendment"):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'contract:review_amendment' permission to approve or reject amendments.",
            )
    elif target_state == ContractAmendmentState.WITHDRAWN:
        # Withdrawing a DRAFT/RECEIVED/UNDER_REVIEW amendment requires contract:amend or review;
        # withdrawing a SCHEDULED amendment (which terminates a scheduled ContractVersion) requires verify_version.
        if cur == ContractAmendmentState.SCHEDULED:
            if not actor.has_permission("contract:verify_version"):
                raise ApiException(
                    status_code=403,
                    code="FORBIDDEN_RBAC",
                    message="Role lacks 'contract:verify_version' permission to withdraw a scheduled contract version.",
                )
        elif not (actor.has_permission("contract:amend") or actor.has_permission("contract:review_amendment")):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks permission to withdraw amendment.",
            )
    elif target_state in (ContractAmendmentState.EXECUTED, ContractAmendmentState.SCHEDULED, ContractAmendmentState.EFFECTIVE):
        if not actor.has_permission("contract:verify_version"):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'contract:verify_version' permission to execute or activate contract versions.",
            )

    # AI-extracted amendments cannot bypass human review into EXECUTED directly
    if origin_type == "AI_EXTRACTED" and cur != ContractAmendmentState.APPROVED and target_state in (
        ContractAmendmentState.EXECUTED,
        ContractAmendmentState.SCHEDULED,
        ContractAmendmentState.EFFECTIVE,
    ):
        raise ApiException(
            status_code=409,
            code="AI_REVIEW_GATE_REQUIRED",
            message="AI-extracted amendments must pass human review and approval before execution.",
        )

    # Segregation of Duties: submitter cannot approve or execute their own amendment
    if target_state in (ContractAmendmentState.APPROVED, ContractAmendmentState.EXECUTED):
        if submitted_by_id is not None and submitted_by_id == actor.id:
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message=(
                    "Segregation of Duties violation: the amendment submitter cannot approve or "
                    "execute their own contract amendment."
                ),
            )

    return cur, target_state
