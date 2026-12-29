"""UI-Driven Enterprise Source Connection Management & SSRF-Protected Test Service (Phase 1, Task 3).

STRICT BOUNDARY:
- Manages connection configuration, encrypted server-side credentials, lifecycle state,
  SSRF-protected real Test Connection probes (`/health`, `/openapi.json`, `/api/v1/metadata`),
  RBAC, PostgreSQL RLS tenant isolation, and append-only audit logging.
- Performs ZERO business-data ingestion (never fetches suppliers, POs, GRNs, invoices,
  contracts, inspections, emails, documents, or sync feeds).
- Never exposes saved credentials in API responses, logs, or audit trails.
"""
from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlparse
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import write_audit_log
from app.core.config import settings
from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import SourceSystem
from app.modules.integrations.connection_crypto import decrypt_secret, encrypt_secret

CONNECTION_LIFECYCLE_STATES = frozenset(
    {"NOT_CONFIGURED", "CONFIGURED", "TESTING", "CONNECTED", "CONNECTION_FAILED", "DISABLED"}
)

TEST_OUTCOMES = frozenset(
    {
        "SUCCESS",
        "AUTHENTICATION_FAILED",
        "TENANT_UNAUTHORIZED",
        "SOURCE_UNAVAILABLE",
        "INVALID_CONFIGURATION",
        "UNSUPPORTED_API_VERSION",
        "TIMEOUT",
    }
)


@dataclass(frozen=True)
class ConnectorCatalogEntry:
    source_system_code: str
    display_name: str
    category: str
    domain_type: str
    vendor_type: str
    description: str
    default_internal_url: str
    trusted_host_port: str
    auth_method: str
    auth_header_name: str
    tenant_header_name: str
    expected_api_major: str
    capabilities: tuple[str, ...]
    required_openapi_paths: tuple[str, ...]


CONNECTOR_CATALOG: dict[str, ConnectorCatalogEntry] = {
    "APEX_ERP": ConnectorCatalogEntry(
        source_system_code="APEX_ERP",
        display_name="ApexERP",
        category="ERP",
        domain_type="ERP",
        vendor_type="ApexERP",
        description="Enterprise resource planning source for suppliers, purchase orders, GRNs, invoices, credit/debit notes, and payments.",
        default_internal_url="http://apex_erp_api:8101",
        trusted_host_port="apex_erp_api:8101",
        auth_method="API_KEY_HEADER",
        auth_header_name="X-API-Key",
        tenant_header_name="X-Tenant-ID",
        expected_api_major="1.",
        capabilities=("Suppliers", "Purchase Orders", "GRNs", "Invoices", "Payments"),
        required_openapi_paths=("/api/v1/suppliers", "/api/v1/purchase-orders", "/api/v1/goods-receipts", "/api/v1/invoices", "/api/v1/payments"),
    ),
    "APEX_DMS": ConnectorCatalogEntry(
        source_system_code="APEX_DMS",
        display_name="ApexDMS",
        category="Document Management",
        domain_type="DMS",
        vendor_type="ApexDMS",
        description="Controlled document repository for supplier contracts, amendments, versions, certificates, and commercial agreements.",
        default_internal_url="http://apex_dms_api:8102",
        trusted_host_port="apex_dms_api:8102",
        auth_method="API_KEY_HEADER",
        auth_header_name="X-API-Key",
        tenant_header_name="X-Tenant-ID",
        expected_api_major="1.",
        capabilities=("Contracts", "Amendments", "Versions", "Certificates", "Documents"),
        required_openapi_paths=("/api/v1/contracts", "/api/v1/amendments", "/api/v1/documents"),
    ),
    "APEX_QMS": ConnectorCatalogEntry(
        source_system_code="APEX_QMS",
        display_name="ApexQMS",
        category="Quality Management",
        domain_type="QMS",
        vendor_type="ApexQMS",
        description="Quality management source for lot inspections, defects, non-conformance reports (NCRs), CAPA records, and lab certificates.",
        default_internal_url="http://apex_qms_api:8103",
        trusted_host_port="apex_qms_api:8103",
        auth_method="API_KEY_HEADER",
        auth_header_name="X-API-Key",
        tenant_header_name="X-Tenant-ID",
        expected_api_major="1.",
        capabilities=("Inspections", "Defects", "NCRs", "CAPA", "Certificates"),
        required_openapi_paths=("/api/v1/inspections", "/api/v1/defects", "/api/v1/ncrs", "/api/v1/capa", "/api/v1/certificates"),
    ),
    "APEX_MAIL": ConnectorCatalogEntry(
        source_system_code="APEX_MAIL",
        display_name="ApexMail",
        category="Supplier Communication",
        domain_type="EMAIL",
        vendor_type="ApexMail",
        description="Supplier email communication archive for threads, incoming/outgoing messages, replies, and original attachments.",
        default_internal_url="http://apex_mail_api:8104",
        trusted_host_port="apex_mail_api:8104",
        auth_method="API_KEY_HEADER",
        auth_header_name="X-API-Key",
        tenant_header_name="X-Tenant-ID",
        expected_api_major="1.",
        capabilities=("Email Threads", "Messages", "Replies", "Attachments"),
        required_openapi_paths=("/api/v1/threads", "/api/v1/messages", "/api/v1/attachments"),
    ),
}

# Maps 6-state Connection Lifecycle to `source_systems.connection_status` DB check constraint
_LIFECYCLE_TO_DB_STATUS = {
    "NOT_CONFIGURED": "DISCONNECTED",
    "CONFIGURED": "DISCONNECTED",
    "TESTING": "DISCONNECTED",
    "CONNECTED": "CONNECTED",
    "CONNECTION_FAILED": "DEGRADED",
    "DISABLED": "DISABLED",
}


def _trusted_hosts_set() -> set[str]:
    raw = settings.SCC_TRUSTED_SOURCE_HOSTS or ""
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


def _is_blocked_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_connection_endpoint(
    source_system_code: str,
    api_base_url: str,
    *,
    allow_trusted_internal: bool = True,
) -> str:
    """Validate endpoint URL with strict SSRF protection and trusted Apex provider pinning."""
    code = source_system_code.strip().upper()
    entry = CONNECTOR_CATALOG.get(code)
    if entry is None:
        raise ApiException(
            status_code=422,
            code="UNSUPPORTED_SOURCE_SYSTEM",
            message=f"Unsupported source system '{source_system_code}'. Supported: {sorted(CONNECTOR_CATALOG.keys())}.",
        )

    cleaned = (api_base_url or "").strip().rstrip("/")
    parsed = urlparse(cleaned)
    if not parsed.scheme or not parsed.hostname:
        raise ApiException(
            status_code=422,
            code="INVALID_CONFIGURATION",
            message="API base URL must include a valid scheme and hostname.",
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ApiException(
            status_code=422,
            code="INVALID_CONFIGURATION",
            message="API base URL must not contain embedded credentials, query parameters, or fragments.",
        )

    hostname = parsed.hostname.lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    host_port = f"{hostname}:{port}"

    # Trusted internal Docker Compose Apex service mapping (exact provider pin — prevents cross-service bypass!)
    if allow_trusted_internal and host_port == entry.trusted_host_port and host_port in _trusted_hosts_set():
        if parsed.scheme not in ("http", "https"):
            raise ApiException(status_code=422, code="INVALID_CONFIGURATION", message="Invalid URL scheme.")
        if parsed.path not in ("", "/"):
            raise ApiException(
                status_code=422,
                code="INVALID_CONFIGURATION",
                message="Trusted Apex provider URL must not include a custom path suffix.",
            )
        return f"{parsed.scheme}://{host_port}"

    # Reject any non-HTTPS non-trusted destination (including localhost, 127.0.0.1, metadata IPs, other internal ports)
    if parsed.scheme != "https":
        raise ApiException(
            status_code=422,
            code="SSRF_BLOCKED",
            message=(
                f"Untrusted HTTP destination '{host_port}' rejected. Use the trusted Docker service address "
                f"'{entry.default_internal_url}' or an authorized external HTTPS endpoint."
            ),
        )

    # Reject literal IP addresses pointing to loopback/private/link-local/metadata ranges
    if hostname in ("localhost", "ip6-localhost", "metadata.google.internal"):
        raise ApiException(
            status_code=422,
            code="SSRF_BLOCKED",
            message="Loopback and cloud metadata hostnames are forbidden.",
        )
    try:
        ipaddress.ip_address(hostname)
        if _is_blocked_ip(hostname):
            raise ApiException(
                status_code=422,
                code="SSRF_BLOCKED",
                message="Private, loopback, or metadata IP addresses are forbidden.",
            )
    except ValueError:
        # External DNS hostname -> resolve & block private/loopback/link-local IPs (DNS rebinding guard)
        try:
            infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except OSError:
            raise ApiException(
                status_code=422,
                code="SOURCE_UNAVAILABLE",
                message=f"Could not resolve hostname '{hostname}'.",
            )
        for info in infos:
            addr = info[4][0]
            if _is_blocked_ip(addr):
                raise ApiException(
                    status_code=422,
                    code="SSRF_BLOCKED",
                    message="Destination resolves to a blocked private, loopback, or metadata network address.",
                )

    return cleaned


def _conn_meta(src: SourceSystem) -> dict[str, Any]:
    raw = src.config_metadata if isinstance(src.config_metadata, dict) else {}
    return dict(raw.get("_connection") or {})


def serialize_connection(src: SourceSystem) -> dict[str, Any]:
    """Serialize a SourceSystem connection record WITHOUT ever exposing encrypted or plaintext secrets."""
    meta = _conn_meta(src)
    entry = CONNECTOR_CATALOG.get(src.system_code)
    lifecycle = meta.get("lifecycleState")
    if lifecycle not in CONNECTION_LIFECYCLE_STATES:
        lifecycle = "DISABLED" if src.connection_status == "DISABLED" else "CONFIGURED"
    return {
        "connectionId": str(src.id),
        "organizationId": str(src.organization_id),
        "sourceSystemCode": src.system_code,
        "displayName": entry.display_name if entry else src.vendor_type,
        "category": entry.category if entry else src.domain_type,
        "connectionName": src.name,
        "description": meta.get("description") or (entry.description if entry else ""),
        "apiBaseUrl": meta.get("apiBaseUrl") or (entry.default_internal_url if entry else ""),
        "authMethod": meta.get("authMethod") or (entry.auth_method if entry else "API_KEY_HEADER"),
        "hasCredential": bool(meta.get("_encryptedCredential")),
        "credentialKeyId": (meta.get("_encryptedCredential") or {}).get("keyId"),
        "credentialRotatedAt": meta.get("credentialRotatedAt"),
        "externalTenantRef": src.external_tenant_ref,
        "configurationStatus": lifecycle,
        "dbConnectionStatus": src.connection_status,
        "apiVersion": meta.get("apiVersion"),
        "capabilities": list(entry.capabilities) if entry else [],
        "capabilitiesVerified": bool(meta.get("capabilitiesVerified", False)),
        "lastTestAt": meta.get("lastTestAt"),
        "lastSuccessfulTestAt": meta.get("lastSuccessfulTestAt"),
        "lastTestOutcome": meta.get("lastTestOutcome"),
        "lastErrorCategory": meta.get("lastErrorCategory") or src.last_error_code,
        "lastErrorMessage": meta.get("lastErrorMessage"),
        "ownerUserId": meta.get("ownerUserId"),
        "ownerName": meta.get("ownerName"),
        "createdAt": src.created_at.isoformat(),
        "updatedAt": src.updated_at.isoformat(),
    }


def list_connector_catalog(db: Session, *, organization_id: UUID) -> list[dict[str, Any]]:
    set_rls_org_context(db, organization_id)
    rows = (
        db.execute(
            select(SourceSystem).where(
                SourceSystem.organization_id == organization_id,
                SourceSystem.system_code.in_(list(CONNECTOR_CATALOG.keys())),
            )
        )
        .scalars()
        .all()
    )
    by_code = {r.system_code: r for r in rows}
    items: list[dict[str, Any]] = []
    for code in ("APEX_ERP", "APEX_DMS", "APEX_QMS", "APEX_MAIL"):
        entry = CONNECTOR_CATALOG[code]
        src = by_code.get(code)
        conn = serialize_connection(src) if src is not None else None
        items.append(
            {
                "sourceSystemCode": entry.source_system_code,
                "displayName": entry.display_name,
                "category": entry.category,
                "domainType": entry.domain_type,
                "description": entry.description,
                "defaultInternalUrl": entry.default_internal_url,
                "authMethod": entry.auth_method,
                "authHeaderName": entry.auth_header_name,
                "tenantHeaderName": entry.tenant_header_name,
                "capabilities": list(entry.capabilities),
                "configurationStatus": conn["configurationStatus"] if conn else "NOT_CONFIGURED",
                "connection": conn,
            }
        )
    return items


def list_connections(db: Session, *, organization_id: UUID) -> list[dict[str, Any]]:
    set_rls_org_context(db, organization_id)
    rows = (
        db.execute(
            select(SourceSystem)
            .where(
                SourceSystem.organization_id == organization_id,
                SourceSystem.system_code.in_(list(CONNECTOR_CATALOG.keys())),
            )
            .order_by(SourceSystem.system_code.asc())
        )
        .scalars()
        .all()
    )
    return [serialize_connection(r) for r in rows]


def _require_connection(db: Session, *, organization_id: UUID, connection_id: UUID) -> SourceSystem:
    set_rls_org_context(db, organization_id)
    row = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.id == connection_id,
            SourceSystem.system_code.in_(list(CONNECTOR_CATALOG.keys())),
        )
    ).scalar_one_or_none()
    if row is None:
        raise ApiException(
            status_code=404,
            code="CONNECTION_NOT_FOUND",
            message=f"Connection '{connection_id}' was not found in your organization.",
        )
    return row


def get_connection_detail(db: Session, *, organization_id: UUID, connection_id: UUID) -> dict[str, Any]:
    return serialize_connection(_require_connection(db, organization_id=organization_id, connection_id=connection_id))


def create_connection(
    db: Session,
    *,
    organization_id: UUID,
    actor: CurrentUser,
    source_system_code: str,
    connection_name: str,
    description: str,
    api_base_url: str,
    api_key: str,
    external_tenant_ref: str,
) -> dict[str, Any]:
    set_rls_org_context(db, organization_id)
    code = source_system_code.strip().upper()
    entry = CONNECTOR_CATALOG.get(code)
    if entry is None:
        raise ApiException(
            status_code=422,
            code="UNSUPPORTED_SOURCE_SYSTEM",
            message=f"Unsupported source system '{source_system_code}'.",
        )

    validated_url = validate_connection_endpoint(code, api_base_url)
    existing = db.execute(
        select(SourceSystem).where(
            SourceSystem.organization_id == organization_id,
            SourceSystem.system_code == code,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ApiException(
            status_code=409,
            code="CONNECTION_ALREADY_EXISTS",
            message=f"A connection for '{code}' already exists in your organization. Update it instead.",
        )

    now = datetime.now(timezone.utc)
    encrypted = encrypt_secret(api_key.strip(), organization_id=organization_id, system_code=code)
    meta = {
        "_connection": {
            "description": description.strip() or entry.description,
            "apiBaseUrl": validated_url,
            "authMethod": entry.auth_method,
            "_encryptedCredential": encrypted,
            "credentialRotatedAt": now.isoformat(),
            "lifecycleState": "CONFIGURED",
            "apiVersion": None,
            "capabilitiesVerified": False,
            "lastTestAt": None,
            "lastSuccessfulTestAt": None,
            "lastTestOutcome": None,
            "lastErrorCategory": None,
            "lastErrorMessage": None,
            "ownerUserId": str(actor.id),
            "ownerName": actor.full_name,
        }
    }
    src = SourceSystem(
        organization_id=organization_id,
        system_code=code,
        name=connection_name.strip(),
        domain_type=entry.domain_type,
        vendor_type=entry.vendor_type,
        integration_mode="REST_API",
        external_tenant_ref=external_tenant_ref.strip(),
        is_simulated=False,
        connection_status=_LIFECYCLE_TO_DB_STATUS["CONFIGURED"],
        sync_schedule="Manual (Connection Only)",
        config_metadata=meta,
        created_at=now,
        updated_at=now,
    )
    db.add(src)
    db.flush()

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="CONNECTION_CREATED",
        entity_type="SourceConnection",
        entity_ref=code,
        details=f"Configured connection '{src.name}' for {code} (url={validated_url}, status=CONFIGURED).",
        after_state={
            "connectionId": str(src.id),
            "sourceSystemCode": code,
            "connectionName": src.name,
            "apiBaseUrl": validated_url,
            "externalTenantRef": src.external_tenant_ref,
            "configurationStatus": "CONFIGURED",
        },
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(src)
    return serialize_connection(src)


def update_connection(
    db: Session,
    *,
    organization_id: UUID,
    connection_id: UUID,
    actor: CurrentUser,
    connection_name: Optional[str] = None,
    description: Optional[str] = None,
    api_base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    external_tenant_ref: Optional[str] = None,
) -> dict[str, Any]:
    src = _require_connection(db, organization_id=organization_id, connection_id=connection_id)
    raw_cfg = dict(src.config_metadata or {})
    conn = dict(raw_cfg.get("_connection") or {})
    before = {
        "connectionName": src.name,
        "apiBaseUrl": conn.get("apiBaseUrl"),
        "externalTenantRef": src.external_tenant_ref,
        "configurationStatus": conn.get("lifecycleState"),
    }

    now = datetime.now(timezone.utc)
    credential_rotated = False
    if connection_name is not None:
        src.name = connection_name.strip()
    if description is not None:
        conn["description"] = description.strip()
    if api_base_url is not None:
        conn["apiBaseUrl"] = validate_connection_endpoint(src.system_code, api_base_url)
        conn["lifecycleState"] = "CONFIGURED"
        src.connection_status = _LIFECYCLE_TO_DB_STATUS["CONFIGURED"]
    if external_tenant_ref is not None:
        src.external_tenant_ref = external_tenant_ref.strip()
        conn["lifecycleState"] = "CONFIGURED"
        src.connection_status = _LIFECYCLE_TO_DB_STATUS["CONFIGURED"]
    if api_key is not None and api_key.strip():
        conn["_encryptedCredential"] = encrypt_secret(
            api_key.strip(),
            organization_id=organization_id,
            system_code=src.system_code,
        )
        conn["credentialRotatedAt"] = now.isoformat()
        conn["lifecycleState"] = "CONFIGURED"
        src.connection_status = _LIFECYCLE_TO_DB_STATUS["CONFIGURED"]
        credential_rotated = True

    raw_cfg["_connection"] = conn
    src.config_metadata = raw_cfg
    src.updated_at = now

    action = "CONNECTION_CREDENTIAL_ROTATED" if credential_rotated else "CONNECTION_UPDATED"
    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action=action,
        entity_type="SourceConnection",
        entity_ref=src.system_code,
        details=f"Updated connection '{src.name}' for {src.system_code} (credentialRotated={credential_rotated}).",
        before_state=before,
        after_state={
            "connectionName": src.name,
            "apiBaseUrl": conn.get("apiBaseUrl"),
            "externalTenantRef": src.external_tenant_ref,
            "configurationStatus": conn.get("lifecycleState"),
            "credentialRotated": credential_rotated,
        },
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(src)
    return serialize_connection(src)


def deactivate_connection(
    db: Session,
    *,
    organization_id: UUID,
    connection_id: UUID,
    actor: CurrentUser,
) -> dict[str, Any]:
    src = _require_connection(db, organization_id=organization_id, connection_id=connection_id)
    raw_cfg = dict(src.config_metadata or {})
    conn = dict(raw_cfg.get("_connection") or {})
    prev_state = conn.get("lifecycleState")

    conn["lifecycleState"] = "DISABLED"
    raw_cfg["_connection"] = conn
    src.config_metadata = raw_cfg
    src.connection_status = _LIFECYCLE_TO_DB_STATUS["DISABLED"]
    src.updated_at = datetime.now(timezone.utc)

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="CONNECTION_DEACTIVATED",
        entity_type="SourceConnection",
        entity_ref=src.system_code,
        details=f"Deactivated connection '{src.name}' ({src.system_code}).",
        before_state={"configurationStatus": prev_state},
        after_state={"configurationStatus": "DISABLED"},
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(src)
    return serialize_connection(src)


def _execute_probe(
    *,
    entry: ConnectorCatalogEntry,
    api_base_url: str,
    api_key: str,
    external_tenant_ref: str,
    http_client_factory: Optional[Callable[[], httpx.Client]] = None,
) -> dict[str, Any]:
    """Perform strictly read-only health, OpenAPI version/capability, and auth/tenant probe.

    NEVER fetches business records (suppliers, POs, GRNs, invoices, contracts, inspections, emails).
    """
    timeout = httpx.Timeout(connect=3.0, read=5.0, write=3.0, pool=3.0)
    client = (
        http_client_factory()
        if http_client_factory is not None
        else httpx.Client(timeout=timeout, follow_redirects=False)
    )
    try:
        with client:
            # 1. Health & service identity check
            health_res = client.get(f"{api_base_url}/health")
            if health_res.status_code != 200:
                return {
                    "outcome": "SOURCE_UNAVAILABLE",
                    "message": f"{entry.display_name} health endpoint returned HTTP {health_res.status_code}.",
                    "apiVersion": None,
                    "capabilitiesVerified": False,
                }
            health_json = health_res.json()
            if health_json.get("sourceSystemCode") != entry.source_system_code:
                return {
                    "outcome": "INVALID_CONFIGURATION",
                    "message": (
                        f"Endpoint responded as '{health_json.get('sourceSystemCode')}' "
                        f"instead of expected '{entry.source_system_code}'."
                    ),
                    "apiVersion": None,
                    "capabilitiesVerified": False,
                }
            if not health_json.get("databaseConnected"):
                return {
                    "outcome": "SOURCE_UNAVAILABLE",
                    "message": f"{entry.display_name} reported its source database is disconnected.",
                    "apiVersion": None,
                    "capabilitiesVerified": False,
                }

            # 2. OpenAPI version & capability check
            openapi_res = client.get(f"{api_base_url}/openapi.json")
            if openapi_res.status_code != 200:
                return {
                    "outcome": "UNSUPPORTED_API_VERSION",
                    "message": f"{entry.display_name} did not expose a valid OpenAPI schema.",
                    "apiVersion": None,
                    "capabilitiesVerified": False,
                }
            openapi_json = openapi_res.json()
            api_version = str((openapi_json.get("info") or {}).get("version") or "")
            if not api_version.startswith(entry.expected_api_major):
                return {
                    "outcome": "UNSUPPORTED_API_VERSION",
                    "message": f"Unsupported API version '{api_version}' (expected {entry.expected_api_major}x).",
                    "apiVersion": api_version or None,
                    "capabilitiesVerified": False,
                }
            available_paths = set((openapi_json.get("paths") or {}).keys())
            missing_paths = [p for p in entry.required_openapi_paths if p not in available_paths]
            if missing_paths:
                return {
                    "outcome": "UNSUPPORTED_API_VERSION",
                    "message": f"Provider is missing required capability endpoints ({len(missing_paths)} missing).",
                    "apiVersion": api_version,
                    "capabilitiesVerified": False,
                }

            # 3. Authenticated & tenant-scoped metadata check (ZERO business data fetched)
            meta_res = client.get(
                f"{api_base_url}/api/v1/metadata",
                headers={
                    entry.auth_header_name: api_key,
                    entry.tenant_header_name: external_tenant_ref,
                },
            )
            if meta_res.status_code == 401:
                return {
                    "outcome": "AUTHENTICATION_FAILED",
                    "message": f"{entry.display_name} rejected the configured API key.",
                    "apiVersion": api_version,
                    "capabilitiesVerified": True,
                }
            if meta_res.status_code in (400, 403):
                return {
                    "outcome": "TENANT_UNAUTHORIZED",
                    "message": f"Tenant '{external_tenant_ref}' is not authorized by {entry.display_name}.",
                    "apiVersion": api_version,
                    "capabilitiesVerified": True,
                }
            if meta_res.status_code != 200:
                return {
                    "outcome": "SOURCE_UNAVAILABLE",
                    "message": f"{entry.display_name} metadata check returned HTTP {meta_res.status_code}.",
                    "apiVersion": api_version,
                    "capabilitiesVerified": True,
                }

            return {
                "outcome": "SUCCESS",
                "message": f"Verified {entry.display_name} API v{api_version}, authentication, tenant scope, and required capabilities.",
                "apiVersion": api_version,
                "capabilitiesVerified": True,
            }
    except httpx.TimeoutException:
        return {
            "outcome": "TIMEOUT",
            "message": f"Connection to {entry.display_name} timed out before completing verification.",
            "apiVersion": None,
            "capabilitiesVerified": False,
        }
    except httpx.HTTPError:
        return {
            "outcome": "SOURCE_UNAVAILABLE",
            "message": f"Unable to reach {entry.display_name} at the configured service endpoint.",
            "apiVersion": None,
            "capabilitiesVerified": False,
        }
    except ValueError:
        return {
            "outcome": "INVALID_CONFIGURATION",
            "message": f"{entry.display_name} returned an invalid response payload.",
            "apiVersion": None,
            "capabilitiesVerified": False,
        }


def test_draft_connection(
    db: Session,
    *,
    organization_id: UUID,
    actor: CurrentUser,
    source_system_code: str,
    api_base_url: str,
    api_key: str,
    external_tenant_ref: str,
    http_client_factory: Optional[Callable[[], httpx.Client]] = None,
) -> dict[str, Any]:
    """Test unsaved connection parameters from the Setup Wizard without persisting secrets."""
    set_rls_org_context(db, organization_id)
    code = source_system_code.strip().upper()
    entry = CONNECTOR_CATALOG.get(code)
    if entry is None:
        raise ApiException(status_code=422, code="UNSUPPORTED_SOURCE_SYSTEM", message=f"Unsupported source '{source_system_code}'.")

    try:
        validated_url = validate_connection_endpoint(code, api_base_url)
    except ApiException as exc:
        probe = {
            "outcome": "INVALID_CONFIGURATION",
            "message": exc.message,
            "apiVersion": None,
            "capabilitiesVerified": False,
        }
    else:
        probe = _execute_probe(
            entry=entry,
            api_base_url=validated_url,
            api_key=api_key.strip(),
            external_tenant_ref=external_tenant_ref.strip(),
            http_client_factory=http_client_factory,
        )

    now = datetime.now(timezone.utc)
    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="CONNECTION_DRAFT_TESTED",
        entity_type="SourceConnection",
        entity_ref=code,
        outcome="Completed" if probe["outcome"] == "SUCCESS" else "Flagged",
        details=f"Draft connection test for {code} finished with outcome={probe['outcome']}.",
        after_state={"sourceSystemCode": code, "outcome": probe["outcome"], "apiVersion": probe["apiVersion"]},
    )
    db.commit()
    return {
        "sourceSystemCode": code,
        "outcome": probe["outcome"],
        "message": probe["message"],
        "apiVersion": probe["apiVersion"],
        "capabilitiesVerified": probe["capabilitiesVerified"],
        "testedAt": now.isoformat(),
    }


def test_saved_connection(
    db: Session,
    *,
    organization_id: UUID,
    connection_id: UUID,
    actor: CurrentUser,
    http_client_factory: Optional[Callable[[], httpx.Client]] = None,
) -> dict[str, Any]:
    """Run real backend-to-backend Test Connection for a saved connection and persist lifecycle state."""
    src = _require_connection(db, organization_id=organization_id, connection_id=connection_id)
    entry = CONNECTOR_CATALOG[src.system_code]
    raw_cfg = dict(src.config_metadata or {})
    conn = dict(raw_cfg.get("_connection") or {})

    if conn.get("lifecycleState") == "DISABLED":
        raise ApiException(
            status_code=409,
            code="CONNECTION_DISABLED",
            message="Deactivated connections must be updated/re-enabled before testing.",
        )

    enc_env = conn.get("_encryptedCredential")
    if not enc_env:
        raise ApiException(
            status_code=422,
            code="INVALID_CONFIGURATION",
            message="No server-side credential is stored for this connection.",
        )

    now = datetime.now(timezone.utc)
    # Mark TESTING before outbound probe
    conn["lifecycleState"] = "TESTING"
    raw_cfg["_connection"] = conn
    src.config_metadata = raw_cfg
    src.updated_at = now
    db.flush()

    try:
        validated_url = validate_connection_endpoint(src.system_code, str(conn.get("apiBaseUrl") or ""))
        plaintext_key = decrypt_secret(enc_env, organization_id=organization_id, system_code=src.system_code)
    except (ApiException, ValueError) as exc:
        probe = {
            "outcome": "INVALID_CONFIGURATION",
            "message": getattr(exc, "message", str(exc)),
            "apiVersion": None,
            "capabilitiesVerified": False,
        }
    else:
        probe = _execute_probe(
            entry=entry,
            api_base_url=validated_url,
            api_key=plaintext_key,
            external_tenant_ref=str(src.external_tenant_ref or ""),
            http_client_factory=http_client_factory,
        )

    new_state = "CONNECTED" if probe["outcome"] == "SUCCESS" else "CONNECTION_FAILED"
    conn["lifecycleState"] = new_state
    conn["lastTestAt"] = now.isoformat()
    conn["lastTestOutcome"] = probe["outcome"]
    conn["apiVersion"] = probe["apiVersion"] or conn.get("apiVersion")
    conn["capabilitiesVerified"] = bool(probe["capabilitiesVerified"])
    if probe["outcome"] == "SUCCESS":
        conn["lastSuccessfulTestAt"] = now.isoformat()
        conn["lastErrorCategory"] = None
        conn["lastErrorMessage"] = None
        src.last_error_code = None
    else:
        conn["lastErrorCategory"] = probe["outcome"]
        conn["lastErrorMessage"] = probe["message"]
        src.last_error_code = probe["outcome"]

    raw_cfg["_connection"] = dict(conn)
    src.config_metadata = dict(raw_cfg)
    flag_modified(src, "config_metadata")
    src.connection_status = _LIFECYCLE_TO_DB_STATUS[new_state]
    src.updated_at = now

    write_audit_log(
        db,
        organization_id=organization_id,
        actor=actor,
        module="Integrations",
        action="CONNECTION_TESTED",
        entity_type="SourceConnection",
        entity_ref=src.system_code,
        outcome="Completed" if probe["outcome"] == "SUCCESS" else "Flagged",
        details=f"Connection test for '{src.name}' ({src.system_code}) -> {probe['outcome']}.",
        after_state={
            "connectionId": str(src.id),
            "configurationStatus": new_state,
            "outcome": probe["outcome"],
            "apiVersion": conn.get("apiVersion"),
        },
    )
    db.commit()
    set_rls_org_context(db, organization_id)
    db.refresh(src)
    return {
        "outcome": probe["outcome"],
        "message": probe["message"],
        "apiVersion": probe["apiVersion"],
        "capabilitiesVerified": probe["capabilitiesVerified"],
        "testedAt": now.isoformat(),
        "connection": serialize_connection(src),
    }
