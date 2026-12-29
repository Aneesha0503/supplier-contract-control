"""ApexDMS Reference Connector Adapter (Phase 1, Task 12)."""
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

_DMS_ENDPOINTS: dict[str, tuple[str, str]] = {
    "SUPPLIER_CONTRACT": ("/api/v1/contracts", "contract_number"),
    "CONTRACT_AMENDMENT": ("/api/v1/amendments", "amendment_number"),
    "CONTRACT_VERSION": ("/api/v1/contract-versions", "version_id"),
    "SUPPORTING_DOCUMENT": ("/api/v1/documents", "document_id"),
}


class ApexDmsConnector(BaseSourceConnector):
    connector_code = "APEX_DMS"
    display_name = "ApexDMS (Reference CLM / Document Connector)"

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
                ConnectorCapability.SCHEMA_DISCOVERY,
                ConnectorCapability.HEALTH_CHECK,
            ],
            supported_entity_types=sorted(_DMS_ENDPOINTS.keys()),
            supported_file_formats=["PDF", "DOCX", "XLSX", "CSV", "JSON"],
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
        if et not in _DMS_ENDPOINTS:
            raise PermanentConnectorError(f"ApexDMS does not support entity_type '{entity_type}'.", code="UNSUPPORTED_ENTITY")
        ep, id_field = _DMS_ENDPOINTS[et]
        return self._fetch_paginated_rest(
            endpoint=ep,
            entity_type=et,
            id_field=id_field,
            cursor=cursor,
            page_size=page_size,
            cancellation=cancellation,
        )
