"""Configuration and deterministic ID/timestamp utilities for the Synthetic Enterprise Data Factory."""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID


DEFAULT_TENANT_ID = "org-helios-mfg-001"
DEFAULT_ORG_NAME = "Helios Precision Manufacturing Corp."
DEFAULT_SEED = 20260101
DEFAULT_BASE_TIMESTAMP = datetime(2026, 1, 15, 9, 0, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class FactoryConfig:
    """Configurable parameters controlling deterministic dataset generation."""

    seed: int = DEFAULT_SEED
    scale: int = 1
    tenant_id: str = DEFAULT_TENANT_ID
    buyer_org_name: str = DEFAULT_ORG_NAME
    output_dir: Path = Path("data/manufacturing_demo")
    base_timestamp: datetime = DEFAULT_BASE_TIMESTAMP

    def __post_init__(self) -> None:
        if self.scale < 1:
            raise ValueError("scale must be >= 1")


class DeterministicIdFactory:
    """Produces repeatable UUIDv5-style and domain-prefixed identifiers from a seed."""

    def __init__(self, seed: int, tenant_id: str) -> None:
        self.seed = seed
        self.tenant_id = tenant_id
        self.rng = random.Random(seed)

    def stable_uuid(self, namespace: str, key: str) -> str:
        digest = hashlib.sha256(f"{self.seed}:{self.tenant_id}:{namespace}:{key}".encode("utf-8")).digest()
        return str(UUID(bytes=digest[:16], version=4))

    def timestamp(self, days_offset: int, hours: int = 9, minutes: int = 0) -> str:
        dt = DEFAULT_BASE_TIMESTAMP + timedelta(days=days_offset, hours=hours - 9, minutes=minutes)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    def date_str(self, days_offset: int) -> str:
        dt = DEFAULT_BASE_TIMESTAMP + timedelta(days=days_offset)
        return dt.strftime("%Y-%m-%d")
