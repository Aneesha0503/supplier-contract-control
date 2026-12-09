"""Authoritative Financial Integrity & Rounding Policy (Milestone 1).

- All monetary storage uses PostgreSQL NUMERIC(18, 4) and Python Decimal.
- Floating-point arithmetic is prohibited for authoritative financial calculations.
- Rounding mode is strictly ROUND_HALF_UP.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Union

from app.core.schemas import ApiException

SUPPORTED_CURRENCIES: frozenset[str] = frozenset({"USD", "EUR", "GBP"})

LEDGER_QUANT = Decimal("0.0001")
DISPLAY_QUANT = Decimal("0.01")
PCT_QUANT = Decimal("0.01")
ROUNDING_MODE = ROUND_HALF_UP

DecimalInput = Union[Decimal, int, str]


def to_decimal(value: DecimalInput, *, field_name: str = "amount") -> Decimal:
    if isinstance(value, float):
        # Convert via str() if an upstream JSON parser produced float, never do float math
        value = str(value)
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ApiException(
            status_code=422,
            code="INVALID_DECIMAL_VALUE",
            message=f"Field '{field_name}' must be a valid decimal number.",
        ) from exc


def quantize_ledger(value: DecimalInput, *, field_name: str = "amount") -> Decimal:
    return to_decimal(value, field_name=field_name).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)


def quantize_display(value: DecimalInput, *, field_name: str = "amount") -> Decimal:
    return to_decimal(value, field_name=field_name).quantize(DISPLAY_QUANT, rounding=ROUNDING_MODE)


def quantize_pct(value: DecimalInput, *, field_name: str = "percentage") -> Decimal:
    return to_decimal(value, field_name=field_name).quantize(PCT_QUANT, rounding=ROUNDING_MODE)


def validate_currency(currency: str) -> str:
    normalized = currency.strip().upper()
    if normalized not in SUPPORTED_CURRENCIES:
        raise ApiException(
            status_code=422,
            code="UNSUPPORTED_CURRENCY",
            message=(
                f"Currency '{currency}' is not supported. Allowed currencies: "
                f"{sorted(SUPPORTED_CURRENCIES)}."
            ),
        )
    return normalized


def compute_price_variance(
    *,
    contracted_unit_price: Decimal,
    invoiced_unit_price: Decimal,
    quantity: Decimal,
) -> tuple[Decimal, Decimal, Decimal]:
    """Deterministic Decimal computation of (unit_delta, variance_pct, positive_impact)."""
    unit_delta = quantize_display(invoiced_unit_price - contracted_unit_price)
    if contracted_unit_price > Decimal("0"):
        variance_pct = quantize_pct((unit_delta / contracted_unit_price) * Decimal("100"))
    else:
        variance_pct = Decimal("0.00")
    positive_delta = unit_delta if unit_delta > Decimal("0") else Decimal("0.00")
    impact = quantize_display(positive_delta * quantity)
    return unit_delta, variance_pct, impact
