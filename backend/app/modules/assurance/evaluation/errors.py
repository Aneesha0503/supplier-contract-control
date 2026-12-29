"""Structured Supplier Assurance Evaluation Errors (Phase 1, Task 11)."""
from __future__ import annotations

from enum import Enum


class AssuranceEvalErrorCode(str, Enum):
    EVALUATION_NOT_FOUND = "EVALUATION_NOT_FOUND"
    FINDING_NOT_FOUND = "FINDING_NOT_FOUND"
    TENANT_ACCESS_DENIED = "TENANT_ACCESS_DENIED"
    INVALID_EVALUATION_INPUT = "INVALID_EVALUATION_INPUT"
    FORBIDDEN = "FORBIDDEN"


class AssuranceEvalError(Exception):
    def __init__(self, code: AssuranceEvalErrorCode, message: str, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(f"{code.value}: {message}")
