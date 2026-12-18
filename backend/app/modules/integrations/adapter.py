"""Uniform SourceAdapter Protocol (Task 2C.2).

ARCHITECTURAL BOUNDARY:
- Source adapters NEVER write directly to canonical PostgreSQL tables.
- All retrieved or delivered records must be emitted as standardized `IngestionEventEnvelopeIn`
  envelopes and processed through the central Integration Gateway -> Intake -> Normalization ->
  Identity Resolution -> Persistence pipeline.
- Adapters NEVER return raw credentials or secrets in health/status reports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional, Protocol, runtime_checkable
from uuid import UUID

from app.modules.integrations.schemas import IngestionEventEnvelopeIn


@dataclass(frozen=True)
class SourceCapabilities:
    supported_entities: frozenset[str]
    supports_webhooks: bool
    supports_incremental_watermark: bool
    supports_cursor_pagination: bool
    supports_point_fetch: bool
    max_page_size: int = 200
    rate_limit_rpm: int = 120


@dataclass(frozen=True)
class AdapterHealthReport:
    source_system_id: UUID
    system_code: str
    vendor_type: str
    status: str  # CONNECTED | DEGRADED | DISCONNECTED | CREDENTIAL_EXPIRED | DISABLED
    is_simulated: bool
    detail: str
    checked_at: datetime
    capabilities: SourceCapabilities


@dataclass(frozen=True)
class AdapterFetchResult:
    events: list[IngestionEventEnvelopeIn]
    next_cursor: Optional[str] = None
    max_source_updated_at: Optional[datetime] = None
    has_more: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class SourceAdapter(Protocol):
    """Typed backend contract implemented by MockFixtureSourceAdapter and future real ERP/QMS/Email/DMS adapters."""

    vendor_type: str

    def get_source_identity(self) -> dict[str, Any]:
        """Return non-secret adapter identification metadata."""
        ...

    def get_capabilities(self) -> SourceCapabilities:
        """Declare supported canonical entity types, pagination, and sync capabilities."""
        ...

    def validate_envelope(self, envelope: IngestionEventEnvelopeIn) -> IngestionEventEnvelopeIn:
        """Validate adapter-level envelope integrity prior to gateway intake."""
        ...

    def fetch_events(
        self,
        *,
        organization_id: UUID,
        source_system_id: UUID,
        scenario_or_entity: str,
        since_watermark: Optional[datetime] = None,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> AdapterFetchResult:
        """Retrieve a deterministic batch of standardized event envelopes without writing to DB."""
        ...

    def get_health(
        self,
        *,
        source_system_id: UUID,
        system_code: str,
    ) -> AdapterHealthReport:
        """Report non-secret adapter health/status."""
        ...
