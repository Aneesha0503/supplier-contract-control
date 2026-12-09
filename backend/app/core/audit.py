import hashlib
import json
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.entities import AuditLog, IdempotencyKey


def write_audit_log(
    db: Session,
    *,
    organization_id: UUID,
    actor: Optional[CurrentUser],
    module: str,
    action: str,
    entity_type: str,
    entity_ref: str,
    outcome: str = "Success",
    plant: str = "Global",
    details: str = "",
    before_state: Optional[dict[str, Any]] = None,
    after_state: Optional[dict[str, Any]] = None,
    request_id: Optional[str] = None,
) -> AuditLog:
    """Append-only audit log writer. Audit rows are never mutated or deleted."""
    entry = AuditLog(
        organization_id=organization_id,
        actor_id=actor.id if actor else None,
        actor_name=actor.full_name if actor else "System",
        actor_role=actor.role_label if actor else "System",
        module=module,
        action=action,
        entity_type=entity_type,
        entity_ref=entity_ref,
        plant=plant,
        outcome=outcome,
        details=details,
        before_state=before_state,
        after_state=after_state,
        request_id=request_id or f"req_{uuid4().hex[:10]}",
    )
    db.add(entry)
    return entry


def compute_request_hash(payload: Any) -> str:
    serialized = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def lookup_idempotent_response(
    db: Session,
    *,
    organization_id: UUID,
    idempotency_key: Optional[str],
    endpoint: str,
    request_payload: Any,
) -> Optional[dict[str, Any]]:
    if not idempotency_key:
        return None

    req_hash = compute_request_hash(request_payload)
    existing = db.execute(
        select(IdempotencyKey).where(
            IdempotencyKey.organization_id == organization_id,
            IdempotencyKey.idempotency_key == idempotency_key,
            IdempotencyKey.endpoint == endpoint,
        )
    ).scalar_one_or_none()

    if existing is None:
        return None

    if existing.request_hash != req_hash:
        raise ApiException(
            status_code=409,
            code="IDEMPOTENCY_KEY_CONFLICT",
            message=(
                f"Idempotency-Key '{idempotency_key}' was already used with a different request payload."
            ),
        )

    return existing.response_body


def store_idempotent_response(
    db: Session,
    *,
    organization_id: UUID,
    idempotency_key: Optional[str],
    endpoint: str,
    request_payload: Any,
    status_code: int,
    response_body: dict[str, Any],
) -> None:
    if not idempotency_key:
        return

    record = IdempotencyKey(
        organization_id=organization_id,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        request_hash=compute_request_hash(request_payload),
        status_code=status_code,
        response_body=response_body,
    )
    db.add(record)
