import {
  INITIAL_ASSURANCE_CASES,
  INITIAL_CONTRACTS,
  INITIAL_EXCEPTIONS,
  INITIAL_GOODS_RECEIPTS,
  INITIAL_SUPPLIERS,
  RECOVERY_CLAIMS,
} from '@/mocks/manufacturingData'
import { sccSourceAdapter } from '@/integrations/sccSourceAdapter'
import { formatCurrency } from '@/domain/formatters'
import type {
  AiAgentExecutionMeta,
  AiChatMessage,
  AiCitation,
  AiComparisonRow,
  AiConversation,
  AiStructuredBlock,
  AiToolTraceStep,
  SccAgentId,
  SccSpecialistAgentId,
} from '@/types/platformWorkspaces'

export interface SccAgentDescriptor {
  id: SccAgentId
  name: string
  shortLabel: string
  role: string
  controlledTools: string[]
}

export const SCC_SPECIALIZED_AGENTS: SccAgentDescriptor[] = [
  {
    id: 'auto',
    name: 'Auto-Route (SCC Orchestrator)',
    shortLabel: 'Auto-Route',
    role: 'Selects the specialized SCC agent by intent & entity scope',
    controlledTools: ['Read-Only Source Adapters', 'Deterministic Rule Engine'],
  },
  {
    id: 'obligation',
    name: 'Obligation Intelligence Agent',
    shortLabel: 'Obligation Agent',
    role: 'Contract clauses, pricing schedules, SLAs & obligation verification',
    controlledTools: ['CLM Contract Reader', 'DMS Checksum Verifier', 'Obligation Matrix'],
  },
  {
    id: 'invoice-audit',
    name: '4-Way Invoice Audit Agent',
    shortLabel: 'Invoice Audit Agent',
    role: 'Contract vs PO vs GRN vs Invoice deterministic variance checks',
    controlledTools: ['ERP PO/AP Reader', 'WMS GRN Matcher', 'Deterministic Variance Calc'],
  },
  {
    id: 'quality-delivery',
    name: 'Quality & Delivery Agent',
    shortLabel: 'Quality & Delivery',
    role: 'QMS NCR holds, partial shipments, OTD deviations & supplier emails',
    controlledTools: ['QMS Lot & NCR Reader', 'WMS Receiving Log', 'Mail Evidence Reader'],
  },
  {
    id: 'recovery-case',
    name: 'Recovery & Case Agent',
    shortLabel: 'Recovery & Case',
    role: 'Assurance case dossiers, commercial claims, AP offsets & closure gates',
    controlledTools: ['Case Lifecycle Reader', 'Recovery Claim Ledger', 'Audit Provenance Check'],
  },
]

function buildAgentMeta(
  agentId: SccSpecialistAgentId,
  routingMode: 'Auto-Routed' | 'User-Selected',
  toolTrace: AiToolTraceStep[]
): AiAgentExecutionMeta {
  const descriptor = SCC_SPECIALIZED_AGENTS.find((a) => a.id === agentId)!
  return {
    agentId,
    agentName: descriptor.name,
    agentRole: descriptor.role,
    routingMode,
    isSimulated: true,
    toolTrace,
  }
}

export interface AiContextHint {
  entityType?: 'supplier' | 'contract' | 'case'
  entityId?: string
}

export const SUGGESTED_AI_QUESTIONS: Array<{
  label: string
  category: AiConversation['category']
  prompt: string
}> = [
  {
    label: 'Price discrepancies above contract',
    category: 'Price Variance',
    prompt: 'Show purchase orders where invoiced prices exceed contracted prices.',
  },
  {
    label: 'Total financial exposure',
    category: 'Exposure & Obligations',
    prompt: 'What is the total potential financial exposure across all active suppliers?',
  },
  {
    label: 'Investigate PO-2026-44812',
    category: 'Price Variance',
    prompt: 'Investigate the discrepancy in PO-2026-44812 and find supporting emails.',
  },
  {
    label: 'Quality rejection invoice holds',
    category: 'Quality',
    prompt: 'Which invoices are pending due to quality rejection?',
  },
  {
    label: 'Complete ordered quantity check',
    category: 'Delivery & Quantity',
    prompt: 'Did Apex Industrial Hydraulics deliver the complete ordered quantity on PO-2026-44120?',
  },
  {
    label: 'Delayed deliveries across plants',
    category: 'Delivery & Quantity',
    prompt: 'Find delayed deliveries and repeated delivery risks across all manufacturing plants.',
  },
  {
    label: 'Great Lakes contractual obligations',
    category: 'Exposure & Obligations',
    prompt: 'Summarize the contractual obligations and active violations of Great Lakes Specialty Alloys.',
  },
  {
    label: 'Potential contractual violations',
    category: 'General',
    prompt: 'Which suppliers have potential contractual violations requiring immediate action?',
  },
]

function buildPriceDiscrepancyBlock(): AiStructuredBlock {
  const rm = INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === 'PO-2026-44812')!
  const gl = INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === 'PO-2026-44790')!
  const glTi = INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === 'PO-2026-44888')!
  const totalPriceVar = rm.varianceUsd + gl.varianceUsd + glTi.varianceUsd

  return {
    executiveSummary:
      'Detected 3 purchase orders where invoiced unit prices or alloy surcharges exceed executed contract schedules. Total combined billing overcharge across Detroit, Stuttgart, and Monterrey is ' +
      formatCurrency(totalPriceVar) +
      '.',
    status: 'Potential Discrepancy',
    confidencePct: 97,
    evidenceCompletenessPct: 100,
    supplier: {
      id: gl.supplierId,
      name: gl.supplierName,
      code: 'SUP-US-2088',
      plant: gl.plant,
    },
    contract: {
      id: gl.contractId,
      number: gl.contractNumber,
      obligationClause: 'Sec 6.3 & MSA-2024-0142 Schedule B',
      obligationTitle: 'Fixed Unit Pricing & Alloy Surcharge Ceiling',
    },
    financialImpact: {
      amountUsd: totalPriceVar,
      label: 'Combined Price & Surcharge Overbilling Variance',
      calculationNote:
        'Deterministic 3-way match: INV-GL-62918 (+$213,988) + INV-RM-90441 (+$52,500) + INV-GL-62971 (+$70,080 quality & price).',
    },
    keyFindings: [
      'Great Lakes Specialty Alloys billed $4,278.50/MT vs $3,840.00/MT contracted on PO-2026-44790 (488 MT) — +$213,988 unapproved alloy surcharge.',
      'RheinMetall Precision Systems billed $429.50/EA vs $412.00/EA contracted on PO-2026-44812 (3,000 EA) — +$52,500 unilateral energy surcharge.',
      'Great Lakes billed $27,120/BAR vs $26,400/BAR plus 2 rejected titanium billets on PO-2026-44888 — +$70,080 combined variance.',
    ],
    expectedVsActual: [
      {
        label: 'PO-2026-44790 (SS-316L-COIL)',
        expected: '488 MT @ $3,840.00 ($1,873,920)',
        actual: '488 MT @ $4,278.50 ($2,087,908)',
        variance: '+$213,988',
        status: 'Unapproved Surcharge',
      },
      {
        label: 'PO-2026-44812 (HM-4420-X)',
        expected: '3,000 EA @ $412.00 ($1,236,000)',
        actual: '3,000 EA @ $429.50 ($1,288,500)',
        variance: '+$52,500',
        status: 'Price Variance',
      },
      {
        label: 'PO-2026-44888 (TI-6AL4V-BAR)',
        expected: '22 Acc @ $26,400 ($580,800)',
        actual: '24 Billed @ $27,120 ($650,880)',
        variance: '+$70,080',
        status: 'Quality Hold',
      },
    ],
    citations: [
      {
        id: 'cit-1',
        type: 'Contract',
        reference: 'MSA-2023-0891 §6.3',
        sourceSystem: 'SAP Ariba CLM',
        excerpt: 'Alloy surcharge pass-through strictly capped at Schedule A LME formula ($3,840.00/MT ceiling).',
        verified: true,
        route: '/contracts/ctr-002',
      },
      {
        id: 'cit-2',
        type: 'Invoice',
        reference: 'INV-GL-62918',
        sourceSystem: 'Oracle Fusion AP',
        excerpt: 'Billed $2,087,908 against GRN-DET-74105 (488 MT). Payment placed on AP hold.',
        verified: true,
        route: '/goods-assurance',
      },
      {
        id: 'cit-3',
        type: 'Email',
        reference: 'EMAIL-2026-102',
        sourceSystem: 'ApexMail (Exchange Sim)',
        excerpt: 'Marcus Vance applied $438.50/MT spot nickel surcharge without written waiver.',
        verified: true,
        route: '/email-simulator',
      },
      {
        id: 'cit-4',
        type: 'Assurance Case',
        reference: 'SAC-2026-0114',
        sourceSystem: 'SCC Case Management',
        excerpt: 'Active recovery claim ($214,000) issued to Great Lakes VP Finance.',
        verified: true,
        route: '/assurance-cases/cas-001',
      },
    ],
    recommendedAction:
      'Maintain AP payment holds on INV-GL-62918 and INV-RM-90441; escalate SAC-2026-0114 commercial recovery call and request credit memo for PO-2026-44812.',
    relatedRefs: {
      caseId: 'cas-001',
      caseNumber: 'SAC-2026-0114',
      poNumber: 'PO-2026-44790',
      invoiceNumber: 'INV-GL-62918',
      correlationChainId: 'chain-gl-surcharge',
      emailId: 'email-102',
    },
    followUpQuestions: [
      'Investigate the discrepancy in PO-2026-44812 and find supporting emails.',
      'Which invoices are pending due to quality rejection?',
      'What is the total potential financial exposure across all active suppliers?',
    ],
  }
}

function buildPo44812Block(): AiStructuredBlock {
  const rm = INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === 'PO-2026-44812')!
  return {
    executiveSummary:
      'Investigation of PO-2026-44812 (RheinMetall Precision Systems GmbH) confirms full delivery and quality acceptance of 3,000 HM-4420-X hydraulic valve manifolds, but Invoice INV-RM-90441 was billed at $429.50/EA instead of the contracted $412.00/EA (+4.25%), creating a $52,500 price variance.',
    status: 'Potential Discrepancy',
    confidencePct: 98,
    evidenceCompletenessPct: 100,
    supplier: {
      id: rm.supplierId,
      name: rm.supplierName,
      code: 'SUP-DE-1042',
      plant: rm.plant,
    },
    contract: {
      id: rm.contractId,
      number: rm.contractNumber,
      obligationClause: 'Schedule B — Fixed Unit Price Cap',
      obligationTitle: 'HM-4420-X Unit Price ($412.00/EA, <= 1.5% variance tolerance)',
    },
    financialImpact: {
      amountUsd: rm.varianceUsd,
      label: 'Potential Unit Price Overbilling',
      calculationNote: '3,000 accepted units × ($429.50 invoiced − $412.00 contracted) = $52,500.00.',
    },
    keyFindings: [
      'Delivery & Quality verified: GRN-STR-88210 confirmed 3,000/3,000 accepted units with QA-STR-2026-1182 passing 100%.',
      'Email EMAIL-2026-101 from Klaus Lindemann confirms the +$17.50/EA energy surcharge was billed unilaterally without an executed MSA amendment.',
      'Elena Rostova replied on Dec 5 formally rejecting the unapproved rate and requesting a credit note at $412.00/EA.',
    ],
    expectedVsActual: [
      {
        label: 'Quantity Delivered & Accepted',
        expected: '3,000 EA',
        actual: '3,000 EA (GRN-STR-88210)',
        variance: '0 EA',
        status: 'Matched',
      },
      {
        label: 'Unit Price (HM-4420-X)',
        expected: '$412.00 / EA (MSA-2024-0142)',
        actual: '$429.50 / EA (INV-RM-90441)',
        variance: '+$17.50 (+4.25%)',
        status: 'Price Variance',
      },
      {
        label: 'Invoice Total',
        expected: '$1,236,000',
        actual: '$1,288,500',
        variance: '+$52,500',
        status: 'Price Variance',
      },
    ],
    citations: [
      {
        id: 'c-44812-1',
        type: 'Contract',
        reference: 'MSA-2024-0142 Schedule B',
        sourceSystem: 'SAP Ariba CLM',
        excerpt: 'Fixed unit price $412.00/EA for HM-4420-X. Max variance 1.5% without bilateral amendment.',
        verified: true,
        route: '/contracts/ctr-001',
      },
      {
        id: 'c-44812-2',
        type: 'Goods Receipt',
        reference: 'GRN-STR-88210',
        sourceSystem: 'Manhattan WMS',
        excerpt: '3,000 EA received and accepted at Stuttgart Powertrain Dock B-04; QA-STR-2026-1182 Passed.',
        verified: true,
        route: '/goods-assurance',
      },
      {
        id: 'c-44812-3',
        type: 'Email',
        reference: 'EMAIL-2026-101',
        sourceSystem: 'ApexMail (Exchange Sim)',
        excerpt: 'Supplier cites Q4 European CNC energy costs to justify $429.50/EA rate on INV-RM-90441.',
        verified: true,
        route: '/email-simulator',
      },
      {
        id: 'c-44812-4',
        type: 'Invoice',
        reference: 'INV-RM-90441',
        sourceSystem: 'Oracle Fusion AP',
        excerpt: 'Invoice $1,288,500 held in AP pending $52,500 price variance credit memo.',
        verified: true,
        route: '/erp-simulator',
      },
      {
        id: 'c-44812-5',
        type: 'Document',
        reference: 'SP-DOC-1001',
        sourceSystem: 'ApexDMS (SharePoint Sim)',
        excerpt: 'MSA-2024-0142_RheinMetall_Executed.pdf (v2.0) — executed contract PDF with SHA-256 verification.',
        verified: true,
        route: '/document-simulator',
      },
    ],
    recommendedAction:
      'Inspect the full 9-node Evidence Correlation chain (CORR-2026-01) and track credit memo issuance alongside SAC-2026-0109.',
    relatedRefs: {
      caseId: 'cas-003',
      caseNumber: 'SAC-2026-0109',
      poNumber: 'PO-2026-44812',
      invoiceNumber: 'INV-RM-90441',
      correlationChainId: 'chain-rm-price',
      emailId: 'email-101',
    },
    followUpQuestions: [
      'Show purchase orders where invoiced prices exceed contracted prices.',
      'Did Apex Industrial Hydraulics deliver the complete ordered quantity on PO-2026-44120?',
      'Which invoices are pending due to quality rejection?',
    ],
  }
}

function buildQualityRejectionBlock(): AiStructuredBlock {
  const vg = INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === 'PO-2026-44651')!
  return {
    executiveSummary:
      '2 supplier invoices are currently on AP Quality Hold following ETQ Reliance QMS non-conformance rejections: INV-VG-11824 (Vanguard Surface Coatings, 197 units rejected) and INV-GL-62971 (Great Lakes Specialty Alloys, 2 titanium billets rejected). Combined invoice & scrap exposure is $182,980.',
    status: 'Confirmed Non-Compliance',
    confidencePct: 95,
    evidenceCompletenessPct: 94,
    supplier: {
      id: vg.supplierId,
      name: vg.supplierName,
      code: 'SUP-UK-4410',
      plant: vg.plant,
    },
    contract: {
      id: vg.contractId,
      number: vg.contractNumber,
      obligationClause: 'Sec 7.3 & Annex D — Micron Spec',
      obligationTitle: '90µm TBC Coating Specification & Core Scrap Liability',
    },
    financialImpact: {
      amountUsd: 182980,
      label: 'Quality Hold & Core Scrap Exposure',
      calculationNote:
        'SAC-2026-0112 core scrap & rework claim ($112,900; $14,677 invoice hold on INV-VG-11824) + INV-GL-62971 titanium rejection & overbill ($70,080).',
    },
    keyFindings: [
      'Vanguard (PO-2026-44651 / GRN-STR-88142): 197 of 2,400 housings measured 64µm vs 90µm spec (NCR-STR-2026-0451). Supplier admitted booth #2 nozzle drift in EMAIL-2026-104 and shipped 197 reworked replacements (EMAIL-2026-107).',
      'Great Lakes (PO-2026-44888 / GRN-MTY-51204): 2 of 24 Grade 5 Titanium billets failed ultrasonic NDT scan (NCR-MTY-2026-0194). Replacement melt slot #441 scheduled Dec 18 (EMAIL-2026-106).',
    ],
    expectedVsActual: [
      {
        label: 'INV-VG-11824 (PO-2026-44651)',
        expected: '2,203 Accepted @ $74.50 ($164,123)',
        actual: '2,400 Billed ($178,800) + Core Scrap',
        variance: '$14,677 Hold / $112,900 Claim',
        status: 'Quality Hold',
      },
      {
        label: 'INV-GL-62971 (PO-2026-44888)',
        expected: '22 Accepted @ $26,400 ($580,800)',
        actual: '24 Billed @ $27,120 ($650,880)',
        variance: '+$70,080',
        status: 'Quality Hold',
      },
    ],
    citations: [
      {
        id: 'c-q-1',
        type: 'Quality NCR',
        reference: 'NCR-STR-2026-0451',
        sourceSystem: 'ETQ Reliance QMS',
        excerpt: '197 turbine housings failed Annex D 90µm coating minimum (64µm observed).',
        verified: true,
        route: '/goods-assurance',
      },
      {
        id: 'c-q-2',
        type: 'Email',
        reference: 'EMAIL-2026-104 / 107',
        sourceSystem: 'ApexMail (Exchange Sim)',
        excerpt: 'Vanguard QA Director submitted 8D CAPA and confirmed replacement air-freight AWB 774-9920-41.',
        verified: true,
        route: '/email-simulator',
      },
      {
        id: 'c-q-3',
        type: 'Assurance Case',
        reference: 'SAC-2026-0112',
        sourceSystem: 'SCC Case Management',
        excerpt: 'Supplier Disputed — $64,000 agreed partial settlement; $48,900 remaining under legal review.',
        verified: true,
        route: '/assurance-cases/cas-002',
      },
    ],
    recommendedAction:
      'Open SAC-2026-0112 to verify incoming QMS inspection of the 197 replacement units (AWB 774-9920-41) before releasing any AP hold.',
    relatedRefs: {
      caseId: 'cas-002',
      caseNumber: 'SAC-2026-0112',
      poNumber: 'PO-2026-44651',
      invoiceNumber: 'INV-VG-11824',
      correlationChainId: 'chain-vg-quality',
      emailId: 'email-104',
    },
    followUpQuestions: [
      'Did Apex Industrial Hydraulics deliver the complete ordered quantity on PO-2026-44120?',
      'Find delayed deliveries and repeated delivery risks across all manufacturing plants.',
      'What is the total potential financial exposure across all active suppliers?',
    ],
  }
}

function buildQuantityCheckBlock(): AiStructuredBlock {
  const ax = INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === 'PO-2026-44120')!
  return {
    executiveSummary:
      'No — Apex Industrial Hydraulics Co. delivered only 1,020 of the 1,200 ordered Proportional Pressure Relief Valves on PO-2026-44120 (180-unit shortfall, 85.0% fill rate), yet Invoice INV-AX-31004 billed for the full 1,200 units (+$48,901 overbill).',
    status: 'Confirmed Non-Compliance',
    confidencePct: 99,
    evidenceCompletenessPct: 100,
    supplier: {
      id: ax.supplierId,
      name: ax.supplierName,
      code: 'SUP-US-7712',
      plant: ax.plant,
    },
    contract: {
      id: ax.contractId,
      number: ax.contractNumber,
      obligationClause: 'Sec 3.4 — Exact Quantity Billing',
      obligationTitle: 'Invoicing restricted strictly to WMS-confirmed accepted quantities',
    },
    financialImpact: {
      amountUsd: ax.varianceUsd,
      label: 'Short-Shipment Billing Overcharge',
      calculationNote: '180 undelivered units × $271.67/EA = $48,900.60 (~$48,901 held on INV-AX-31004).',
    },
    keyFindings: [
      'Manhattan WMS GRN-DET-73992 verified physical receipt and acceptance of exactly 1,020 units.',
      'Email EMAIL-2026-103 from Derek Holloway confirmed the 180-unit backorder (ETA Dec 19) and acknowledged the automated full-PO billing error.',
      'Prior Q3 short-shipment case SAC-2026-0094 ($54,000) was successfully recovered via AP offset.',
    ],
    expectedVsActual: [
      {
        label: 'PO Ordered Quantity',
        expected: '1,200 EA',
        actual: '1,020 EA Received (GRN-DET-73992)',
        variance: '-180 EA (-15.0%)',
        status: 'Quantity Shortfall',
      },
      {
        label: 'Unit Price',
        expected: '$271.67 / EA',
        actual: '$271.67 / EA',
        variance: '$0.00',
        status: 'Matched',
      },
      {
        label: 'Invoice Payable vs Billed',
        expected: '$277,103 (1,020 Accepted)',
        actual: '$326,004 (1,200 Billed)',
        variance: '+$48,901',
        status: 'Quantity Shortfall',
      },
    ],
    citations: [
      {
        id: 'c-ax-1',
        type: 'Goods Receipt',
        reference: 'GRN-DET-73992',
        sourceSystem: 'Manhattan WMS',
        excerpt: '1,020 EA received across 17 pallets; 180 EA short of PO-2026-44120.',
        verified: true,
        route: '/goods-assurance',
      },
      {
        id: 'c-ax-2',
        type: 'Email',
        reference: 'EMAIL-2026-103',
        sourceSystem: 'ApexMail (Exchange Sim)',
        excerpt: 'Supplier confirms 1,020 partial shipment and instructs AP to hold $48,901 balance.',
        verified: true,
        route: '/email-simulator',
      },
      {
        id: 'c-ax-3',
        type: 'Assurance Case',
        reference: 'SAC-2026-0094',
        sourceSystem: 'SCC Case Management',
        excerpt: 'Related short-shipment precedent closed with $54,000 credit note recovery.',
        verified: true,
        route: '/assurance-cases/cas-005',
      },
    ],
    recommendedAction:
      'Keep $48,901 deduction on INV-AX-31004 until backordered 180 units arrive and clear Detroit receiving.',
    relatedRefs: {
      caseId: 'cas-005',
      caseNumber: 'SAC-2026-0094',
      poNumber: 'PO-2026-44120',
      invoiceNumber: 'INV-AX-31004',
      correlationChainId: 'chain-ax-shortfall',
      emailId: 'email-103',
    },
    followUpQuestions: [
      'Find delayed deliveries and repeated delivery risks across all manufacturing plants.',
      'Show purchase orders where invoiced prices exceed contracted prices.',
      'What is the total potential financial exposure across all active suppliers?',
    ],
  }
}

function buildDelayedDeliveriesBlock(): AiStructuredBlock {
  const lowOtd = INITIAL_SUPPLIERS.filter((s) => s.onTimeDeliveryPct < 93)
  return {
    executiveSummary:
      `Identified ${lowOtd.length} suppliers trending below the 93% On-Time Delivery threshold across Detroit, Monterrey, and Stuttgart, plus active 72-hour container transit delays on PO-2026-44962 (Bavaria Heavy Packaging & Freight) and 180-unit backorder on PO-2026-44120.`,
    status: 'Potential Discrepancy',
    confidencePct: 92,
    evidenceCompletenessPct: 88,
    financialImpact: {
      amountUsd: 73101,
      label: 'Delivery Delay & Unverified Detention Exposure',
      calculationNote: '$48,901 partial delivery hold (PO-2026-44120) + $24,200 unverified detention fees (LOG-2025-0104 Sec 6.8).',
    },
    keyFindings: [
      'Great Lakes Specialty Alloys has the lowest portfolio OTD (88.4%) impacting Detroit Assembly and Monterrey Stamping.',
      'Bavaria Heavy Packaging reported a 72-hour Veracruz customs delay on 4 containers under PO-2026-44962 (EMAIL-2026-105); 14 detention charges ($24,200) lack mandatory gate logs.',
      'Apex Industrial Hydraulics has 180 units backordered until Dec 19 on PO-2026-44120.',
    ],
    expectedVsActual: lowOtd.slice(0, 4).map((s) => ({
      label: s.legalName,
      expected: '>= 95.0% OTD',
      actual: `${s.onTimeDeliveryPct.toFixed(1)}% OTD`,
      variance: `${(s.onTimeDeliveryPct - 95).toFixed(1)}%`,
      status: s.onTimeDeliveryPct < 90 ? 'SLA Breach' : 'Quantity Shortfall',
    })),
    citations: [
      {
        id: 'c-del-1',
        type: 'Email',
        reference: 'EMAIL-2026-105',
        sourceSystem: 'ApexMail (Exchange Sim)',
        excerpt: '72-hour customs clearance delay at Port of Veracruz affecting 4 containers on PO-2026-44962.',
        verified: true,
        route: '/email-simulator',
      },
      {
        id: 'c-del-2',
        type: 'Purchase Order',
        reference: 'PO-2026-44962',
        sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
        excerpt: 'Marked Delayed in ERP; detention charges under LOG-2025-0104 Sec 6.8 pending gate timestamps.',
        verified: true,
        route: '/erp-simulator',
      },
    ],
    recommendedAction:
      'Require signed security gate timestamps before approving Bavaria detention invoices and monitor Great Lakes Dec 18 melt delivery.',
    relatedRefs: {
      poNumber: 'PO-2026-44962',
      emailId: 'email-105',
    },
    followUpQuestions: [
      'Did Apex Industrial Hydraulics deliver the complete ordered quantity on PO-2026-44120?',
      'Summarize the contractual obligations and active violations of Great Lakes Specialty Alloys.',
    ],
  }
}

function buildTotalExposureAndViolationsBlock(focusGreatLakes = false): AiStructuredBlock {
  if (focusGreatLakes) {
    const glSup = INITIAL_SUPPLIERS.find((s) => s.id === 'sup-002')!
    const glCtr = INITIAL_CONTRACTS.find((c) => c.id === 'ctr-002')!
    return {
      executiveSummary:
        `${glSup.legalName} (${glSup.code}) is currently classified as Critical Risk (79.2% compliance score) with ${formatCurrency(glSup.identifiedExposureUsd)} in open contractual exposure across ${glCtr.contractNumber}, primarily driven by unapproved Q4 alloy surcharges and 2 rejected titanium billets.`,
      status: 'Confirmed Non-Compliance',
      confidencePct: 98,
      evidenceCompletenessPct: 100,
      supplier: {
        id: glSup.id,
        name: glSup.legalName,
        code: glSup.code,
        plant: 'Detroit Assembly & Monterrey Stamping',
      },
      contract: {
        id: glCtr.id,
        number: glCtr.contractNumber,
        obligationClause: 'Sec 6.3, Schedule A & Quality Annex',
        obligationTitle: `${glCtr.obligations.length} Active Contractual Obligations`,
      },
      financialImpact: {
        amountUsd: glSup.identifiedExposureUsd,
        label: 'Total Identified Supplier Exposure (Great Lakes)',
        calculationNote: 'INV-GL-62918 alloy surcharge (+$213,988) + INV-GL-62971 titanium rejection & overbill (+$70,080) + prior Q3 adjustment.',
      },
      keyFindings: glCtr.obligations.map(
        (o) => `${o.clauseRef} (${o.title}): ${o.status} — ${o.actualPerformance}.`
      ),
      expectedVsActual: [
        {
          label: 'Sec 6.3 Alloy Surcharge Cap',
          expected: '$3,840.00 / MT ceiling',
          actual: '$4,278.50 / MT on INV-GL-62918',
          variance: '+$213,988',
          status: 'Unapproved Surcharge',
        },
        {
          label: 'Titanium Billet NDT Quality',
          expected: '100% defect-free (24 bars)',
          actual: '22 accepted / 2 rejected (NCR-MTY-2026-0194)',
          variance: '+$70,080',
          status: 'Quality Hold',
        },
      ],
      citations: [
        {
          id: 'c-gl-1',
          type: 'Contract',
          reference: 'MSA-2023-0891',
          sourceSystem: 'SAP Ariba CLM',
          excerpt: 'Total contract value $24.9M across Detroit and Monterrey; Section 6.3 caps alloy pass-through.',
          verified: true,
          route: '/contracts/ctr-002',
        },
        {
          id: 'c-gl-2',
          type: 'Assurance Case',
          reference: 'SAC-2026-0114',
          sourceSystem: 'SCC Case Management',
          excerpt: '$214,000 formal recovery claim issued to Great Lakes VP Finance on Dec 6.',
          verified: true,
          route: '/assurance-cases/cas-001',
        },
      ],
      recommendedAction:
        'Open Case SAC-2026-0114 for the Dec 12 VP Finance escalation call and keep AP offset active.',
      relatedRefs: {
        caseId: 'cas-001',
        caseNumber: 'SAC-2026-0114',
        poNumber: 'PO-2026-44790',
        invoiceNumber: 'INV-GL-62918',
        correlationChainId: 'chain-gl-surcharge',
        emailId: 'email-102',
      },
      followUpQuestions: [
        'Show purchase orders where invoiced prices exceed contracted prices.',
        'Which invoices are pending due to quality rejection?',
      ],
    }
  }

  const openExceptions = INITIAL_EXCEPTIONS.filter(
    (e) => e.status !== 'Recovered' && e.status !== 'Dismissed'
  )
  const totalExposure = openExceptions.reduce((sum, e) => sum + e.financialImpactUsd, 0)
  const activeCases = INITIAL_ASSURANCE_CASES.filter((c) => c.status !== 'Closed - Recovered')
  const topSuppliers = [...INITIAL_SUPPLIERS]
    .sort((a, b) => b.identifiedExposureUsd - a.identifiedExposureUsd)
    .slice(0, 4)

  return {
    executiveSummary: `Across all 4 manufacturing plants, SCC is currently tracking ${openExceptions.length} open contractual discrepancies totaling ${formatCurrency(totalExposure)} in potential financial exposure, with ${activeCases.length} active Supplier Assurance Cases in investigation or commercial recovery.`,
    status: 'Potential Discrepancy',
    confidencePct: 96,
    evidenceCompletenessPct: 95,
    financialImpact: {
      amountUsd: totalExposure,
      label: 'Total Open Portfolio Financial Exposure',
      calculationNote: `Deterministic sum of ${openExceptions.length} active open exceptions across Goods, Services, Pricing, Quality, and SLA domains.`,
    },
    keyFindings: [
      `Highest exposure supplier: Great Lakes Specialty Alloys (${formatCurrency(318500)}, Critical risk, Case SAC-2026-0114).`,
      `RheinMetall Precision Systems accounts for ${formatCurrency(146800)} across HM-4420-X price variance (+$52,500) and FY26 3.5% volume rebate true-up ($94,200).`,
      `Kuroda Industrial Automation carries ${formatCurrency(124600)} in Detroit Line 3 emergency SLA response credits & disputed spares (SAC-2026-0106).`,
      `Vanguard Surface Coatings carries ${formatCurrency(112900)} in Stuttgart TBC coating quality failure & core scrap claims (SAC-2026-0112).`,
    ],
    expectedVsActual: topSuppliers.map((s) => ({
      label: s.legalName,
      expected: '100% Contract Compliant',
      actual: `${s.openExceptionCount} open exc. (${s.complianceScorePct}% score)`,
      variance: formatCurrency(s.identifiedExposureUsd),
      status:
        s.riskLevel === 'Critical'
          ? 'Unapproved Surcharge'
          : s.riskLevel === 'High'
            ? 'SLA Breach'
            : 'Price Variance',
    })),
    citations: [
      {
        id: 'c-tot-1',
        type: 'Assurance Case',
        reference: 'SAC-2026-0114',
        sourceSystem: 'SCC Case Management',
        excerpt: 'Great Lakes Alloy Surcharge Cap Breach — $214,000 claim issued to supplier.',
        verified: true,
        route: '/assurance-cases/cas-001',
      },
      {
        id: 'c-tot-2',
        type: 'Assurance Case',
        reference: 'SAC-2026-0106',
        sourceSystem: 'SCC Case Management',
        excerpt: 'Kuroda Line 3 SLA Response Credit & Spares — $124,600 under VP approval review.',
        verified: true,
        route: '/assurance-cases/cas-004',
      },
      {
        id: 'c-tot-3',
        type: 'Assurance Case',
        reference: 'SAC-2026-0112',
        sourceSystem: 'SCC Case Management',
        excerpt: 'Vanguard TBC Coating Failure — $112,900 claim ($64,000 agreed partial).',
        verified: true,
        route: '/assurance-cases/cas-002',
      },
    ],
    recommendedAction:
      'Prioritize VP Procurement approval for SAC-2026-0106 ($124,600) and complete Great Lakes commercial escalation for SAC-2026-0114 ($214,000).',
    relatedRefs: {
      caseId: 'cas-001',
      caseNumber: 'SAC-2026-0114',
      correlationChainId: 'chain-gl-surcharge',
    },
    followUpQuestions: [
      'Show purchase orders where invoiced prices exceed contracted prices.',
      'Which invoices are pending due to quality rejection?',
      'Investigate the discrepancy in PO-2026-44812 and find supporting emails.',
    ],
  }
}

function deriveToolTraceFromBlock(
  block: AiStructuredBlock,
  agentId: SccSpecialistAgentId
): AiToolTraceStep[] {
  const steps: AiToolTraceStep[] = []
  let order = 1

  const contractRefs = block.citations
    .filter((c) => c.type === 'Contract' || c.type === 'Document')
    .map((c) => c.reference)
  if (block.contract?.number && !contractRefs.some((r) => r.includes(block.contract!.number))) {
    contractRefs.unshift(block.contract.number)
  }
  if (contractRefs.length > 0) {
    steps.push({
      id: `tr-${order}`,
      stepOrder: order++,
      toolName: 'scc_adapter.read_contract_obligations',
      sourceSystem: 'SAP Ariba CLM / ApexDMS (Read-Only)',
      actionSummary: 'Loaded executed contract terms, clause ceilings, and active obligation thresholds.',
      recordRefs: contractRefs,
      mode: 'Read-Only Adapter',
    })
  }

  const erpRefs = block.citations
    .filter((c) => c.type === 'Purchase Order' || c.type === 'Goods Receipt' || c.type === 'Invoice')
    .map((c) => c.reference)
  if (block.relatedRefs.poNumber && !erpRefs.includes(block.relatedRefs.poNumber)) {
    erpRefs.push(block.relatedRefs.poNumber)
  }
  if (block.relatedRefs.invoiceNumber && !erpRefs.includes(block.relatedRefs.invoiceNumber)) {
    erpRefs.push(block.relatedRefs.invoiceNumber)
  }
  if (erpRefs.length > 0) {
    steps.push({
      id: `tr-${order}`,
      stepOrder: order++,
      toolName: 'scc_adapter.fetch_erp_wms_transactions',
      sourceSystem: 'ApexERP & Manhattan WMS (Read-Only)',
      actionSummary: 'Retrieved PO quantities, goods receipt acceptance counts, and AP invoice totals.',
      recordRefs: erpRefs,
      mode: 'Read-Only Adapter',
    })
  }

  const qmsRefs = block.citations.filter((c) => c.type === 'Quality NCR').map((c) => c.reference)
  if (qmsRefs.length > 0) {
    steps.push({
      id: `tr-${order}`,
      stepOrder: order++,
      toolName: 'scc_adapter.query_qms_nonconformances',
      sourceSystem: 'ApexQMS / ETQ Reliance (Read-Only)',
      actionSummary: 'Checked incoming inspection lots, rejected counts, and open NCR defect specs.',
      recordRefs: qmsRefs,
      mode: 'Read-Only Adapter',
    })
  }

  const emailRefs = block.citations.filter((c) => c.type === 'Email').map((c) => c.reference)
  if (emailRefs.length > 0) {
    steps.push({
      id: `tr-${order}`,
      stepOrder: order++,
      toolName: 'scc_adapter.correlate_supplier_emails',
      sourceSystem: 'ApexMail / Exchange Sim (Read-Only)',
      actionSummary: 'Correlated supplier thread correspondence and attachment extracts against contract rules.',
      recordRefs: emailRefs,
      mode: 'Read-Only Adapter',
    })
  }

  const caseRefs = block.citations.filter((c) => c.type === 'Assurance Case').map((c) => c.reference)
  if (block.relatedRefs.caseNumber && !caseRefs.includes(block.relatedRefs.caseNumber)) {
    caseRefs.push(block.relatedRefs.caseNumber)
  }
  if (caseRefs.length > 0) {
    steps.push({
      id: `tr-${order}`,
      stepOrder: order++,
      toolName: 'scc_case_service.read_assurance_dossier',
      sourceSystem: 'SCC Assurance Case Ledger',
      actionSummary: 'Loaded case status, commercial claim exposure, agreed recovery, and clause citations.',
      recordRefs: caseRefs,
      mode: 'Read-Only Adapter',
    })
  }

  steps.push({
    id: `tr-${order}`,
    stepOrder: order++,
    toolName:
      agentId === 'invoice-audit'
        ? 'deterministic_engine.run_4way_price_qty_check'
        : agentId === 'quality-delivery'
          ? 'deterministic_engine.evaluate_qms_otd_rules'
          : agentId === 'recovery-case'
            ? 'deterministic_engine.compute_recovery_exposure'
            : 'deterministic_engine.verify_obligation_matrix',
    sourceSystem: 'SCC Deterministic Compliance Engine (Simulated)',
    actionSummary: block.financialImpact
      ? `Computed ${formatCurrency(block.financialImpact.amountUsd)} variance using deterministic rules (${block.expectedVsActual.length} checks).`
      : `Evaluated ${block.expectedVsActual.length} contractual compliance checks deterministically.`,
    recordRefs: [block.status],
    mode: 'Deterministic Rule',
  })

  return steps
}

function attachSimulatedAgentMeta(
  block: AiStructuredBlock,
  naturalAgentId: SccSpecialistAgentId,
  preferredAgent: SccAgentId = 'auto'
): AiStructuredBlock {
  const effectiveAgent: SccSpecialistAgentId =
    preferredAgent === 'auto' ? naturalAgentId : preferredAgent
  const routingMode = preferredAgent === 'auto' ? 'Auto-Routed' : 'User-Selected'
  return {
    ...block,
    agentMeta: buildAgentMeta(
      effectiveAgent,
      routingMode,
      deriveToolTraceFromBlock(block, effectiveAgent)
    ),
  }
}

function buildContractContextBlock(contractId: string): AiStructuredBlock | null {
  const contract = INITIAL_CONTRACTS.find((c) => c.id === contractId)
  if (!contract) return null
  const supplierEvidence = sccSourceAdapter.getReadOnlySupplierEvidence(contract.supplierId)
  const linkedExceptions = supplierEvidence.exceptions.filter((e) => e.contractId === contract.id)
  const linkedCases = supplierEvidence.cases.filter((c) => c.contractId === contract.id)
  const linkedReceipts = supplierEvidence.goodsReceipts.filter((g) => g.contractId === contract.id)
  const linkedEmails = supplierEvidence.emails.filter((e) => e.contractId === contract.id)
  const linkedDmsDoc = supplierEvidence.dmsDocs.find(
    (d) =>
      d.contractNumber?.toUpperCase() === contract.contractNumber.toUpperCase() &&
      d.status === 'Published'
  )

  const breachedObligations = contract.obligations.filter(
    (o) => o.status === 'Breached' || o.status === 'At Risk'
  )

  const expectedVsActual: AiComparisonRow[] = contract.obligations.slice(0, 5).map((o) => ({
    label: `${o.clauseRef} — ${o.title}`,
    expected: o.threshold,
    actual: o.actualPerformance,
    variance: o.estimatedExposureUsd > 0 ? formatCurrency(o.estimatedExposureUsd) : '$0',
    status:
      o.status === 'Compliant'
        ? 'Matched'
        : o.category === 'Quality & Inspection'
          ? 'Quality Hold'
          : o.category === 'SLA Response & Uptime'
            ? 'SLA Breach'
            : o.category === 'Delivery & Lead Time'
              ? 'Quantity Shortfall'
              : 'Price Variance',
  }))

  const citations: AiCitation[] = [
    {
      id: `cit-ctr-${contract.id}`,
      type: 'Contract',
      reference: contract.contractNumber,
      sourceSystem: 'SAP Ariba CLM',
      excerpt: `${contract.title} (${formatCurrency(contract.totalContractValueUsd)} TCV, effective ${contract.effectiveDate} to ${contract.expirationDate}).`,
      verified: true,
      route: `/contracts/${contract.id}`,
    },
  ]
  if (linkedReceipts[0]) {
    citations.push({
      id: `cit-grn-${linkedReceipts[0].id}`,
      type: 'Goods Receipt',
      reference: linkedReceipts[0].grnNumber,
      sourceSystem: 'Manhattan WMS',
      excerpt: `${linkedReceipts[0].acceptedQty}/${linkedReceipts[0].orderedQty} accepted on ${linkedReceipts[0].poNumber} (${linkedReceipts[0].matchStatus}).`,
      verified: true,
      route: '/goods-assurance',
    })
  }
  if (linkedEmails[0]) {
    citations.push({
      id: `cit-mail-${linkedEmails[0].id}`,
      type: 'Email',
      reference: linkedEmails[0].emailCode,
      sourceSystem: 'ApexMail (Exchange Sim)',
      excerpt: linkedEmails[0].evidenceNote,
      verified: true,
      route: '/email-simulator',
    })
  }
  if (linkedCases[0]) {
    citations.push({
      id: `cit-case-${linkedCases[0].id}`,
      type: 'Assurance Case',
      reference: linkedCases[0].caseNumber,
      sourceSystem: 'SCC Case Management',
      excerpt: `${linkedCases[0].title} — ${formatCurrency(linkedCases[0].claimAmountUsd)} claim (${linkedCases[0].status}).`,
      verified: true,
      route: `/assurance-cases/${linkedCases[0].id}`,
    })
  }
  if (linkedDmsDoc) {
    citations.push({
      id: `cit-dms-${linkedDmsDoc.id}`,
      type: 'Document',
      reference: linkedDmsDoc.dmsDocId,
      sourceSystem: 'ApexDMS (SharePoint Sim)',
      excerpt: `${linkedDmsDoc.fileName} (${linkedDmsDoc.version}) — ${linkedDmsDoc.summary}`,
      verified: true,
      route: '/document-simulator',
    })
  }

  return {
    executiveSummary: `${contract.contractNumber} (${contract.title}) with ${contract.supplierName} is tracked at ${contract.complianceScorePct}% compliance across ${contract.obligations.length} monitored obligations (${breachedObligations.length} at risk or breached), with ${formatCurrency(contract.identifiedExposureUsd)} in open financial exposure and ${formatCurrency(contract.recoveredToDateUsd)} recovered to date.`,
    status:
      contract.obligations.some((o) => o.status === 'Breached')
        ? 'Confirmed Non-Compliance'
        : contract.identifiedExposureUsd > 0
          ? 'Potential Discrepancy'
          : 'Compliant',
    confidencePct: 96,
    evidenceCompletenessPct: linkedReceipts.length > 0 || linkedCases.length > 0 ? 96 : 88,
    supplier: {
      id: contract.supplierId,
      name: contract.supplierName,
      code: contract.supplierCode,
      plant: contract.coveredPlants.join(', '),
    },
    contract: {
      id: contract.id,
      number: contract.contractNumber,
      obligationClause:
        breachedObligations[0]?.clauseRef ?? contract.obligations[0]?.clauseRef ?? 'Master Schedule',
      obligationTitle: `${contract.obligations.length} Active Contractual Obligations`,
    },
    financialImpact:
      contract.identifiedExposureUsd > 0
        ? {
            amountUsd: contract.identifiedExposureUsd,
            label: `Open Exposure under ${contract.contractNumber}`,
            calculationNote: `Deterministic aggregation of ${linkedExceptions.length} open compliance exceptions and ${contract.obligations.filter((o) => o.estimatedExposureUsd > 0).length} obligation variances.`,
          }
        : undefined,
    keyFindings:
      contract.obligations.length > 0
        ? contract.obligations.map(
            (o) =>
              `${o.clauseRef} (${o.title}): ${o.status} — Threshold ${o.threshold}; observed ${o.actualPerformance}.`
          )
        : [`No open obligation breaches recorded for ${contract.contractNumber}.`],
    expectedVsActual,
    citations,
    recommendedAction: linkedCases[0]
      ? `Review active Assurance Case ${linkedCases[0].caseNumber} (${linkedCases[0].nextAction}) and inspect clause evidence side-by-side.`
      : `Verify all ${contract.obligations.length} obligation schedules and run an On-Demand Assurance Check if new supplier invoices arrive.`,
    relatedRefs: {
      caseId: linkedCases[0]?.id,
      caseNumber: linkedCases[0]?.caseNumber,
      poNumber: linkedReceipts[0]?.poNumber,
      invoiceNumber: linkedReceipts[0]?.invoiceNumber,
      emailId: linkedEmails[0]?.id,
    },
    followUpQuestions: [
      `Show purchase orders where invoiced prices exceed contracted prices.`,
      `What is the total potential financial exposure across all active suppliers?`,
      `Which invoices are pending due to quality rejection?`,
    ],
  }
}

function buildSupplierContextBlock(supplierId: string): AiStructuredBlock | null {
  const bundle = sccSourceAdapter.getReadOnlySupplierEvidence(supplierId)
  if (!bundle.supplier) return null
  const sup = bundle.supplier
  const primaryContract = bundle.contracts[0]
  const primaryCase = bundle.cases[0]
  const primaryReceipt =
    bundle.goodsReceipts.find((g) => g.varianceUsd > 0) ?? bundle.goodsReceipts[0]
  const primaryEmail = bundle.emails[0]
  const primaryNcr = bundle.ncrs[0]

  const expectedVsActual: AiComparisonRow[] = [
    {
      label: 'On-Time Delivery (OTD)',
      expected: '>= 95.0%',
      actual: `${sup.onTimeDeliveryPct.toFixed(1)}%`,
      variance: `${(sup.onTimeDeliveryPct - 95).toFixed(1)}%`,
      status: sup.onTimeDeliveryPct < 93 ? 'SLA Breach' : 'Matched',
    },
    {
      label: 'Quality Acceptance Rate',
      expected: '>= 98.5%',
      actual: `${sup.qualityAcceptancePct.toFixed(1)}%`,
      variance: `${(sup.qualityAcceptancePct - 98.5).toFixed(1)}%`,
      status: sup.qualityAcceptancePct < 98.5 ? 'Quality Hold' : 'Matched',
    },
    {
      label: 'Overall Compliance Score',
      expected: '>= 95.0%',
      actual: `${sup.complianceScorePct.toFixed(1)}% (${sup.openExceptionCount} open exc.)`,
      variance: formatCurrency(sup.identifiedExposureUsd),
      status: sup.identifiedExposureUsd > 0 ? 'Price Variance' : 'Matched',
    },
  ]

  const citations: AiCitation[] = []
  if (primaryContract) {
    citations.push({
      id: `cit-sup-ctr-${primaryContract.id}`,
      type: 'Contract',
      reference: primaryContract.contractNumber,
      sourceSystem: 'SAP Ariba CLM',
      excerpt: `${primaryContract.title} (${primaryContract.obligations.length} obligations, ${primaryContract.complianceScorePct}% compliant).`,
      verified: true,
      route: `/contracts/${primaryContract.id}`,
    })
  }
  if (primaryReceipt) {
    citations.push({
      id: `cit-sup-inv-${primaryReceipt.id}`,
      type: 'Invoice',
      reference: primaryReceipt.invoiceNumber,
      sourceSystem: 'Oracle Fusion AP',
      excerpt: `PO ${primaryReceipt.poNumber}: billed ${formatCurrency(primaryReceipt.invoiceTotalUsd)} vs expected ${formatCurrency(primaryReceipt.expectedTotalUsd)} (${primaryReceipt.matchStatus}).`,
      verified: true,
      route: '/goods-assurance',
    })
  }
  if (primaryNcr) {
    citations.push({
      id: `cit-sup-ncr-${primaryNcr.id}`,
      type: 'Quality NCR',
      reference: primaryNcr.ncrNumber,
      sourceSystem: 'ETQ Reliance QMS',
      excerpt: `${primaryNcr.defectCategory}: ${primaryNcr.rejectedQty} rejected units (${primaryNcr.status}).`,
      verified: true,
      route: '/qms-simulator',
    })
  }
  if (primaryEmail) {
    citations.push({
      id: `cit-sup-mail-${primaryEmail.id}`,
      type: 'Email',
      reference: primaryEmail.emailCode,
      sourceSystem: 'ApexMail (Exchange Sim)',
      excerpt: primaryEmail.evidenceNote,
      verified: true,
      route: '/email-simulator',
    })
  }
  if (primaryCase) {
    citations.push({
      id: `cit-sup-case-${primaryCase.id}`,
      type: 'Assurance Case',
      reference: primaryCase.caseNumber,
      sourceSystem: 'SCC Case Management',
      excerpt: `${primaryCase.title} — ${formatCurrency(primaryCase.claimAmountUsd)} claim (${primaryCase.status}).`,
      verified: true,
      route: `/assurance-cases/${primaryCase.id}`,
    })
  }

  return {
    executiveSummary: `${sup.legalName} (${sup.code}, ${sup.riskLevel} Risk) holds ${bundle.contracts.length} active contract(s) totaling ${formatCurrency(sup.annualContractedSpendUsd)} annual spend, with ${sup.openExceptionCount} open exception(s), ${formatCurrency(sup.identifiedExposureUsd)} identified exposure, and ${formatCurrency(sup.recoveredYtdUsd)} recovered YTD.`,
    status:
      sup.riskLevel === 'Critical'
        ? 'Confirmed Non-Compliance'
        : sup.identifiedExposureUsd > 0
          ? 'Potential Discrepancy'
          : 'Compliant',
    confidencePct: 96,
    evidenceCompletenessPct: citations.length >= 2 ? 96 : 85,
    supplier: {
      id: sup.id,
      name: sup.legalName,
      code: sup.code,
      plant: sup.plantsServed.join(', '),
    },
    contract: primaryContract
      ? {
          id: primaryContract.id,
          number: primaryContract.contractNumber,
          obligationClause:
            primaryContract.obligations[0]?.clauseRef ?? 'Master Supply Terms',
          obligationTitle: `${primaryContract.obligations.length} Monitored Obligations`,
        }
      : undefined,
    financialImpact:
      sup.identifiedExposureUsd > 0
        ? {
            amountUsd: sup.identifiedExposureUsd,
            label: `Identified Exposure — ${sup.legalName}`,
            calculationNote: `Correlated across ${bundle.exceptions.length} open exception(s), ${bundle.cases.length} assurance case(s), and ${bundle.goodsReceipts.length} goods receipt(s).`,
          }
        : undefined,
    keyFindings: [
      `Compliance Score: ${sup.complianceScorePct}% | OTD: ${sup.onTimeDeliveryPct}% | Quality Acceptance: ${sup.qualityAcceptancePct}%.`,
      ...bundle.exceptions
        .slice(0, 3)
        .map(
          (ex) =>
            `${ex.exceptionCode} (${ex.clauseRef}): ${ex.title} — ${formatCurrency(ex.financialImpactUsd)} (${ex.status}).`
        ),
      ...(bundle.exceptions.length === 0
        ? [`No active non-compliance exceptions currently open for ${sup.legalName}.`]
        : []),
    ],
    expectedVsActual,
    citations,
    recommendedAction: primaryCase
      ? `Open Assurance Case ${primaryCase.caseNumber} (${primaryCase.nextAction}) or inspect linked source evidence side-by-side.`
      : `Continue continuous monitoring across ${sup.plantsServed.join(', ')} and review upcoming renewal dates.`,
    relatedRefs: {
      caseId: primaryCase?.id,
      caseNumber: primaryCase?.caseNumber,
      poNumber: primaryReceipt?.poNumber,
      invoiceNumber: primaryReceipt?.invoiceNumber,
      emailId: primaryEmail?.id,
    },
    followUpQuestions: [
      'Show purchase orders where invoiced prices exceed contracted prices.',
      'Which invoices are pending due to quality rejection?',
      'What is the total potential financial exposure across all active suppliers?',
    ],
  }
}

function buildCaseContextBlock(caseId: string): AiStructuredBlock | null {
  const c = INITIAL_ASSURANCE_CASES.find((item) => item.id === caseId)
  if (!c) return null
  const bundle = sccSourceAdapter.getReadOnlySupplierEvidence(c.supplierId)
  const contract = INITIAL_CONTRACTS.find((ctr) => ctr.id === c.contractId)
  const linkedExceptions = INITIAL_EXCEPTIONS.filter(
    (e) => c.linkedExceptionIds.includes(e.id) || e.linkedCaseId === c.id
  )
  const linkedClaims = RECOVERY_CLAIMS.filter((r) => r.caseId === c.id)
  const linkedEmail = bundle.emails.find((e) => e.caseId === c.id) ?? bundle.emails[0]
  const linkedReceipt = bundle.goodsReceipts.find((g) => g.contractId === c.contractId)
  const linkedNcr = bundle.ncrs.find((n) => n.linkedCaseId === c.id)

  const citations: AiCitation[] = [
    {
      id: `cit-case-self-${c.id}`,
      type: 'Assurance Case',
      reference: c.caseNumber,
      sourceSystem: 'SCC Case Management',
      excerpt: `${c.title} — Status: ${c.status}; Claim: ${formatCurrency(c.claimAmountUsd)}; Agreed Recovery: ${formatCurrency(c.agreedRecoveryUsd)}.`,
      verified: true,
      route: `/assurance-cases/${c.id}`,
    },
  ]
  if (contract) {
    citations.push({
      id: `cit-case-ctr-${contract.id}`,
      type: 'Contract',
      reference: `${contract.contractNumber} ${c.clauseCitations[0] ?? ''}`.trim(),
      sourceSystem: 'SAP Ariba CLM',
      excerpt: contract.summary,
      verified: true,
      route: `/contracts/${contract.id}`,
    })
  }
  if (linkedReceipt) {
    citations.push({
      id: `cit-case-inv-${linkedReceipt.id}`,
      type: 'Invoice',
      reference: linkedReceipt.invoiceNumber,
      sourceSystem: 'Oracle Fusion AP',
      excerpt: `PO ${linkedReceipt.poNumber} / ${linkedReceipt.grnNumber} — variance ${formatCurrency(linkedReceipt.varianceUsd)} (${linkedReceipt.matchStatus}).`,
      verified: true,
      route: '/goods-assurance',
    })
  }
  if (linkedNcr) {
    citations.push({
      id: `cit-case-ncr-${linkedNcr.id}`,
      type: 'Quality NCR',
      reference: linkedNcr.ncrNumber,
      sourceSystem: 'ETQ Reliance QMS',
      excerpt: linkedNcr.defectDetails,
      verified: true,
      route: '/qms-simulator',
    })
  }
  if (linkedEmail) {
    citations.push({
      id: `cit-case-mail-${linkedEmail.id}`,
      type: 'Email',
      reference: linkedEmail.emailCode,
      sourceSystem: 'ApexMail (Exchange Sim)',
      excerpt: linkedEmail.evidenceNote,
      verified: true,
      route: '/email-simulator',
    })
  }

  return {
    executiveSummary: `Assurance Case ${c.caseNumber} (${c.title}) for ${c.supplierName} under ${c.contractNumber} is currently "${c.status}" (${c.severity} severity), claiming ${formatCurrency(c.claimAmountUsd)} with ${formatCurrency(c.agreedRecoveryUsd)} agreed recovery across ${c.evidenceCount} verified evidence artifacts.`,
    status:
      c.status === 'Draft Evidence Pack'
        ? 'Potential Discrepancy'
        : c.status === 'Internal Review'
          ? 'Evidence Insufficient'
          : 'Confirmed Non-Compliance',
    confidencePct: 97,
    evidenceCompletenessPct: Math.min(100, 75 + c.evidenceCount * 4),
    supplier: bundle.supplier
      ? {
          id: bundle.supplier.id,
          name: bundle.supplier.legalName,
          code: bundle.supplier.code,
          plant: bundle.supplier.plantsServed[0],
        }
      : undefined,
    contract: contract
      ? {
          id: contract.id,
          number: contract.contractNumber,
          obligationClause: c.clauseCitations.join(', '),
          obligationTitle: c.title,
        }
      : undefined,
    financialImpact: {
      amountUsd: c.claimAmountUsd,
      label: `Commercial Claim (${c.caseNumber})`,
      calculationNote: `Claimed ${formatCurrency(c.claimAmountUsd)} | Agreed Recovery ${formatCurrency(c.agreedRecoveryUsd)} | Remaining Open ${formatCurrency(Math.max(0, c.claimAmountUsd - c.agreedRecoveryUsd))}.`,
    },
    keyFindings: [
      `Case Owner: ${c.owner} | Target Resolution: ${c.targetResolutionDate} | Governing Clauses: ${c.clauseCitations.join('; ')}.`,
      ...linkedExceptions.map(
        (ex) => `${ex.exceptionCode}: ${ex.evidenceSummary} (${formatCurrency(ex.financialImpactUsd)}).`
      ),
      ...linkedClaims.map(
        (cl) =>
          `Recovery Ledger ${cl.claimRef} (${cl.recoveryMechanism}): ${cl.status} — ${formatCurrency(cl.recoveredAmountUsd)} / ${formatCurrency(cl.claimAmountUsd)}.`
      ),
    ],
    expectedVsActual: [
      {
        label: 'Commercial Claim vs Agreed Recovery',
        expected: formatCurrency(c.claimAmountUsd),
        actual: formatCurrency(c.agreedRecoveryUsd),
        variance: formatCurrency(Math.max(0, c.claimAmountUsd - c.agreedRecoveryUsd)),
        status: c.agreedRecoveryUsd >= c.claimAmountUsd ? 'Matched' : 'Price Variance',
      },
      ...linkedExceptions.slice(0, 3).map((ex) => ({
        label: `${ex.exceptionCode} (${ex.sourceReference})`,
        expected: ex.clauseRef,
        actual: ex.status,
        variance: formatCurrency(ex.financialImpactUsd),
        status: (ex.domain === 'Quality'
          ? 'Quality Hold'
          : ex.domain === 'SLA'
            ? 'SLA Breach'
            : 'Price Variance') as AiComparisonRow['status'],
      })),
    ],
    citations,
    recommendedAction: `Next Case Milestone: ${c.nextAction} — inspect linked source evidence in the side-by-side drawer before approval or settlement closure.`,
    relatedRefs: {
      caseId: c.id,
      caseNumber: c.caseNumber,
      poNumber: linkedReceipt?.poNumber,
      invoiceNumber: linkedReceipt?.invoiceNumber,
      emailId: linkedEmail?.id,
    },
    followUpQuestions: [
      'Show purchase orders where invoiced prices exceed contracted prices.',
      'Which invoices are pending due to quality rejection?',
      'What is the total potential financial exposure across all active suppliers?',
    ],
  }
}

function buildMissingRecordBlock(
  recordType: AiCitation['type'],
  missingRef: string,
  preferredAgent: SccAgentId
): AiStructuredBlock {
  const naturalAgent: SccSpecialistAgentId =
    recordType === 'Assurance Case'
      ? 'recovery-case'
      : recordType === 'Quality NCR' || recordType === 'Goods Receipt'
        ? 'quality-delivery'
        : recordType === 'Invoice' || recordType === 'Purchase Order'
          ? 'invoice-audit'
          : 'obligation'

  const effectiveAgent: SccSpecialistAgentId =
    preferredAgent === 'auto' ? naturalAgent : preferredAgent

  return {
    executiveSummary: `No matching ${recordType.toLowerCase()} record was found for "${missingRef}" across connected SCC and simulated enterprise source systems. Marked as Evidence Insufficient — SCC will not fabricate findings or classify a supplier as non-compliant without verified source records.`,
    status: 'Evidence Insufficient',
    confidencePct: 0,
    evidenceCompletenessPct: 0,
    agentMeta: buildAgentMeta(
      effectiveAgent,
      preferredAgent === 'auto' ? 'Auto-Routed' : 'User-Selected',
      [
        {
          id: 'tr-missing-1',
          stepOrder: 1,
          toolName: 'scc_adapter.resolve_source_reference',
          sourceSystem: 'SCC Read-Only Source Adapters (CLM / ERP / QMS / DMS / Mail)',
          actionSummary: `Queried all connected read-only adapters for ${recordType} "${missingRef}" — 0 matching records returned.`,
          recordRefs: [missingRef],
          mode: 'Read-Only Adapter',
        },
        {
          id: 'tr-missing-2',
          stepOrder: 2,
          toolName: 'deterministic_engine.guard_evidence_completeness',
          sourceSystem: 'SCC Deterministic Compliance Engine (Simulated)',
          actionSummary:
            'Blocked non-compliance classification because required source evidence is unavailable (Evidence Insufficient).',
          recordRefs: ['Evidence Insufficient'],
          mode: 'Deterministic Rule',
        },
      ]
    ),
    keyFindings: [
      `Reference "${missingRef}" (${recordType}) did not resolve in the current mock repository or connected simulator stores.`,
      'Per SCC assurance governance, missing or delayed records remain Evidence Insufficient until valid source documentation is ingested.',
    ],
    expectedVsActual: [
      {
        label: `${recordType}: ${missingRef}`,
        expected: 'Indexed record in connected source system',
        actual: 'Not found (0 records)',
        variance: 'Missing Evidence',
        status: 'Quality Hold',
      },
    ],
    citations: [
      {
        id: `cit-missing-${Date.now()}`,
        type: recordType,
        reference: missingRef,
        sourceSystem: 'Unresolved Source Lookup',
        excerpt: `Requested reference "${missingRef}" was not found in connected mock repositories.`,
        verified: false,
      },
    ],
    recommendedAction:
      'Verify the reference ID, inspect integration connector health / quarantined records, or upload supporting documentation before running an assurance check.',
    relatedRefs: {},
    followUpQuestions: [
      'Show purchase orders where invoiced prices exceed contracted prices.',
      'Investigate the discrepancy in PO-2026-44812 and find supporting emails.',
      'What is the total potential financial exposure across all active suppliers?',
    ],
  }
}

function detectExplicitMissingReference(
  prompt: string
): { type: AiCitation['type']; ref: string } | null {
  const patterns: Array<{ regex: RegExp; type: AiCitation['type'] }> = [
    { regex: /\b(PO-\d{4}-[A-Z0-9-]+)\b/i, type: 'Purchase Order' },
    { regex: /\b(INV-[A-Z0-9-]+)\b/i, type: 'Invoice' },
    { regex: /\b(GRN-[A-Z0-9-]+)\b/i, type: 'Goods Receipt' },
    { regex: /\b(NCR-[A-Z0-9-]+)\b/i, type: 'Quality NCR' },
    { regex: /\b(EMAIL-\d{4}-[A-Z0-9-]+)\b/i, type: 'Email' },
    { regex: /\b(SP-DOC-[A-Z0-9-]+)\b/i, type: 'Document' },
    { regex: /\b(SAC-\d{4}-[A-Z0-9-]+)\b/i, type: 'Assurance Case' },
    { regex: /\b((?:MSA|SLA|TOL|BPA|LOG)-\d{4}-[A-Z0-9-]+)\b/i, type: 'Contract' },
  ]
  for (const { regex, type } of patterns) {
    const match = prompt.match(regex)
    if (!match) continue
    const ref = match[1].toUpperCase()
    const check = sccSourceAdapter.resolveCitationRecord({
      id: 'probe',
      type,
      reference: ref,
      sourceSystem: 'Probe',
      excerpt: '',
      verified: false,
    })
    if (!check.found) {
      return { type, ref }
    }
  }
  return null
}

export function generateAiAnalysis(
  prompt: string,
  preferredAgent: SccAgentId = 'auto',
  contextHint?: AiContextHint
): {
  summaryText: string
  structured: AiStructuredBlock
} {
  const q = prompt.toLowerCase()

  // 1. Contextual entity-scoped invocations ("Ask SCC" from Supplier / Contract / Assurance Case pages)
  if (contextHint?.entityType === 'case' && contextHint.entityId) {
    const caseBlock = buildCaseContextBlock(contextHint.entityId)
    if (caseBlock) {
      const structured = attachSimulatedAgentMeta(caseBlock, 'recovery-case', preferredAgent)
      return { summaryText: structured.executiveSummary, structured }
    }
    const missing = buildMissingRecordBlock('Assurance Case', contextHint.entityId, preferredAgent)
    return { summaryText: missing.executiveSummary, structured: missing }
  }
  if (contextHint?.entityType === 'contract' && contextHint.entityId) {
    const contractBlock = buildContractContextBlock(contextHint.entityId)
    if (contractBlock) {
      const structured = attachSimulatedAgentMeta(contractBlock, 'obligation', preferredAgent)
      return { summaryText: structured.executiveSummary, structured }
    }
    const missing = buildMissingRecordBlock('Contract', contextHint.entityId, preferredAgent)
    return { summaryText: missing.executiveSummary, structured: missing }
  }
  if (contextHint?.entityType === 'supplier' && contextHint.entityId) {
    const supplierBlock = buildSupplierContextBlock(contextHint.entityId)
    if (supplierBlock) {
      const structured = attachSimulatedAgentMeta(supplierBlock, 'obligation', preferredAgent)
      return { summaryText: structured.executiveSummary, structured }
    }
    const missing = buildMissingRecordBlock('Contract', contextHint.entityId, preferredAgent)
    return { summaryText: missing.executiveSummary, structured: missing }
  }

  // Explicitly detect missing/invalid structured IDs in user prompts before keyword routing
  const missingRef = detectExplicitMissingReference(prompt)
  if (missingRef) {
    const missing = buildMissingRecordBlock(missingRef.type, missingRef.ref, preferredAgent)
    return { summaryText: missing.executiveSummary, structured: missing }
  }

  // Direct mention of any case number (e.g. SAC-2026-0114) or contract number (e.g. MSA-2024-0142)
  const mentionedCase = INITIAL_ASSURANCE_CASES.find((c) =>
    q.includes(c.caseNumber.toLowerCase())
  )
  if (mentionedCase) {
    const caseBlock = buildCaseContextBlock(mentionedCase.id)!
    const structured = attachSimulatedAgentMeta(caseBlock, 'recovery-case', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }

  // Read-only lookup through SCC Integration Adapter (never mutates ERP simulator internals)
  const matchedErpBundle = sccSourceAdapter.findReadOnlyErpPoByPrompt(q)
  const matchedSimPo = matchedErpBundle?.po

  const mentionedContract = INITIAL_CONTRACTS.find((c) =>
    q.includes(c.contractNumber.toLowerCase())
  )
  if (mentionedContract && !matchedSimPo && !q.includes('44812')) {
    const contractBlock = buildContractContextBlock(mentionedContract.id)!
    const structured = attachSimulatedAgentMeta(contractBlock, 'obligation', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }

  if (q.includes('44812') || q.includes('rheinmetall') || q.includes('90441') || q.includes('po-1024')) {
    if (!matchedSimPo || matchedSimPo.poNumber === 'PO-2026-44812') {
      const structured = attachSimulatedAgentMeta(buildPo44812Block(), 'invoice-audit', preferredAgent)
      return { summaryText: structured.executiveSummary, structured }
    }
  }
  if (matchedSimPo && matchedErpBundle && matchedSimPo.poNumber !== 'PO-2026-44812' && matchedSimPo.poNumber !== 'PO-2026-44651' && matchedSimPo.poNumber !== 'PO-2026-44120' && matchedSimPo.poNumber !== 'PO-2026-44962') {
    const dynChain = sccSourceAdapter.getDynamicCorrelationChainByPo(matchedSimPo.poNumber)
    const ev = dynChain?.evaluation
    const variance = ev?.recommendedHoldUsd ?? matchedErpBundle.inv?.varianceUsd ?? 0
    const statusMap: AiStructuredBlock['status'] =
      dynChain?.overallStatus === 'Confirmed Non-Compliance'
        ? 'Confirmed Non-Compliance'
        : dynChain?.overallStatus === 'Evidence Insufficient'
          ? 'Evidence Insufficient'
          : dynChain?.overallStatus === 'Potential Discrepancy' || variance > 0
            ? 'Potential Discrepancy'
            : 'Compliant'

    const mappedCitations: AiCitation[] = dynChain
      ? dynChain.nodes
          .filter(
            (n) =>
              n.type === 'Contract' ||
              n.type === 'Purchase Order' ||
              n.type === 'Goods Receipt' ||
              n.type === 'Quality Inspection' ||
              n.type === 'Document' ||
              n.type === 'Supplier Email' ||
              n.type === 'Invoice' ||
              n.type === 'Assurance Case'
          )
          .slice(0, 6)
          .map((n) => ({
            id: `cit-dyn-${n.id}`,
            type:
              n.type === 'Quality Inspection'
                ? 'Quality NCR'
                : n.type === 'Supplier Email'
                  ? 'Email'
                  : (n.type as AiCitation['type']),
            reference: n.reference,
            sourceSystem: n.sourceSystem,
            excerpt: n.summary,
            verified: n.verificationStatus !== 'Pending Verification',
            route: n.route,
          }))
      : [
          {
            id: `cit-sim-${matchedSimPo.id}`,
            type: 'Purchase Order',
            reference: matchedSimPo.poNumber,
            sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
            excerpt: `${matchedSimPo.orderedQty} ${matchedSimPo.materialSku} @ ${formatCurrency(matchedSimPo.unitPriceUsd)} for ${matchedSimPo.plant}.`,
            verified: true,
            route: '/erp-simulator',
          },
        ]

    const rawStructured: AiStructuredBlock = {
      executiveSummary: ev
        ? `Dynamic correlation of ${matchedSimPo.poNumber} (${matchedSimPo.supplierName}, ${matchedSimPo.contractNumber}): ${ev.orderedQty.toLocaleString()} ordered, ${ev.deliveredQty.toLocaleString()} delivered across ${ev.grnCount} GRN(s) — ${ev.qmsAcceptedQty.toLocaleString()} QMS-accepted (${formatCurrency(ev.confirmedAcceptedValueUsd)}), ${ev.qmsRejectedQty.toLocaleString()} rejected (${formatCurrency(ev.rejectedValueUsd)}), ${ev.qualityPendingQty.toLocaleString()} quality-pending (${formatCurrency(ev.qualityPendingValueUsd)}), ${ev.undeliveredQty.toLocaleString()} undelivered (${formatCurrency(ev.undeliveredValueUsd)}). Total invoiced ${formatCurrency(ev.totalInvoicedUsd)} vs contractually supported payable ${formatCurrency(ev.contractuallySupportedPayableUsd)} (${ev.recommendedHoldUsd > 0 ? `recommended AP hold ${formatCurrency(ev.recommendedHoldUsd)}` : 'no AP hold'}). Classification: ${ev.findingClassification}.`
        : `Correlated ERP record ${matchedSimPo.poNumber} for ${matchedSimPo.supplierName} under contract ${matchedSimPo.contractNumber}.`,
      status: statusMap,
      confidencePct: dynChain ? Math.min(97, Math.max(60, dynChain.evidenceCompletenessPct)) : 90,
      evidenceCompletenessPct: dynChain?.evidenceCompletenessPct ?? 70,
      supplier: {
        id: matchedSimPo.supplierId,
        name: matchedSimPo.supplierName,
        code: matchedSimPo.supplierCode,
        plant: matchedSimPo.plant,
      },
      contract: {
        id: matchedSimPo.contractId,
        number: matchedSimPo.contractNumber,
        obligationClause: dynChain?.obligationRef ?? 'Contract Price & Quantity Schedule',
        obligationTitle: matchedSimPo.materialDescription,
      },
      financialImpact:
        variance > 0
          ? {
              amountUsd: variance,
              label: 'Deterministic Recommended AP Hold (Non-Double-Counted)',
              calculationNote: ev
                ? `Invoiced ${formatCurrency(ev.totalInvoicedUsd)} − Confirmed Payable ${formatCurrency(ev.contractuallySupportedPayableUsd)} = ${formatCurrency(ev.recommendedHoldUsd)} Hold (${formatCurrency(ev.holdBreakdown.priceVarianceHoldUsd)} price variance + ${formatCurrency(ev.holdBreakdown.qualityPendingHoldUsd)} quality-pending + ${formatCurrency(ev.holdBreakdown.rejectedGoodsHoldUsd)} rejected + ${formatCurrency(ev.holdBreakdown.undeliveredHoldUsd)} undelivered).`
                : `Invoiced variance ${formatCurrency(variance)}.`,
            }
          : undefined,
      keyFindings:
        ev && ev.triggeredRules.length > 0
          ? [
              ...ev.triggeredRules.map((r) => `[${r.ruleCode}] ${r.label}: ${r.detail}`),
              ...(dynChain?.unresolvedRefs.map(
                (u) => `Unresolved (${u.sourceDomain}): ${u.reason}`
              ) ?? []),
            ]
          : [
              `ERP PO Status: ${matchedSimPo.status} (${ev?.grnCount ?? 0} GRN(s), ${ev?.inspectedGrnCount ?? 0} QMS-inspected, ${ev?.invoiceCount ?? 0} Invoice(s)).`,
              ...(dynChain?.unresolvedRefs.map(
                (u) => `Unresolved (${u.sourceDomain}): ${u.reason}`
              ) ?? []),
            ],
      expectedVsActual: ev
        ? [
            {
              label: `QMS-Verified Acceptance (${ev.inspectedGrnCount}/${ev.grnCount} GRNs inspected)`,
              expected: `${ev.orderedQty.toLocaleString()} ordered (${formatCurrency(ev.orderedContractValueUsd)})`,
              actual: `${ev.qmsAcceptedQty.toLocaleString()} acc / ${ev.qmsRejectedQty.toLocaleString()} rej / ${ev.qualityPendingQty.toLocaleString()} pending / ${ev.undeliveredQty.toLocaleString()} undeliv`,
              variance: `${formatCurrency(ev.confirmedAcceptedValueUsd)} confirmed`,
              status:
                ev.qmsRejectedQty > 0
                  ? 'Quality Hold'
                  : ev.qualityPendingQty > 0 || ev.undeliveredQty > 0
                    ? 'Quantity Shortfall'
                    : 'Matched',
            },
            {
              label: 'Confirmed Payable vs. Total Invoiced',
              expected: `${formatCurrency(ev.contractuallySupportedPayableUsd)} (${ev.qmsAcceptedQty.toLocaleString()} × ${formatCurrency(ev.contractedUnitPriceUsd)})`,
              actual: `${formatCurrency(ev.totalInvoicedUsd)} (${ev.invoiceCount} inv)`,
              variance: ev.recommendedHoldUsd > 0 ? `+${formatCurrency(ev.recommendedHoldUsd)} hold` : '$0',
              status: ev.recommendedHoldUsd > 0 ? 'Price Variance' : 'Matched',
            },
          ]
        : [],
      citations: mappedCitations,
      recommendedAction:
        variance > 0
          ? `Open Evidence Correlation chain ${dynChain?.chainCode ?? ''} to inspect all supporting, contradicting, and unresolved records before escalating to an Assurance Case.`
          : 'Continue event-driven monitoring until all remaining receipts, certificates, and invoices post.',
      relatedRefs: {
        poNumber: matchedSimPo.poNumber,
        invoiceNumber: matchedErpBundle.inv?.invoiceNumber,
        correlationChainId: dynChain?.id,
        caseId: dynChain?.caseId,
        caseNumber: dynChain?.caseNumber,
      },
      followUpQuestions: [
        'Show purchase orders where invoiced prices exceed contracted prices.',
        'What is the total potential financial exposure across all active suppliers?',
      ],
    }
    const structured = attachSimulatedAgentMeta(rawStructured, 'invoice-audit', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('quality') || q.includes('rejection') || q.includes('vanguard') || q.includes('ncr') || q.includes('44651')) {
    const structured = attachSimulatedAgentMeta(buildQualityRejectionBlock(), 'quality-delivery', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('quantity') || q.includes('complete') || q.includes('44120') || q.includes('apex') || q.includes('partial')) {
    const structured = attachSimulatedAgentMeta(buildQuantityCheckBlock(), 'quality-delivery', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('delay') || q.includes('late') || q.includes('otd') || q.includes('bavaria') || q.includes('44962')) {
    const structured = attachSimulatedAgentMeta(buildDelayedDeliveriesBlock(), 'quality-delivery', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('great lakes') || q.includes('summarize') || q.includes('obligation')) {
    const structured = attachSimulatedAgentMeta(buildTotalExposureAndViolationsBlock(true), 'obligation', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('price') || q.includes('exceed') || q.includes('overbill') || q.includes('surcharge')) {
    const structured = attachSimulatedAgentMeta(buildPriceDiscrepancyBlock(), 'invoice-audit', preferredAgent)
    return { summaryText: structured.executiveSummary, structured }
  }

  const structured = attachSimulatedAgentMeta(
    buildTotalExposureAndViolationsBlock(false),
    'recovery-case',
    preferredAgent
  )
  return { summaryText: structured.executiveSummary, structured }
}

export function createInitialConversations(): AiConversation[] {
  const priceAnalysis = attachSimulatedAgentMeta(buildPriceDiscrepancyBlock(), 'invoice-audit', 'auto')
  const po44812 = attachSimulatedAgentMeta(buildPo44812Block(), 'invoice-audit', 'auto')
  const qualityAnalysis = attachSimulatedAgentMeta(buildQualityRejectionBlock(), 'quality-delivery', 'auto')

  const m1User: AiChatMessage = {
    id: 'msg-init-1',
    role: 'user',
    timestamp: '2026-12-09T09:10:00Z',
    content: 'Show purchase orders where invoiced prices exceed contracted prices.',
  }
  const m1Bot: AiChatMessage = {
    id: 'msg-init-2',
    role: 'assistant',
    timestamp: '2026-12-09T09:10:03Z',
    content: priceAnalysis.executiveSummary,
    structured: priceAnalysis,
  }

  return [
    {
      id: 'conv-price-discrepancies',
      title: 'Price & Surcharge Discrepancies (Q4)',
      updatedAt: '2026-12-09T09:10:03Z',
      category: 'Price Variance',
      messages: [m1User, m1Bot],
    },
    {
      id: 'conv-po-44812',
      title: 'PO-2026-44812 Investigation (RheinMetall)',
      updatedAt: '2026-12-08T16:45:00Z',
      category: 'Price Variance',
      messages: [
        {
          id: 'msg-init-3',
          role: 'user',
          timestamp: '2026-12-08T16:44:50Z',
          content: 'Investigate the discrepancy in PO-2026-44812 and find supporting emails.',
        },
        {
          id: 'msg-init-4',
          role: 'assistant',
          timestamp: '2026-12-08T16:45:00Z',
          content: po44812.executiveSummary,
          structured: po44812,
        },
      ],
    },
    {
      id: 'conv-quality-holds',
      title: 'Invoices Pending Quality Rejection',
      updatedAt: '2026-12-07T11:20:00Z',
      category: 'Quality',
      messages: [
        {
          id: 'msg-init-5',
          role: 'user',
          timestamp: '2026-12-07T11:19:52Z',
          content: 'Which invoices are pending due to quality rejection?',
        },
        {
          id: 'msg-init-6',
          role: 'assistant',
          timestamp: '2026-12-07T11:20:00Z',
          content: qualityAnalysis.executiveSummary,
          structured: qualityAnalysis,
        },
      ],
    },
  ]
}
