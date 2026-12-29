"""ApexERP Reference Connector Adapter (Phase 1, Task 12)."""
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

_ERP_ENDPOINTS: dict[str, tuple[str, str]] = {
    "SUPPLIER": ("/api/v1/suppliers", "supplier_code"),
    "PURCHASE_ORDER": ("/api/v1/purchase-orders", "po_number"),
    "GOODS_RECEIPT": ("/api/v1/goods-receipts", "grn_number"),
    "INVOICE": ("/api/v1/invoices", "invoice_number"),
    "CREDIT_NOTE": ("/api/v1/credit-debit-notes", "invoice_number"),
    "DEBIT_NOTE": ("/api/v1/credit-debit-notes", "invoice_number"),
    "PAYMENT": ("/api/v1/payments", "payment_reference"),
}


class ApexErpConnector(BaseSourceConnector):
    connector_code = "APEX_ERP"
    display_name = "ApexERP (Reference ERP Connector)"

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
            supported_entity_types=sorted(_ERP_ENDPOINTS.keys()),
            supported_file_formats=["PDF", "CSV", "XLSX", "JSON"],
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
        if et not in _ERP_ENDPOINTS:
            raise PermanentConnectorError(f"ApexERP does not support entity_type '{entity_type}'.", code="UNSUPPORTED_ENTITY")
        ep, id_field = _ERP_ENDPOINTS[et]
        return self._fetch_paginated_rest(
            endpoint=ep,
            entity_type=et,
            id_field=id_field,
            cursor=cursor,
            page_size=page_size,
            cancellation=cancellation,
        )
