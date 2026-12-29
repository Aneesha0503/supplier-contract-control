"""Provider-Independent Connector Capability Discovery Models (Phase 1, Task 12)."""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ConnectorKind(str, Enum):
    API_REST = "API_REST"
    FILE_REPOSITORY = "FILE_REPOSITORY"
    WEBHOOK = "WEBHOOK"
    HYBRID_API_FILE = "HYBRID_API_FILE"


class AuthScheme(str, Enum):
    API_KEY_HEADER = "API_KEY_HEADER"
    BEARER_OAUTH2 = "BEARER_OAUTH2"
    MTLS_CLIENT_CERT = "MTLS_CLIENT_CERT"
    SIGNED_WEBHOOK_HMAC = "SIGNED_WEBHOOK_HMAC"


class ConnectorCapability(str, Enum):
    STRUCTURED_RECORDS = "STRUCTURED_RECORDS"
    FILE_DOWNLOADS = "FILE_DOWNLOADS"
    CURSOR_INCREMENTAL = "CURSOR_INCREMENTAL"
    PAGINATION = "PAGINATION"
    WEBHOOK_EVENTS = "WEBHOOK_EVENTS"
    SCHEMA_DISCOVERY = "SCHEMA_DISCOVERY"
    HEALTH_CHECK = "HEALTH_CHECK"


class ConnectorCapabilityManifest(BaseModel):
    """Public capability metadata — never contains credentials or internal storage paths."""

    model_config = ConfigDict(extra="forbid")

    connector_code: str
    display_name: str
    connector_kind: ConnectorKind
    connector_version: str = "1.0.0"
    supported_auth_schemes: list[AuthScheme] = Field(default_factory=list)
    capabilities: list[ConnectorCapability] = Field(default_factory=list)
    supported_entity_types: list[str] = Field(default_factory=list)
    supported_file_formats: list[str] = Field(default_factory=list)
    supported_schema_versions: list[str] = Field(default_factory=lambda: ["1.0", "1.1"])
    supports_rate_limit_headers: bool = True
    max_page_size: int = 100
    notes: Optional[str] = None
