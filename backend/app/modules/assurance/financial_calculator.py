"""Authoritative Python Decimal Financial Calculation Primitives & Trace Collector (Task 2C.3).

Rules:
- Strictly Python `Decimal` (reuses `app.core.money.LEDGER_QUANT`, `PCT_QUANT`, `ROUNDING_MODE`).
- NEVER uses Python `float` for financial math.
- Preserves full exact Decimal precision through intermediate operations and rounds only at the
  prescribed `NUMERIC(18, 4)` ledger boundary (`ROUND_HALF_UP`).
- Emits reproducible `CalculationTraceEntry` records with inputs, source refs, formula ID,
  rule version, precision, rounding mode, output, currency, timestamp, and evaluation ID.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Optional

from app.core.money import LEDGER_QUANT, PCT_QUANT, ROUNDING_MODE, quantize_ledger, quantize_pct
from app.modules.assurance.models import (
    RULE_ENGINE_VERSION,
    ZERO,
    CalculationTraceEntry,
    EvidenceRef,
)

QTY_QUANT = Decimal("0.0001")
ROUNDING_MODE_NAME = "ROUND_HALF_UP"


def dec_zero() -> Decimal:
    return ZERO


def dec_qty(value: Decimal) -> Decimal:
    return value.quantize(QTY_QUANT, rounding=ROUNDING_MODE)


def multiply_qty_price(quantity: Decimal, unit_price: Decimal) -> Decimal:
    """Exact Decimal multiplication quantized once at the NUMERIC(18,4) ledger boundary."""
    return (quantity * unit_price).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)


def sum_decimals(values: Iterable[Decimal]) -> Decimal:
    """Exact Decimal sum quantized once at the ledger boundary."""
    total = Decimal("0")
    for v in values:
        total += v
    return total.quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)


def compute_variance_amount(actual: Decimal, expected: Decimal) -> Decimal:
    """Signed variance (actual - expected) quantized to NUMERIC(18,4)."""
    return (actual - expected).quantize(LEDGER_QUANT, rounding=ROUNDING_MODE)


def compute_percentage_variance(actual: Decimal, expected: Decimal) -> Decimal:
    """Exact percentage variance ((actual - expected) / expected * 100) rounded at output only."""
    if expected <= Decimal("0"):
        return Decimal("0.00")
    raw_pct = ((actual - expected) / expected) * Decimal("100")
    return quantize_pct(raw_pct)


def clamp_nonnegative(value: Decimal) -> Decimal:
    return value if value > Decimal("0") else ZERO


class TraceCollector:
    """Records deterministic calculation steps for full auditability and AI explainability."""

    def __init__(
        self,
        *,
        evaluation_id: str,
        default_currency: str,
        rule_version: str = RULE_ENGINE_VERSION,
    ) -> None:
        self.evaluation_id = evaluation_id
        self.default_currency = default_currency
        self.rule_version = rule_version
        self._entries: list[CalculationTraceEntry] = []

    @property
    def entries(self) -> list[CalculationTraceEntry]:
        return self._entries

    def record(
        self,
        *,
        formula_id: str,
        inputs: dict[str, Any],
        output_amount: Decimal,
        source_refs: Optional[list[EvidenceRef]] = None,
        currency: Optional[str] = None,
        precision: str = "NUMERIC(18,4)",
    ) -> Decimal:
        quantized = quantize_ledger(output_amount)
        step_id = f"CALC-{len(self._entries) + 1:04d}"
        self._entries.append(
            CalculationTraceEntry(
                step_id=step_id,
                formula_id=formula_id,
                rule_version=self.rule_version,
                inputs={k: str(v) if isinstance(v, Decimal) else v for k, v in inputs.items()},
                source_refs=[r.to_dict() for r in (source_refs or [])],
                decimal_precision=precision,
                rounding_mode=ROUNDING_MODE_NAME,
                output_amount=quantized,
                currency=currency or self.default_currency,
                timestamp=datetime.now(timezone.utc).isoformat(),
                evaluation_id=self.evaluation_id,
            )
        )
        return quantized
