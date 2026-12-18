import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { hasPermission } from '@/domain/permissions'
import { goodsAssuranceApi } from '@/services/goodsAssuranceApi'
import type { GoodsEvaluationHistoryItem, GoodsEvaluationResponse } from '@/types/goodsAssurance'
import {
  dispatchGoodsEvaluation,
  extractKnownGoodsRecordIds,
  formatDecimalAmount,
  formatDecimalPercent,
  formatDecimalPlain,
  isValidUuid,
  nextRecommendedAction,
  scopeLabel,
} from '@/features/goods-assurance/utils/goodsDisplay'

const PO_ID = '11111111-1111-4111-8111-111111111111'
const INV_ID = '22222222-2222-4222-8222-222222222222'

describe('goodsDisplay helpers & Goods Assurance UI invariants', () => {
  beforeEach(() => {
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  it('formats DecimalStrings verbatim without floating-point rounding', () => {
    expect(formatDecimalAmount('123456789012345.6789', 'USD')).toBe('123,456,789,012,345.6789 USD')
    expect(formatDecimalAmount('-41200.0000', 'EUR')).toBe('-41,200.0000 EUR')
    expect(formatDecimalAmount(null, 'USD')).toBe('Unavailable')
    expect(formatDecimalPlain('1000.0000', 'EA')).toBe('1,000.0000 EA')
    expect(formatDecimalPercent('85.50')).toBe('85.50%')
    expect(formatDecimalPercent(undefined)).toBe('Unavailable')
  })

  it('validates UUIDs and rejects invalid IDs before issuing HTTP requests', async () => {
    expect(isValidUuid(PO_ID)).toBe(true)
    expect(isValidUuid('not-a-uuid')).toBe(false)
    const spy = vi.spyOn(goodsAssuranceApi, 'evaluatePurchaseOrder')
    await expect(dispatchGoodsEvaluation('PURCHASE_ORDER', 'not-a-uuid')).rejects.toThrow(
      /valid UUID/i
    )
    expect(spy).not.toHaveBeenCalled()
  })

  it('dispatches PO, Invoice, and PO_INVOICES evaluations and extracts unique history IDs', async () => {
    const stubEval = {
      evaluationId: '33333333-3333-4333-8333-333333333333',
      runCode: 'ASR-PO-1',
      overallOutcome: 'COMPLIANT',
    } as GoodsEvaluationResponse
    const meta = { requestId: 'r', timestamp: '2026-12-17T06:00:00Z', source: 'fastapi' as const }

    vi.spyOn(goodsAssuranceApi, 'evaluatePurchaseOrder').mockResolvedValue({ data: stubEval, meta })
    vi.spyOn(goodsAssuranceApi, 'evaluateInvoice').mockResolvedValue({ data: stubEval, meta })
    vi.spyOn(goodsAssuranceApi, 'evaluatePoInvoices').mockResolvedValue({
      data: { purchaseOrderEvaluation: stubEval, invoiceEvaluations: [], evaluatedInvoiceCount: 2 },
      meta,
    })

    expect((await dispatchGoodsEvaluation('PURCHASE_ORDER', PO_ID)).primaryEvaluation.runCode).toBe('ASR-PO-1')
    expect((await dispatchGoodsEvaluation('INVOICE', INV_ID)).primaryEvaluation.runCode).toBe('ASR-PO-1')
    const compound = await dispatchGoodsEvaluation('PO_INVOICES', PO_ID)
    expect(compound.evaluatedInvoiceCount).toBe(2)

    const items: GoodsEvaluationHistoryItem[] = [
      { evaluationId: 'e1', runCode: 'R1', purchaseOrderId: PO_ID, invoiceId: null } as GoodsEvaluationHistoryItem,
      { evaluationId: 'e2', runCode: 'R2', purchaseOrderId: PO_ID, invoiceId: INV_ID } as GoodsEvaluationHistoryItem,
    ]
    expect(extractKnownGoodsRecordIds(items, 'PURCHASE_ORDER')).toHaveLength(1)
    expect(extractKnownGoodsRecordIds(items, 'INVOICE')).toHaveLength(1)
    expect(scopeLabel('PO_INVOICES')).toBe('PO + All Invoices')
  })

  it('enforces backend RBAC permission alignment and honest next-step guidance', () => {
    expect(hasPermission('VP_PROCUREMENT', 'investigation:run_on_demand')).toBe(true)
    expect(hasPermission('ORG_ADMIN', 'investigation:run_on_demand')).toBe(false)

    const pendingEval = {
      overallOutcome: 'INSUFFICIENT_EVIDENCE',
      exposure: { totalRecommendedHold: '123600.0000', qualityPendingHold: '123600.0000', potentialRecoveryAmount: '0.0000' },
    } as GoodsEvaluationResponse
    expect(nextRecommendedAction(pendingEval)).toMatch(/QMS inspection/i)

    const compliantEval = { overallOutcome: 'COMPLIANT', exposure: null } as GoodsEvaluationResponse
    expect(nextRecommendedAction(compliantEval)).toMatch(/No discrepancies/i)
  })

  it('contains zero legacy API calls, mock imports, parseFloat/Number() conversions, or localStorage', () => {
    const root = resolve(process.cwd(), 'src/features/goods-assurance')
    const files = [
      'GoodsAssurancePage.tsx',
      'components/GoodsReconciliationWorkspace.tsx',
      'components/RunGoodsEvaluationDialog.tsx',
      'utils/goodsDisplay.ts',
    ]
    const forbidden = [
      'assuranceService',
      'reconciliationService',
      'mockRepository',
      'assuranceMetrics',
      'emptyOnNotFound',
      'localStorage',
      'parseFloat(',
      'Number(',
    ]
    for (const file of files) {
      const content = readFileSync(resolve(root, file), 'utf-8')
      for (const token of forbidden) {
        expect(content, `${file} must not contain "${token}"`).not.toContain(token)
      }
    }
  })
})
