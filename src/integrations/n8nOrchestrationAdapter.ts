/**
 * Simulated n8n Workflow Automation & Orchestration Boundary (UI-First Mock Adapter).
 *
 * ARCHITECTURAL BOUNDARY:
 * - Independent simulated source systems (ERP, Email, QMS, Document DMS) publish immutable
 *   webhook-style event envelopes into this simulated n8n orchestration layer.
 * - n8n coordinates routing, webhook normalization, and event delivery ONLY.
 * - n8n is NOT a source system and NOT the SCC assurance engine.
 * - SCC consumes normalized events and read-only source projections strictly via this boundary
 *   and NEVER directly mutates any source system's private records.
 */

import type { BusinessEventRecord, BusinessEventType } from '@/types/platformWorkspaces'

const N8N_EVENT_BUS_STORAGE_KEY = 'sim_n8n_event_bus_v1'

export type SimulatedSourceSystemKey = 'ERP' | 'EMAIL' | 'QMS' | 'DMS' | 'SCC_MONITOR'

export interface SimulatedN8nWorkflowRoute {
  workflowId: string
  name: string
  sourceSystem: SimulatedSourceSystemKey
  triggerType: 'Webhook' | 'Scheduled Poll'
  targetSccEndpoint: string
  status: 'Simulated — Active'
}

export const SIMULATED_N8N_WORKFLOWS: SimulatedN8nWorkflowRoute[] = [
  {
    workflowId: 'WF-ERP-01',
    name: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
    sourceSystem: 'ERP',
    triggerType: 'Webhook',
    targetSccEndpoint: 'POST /api/v1/ingestion/erp-events (Planned)',
    status: 'Simulated — Active',
  },
  {
    workflowId: 'WF-MAIL-02',
    name: 'Enterprise Mail Supplier Thread -> SCC Evidence Intake',
    sourceSystem: 'EMAIL',
    triggerType: 'Webhook',
    targetSccEndpoint: 'POST /api/v1/ingestion/email-evidence (Planned)',
    status: 'Simulated — Active',
  },
  {
    workflowId: 'WF-QMS-03',
    name: 'QMS Inspection & NCR Alert -> SCC Quality Assurance',
    sourceSystem: 'QMS',
    triggerType: 'Webhook',
    targetSccEndpoint: 'POST /api/v1/ingestion/qms-events (Planned)',
    status: 'Simulated — Active',
  },
  {
    workflowId: 'WF-DMS-04',
    name: 'SharePoint / DMS Document Publish -> SCC Document Intake',
    sourceSystem: 'DMS',
    triggerType: 'Webhook',
    targetSccEndpoint: 'POST /api/v1/ingestion/documents (Planned)',
    status: 'Simulated — Active',
  },
]

export interface OrchestratedBusinessEvent extends BusinessEventRecord {
  n8nWorkflowId: string
  n8nWorkflowName: string
  sourceKey: SimulatedSourceSystemKey
}

const INITIAL_ORCHESTRATED_EVENTS: OrchestratedBusinessEvent[] = [
  {
    id: 'evt-001',
    eventCode: 'EVT-2026-9041',
    eventType: 'Invoice Submitted',
    sourceSystem: 'Oracle Fusion AP',
    sourceKey: 'ERP',
    n8nWorkflowId: 'WF-ERP-01',
    n8nWorkflowName: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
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
    summary:
      'Invoice INV-GL-62918 exceeded MSA-2023-0891 Sec 6.3 alloy surcharge ceiling by $213,988 ($4,278.50 vs $3,840.00/MT).',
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
    sourceKey: 'ERP',
    n8nWorkflowId: 'WF-ERP-01',
    n8nWorkflowName: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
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
    summary:
      'Unit price mismatch detected on INV-RM-90441: billed $429.50 vs contracted $412.00 across 3,000 units (+$52,500).',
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
    sourceKey: 'EMAIL',
    n8nWorkflowId: 'WF-MAIL-02',
    n8nWorkflowName: 'Enterprise Mail Supplier Thread -> SCC Evidence Intake',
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
    summary:
      'Supplier confirmed air-freight replacement dispatch of 197 reworked TBC housings (AWB 774-9920-41).',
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
    sourceKey: 'QMS',
    n8nWorkflowId: 'WF-QMS-03',
    n8nWorkflowName: 'QMS Inspection & NCR Alert -> SCC Quality Assurance',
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
    summary:
      '197 of 2,400 turbine housings rejected on GRN-STR-88142 (64µm vs 90µm Annex D coating spec).',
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
    sourceKey: 'ERP',
    n8nWorkflowId: 'WF-ERP-01',
    n8nWorkflowName: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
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
    summary:
      'Partial delivery recorded on GRN-DET-73992: 1,020 received vs 1,200 ordered on PO-2026-44120 (-180 units).',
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
    sourceKey: 'ERP',
    n8nWorkflowId: 'WF-ERP-01',
    n8nWorkflowName: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    plant: 'Detroit Assembly (US-DET-01)',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    relatedRef: 'PO-2026-45108',
    timestamp: '2026-12-08T10:12:00Z',
    processingStatus: 'Processed',
    severity: 'Low',
    summary:
      'New PO-2026-45108 validated against MSA-2024-0142 price schedule ($412.00/unit x 1,500 EA = $618,000).',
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
    sourceKey: 'ERP',
    n8nWorkflowId: 'WF-ERP-01',
    n8nWorkflowName: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
    supplierId: 'sup-006',
    supplierName: 'Bavaria Heavy Packaging & Freight AG',
    plant: 'Monterrey Stamping (MX-MTY-03)',
    contractId: 'ctr-006',
    contractNumber: 'LOG-2025-0104',
    relatedRef: 'PO-2026-44962',
    timestamp: '2026-12-07T19:30:00Z',
    processingStatus: 'Pending Review',
    severity: 'Medium',
    summary:
      '4 containers on PO-2026-44962 delayed 72h at Veracruz customs; detention proof check queued.',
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
    sourceKey: 'ERP',
    n8nWorkflowId: 'WF-ERP-01',
    n8nWorkflowName: 'ERP PO / GRN / Invoice / Payment -> SCC Ingestion',
    supplierId: 'sup-008',
    supplierName: 'Deccan Castings & Forgings Pvt. Ltd.',
    plant: 'Pune Precision (IN-PNQ-04)',
    contractId: 'ctr-008',
    contractNumber: 'MSA-2025-0411',
    relatedRef: 'PAY-2026-7814',
    timestamp: '2026-12-07T17:50:00Z',
    processingStatus: 'Processed',
    severity: 'Low',
    summary:
      'Auto-approved 3-way match payment $695,520 released for INV-DC-55102 (0% variance).',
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
    sourceKey: 'SCC_MONITOR',
    n8nWorkflowId: 'WF-DMS-04',
    n8nWorkflowName: 'SharePoint / DMS Document Publish -> SCC Document Intake',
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
    summary:
      'FY26 annual 3.5% retroactive volume rebate threshold (24,000 units) crossed — $94,200 credit note due Dec 20.',
    payloadPreview: {
      clause: 'Sec 4.2 — Tiered Volume Rebate',
      ytdUnits: 25840,
      rebateDueUsd: 94200,
    },
  },
]

class N8nOrchestrationEventBus {
  private events: OrchestratedBusinessEvent[]
  private listeners = new Set<() => void>()

  constructor() {
    this.events = this.load()
  }

  private load(): OrchestratedBusinessEvent[] {
    try {
      const raw = window.localStorage.getItem(N8N_EVENT_BUS_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as OrchestratedBusinessEvent[]
        if (Array.isArray(parsed) && parsed.length > 0) return parsed
      }
    } catch {
      // Fall back to clean seed events
    }
    return INITIAL_ORCHESTRATED_EVENTS
  }

  private persist(): void {
    try {
      window.localStorage.setItem(N8N_EVENT_BUS_STORAGE_KEY, JSON.stringify(this.events))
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

  /**
   * Called strictly by independent source simulators to publish webhook events into n8n.
   */
  publishFromSource(input: {
    sourceKey: SimulatedSourceSystemKey
    eventType: BusinessEventType
    sourceSystem: BusinessEventRecord['sourceSystem']
    supplierId: string
    supplierName: string
    plant: string
    contractId?: string
    contractNumber?: string
    relatedRef: string
    processingStatus: BusinessEventRecord['processingStatus']
    severity: BusinessEventRecord['severity']
    relatedCaseId?: string
    relatedCaseNumber?: string
    correlationChainId?: string
    summary: string
    payloadPreview: Record<string, string | number>
  }): OrchestratedBusinessEvent {
    const route =
      SIMULATED_N8N_WORKFLOWS.find((w) => w.sourceSystem === input.sourceKey) ??
      SIMULATED_N8N_WORKFLOWS[0]

    const event: OrchestratedBusinessEvent = {
      id: `evt-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      eventCode: `EVT-2026-${9100 + this.events.length}`,
      eventType: input.eventType,
      sourceSystem: input.sourceSystem,
      sourceKey: input.sourceKey,
      n8nWorkflowId: route.workflowId,
      n8nWorkflowName: route.name,
      supplierId: input.supplierId,
      supplierName: input.supplierName,
      plant: input.plant,
      contractId: input.contractId,
      contractNumber: input.contractNumber,
      relatedRef: input.relatedRef,
      timestamp: new Date().toISOString(),
      processingStatus: input.processingStatus,
      severity: input.severity,
      relatedCaseId: input.relatedCaseId,
      relatedCaseNumber: input.relatedCaseNumber,
      correlationChainId: input.correlationChainId,
      summary: input.summary,
      payloadPreview: input.payloadPreview,
    }

    this.events = [event, ...this.events]
    this.persist()
    return event
  }

  /**
   * Read-only consumer method for SCC Event Monitoring & Executive Dashboard.
   */
  getNormalizedEvents(): readonly OrchestratedBusinessEvent[] {
    return this.events
  }

  resetEvents(): void {
    this.events = INITIAL_ORCHESTRATED_EVENTS
    this.persist()
  }
}

export const n8nEventBus = new N8nOrchestrationEventBus()
