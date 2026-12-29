"""Secure File Retrieval Client with SHA-256, Size Limit & Safe Filename Enforcement (Phase 1, Task 12)."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional, Protocol

from app.modules.integrations.connectors.cursor import SourceFileDescriptor
from app.modules.integrations.connectors.retry import (
    CancellationToken,
    CircuitBreaker,
    PermanentConnectorError,
    RetryPolicy,
    execute_with_retry,
)

SUPPORTED_FILE_FORMATS: set[str] = {"PDF", "DOCX", "XLSX", "CSV", "EML", "HTML", "JSON"}
DEFAULT_MAX_FILE_BYTES: int = 25 * 1024 * 1024  # 25 MB


class FileTransport(Protocol):
    def download_bytes(self, download_ref: str, *, timeout_seconds: float = 30.0) -> bytes: ...


@dataclass(frozen=True)
class RetrievedFilePayload:
    source_file_id: str
    safe_filename: str
    original_filename: str
    mime_type: str
    file_format: str
    sha256: str
    size_bytes: int
    content: bytes


def sanitize_filename(raw_name: str) -> str:
    base = raw_name.replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    if not cleaned:
        raise PermanentConnectorError("Unsafe or empty filename rejected.", code="UNSAFE_FILENAME")
    return cleaned[:200]


class SecureFileClient:
    """Retrieves unstructured files with SHA-256 verification, size limits, safe filenames, and retry."""

    def __init__(
        self,
        *,
        transport: FileTransport,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        retry_policy: RetryPolicy = RetryPolicy(),
        circuit_breaker: Optional[CircuitBreaker] = None,
    ) -> None:
        self.transport = transport
        self.max_file_bytes = max_file_bytes
        self.retry_policy = retry_policy
        self.circuit_breaker = circuit_breaker

    def retrieve(
        self,
        descriptor: SourceFileDescriptor,
        *,
        cancellation: Optional[CancellationToken] = None,
        sleep_fn=lambda _: None,
    ) -> RetrievedFilePayload:
        safe_name = sanitize_filename(descriptor.file_name)
        fmt = descriptor.file_format.strip().upper()
        if fmt not in SUPPORTED_FILE_FORMATS:
            raise PermanentConnectorError(
                f"Unsupported file format '{descriptor.file_format}'.",
                code="UNSUPPORTED_FILE_FORMAT",
            )
        if descriptor.size_bytes > self.max_file_bytes:
            raise PermanentConnectorError(
                f"Declared file size {descriptor.size_bytes} exceeds limit {self.max_file_bytes}.",
                code="FILE_TOO_LARGE",
            )

        raw_bytes = execute_with_retry(
            lambda: self.transport.download_bytes(descriptor.download_ref),
            policy=self.retry_policy,
            circuit_breaker=self.circuit_breaker,
            cancellation=cancellation,
            sleep_fn=sleep_fn,
            seed=descriptor.source_file_id,
        )

        if len(raw_bytes) == 0:
            raise PermanentConnectorError("Downloaded file is empty.", code="EMPTY_FILE")
        if len(raw_bytes) > self.max_file_bytes:
            raise PermanentConnectorError(
                f"Downloaded file size {len(raw_bytes)} exceeds limit {self.max_file_bytes}.",
                code="FILE_TOO_LARGE",
            )

        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if descriptor.expected_sha256 and actual_sha.lower() != descriptor.expected_sha256.lower():
            raise PermanentConnectorError(
                f"SHA-256 mismatch for '{safe_name}': expected {descriptor.expected_sha256}, got {actual_sha}.",
                code="CHECKSUM_MISMATCH",
            )

        return RetrievedFilePayload(
            source_file_id=descriptor.source_file_id,
            safe_filename=safe_name,
            original_filename=descriptor.file_name,
            mime_type=descriptor.mime_type,
            file_format=fmt,
            sha256=actual_sha,
            size_bytes=len(raw_bytes),
            content=raw_bytes,
        )
