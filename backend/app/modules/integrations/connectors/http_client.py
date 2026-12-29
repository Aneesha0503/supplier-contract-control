"""Resilient Injectable HTTP Client for Enterprise Connectors (Phase 1, Task 12).

Uses an injectable `HttpTransport` protocol so tests run 100% offline with mocked
transports (zero live calls to ApexERP, ApexDMS, ApexQMS, or ApexMail).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from app.modules.integrations.connectors.authentication import ConnectorAuthProvider
from app.modules.integrations.connectors.retry import (
    CancellationToken,
    CircuitBreaker,
    PermanentConnectorError,
    RateLimitError,
    RetryPolicy,
    TransientConnectorError,
    execute_with_retry,
)


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)
    json_body: Optional[Any] = None
    raw_bytes: Optional[bytes] = None


class HttpTransport(Protocol):
    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str],
        params: Optional[dict[str, Any]] = None,
        timeout_seconds: float = 15.0,
    ) -> HttpResponse: ...


class ResilientHttpClient:
    """Wraps `HttpTransport` with tenant-bound auth, timeouts, rate-limit, retry+jitter, and circuit breaker."""

    def __init__(
        self,
        *,
        base_url: str,
        transport: HttpTransport,
        auth_provider: Optional[ConnectorAuthProvider] = None,
        retry_policy: RetryPolicy = RetryPolicy(),
        circuit_breaker: Optional[CircuitBreaker] = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.auth_provider = auth_provider
        self.retry_policy = retry_policy
        self.circuit_breaker = circuit_breaker
        self.timeout_seconds = timeout_seconds

    def get(
        self,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        cancellation: Optional[CancellationToken] = None,
        sleep_fn=lambda _: None,
    ) -> HttpResponse:
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {"Accept": "application/json"}
        if self.auth_provider is not None:
            headers.update(self.auth_provider.build_headers())

        def _call() -> HttpResponse:
            resp = self.transport.request(
                method="GET",
                url=url,
                headers=headers,
                params=params,
                timeout_seconds=self.timeout_seconds,
            )
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "0.1"))
                raise RateLimitError(f"HTTP 429 rate limited on {path}", retry_after_seconds=retry_after)
            if resp.status_code >= 500:
                raise TransientConnectorError(f"HTTP {resp.status_code} transient failure on {path}")
            if resp.status_code in (401, 403):
                raise PermanentConnectorError(f"HTTP {resp.status_code} authentication/authorization failure", code="AUTH_FAILED")
            if resp.status_code >= 400:
                raise PermanentConnectorError(f"HTTP {resp.status_code} client error on {path}", code=f"HTTP_{resp.status_code}")
            return resp

        return execute_with_retry(
            _call,
            policy=self.retry_policy,
            circuit_breaker=self.circuit_breaker,
            cancellation=cancellation,
            sleep_fn=sleep_fn,
            seed=url,
        )
