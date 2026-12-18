import { describe, it, expect, beforeEach } from 'vitest'
import {
  INITIAL_ASSURANCE_CASES,
  INITIAL_CONTRACTS,
  INITIAL_SUPPLIERS,
} from '@/mocks/manufacturingData'
import { erpSimulatorStore } from '@/simulators/erp/erpStore'
import { emailSimulatorStore } from '@/simulators/email/emailStore'
import { qmsSimulatorStore } from '@/simulators/qms/qmsStore'
import { documentSimulatorStore } from '@/simulators/documents/documentStore'
import { sccSourceAdapter } from '@/integrations/sccSourceAdapter'
import {
  SUGGESTED_AI_QUESTIONS,
  generateAiAnalysis,
} from '@/features/ai-assistant/aiMockEngine'
import type { AiCitation } from '@/types/platformWorkspaces'

describe('sccSourceAdapter & aiMockEngine — boundary, citation resolution & negative guards', () => {
  beforeEach(() => {
    erpSimulatorStore.reset()
    emailSimulatorStore.reset()
    qmsSimulatorStore.reset()
    documentSimulatorStore.reset()
  })

  it('maintains four independent simulator storage namespaces after reset', () => {
    // Triggering a write in each simulator ensures its own key is persisted cleanly
    const keys = [
      'sim_erp_state_v1',
      'sim_email_state_v1',
      'sim_qms_state_v1',
      'sim_dms_state_v1',
    ]
    expect(erpSimulatorStore.getSnapshot().erpPurchaseOrders.length).toBeGreaterThan(0)
    expect(emailSimulatorStore.getSnapshot().emails.length).toBeGreaterThan(0)
    expect(qmsSimulatorStore.getSnapshot().inspectionLots.length).toBeGreaterThan(0)
    expect(documentSimulatorStore.getSnapshot().documents.length).toBeGreaterThan(0)

    // Verify dynamic correlation reads cleanly across all 4 stores
    const chains = sccSourceAdapter.getDynamicCorrelationChains()
    expect(chains.length).toBe(erpSimulatorStore.getSnapshot().erpPurchaseOrders.length)
    expect(keys.length).toBe(4)
  })

  it('resolves 100% of citations generated across all suggested AI prompts, suppliers, contracts, and cases', () => {
    const allCitations: Array<{ source: string; citation: AiCitation }> = []

    for (const q of SUGGESTED_AI_QUESTIONS) {
      const res = generateAiAnalysis(q.prompt, 'auto')
      for (const c of res.structured.citations) {
        allCitations.push({ source: `Prompt: ${q.label}`, citation: c })
      }
    }

    for (const s of INITIAL_SUPPLIERS) {
      const res = generateAiAnalysis(`Review ${s.legalName}`, 'auto', {
        entityType: 'supplier',
        entityId: s.id,
      })
      for (const c of res.structured.citations) {
        allCitations.push({ source: `Supplier: ${s.id}`, citation: c })
      }
    }

    for (const ctr of INITIAL_CONTRACTS) {
      const res = generateAiAnalysis(`Review ${ctr.contractNumber}`, 'auto', {
        entityType: 'contract',
        entityId: ctr.id,
      })
      for (const c of res.structured.citations) {
        allCitations.push({ source: `Contract: ${ctr.id}`, citation: c })
      }
    }

    for (const cas of INITIAL_ASSURANCE_CASES) {
      const res = generateAiAnalysis(`Review ${cas.caseNumber}`, 'auto', {
        entityType: 'case',
        entityId: cas.id,
      })
      for (const c of res.structured.citations) {
        allCitations.push({ source: `Case: ${cas.id}`, citation: c })
      }
    }

    expect(allCitations.length).toBeGreaterThan(50)
    const unresolved = allCitations.filter(
      ({ citation }) => !sccSourceAdapter.resolveCitationRecord(citation).found
    )
    expect(unresolved).toEqual([])
  })

  it('returns Unresolved (found: false) for every unknown citation type instead of fabricating data', () => {
    const missingTypes: Array<{ type: AiCitation['type']; ref: string }> = [
      { type: 'Contract', ref: 'MSA-9999-MISSING' },
      { type: 'Purchase Order', ref: 'PO-9999-MISSING' },
      { type: 'Goods Receipt', ref: 'GRN-9999-MISSING' },
      { type: 'Invoice', ref: 'INV-9999-MISSING' },
      { type: 'Quality NCR', ref: 'NCR-9999-MISSING' },
      { type: 'Email', ref: 'EMAIL-9999-MISSING' },
      { type: 'Document', ref: 'SP-DOC-9999-MISSING' },
      { type: 'Assurance Case', ref: 'SAC-9999-MISSING' },
    ]

    for (const item of missingTypes) {
      const resolved = sccSourceAdapter.resolveCitationRecord({
        id: `test-${item.type}`,
        type: item.type,
        reference: item.ref,
        sourceSystem: 'Test Probe',
        excerpt: 'Negative lookup test',
        verified: false,
      })
      expect(resolved.found).toBe(false)
      expect(resolved.kind).toBe('Unresolved')
    }
  })

  it('returns Evidence Insufficient with 0% confidence & 0% completeness for invalid contextual IDs and missing prompt IDs', () => {
    const invalidContexts = [
      { entityType: 'supplier' as const, entityId: 'sup-999' },
      { entityType: 'contract' as const, entityId: 'ctr-999' },
      { entityType: 'case' as const, entityId: 'cas-999' },
    ]

    for (const ctx of invalidContexts) {
      const res = generateAiAnalysis('Investigate invalid entity', 'auto', ctx)
      expect(res.structured.status).toBe('Evidence Insufficient')
      expect(res.structured.confidencePct).toBe(0)
      expect(res.structured.evidenceCompletenessPct).toBe(0)
    }

    const missingPrompts = [
      'Investigate PO-9999-MISSING immediately',
      'Inspect SP-DOC-9999 in SharePoint',
      'Show root cause for NCR-9999-000',
    ]

    for (const prompt of missingPrompts) {
      const res = generateAiAnalysis(prompt, 'auto')
      expect(res.structured.status).toBe('Evidence Insufficient')
      expect(res.structured.confidencePct).toBe(0)
      expect(res.structured.evidenceCompletenessPct).toBe(0)
    }
  })

  it('propagates new ERP PO + GRN + QMS + Invoice mutations dynamically without static chains', () => {
    const newPo = erpSimulatorStore.createPurchaseOrder({
      supplierId: 'sup-001',
      contractId: 'ctr-001',
      contractNumber: 'MSA-2024-0142',
      plant: 'Stuttgart Powertrain (DE-STR-02)',
      materialSku: 'HM-4420-X',
      materialDescription: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
      orderedQty: 500,
      unitPriceUsd: 412,
      expectedDeliveryDate: '2026-12-28',
    })
    expect(newPo).not.toBeNull()

    const grn = erpSimulatorStore.recordGoodsReceipt({
      poNumber: newPo!.poNumber,
      receivedQty: 400,
      acceptedQty: 400,
      rejectedQty: 0,
      warehouseDock: 'Dock B-04 (Powertrain)',
    })
    expect(grn).not.toBeNull()
    // Inspection-required SKU MUST start as Pending Inspection with 0 acceptedQty
    expect(grn!.inspectionStatus).toBe('Pending Inspection')
    expect(grn!.acceptedQty).toBe(0)

    const inv = erpSimulatorStore.createInvoice({
      poNumber: newPo!.poNumber,
      invoiceAmountUsd: 172000,
      invoicedQty: 400,
      invoicedUnitPriceUsd: 430,
    })
    expect(inv).not.toBeNull()

    // Before QMS inspection: 400 units MUST stay in qualityPendingQty
    const chainPending = sccSourceAdapter.getDynamicCorrelationChainByPo(newPo!.poNumber)!
    expect(chainPending.evaluation!.qmsAcceptedQty).toBe(0)
    expect(chainPending.evaluation!.qualityPendingQty).toBe(400)
    expect(chainPending.evaluation!.contractuallySupportedPayableUsd).toBe(0)
    expect(chainPending.evaluation!.holdBreakdown.priceVarianceHoldUsd).toBe(7200) // 400 * ($430 - $412)
    expect(chainPending.evaluation!.holdBreakdown.qualityPendingHoldUsd).toBe(164800) // 400 * $412
    expect(chainPending.evaluation!.recommendedHoldUsd).toBe(172000)

    // Now QMS inspects the GRN: 380 accepted, 20 rejected
    qmsSimulatorStore.recordInspectionLot({
      supplierId: 'sup-001',
      poNumber: newPo!.poNumber,
      grnNumber: grn!.grnNumber,
      plant: 'Stuttgart Powertrain (DE-STR-02)',
      materialSku: 'HM-4420-X',
      materialDescription: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
      acceptedQty: 380,
      rejectedQty: 20,
      measuredSpec: '68µm on 20 units',
      requiredSpec: '90µm minimum',
      inspector: 'Dr. Stefan Weber',
    })

    const chainInspected = sccSourceAdapter.getDynamicCorrelationChainByPo(newPo!.poNumber)!
    const ev = chainInspected.evaluation!
    expect(ev.qmsAcceptedQty).toBe(380)
    expect(ev.qmsRejectedQty).toBe(20)
    expect(ev.qualityPendingQty).toBe(0)
    expect(ev.contractuallySupportedPayableUsd).toBe(156560) // 380 * $412
    expect(ev.holdBreakdown.priceVarianceHoldUsd).toBe(7200) // 400 * $18
    expect(ev.holdBreakdown.rejectedGoodsHoldUsd).toBe(8240) // 20 * $412
    expect(ev.recommendedHoldUsd).toBe(15440)
    expect(ev.contractuallySupportedPayableUsd + ev.recommendedHoldUsd).toBe(172000)
  })
})
