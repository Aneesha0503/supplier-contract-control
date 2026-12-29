"""Provider-Independent Connector Registry (Phase 1, Task 12)."""
from __future__ import annotations

from typing import Optional

from app.modules.integrations.connectors.base import BaseSourceConnector
from app.modules.integrations.connectors.capabilities import ConnectorCapabilityManifest
from app.modules.integrations.connectors.dms import ApexDmsConnector
from app.modules.integrations.connectors.erp import ApexErpConnector
from app.modules.integrations.connectors.mail import ApexMailConnector
from app.modules.integrations.connectors.qms import ApexQmsConnector
from app.modules.integrations.connectors.retry import PermanentConnectorError


class ConnectorRegistry:
    def __init__(self) -> None:
        self._connectors: dict[str, BaseSourceConnector] = {}

    def register(self, connector: BaseSourceConnector) -> None:
        self._connectors[connector.connector_code.upper()] = connector

    def get(self, connector_code: str) -> BaseSourceConnector:
        code = connector_code.strip().upper()
        if code not in self._connectors:
            raise PermanentConnectorError(
                f"Connector '{connector_code}' is not registered.",
                code="CONNECTOR_NOT_FOUND",
            )
        return self._connectors[code]

    def list_capabilities(
        self, connector_code: Optional[str] = None
    ) -> list[ConnectorCapabilityManifest]:
        if connector_code:
            return [self.get(connector_code).discover_capabilities()]
        return [
            c.discover_capabilities()
            for _, c in sorted(self._connectors.items(), key=lambda kv: kv[0])
        ]


def build_default_connector_registry() -> ConnectorRegistry:
    reg = ConnectorRegistry()
    reg.register(ApexErpConnector())
    reg.register(ApexDmsConnector())
    reg.register(ApexQmsConnector())
    reg.register(ApexMailConnector())
    return reg
