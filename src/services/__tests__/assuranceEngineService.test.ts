import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { goodsAssuranceApi } from '@/services/goodsAssuranceApi'
import { assuranceEngineService, formatRunExposure } from '@/services/assuranceEngineService'
import type { GoodsEvaluationHistoryItem } from '@/types/goodsAssurance'

function makeEval(
  overrides: Partial<Omit<GoodsEvaluationHistoryItem, 'calculatedExposure'>> & {
    calculatedExposure?: string | null
  }
): GoodsEvaluationHistoryItem {
  return {
    evaluationId: '11111111-1111-4111-8111-111111111111',
    runCode: 'ASR-PO-1',
    organizationId: '10000000-0000-4000-8000-000000000001',
    supplierId: '22222222-2222-4222-8222-222222222222',
    contractId: null,
    purchaseOrderId: '33333333-3333-4333-8333-333333333333',
    invoiceId: null,
    evaluationScope: 'PURCHASE_ORDER',
    ruleVersion: '2c3.v1',
    evidenceFingerprint: 'fp',
    overallOutcome: 'COMPLIANT',
    currency: 'USD',
    recommendedPayable: '1000.0000',
    recommendedHold: '0.0000',
    calculatedExposure: '0.0000',
    evidenceCompletenessPct: '100.00',
    summary: 'OK',
    initiatedBy: 'tester',
    executedAt: '2026-12-17T07:00:00Z',
    ...overrides,
  } as GoodsEvaluationHistoryItem
}

describe('Task 2D.3.7-R1 — assuranceEngineService exposure preservation & formatting', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('distinguishes actual zero, positive, and unavailable/null exposure and preserves DecimalStrings', async () => {
    vi.spyOn(goodsAssuranceApi, 'listEvaluations').mockResolvedValueOnce({
      data: [
        makeEval({ evaluationId: 'e-zero', runCode: 'R-ZERO', calculatedExposure: '0.0000' }),
        makeEval({ evaluationId: 'e-pos', runCode: 'R-POS', calculatedExposure: '123456.7890' }),
        makeEval({ evaluationId: 'e-null', runCode: 'R-NULL', calculatedExposure: null }),
        makeEval({ evaluationId: 'e-empty', runCode: 'R-EMPTY', calculatedExposure: '   ' }),
        makeEval({
          evaluationId: 'e-prec',
          runCode: 'R-PREC',
          currency: 'EUR',
          calculatedExposure: '9999999999999999.1234',
        }),
      ],
      meta: { requestId: 'r', timestamp: '2026-12-17T07:00:00Z', source: 'fastapi' },
    })

    const { data } = await assuranceEngineService.listRuns()
    const [zeroRun, posRun, nullRun, emptyRun, precRun] = data.runs

    // Actual zero exposure
    expect(zeroRun.calculatedExposure).toBe('0.0000')
    expect(zeroRun.calculatedExposureUsd).toBeNull()
    expect(formatRunExposure(zeroRun)).toEqual({ text: '0.0000 USD', isPositive: false })

    // Positive exposure
    expect(posRun.calculatedExposure).toBe('123456.7890')
    expect(posRun.calculatedExposureUsd).toBeNull()
    expect(formatRunExposure(posRun)).toEqual({ text: '123,456.7890 USD', isPositive: true })

    // Unavailable / null / blank exposure -> never $0.00
    expect(nullRun.calculatedExposure).toBeNull()
    expect(nullRun.calculatedExposureUsd).toBeNull()
    expect(formatRunExposure(nullRun)).toEqual({ text: '—', isPositive: false })

    expect(emptyRun.calculatedExposure).toBeNull()
    expect(formatRunExposure(emptyRun)).toEqual({ text: '—', isPositive: false })

    // High-precision DecimalString preserved beyond IEEE-754 safe integer range + EUR
    expect(precRun.calculatedExposure).toBe('9999999999999999.1234')
    expect(formatRunExposure(precRun)).toEqual({
      text: '9,999,999,999,999,999.1234 EUR',
      isPositive: true,
    })
  })

  it('handles legacy numeric zero, missing fields, negative decimal strings, and default currency', () => {
    expect(formatRunExposure({ calculatedExposureUsd: 0 })).toEqual({
      text: '0 USD',
      isPositive: false,
    })
    expect(formatRunExposure({ calculatedExposureUsd: null })).toEqual({
      text: '—',
      isPositive: false,
    })
    expect(
      formatRunExposure({ calculatedExposure: '-500.0000', calculatedExposureUsd: null, currency: 'GBP' })
    ).toEqual({
      text: '-500.0000 GBP',
      isPositive: false,
    })
  })

  it('uses zero Number() or parseFloat() calls and removes UI/mock null-to-zero exposure usage', () => {
    const srcRoot = resolve(process.cwd(), 'src')
    const svc = readFileSync(join(srcRoot, 'services/assuranceEngineService.ts'), 'utf-8')
    expect(svc).not.toContain('Number(')
    expect(svc).not.toContain('parseFloat(')

    const mockRepo = readFileSync(join(srcRoot, 'mocks/mockRepository.ts'), 'utf-8')
    expect(mockRepo).not.toContain('calculatedExposureUsd ?? 0')

    const walk = (dir: string): string[] => {
      const out: string[] = []
      for (const entry of readdirSync(dir)) {
        if (entry === '__tests__') continue
        const full = join(dir, entry)
        if (statSync(full).isDirectory()) out.push(...walk(full))
        else if (full.endsWith('.ts') || full.endsWith('.tsx')) out.push(full)
      }
      return out
    }
    for (const file of [...walk(join(srcRoot, 'features')), ...walk(join(srcRoot, 'components'))]) {
      expect(readFileSync(file, 'utf-8'), `${file} must not reference calculatedExposureUsd`).not.toContain(
        'calculatedExposureUsd'
      )
    }
  })
})
