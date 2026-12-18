/**
 * Independent ERP Simulator Domain Store (ApexERP — Procurement, Receiving & AP Ledger).
 *
 * SYSTEM BOUNDARY:
 * - Owns ERP suppliers, materials, purchase orders, PO lines, goods receipts (multi-GRN),
 *   ERP-side inspection mirrors, invoices, payments, and transaction history under its own
 *   isolated localStorage namespace (`sim_erp_state_v1`).
 * - Publishes normalized ERP webhook events to SCC strictly through the simulated n8n bus (WF-ERP-01).
 * - SCC consumes ERP data strictly through `sccSourceAdapter` (read-only) and never mutates ERP state.
 */

import { INITIAL_GOODS_RECEIPTS, INITIAL_SUPPLIERS } from '@/mocks/manufacturingData'
import { n8nEventBus } from '@/integrations/n8nOrchestrationAdapter'
import { multiplyQtyUnitPriceToDollars, roundHalfUpInt } from '@/domain/moneyMath'
import type {
  ErpGoodsReceipt,
  ErpInvoice,
  ErpMaterial,
  ErpPayment,
  ErpPoStatus,
  ErpPurchaseOrder,
  ErpQualityRecord,
  ErpTransactionEntry,
} from '@/types/platformWorkspaces'

const ERP_STORAGE_KEY = 'sim_erp_state_v1'

export interface ErpState {
  erpPurchaseOrders: ErpPurchaseOrder[]
  erpGoodsReceipts: ErpGoodsReceipt[]
  erpQualityRecords: ErpQualityRecord[]
  erpInvoices: ErpInvoice[]
  erpPayments: ErpPayment[]
  erpTransactions: ErpTransactionEntry[]
}

export const ERP_MATERIAL_MASTER: ErpMaterial[] = [
  {
    skuCode: 'HM-4420-X',
    description: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
    category: 'Precision Machining',
    uom: 'EA',
    standardCostUsd: 412.0,
    preferredSupplier: 'RheinMetall Precision Systems GmbH',
    activePlant: 'Stuttgart Powertrain (DE-STR-02)',
    inspectionRequired: true,
  },
  {
    skuCode: 'SS-316L-COIL',
    description: '316L Cold-Rolled Stainless Coil (2.0mm Gauge)',
    category: 'Specialty Alloys',
    uom: 'MT',
    standardCostUsd: 3840.0,
    preferredSupplier: 'Great Lakes Specialty Alloys Inc.',
    activePlant: 'Detroit Assembly (US-DET-01)',
    inspectionRequired: true,
  },
  {
    skuCode: 'HV-9020-PR',
    description: 'Proportional Pressure Relief Valve Assembly',
    category: 'Hydraulics',
    uom: 'EA',
    standardCostUsd: 271.67,
    preferredSupplier: 'Apex Industrial Hydraulics Co.',
    activePlant: 'Detroit Assembly (US-DET-01)',
    inspectionRequired: true,
  },
  {
    skuCode: 'COAT-TBC-90',
    description: 'Plasma-Sprayed Thermal Barrier Coating (90 micron)',
    category: 'Surface Treatment',
    uom: 'EA',
    standardCostUsd: 74.5,
    preferredSupplier: 'Vanguard Surface Coatings Ltd.',
    activePlant: 'Stuttgart Powertrain (DE-STR-02)',
    inspectionRequired: true,
  },
  {
    skuCode: 'GH-550-DI',
    description: 'SG Iron Differential Gear Housing (Raw Machined)',
    category: 'Castings & Forgings',
    uom: 'EA',
    standardCostUsd: 184.0,
    preferredSupplier: 'Deccan Castings & Forgings Pvt. Ltd.',
    activePlant: 'Pune Precision (IN-PNQ-04)',
    inspectionRequired: true,
  },
  {
    skuCode: 'TI-6AL4V-BAR',
    description: 'Grade 5 Titanium Forging Billet (120mm Dia)',
    category: 'Specialty Alloys',
    uom: 'BAR',
    standardCostUsd: 26400.0,
    preferredSupplier: 'Great Lakes Specialty Alloys Inc.',
    activePlant: 'Monterrey Stamping (MX-MTY-03)',
    inspectionRequired: true,
  },
  {
    skuCode: 'CH-8810-A',
    description: 'Powertrain Cast Aluminum Actuator Housing',
    category: 'Precision Machining',
    uom: 'EA',
    standardCostUsd: 268.5,
    preferredSupplier: 'RheinMetall Precision Systems GmbH',
    activePlant: 'Stuttgart Powertrain (DE-STR-02)',
    inspectionRequired: false,
  },
  {
    skuCode: 'FRT-EU-MX-40',
    description: '40ft High-Cube Sea/Rail Container (Stuttgart -> Monterrey)',
    category: 'Logistics',
    uom: 'CTR',
    standardCostUsd: 6450.0,
    preferredSupplier: 'Bavaria Heavy Packaging & Freight AG',
    activePlant: 'Monterrey Stamping (MX-MTY-03)',
    inspectionRequired: false,
  },
]

function buildInitialErpState(): ErpState {
  const poList: ErpPurchaseOrder[] = INITIAL_GOODS_RECEIPTS.map((g, idx) => {
    const sup = INITIAL_SUPPLIERS.find((s) => s.id === g.supplierId)
    let status: ErpPoStatus = 'Delivered'
    if (g.matchStatus === 'Quantity Shortfall') status = 'Partially Delivered'
    else if (g.poNumber === 'PO-2026-44962') status = 'Delayed'

    return {
      id: `erp-po-${idx + 1}`,
      poNumber: g.poNumber,
      supplierId: g.supplierId,
      supplierCode: sup?.code ?? `SUP-00${idx + 1}`,
      supplierName: g.supplierName,
      plant: g.plant,
      contractId: g.contractId,
      contractNumber: g.contractNumber,
      materialSku: g.materialSku,
      materialDescription: g.materialDescription,
      orderedQty: g.orderedQty,
      unitPriceUsd: g.contractedUnitPriceUsd,
      totalAmountUsd: Math.round(g.orderedQty * g.contractedUnitPriceUsd),
      orderDate: '2026-11-18',
      expectedDeliveryDate: g.receivedDate,
      status,
      lineItems: [
        {
          lineNumber: 10,
          skuCode: g.materialSku,
          materialDescription: g.materialDescription,
          uom: g.materialSku.includes('COIL') ? 'MT' : 'EA',
          orderedQty: g.orderedQty,
          receivedQty: g.receivedQty,
          unitPriceUsd: g.contractedUnitPriceUsd,
          lineTotalUsd: Math.round(g.orderedQty * g.contractedUnitPriceUsd),
        },
      ],
    }
  })

  poList.unshift({
    id: 'erp-po-open-9',
    poNumber: 'PO-2026-45108',
    supplierId: 'sup-001',
    supplierCode: 'SUP-DE-1042',
    supplierName: 'RheinMetall Precision Systems GmbH',
    plant: 'Detroit Assembly (US-DET-01)',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    materialSku: 'HM-4420-X',
    materialDescription: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
    orderedQty: 1500,
    unitPriceUsd: 412.0,
    totalAmountUsd: 618000,
    orderDate: '2026-12-08',
    expectedDeliveryDate: '2026-12-21',
    status: 'Open',
    lineItems: [
      {
        lineNumber: 10,
        skuCode: 'HM-4420-X',
        materialDescription: 'High-Pressure Hydraulic Valve Manifold (CNC 7075)',
        uom: 'EA',
        orderedQty: 1500,
        receivedQty: 0,
        unitPriceUsd: 412.0,
        lineTotalUsd: 618000,
      },
    ],
  })

  const grnList: ErpGoodsReceipt[] = INITIAL_GOODS_RECEIPTS.map((g, idx) => ({
    id: `erp-grn-${idx + 1}`,
    grnNumber: g.grnNumber,
    poNumber: g.poNumber,
    supplierId: g.supplierId,
    supplierName: g.supplierName,
    plant: g.plant,
    materialSku: g.materialSku,
    receivedQty: g.receivedQty,
    acceptedQty: g.acceptedQty,
    rejectedQty: g.rejectedQty,
    receiptDate: g.receivedDate,
    inspectionStatus: g.rejectedQty > 0 ? 'Quality Hold' : 'Passed',
    warehouseDock: g.plant.includes('Stuttgart')
      ? 'Dock B-04 (Powertrain)'
      : g.plant.includes('Detroit')
        ? 'Dock A-12 (Receiving)'
        : g.plant.includes('Monterrey')
          ? 'Dock M-02 (Stamping)'
          : 'Dock P-01 (Casting)',
  }))

  const qualityList: ErpQualityRecord[] = INITIAL_GOODS_RECEIPTS.map((g, idx) => ({
    id: `erp-qms-${idx + 1}`,
    inspectionNumber: g.qualityCertificateRef,
    grnNumber: g.grnNumber,
    poNumber: g.poNumber,
    supplierName: g.supplierName,
    plant: g.plant,
    materialSku: g.materialSku,
    inspectedQty: g.receivedQty,
    acceptedQty: g.acceptedQty,
    rejectedQty: g.rejectedQty,
    defectSummary:
      g.qualityCertificateRef === 'NCR-STR-2026-0451'
        ? '197 turbine housings failed micron coating spec (64µm measured vs 90µm Annex D minimum)'
        : g.qualityCertificateRef === 'NCR-MTY-2026-0194'
          ? '2 titanium billets rejected on ultrasonic NDT inclusion scan (>1.2mm void)'
          : '100% dimensional, metallurgical, and certificate verification passed',
    inspector: g.plant.includes('Stuttgart') ? 'Dr. Stefan Weber' : 'Rachel Kim',
    inspectionDate: g.receivedDate,
    result: g.rejectedQty > 0 ? 'Inspection Failed' : 'Passed',
  }))

  const invoiceList: ErpInvoice[] = INITIAL_GOODS_RECEIPTS.map((g, idx) => {
    const taxUsd = roundHalfUpInt(g.invoiceTotalUsd * 0.08)
    const isHeld = g.varianceUsd > 0
    return {
      id: `erp-inv-${idx + 1}`,
      invoiceNumber: g.invoiceNumber,
      poNumber: g.poNumber,
      grnNumber: g.grnNumber,
      supplierId: g.supplierId,
      supplierName: g.supplierName,
      contractNumber: g.contractNumber,
      invoiceDate: g.receivedDate,
      dueDate: '2027-01-18',
      currency: 'USD',
      invoicedQty: g.orderedQty,
      invoicedUnitPriceUsd: g.invoicedUnitPriceUsd,
      lineItems: [
        {
          lineNumber: 10,
          skuCode: g.materialSku,
          billedQty: g.orderedQty,
          billedUnitPriceUsd: g.invoicedUnitPriceUsd,
          lineTotalUsd: g.invoiceTotalUsd,
        },
      ],
      contractedAmountUsd: g.expectedTotalUsd,
      invoiceAmountUsd: g.invoiceTotalUsd,
      taxUsd,
      totalWithTaxUsd: g.invoiceTotalUsd + taxUsd,
      varianceUsd: g.varianceUsd,
      invoiceStatus: g.matchStatus,
      paymentStatus: isHeld
        ? 'Payment Held'
        : idx % 2 === 0
          ? 'Paid'
          : 'Payment Scheduled',
    }
  })

  const paymentsList: ErpPayment[] = invoiceList
    .filter(
      (inv) =>
        inv.paymentStatus === 'Paid' ||
        inv.paymentStatus === 'Payment Scheduled' ||
        inv.paymentStatus === 'Payment Held'
    )
    .map((inv, idx) => ({
      id: `erp-pay-${idx + 1}`,
      paymentRef: `PAY-2026-${7810 + idx}`,
      invoiceNumber: inv.invoiceNumber,
      supplierName: inv.supplierName,
      amountUsd: inv.paymentStatus === 'Payment Held' ? inv.contractedAmountUsd : inv.totalWithTaxUsd,
      paymentDate: inv.paymentStatus === 'Paid' ? '2026-12-08' : '2026-12-22',
      method:
        inv.supplierName.includes('GmbH') || inv.supplierName.includes('AG')
          ? 'SEPA Transfer'
          : 'ACH / Wire',
      status:
        inv.paymentStatus === 'Paid'
          ? 'Paid'
          : inv.paymentStatus === 'Payment Held'
            ? 'Payment Held'
            : 'Payment Scheduled',
    }))

  const txns: ErpTransactionEntry[] = [
    {
      id: 'txn-1',
      timestamp: '2026-12-09T08:42:00Z',
      txnCode: 'ERP-TXN-9941',
      module: 'AP Invoice',
      reference: 'INV-GL-62918',
      supplierName: 'Great Lakes Specialty Alloys Inc.',
      plant: 'Detroit Assembly (US-DET-01)',
      amountUsd: 2087908,
      summary: 'AP invoice posted with +$213,988 alloy surcharge over MSA-2023-0891 cap; AP hold placed.',
      emittedToScc: true,
    },
    {
      id: 'txn-2',
      timestamp: '2026-12-09T08:15:00Z',
      txnCode: 'ERP-TXN-9938',
      module: 'AP Invoice',
      reference: 'INV-RM-90441',
      supplierName: 'RheinMetall Precision Systems GmbH',
      plant: 'Stuttgart Powertrain (DE-STR-02)',
      amountUsd: 1288500,
      summary: 'Invoice billed at $429.50/unit vs $412.00 contracted on PO-2026-44812 (+$52,500 variance).',
      emittedToScc: true,
    },
    {
      id: 'txn-3',
      timestamp: '2026-12-08T16:20:00Z',
      txnCode: 'ERP-TXN-9932',
      module: 'QMS',
      reference: 'NCR-STR-2026-0451',
      supplierName: 'Vanguard Surface Coatings Ltd.',
      plant: 'Stuttgart Powertrain (DE-STR-02)',
      amountUsd: 112900,
      summary: 'Quality rejection logged for 197 units on GRN-STR-88142 (coating thickness below 90µm).',
      emittedToScc: true,
    },
    {
      id: 'txn-4',
      timestamp: '2026-12-08T14:05:00Z',
      txnCode: 'ERP-TXN-9927',
      module: 'GRN',
      reference: 'GRN-DET-73992',
      supplierName: 'Apex Industrial Hydraulics Co.',
      plant: 'Detroit Assembly (US-DET-01)',
      amountUsd: 277103,
      summary: 'Partial receipt recorded: 1,020 of 1,200 valves received against PO-2026-44120.',
      emittedToScc: true,
    },
    {
      id: 'txn-5',
      timestamp: '2026-12-08T10:12:00Z',
      txnCode: 'ERP-TXN-9921',
      module: 'PO',
      reference: 'PO-2026-45108',
      supplierName: 'RheinMetall Precision Systems GmbH',
      plant: 'Detroit Assembly (US-DET-01)',
      amountUsd: 618000,
      summary: 'New blanket call-off PO created for 1,500 HM-4420-X valve manifolds under MSA-2024-0142.',
      emittedToScc: true,
    },
    {
      id: 'txn-6',
      timestamp: '2026-12-07T17:50:00Z',
      txnCode: 'ERP-TXN-9915',
      module: 'Treasury Payment',
      reference: 'PAY-2026-7814',
      supplierName: 'Deccan Castings & Forgings Pvt. Ltd.',
      plant: 'Pune Precision (IN-PNQ-04)',
      amountUsd: 695520,
      summary: '3-way matched payment released for INV-DC-55102 (GRN-PNQ-30291, 0 variance).',
      emittedToScc: true,
    },
  ]

  return {
    erpPurchaseOrders: poList,
    erpGoodsReceipts: grnList,
    erpQualityRecords: qualityList,
    erpInvoices: invoiceList,
    erpPayments: paymentsList,
    erpTransactions: txns,
  }
}

class ErpSimulatorStore {
  private state: ErpState
  private listeners = new Set<() => void>()

  constructor() {
    this.state = this.loadState()
  }

  private loadState(): ErpState {
    try {
      const raw = window.localStorage.getItem(ERP_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as ErpState
        if (parsed.erpPurchaseOrders && parsed.erpGoodsReceipts && parsed.erpInvoices) {
          return parsed
        }
      }
    } catch {
      // Fall back cleanly to initial ERP state
    }
    return buildInitialErpState()
  }

  private persist(): void {
    try {
      window.localStorage.setItem(ERP_STORAGE_KEY, JSON.stringify(this.state))
    } catch {
      // Ignore storage quota errors
    }
    this.listeners.forEach((fn) => fn())
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  getSnapshot(): ErpState {
    return this.state
  }

  reset(): void {
    this.state = buildInitialErpState()
    this.persist()
  }

  createPurchaseOrder(input: {
    supplierId: string
    plant: string
    contractId: string
    contractNumber: string
    materialSku: string
    materialDescription: string
    orderedQty: number
    unitPriceUsd: number
    expectedDeliveryDate: string
  }): ErpPurchaseOrder {
    const supplier = INITIAL_SUPPLIERS.find((s) => s.id === input.supplierId)
    const poNum = `PO-2026-${45200 + this.state.erpPurchaseOrders.length}`
    const total = Math.round(input.orderedQty * input.unitPriceUsd)

    const newPo: ErpPurchaseOrder = {
      id: `erp-po-${Date.now()}`,
      poNumber: poNum,
      supplierId: input.supplierId,
      supplierCode: supplier?.code ?? 'SUP-NEW',
      supplierName: supplier?.legalName ?? 'Manufacturing Supplier',
      plant: input.plant,
      contractId: input.contractId,
      contractNumber: input.contractNumber,
      materialSku: input.materialSku,
      materialDescription: input.materialDescription,
      orderedQty: input.orderedQty,
      unitPriceUsd: input.unitPriceUsd,
      totalAmountUsd: total,
      orderDate: new Date().toISOString().slice(0, 10),
      expectedDeliveryDate: input.expectedDeliveryDate,
      status: 'Open',
      lineItems: [
        {
          lineNumber: 10,
          skuCode: input.materialSku,
          materialDescription: input.materialDescription,
          uom: input.materialSku.includes('COIL') ? 'MT' : 'EA',
          orderedQty: input.orderedQty,
          receivedQty: 0,
          unitPriceUsd: input.unitPriceUsd,
          lineTotalUsd: total,
        },
      ],
    }

    const nowIso = new Date().toISOString()
    this.state = {
      ...this.state,
      erpPurchaseOrders: [newPo, ...this.state.erpPurchaseOrders],
      erpTransactions: [
        {
          id: `txn-${Date.now()}`,
          timestamp: nowIso,
          txnCode: `ERP-TXN-${9950 + this.state.erpTransactions.length}`,
          module: 'PO',
          reference: poNum,
          supplierName: newPo.supplierName,
          plant: newPo.plant,
          amountUsd: total,
          summary: `Created PO ${poNum} for ${input.orderedQty} ${input.materialSku} @ $${input.unitPriceUsd}.`,
          emittedToScc: true,
        },
        ...this.state.erpTransactions,
      ],
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'ERP',
      eventType: 'Purchase Order Created',
      sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
      supplierId: newPo.supplierId,
      supplierName: newPo.supplierName,
      plant: newPo.plant,
      contractId: newPo.contractId,
      contractNumber: newPo.contractNumber,
      relatedRef: poNum,
      processingStatus: 'Processed',
      severity: 'Low',
      summary: `ERP Simulator emitted new PO ${poNum} (${input.orderedQty} x $${input.unitPriceUsd} = $${total.toLocaleString()}) under ${newPo.contractNumber}.`,
      payloadPreview: {
        poNumber: poNum,
        contractNumber: newPo.contractNumber,
        sku: input.materialSku,
        orderedQty: input.orderedQty,
        unitPriceUsd: input.unitPriceUsd,
      },
    })

    this.persist()
    return newPo
  }

  updatePoStatus(poId: string, status: ErpPoStatus): void {
    const target = this.state.erpPurchaseOrders.find((p) => p.id === poId)
    if (!target) return

    this.state = {
      ...this.state,
      erpPurchaseOrders: this.state.erpPurchaseOrders.map((p) =>
        p.id === poId ? { ...p, status } : p
      ),
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'ERP',
      eventType: status === 'Delayed' ? 'Delivery Delayed' : 'Purchase Order Updated',
      sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
      supplierId: target.supplierId,
      supplierName: target.supplierName,
      plant: target.plant,
      contractId: target.contractId,
      contractNumber: target.contractNumber,
      relatedRef: target.poNumber,
      processingStatus: status === 'Delayed' ? 'Action Required' : 'Processed',
      severity: status === 'Delayed' ? 'High' : 'Low',
      summary: `PO ${target.poNumber} status updated to "${status}" in ApexERP.`,
      payloadPreview: { poNumber: target.poNumber, newStatus: status },
    })

    this.persist()
  }

  recordGoodsReceipt(input: {
    poNumber: string
    receivedQty: number
    acceptedQty: number
    rejectedQty: number
    warehouseDock: string
  }): ErpGoodsReceipt | null {
    const po = this.state.erpPurchaseOrders.find((p) => p.poNumber === input.poNumber)
    if (!po) return null
    const nowIso = new Date().toISOString()
    const grnNum = `GRN-SIM-${89000 + this.state.erpGoodsReceipts.length}`
    const hasReject = input.rejectedQty > 0
    const matSpec = ERP_MATERIAL_MASTER.find(
      (m) => m.skuCode.toUpperCase() === po.materialSku.toUpperCase()
    )
    const inspectionRequired = Boolean(matSpec?.inspectionRequired)

    const newGrn: ErpGoodsReceipt = {
      id: `erp-grn-${Date.now()}-${this.state.erpGoodsReceipts.length}`,
      grnNumber: grnNum,
      poNumber: po.poNumber,
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      plant: po.plant,
      materialSku: po.materialSku,
      receivedQty: input.receivedQty,
      acceptedQty: inspectionRequired ? 0 : input.acceptedQty,
      rejectedQty: input.rejectedQty,
      receiptDate: nowIso.slice(0, 10),
      inspectionStatus: hasReject
        ? 'Quality Hold'
        : inspectionRequired
          ? 'Pending Inspection'
          : 'Passed',
      warehouseDock: input.warehouseDock,
    }

    const updatedGrns = [newGrn, ...this.state.erpGoodsReceipts]
    // Cumulative multi-GRN calculation for this PO
    const poGrns = updatedGrns.filter((g) => g.poNumber === po.poNumber)
    const cumulativeReceivedQty = poGrns.reduce((sum, g) => sum + g.receivedQty, 0)
    const isShort = cumulativeReceivedQty < po.orderedQty

    this.state = {
      ...this.state,
      erpGoodsReceipts: updatedGrns,
      erpPurchaseOrders: this.state.erpPurchaseOrders.map((p) =>
        p.poNumber === po.poNumber
          ? {
              ...p,
              status: isShort ? 'Partially Delivered' : 'Delivered',
              lineItems: p.lineItems.map((li) => ({ ...li, receivedQty: cumulativeReceivedQty })),
            }
          : p
      ),
      erpTransactions: [
        {
          id: `txn-${Date.now()}-${this.state.erpTransactions.length}`,
          timestamp: nowIso,
          txnCode: `ERP-TXN-${9950 + this.state.erpTransactions.length}`,
          module: 'GRN',
          reference: grnNum,
          supplierName: po.supplierName,
          plant: po.plant,
          amountUsd: Math.round(input.acceptedQty * po.unitPriceUsd),
          summary: `Recorded ${grnNum} for ${po.poNumber} (Receipt #${poGrns.length}): ${input.receivedQty} rec / ${input.acceptedQty} acc / ${input.rejectedQty} rej. Cumulative: ${cumulativeReceivedQty}/${po.orderedQty}.`,
          emittedToScc: true,
        },
        ...this.state.erpTransactions,
      ],
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'ERP',
      eventType: hasReject ? 'Quality Inspection Failed' : 'Goods Receipt Recorded',
      sourceSystem: 'Manhattan WMS',
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      plant: po.plant,
      contractId: po.contractId,
      contractNumber: po.contractNumber,
      relatedRef: grnNum,
      processingStatus: hasReject || isShort ? 'Action Required' : 'Processed',
      severity: hasReject ? 'High' : isShort ? 'Medium' : 'Low',
      summary: `GRN ${grnNum} posted against ${po.poNumber} (${input.receivedQty} received, cumulative ${cumulativeReceivedQty}/${po.orderedQty}, ${input.rejectedQty} rejected).`,
      payloadPreview: {
        grnNumber: grnNum,
        poNumber: po.poNumber,
        receivedQty: input.receivedQty,
        cumulativeReceivedQty,
        orderedQty: po.orderedQty,
        rejectedQty: input.rejectedQty,
      },
    })

    this.persist()
    return newGrn
  }

  recordQualityInspection(input: {
    grnNumber: string
    acceptedQty: number
    rejectedQty: number
    defectSummary: string
    inspector: string
  }): ErpQualityRecord | null {
    const grn = this.state.erpGoodsReceipts.find((g) => g.grnNumber === input.grnNumber)
    if (!grn) return null
    const nowIso = new Date().toISOString()
    const failed = input.rejectedQty > 0
    const inspNum = failed
      ? `NCR-SIM-${202600 + this.state.erpQualityRecords.length}`
      : `QA-SIM-${202600 + this.state.erpQualityRecords.length}`

    const rec: ErpQualityRecord = {
      id: `erp-qms-${Date.now()}`,
      inspectionNumber: inspNum,
      grnNumber: grn.grnNumber,
      poNumber: grn.poNumber,
      supplierName: grn.supplierName,
      plant: grn.plant,
      materialSku: grn.materialSku,
      inspectedQty: input.acceptedQty + input.rejectedQty,
      acceptedQty: input.acceptedQty,
      rejectedQty: input.rejectedQty,
      defectSummary: input.defectSummary,
      inspector: input.inspector,
      inspectionDate: nowIso.slice(0, 10),
      result: failed ? 'Inspection Failed' : 'Passed',
    }

    this.state = {
      ...this.state,
      erpQualityRecords: [rec, ...this.state.erpQualityRecords],
      erpGoodsReceipts: this.state.erpGoodsReceipts.map((g) =>
        g.grnNumber === grn.grnNumber
          ? {
              ...g,
              acceptedQty: input.acceptedQty,
              rejectedQty: input.rejectedQty,
              inspectionStatus: failed ? 'Quality Hold' : 'Passed',
            }
          : g
      ),
      erpTransactions: [
        {
          id: `txn-${Date.now()}`,
          timestamp: nowIso,
          txnCode: `ERP-TXN-${9950 + this.state.erpTransactions.length}`,
          module: 'QMS',
          reference: inspNum,
          supplierName: grn.supplierName,
          plant: grn.plant,
          summary: `Quality inspection ${inspNum} (${rec.result}): ${input.defectSummary}`,
          emittedToScc: true,
        },
        ...this.state.erpTransactions,
      ],
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'QMS',
      eventType: failed ? 'Quality Inspection Failed' : 'Goods Receipt Recorded',
      sourceSystem: 'ETQ Reliance QMS',
      supplierId: grn.supplierId,
      supplierName: grn.supplierName,
      plant: grn.plant,
      relatedRef: inspNum,
      processingStatus: failed ? 'Case Triggered' : 'Processed',
      severity: failed ? 'Critical' : 'Low',
      summary: `Quality record ${inspNum} on ${grn.grnNumber}: ${input.acceptedQty} accepted, ${input.rejectedQty} rejected (${input.defectSummary}).`,
      payloadPreview: {
        inspectionNumber: inspNum,
        grnNumber: grn.grnNumber,
        poNumber: grn.poNumber,
        acceptedQty: input.acceptedQty,
        rejectedQty: input.rejectedQty,
      },
    })

    this.persist()
    return rec
  }

  createInvoice(input: {
    poNumber: string
    invoiceAmountUsd: number
    invoicedQty?: number
    invoicedUnitPriceUsd?: number
    currency?: 'USD' | 'EUR' | 'GBP'
    invoiceNumber?: string
    invoiceDate?: string
  }): ErpInvoice | null {
    const po = this.state.erpPurchaseOrders.find((p) => p.poNumber === input.poNumber)
    if (!po) return null
    const poGrns = this.state.erpGoodsReceipts.filter((g) => g.poNumber === po.poNumber)
    const nowIso = new Date().toISOString()
    const invNum = input.invoiceNumber?.trim() || `INV-SIM-${91000 + this.state.erpInvoices.length}`
    const billedQty =
      typeof input.invoicedQty === 'number' && input.invoicedQty > 0 ? input.invoicedQty : undefined
    const billedUnitPrice =
      typeof input.invoicedUnitPriceUsd === 'number' && input.invoicedUnitPriceUsd > 0
        ? input.invoicedUnitPriceUsd
        : billedQty
          ? Number((input.invoiceAmountUsd / billedQty).toFixed(4))
          : undefined

    const cumulativeAcceptedQty = poGrns.reduce((sum, g) => sum + g.acceptedQty, 0)
    const cumulativeRejectedQty = poGrns.reduce((sum, g) => sum + g.rejectedQty, 0)
    const contracted =
      poGrns.length > 0
        ? multiplyQtyUnitPriceToDollars(cumulativeAcceptedQty, po.unitPriceUsd)
        : po.totalAmountUsd
    const variance = roundHalfUpInt(input.invoiceAmountUsd - contracted)
    const taxUsd = roundHalfUpInt(input.invoiceAmountUsd * 0.08)
    const status: ErpInvoice['invoiceStatus'] =
      variance > 0
        ? cumulativeRejectedQty > 0
          ? 'Quality Hold'
          : poGrns.length > 0 && cumulativeAcceptedQty < po.orderedQty
            ? 'Quantity Shortfall'
            : 'Price Variance'
        : 'Matched'

    const newInv: ErpInvoice = {
      id: `erp-inv-${Date.now()}-${this.state.erpInvoices.length}`,
      invoiceNumber: invNum,
      poNumber: po.poNumber,
      grnNumber: poGrns[0]?.grnNumber,
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      contractNumber: po.contractNumber,
      invoiceDate: input.invoiceDate?.trim() || nowIso.slice(0, 10),
      dueDate: '2027-01-30',
      currency: input.currency ?? 'USD',
      invoicedQty: billedQty,
      invoicedUnitPriceUsd: billedUnitPrice,
      lineItems:
        billedQty && billedUnitPrice
          ? [
              {
                lineNumber: 10,
                skuCode: po.materialSku,
                billedQty,
                billedUnitPriceUsd: billedUnitPrice,
                lineTotalUsd: input.invoiceAmountUsd,
              },
            ]
          : undefined,
      contractedAmountUsd: contracted,
      invoiceAmountUsd: input.invoiceAmountUsd,
      taxUsd,
      totalWithTaxUsd: input.invoiceAmountUsd + taxUsd,
      varianceUsd: Math.max(0, variance),
      invoiceStatus: status,
      paymentStatus: variance > 0 ? 'Payment Held' : 'Pending Payment',
    }

    this.state = {
      ...this.state,
      erpInvoices: [newInv, ...this.state.erpInvoices],
      erpTransactions: [
        {
          id: `txn-${Date.now()}-${this.state.erpTransactions.length}`,
          timestamp: nowIso,
          txnCode: `ERP-TXN-${9950 + this.state.erpTransactions.length}`,
          module: 'AP Invoice',
          reference: invNum,
          supplierName: po.supplierName,
          plant: po.plant,
          amountUsd: input.invoiceAmountUsd,
          summary: `Submitted ${invNum} ($${input.invoiceAmountUsd.toLocaleString()}) vs contracted payable $${contracted.toLocaleString()} (${status}).`,
          emittedToScc: true,
        },
        ...this.state.erpTransactions,
      ],
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'ERP',
      eventType: 'Invoice Submitted',
      sourceSystem: 'Oracle Fusion AP',
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      plant: po.plant,
      contractId: po.contractId,
      contractNumber: po.contractNumber,
      relatedRef: invNum,
      processingStatus: variance > 0 ? 'Action Required' : 'Processed',
      severity: variance > 25000 ? 'Critical' : variance > 0 ? 'High' : 'Low',
      summary: `Invoice ${invNum} submitted for ${po.poNumber} ($${input.invoiceAmountUsd.toLocaleString()} vs $${contracted.toLocaleString()} expected, variance $${Math.max(0, variance).toLocaleString()}).`,
      payloadPreview: {
        invoiceNumber: invNum,
        poNumber: po.poNumber,
        invoiceAmountUsd: input.invoiceAmountUsd,
        contractedAmountUsd: contracted,
        varianceUsd: Math.max(0, variance),
      },
    })

    this.persist()
    return newInv
  }

  updatePaymentStatus(invoiceId: string, nextStatus: ErpInvoice['paymentStatus']): void {
    const inv = this.state.erpInvoices.find((i) => i.id === invoiceId)
    if (!inv) return
    const nowIso = new Date().toISOString()

    const updatedPayments = [...this.state.erpPayments]
    const existingIdx = updatedPayments.findIndex((p) => p.invoiceNumber === inv.invoiceNumber)
    const mappedPayStatus: ErpPayment['status'] =
      nextStatus === 'Paid'
        ? 'Paid'
        : nextStatus === 'Payment Held'
          ? 'Payment Held'
          : 'Payment Scheduled'

    if (existingIdx >= 0) {
      updatedPayments[existingIdx] = {
        ...updatedPayments[existingIdx],
        status: mappedPayStatus,
        paymentDate: nowIso.slice(0, 10),
      }
    } else {
      updatedPayments.unshift({
        id: `erp-pay-${Date.now()}`,
        paymentRef: `PAY-2026-${7850 + updatedPayments.length}`,
        invoiceNumber: inv.invoiceNumber,
        supplierName: inv.supplierName,
        amountUsd: inv.totalWithTaxUsd,
        paymentDate: nowIso.slice(0, 10),
        method: 'ACH / Wire',
        status: mappedPayStatus,
      })
    }

    this.state = {
      ...this.state,
      erpInvoices: this.state.erpInvoices.map((i) =>
        i.id === invoiceId ? { ...i, paymentStatus: nextStatus } : i
      ),
      erpPayments: updatedPayments,
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'ERP',
      eventType: 'Payment Processed',
      sourceSystem: 'Oracle Fusion AP',
      supplierId: inv.supplierId,
      supplierName: inv.supplierName,
      plant: 'Global Treasury',
      contractNumber: inv.contractNumber,
      relatedRef: inv.invoiceNumber,
      processingStatus: 'Processed',
      severity: 'Low',
      summary: `Payment status for ${inv.invoiceNumber} updated to "${nextStatus}".`,
      payloadPreview: { invoiceNumber: inv.invoiceNumber, paymentStatus: nextStatus },
    })

    this.persist()
  }
}

export const erpSimulatorStore = new ErpSimulatorStore()
