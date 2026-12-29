"""Structured Correlation Engine Errors (Phase 1, Task 10)."""
from __future__ import annotations

from enum import Enum


class CorrelationErrorCode(str, Enum):
    CROSS_TENANT_COLLISION = "CROSS_TENANT_COLLISION"
    SELF_LOOP_PROHIBITED = "SELF_LOOP_PROHIBITED"
    INVALID_STATE_TRANSITION = "INVALID_STATE_TRANSITION"
    AI_PROPOSED_APPROVAL_REQUIRED = "AI_PROPOSED_APPROVAL_REQUIRED"
    AMBIGUOUS_CANNOT_AUTO_VERIFY = "AMBIGUOUS_CANNOT_AUTO_VERIFY"
    SOD_VIOLATION = "SOD_VIOLATION"
    FORBIDDEN = "FORBIDDEN"
    CORRELATION_NOT_FOUND = "CORRELATION_NOT_FOUND"
    UNSUPPORTED_ENTITY_TYPE = "UNSUPPORTED_ENTITY_TYPE"


class CorrelationError(Exception):
    def __init__(self, code: CorrelationErrorCode, message: str, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(f"{code.value}: {message}")
