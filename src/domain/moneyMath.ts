/**
 * Cent-Safe Deterministic Financial Arithmetic Module (Frontend Mirror of backend/app/core/money.py).
 *
 * - Avoids IEEE-754 floating-point drift by scaling monetary amounts to integer cents
 *   (or 4-decimal micro-units for unit prices) and rounding strictly with ROUND_HALF_UP.
 * - Authoritative financial persistence still belongs to FastAPI + PostgreSQL NUMERIC(18,4)
 *   in Live Mode; this module ensures deterministic parity in client-side evaluations and tests.
 */

export type SupportedCurrency = 'USD' | 'EUR' | 'GBP'

/**
 * Standard ROUND_HALF_UP rounding to an integer (away from zero on exact .5 ties).
 */
export function roundHalfUpInt(value: number): number {
  if (!Number.isFinite(value) || value === 0) return 0
  return value > 0 ? Math.floor(value + 0.5 + 1e-12) : Math.ceil(value - 0.5 - 1e-12)
}

/**
 * Converts a dollar/major-unit amount to exact integer cents using ROUND_HALF_UP.
 */
export function toCents(amount: number): number {
  if (!Number.isFinite(amount)) return 0
  return roundHalfUpInt(amount * 100)
}

/**
 * Converts integer cents back to a 2-decimal number for display/DTO serialization.
 */
export function fromCents(cents: number): number {
  return Number((cents / 100).toFixed(2))
}

/**
 * Multiplies a quantity by a unit price (up to 4 decimal places) and returns exact integer cents
 * using ROUND_HALF_UP.
 */
export function multiplyQtyUnitPriceToCents(qty: number, unitPrice: number): number {
  if (!Number.isFinite(qty) || !Number.isFinite(unitPrice) || qty === 0 || unitPrice === 0) {
    return 0
  }
  const scaledUnitPrice = roundHalfUpInt(unitPrice * 10000) // 4 decimal precision (matches NUMERIC(18,4))
  const scaledQty = roundHalfUpInt(qty * 10000)
  // Product is scaled by 10^8; we want cents (scaled by 10^2), so divide by 10^6 with ROUND_HALF_UP
  return roundHalfUpInt((scaledQty * scaledUnitPrice) / 1_000_000)
}

/**
 * Multiplies quantity × unit price and returns exact rounded whole USD (ROUND_HALF_UP),
 * matching the current UI DTO whole-dollar display convention without float drift.
 */
export function multiplyQtyUnitPriceToDollars(qty: number, unitPrice: number): number {
  const cents = multiplyQtyUnitPriceToCents(qty, unitPrice)
  return roundHalfUpInt(cents / 100)
}

/**
 * Computes exact percentage variance ((actual - expected) / expected * 100) rounded to 2 decimals.
 */
export function computePctVariance(expected: number, actual: number): number {
  if (!Number.isFinite(expected) || expected <= 0) return 0
  const expectedCents = toCents(expected)
  const actualCents = toCents(actual)
  if (expectedCents === 0) return 0
  return Number((((actualCents - expectedCents) / expectedCents) * 100).toFixed(2))
}
