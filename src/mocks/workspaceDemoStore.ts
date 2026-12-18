import { INITIAL_GOODS_RECEIPTS, INITIAL_SUPPLIERS } from './manufacturingData'
import type {
  BusinessEventRecord,
  CorrelationChain,
  ErpGoodsReceipt,
  ErpInvoice,
  ErpMaterial,
  ErpPayment,
  ErpPoStatus,
  ErpPurchaseOrder,
  ErpQualityRecord,
  ErpTransactionEntry,
  SimulatedEmail,
} from '@/types/platformWorkspaces'

const STORAGE_KEY = 'scc_ui_workspace_demo_state_v1'

interface WorkspaceDemoState {
  erpPurchaseOrders: ErpPurchaseOrder[]
  erpGoodsReceipts: ErpGoodsReceipt[]
  erpQualityRecords: ErpQualityRecord[]
  erpInvoices: ErpInvoice[]
  erpPayments: ErpPayment[]
  erpTransactions: ErpTransactionEntry[]
  emails: SimulatedEmail[]
  events: BusinessEventRecord[]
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

function buildInitialErpData(): Pick<
  WorkspaceDemoState,
  'erpPurchaseOrders' | 'erpGoodsReceipts' | 'erpQualityRecords' | 'erpInvoices' | 'erpPayments' | 'erpTransactions'
> {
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

  // Add one open PO in transit for realistic ERP operations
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
    const taxUsd = Math.round(g.invoiceTotalUsd * 0.08)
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
    .filter((inv) => inv.paymentStatus === 'Paid' || inv.paymentStatus === 'Payment Scheduled' || inv.paymentStatus === 'Payment Held')
    .map((inv, idx) => ({
      id: `erp-pay-${idx + 1}`,
      paymentRef: `PAY-2026-${7810 + idx}`,
      invoiceNumber: inv.invoiceNumber,
      supplierName: inv.supplierName,
      amountUsd: inv.paymentStatus === 'Payment Held' ? inv.contractedAmountUsd : inv.totalWithTaxUsd,
      paymentDate: inv.paymentStatus === 'Paid' ? '2026-12-08' : '2026-12-22',
      method: inv.supplierName.includes('GmbH') || inv.supplierName.includes('AG') ? 'SEPA Transfer' : 'ACH / Wire',
      status: inv.paymentStatus === 'Paid' ? 'Paid' : inv.paymentStatus === 'Payment Held' ? 'Payment Held' : 'Payment Scheduled',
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

export const INITIAL_SIMULATED_EMAILS: SimulatedEmail[] = [
  {
    id: 'email-101',
    emailCode: 'EMAIL-2026-101',
    subject: 'Price Revision Request & Q4 Invoice INV-RM-90441 — PO-2026-44812',
    scenarioTag: 'Price Revision Request',
    folder: 'inbox',
    fromName: 'Klaus Lindemann',
    fromEmail: 'k.lindemann@rheinmetall-precision.de',
    fromRole: 'VP Key Accounts',
    toEmail: 'procurement-ops@apex-manufacturing.com',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    poNumber: 'PO-2026-44812',
    invoiceNumber: 'INV-RM-90441',
    caseId: 'cas-003',
    caseNumber: 'SAC-2026-0109',
    correlationChainId: 'chain-rm-price',
    receivedAt: '2026-12-05T09:14:00Z',
    read: false,
    flagged: true,
    preview:
      'Due to 7075 aluminum billet energy surcharges in Q4, we have adjusted unit billing to $429.50 on INV-RM-90441 (3,000 units)...',
    thread: [
      {
        id: 'm-101-1',
        senderName: 'Klaus Lindemann',
        senderEmail: 'k.lindemann@rheinmetall-precision.de',
        recipientEmail: 'procurement-ops@apex-manufacturing.com',
        timestamp: '2026-12-05T09:14:00Z',
        body: `Dear Elena & Accounts Payable Team,\n\nPlease find attached Invoice INV-RM-90441 covering 3,000 units of HM-4420-X Hydraulic Valve Manifolds delivered under PO-2026-44812 (GRN-STR-88210).\n\nDue to Q4 European CNC machining energy costs and raw 7075 billet increases, we are requesting a unit price revision from $412.00 to $429.50/unit (+4.25%), reflected on the submitted invoice totaling $1,288,500.\n\nPlease confirm acceptance so we can maintain priority January slot allocation.\n\nBest regards,\nKlaus Lindemann\nVP Key Accounts, RheinMetall Precision Systems GmbH`,
      },
      {
        id: 'm-101-2',
        senderName: 'Elena Rostova',
        senderEmail: 'e.rostova@apex-manufacturing.com',
        recipientEmail: 'k.lindemann@rheinmetall-precision.de',
        timestamp: '2026-12-05T14:32:00Z',
        body: `Hi Klaus,\n\nThank you for sending the invoice. Under MSA-2024-0142 Schedule B, unit pricing for HM-4420-X is fixed at $412.00/unit with a maximum variance tolerance of 1.5% unless a bilateral written amendment is signed prior to shipment.\n\nOur Supplier Contract Control system has flagged the +$52,500 variance on INV-RM-90441. Please issue a revised invoice or credit memo at $412.00/unit while we review any 2027 indexation proposal separately.\n\nRegards,\nElena Rostova`,
      },
    ],
    attachments: [
      {
        id: 'att-101-1',
        fileName: 'INV-RM-90441_RheinMetall_3000pcs.pdf',
        fileType: 'PDF',
        sizeKb: 412,
        extractedSummary: 'Billed 3,000 EA @ $429.50 = $1,288,500 (Contract rate $412.00 = $1,236,000; +$52,500 overbill)',
        linkedDocCode: 'DOC-INV-90441',
      },
      {
        id: 'att-101-2',
        fileName: 'Q4_Aluminum_Energy_Surcharge_Proposal.xlsx',
        fileType: 'XLSX',
        sizeKb: 186,
        extractedSummary: 'Unilateral supplier cost breakdown (+4.25%) without executed contract amendment signature.',
      },
    ],
    evidenceRelation: 'Contradicts Contract',
    evidenceNote: 'Confirms supplier applied an unapproved +4.25% price increase ($17.50/unit) without executing an MSA amendment.',
  },
  {
    id: 'email-102',
    emailCode: 'EMAIL-2026-102',
    subject: 'Updated Invoice INV-GL-62918 — LME Nickel Surcharge Notice (PO-2026-44790)',
    scenarioTag: 'Updated Invoice',
    folder: 'inbox',
    fromName: 'Marcus Vance',
    fromEmail: 'mvance@greatlakesalloys.com',
    fromRole: 'Commercial Director',
    toEmail: 'ap-detroit@apex-manufacturing.com',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    poNumber: 'PO-2026-44790',
    invoiceNumber: 'INV-GL-62918',
    caseId: 'cas-001',
    caseNumber: 'SAC-2026-0114',
    correlationChainId: 'chain-gl-surcharge',
    receivedAt: '2026-12-04T15:40:00Z',
    read: false,
    flagged: true,
    preview:
      'Attached is updated invoice INV-GL-62918 for 488 MT of 316L Cold-Rolled Stainless Coil reflecting our Q4 LME alloy adjustment...',
    thread: [
      {
        id: 'm-102-1',
        senderName: 'Marcus Vance',
        senderEmail: 'mvance@greatlakesalloys.com',
        recipientEmail: 'ap-detroit@apex-manufacturing.com',
        timestamp: '2026-12-04T15:40:00Z',
        body: `Detroit AP & Procurement,\n\nAttached is updated invoice INV-GL-62918 for 488 MT of 316L Stainless Coils delivered to Detroit Assembly (GRN-DET-74105, PO-2026-44790).\n\nDue to spot nickel volatility, our unit rate includes an $438.50/MT alloy pass-through bringing the unit rate to $4,278.50/MT (Total: $2,087,908). Mill Test Certificate MTC-GL-2026-8834 is enclosed.\n\nMarcus Vance\nCommercial Director, Great Lakes Specialty Alloys Inc.`,
      },
    ],
    attachments: [
      {
        id: 'att-102-1',
        fileName: 'INV-GL-62918_Updated_Alloy_Surcharge.pdf',
        fileType: 'PDF',
        sizeKb: 528,
        extractedSummary: '488 MT @ $4,278.50 vs MSA-2023-0891 Sec 6.3 cap ($3,840.00). Variance: +$213,988.',
        linkedDocCode: 'DOC-INV-62918',
      },
      {
        id: 'att-102-2',
        fileName: 'MTC-GL-2026-8834_HeatCert.pdf',
        fileType: 'PDF',
        sizeKb: 940,
        extractedSummary: 'Mill Test Certificate verified compliant with ASTM A240 316L chemical composition.',
      },
    ],
    evidenceRelation: 'Contradicts Contract',
    evidenceNote: 'Primary evidence for SAC-2026-0114: billing exceeds MSA-2023-0891 Section 6.3 hard surcharge ceiling by $213,988.',
  },
  {
    id: 'email-103',
    emailCode: 'EMAIL-2026-103',
    subject: 'Partial Shipment Confirmation — PO-2026-44120 (1,020 of 1,200 Valves)',
    scenarioTag: 'Partial Shipment',
    folder: 'inbox',
    fromName: 'Derek Holloway',
    fromEmail: 'd.holloway@apexhydraulics.example',
    fromRole: 'Supply Chain Operations',
    toEmail: 'detroit-receiving@apex-manufacturing.com',
    supplierId: 'sup-007',
    supplierName: 'Apex Industrial Hydraulics Co.',
    contractId: 'ctr-007',
    contractNumber: 'BPA-2024-0673',
    poNumber: 'PO-2026-44120',
    invoiceNumber: 'INV-AX-31004',
    caseId: 'cas-005',
    caseNumber: 'SAC-2026-0094',
    correlationChainId: 'chain-ax-shortfall',
    receivedAt: '2026-12-02T11:22:00Z',
    read: true,
    flagged: true,
    preview:
      'Confirming partial dispatch of 1,020 Proportional Relief Valves against PO-2026-44120. Remaining 180 units backordered due to spool shortage...',
    thread: [
      {
        id: 'm-103-1',
        senderName: 'Derek Holloway',
        senderEmail: 'd.holloway@apexhydraulics.example',
        recipientEmail: 'detroit-receiving@apex-manufacturing.com',
        timestamp: '2026-12-02T11:22:00Z',
        body: `Hello Detroit Receiving,\n\nWe are confirming partial shipment of 1,020 units of HV-9020-PR against PO-2026-44120 (ordered 1,200 units). The remaining 180 units are delayed due to sub-tier hardened spool machining bottlenecks and will ship Dec 19.\n\nNote: Our automated ERP billing batch inadvertently generated INV-AX-31004 for the full 1,200 units ($326,004). Please hold the $48,901 shortfall balance until our credit memo posts.\n\nRegards,\nDerek Holloway`,
      },
    ],
    attachments: [
      {
        id: 'att-103-1',
        fileName: 'PackingList_PO-2026-44120_1020pcs.pdf',
        fileType: 'PDF',
        sizeKb: 274,
        extractedSummary: 'Packing list confirms physical dispatch of 1,020 EA matching GRN-DET-73992 (180 EA short).',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote: 'Supplier explicitly confirms 180-unit partial delivery while INV-AX-31004 billed all 1,200 units (+$48,901 overbill).',
  },
  {
    id: 'email-104',
    emailCode: 'EMAIL-2026-104',
    subject: 'Response to NCR-STR-2026-0451 Quality Rejection & Replacement Batch Schedule',
    scenarioTag: 'Quality Rejection Response',
    folder: 'inbox',
    fromName: 'Claire Beaumont',
    fromEmail: 'c.beaumont@vanguardcoatings.co.uk',
    fromRole: 'Quality Assurance Director',
    toEmail: 'stuttgart-qms@apex-manufacturing.com',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    poNumber: 'PO-2026-44651',
    invoiceNumber: 'INV-VG-11824',
    caseId: 'cas-002',
    caseNumber: 'SAC-2026-0112',
    correlationChainId: 'chain-vg-quality',
    receivedAt: '2026-12-03T16:08:00Z',
    read: false,
    flagged: true,
    preview:
      'We have reviewed NCR-STR-2026-0451 covering 197 rejected TBC-coated housings on GRN-STR-88142. Plasma spray booth #2 nozzle drift identified...',
    thread: [
      {
        id: 'm-104-1',
        senderName: 'Claire Beaumont',
        senderEmail: 'c.beaumont@vanguardcoatings.co.uk',
        recipientEmail: 'stuttgart-qms@apex-manufacturing.com',
        timestamp: '2026-12-03T16:08:00Z',
        body: `Dear Dr. Weber & Elena,\n\nWe acknowledge receipt of NCR-STR-2026-0451 rejecting 197 units from GRN-STR-88142 (PO-2026-44651) for sub-spec 64µm thermal barrier coating thickness.\n\nRoot cause analysis traced the variance to plasma spray booth #2 powder feeder drift. We accept rework credit for the coating fee ($14,677 on INV-VG-11824), but we are reviewing the $112,900 customer-furnished core scrap claim under TOL-2024-0229 Sec 7.3 pending joint metallography.\n\nReplacement stripping & recoating batch of 197 units is scheduled for dispatch Dec 14.\n\nClaire Beaumont\nQuality Assurance Director`,
      },
    ],
    attachments: [
      {
        id: 'att-104-1',
        fileName: '8D_CAPA_Report_NCR-STR-2026-0451.pdf',
        fileType: 'PDF',
        sizeKb: 1120,
        extractedSummary: '8D root cause confirms booth #2 nozzle drift; supplier disputes full core replacement value.',
      },
      {
        id: 'att-104-2',
        fileName: 'Coating_Micron_Spectrometry_Log.csv',
        fileType: 'CSV',
        sizeKb: 94,
        extractedSummary: 'Batch telemetry showing coating drop from 92µm to 64µm across lot #B-442.',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote: 'Confirms root cause on 197 rejected units ($14,677 invoice hold + $112,900 disputed core scrap claim in SAC-2026-0112).',
  },
  {
    id: 'email-105',
    emailCode: 'EMAIL-2026-105',
    subject: 'Delivery Delay Alert — Monterrey Container Batch PO-2026-44962',
    scenarioTag: 'Delivery Delay',
    folder: 'inbox',
    fromName: 'Lukas Brenner',
    fromEmail: 'l.brenner@bavariafreight.de',
    fromRole: 'Key Account Logistics',
    toEmail: 'monterrey-logistics@apex-manufacturing.com',
    supplierId: 'sup-006',
    supplierName: 'Bavaria Heavy Packaging & Freight AG',
    contractId: 'ctr-006',
    contractNumber: 'LOG-2025-0104',
    poNumber: 'PO-2026-44962',
    invoiceNumber: 'INV-BV-40218',
    receivedAt: '2026-12-06T07:50:00Z',
    read: true,
    flagged: false,
    preview:
      'Port of Veracruz customs congestion has delayed 4 containers on PO-2026-44962 by 72 hours. Updated rail transfer schedule attached...',
    thread: [
      {
        id: 'm-105-1',
        senderName: 'Lukas Brenner',
        senderEmail: 'l.brenner@bavariafreight.de',
        recipientEmail: 'monterrey-logistics@apex-manufacturing.com',
        timestamp: '2026-12-06T07:50:00Z',
        body: `Monterrey Logistics Team,\n\nPlease be advised that 4 of 18 containers under PO-2026-44962 are experiencing a 72-hour customs clearance delay at Veracruz. Revised Monterrey plant gate ETA is Dec 11.\n\nWe will provide gate-in timestamps once released to substantiate any detention charges per LOG-2025-0104 Sec 6.8.\n\nLukas Brenner`,
      },
    ],
    attachments: [
      {
        id: 'att-105-1',
        fileName: 'Veracruz_Rail_Manifest_PO44962.pdf',
        fileType: 'PDF',
        sizeKb: 318,
        extractedSummary: 'Confirms 72-hour port delay; missing signed gate detention logs for Sec 6.8 compliance.',
      },
    ],
    evidenceRelation: 'Contextual Evidence',
    evidenceNote: 'Correlates with EXC-2026-0380 (detention accessorials lacking security gate timestamps).',
  },
  {
    id: 'email-106',
    emailCode: 'EMAIL-2026-106',
    subject: 'Material Shortage Advisory — Grade 5 Titanium Billet Melt Schedule (PO-2026-44888)',
    scenarioTag: 'Material Shortage',
    folder: 'inbox',
    fromName: 'Marcus Vance',
    fromEmail: 'mvance@greatlakesalloys.com',
    fromRole: 'Commercial Director',
    toEmail: 'procurement-ops@apex-manufacturing.com',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    poNumber: 'PO-2026-44888',
    invoiceNumber: 'INV-GL-62971',
    receivedAt: '2026-12-01T13:18:00Z',
    read: true,
    flagged: false,
    preview:
      'Titanium sponge allocation tightening across Q1 2027. Two replacement billets for Monterrey NCR-MTY-2026-0194 prioritized for Dec 18 melt...',
    thread: [
      {
        id: 'm-106-1',
        senderName: 'Marcus Vance',
        senderEmail: 'mvance@greatlakesalloys.com',
        recipientEmail: 'procurement-ops@apex-manufacturing.com',
        timestamp: '2026-12-01T13:18:00Z',
        body: `David,\n\nWe are alerting Apex of global aerospace-grade titanium sponge tightness affecting Q1 2027 deliveries. For the 2 billets rejected under NCR-MTY-2026-0194 (PO-2026-44888), we have reserved melt slot #441 on Dec 18.\n\nMarcus Vance`,
      },
    ],
    attachments: [],
    evidenceRelation: 'Contextual Evidence',
    evidenceNote: 'Documents supply constraint and replacement melt commitment for 2 rejected billets on GRN-MTY-51204.',
  },
  {
    id: 'email-107',
    emailCode: 'EMAIL-2026-107',
    subject: 'Replacement Material Dispatch Confirmed — Tracking & Zero-Cost Replacement Memo',
    scenarioTag: 'Replacement Dispatch',
    folder: 'inbox',
    fromName: 'Claire Beaumont',
    fromEmail: 'c.beaumont@vanguardcoatings.co.uk',
    fromRole: 'Quality Assurance Director',
    toEmail: 'stuttgart-receiving@apex-manufacturing.com',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    poNumber: 'PO-2026-44651',
    caseId: 'cas-002',
    caseNumber: 'SAC-2026-0112',
    correlationChainId: 'chain-vg-quality',
    receivedAt: '2026-12-09T07:25:00Z',
    read: false,
    flagged: false,
    preview:
      'Confirming air-freight dispatch of 197 reworked TBC turbine housings with full 94µm post-recalibration inspection certificates...',
    thread: [
      {
        id: 'm-107-1',
        senderName: 'Claire Beaumont',
        senderEmail: 'c.beaumont@vanguardcoatings.co.uk',
        recipientEmail: 'stuttgart-receiving@apex-manufacturing.com',
        timestamp: '2026-12-09T07:25:00Z',
        body: `Stuttgart Receiving & Quality,\n\n197 replacement coated housings under NCR-STR-2026-0451 have departed Coventry via DHL Freight Express (AWB 774-9920-41). Every housing passed post-recalibration coating spectrometry at 93–96µm.\n\nZero-charge replacement delivery note is attached.\n\nClaire Beaumont`,
      },
    ],
    attachments: [
      {
        id: 'att-107-1',
        fileName: 'Replacement_Dispatch_AWB_774992041.pdf',
        fileType: 'PDF',
        sizeKb: 248,
        extractedSummary: 'Confirms zero-charge replacement dispatch of 197 reworked housings; pending Stuttgart GRN verification.',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote: 'Provides CAPA remediation evidence toward SAC-2026-0112 closure once Stuttgart receiving confirms inspection.',
  },
  {
    id: 'email-108',
    emailCode: 'EMAIL-2026-108',
    subject: 'Formal Discrepancy Notice Issued — SAC-2026-0114 Alloy Surcharge Recovery ($214,000)',
    scenarioTag: 'Updated Invoice',
    folder: 'sent',
    fromName: 'David Chen',
    fromEmail: 'd.chen@apex-manufacturing.com',
    fromRole: 'North America Contract Lead',
    toEmail: 'mvance@greatlakesalloys.com',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    poNumber: 'PO-2026-44790',
    invoiceNumber: 'INV-GL-62918',
    caseId: 'cas-001',
    caseNumber: 'SAC-2026-0114',
    correlationChainId: 'chain-gl-surcharge',
    receivedAt: '2026-12-06T18:05:00Z',
    read: true,
    flagged: false,
    preview:
      'Formal contractual recovery notice for Case SAC-2026-0114 requesting $214,000 invoice offset under MSA-2023-0891 Section 6.3...',
    thread: [
      {
        id: 'm-108-1',
        senderName: 'David Chen',
        senderEmail: 'd.chen@apex-manufacturing.com',
        recipientEmail: 'mvance@greatlakesalloys.com',
        timestamp: '2026-12-06T18:05:00Z',
        body: `Marcus,\n\nAttached is our formal Supplier Assurance Case evidence pack (SAC-2026-0114) documenting $213,988 in unapproved Q4 alloy surcharges on INV-GL-62918 exceeding the MSA-2023-0891 Section 6.3 ceiling.\n\nPayment of the excess surcharge portion remains on AP hold pending credit memo issuance.\n\nDavid Chen\nNorth America Contract Lead`,
      },
    ],
    attachments: [
      {
        id: 'att-108-1',
        fileName: 'SAC-2026-0114_Evidence_Pack.pdf',
        fileType: 'PDF',
        sizeKb: 1480,
        extractedSummary: 'Compiled SCC audit pack linking MSA-2023-0891 §6.3, PO-2026-44790, GRN-DET-74105, and INV-GL-62918.',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote: 'Outbound formal recovery claim notice issued to supplier for SAC-2026-0114.',
  },
]

export const INITIAL_BUSINESS_EVENTS: BusinessEventRecord[] = [
  {
    id: 'evt-001',
    eventCode: 'EVT-2026-9041',
    eventType: 'Invoice Submitted',
    sourceSystem: 'Oracle Fusion AP',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    plant: 'Detroit Assembly (US-DET-01)',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    relatedRef: 'INV-GL-62918',
    timestamp: '2026-12-09T08:42:00Z',
    processingStatus: 'Case Triggered',
    severity: 'Critical',
    relatedCaseId: 'cas-001',
    relatedCaseNumber: 'SAC-2026-0114',
    correlationChainId: 'chain-gl-surcharge',
    summary: 'Invoice INV-GL-62918 exceeded MSA-2023-0891 Sec 6.3 alloy surcharge ceiling by $213,988 ($4,278.50 vs $3,840.00/MT).',
    payloadPreview: {
      invoiceNumber: 'INV-GL-62918',
      poNumber: 'PO-2026-44790',
      billedTotalUsd: 2087908,
      contractedTotalUsd: 1873920,
      varianceUsd: 213988,
    },
  },
  {
    id: 'evt-002',
    eventCode: 'EVT-2026-9039',
    eventType: 'Invoice Submitted',
    sourceSystem: 'Oracle Fusion AP',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    relatedRef: 'INV-RM-90441',
    timestamp: '2026-12-09T08:15:00Z',
    processingStatus: 'Action Required',
    severity: 'High',
    relatedCaseId: 'cas-003',
    relatedCaseNumber: 'SAC-2026-0109',
    correlationChainId: 'chain-rm-price',
    summary: 'Unit price mismatch detected on INV-RM-90441: billed $429.50 vs contracted $412.00 across 3,000 units (+$52,500).',
    payloadPreview: {
      invoiceNumber: 'INV-RM-90441',
      poNumber: 'PO-2026-44812',
      orderedQty: 3000,
      varianceUsd: 52500,
    },
  },
  {
    id: 'evt-003',
    eventCode: 'EVT-2026-9034',
    eventType: 'Supplier Email Received',
    sourceSystem: 'ApexMail (Exchange Sim)',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    relatedRef: 'EMAIL-2026-107',
    timestamp: '2026-12-09T07:25:00Z',
    processingStatus: 'Processed',
    severity: 'Medium',
    relatedCaseId: 'cas-002',
    relatedCaseNumber: 'SAC-2026-0112',
    correlationChainId: 'chain-vg-quality',
    summary: 'Supplier confirmed air-freight replacement dispatch of 197 reworked TBC housings (AWB 774-9920-41).',
    payloadPreview: {
      emailCode: 'EMAIL-2026-107',
      attachments: 1,
      linkedNcr: 'NCR-STR-2026-0451',
    },
  },
  {
    id: 'evt-004',
    eventCode: 'EVT-2026-9028',
    eventType: 'Quality Inspection Failed',
    sourceSystem: 'ETQ Reliance QMS',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    relatedRef: 'NCR-STR-2026-0451',
    timestamp: '2026-12-08T16:20:00Z',
    processingStatus: 'Case Triggered',
    severity: 'Critical',
    relatedCaseId: 'cas-002',
    relatedCaseNumber: 'SAC-2026-0112',
    correlationChainId: 'chain-vg-quality',
    summary: '197 of 2,400 turbine housings rejected on GRN-STR-88142 (64µm vs 90µm Annex D coating spec).',
    payloadPreview: {
      ncrCode: 'NCR-STR-2026-0451',
      grnNumber: 'GRN-STR-88142',
      rejectedQty: 197,
      claimExposureUsd: 112900,
    },
  },
  {
    id: 'evt-005',
    eventCode: 'EVT-2026-9021',
    eventType: 'Goods Receipt Recorded',
    sourceSystem: 'Manhattan WMS',
    supplierId: 'sup-007',
    supplierName: 'Apex Industrial Hydraulics Co.',
    plant: 'Detroit Assembly (US-DET-01)',
    contractId: 'ctr-007',
    contractNumber: 'BPA-2024-0673',
    relatedRef: 'GRN-DET-73992',
    timestamp: '2026-12-08T14:05:00Z',
    processingStatus: 'Case Triggered',
    severity: 'High',
    relatedCaseId: 'cas-005',
    relatedCaseNumber: 'SAC-2026-0094',
    correlationChainId: 'chain-ax-shortfall',
    summary: 'Partial delivery recorded on GRN-DET-73992: 1,020 received vs 1,200 ordered on PO-2026-44120 (-180 units).',
    payloadPreview: {
      grnNumber: 'GRN-DET-73992',
      poNumber: 'PO-2026-44120',
      orderedQty: 1200,
      receivedQty: 1020,
    },
  },
  {
    id: 'evt-006',
    eventCode: 'EVT-2026-9017',
    eventType: 'Purchase Order Created',
    sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    plant: 'Detroit Assembly (US-DET-01)',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    relatedRef: 'PO-2026-45108',
    timestamp: '2026-12-08T10:12:00Z',
    processingStatus: 'Processed',
    severity: 'Low',
    summary: 'New PO-2026-45108 validated against MSA-2024-0142 price schedule ($412.00/unit x 1,500 EA = $618,000).',
    payloadPreview: {
      poNumber: 'PO-2026-45108',
      unitPriceUsd: 412,
      orderedQty: 1500,
    },
  },
  {
    id: 'evt-007',
    eventCode: 'EVT-2026-9012',
    eventType: 'Delivery Delayed',
    sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
    supplierId: 'sup-006',
    supplierName: 'Bavaria Heavy Packaging & Freight AG',
    plant: 'Monterrey Stamping (MX-MTY-03)',
    contractId: 'ctr-006',
    contractNumber: 'LOG-2025-0104',
    relatedRef: 'PO-2026-44962',
    timestamp: '2026-12-07T19:30:00Z',
    processingStatus: 'Pending Review',
    severity: 'Medium',
    summary: '4 containers on PO-2026-44962 delayed 72h at Veracruz customs; detention proof check queued.',
    payloadPreview: {
      poNumber: 'PO-2026-44962',
      delayHours: 72,
      containersAffected: 4,
    },
  },
  {
    id: 'evt-008',
    eventCode: 'EVT-2026-9009',
    eventType: 'Payment Processed',
    sourceSystem: 'Oracle Fusion AP',
    supplierId: 'sup-008',
    supplierName: 'Deccan Castings & Forgings Pvt. Ltd.',
    plant: 'Pune Precision (IN-PNQ-04)',
    contractId: 'ctr-008',
    contractNumber: 'MSA-2025-0411',
    relatedRef: 'PAY-2026-7814',
    timestamp: '2026-12-07T17:50:00Z',
    processingStatus: 'Processed',
    severity: 'Low',
    summary: 'Auto-approved 3-way match payment $695,520 released for INV-DC-55102 (0% variance).',
    payloadPreview: {
      paymentRef: 'PAY-2026-7814',
      invoiceNumber: 'INV-DC-55102',
      amountUsd: 695520,
    },
  },
  {
    id: 'evt-009',
    eventCode: 'EVT-2026-9004',
    eventType: 'Obligation Due Approaching',
    sourceSystem: 'SCC Contract Monitor',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    relatedRef: 'MSA-2024-0142 §4.2',
    timestamp: '2026-12-07T08:00:00Z',
    processingStatus: 'Action Required',
    severity: 'High',
    relatedCaseId: 'cas-003',
    relatedCaseNumber: 'SAC-2026-0109',
    summary: 'FY26 annual 3.5% retroactive volume rebate threshold (24,000 units) crossed — $94,200 credit note due Dec 20.',
    payloadPreview: {
      clause: 'Sec 4.2 — Tiered Volume Rebate',
      ytdUnits: 25840,
      rebateDueUsd: 94200,
    },
  },
]

export const CORRELATION_CHAINS: CorrelationChain[] = [
  {
    id: 'chain-rm-price',
    chainCode: 'CORR-2026-01',
    title: 'Hydraulic Valve Manifold Unit Price Overbill (+4.25% above MSA Cap)',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    obligationRef: 'Schedule B — Fixed Unit Price Cap ($412.00, <= 1.5% tolerance)',
    obligationSummary: 'Unit pricing fixed at $412.00/EA for HM-4420-X without bilateral signed amendment.',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    poNumber: 'PO-2026-44812',
    invoiceNumber: 'INV-RM-90441',
    caseId: 'cas-003',
    caseNumber: 'SAC-2026-0109',
    financialVarianceUsd: 52500,
    evidenceCompletenessPct: 100,
    overallStatus: 'Potential Discrepancy',
    nodes: [
      {
        id: 'n-rm-1',
        stepOrder: 1,
        type: 'Contract',
        reference: 'MSA-2024-0142',
        title: 'Master Precision Machining Supply Agreement',
        sourceSystem: 'SAP Ariba CLM',
        timestamp: '2024-03-01',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'SKU', value: 'HM-4420-X' },
          { label: 'Contracted Unit Price', value: '$412.00 / EA' },
          { label: 'Max Tolerance', value: '1.50%' },
        ],
        summary: 'Executed Master Supply Agreement establishing $412.00/EA fixed unit pricing across Stuttgart & Detroit.',
        provenanceHash: 'sha256:9f84a2c1...77e2',
        route: '/contracts/ctr-001',
      },
      {
        id: 'n-rm-2',
        stepOrder: 2,
        type: 'Obligation',
        reference: 'MSA-2024-0142 §Schedule B',
        title: 'Fixed Unit Price & Written Amendment Gate',
        sourceSystem: 'SCC Obligation Registry',
        timestamp: '2026-01-10',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Activation', value: 'Verified Active' },
          { label: 'Verified By', value: 'Elena Rostova' },
        ],
        summary: 'Any price change exceeding 1.5% requires prior bilateral written contract amendment.',
        provenanceHash: 'sha256:3b21d9e0...11a9',
        route: '/contracts/ctr-001',
      },
      {
        id: 'n-rm-3',
        stepOrder: 3,
        type: 'Purchase Order',
        reference: 'PO-2026-44812',
        title: 'Call-off PO: 3,000 EA Hydraulic Valve Manifolds',
        sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
        timestamp: '2026-11-18',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Ordered Qty', value: '3,000 EA' },
          { label: 'PO Unit Price', value: '$412.00 / EA' },
          { label: 'Expected Total', value: '$1,236,000' },
        ],
        summary: 'PO issued cleanly at contracted rate of $412.00/EA totaling $1,236,000.',
        provenanceHash: 'sha256:4a12c8b0...88d1',
        route: '/erp-simulator',
      },
      {
        id: 'n-rm-4',
        stepOrder: 4,
        type: 'Goods Receipt',
        reference: 'GRN-STR-88210',
        title: 'Full Receipt Confirmed at Stuttgart Dock B-04',
        sourceSystem: 'Manhattan WMS',
        timestamp: '2026-12-04',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Received Qty', value: '3,000 EA' },
          { label: 'Accepted Qty', value: '3,000 EA' },
          { label: 'Rejected Qty', value: '0 EA' },
        ],
        summary: 'Complete shipment of 3,000 manifolds received in good condition with zero quantity variance.',
        provenanceHash: 'sha256:7d31e5f1...29c4',
        route: '/goods-assurance',
      },
      {
        id: 'n-rm-5',
        stepOrder: 5,
        type: 'Quality Inspection',
        reference: 'QA-STR-2026-1182',
        title: 'CMM Dimensional & Pressure Test Certificate',
        sourceSystem: 'ETQ Reliance QMS',
        timestamp: '2026-12-04',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Result', value: 'Passed (100%)' },
          { label: 'Inspector', value: 'Dr. Stefan Weber' },
        ],
        summary: 'All 3,000 manifolds passed 350-bar pressure testing and CMM dimensional verification.',
        provenanceHash: 'sha256:6c90f2a3...51b8',
        route: '/goods-assurance',
      },
      {
        id: 'n-rm-6',
        stepOrder: 6,
        type: 'Supplier Email',
        reference: 'EMAIL-2026-101',
        title: 'Unilateral Q4 Aluminum Energy Surcharge Request',
        sourceSystem: 'ApexMail (Exchange Sim)',
        timestamp: '2026-12-05',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Sender', value: 'Klaus Lindemann' },
          { label: 'Claimed Rate', value: '$429.50 (+4.25%)' },
        ],
        summary: 'Supplier email admits billing +$17.50/unit energy surcharge without a signed contract amendment.',
        provenanceHash: 'sha256:1e44b7d9...94f0',
        route: '/email-simulator',
      },
      {
        id: 'n-rm-7',
        stepOrder: 7,
        type: 'Invoice',
        reference: 'INV-RM-90441',
        title: 'Supplier Invoice Billed at $429.50 / EA',
        sourceSystem: 'Oracle Fusion AP',
        timestamp: '2026-12-05',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Invoiced Unit Price', value: '$429.50 / EA' },
          { label: 'Invoice Total', value: '$1,288,500' },
          { label: 'Price Variance', value: '+$52,500' },
        ],
        summary: 'Invoice overbilled by $17.50/unit across 3,000 accepted units (+$52,500). AP payment placed on hold.',
        provenanceHash: 'sha256:8a23c6e4...02a1',
        route: '/goods-assurance',
      },
      {
        id: 'n-rm-8',
        stepOrder: 8,
        type: 'Assurance Finding',
        reference: 'EXC-2026-0411',
        title: 'Deterministic Price Variance Rule Breach (+4.25% > 1.5%)',
        sourceSystem: 'SCC Assurance Engine',
        timestamp: '2026-12-05',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Rule Triggered', value: 'RULE-PRC-001' },
          { label: 'Financial Exposure', value: '$52,500' },
        ],
        summary: 'Deterministic reconciliation confirmed 3,000 x ($429.50 - $412.00) = $52,500 overbilling.',
        provenanceHash: 'sha256:5f82a1c9...38d7',
        route: '/obligations-recovery',
      },
      {
        id: 'n-rm-9',
        stepOrder: 9,
        type: 'Assurance Case',
        reference: 'SAC-2026-0109',
        title: 'RheinMetall Commercial Price & Rebate Recovery Case',
        sourceSystem: 'SCC Case Management',
        timestamp: '2026-12-05',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Case Owner', value: 'Elena Rostova' },
          { label: 'Status', value: 'Settlement Agreed' },
        ],
        summary: 'Tracked through commercial resolution and credit memo verification.',
        provenanceHash: 'sha256:2d77f9b1...66e3',
        route: '/assurance-cases/cas-003',
      },
    ],
  },
  {
    id: 'chain-gl-surcharge',
    chainCode: 'CORR-2026-02',
    title: 'Great Lakes Alloy Surcharge Ceiling Breach (+$213,988 on INV-GL-62918)',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    obligationRef: 'Sec 6.3 — Alloy Surcharge Ceiling ($3,840.00 / MT)',
    obligationSummary: 'LME alloy pass-through capped under Schedule A formula; unilateral spot surcharges prohibited.',
    plant: 'Detroit Assembly (US-DET-01)',
    poNumber: 'PO-2026-44790',
    invoiceNumber: 'INV-GL-62918',
    caseId: 'cas-001',
    caseNumber: 'SAC-2026-0114',
    financialVarianceUsd: 213988,
    evidenceCompletenessPct: 100,
    overallStatus: 'Confirmed Non-Compliance',
    nodes: [
      {
        id: 'n-gl-1',
        stepOrder: 1,
        type: 'Contract',
        reference: 'MSA-2023-0891',
        title: 'North America Specialty Alloy Supply MSA',
        sourceSystem: 'SAP Ariba CLM',
        timestamp: '2023-06-15',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Material', value: 'SS-316L-COIL' },
          { label: 'Cap Rate', value: '$3,840.00 / MT' },
        ],
        summary: 'Governs Detroit & Monterrey stainless steel coil pricing with Section 6.3 surcharge cap.',
        provenanceHash: 'sha256:1c88e0a4...99b2',
        route: '/contracts/ctr-002',
      },
      {
        id: 'n-gl-2',
        stepOrder: 2,
        type: 'Obligation',
        reference: 'MSA-2023-0891 §6.3',
        title: 'Alloy Surcharge Ceiling & Formula Enforcement',
        sourceSystem: 'SCC Obligation Registry',
        timestamp: '2026-01-05',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Formula', value: 'Schedule A LME Index' },
          { label: 'Status', value: 'Breached' },
        ],
        summary: 'Surcharges above 3.0% quarterly cap require CFO & VP Procurement written waiver.',
        provenanceHash: 'sha256:4e11b2c7...40a8',
        route: '/contracts/ctr-002',
      },
      {
        id: 'n-gl-3',
        stepOrder: 3,
        type: 'Purchase Order',
        reference: 'PO-2026-44790',
        title: 'PO for 488 MT 316L Stainless Steel Coils',
        sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
        timestamp: '2026-11-18',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Ordered Qty', value: '488 MT' },
          { label: 'PO Value', value: '$1,873,920' },
        ],
        summary: 'Issued at contracted base rate $3,840.00/MT.',
        provenanceHash: 'sha256:6b72d4e9...12f3',
        route: '/erp-simulator',
      },
      {
        id: 'n-gl-4',
        stepOrder: 4,
        type: 'Goods Receipt',
        reference: 'GRN-DET-74105',
        title: '488 MT Received & Accepted at Detroit Dock A-12',
        sourceSystem: 'Manhattan WMS',
        timestamp: '2026-12-03',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Accepted Qty', value: '488 MT' },
          { label: 'Mill Cert', value: 'MTC-GL-2026-8834' },
        ],
        summary: 'Full weight verified on receiving scales with ASTM A240 compliance.',
        provenanceHash: 'sha256:8f41c3a1...74e5',
        route: '/goods-assurance',
      },
      {
        id: 'n-gl-5',
        stepOrder: 5,
        type: 'Supplier Email',
        reference: 'EMAIL-2026-102',
        title: 'Supplier Surcharge Pass-Through Notice',
        sourceSystem: 'ApexMail (Exchange Sim)',
        timestamp: '2026-12-04',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'From', value: 'Marcus Vance' },
          { label: 'Surcharge Added', value: '+$438.50 / MT' },
        ],
        summary: 'Supplier unilaterally passed spot nickel increases without waiver.',
        provenanceHash: 'sha256:9d12a7f6...28c0',
        route: '/email-simulator',
      },
      {
        id: 'n-gl-6',
        stepOrder: 6,
        type: 'Invoice',
        reference: 'INV-GL-62918',
        title: 'Overbilled Invoice ($2,087,908 vs $1,873,920)',
        sourceSystem: 'Oracle Fusion AP',
        timestamp: '2026-12-04',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Invoice Total', value: '$2,087,908' },
          { label: 'Overbill Variance', value: '+$213,988' },
          { label: 'AP Status', value: 'Payment Held' },
        ],
        summary: 'AP payment hold automatically applied to protect $213,988 excess surcharge.',
        provenanceHash: 'sha256:3a55f8b2...81d9',
        route: '/goods-assurance',
      },
      {
        id: 'n-gl-7',
        stepOrder: 7,
        type: 'Assurance Case',
        reference: 'SAC-2026-0114',
        title: 'Q4 Unapproved Alloy Surcharge Cap Breach Recovery',
        sourceSystem: 'SCC Case Management',
        timestamp: '2026-12-06',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Claim Amount', value: '$214,000' },
          { label: 'Stage', value: 'Issued to Supplier' },
        ],
        summary: 'Formal recovery demand issued to Great Lakes VP Finance with complete evidence bundle.',
        provenanceHash: 'sha256:7e66b1d4...53a2',
        route: '/assurance-cases/cas-001',
      },
    ],
  },
  {
    id: 'chain-vg-quality',
    chainCode: 'CORR-2026-03',
    title: 'Vanguard TBC Coating Quality Failure (197 Rejected Units & Core Scrap)',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    obligationRef: 'Sec 7.3 — Rework & Scrap Liability / Annex D (90µm Spec)',
    obligationSummary: 'Coating thickness must meet 90µm ± 5µm; supplier bears rework and damaged customer core scrap cost.',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    poNumber: 'PO-2026-44651',
    invoiceNumber: 'INV-VG-11824',
    caseId: 'cas-002',
    caseNumber: 'SAC-2026-0112',
    financialVarianceUsd: 112900,
    evidenceCompletenessPct: 92,
    overallStatus: 'Potential Discrepancy',
    nodes: [
      {
        id: 'n-vg-1',
        stepOrder: 1,
        type: 'Contract',
        reference: 'TOL-2024-0229',
        title: 'Thermal Barrier Coating Tolling Agreement',
        sourceSystem: 'SAP Ariba CLM',
        timestamp: '2024-05-01',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Coating Fee', value: '$74.50 / EA' },
          { label: 'Spec', value: '90µm Annex D' },
        ],
        summary: 'Establishes strict coating micron tolerance and full supplier liability for scrapped cores.',
        provenanceHash: 'sha256:2b44d1e8...33c7',
        route: '/contracts/ctr-005',
      },
      {
        id: 'n-vg-2',
        stepOrder: 2,
        type: 'Purchase Order',
        reference: 'PO-2026-44651',
        title: 'Tolling PO: 2,400 Turbine Housings',
        sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
        timestamp: '2026-11-18',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Ordered Qty', value: '2,400 EA' },
          { label: 'PO Total', value: '$178,800' },
        ],
        summary: 'Issued for plasma-sprayed thermal barrier coating.',
        provenanceHash: 'sha256:5c91e3a7...61b4',
        route: '/erp-simulator',
      },
      {
        id: 'n-vg-3',
        stepOrder: 3,
        type: 'Goods Receipt',
        reference: 'GRN-STR-88142',
        title: '2,203 Accepted / 197 Quarantined at Stuttgart',
        sourceSystem: 'Manhattan WMS',
        timestamp: '2026-12-01',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Accepted', value: '2,203 EA' },
          { label: 'Rejected', value: '197 EA' },
        ],
        summary: '197 housings segregated to quality hold quarantine cage.',
        provenanceHash: 'sha256:9a30f6c2...44d8',
        route: '/goods-assurance',
      },
      {
        id: 'n-vg-4',
        stepOrder: 4,
        type: 'Quality Inspection',
        reference: 'NCR-STR-2026-0451',
        title: 'Failed Micron Spectrometry (64µm vs 90µm)',
        sourceSystem: 'ETQ Reliance QMS',
        timestamp: '2026-12-01',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Measured', value: '64µm' },
          { label: 'Spec Min', value: '90µm' },
        ],
        summary: 'Formal Non-Conformance Report rejecting 197 units for under-thickness thermal coating.',
        provenanceHash: 'sha256:4d78a2b5...19e6',
        route: '/goods-assurance',
      },
      {
        id: 'n-vg-5',
        stepOrder: 5,
        type: 'Supplier Email',
        reference: 'EMAIL-2026-104',
        title: '8D CAPA Admission & Replacement Dispatch (EMAIL-2026-107)',
        sourceSystem: 'ApexMail (Exchange Sim)',
        timestamp: '2026-12-03',
        verificationStatus: 'Pending Verification',
        alignment: 'Contextual',
        keyMetrics: [
          { label: 'Root Cause', value: 'Booth #2 Nozzle Drift' },
          { label: 'Replacement', value: '197 units in transit' },
        ],
        summary: 'Supplier admits coating failure and shipped replacement batch, but disputes full core scrap valuation.',
        provenanceHash: 'sha256:6f22c9d1...85a3',
        route: '/email-simulator',
      },
      {
        id: 'n-vg-6',
        stepOrder: 6,
        type: 'Invoice',
        reference: 'INV-VG-11824',
        title: 'Full 2,400-Unit Invoice Placed on Quality Hold',
        sourceSystem: 'Oracle Fusion AP',
        timestamp: '2026-12-02',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Billed', value: '$178,800' },
          { label: 'Accepted Value', value: '$164,123' },
          { label: 'Invoice Hold', value: '$14,677' },
        ],
        summary: 'Invoice billed rejected quantity; $14,677 deducted pending rework verification.',
        provenanceHash: 'sha256:8b14e7f0...72c9',
        route: '/goods-assurance',
      },
      {
        id: 'n-vg-7',
        stepOrder: 7,
        type: 'Assurance Case',
        reference: 'SAC-2026-0112',
        title: 'Stuttgart TBC Coating Failure — Core Replacement Claim',
        sourceSystem: 'SCC Case Management',
        timestamp: '2026-11-29',
        verificationStatus: 'Disputed',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Claim', value: '$112,900' },
          { label: 'Agreed Partial', value: '$64,000' },
        ],
        summary: 'In active technical dispute resolution; replacement delivery awaiting Stuttgart incoming QMS check.',
        provenanceHash: 'sha256:1a99d3b8...04f1',
        route: '/assurance-cases/cas-002',
      },
    ],
  },
  {
    id: 'chain-ax-shortfall',
    chainCode: 'CORR-2026-04',
    title: 'Apex Hydraulics Partial Delivery Overbill (180-Unit Shortfall)',
    supplierId: 'sup-007',
    supplierName: 'Apex Industrial Hydraulics Co.',
    contractId: 'ctr-007',
    contractNumber: 'BPA-2024-0673',
    obligationRef: 'Sec 3.4 — Exact Accepted Quantity Billing',
    obligationSummary: 'Supplier may invoice strictly against WMS-confirmed received and QMS-accepted quantities.',
    plant: 'Detroit Assembly (US-DET-01)',
    poNumber: 'PO-2026-44120',
    invoiceNumber: 'INV-AX-31004',
    caseId: 'cas-005',
    caseNumber: 'SAC-2026-0094',
    financialVarianceUsd: 48901,
    evidenceCompletenessPct: 100,
    overallStatus: 'Confirmed Non-Compliance',
    nodes: [
      {
        id: 'n-ax-1',
        stepOrder: 1,
        type: 'Contract',
        reference: 'BPA-2024-0673',
        title: 'Blanket Hydraulic Valves Purchase Agreement',
        sourceSystem: 'SAP Ariba CLM',
        timestamp: '2024-07-01',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'SKU', value: 'HV-9020-PR' },
          { label: 'Unit Rate', value: '$271.67 / EA' },
        ],
        summary: 'Mandates exact-quantity billing matched to Detroit WMS goods receipts.',
        provenanceHash: 'sha256:5d21a8e4...11c0',
        route: '/contracts/ctr-007',
      },
      {
        id: 'n-ax-2',
        stepOrder: 2,
        type: 'Purchase Order',
        reference: 'PO-2026-44120',
        title: 'PO for 1,200 Relief Valve Assemblies',
        sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
        timestamp: '2026-11-18',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Ordered', value: '1,200 EA' },
          { label: 'PO Total', value: '$326,004' },
        ],
        summary: 'Standard replenishment order for Detroit Assembly Line 2.',
        provenanceHash: 'sha256:7b34c9f2...20d1',
        route: '/erp-simulator',
      },
      {
        id: 'n-ax-3',
        stepOrder: 3,
        type: 'Goods Receipt',
        reference: 'GRN-DET-73992',
        title: 'Partial Receipt: 1,020 EA Received (-180 Short)',
        sourceSystem: 'Manhattan WMS',
        timestamp: '2026-12-02',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Received', value: '1,020 EA' },
          { label: 'Shortfall', value: '-180 EA (15%)' },
        ],
        summary: 'Receiving dock confirmed 1,020 units delivered across 17 pallets.',
        provenanceHash: 'sha256:8e45a1d3...32f4',
        route: '/goods-assurance',
      },
      {
        id: 'n-ax-4',
        stepOrder: 4,
        type: 'Supplier Email',
        reference: 'EMAIL-2026-103',
        title: 'Supplier Partial Dispatch & Billing Error Admission',
        sourceSystem: 'ApexMail (Exchange Sim)',
        timestamp: '2026-12-02',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Confirmed Shipped', value: '1,020 EA' },
          { label: 'Backorder ETA', value: '2026-12-19' },
        ],
        summary: 'Supplier confirmed automated billing error and agreed to $48,901 shortfall hold.',
        provenanceHash: 'sha256:3c67b8e1...48a2',
        route: '/email-simulator',
      },
      {
        id: 'n-ax-5',
        stepOrder: 5,
        type: 'Invoice',
        reference: 'INV-AX-31004',
        title: 'Overbilled for Full 1,200 Units ($326,004 vs $277,103)',
        sourceSystem: 'Oracle Fusion AP',
        timestamp: '2026-12-02',
        verificationStatus: 'Verified',
        alignment: 'Contradicts',
        keyMetrics: [
          { label: 'Billed', value: '$326,004' },
          { label: 'Payable', value: '$277,103' },
          { label: 'Shortfall Overbill', value: '+$48,901' },
        ],
        summary: 'Shortfall balance held cleanly prior to AP disbursement.',
        provenanceHash: 'sha256:9f78d2c4...55b7',
        route: '/goods-assurance',
      },
      {
        id: 'n-ax-6',
        stepOrder: 6,
        type: 'Assurance Case',
        reference: 'SAC-2026-0094',
        title: 'Hydraulic Valve Short-Shipment Recovery Case',
        sourceSystem: 'SCC Case Management',
        timestamp: '2026-12-02',
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Owner', value: 'David Chen' },
          { label: 'Outcome', value: 'Closed - Recovered' },
        ],
        summary: 'Credit note applied against AP batch with full documentary provenance.',
        provenanceHash: 'sha256:2e89f4a6...67c8',
        route: '/assurance-cases/cas-005',
      },
    ],
  },
]

function createInitialState(): WorkspaceDemoState {
  const erp = buildInitialErpData()
  return {
    ...erp,
    emails: INITIAL_SIMULATED_EMAILS,
    events: INITIAL_BUSINESS_EVENTS,
  }
}

class WorkspaceDemoStore {
  private state: WorkspaceDemoState
  private listeners = new Set<() => void>()

  constructor() {
    this.state = this.loadState()
  }

  private loadState(): WorkspaceDemoState {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as WorkspaceDemoState
        if (parsed.erpPurchaseOrders && parsed.emails && parsed.events) {
          return parsed
        }
      }
    } catch {
      // Fall back cleanly to fresh seed state
    }
    return createInitialState()
  }

  private persist(): void {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(this.state))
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

  getSnapshot(): WorkspaceDemoState {
    return this.state
  }

  resetDemoState(): void {
    this.state = createInitialState()
    this.persist()
  }

  // ── ERP Simulator Mutations (automatically emit live SCC Business Events) ──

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
          uom: 'EA',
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
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: 'Purchase Order Created',
          sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
          supplierId: newPo.supplierId,
          supplierName: newPo.supplierName,
          plant: newPo.plant,
          contractId: newPo.contractId,
          contractNumber: newPo.contractNumber,
          relatedRef: poNum,
          timestamp: nowIso,
          processingStatus: 'Processed',
          severity: 'Low',
          summary: `ERP Simulator emitted new PO ${poNum} (${input.orderedQty} x $${input.unitPriceUsd} = $${total.toLocaleString()}).`,
          payloadPreview: {
            poNumber: poNum,
            sku: input.materialSku,
            orderedQty: input.orderedQty,
            unitPriceUsd: input.unitPriceUsd,
          },
        },
        ...this.state.events,
      ],
    }
    this.persist()
    return newPo
  }

  updatePoStatus(poId: string, status: ErpPoStatus): void {
    const target = this.state.erpPurchaseOrders.find((p) => p.id === poId)
    if (!target) return
    const nowIso = new Date().toISOString()

    this.state = {
      ...this.state,
      erpPurchaseOrders: this.state.erpPurchaseOrders.map((p) =>
        p.id === poId ? { ...p, status } : p
      ),
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: status === 'Delayed' ? 'Delivery Delayed' : 'Purchase Order Updated',
          sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
          supplierId: target.supplierId,
          supplierName: target.supplierName,
          plant: target.plant,
          contractId: target.contractId,
          contractNumber: target.contractNumber,
          relatedRef: target.poNumber,
          timestamp: nowIso,
          processingStatus: status === 'Delayed' ? 'Action Required' : 'Processed',
          severity: status === 'Delayed' ? 'High' : 'Low',
          summary: `PO ${target.poNumber} status updated to "${status}" in ERP Simulator.`,
          payloadPreview: { poNumber: target.poNumber, newStatus: status },
        },
        ...this.state.events,
      ],
    }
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
    const isShort = input.receivedQty < po.orderedQty
    const hasReject = input.rejectedQty > 0

    const newGrn: ErpGoodsReceipt = {
      id: `erp-grn-${Date.now()}`,
      grnNumber: grnNum,
      poNumber: po.poNumber,
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      plant: po.plant,
      materialSku: po.materialSku,
      receivedQty: input.receivedQty,
      acceptedQty: input.acceptedQty,
      rejectedQty: input.rejectedQty,
      receiptDate: nowIso.slice(0, 10),
      inspectionStatus: hasReject ? 'Quality Hold' : 'Passed',
      warehouseDock: input.warehouseDock,
    }

    this.state = {
      ...this.state,
      erpGoodsReceipts: [newGrn, ...this.state.erpGoodsReceipts],
      erpPurchaseOrders: this.state.erpPurchaseOrders.map((p) =>
        p.poNumber === po.poNumber
          ? {
              ...p,
              status: isShort ? 'Partially Delivered' : 'Delivered',
              lineItems: p.lineItems.map((li) => ({ ...li, receivedQty: input.receivedQty })),
            }
          : p
      ),
      erpTransactions: [
        {
          id: `txn-${Date.now()}`,
          timestamp: nowIso,
          txnCode: `ERP-TXN-${9950 + this.state.erpTransactions.length}`,
          module: 'GRN',
          reference: grnNum,
          supplierName: po.supplierName,
          plant: po.plant,
          amountUsd: Math.round(input.acceptedQty * po.unitPriceUsd),
          summary: `Recorded ${grnNum} for ${po.poNumber}: ${input.receivedQty} rec / ${input.acceptedQty} acc / ${input.rejectedQty} rej.`,
          emittedToScc: true,
        },
        ...this.state.erpTransactions,
      ],
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: hasReject ? 'Quality Inspection Failed' : 'Goods Receipt Recorded',
          sourceSystem: 'Manhattan WMS',
          supplierId: po.supplierId,
          supplierName: po.supplierName,
          plant: po.plant,
          contractId: po.contractId,
          contractNumber: po.contractNumber,
          relatedRef: grnNum,
          timestamp: nowIso,
          processingStatus: hasReject || isShort ? 'Action Required' : 'Processed',
          severity: hasReject ? 'High' : isShort ? 'Medium' : 'Low',
          summary: `GRN ${grnNum} posted against ${po.poNumber} (${input.acceptedQty} accepted, ${input.rejectedQty} rejected).`,
          payloadPreview: {
            grnNumber: grnNum,
            poNumber: po.poNumber,
            receivedQty: input.receivedQty,
            rejectedQty: input.rejectedQty,
          },
        },
        ...this.state.events,
      ],
    }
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
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: failed ? 'Quality Inspection Failed' : 'Goods Receipt Recorded',
          sourceSystem: 'ETQ Reliance QMS',
          supplierId: grn.supplierId,
          supplierName: grn.supplierName,
          plant: grn.plant,
          relatedRef: inspNum,
          timestamp: nowIso,
          processingStatus: failed ? 'Case Triggered' : 'Processed',
          severity: failed ? 'Critical' : 'Low',
          summary: `Quality record ${inspNum} on ${grn.grnNumber}: ${input.rejectedQty} rejected (${input.defectSummary}).`,
          payloadPreview: {
            inspectionNumber: inspNum,
            grnNumber: grn.grnNumber,
            rejectedQty: input.rejectedQty,
          },
        },
        ...this.state.events,
      ],
    }
    this.persist()
    return rec
  }

  createInvoice(input: { poNumber: string; invoiceAmountUsd: number }): ErpInvoice | null {
    const po = this.state.erpPurchaseOrders.find((p) => p.poNumber === input.poNumber)
    if (!po) return null
    const grn = this.state.erpGoodsReceipts.find((g) => g.poNumber === po.poNumber)
    const nowIso = new Date().toISOString()
    const invNum = `INV-SIM-${91000 + this.state.erpInvoices.length}`
    const contracted = grn ? Math.round(grn.acceptedQty * po.unitPriceUsd) : po.totalAmountUsd
    const variance = Math.round(input.invoiceAmountUsd - contracted)
    const taxUsd = Math.round(input.invoiceAmountUsd * 0.08)
    const status =
      variance > 0
        ? grn && grn.rejectedQty > 0
          ? 'Quality Hold'
          : 'Price Variance'
        : 'Matched'

    const newInv: ErpInvoice = {
      id: `erp-inv-${Date.now()}`,
      invoiceNumber: invNum,
      poNumber: po.poNumber,
      grnNumber: grn?.grnNumber,
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      contractNumber: po.contractNumber,
      invoiceDate: nowIso.slice(0, 10),
      dueDate: '2027-01-30',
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
          id: `txn-${Date.now()}`,
          timestamp: nowIso,
          txnCode: `ERP-TXN-${9950 + this.state.erpTransactions.length}`,
          module: 'AP Invoice',
          reference: invNum,
          supplierName: po.supplierName,
          plant: po.plant,
          amountUsd: input.invoiceAmountUsd,
          summary: `Submitted ${invNum} ($${input.invoiceAmountUsd.toLocaleString()}) vs contracted $${contracted.toLocaleString()} (${status}).`,
          emittedToScc: true,
        },
        ...this.state.erpTransactions,
      ],
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: 'Invoice Submitted',
          sourceSystem: 'Oracle Fusion AP',
          supplierId: po.supplierId,
          supplierName: po.supplierName,
          plant: po.plant,
          contractId: po.contractId,
          contractNumber: po.contractNumber,
          relatedRef: invNum,
          timestamp: nowIso,
          processingStatus: variance > 0 ? 'Action Required' : 'Processed',
          severity: variance > 25000 ? 'Critical' : variance > 0 ? 'High' : 'Low',
          summary: `Invoice ${invNum} submitted for ${po.poNumber} with variance $${Math.max(0, variance).toLocaleString()} (${status}).`,
          payloadPreview: {
            invoiceNumber: invNum,
            poNumber: po.poNumber,
            invoiceAmountUsd: input.invoiceAmountUsd,
            varianceUsd: Math.max(0, variance),
          },
        },
        ...this.state.events,
      ],
    }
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
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: 'Payment Processed',
          sourceSystem: 'Oracle Fusion AP',
          supplierId: inv.supplierId,
          supplierName: inv.supplierName,
          plant: 'Global Treasury',
          contractNumber: inv.contractNumber,
          relatedRef: inv.invoiceNumber,
          timestamp: nowIso,
          processingStatus: 'Processed',
          severity: 'Low',
          summary: `Payment status for ${inv.invoiceNumber} updated to "${nextStatus}".`,
          payloadPreview: { invoiceNumber: inv.invoiceNumber, paymentStatus: nextStatus },
        },
        ...this.state.events,
      ],
    }
    this.persist()
  }

  // ── Email Simulator Mutations ─────────────────────────────────────────────

  markEmailRead(emailId: string): void {
    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) => (e.id === emailId ? { ...e, read: true } : e)),
    }
    this.persist()
  }

  toggleEmailFlag(emailId: string): void {
    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) => (e.id === emailId ? { ...e, flagged: !e.flagged } : e)),
    }
    this.persist()
  }

  archiveEmail(emailId: string): void {
    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) =>
        e.id === emailId ? { ...e, folder: e.folder === 'archived' ? 'inbox' : 'archived' } : e
      ),
    }
    this.persist()
  }

  replyToEmail(emailId: string, body: string, senderName: string, senderEmail: string): void {
    const email = this.state.emails.find((e) => e.id === emailId)
    if (!email || !body.trim()) return
    const nowIso = new Date().toISOString()

    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) =>
        e.id === emailId
          ? {
              ...e,
              read: true,
              thread: [
                ...e.thread,
                {
                  id: `msg-${Date.now()}`,
                  senderName,
                  senderEmail,
                  recipientEmail: e.fromEmail,
                  timestamp: nowIso,
                  body: body.trim(),
                },
              ],
            }
          : e
      ),
      events: [
        {
          id: `evt-${Date.now()}`,
          eventCode: `EVT-2026-${9100 + this.state.events.length}`,
          eventType: 'Supplier Email Received',
          sourceSystem: 'ApexMail (Exchange Sim)',
          supplierId: email.supplierId,
          supplierName: email.supplierName,
          plant: 'Procurement Desk',
          contractId: email.contractId,
          contractNumber: email.contractNumber,
          relatedRef: email.emailCode,
          timestamp: nowIso,
          processingStatus: 'Processed',
          severity: 'Low',
          relatedCaseId: email.caseId,
          relatedCaseNumber: email.caseNumber,
          correlationChainId: email.correlationChainId,
          summary: `Recorded supplier communication reply on thread ${email.emailCode} (${email.subject}).`,
          payloadPreview: { emailCode: email.emailCode, contractNumber: email.contractNumber },
        },
        ...this.state.events,
      ],
    }
    this.persist()
  }
}

export const workspaceDemoStore = new WorkspaceDemoStore()
