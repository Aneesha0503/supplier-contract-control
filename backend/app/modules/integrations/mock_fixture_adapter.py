"""Deterministic Server-Side MockFixtureSourceAdapter (Task 2C.2).

Reads versioned JSON fixture bundles from `backend/app/modules/integrations/fixtures/`.
- NEVER reads browser localStorage or frontend simulator state.
- NEVER writes directly to PostgreSQL canonical tables.
- Produces identical `IngestionEventEnvelopeIn` envelopes expected from future SAP/Oracle/ETQ/Exchange adapters.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import UUID, uuid4

from app.core.schemas import ApiException
from app.modules.integrations.adapter import (
    AdapterFetchResult,
    AdapterHealthReport,
    SourceCapabilities,
)
from app.modules.integrations.schemas import (
    SUPPORTED_ENTITY_TYPES,
    SUPPORTED_ENVELOPE_SCHEMA_VERSIONS,
    IngestionEventEnvelopeIn,
)

DEFAULT_FIXTURES_PATH = Path(__file__).resolve().parent / "fixtures" / "manufacturing_scenarios.json"
SERVICES_FIXTURES_PATH = Path(__file__).resolve().parent / "services_scenarios.json"


def compute_canonical_payload_hash(raw_payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 over canonical sorted JSON serialization."""
    canonical_bytes = json.dumps(raw_payload, sort_keys=True, separators=(",", ":"), default=str).encode(
        "utf-8"
    )
    return hashlib.sha256(canonical_bytes).hexdigest()


class MockFixtureSourceAdapter:
    """Replaceable server-side fixture adapter implementing the `SourceAdapter` protocol."""

    vendor_type: str = "MOCK_FIXTURE"

    def __init__(self, fixtures_path: Optional[Path] = None) -> None:
        self._fixtures_path = fixtures_path or DEFAULT_FIXTURES_PATH
        scenarios = dict(self._load_fixtures(self._fixtures_path))
        if fixtures_path is None and SERVICES_FIXTURES_PATH.exists():
            services_scenarios = self._load_fixtures(SERVICES_FIXTURES_PATH)
            for key, items in services_scenarios.items():
                if key not in scenarios:
                    scenarios[key] = items
        self._scenarios: dict[str, list[dict[str, Any]]] = scenarios

    @staticmethod
    def _load_fixtures(path: Path) -> dict[str, list[dict[str, Any]]]:
        if not path.exists():
            raise FileNotFoundError(f"Fixture file not found: {path}")
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        scenarios = data.get("scenarios")
        if not isinstance(scenarios, dict):
            raise ValueError("Invalid fixture file: missing top-level 'scenarios' object.")
        return scenarios

    def list_scenarios(self) -> list[str]:
        return sorted(self._scenarios.keys())

    def get_source_identity(self) -> dict[str, Any]:
        return {
            "vendorType": self.vendor_type,
            "adapterClass": self.__class__.__name__,
            "fixtureSource": self._fixtures_path.name,
            "isSimulated": True,
            "availableScenarios": self.list_scenarios(),
        }

    def get_capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            supported_entities=SUPPORTED_ENTITY_TYPES,
            supports_webhooks=True,
            supports_incremental_watermark=True,
            supports_cursor_pagination=True,
            supports_point_fetch=True,
            max_page_size=200,
            rate_limit_rpm=600,
        )

    def validate_envelope(self, envelope: IngestionEventEnvelopeIn) -> IngestionEventEnvelopeIn:
        if envelope.envelope_schema_version not in SUPPORTED_ENVELOPE_SCHEMA_VERSIONS:
            raise ApiException(
                status_code=422,
                code="UNSUPPORTED_SCHEMA_VERSION",
                message=(
                    f"Envelope schema version '{envelope.envelope_schema_version}' is not supported. "
                    f"Allowed: {sorted(SUPPORTED_ENVELOPE_SCHEMA_VERSIONS)}."
                ),
            )
        expected_hash = compute_canonical_payload_hash(envelope.raw_payload)
        if envelope.payload_sha256 and envelope.payload_sha256 != expected_hash:
            raise ApiException(
                status_code=422,
                code="INVALID_PAYLOAD_HASH",
                message="Provided payloadSha256 does not match canonical rawPayload digest.",
            )
        return envelope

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
        if scenario_or_entity not in self._scenarios:
            raise ApiException(
                status_code=404,
                code="FIXTURE_SCENARIO_NOT_FOUND",
                message=(
                    f"Fixture scenario '{scenario_or_entity}' not found. "
                    f"Available: {self.list_scenarios()}."
                ),
            )

        raw_items = self._scenarios[scenario_or_entity]
        start_idx = int(cursor) if cursor and cursor.isdigit() else 0

        filtered: list[dict[str, Any]] = []
        for item in raw_items[start_idx:]:
            occ_raw = item.get("sourceOccurredAt")
            occ_dt = datetime.fromisoformat(occ_raw.replace("Z", "+00:00")) if occ_raw else None
            if since_watermark and occ_dt and occ_dt <= since_watermark:
                continue
            filtered.append(item)

        page_items = filtered[:limit]
        has_more = len(filtered) > limit
        next_cursor = str(start_idx + len(page_items)) if has_more else None

        envelopes: list[IngestionEventEnvelopeIn] = []
        max_ts: Optional[datetime] = None

        for item in page_items:
            payload = item["rawPayload"]
            payload_hash = item.get("payloadSha256") or compute_canonical_payload_hash(payload)
            occ_raw = item.get("sourceOccurredAt")
            occ_dt = datetime.fromisoformat(occ_raw.replace("Z", "+00:00")) if occ_raw else None
            if occ_dt and (max_ts is None or occ_dt > max_ts):
                max_ts = occ_dt

            envelope = IngestionEventEnvelopeIn(
                envelope_schema_version=item.get("envelopeSchemaVersion", "1.0"),
                trace_id=item.get("traceId") or f"trc_{uuid4().hex[:12]}",
                organization_id=organization_id,
                source_system_id=source_system_id,
                external_event_id=item["externalEventId"],
                source_entity_type=item["sourceEntityType"],
                external_record_id=item["externalRecordId"],
                external_version=item.get("externalVersion"),
                event_type=item["eventType"],
                payload_sha256=payload_hash,
                raw_payload=payload,
                source_occurred_at=occ_dt,
            )
            envelopes.append(envelope)

        return AdapterFetchResult(
            events=envelopes,
            next_cursor=next_cursor,
            max_source_updated_at=max_ts,
            has_more=has_more,
            metadata={"scenario": scenario_or_entity, "returnedCount": len(envelopes)},
        )

    def get_health(
        self,
        *,
        source_system_id: UUID,
        system_code: str,
    ) -> AdapterHealthReport:
        return AdapterHealthReport(
            source_system_id=source_system_id,
            system_code=system_code,
            vendor_type=self.vendor_type,
            status="CONNECTED",
            is_simulated=True,
            detail=f"Deterministic fixture adapter loaded ({len(self._scenarios)} scenarios).",
            checked_at=datetime.now(timezone.utc),
            capabilities=self.get_capabilities(),
        )
