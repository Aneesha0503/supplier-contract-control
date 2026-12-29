"""Deterministic Provenance, Hashing & Idempotency Key Utilities (Phase 1, Task 9)."""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Optional

from app.modules.normalization.schemas import (
    CanonicalEntityType,
    SourceProviderCode,
)

SCC_CANONICAL_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def compute_payload_sha256(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 over the original source payload without mutating it."""
    canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


def compute_deterministic_canonical_id(
    *,
    tenant_id: str,
    source_system: SourceProviderCode,
    entity_type: CanonicalEntityType,
    source_record_id: str,
) -> str:
    """Generate a reproducible UUIDv5 canonical identifier scoped to (tenant, source, entity, record)."""
    seed = f"{tenant_id}|{source_system.value}|{entity_type.value}|{source_record_id}"
    return str(uuid.uuid5(SCC_CANONICAL_NAMESPACE, seed))


def compute_idempotency_key(
    *,
    tenant_id: str,
    source_system: SourceProviderCode,
    entity_type: CanonicalEntityType,
    source_record_id: str,
    source_record_version: str,
    payload_sha256: str,
) -> str:
    """Deterministic idempotency key: identical unchanged record -> identical key; changed version/payload -> distinct key."""
    raw = (
        f"{tenant_id}:{source_system.value}:{entity_type.value}:"
        f"{source_record_id}:{source_record_version}:{payload_sha256}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_version_fingerprint(
    *, source_record_version: str, source_updated_at: Optional[str], payload_sha256: str
) -> str:
    raw = f"{source_record_version}|{source_updated_at or ''}|{payload_sha256}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class InMemoryIdempotencyLedger:
    """Tracks previously normalized source records by (tenant, source, entity, source_record_id).

    - Same payload hash & version -> `UNCHANGED_DUPLICATE` (outcome = `DUPLICATE`).
    - Same source_record_id with newer/changed version or payload -> `VERSION_UPDATED`
      (preserves historical version fingerprint without overwriting prior records).
    """

    def __init__(self) -> None:
        # key: (tenant_id, source_system, entity_type, source_record_id) -> list[(idempotency_key, version_fp)]
        self._history: dict[tuple[str, str, str, str], list[tuple[str, str]]] = {}

    def check_and_record(
        self,
        *,
        tenant_id: str,
        source_system: SourceProviderCode,
        entity_type: CanonicalEntityType,
        source_record_id: str,
        idempotency_key: str,
        version_fingerprint: str,
    ) -> str:
        lookup = (tenant_id, source_system.value, entity_type.value, source_record_id)
        existing = self._history.get(lookup, [])
        if any(ik == idempotency_key for ik, _ in existing):
            return "UNCHANGED_DUPLICATE"
        status = "VERSION_UPDATED" if existing else "NEW"
        self._history.setdefault(lookup, []).append((idempotency_key, version_fingerprint))
        return status

    def version_count(
        self,
        *,
        tenant_id: str,
        source_system: SourceProviderCode,
        entity_type: CanonicalEntityType,
        source_record_id: str,
    ) -> int:
        lookup = (tenant_id, source_system.value, entity_type.value, source_record_id)
        return len(self._history.get(lookup, []))
