"""Tenant-Bound Connector Authentication Abstraction (Phase 1, Task 12).

Reuses `connection_crypto.encrypt_secret` / `decrypt_secret` (`HMAC-SHA256-CTR-ETM-V1`).
Never stores plaintext credentials and never leaks secrets into logs or API responses.
"""
from __future__ import annotations

from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.integrations.connection_crypto import decrypt_secret, encrypt_secret
from app.modules.integrations.connectors.capabilities import AuthScheme


class EncryptedCredentialRef(BaseModel):
    """Encrypted credential envelope bound to `(organization_id, system_code)`."""

    model_config = ConfigDict(extra="forbid")

    auth_scheme: AuthScheme
    header_name: str = "X-API-Key"
    encrypted_envelope: dict[str, Any]
    tenant_header_name: str = "X-Tenant-ID"

    @classmethod
    def from_plaintext(
        cls,
        *,
        plaintext_secret: str,
        organization_id: UUID,
        system_code: str,
        auth_scheme: AuthScheme = AuthScheme.API_KEY_HEADER,
        header_name: str = "X-API-Key",
    ) -> "EncryptedCredentialRef":
        env = encrypt_secret(
            plaintext_secret,
            organization_id=organization_id,
            system_code=system_code,
        )
        return cls(
            auth_scheme=auth_scheme,
            header_name=header_name,
            encrypted_envelope=env,
        )


class ConnectorAuthProvider:
    """Decrypts tenant-bound credentials strictly in memory when building request headers."""

    def __init__(
        self,
        *,
        organization_id: UUID,
        system_code: str,
        credential_ref: EncryptedCredentialRef,
        external_tenant_id: Optional[str] = None,
    ) -> None:
        self.organization_id = organization_id
        self.system_code = system_code
        self.credential_ref = credential_ref
        self.external_tenant_id = external_tenant_id or str(organization_id)

    def build_headers(self) -> dict[str, str]:
        secret = decrypt_secret(
            self.credential_ref.encrypted_envelope,
            organization_id=self.organization_id,
            system_code=self.system_code,
        )
        headers: dict[str, str] = {
            self.credential_ref.tenant_header_name: self.external_tenant_id,
        }
        if self.credential_ref.auth_scheme == AuthScheme.BEARER_OAUTH2:
            headers["Authorization"] = f"Bearer {secret}"
        else:
            headers[self.credential_ref.header_name] = secret
        return headers
