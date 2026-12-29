"""Service API-key authentication, tenant isolation, and access audit logging."""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Any, Callable, Optional

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from .config import SourceSettings


@dataclass(frozen=True)
class RequestAuthContext:
    tenant_id: str
    source_system_code: str


def build_auth_dependency(
    settings: SourceSettings,
    get_db: Callable[..., Any],
    audit_model: type[Any],
):
    """Return a FastAPI dependency verifying service API key + tenant scope + writing audit log."""

    def verify_source_request(
        request: Request,
        x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
        authorization: Optional[str] = Header(default=None, alias="Authorization"),
        x_tenant_id: Optional[str] = Header(default=None, alias="X-Tenant-ID"),
        db: Session = Depends(get_db),
    ) -> RequestAuthContext:
        provided_key = x_api_key
        if not provided_key and authorization and authorization.lower().startswith("bearer "):
            provided_key = authorization[7:].strip()

        if not provided_key or not hmac.compare_digest(provided_key, settings.api_key):
            raise HTTPException(
                status_code=401,
                detail={"code": "UNAUTHORIZED", "message": "Invalid or missing source-system API key."},
            )

        if not x_tenant_id or not x_tenant_id.strip():
            raise HTTPException(
                status_code=400,
                detail={"code": "TENANT_HEADER_REQUIRED", "message": "X-Tenant-ID header is required."},
            )

        tenant = x_tenant_id.strip()
        if tenant not in settings.allowed_tenants:
            raise HTTPException(
                status_code=403,
                detail={"code": "TENANT_FORBIDDEN", "message": f"Tenant '{tenant}' is not authorized for {settings.source_system_code}."},
            )

        try:
            db.add(
                audit_model(
                    tenant_id=tenant,
                    source_system_code=settings.source_system_code,
                    method=request.method,
                    path=str(request.url.path),
                    status_code=200,
                    detail="authorized_read",
                )
            )
            db.commit()
        except Exception:
            db.rollback()

        return RequestAuthContext(tenant_id=tenant, source_system_code=settings.source_system_code)

    return verify_source_request
