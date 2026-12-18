import {
  INITIAL_ASSURANCE_CASES,
  INITIAL_CONTRACTS,
  INITIAL_EXCEPTIONS,
  INITIAL_GOODS_RECEIPTS,
  INITIAL_SUPPLIERS,
} from '@/mocks/manufacturingData'
import { workspaceDemoStore } from '@/mocks/workspaceDemoStore'
import { formatCurrency } from '@/domain/formatters'
import type { AiChatMessage, AiConversation, AiStructuredBlock } from '@/types/platformWorkspaces'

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

export function generateAiAnalysis(prompt: string): {
  summaryText: string
  structured: AiStructuredBlock
} {
  const q = prompt.toLowerCase()

  // Also check dynamically created ERP simulator invoices if user asks about them
  const liveSnapshot = workspaceDemoStore.getSnapshot()
  const matchedSimPo = liveSnapshot.erpPurchaseOrders.find((po) =>
    q.includes(po.poNumber.toLowerCase())
  )

  if (q.includes('44812') || q.includes('rheinmetall') || q.includes('90441') || q.includes('po-1024')) {
    const structured = buildPo44812Block()
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('quality') || q.includes('rejection') || q.includes('vanguard') || q.includes('ncr') || q.includes('44651')) {
    const structured = buildQualityRejectionBlock()
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('quantity') || q.includes('complete') || q.includes('44120') || q.includes('apex') || q.includes('partial')) {
    const structured = buildQuantityCheckBlock()
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('delay') || q.includes('late') || q.includes('otd') || q.includes('bavaria') || q.includes('44962')) {
    const structured = buildDelayedDeliveriesBlock()
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('great lakes') || q.includes('summarize') || q.includes('obligation')) {
    const structured = buildTotalExposureAndViolationsBlock(true)
    return { summaryText: structured.executiveSummary, structured }
  }
  if (q.includes('price') || q.includes('exceed') || q.includes('overbill') || q.includes('surcharge')) {
    const structured = buildPriceDiscrepancyBlock()
    return { summaryText: structured.executiveSummary, structured }
  }
  if (matchedSimPo) {
    const inv = liveSnapshot.erpInvoices.find((i) => i.poNumber === matchedSimPo.poNumber)
    const grn = liveSnapshot.erpGoodsReceipts.find((g) => g.poNumber === matchedSimPo.poNumber)
    const variance = inv?.varianceUsd ?? 0
    const structured: AiStructuredBlock = {
      executiveSummary: `Correlated ERP record ${matchedSimPo.poNumber} for ${matchedSimPo.supplierName} under contract ${matchedSimPo.contractNumber}: ordered ${matchedSimPo.orderedQty} ${matchedSimPo.materialSku} @ ${formatCurrency(matchedSimPo.unitPriceUsd)}. ${variance > 0 ? `Detected ${formatCurrency(variance)} billing variance.` : 'No billing variance detected so far.'}`,
      status: variance > 0 ? 'Potential Discrepancy' : 'Compliant',
      confidencePct: 94,
      evidenceCompletenessPct: grn && inv ? 100 : 70,
      supplier: {
        id: matchedSimPo.supplierId,
        name: matchedSimPo.supplierName,
        code: matchedSimPo.supplierCode,
        plant: matchedSimPo.plant,
      },
      contract: {
        id: matchedSimPo.contractId,
        number: matchedSimPo.contractNumber,
        obligationClause: 'Contract Price & Quantity Schedule',
        obligationTitle: `${matchedSimPo.materialDescription}`,
      },
      financialImpact:
        variance > 0
          ? {
              amountUsd: variance,
              label: 'Detected ERP Invoice Variance',
              calculationNote: `Invoiced ${formatCurrency(inv?.invoiceAmountUsd ?? 0)} vs contracted ${formatCurrency(inv?.contractedAmountUsd ?? 0)}.`,
            }
          : undefined,
      keyFindings: [
        `ERP PO Status: ${matchedSimPo.status} (Expected delivery: ${matchedSimPo.expectedDeliveryDate}).`,
        grn
          ? `Goods Receipt ${grn.grnNumber}: ${grn.receivedQty} received, ${grn.acceptedQty} accepted, ${grn.rejectedQty} rejected.`
          : 'No Goods Receipt recorded yet in WMS/ERP.',
        inv
          ? `Invoice ${inv.invoiceNumber}: ${formatCurrency(inv.invoiceAmountUsd)} (${inv.invoiceStatus} / ${inv.paymentStatus}).`
          : 'No supplier invoice posted yet.',
      ],
      expectedVsActual: [
        {
          label: `${matchedSimPo.poNumber} (${matchedSimPo.materialSku})`,
          expected: `${matchedSimPo.orderedQty} @ ${formatCurrency(matchedSimPo.unitPriceUsd)}`,
          actual: grn ? `${grn.acceptedQty} accepted` : 'Pending receipt',
          variance: variance > 0 ? formatCurrency(variance) : '$0',
          status: variance > 0 ? 'Price Variance' : 'Matched',
        },
      ],
      citations: [
        {
          id: `cit-sim-${matchedSimPo.id}`,
          type: 'Purchase Order',
          reference: matchedSimPo.poNumber,
          sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
          excerpt: `${matchedSimPo.orderedQty} ${matchedSimPo.materialSku} @ ${formatCurrency(matchedSimPo.unitPriceUsd)} for ${matchedSimPo.plant}.`,
          verified: true,
          route: '/erp-simulator',
        },
      ],
      recommendedAction:
        variance > 0
          ? 'Initiate an On-Demand Assurance Check or open a formal Assurance Case to recover the variance.'
          : 'Continue standard continuous monitoring until goods receipt and invoice post.',
      relatedRefs: {
        poNumber: matchedSimPo.poNumber,
        invoiceNumber: inv?.invoiceNumber,
      },
      followUpQuestions: [
        'Show purchase orders where invoiced prices exceed contracted prices.',
        'What is the total potential financial exposure across all active suppliers?',
      ],
    }
    return { summaryText: structured.executiveSummary, structured }
  }

  const structured = buildTotalExposureAndViolationsBlock(false)
  return { summaryText: structured.executiveSummary, structured }
}

export function createInitialConversations(): AiConversation[] {
  const priceAnalysis = buildPriceDiscrepancyBlock()
  const po44812 = buildPo44812Block()
  const qualityAnalysis = buildQualityRejectionBlock()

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
