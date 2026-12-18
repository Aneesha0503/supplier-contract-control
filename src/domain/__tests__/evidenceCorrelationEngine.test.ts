import { describe, it, expect } from 'vitest'
import {
  computeDynamicCorrelationChains,
  type CorrelationEngineInputs,
} from '@/domain/evidenceCorrelationEngine'
import {
  INITIAL_ASSURANCE_CASES,
  INITIAL_CONTRACTS,
  INITIAL_EXCEPTIONS,
} from '@/mocks/manufacturingData'
import type {
  ErpGoodsReceipt,
  ErpInvoice,
  ErpPurchaseOrder,
  SimulatedEmail,
} from '@/types/platformWorkspaces'
import type { QmsCertificate, QmsInspectionLot, QmsNcrRecord } from '@/simulators/qms/qmsStore'
import type { DmsDocumentRecord } from '@/simulators/documents/documentStore'

/**
 * Helper: constructs an isolated, pure CorrelationEngineInputs snapshot
 * anchored on real manufacturing contract `ctr-001` (MSA-2024-0118, RheinMetall Precision GmbH).
 */
function buildScenarioInputs(overrides: {
  po?: Partial<ErpPurchaseOrder>
  grns?: ErpGoodsReceipt[]
  qmsLots?: QmsInspectionLot[]
  qmsNcrs?: QmsNcrRecord[]
  qmsCertificates?: QmsCertificate[]
  invoices?: ErpInvoice[]
  emails?: SimulatedEmail[]
  dmsDocuments?: DmsDocumentRecord[]
  includeContract?: boolean
}): CorrelationEngineInputs {
  const po: ErpPurchaseOrder = {
    id: 'erp-po-test-1',
    poNumber: 'PO-2026-45209',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    supplierCode: 'SUP-DE-1042',
    contractId: overrides.includeContract === false ? 'ctr-missing' : 'ctr-001',
    contractNumber: overrides.includeContract === false ? 'MSA-9999-MISSING' : 'MSA-2024-0142',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    materialSku: 'HM-4420-X',
    materialDescription: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
    orderedQty: 1000,
    unitPriceUsd: 412,
    totalAmountUsd: 412000,
    orderDate: '2026-12-10',
    expectedDeliveryDate: '2026-12-20',
    status: 'Partially Delivered',
    lineItems: [
      {
        lineNumber: 10,
        skuCode: 'HM-4420-X',
        materialDescription: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
        orderedQty: 1000,
        receivedQty: 900,
        uom: 'EA',
        unitPriceUsd: 412,
        lineTotalUsd: 412000,
      },
    ],
    ...overrides.po,
  }

  const defaultDmsDocs: DmsDocumentRecord[] =
    overrides.includeContract === false
      ? []
      : [
          {
            id: 'dms-doc-test-1',
            dmsDocId: 'SP-DOC-2026-TEST',
            fileName: 'MSA-2024-0142_Schedule.pdf',
            library: 'contracts',
            mimeType: 'PDF',
            sizeKb: 1420,
            version: 'v2.1',
            status: 'Published',
            supplierId: 'sup-001',
            supplierName: 'RheinMetall Precision Systems GmbH',
            contractId: 'ctr-001',
            contractNumber: 'MSA-2024-0142',
            relatedRef: po.poNumber,
            plant: 'Stuttgart Powertrain (DE-STR-02)',
            owner: 'Elena Rostova',
            updatedAt: '2026-12-10T09:00:00Z',
            sha256Preview: 'sha256:test1234',
            syncedToSccViaN8n: true,
            summary: 'Executed contract & rate schedule for HM-4420-X.',
          },
        ]

  const defaultCerts: QmsCertificate[] = (overrides.qmsLots ?? []).map((lot, i) => ({
    id: `cert-test-${i + 1}`,
    certificateNumber: lot.certificateRef,
    type: 'Mill Test Certificate (MTC)',
    supplierName: lot.supplierName,
    poNumber: lot.poNumber,
    grnNumber: lot.grnNumber,
    issuedDate: lot.inspectionDate,
    verifiedStatus: lot.rejectedQty > 0 ? 'Rejected' : 'Verified',
    labFacility: 'Stuttgart Metallurgy Lab',
  }))

  return {
    contracts: overrides.includeContract === false ? [] : INITIAL_CONTRACTS,
    exceptions: INITIAL_EXCEPTIONS,
    assuranceCases: INITIAL_ASSURANCE_CASES,
    erpPurchaseOrders: [po],
    erpGoodsReceipts: overrides.grns ?? [],
    erpQualityRecords: [],
    erpInvoices: overrides.invoices ?? [],
    qmsInspectionLots: overrides.qmsLots ?? [],
    qmsNcrs: overrides.qmsNcrs ?? [],
    qmsCertificates: overrides.qmsCertificates ?? defaultCerts,
    dmsDocuments: overrides.dmsDocuments ?? defaultDmsDocs,
    emails: overrides.emails ?? [],
    events: [],
  }
}

function makeGrn(params: {
  id: string
  grnNumber: string
  poNumber?: string
  receivedQty: number
  inspectionStatus?: ErpGoodsReceipt['inspectionStatus']
}): ErpGoodsReceipt {
  return {
    id: params.id,
    grnNumber: params.grnNumber,
    poNumber: params.poNumber ?? 'PO-2026-45209',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision GmbH',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    materialSku: 'HM-4420-X',
    receivedQty: params.receivedQty,
    acceptedQty: 0,
    rejectedQty: 0,
    receiptDate: '2026-12-12',
    inspectionStatus: params.inspectionStatus ?? 'Pending Inspection',
    warehouseDock: 'Dock B-04 (Powertrain)',
  }
}

function makeQmsLot(params: {
  id: string
  lotNumber: string
  grnNumber: string
  poNumber?: string
  acceptedQty: number
  rejectedQty: number
  inspectionDate?: string
}): QmsInspectionLot {
  return {
    id: params.id,
    lotNumber: params.lotNumber,
    grnNumber: params.grnNumber,
    poNumber: params.poNumber ?? 'PO-2026-45209',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    materialSku: 'HM-4420-X',
    materialDescription: 'Precision CNC Alloy Turbine Housing (Ti-6Al-4V)',
    inspectedQty: params.acceptedQty + params.rejectedQty,
    acceptedQty: params.acceptedQty,
    rejectedQty: params.rejectedQty,
    measuredSpec: params.rejectedQty > 0 ? '64µm thermal coating' : '94µm thermal coating',
    requiredSpec: '90µm minimum (Annex D)',
    inspector: 'Dr. Stefan Weber',
    inspectionDate: params.inspectionDate ?? '2026-12-13',
    disposition: params.rejectedQty > 0 ? 'Inspection Failed' : 'Passed',
    certificateRef: `CERT-${params.lotNumber}`,
  }
}

function makeInvoice(params: {
  id: string
  invoiceNumber: string
  poNumber?: string
  grnNumber?: string
  invoiceAmountUsd: number
  contractedAmountUsd?: number
  invoicedQty?: number
  invoicedUnitPriceUsd?: number
  currency?: ErpInvoice['currency']
  invoiceDate?: string
}): ErpInvoice {
  const contracted = params.contractedAmountUsd ?? 412000
  return {
    id: params.id,
    invoiceNumber: params.invoiceNumber,
    poNumber: params.poNumber ?? 'PO-2026-45209',
    grnNumber: params.grnNumber ?? 'GRN-SIM-89001',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision GmbH',
    contractNumber: 'MSA-2024-0142',
    invoiceDate: params.invoiceDate ?? '2026-12-14',
    dueDate: '2027-01-13',
    currency: params.currency ?? 'USD',
    invoicedQty: params.invoicedQty,
    invoicedUnitPriceUsd: params.invoicedUnitPriceUsd,
    contractedAmountUsd: contracted,
    invoiceAmountUsd: params.invoiceAmountUsd,
    taxUsd: Math.round(params.invoiceAmountUsd * 0.08),
    totalWithTaxUsd: Math.round(params.invoiceAmountUsd * 1.08),
    varianceUsd: Math.max(0, params.invoiceAmountUsd - contracted),
    invoiceStatus: params.invoiceAmountUsd > contracted ? 'Price Variance' : 'Matched',
    paymentStatus: params.invoiceAmountUsd > contracted ? 'Payment Held' : 'Payment Scheduled',
  }
}

describe('evidenceCorrelationEngine — Phase 3.1 & Task 1 deterministic invariants', () => {
  it('Variation A: keeps uninspected GRN #2 in qualityPendingQty (never counts delivered as accepted)', () => {
    const inputs = buildScenarioInputs({
      grns: [
        makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 600 }),
        makeGrn({ id: 'g2', grnNumber: 'GRN-SIM-89002', receivedQty: 300 }),
      ],
      qmsLots: [
        makeQmsLot({
          id: 'l1',
          lotNumber: 'LOT-2026-5001',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 560,
          rejectedQty: 40,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv1',
          invoiceNumber: 'INV-RM-99001',
          invoiceAmountUsd: 450000,
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    // Disjoint quantity partition
    expect(ev.orderedQty).toBe(1000)
    expect(ev.deliveredQty).toBe(900)
    expect(ev.qmsAcceptedQty).toBe(560)
    expect(ev.qmsRejectedQty).toBe(40)
    expect(ev.qualityPendingQty).toBe(300)
    expect(ev.undeliveredQty).toBe(100)
    expect(ev.overDeliveredQty).toBe(0)
    expect(ev.qmsAcceptedQty + ev.qmsRejectedQty + ev.qualityPendingQty + ev.undeliveredQty).toBe(
      ev.orderedQty
    )

    // Disjoint value classification at $412/unit
    expect(ev.confirmedAcceptedValueUsd).toBe(230720)
    expect(ev.rejectedValueUsd).toBe(16480)
    expect(ev.qualityPendingValueUsd).toBe(123600)
    expect(ev.undeliveredValueUsd).toBe(41200)
    expect(
      ev.confirmedAcceptedValueUsd +
        ev.rejectedValueUsd +
        ev.qualityPendingValueUsd +
        ev.undeliveredValueUsd
    ).toBe(412000)

    // Zero double-counting hold waterfall: Payable + Hold === Invoiced ($450,000)
    expect(ev.contractuallySupportedPayableUsd).toBe(230720)
    expect(ev.recommendedHoldUsd).toBe(219280)
    expect(ev.holdBreakdown.priceVarianceHoldUsd).toBe(38000)
    expect(ev.holdBreakdown.qualityPendingHoldUsd).toBe(123600)
    expect(ev.holdBreakdown.rejectedGoodsHoldUsd).toBe(16480)
    expect(ev.holdBreakdown.undeliveredHoldUsd).toBe(41200)
    expect(ev.holdBreakdown.overDeliveredHoldUsd).toBe(0)
    expect(ev.holdBreakdown.contractConditionHoldUsd).toBe(0)
    expect(
      ev.holdBreakdown.priceVarianceHoldUsd +
        ev.holdBreakdown.qualityPendingHoldUsd +
        ev.holdBreakdown.rejectedGoodsHoldUsd +
        ev.holdBreakdown.undeliveredHoldUsd +
        ev.holdBreakdown.overDeliveredHoldUsd +
        ev.holdBreakdown.contractConditionHoldUsd
    ).toBe(ev.recommendedHoldUsd)
    expect(ev.contractuallySupportedPayableUsd + ev.recommendedHoldUsd).toBe(450000)

    // Completeness CANNOT be 100% while GRN #2 inspection is pending
    expect(chain.evidenceCompletenessPct).toBe(80)
    expect(chain.unresolvedRefs.some((u) => u.sourceDomain === 'QMS')).toBe(true)
    expect(ev.findingClassification).toBe('Potential Discrepancy')
  })

  it('Variation B: both GRNs inspected (560/40 + 290/10) yields 850 accepted, $350,200 payable, 100% completeness', () => {
    const inputs = buildScenarioInputs({
      grns: [
        makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 600 }),
        makeGrn({ id: 'g2', grnNumber: 'GRN-SIM-89002', receivedQty: 300 }),
      ],
      qmsLots: [
        makeQmsLot({
          id: 'l1',
          lotNumber: 'LOT-2026-5001',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 560,
          rejectedQty: 40,
        }),
        makeQmsLot({
          id: 'l2',
          lotNumber: 'LOT-2026-5002',
          grnNumber: 'GRN-SIM-89002',
          acceptedQty: 290,
          rejectedQty: 10,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv1',
          invoiceNumber: 'INV-RM-99001',
          invoiceAmountUsd: 450000,
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.qmsAcceptedQty).toBe(850)
    expect(ev.qmsRejectedQty).toBe(50)
    expect(ev.qualityPendingQty).toBe(0)
    expect(ev.undeliveredQty).toBe(100)
    expect(ev.contractuallySupportedPayableUsd).toBe(350200)
    expect(ev.recommendedHoldUsd).toBe(99800)
    expect(ev.holdBreakdown.priceVarianceHoldUsd).toBe(38000)
    expect(ev.holdBreakdown.qualityPendingHoldUsd).toBe(0)
    expect(ev.holdBreakdown.rejectedGoodsHoldUsd).toBe(20600)
    expect(ev.holdBreakdown.undeliveredHoldUsd).toBe(41200)
    expect(ev.contractuallySupportedPayableUsd + ev.recommendedHoldUsd).toBe(450000)
    expect(chain.evidenceCompletenessPct).toBe(100)
    expect(chain.unresolvedRefs.length).toBe(0)
    expect(ev.findingClassification).toBe('Potential Discrepancy')
  })

  it('Variation C: inspecting GRN #2 after initial finding transitions Payable $230,720 -> $346,080 and completeness 80% -> 100%', () => {
    const grns = [
      makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 600 }),
      makeGrn({ id: 'g2', grnNumber: 'GRN-SIM-89002', receivedQty: 300 }),
    ]
    const lot1 = makeQmsLot({
      id: 'l1',
      lotNumber: 'LOT-2026-5001',
      grnNumber: 'GRN-SIM-89001',
      acceptedQty: 560,
      rejectedQty: 40,
    })
    const inv = makeInvoice({
      id: 'inv1',
      invoiceNumber: 'INV-RM-99001',
      invoiceAmountUsd: 450000,
    })

    const [before] = computeDynamicCorrelationChains(
      buildScenarioInputs({ grns, qmsLots: [lot1], invoices: [inv] })
    )
    expect(before.evaluation!.contractuallySupportedPayableUsd).toBe(230720)
    expect(before.evidenceCompletenessPct).toBe(80)

    const lot2 = makeQmsLot({
      id: 'l2',
      lotNumber: 'LOT-2026-5002',
      grnNumber: 'GRN-SIM-89002',
      acceptedQty: 280,
      rejectedQty: 20,
      inspectionDate: '2026-12-15',
    })
    const [after] = computeDynamicCorrelationChains(
      buildScenarioInputs({ grns, qmsLots: [lot1, lot2], invoices: [inv] })
    )
    const ev = after.evaluation!
    expect(ev.qmsAcceptedQty).toBe(840)
    expect(ev.qmsRejectedQty).toBe(60)
    expect(ev.qualityPendingQty).toBe(0)
    expect(ev.contractuallySupportedPayableUsd).toBe(346080)
    expect(ev.recommendedHoldUsd).toBe(103920)
    expect(ev.holdBreakdown.priceVarianceHoldUsd).toBe(38000)
    expect(ev.holdBreakdown.rejectedGoodsHoldUsd).toBe(24720)
    expect(ev.holdBreakdown.undeliveredHoldUsd).toBe(41200)
    expect(ev.holdBreakdown.qualityPendingHoldUsd).toBe(0)
    expect(after.evidenceCompletenessPct).toBe(100)
  })

  it('Audit Risk F2: detects partial-quantity price overcharge even when total invoice < PO ceiling', () => {
    // Ordered 1,000 @ $412 ($412,000). GRN 1 = 600 (560 accepted, 40 rejected).
    // Supplier invoices ONLY the 560 accepted units, but at $450/unit = $252,000 (< $412,000 ceiling).
    // Expected: Price Variance Hold = 560 * ($450 - $412) = $21,280; Payable = $230,720; Rejected/Undelivered Hold = $0!
    const inputs = buildScenarioInputs({
      grns: [makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 600 })],
      qmsLots: [
        makeQmsLot({
          id: 'l1',
          lotNumber: 'LOT-2026-5010',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 560,
          rejectedQty: 40,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv-partial',
          invoiceNumber: 'INV-RM-PARTIAL-560',
          invoiceAmountUsd: 252000,
          invoicedQty: 560,
          invoicedUnitPriceUsd: 450,
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.totalInvoicedUsd).toBe(252000)
    expect(ev.contractuallySupportedPayableUsd).toBe(230720)
    expect(ev.recommendedHoldUsd).toBe(21280)
    expect(ev.priceVarianceUsd).toBe(21280)
    expect(ev.holdBreakdown.priceVarianceHoldUsd).toBe(21280)
    expect(ev.holdBreakdown.rejectedGoodsHoldUsd).toBe(0)
    expect(ev.holdBreakdown.qualityPendingHoldUsd).toBe(0)
    expect(ev.holdBreakdown.undeliveredHoldUsd).toBe(0)
    expect(ev.contractuallySupportedPayableUsd + ev.recommendedHoldUsd).toBe(252000)
    expect(ev.triggeredRules.some((r) => r.ruleCode === 'RULE-PRICE-VAR-04A')).toBe(true)
  })

  it('Audit Risk F3: caps payable at orderedQty on over-delivery and isolates overDeliveredHoldUsd', () => {
    // PO 1,000 @ $412 ($412,000). Supplier ships 1,050 units, all QMS-passed, invoices 1,050 @ $412 ($432,600).
    // Expected: overDeliveredQty = 50, overDeliveredValueUsd = $20,600, Payable capped at $412,000, Hold = $20,600.
    const inputs = buildScenarioInputs({
      grns: [makeGrn({ id: 'g-over', grnNumber: 'GRN-SIM-89050', receivedQty: 1050 })],
      qmsLots: [
        makeQmsLot({
          id: 'l-over',
          lotNumber: 'LOT-2026-5050',
          grnNumber: 'GRN-SIM-89050',
          acceptedQty: 1050,
          rejectedQty: 0,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv-over',
          invoiceNumber: 'INV-RM-OVER-1050',
          invoiceAmountUsd: 432600,
          invoicedQty: 1050,
          invoicedUnitPriceUsd: 412,
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.orderedQty).toBe(1000)
    expect(ev.deliveredQty).toBe(1050)
    expect(ev.qmsAcceptedQty).toBe(1050)
    expect(ev.overDeliveredQty).toBe(50)
    expect(ev.overDeliveredValueUsd).toBe(20600)
    expect(ev.undeliveredQty).toBe(0)
    // Universal quantity identity with over-delivery:
    expect(
      ev.qmsAcceptedQty +
        ev.qmsRejectedQty +
        ev.qualityPendingQty +
        ev.undeliveredQty -
        ev.overDeliveredQty
    ).toBe(ev.orderedQty)

    expect(ev.contractuallySupportedPayableUsd).toBe(412000)
    expect(ev.recommendedHoldUsd).toBe(20600)
    expect(ev.holdBreakdown.priceVarianceHoldUsd).toBe(0)
    expect(ev.holdBreakdown.overDeliveredHoldUsd).toBe(20600)
    expect(ev.contractuallySupportedPayableUsd + ev.recommendedHoldUsd).toBe(432600)
    expect(ev.triggeredRules.some((r) => r.ruleCode === 'RULE-QTY-OVERDELIV-02B')).toBe(true)
  })

  it('Audit Risk F7: post-CAPA QMS re-inspection lot chronologically supersedes earlier rejection on the same GRN', () => {
    const inputs = buildScenarioInputs({
      grns: [makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 600 })],
      qmsLots: [
        // Deliberately passed out-of-order (newer first, as prepended in qmsStore) to verify date sorting!
        makeQmsLot({
          id: 'l-retest',
          lotNumber: 'LOT-2026-5099',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 600,
          rejectedQty: 0,
          inspectionDate: '2026-12-16',
        }),
        makeQmsLot({
          id: 'l-initial',
          lotNumber: 'LOT-2026-5001',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 560,
          rejectedQty: 40,
          inspectionDate: '2026-12-13',
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv-600',
          invoiceNumber: 'INV-RM-600',
          invoiceAmountUsd: 247200,
          invoicedQty: 600,
          invoicedUnitPriceUsd: 412,
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.qmsAcceptedQty).toBe(600)
    expect(ev.qmsRejectedQty).toBe(0)
    expect(ev.confirmedAcceptedValueUsd).toBe(247200)
    expect(ev.contractuallySupportedPayableUsd).toBe(247200)
    expect(ev.recommendedHoldUsd).toBe(0)
  })

  it('detects duplicate invoices against the same PO and flags RULE-INV-DUPLICATE-04C', () => {
    const inputs = buildScenarioInputs({
      grns: [makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 1000 })],
      qmsLots: [
        makeQmsLot({
          id: 'l1',
          lotNumber: 'LOT-2026-5001',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 1000,
          rejectedQty: 0,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv-a',
          invoiceNumber: 'INV-RM-DUP-01',
          invoiceAmountUsd: 412000,
          invoicedQty: 1000,
          invoicedUnitPriceUsd: 412,
          invoiceDate: '2026-12-14',
        }),
        makeInvoice({
          id: 'inv-b',
          invoiceNumber: 'INV-RM-DUP-01',
          invoiceAmountUsd: 412000,
          invoicedQty: 1000,
          invoicedUnitPriceUsd: 412,
          invoiceDate: '2026-12-14',
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.duplicateInvoiceCount).toBe(1)
    expect(ev.triggeredRules.some((r) => r.ruleCode === 'RULE-INV-DUPLICATE-04C')).toBe(true)
    expect(ev.unresolvedFinancialConditions.some((c) => c.code === 'COND-DUPLICATE-INVOICE')).toBe(
      true
    )
    expect(ev.contractuallySupportedPayableUsd).toBe(412000)
    expect(ev.recommendedHoldUsd).toBe(412000)
    expect(ev.contractuallySupportedPayableUsd + ev.recommendedHoldUsd).toBe(ev.totalInvoicedUsd)
  })

  it('blocks payable to $0 when invoice currency mismatches governing contract currency (EUR vs USD)', () => {
    const inputs = buildScenarioInputs({
      grns: [makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 1000 })],
      qmsLots: [
        makeQmsLot({
          id: 'l1',
          lotNumber: 'LOT-2026-5001',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 1000,
          rejectedQty: 0,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv-eur',
          invoiceNumber: 'INV-RM-EUR-01',
          invoiceAmountUsd: 412000,
          invoicedQty: 1000,
          invoicedUnitPriceUsd: 412,
          currency: 'EUR',
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.currencyMismatch).toBe(true)
    expect(ev.contractuallySupportedPayableUsd).toBe(0)
    expect(ev.recommendedHoldUsd).toBe(412000)
    expect(ev.holdBreakdown.contractConditionHoldUsd).toBe(412000)
    expect(ev.triggeredRules.some((r) => r.ruleCode === 'RULE-FX-MISMATCH-04D')).toBe(true)
  })

  it('blocks payable to $0 when governing contract is missing (COND-NO-CONTRACT)', () => {
    const inputs = buildScenarioInputs({
      includeContract: false,
      grns: [makeGrn({ id: 'g1', grnNumber: 'GRN-SIM-89001', receivedQty: 500 })],
      qmsLots: [
        makeQmsLot({
          id: 'l1',
          lotNumber: 'LOT-2026-5001',
          grnNumber: 'GRN-SIM-89001',
          acceptedQty: 500,
          rejectedQty: 0,
        }),
      ],
      invoices: [
        makeInvoice({
          id: 'inv-nocontract',
          invoiceNumber: 'INV-RM-NOCONTRACT',
          invoiceAmountUsd: 206000,
          invoicedQty: 500,
          invoicedUnitPriceUsd: 412,
        }),
      ],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(ev.contractuallySupportedPayableUsd).toBe(0)
    expect(ev.recommendedHoldUsd).toBe(206000)
    expect(ev.unresolvedFinancialConditions.some((c) => c.code === 'COND-NO-CONTRACT')).toBe(true)
    expect(chain.unresolvedRefs.some((u) => u.sourceDomain === 'CLM')).toBe(true)
  })

  it('classifies open PO without GRN or Invoice as Evidence Insufficient (never non-compliant)', () => {
    const inputs = buildScenarioInputs({
      po: {
        poNumber: 'PO-2026-45108',
        status: 'Open',
      },
      grns: [],
      qmsLots: [],
      invoices: [],
    })

    const [chain] = computeDynamicCorrelationChains(inputs)
    const ev = chain.evaluation!

    expect(chain.overallStatus).toBe('Evidence Insufficient')
    expect(ev.findingClassification).toBe('Evidence Insufficient')
    expect(ev.contractuallySupportedPayableUsd).toBe(0)
    expect(ev.recommendedHoldUsd).toBe(0)
    expect(chain.unresolvedRefs.length).toBeGreaterThanOrEqual(2)
    expect(ev.triggeredRules.length).toBe(0)
  })
})
