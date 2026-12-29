"""Deterministic Correlation ID, Idempotency Key & Version Fingerprints (Phase 1, Task 10 / Task 18B)."""
from __future__ import annotations

import hashlib
import json
import uuid

from app.modules.correlation.schemas import RelationshipType

CORRELATION_UUID_NAMESPACE = uuid.UUID("7f3d5a90-2b14-4e8a-9c61-10a2b3c4d5e6")


def compute_correlation_id(
    *,
    tenant_id: str,
    relationship_type: RelationshipType,
    source_entity_type: str,
    source_canonical_id: str,
    target_entity_type: str,
    target_canonical_id: str,
) -> str:
    seed = (
        f"{tenant_id}|{relationship_type.value}|"
        f"{source_entity_type}:{source_canonical_id}->"
        f"{target_entity_type}:{target_canonical_id}"
    )
    return str(uuid.uuid5(CORRELATION_UUID_NAMESPACE, seed))


def compute_correlation_idempotency_key(
    *,
    tenant_id: str,
    relationship_type: RelationshipType,
    source_entity_type: str,
    source_canonical_id: str,
    source_version_fingerprint: str,
    target_entity_type: str,
    target_canonical_id: str,
    target_version_fingerprint: str,
    rule_id: str,
    rule_version: str,
) -> str:
    """Compute a collision-free SHA-256 idempotency key using unambiguous JSON array serialization.

    Task 18B correction: explicitly includes `source_entity_type` and `target_entity_type`
    so edges with distinct entity types can never collide even when canonical IDs and
    version fingerprints are identical.
    """
    canonical_tuple = [
        str(tenant_id),
        relationship_type.value,
        str(source_entity_type).strip().upper(),
        str(source_canonical_id),
        str(source_version_fingerprint),
        str(target_entity_type).strip().upper(),
        str(target_canonical_id),
        str(target_version_fingerprint),
        str(rule_id),
        str(rule_version),
    ]
    serialized = json.dumps(canonical_tuple, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
