"""Server-side authenticated encryption for external source-system credentials.

Uses Encrypt-then-MAC (HMAC-SHA256 CTR stream cipher + HMAC-SHA256 authentication tag)
with tenant-bound Associated Data (`organization_id` + `system_code`) and random 16-byte
nonces per encryption. Master key is supplied via `SCC_CREDENTIALS_ENCRYPTION_KEY`.
Zero external cryptographic dependencies; ciphertext is bound to its tenant and cannot
be decrypted under a different organization_id or system_code.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from typing import Any
from uuid import UUID

from app.core.config import settings


def _derive_keys(master_key: str, *, organization_id: UUID, system_code: str, key_id: str) -> tuple[bytes, bytes]:
    mk = master_key.encode("utf-8")
    scope = f"{organization_id}:{system_code.upper()}:{key_id}".encode("utf-8")
    k_enc = hmac.new(mk, b"scc-cred-enc-v1:" + scope, hashlib.sha256).digest()
    k_mac = hmac.new(mk, b"scc-cred-mac-v1:" + scope, hashlib.sha256).digest()
    return k_enc, k_mac


def _keystream(k_enc: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(k_enc, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_secret(
    plaintext: str,
    *,
    organization_id: UUID,
    system_code: str,
    master_key: str | None = None,
    key_id: str | None = None,
) -> dict[str, Any]:
    """Encrypt a credential string and return a JSON-serializable authenticated envelope."""
    if not plaintext or not plaintext.strip():
        raise ValueError("Credential plaintext must be non-empty.")
    mk = master_key or settings.SCC_CREDENTIALS_ENCRYPTION_KEY
    kid = key_id or settings.SCC_CREDENTIALS_KEY_ID
    k_enc, k_mac = _derive_keys(mk, organization_id=organization_id, system_code=system_code, key_id=kid)

    pt_bytes = plaintext.encode("utf-8")
    nonce = secrets.token_bytes(16)
    stream = _keystream(k_enc, nonce, len(pt_bytes))
    ct_bytes = bytes(a ^ b for a, b in zip(pt_bytes, stream))

    aad = f"v1|{organization_id}|{system_code.upper()}|{kid}|".encode("utf-8")
    tag = hmac.new(k_mac, aad + nonce + ct_bytes, hashlib.sha256).digest()

    return {
        "alg": "HMAC-SHA256-CTR-ETM-V1",
        "keyId": kid,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ct_bytes).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }


def decrypt_secret(
    envelope: dict[str, Any],
    *,
    organization_id: UUID,
    system_code: str,
    master_key: str | None = None,
) -> str:
    """Authenticate and decrypt a stored credential envelope for its exact tenant & source."""
    if not isinstance(envelope, dict) or envelope.get("alg") != "HMAC-SHA256-CTR-ETM-V1":
        raise ValueError("Invalid or unsupported encrypted credential envelope.")

    kid = str(envelope.get("keyId") or settings.SCC_CREDENTIALS_KEY_ID)
    mk = master_key or settings.SCC_CREDENTIALS_ENCRYPTION_KEY
    k_enc, k_mac = _derive_keys(mk, organization_id=organization_id, system_code=system_code, key_id=kid)

    nonce = base64.b64decode(envelope["nonce"])
    ct_bytes = base64.b64decode(envelope["ciphertext"])
    tag = base64.b64decode(envelope["tag"])

    aad = f"v1|{organization_id}|{system_code.upper()}|{kid}|".encode("utf-8")
    expected_tag = hmac.new(k_mac, aad + nonce + ct_bytes, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Credential authentication failed (tenant mismatch or tampered ciphertext).")

    stream = _keystream(k_enc, nonce, len(ct_bytes))
    pt_bytes = bytes(a ^ b for a, b in zip(ct_bytes, stream))
    return pt_bytes.decode("utf-8")
