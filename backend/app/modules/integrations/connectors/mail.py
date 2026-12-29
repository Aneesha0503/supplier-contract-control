"""ApexMail Reference Connector Adapter (Phase 1, Task 12)."""
from __future__ import annotations

from typing import Optional

from app.modules.integrations.connectors.base import BaseSourceConnector
from app.modules.integrations.connectors.capabilities import (
    AuthScheme,
    ConnectorCapability,
    ConnectorCapabilityManifest,
    ConnectorKind,
)
from app.modules.integrations.connectors.cursor import IngestionCursor, PageResult
from app.modules.integrations.connectors.retry import CancellationToken, PermanentConnectorError

_MAIL_ENDPOINTS: dict[str, tuple[str, str]] = {
    "EMAIL_THREAD": ("/api/v1/threads", "thread_id"),
    "EMAIL_MESSAGE": ("/api/v1/messages", "message_id"),
    "EMAIL_ATTACHMENT_METADATA": ("/api/v1/attachments", "attachment_id"),
}


class ApexMailConnector(BaseSourceConnector):
    connector_code = "APEX_MAIL"
    display_name = "ApexMail (Reference Email / Correspondence Connector)"

    def discover_capabilities(self) -> ConnectorCapabilityManifest:
        return ConnectorCapabilityManifest(
            connector_code=self.connector_code,
            display_name=self.display_name,
            connector_kind=ConnectorKind.HYBRID_API_FILE,
            supported_auth_schemes=[AuthScheme.API_KEY_HEADER, AuthScheme.BEARER_OAUTH2],
            capabilities=[
                ConnectorCapability.STRUCTURED_RECORDS,
                ConnectorCapability.FILE_DOWNLOADS,
                ConnectorCapability.CURSOR_INCREMENTAL,
                ConnectorCapability.PAGINATION,
                ConnectorCapability.WEBHOOK_EVENTS,
                ConnectorCapability.SCHEMA_DISCOVERY,
                ConnectorCapability.HEALTH_CHECK,
            ],
            supported_entity_types=sorted(_MAIL_ENDPOINTS.keys()),
            supported_file_formats=["EML", "HTML", "PDF", "DOCX", "XLSX"],
        )

    def fetch_page(
        self,
        *,
        entity_type: str,
        cursor: Optional[IngestionCursor] = None,
        page_size: int = 50,
        cancellation: Optional[CancellationToken] = None,
    ) -> PageResult:
        et = entity_type.strip().upper()
        if et not in _MAIL_ENDPOINTS:
            raise PermanentConnectorError(f"ApexMail does not support entity_type '{entity_type}'.", code="UNSUPPORTED_ENTITY")
        ep, id_field = _MAIL_ENDPOINTS[et]
        return self._fetch_paginated_rest(
            endpoint=ep,
            entity_type=et,
            id_field=id_field,
            cursor=cursor,
            page_size=page_size,
            cancellation=cancellation,
        )
