"""Services-Specific Deterministic Decimal & UOM Helper Primitives (Task 2D.2b).

Reuses `app.core.money` and `app.modules.assurance.financial_calculator` directly.
Uses exact supported UOM conversions only (imported from `app.modules.integrations.normalizer`).
NEVER introduces approximate conversions (e.g., never guesses DAY -> 8 HR or MON -> 30 DAY).
NEVER uses Python `float` for financial or quantity calculations.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from app.core.money import LEDGER_QUANT, ROUNDING_MODE, quantize_ledger, to_decimal
from app.modules.assurance.financial_calculator import (
    ROUNDING_MODE_NAME,
    TraceCollector,
    clamp_nonnegative,
    compute_percentage_variance,
    compute_variance_amount,
    dec_qty,
    multiply_qty_price,
    sum_decimals,
)
from app.modules.assurance.models import ZERO
from app.modules.integrations.normalizer import EXACT_UOM_CONVERSIONS, UOM_SYNONYM_MAP

__all__ = [
    "ROUNDING_MODE_NAME",
    "TraceCollector",
    "clamp_nonnegative",
    "compute_percentage_variance",
    "compute_variance_amount",
    "dec_qty",
    "multiply_qty_price",
    "sum_decimals",
    "normalize_uom",
    "exact_uom_factor",
    "convert_unit_rate_exact",
    "parse_iso_datetime",
    "safe_decimal",
    "billing_model_compatible",
    "compute_tiered_unit_rate",
    "periods_overlap",
    "period_within",
]

FACTOR_QUANT = Decimal("0.000001")
ONE = Decimal("1.000000")

# Compatible mapping between ServiceRateCard.pricing_model and ServiceWorkOrder/PO billing_model
PRICING_TO_BILLING_COMPAT: dict[str, frozenset[str]] = {
    "FIXED_PRICE": frozenset({"FIXED_FEE", "FIXED_PRICE", "RECURRING_AMC"}),
    "HOURLY": frozenset({"TIME_AND_MATERIALS", "HOURLY", "UNIT_RATE"}),
    "DAILY": frozenset({"TIME_AND_MATERIALS", "DAILY", "UNIT_RATE"}),
    "PER_VISIT": frozenset({"UNIT_RATE", "PER_VISIT", "FIXED_FEE", "TIME_AND_MATERIALS"}),
    "PER_UNIT": frozenset({"UNIT_RATE", "PER_UNIT"}),
    "MILESTONE": frozenset({"MILESTONE", "FIXED_FEE"}),
    "RECURRING_RETAINER": frozenset({"RECURRING_AMC", "RECURRING_RETAINER", "FIXED_FEE"}),
}

NON_QUANTITY_BILLING_MODELS: frozenset[str] = frozenset({"FIXED_FEE", "MILESTONE", "RECURRING_AMC"})


def normalize_uom(raw: Optional[str]) -> str:
    if not raw:
        return ""
    cleaned = raw.strip().upper()
    return UOM_SYNONYM_MAP.get(cleaned, cleaned)


def exact_uom_factor(from_uom: str, to_uom: str) -> Optional[Decimal]:
    """Return exact multiplication factor such that `qty_in_from * factor == qty_in_to`.

    Returns `None` when no exact mathematical conversion exists (never guesses DAY<->HR).
    """
    src = normalize_uom(from_uom)
    dst = normalize_uom(to_uom)
    if not src or not dst:
        return None
    if src == dst:
        return ONE
    direct = EXACT_UOM_CONVERSIONS.get((src, dst))
    if direct is not None:
        return direct.quantize(FACTOR_QUANT, rounding=ROUNDING_MODE)
    return None


def convert_unit_rate_exact(
    rate_per_card_uom: Decimal, card_uom: str, target_uom: str
) -> Optional[tuple[Decimal, Decimal]]:
    """Convert a rate expressed per `card_uom` into a rate per `target_uom` using exact factors.

    Returns `(converted_rate, factor_used)` or `None` if incompatible.
    Example: card is $120/HR, target is MIN -> 1 HR = 60 MIN -> $2.0000/MIN (exact if divisible).
    """
    src = normalize_uom(card_uom)
    dst = normalize_uom(target_uom)
    if not src or not dst:
        return None
    if src == dst:
        return quantize_ledger(rate_per_card_uom), ONE
    # If 1 src = k dst (e.g. 1 HR = 60 MIN), then rate per dst = rate_per_src / k
    fwd = EXACT_UOM_CONVERSIONS.get((src, dst))
    if fwd is not None and fwd > Decimal("0"):
        return (rate_per_card_uom / fwd).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE), fwd
    # If 1 dst = k src (e.g. 1 HR = 60 MIN, card is MIN, target is HR), rate per dst = rate_per_src * k
    rev = EXACT_UOM_CONVERSIONS.get((dst, src))
    if rev is not None and rev > Decimal("0"):
        return (rate_per_card_uom * rev).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE), rev
    return None


def billing_model_compatible(pricing_model: str, billing_model: Optional[str]) -> bool:
    if not billing_model:
        return True
    pm = pricing_model.strip().upper()
    bm = billing_model.strip().upper()
    if pm == bm:
        return True
    allowed = PRICING_TO_BILLING_COMPAT.get(pm)
    return bm in allowed if allowed is not None else False


def safe_decimal(val: Any, default: Optional[Decimal] = None, field_name: str = "value") -> Optional[Decimal]:
    if val is None or val == "":
        return default
    try:
        return to_decimal(val, field_name=field_name)
    except Exception:
        return default


def parse_iso_datetime(val: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime, or return None."""
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    if not isinstance(val, str) or not val.strip():
        return None
    raw = val.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def compute_tiered_unit_rate(
    tiers: list[dict[str, Any]],
    quantity: Decimal,
) -> Optional[tuple[Decimal, dict[str, Any]]]:
    """Select the deterministic tier rate for a given quantity from `rate_card.raw_metadata['tiers']`.

    Tier format: `{"minQty": "0", "maxQty": "100", "rate": "165.00"}` (`maxQty` optional / null = unbounded).
    """
    if not tiers or quantity < Decimal("0"):
        return None
    for tier in tiers:
        if not isinstance(tier, dict):
            continue
        min_q = safe_decimal(tier.get("minQty", tier.get("min_qty", 0)), ZERO)
        max_raw = tier.get("maxQty", tier.get("max_qty"))
        max_q = safe_decimal(max_raw, None) if max_raw is not None else None
        rate_val = safe_decimal(tier.get("rate", tier.get("unitRate")), None)
        if min_q is None or rate_val is None:
            continue
        if quantity >= min_q and (max_q is None or quantity <= max_q):
            return quantize_ledger(rate_val), tier
    return None


def periods_overlap(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    return a_start <= b_end and b_start <= a_end


def period_within(inner_start: date, inner_end: date, outer_start: date, outer_end: date) -> bool:
    return inner_start >= outer_start and inner_end <= outer_end
