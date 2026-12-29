"""ApexQMS Reference Connector Adapter (Phase 1, Task 12)."""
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

_QMS_ENDPOINTS: dict[str, tuple[str, str]] = {
    "QUALITY_INSPECTION": ("/api/v1/inspections", "inspection_number"),
    "DEFECT": ("/api/v1/defects", "defect_id"),
    "NCR": ("/api/v1/ncrs", "ncr_number"),
    "CAPA": ("/api/v1/capas", "capa_number"),
    "QUALITY_CERTIFICATE": ("/api/v1/quality-certificates", "certificate_number"),
}


class ApexQmsConnector(BaseSourceConnector):
    connector_code = "APEX_QMS"
    display_name = "ApexQMS (Reference QMS Connector)"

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
            supported_entity_types=sorted(_QMS_ENDPOINTS.keys()),
            supported_file_formats=["PDF", "CSV", "JSON"],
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
        if et not in _QMS_ENDPOINTS:
            raise PermanentConnectorError(f"ApexQMS does not support entity_type '{entity_type}'.", code="UNSUPPORTED_ENTITY")
        ep, id_field = _QMS_ENDPOINTS[et]
        return self._fetch_paginated_rest(
            endpoint=ep,
            entity_type=et,
            id_field=id_field,
            cursor=cursor,
            page_size=page_size,
            cancellation=cancellation,
        )
