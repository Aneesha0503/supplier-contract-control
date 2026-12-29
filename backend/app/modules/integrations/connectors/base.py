"""Provider-Independent Base Source Connector Contract (Phase 1, Task 12)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from app.modules.integrations.connectors.capabilities import ConnectorCapabilityManifest
from app.modules.integrations.connectors.cursor import (
    IngestionCursor,
    PageResult,
    SourceFileDescriptor,
    SourceRecordEnvelope,
)
from app.modules.integrations.connectors.file_client import (
    RetrievedFilePayload,
    SecureFileClient,
)
from app.modules.integrations.connectors.http_client import ResilientHttpClient
from app.modules.integrations.connectors.retry import CancellationToken, PermanentConnectorError


class BaseSourceConnector(ABC):
    """Abstract base class shared by synthetic reference connectors and future customer connectors."""

    connector_code: str
    display_name: str

    def __init__(
        self,
        *,
        http_client: Optional[ResilientHttpClient] = None,
        file_client: Optional[SecureFileClient] = None,
    ) -> None:
        self.http_client = http_client
        self.file_client = file_client

    @abstractmethod
    def discover_capabilities(self) -> ConnectorCapabilityManifest: ...

    def health_check(self, *, cancellation: Optional[CancellationToken] = None) -> dict[str, Any]:
        if self.http_client is None:
            return {"connector_code": self.connector_code, "healthy": True, "mode": "NO_HTTP_CLIENT"}
        resp = self.http_client.get("/health", cancellation=cancellation)
        return {
            "connector_code": self.connector_code,
            "healthy": resp.status_code == 200,
            "status_code": resp.status_code,
        }

    def detect_schema_version(self, *, cancellation: Optional[CancellationToken] = None) -> str:
        manifest = self.discover_capabilities()
        if self.http_client is not None:
            resp = self.http_client.get("/capabilities", cancellation=cancellation)
            if isinstance(resp.json_body, dict) and resp.json_body.get("schema_version"):
                return str(resp.json_body["schema_version"])
        return manifest.supported_schema_versions[0]

    @abstractmethod
    def fetch_page(
        self,
        *,
        entity_type: str,
        cursor: Optional[IngestionCursor] = None,
        page_size: int = 50,
        cancellation: Optional[CancellationToken] = None,
    ) -> PageResult: ...

    def fetch_file(
        self,
        descriptor: SourceFileDescriptor,
        *,
        cancellation: Optional[CancellationToken] = None,
    ) -> RetrievedFilePayload:
        if self.file_client is None:
            raise PermanentConnectorError(
                f"Connector '{self.connector_code}' has no file_client configured.",
                code="FILE_CLIENT_NOT_CONFIGURED",
            )
        return self.file_client.retrieve(descriptor, cancellation=cancellation)

    def parse_webhook_event(
        self, *, entity_type: str, raw_event: dict[str, Any]
    ) -> SourceRecordEnvelope:
        rec_id = str(raw_event.get("source_record_id") or raw_event.get("id") or "")
        if not rec_id:
            raise PermanentConnectorError("Webhook payload missing source_record_id.", code="INVALID_WEBHOOK")
        return SourceRecordEnvelope(
            source_system=self.connector_code,
            entity_type=entity_type,
            source_record_id=rec_id,
            source_record_version=str(raw_event.get("record_version") or "1.0"),
            schema_version=str(raw_event.get("schema_version") or "1.0"),
            source_updated_at=raw_event.get("updated_at"),
            payload=raw_event,
        )

    def _fetch_paginated_rest(
        self,
        *,
        endpoint: str,
        entity_type: str,
        id_field: str,
        cursor: Optional[IngestionCursor],
        page_size: int,
        cancellation: Optional[CancellationToken],
    ) -> PageResult:
        if self.http_client is None:
            raise PermanentConnectorError(
                f"Connector '{self.connector_code}' requires http_client for REST retrieval.",
                code="HTTP_CLIENT_NOT_CONFIGURED",
            )
        params: dict[str, Any] = {"limit": page_size}
        if cursor and cursor.cursor_token:
            params["cursor"] = cursor.cursor_token
        if cursor and cursor.watermark_utc:
            params["updated_since"] = cursor.watermark_utc

        resp = self.http_client.get(endpoint, params=params, cancellation=cancellation)
        body = resp.json_body if isinstance(resp.json_body, dict) else {"items": resp.json_body or []}
        raw_items = body.get("items") or body.get("data") or []
        records: list[SourceRecordEnvelope] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            rid = str(item.get(id_field) or item.get("source_record_id") or "")
            records.append(
                SourceRecordEnvelope(
                    source_system=self.connector_code,
                    entity_type=entity_type,
                    source_record_id=rid,
                    source_record_version=str(item.get("record_version") or "1.0"),
                    schema_version=str(body.get("schema_version") or "1.0"),
                    source_updated_at=item.get("updated_at"),
                    payload=item,
                )
            )
        next_tok = body.get("next_cursor")
        has_more = bool(body["has_more"]) if "has_more" in body else bool(next_tok)
        return PageResult(
            records=records,
            next_cursor=IngestionCursor(
                cursor_token=next_tok,
                watermark_utc=body.get("watermark_utc") or (cursor.watermark_utc if cursor else None),
                page_number=(cursor.page_number + 1) if cursor else 2,
                has_more=has_more,
            ),
            schema_version=str(body.get("schema_version") or "1.0"),
            http_status=resp.status_code,
        )
