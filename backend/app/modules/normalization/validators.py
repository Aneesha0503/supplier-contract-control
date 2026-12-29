"""Deterministic Financial, Quantity, Date, Currency & Identifier Validators (Phase 1, Task 9).

Strictly enforces:
- Python `Decimal` exclusively for all monetary & quantity values (never float math).
- Actual ISO-4217 currency membership (`ISO_4217_CURRENCY_SET`); never assumes a default currency.
- UTC timestamp normalization while preserving source timezone offset/label.
- Explicit distinction between PRESENT, MISSING, NULL, INVALID, and AMBIGUOUS.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from app.models.canonical import ISO_4217_CURRENCY_SET
from app.modules.integrations.normalizer import UOM_SYNONYM_MAP
from app.modules.normalization.errors import (
    IssueSeverity,
    NormalizationErrorCode,
    NormalizationIssue,
)
from app.modules.normalization.schemas import ValueState

MONEY_QUANT = Decimal("0.0001")
QTY_QUANT = Decimal("0.0001")


def classify_presence(payload: dict[str, Any], key: str) -> tuple[ValueState, Any]:
    if key not in payload:
        return ValueState.MISSING, None
    val = payload[key]
    if val is None:
        return ValueState.NULL, None
    if isinstance(val, str) and not val.strip():
        return ValueState.NULL, val
    return ValueState.PRESENT, val


def parse_required_identifier(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    field_path: Optional[str] = None,
) -> tuple[Optional[str], ValueState]:
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.MISSING_MANDATORY_IDENTIFIER,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Mandatory identifier '{path}' is {state.value.lower()}.",
                original_value=raw,
                value_state=state.value,
            )
        )
        return None, state
    val = str(raw).strip()
    if not val:
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.MISSING_MANDATORY_IDENTIFIER,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Mandatory identifier '{path}' is blank.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    return val, ValueState.PRESENT


def parse_decimal_money(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    required: bool = True,
    allow_negative: bool = False,
    field_path: Optional[str] = None,
) -> tuple[Optional[Decimal], ValueState]:
    """Parse monetary value strictly via Python Decimal (rejects floats if NaN/Inf, converts safely via str)."""
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        if required:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_MONETARY_VALUE,
                    severity=IssueSeverity.ERROR,
                    field_path=path,
                    message=f"Required monetary field '{path}' is {state.value.lower()}.",
                    original_value=raw,
                    value_state=state.value,
                )
            )
        return None, state
    if isinstance(raw, bool):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_MONETARY_VALUE,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Monetary field '{path}' cannot be boolean.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    try:
        cleaned = str(raw).strip().replace(",", "")
        dec = Decimal(cleaned)
        if not dec.is_finite():
            raise InvalidOperation("non-finite decimal")
    except (InvalidOperation, ValueError):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_MONETARY_VALUE,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Monetary field '{path}' has invalid Decimal value '{raw}'.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    if not allow_negative and dec < Decimal("0"):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_MONETARY_VALUE,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Monetary field '{path}' cannot be negative ({dec}).",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    return dec.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP), ValueState.PRESENT


def parse_decimal_quantity(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    required: bool = True,
    allow_negative: bool = False,
    field_path: Optional[str] = None,
) -> tuple[Optional[Decimal], ValueState]:
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        if required:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_QUANTITY,
                    severity=IssueSeverity.ERROR,
                    field_path=path,
                    message=f"Required quantity field '{path}' is {state.value.lower()}.",
                    original_value=raw,
                    value_state=state.value,
                )
            )
        return None, state
    if isinstance(raw, bool):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_QUANTITY,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Quantity field '{path}' cannot be boolean.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    try:
        dec = Decimal(str(raw).strip().replace(",", ""))
        if not dec.is_finite():
            raise InvalidOperation("non-finite")
    except (InvalidOperation, ValueError):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_QUANTITY,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Quantity field '{path}' has invalid numeric value '{raw}'.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    if not allow_negative and dec < Decimal("0"):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_QUANTITY,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Quantity field '{path}' cannot be negative ({dec}).",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    return dec.quantize(QTY_QUANT, rounding=ROUND_HALF_UP), ValueState.PRESENT


def parse_currency_code(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    required: bool = True,
    field_path: Optional[str] = None,
) -> tuple[Optional[str], ValueState]:
    """Validate strict ISO-4217 currency membership; NEVER assumes a default currency."""
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        if required:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_CURRENCY,
                    severity=IssueSeverity.ERROR,
                    field_path=path,
                    message=f"Required currency '{path}' is {state.value.lower()}; default currency is never assumed.",
                    original_value=raw,
                    value_state=state.value,
                )
            )
        return None, state
    code = str(raw).strip().upper()
    if code not in ISO_4217_CURRENCY_SET:
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_CURRENCY,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Currency '{raw}' is not a valid ISO-4217 code.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID
    return code, ValueState.PRESENT


def parse_uom(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    required: bool = True,
    field_path: Optional[str] = None,
) -> tuple[Optional[str], Optional[str], ValueState]:
    """Return (original_uom, canonical_uom, ValueState) using authoritative UN/ECE synonym map."""
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        if required:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_UOM,
                    severity=IssueSeverity.ERROR,
                    field_path=path,
                    message=f"Required unit of measure '{path}' is {state.value.lower()}.",
                    original_value=raw,
                    value_state=state.value,
                )
            )
        return None, None, state
    orig = str(raw).strip()
    mapped = UOM_SYNONYM_MAP.get(orig.upper())
    if mapped is None:
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_UOM,
                severity=IssueSeverity.WARNING,
                field_path=path,
                message=f"Unit of measure '{orig}' is not in the standard UN/ECE synonym map; preserved verbatim.",
                original_value=orig,
                value_state=ValueState.AMBIGUOUS.value,
            )
        )
        return orig, orig.upper(), ValueState.AMBIGUOUS
    return orig, mapped, ValueState.PRESENT


def parse_iso_date(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    required: bool = False,
    field_path: Optional[str] = None,
) -> tuple[Optional[str], ValueState]:
    """Parse YYYY-MM-DD date without silently inferring missing dates."""
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        if required:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_DATE,
                    severity=IssueSeverity.ERROR,
                    field_path=path,
                    message=f"Required date '{path}' is {state.value.lower()}.",
                    original_value=raw,
                    value_state=state.value,
                )
            )
        return None, state
    text_val = str(raw).strip()
    try:
        parsed = date.fromisoformat(text_val[:10] if "T" in text_val else text_val)
        return parsed.isoformat(), ValueState.PRESENT
    except ValueError:
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_DATE,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Date field '{path}' has invalid ISO date '{raw}'.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, ValueState.INVALID


def parse_utc_timestamp(
    payload: dict[str, Any],
    key: str,
    issues: list[NormalizationIssue],
    *,
    required: bool = False,
    field_path: Optional[str] = None,
) -> tuple[Optional[str], Optional[str], ValueState]:
    """Normalize timestamp to UTC ISO-8601 while preserving original source timezone info."""
    path = field_path or key
    state, raw = classify_presence(payload, key)
    if state in (ValueState.MISSING, ValueState.NULL):
        if required:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_TIMESTAMP,
                    severity=IssueSeverity.ERROR,
                    field_path=path,
                    message=f"Required timestamp '{path}' is {state.value.lower()}.",
                    original_value=raw,
                    value_state=state.value,
                )
            )
        return None, None, state
    text_val = str(raw).strip()
    try:
        iso_str = text_val.replace("Z", "+00:00") if text_val.endswith("Z") else text_val
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            # Naive timestamp: record warning, preserve as UTC-assumed with explicit source_timezone='NAIVE'
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_TIMESTAMP,
                    severity=IssueSeverity.WARNING,
                    field_path=path,
                    message=f"Timestamp '{path}' lacked timezone offset; normalized assuming UTC.",
                    original_value=raw,
                    value_state=ValueState.AMBIGUOUS.value,
                )
            )
            return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z"), "NAIVE", ValueState.PRESENT
        tz_label = "UTC" if text_val.endswith("Z") else str(dt.tzinfo)
        utc_iso = dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        return utc_iso, tz_label, ValueState.PRESENT
    except ValueError:
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.INVALID_TIMESTAMP,
                severity=IssueSeverity.ERROR,
                field_path=path,
                message=f"Timestamp field '{path}' has invalid ISO-8601 value '{raw}'.",
                original_value=raw,
                value_state=ValueState.INVALID.value,
            )
        )
        return None, None, ValueState.INVALID
