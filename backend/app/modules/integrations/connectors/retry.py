"""Retry Policy (Exponential Backoff + Jitter), Circuit Breaker & Cancellation (Phase 1, Task 12)."""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, TypeVar

T = TypeVar("T")


class ConnectorError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False, retry_after_seconds: Optional[float] = None) -> None:
        self.code = code
        self.message = message
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"{code}: {message}")


class RateLimitError(ConnectorError):
    def __init__(self, message: str, *, retry_after_seconds: float = 1.0) -> None:
        super().__init__("RATE_LIMITED", message, retryable=True, retry_after_seconds=retry_after_seconds)


class TransientConnectorError(ConnectorError):
    def __init__(self, message: str, *, code: str = "TRANSIENT_ERROR") -> None:
        super().__init__(code, message, retryable=True)


class PermanentConnectorError(ConnectorError):
    def __init__(self, message: str, *, code: str = "PERMANENT_ERROR") -> None:
        super().__init__(code, message, retryable=False)


class CircuitBreakerOpenError(ConnectorError):
    def __init__(self, connector_code: str) -> None:
        super().__init__(
            "CIRCUIT_BREAKER_OPEN",
            f"Circuit breaker is OPEN for connector '{connector_code}'.",
            retryable=True,
        )


class JobCancelledError(ConnectorError):
    def __init__(self, reason: str = "Job cancellation requested") -> None:
        super().__init__("JOB_CANCELLED", reason, retryable=False)


class CancellationToken:
    """Thread-safe cooperative cancellation token for long-running connector retrievals."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self.reason: Optional[str] = None

    def cancel(self, reason: str = "Cancelled by operator") -> None:
        self.reason = reason
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise JobCancelledError(self.reason or "Job cancelled")


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.05
    max_delay_seconds: float = 5.0
    jitter_ratio: float = 0.2

    def compute_delay(self, attempt: int, *, retry_after: Optional[float] = None, seed: str = "scc") -> float:
        if retry_after is not None and retry_after > 0:
            return min(retry_after, self.max_delay_seconds)
        raw = min(self.base_delay_seconds * (2 ** max(0, attempt - 1)), self.max_delay_seconds)
        # Deterministic jitter derived from (seed, attempt) for reproducible tests
        h = int(hashlib.sha256(f"{seed}:{attempt}".encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
        jitter = raw * self.jitter_ratio * h
        return round(min(raw + jitter, self.max_delay_seconds), 4)


class CircuitBreaker:
    """Per-connector circuit breaker (`CLOSED` -> `OPEN` -> `HALF_OPEN`)."""

    def __init__(
        self,
        connector_code: str,
        *,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
    ) -> None:
        self.connector_code = connector_code
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self._state = "CLOSED"
        self._failure_count = 0
        self._opened_at: Optional[float] = None

    @property
    def state(self) -> str:
        if self._state == "OPEN" and self._opened_at is not None:
            if (time.monotonic() - self._opened_at) >= self.recovery_timeout_seconds:
                self._state = "HALF_OPEN"
        return self._state

    def allow_request(self) -> None:
        if self.state == "OPEN":
            raise CircuitBreakerOpenError(self.connector_code)

    def record_success(self) -> None:
        self._failure_count = 0
        self._state = "CLOSED"
        self._opened_at = None

    def record_failure(self) -> None:
        self._failure_count += 1
        if self._failure_count >= self.failure_threshold:
            self._state = "OPEN"
            self._opened_at = time.monotonic()


def execute_with_retry(
    fn: Callable[[], T],
    *,
    policy: RetryPolicy,
    circuit_breaker: Optional[CircuitBreaker] = None,
    cancellation: Optional[CancellationToken] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    seed: str = "scc",
) -> T:
    last_exc: Optional[Exception] = None
    for attempt in range(1, policy.max_attempts + 1):
        if cancellation:
            cancellation.raise_if_cancelled()
        if circuit_breaker:
            circuit_breaker.allow_request()
        try:
            result = fn()
            if circuit_breaker:
                circuit_breaker.record_success()
            return result
        except ConnectorError as exc:
            last_exc = exc
            if circuit_breaker and exc.retryable:
                circuit_breaker.record_failure()
            if not exc.retryable or attempt >= policy.max_attempts:
                raise
            delay = policy.compute_delay(attempt, retry_after=exc.retry_after_seconds, seed=seed)
            if delay > 0:
                sleep_fn(delay)
    assert last_exc is not None
    raise last_exc
