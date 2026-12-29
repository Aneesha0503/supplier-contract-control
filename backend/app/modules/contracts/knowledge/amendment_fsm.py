"""Amendment Lifecycle State Machine for the Contract Knowledge Model.

Supports the 9 explicit states required by Task 13:
DRAFT, SUBMITTED, UNDER_REVIEW, APPROVED, REJECTED, EXECUTED, EFFECTIVE, SUPERSEDED, WITHDRAWN.

Reuses SCC's RBAC permissions (`contract:amend`, `contract:review_amendment`,
`contract:verify_version`), Segregation of Duties, and `AI_REVIEW_GATE_REQUIRED`
conventions established in `app.modules.contracts.amendment_fsm`.
"""
from __future__ import annotations

from typing import Optional

from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.modules.contracts.knowledge.schemas import (
    AmendmentLifecycleState,
    OriginType,
)


VALID_AMENDMENT_KNOWLEDGE_TRANSITIONS: dict[
    AmendmentLifecycleState, set[AmendmentLifecycleState]
] = {
    AmendmentLifecycleState.DRAFT: {
        AmendmentLifecycleState.SUBMITTED,
        AmendmentLifecycleState.WITHDRAWN,
    },
    AmendmentLifecycleState.SUBMITTED: {
        AmendmentLifecycleState.UNDER_REVIEW,
        AmendmentLifecycleState.REJECTED,
        AmendmentLifecycleState.WITHDRAWN,
    },
    AmendmentLifecycleState.UNDER_REVIEW: {
        AmendmentLifecycleState.APPROVED,
        AmendmentLifecycleState.REJECTED,
        AmendmentLifecycleState.WITHDRAWN,
    },
    AmendmentLifecycleState.APPROVED: {
        AmendmentLifecycleState.EXECUTED,
        AmendmentLifecycleState.REJECTED,
        AmendmentLifecycleState.WITHDRAWN,
    },
    AmendmentLifecycleState.EXECUTED: {
        AmendmentLifecycleState.EFFECTIVE,
        AmendmentLifecycleState.SUPERSEDED,
        AmendmentLifecycleState.WITHDRAWN,
    },
    AmendmentLifecycleState.EFFECTIVE: {
        AmendmentLifecycleState.SUPERSEDED,
    },
    AmendmentLifecycleState.REJECTED: set(),
    AmendmentLifecycleState.SUPERSEDED: set(),
    AmendmentLifecycleState.WITHDRAWN: set(),
}


def validate_knowledge_amendment_transition(
    *,
    current_state: AmendmentLifecycleState,
    target_state: AmendmentLifecycleState,
    actor: CurrentUser,
    submitted_by: Optional[str],
    origin_type: OriginType,
    has_executed_document: bool,
) -> None:
    """Validate amendment state transition, execution gate, RBAC, and SoD."""
    # Critical rule: unsigned amendment cannot become EFFECTIVE directly
    if (
        target_state == AmendmentLifecycleState.EFFECTIVE
        and current_state != AmendmentLifecycleState.EXECUTED
    ):
        raise ApiException(
            status_code=409,
            code="UNSIGNED_AMENDMENT_CANNOT_BE_EFFECTIVE",
            message=(
                f"Amendment in state '{current_state.value}' is not executed and cannot "
                "become EFFECTIVE. Executed signature evidence is required first."
            ),
        )

    allowed = VALID_AMENDMENT_KNOWLEDGE_TRANSITIONS.get(current_state, set())
    if target_state not in allowed:
        raise ApiException(
            status_code=409,
            code="INVALID_AMENDMENT_TRANSITION",
            message=(
                f"Amendment transition from '{current_state.value}' to "
                f"'{target_state.value}' is not permitted."
            ),
        )

    # AI-extracted amendments cannot skip human approval
    if (
        origin_type == OriginType.AI_EXTRACTED
        and target_state in (AmendmentLifecycleState.EXECUTED, AmendmentLifecycleState.EFFECTIVE)
        and current_state not in (AmendmentLifecycleState.APPROVED, AmendmentLifecycleState.EXECUTED)
    ):
        raise ApiException(
            status_code=409,
            code="AI_REVIEW_GATE_REQUIRED",
            message="AI-extracted amendments require human review and approval before execution.",
        )

    # Execution requires executed document evidence
    if target_state == AmendmentLifecycleState.EXECUTED and not has_executed_document:
        raise ApiException(
            status_code=422,
            code="EXECUTED_DOCUMENT_REQUIRED",
            message="Executing an amendment requires an executed document reference and SHA-256 checksum.",
        )

    # RBAC gating
    if target_state == AmendmentLifecycleState.SUBMITTED:
        if not actor.has_permission("contract:amend"):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'contract:amend' permission to submit an amendment.",
            )
    elif target_state in (
        AmendmentLifecycleState.UNDER_REVIEW,
        AmendmentLifecycleState.APPROVED,
        AmendmentLifecycleState.REJECTED,
    ):
        if not actor.has_permission("contract:review_amendment"):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'contract:review_amendment' permission.",
            )
    elif target_state in (
        AmendmentLifecycleState.EXECUTED,
        AmendmentLifecycleState.EFFECTIVE,
        AmendmentLifecycleState.SUPERSEDED,
    ):
        if not actor.has_permission("contract:verify_version"):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks 'contract:verify_version' permission.",
            )
    elif target_state == AmendmentLifecycleState.WITHDRAWN:
        if current_state == AmendmentLifecycleState.EXECUTED:
            if not actor.has_permission("contract:verify_version"):
                raise ApiException(
                    status_code=403,
                    code="FORBIDDEN_RBAC",
                    message="Role lacks 'contract:verify_version' permission to withdraw an executed amendment.",
                )
        elif not (
            actor.has_permission("contract:amend")
            or actor.has_permission("contract:review_amendment")
        ):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message="Role lacks permission to withdraw amendment.",
            )

    # Segregation of Duties: submitter cannot approve or execute own amendment
    if target_state in (AmendmentLifecycleState.APPROVED, AmendmentLifecycleState.EXECUTED):
        if submitted_by and submitted_by == str(actor.id):
            raise ApiException(
                status_code=403,
                code="SOD_VIOLATION",
                message=(
                    "Segregation of Duties violation: the amendment submitter cannot approve "
                    "or execute their own amendment."
                ),
            )
