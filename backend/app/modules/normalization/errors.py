"""Structured Normalization Errors and Issue Models (Phase 1, Task 9)."""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class IssueSeverity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"


class NormalizationErrorCode(str, Enum):
    MISSING_MANDATORY_IDENTIFIER = "MISSING_MANDATORY_IDENTIFIER"
    INVALID_DATE = "INVALID_DATE"
    INVALID_TIMESTAMP = "INVALID_TIMESTAMP"
    INVALID_MONETARY_VALUE = "INVALID_MONETARY_VALUE"
    INVALID_CURRENCY = "INVALID_CURRENCY"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    INVALID_QUANTITY = "INVALID_QUANTITY"
    INVALID_UOM = "INVALID_UOM"
    BROKEN_SOURCE_REFERENCE = "BROKEN_SOURCE_REFERENCE"
    AMBIGUOUS_IDENTITY_REFERENCE = "AMBIGUOUS_IDENTITY_REFERENCE"
    DUPLICATE_SOURCE_RECORD = "DUPLICATE_SOURCE_RECORD"
    UNSUPPORTED_SCHEMA_VERSION = "UNSUPPORTED_SCHEMA_VERSION"
    MALFORMED_NESTED_RECORD = "MALFORMED_NESTED_RECORD"
    INVALID_TENANT_SOURCE = "INVALID_TENANT_SOURCE"
    UNSUPPORTED_ENTITY_TYPE = "UNSUPPORTED_ENTITY_TYPE"
    MISSING_FIELD = "MISSING_FIELD"


class NormalizationIssue(BaseModel):
    """Structured validation or mapping issue; invalid fields are never silently dropped."""

    model_config = ConfigDict(extra="forbid")

    code: NormalizationErrorCode
    severity: IssueSeverity
    field_path: str
    message: str
    original_value: Any = None
    value_state: str = "INVALID"  # MISSING | NULL | INVALID | AMBIGUOUS


class NormalizationError(Exception):
    """Raised only for programmer/configuration errors; runtime record errors return structured outcomes."""

    def __init__(self, code: NormalizationErrorCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code.value}: {message}")
