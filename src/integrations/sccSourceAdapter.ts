/**
 * SCC Read-Only Integration Consumer Adapter.
 *
 * ARCHITECTURAL BOUNDARY:
 * - SCC views (Executive Dashboard, Event Monitoring, Conversational AI) consume source-system
 *   projections and orchestrated events ONLY through this read-only adapter.
 * - SCC NEVER mutates ERP, Email, QMS, or Document Simulator records directly.
 * - When real independent simulator backends + n8n orchestration are deployed in later phases,
 *   ONLY this adapter layer switches from mock projections to live FastAPI/n8n ingestion endpoints.
 */

import { workspaceDemoStore } from '@/mocks/workspaceDemoStore'
import { qmsSimulatorStore } from '@/simulators/qms/qmsStore'
import { documentSimulatorStore } from '@/simulators/documents/documentStore'
import {
  n8nEventBus,
  SIMULATED_N8N_WORKFLOWS,
  type OrchestratedBusinessEvent,
  type SimulatedN8nWorkflowRoute,
} from './n8nOrchestrationAdapter'

export interface ReadOnlySourcePortfolioSnapshot {
  posUnderAssurance: number
  qualityExceptionsCount: number
  dmsDocumentsCount: number
  recentEvents: readonly OrchestratedBusinessEvent[]
  n8nWorkflows: readonly SimulatedN8nWorkflowRoute[]
}

export const sccSourceAdapter = {
  subscribe(listener: () => void): () => void {
    const unsubN8n = n8nEventBus.subscribe(listener)
    const unsubErpMail = workspaceDemoStore.subscribe(listener)
    const unsubQms = qmsSimulatorStore.subscribe(listener)
    const unsubDms = documentSimulatorStore.subscribe(listener)
    return () => {
      unsubN8n()
      unsubErpMail()
      unsubQms()
      unsubDms()
    }
  },

  getOrchestratedEvents(): readonly OrchestratedBusinessEvent[] {
    return n8nEventBus.getNormalizedEvents()
  },

  getN8nWorkflows(): readonly SimulatedN8nWorkflowRoute[] {
    return SIMULATED_N8N_WORKFLOWS
  },

  getReadOnlyPortfolioSnapshot(): ReadOnlySourcePortfolioSnapshot {
    const erp = workspaceDemoStore.getSnapshot()
    const qms = qmsSimulatorStore.getSnapshot()
    const dms = documentSimulatorStore.getSnapshot()
    return {
      posUnderAssurance: erp.erpPurchaseOrders.length,
      qualityExceptionsCount: qms.ncrs.filter((n) => n.status !== 'Resolved').length,
      dmsDocumentsCount: dms.documents.filter((d) => d.status === 'Published').length,
      recentEvents: n8nEventBus.getNormalizedEvents().slice(0, 5),
      n8nWorkflows: SIMULATED_N8N_WORKFLOWS,
    }
  },

  findReadOnlyErpPoByPrompt(promptLower: string) {
    const snap = workspaceDemoStore.getSnapshot()
    const po = snap.erpPurchaseOrders.find((p) => promptLower.includes(p.poNumber.toLowerCase()))
    if (!po) return null
    const grn = snap.erpGoodsReceipts.find((g) => g.poNumber === po.poNumber)
    const inv = snap.erpInvoices.find((i) => i.poNumber === po.poNumber)
    return { po, grn, inv }
  },
}
