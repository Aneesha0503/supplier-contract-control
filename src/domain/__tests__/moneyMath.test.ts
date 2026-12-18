import { describe, it, expect } from 'vitest'
import {
  computePctVariance,
  fromCents,
  multiplyQtyUnitPriceToCents,
  multiplyQtyUnitPriceToDollars,
  roundHalfUpInt,
  toCents,
} from '@/domain/moneyMath'

describe('moneyMath — cent-safe ROUND_HALF_UP arithmetic', () => {
  it('rounds half ties away from zero (matching Python Decimal ROUND_HALF_UP)', () => {
    expect(roundHalfUpInt(0.5)).toBe(1)
    expect(roundHalfUpInt(1.5)).toBe(2)
    expect(roundHalfUpInt(2.5)).toBe(3)
    expect(roundHalfUpInt(2.4999)).toBe(2)
    expect(roundHalfUpInt(-0.5)).toBe(-1)
    expect(roundHalfUpInt(-2.5)).toBe(-3)
    expect(roundHalfUpInt(0)).toBe(0)
  })

  it('guards against non-finite inputs', () => {
    expect(roundHalfUpInt(Number.NaN)).toBe(0)
    expect(roundHalfUpInt(Number.POSITIVE_INFINITY)).toBe(0)
    expect(toCents(Number.NaN)).toBe(0)
  })

  it('eliminates IEEE-754 floating-point drift on decimal currency amounts', () => {
    expect(toCents(0.1) + toCents(0.2)).toBe(30)
    expect(fromCents(toCents(0.1) + toCents(0.2))).toBe(0.3)
    expect(toCents(19.99)).toBe(1999)
    expect(toCents(271.67)).toBe(27167)
  })

  it('computes exact cent and rounded-dollar products for fractional unit prices', () => {
    // 180 units * $271.67 = $48,900.60 -> 4,890,060 cents -> $48,901 ROUND_HALF_UP
    expect(multiplyQtyUnitPriceToCents(180, 271.67)).toBe(4890060)
    expect(multiplyQtyUnitPriceToDollars(180, 271.67)).toBe(48901)

    // Exact integer price: 560 * $412 = $230,720
    expect(multiplyQtyUnitPriceToCents(560, 412)).toBe(23072000)
    expect(multiplyQtyUnitPriceToDollars(560, 412)).toBe(230720)

    // Half-dollar tie: 1 * $10.50 -> $11 ROUND_HALF_UP
    expect(multiplyQtyUnitPriceToDollars(1, 10.5)).toBe(11)
  })

  it('computes variance percentages cleanly and guards against zero denominator', () => {
    expect(computePctVariance(0, 0)).toBe(0)
    expect(computePctVariance(0, 100)).toBe(0)
    // ($450 - $412) / $412 = +9.2233...% -> 9.22%
    expect(computePctVariance(412, 450)).toBe(9.22)
    // ($252,000 - $230,720) / $230,720 = +9.2233...% -> 9.22%
    expect(computePctVariance(230720, 252000)).toBe(9.22)
    // Negative variance: ($0 - $100) / $100 = -100%
    expect(computePctVariance(100, 0)).toBe(-100)
  })
})
