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

import {
  INITIAL_ASSURANCE_CASES,
  INITIAL_CONTRACTS,
  INITIAL_EXCEPTIONS,
  INITIAL_GOODS_RECEIPTS,
  INITIAL_SUPPLIERS,
  RECOVERY_CLAIMS,
} from '@/mocks/manufacturingData'
import { erpSimulatorStore } from '@/simulators/erp/erpStore'
import { emailSimulatorStore } from '@/simulators/email/emailStore'
import {
  qmsSimulatorStore,
  type QmsCertificate,
  type QmsInspectionLot,
  type QmsNcrRecord,
} from '@/simulators/qms/qmsStore'
import {
  documentSimulatorStore,
  type DmsDocumentRecord,
} from '@/simulators/documents/documentStore'
import {
  n8nEventBus,
  SIMULATED_N8N_WORKFLOWS,
  type OrchestratedBusinessEvent,
  type SimulatedN8nWorkflowRoute,
} from './n8nOrchestrationAdapter'
import { computeDynamicCorrelationChains } from '@/domain/evidenceCorrelationEngine'
import type {
  AiCitation,
  CorrelationChain,
  ErpGoodsReceipt,
  ErpInvoice,
  ErpPurchaseOrder,
  SimulatedEmail,
} from '@/types/platformWorkspaces'
import type { Contract } from '@/types/contract'
import type {
  AssuranceCase,
  ComplianceException,
  GoodsReceiptRecord,
  RecoveryClaim,
} from '@/types/assurance'
import type { Supplier } from '@/types/supplier'

export interface ReadOnlySourcePortfolioSnapshot {
  posUnderAssurance: number
  qualityExceptionsCount: number
  dmsDocumentsCount: number
  recentEvents: readonly OrchestratedBusinessEvent[]
  n8nWorkflows: readonly SimulatedN8nWorkflowRoute[]
}

export type ResolvedCitationRecord =
  | {
      kind: 'Contract'
      found: true
      contract: Contract
      matchedClauseHint?: string
      dmsDocument?: DmsDocumentRecord
    }
  | {
      kind: 'Purchase Order'
      found: true
      po: ErpPurchaseOrder
      grn?: ErpGoodsReceipt
      invoice?: ErpInvoice
      goodsReceiptAudit?: GoodsReceiptRecord
    }
  | {
      kind: 'Goods Receipt'
      found: true
      grnAudit?: GoodsReceiptRecord
      erpGrn?: ErpGoodsReceipt
      qmsLot?: QmsInspectionLot
    }
  | {
      kind: 'Invoice'
      found: true
      invoice?: ErpInvoice
      grnAudit?: GoodsReceiptRecord
      po?: ErpPurchaseOrder
    }
  | {
      kind: 'Quality NCR'
      found: true
      ncr: QmsNcrRecord
      lot?: QmsInspectionLot
      certificate?: QmsCertificate
    }
  | {
      kind: 'Email'
      found: true
      email: SimulatedEmail
      additionalEmails: SimulatedEmail[]
    }
  | {
      kind: 'Document'
      found: true
      document: DmsDocumentRecord
      linkedContract?: Contract
    }
  | {
      kind: 'Assurance Case'
      found: true
      assuranceCase: AssuranceCase
      linkedExceptions: ComplianceException[]
      recoveryClaims: RecoveryClaim[]
    }
  | {
      kind: 'Unresolved'
      found: false
      citation: AiCitation
    }

export const sccSourceAdapter = {
  subscribe(listener: () => void): () => void {
    const unsubN8n = n8nEventBus.subscribe(listener)
    const unsubErp = erpSimulatorStore.subscribe(listener)
    const unsubEmail = emailSimulatorStore.subscribe(listener)
    const unsubQms = qmsSimulatorStore.subscribe(listener)
    const unsubDms = documentSimulatorStore.subscribe(listener)
    return () => {
      unsubN8n()
      unsubErp()
      unsubEmail()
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
    const erp = erpSimulatorStore.getSnapshot()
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

  getDynamicCorrelationChains(): CorrelationChain[] {
    const erp = erpSimulatorStore.getSnapshot()
    const mail = emailSimulatorStore.getSnapshot()
    const qms = qmsSimulatorStore.getSnapshot()
    const dms = documentSimulatorStore.getSnapshot()
    return computeDynamicCorrelationChains({
      contracts: INITIAL_CONTRACTS,
      exceptions: INITIAL_EXCEPTIONS,
      assuranceCases: INITIAL_ASSURANCE_CASES,
      erpPurchaseOrders: erp.erpPurchaseOrders,
      erpGoodsReceipts: erp.erpGoodsReceipts,
      erpQualityRecords: erp.erpQualityRecords,
      erpInvoices: erp.erpInvoices,
      qmsInspectionLots: qms.inspectionLots,
      qmsNcrs: qms.ncrs,
      qmsCertificates: qms.certificates,
      dmsDocuments: dms.documents,
      emails: mail.emails,
      events: n8nEventBus.getNormalizedEvents(),
    })
  },

  getDynamicCorrelationChainByPo(poNumber: string): CorrelationChain | undefined {
    const target = poNumber.trim().toUpperCase()
    return this.getDynamicCorrelationChains().find((c) => c.poNumber.toUpperCase() === target)
  },

  findReadOnlyErpPoByPrompt(promptLower: string) {
    const erp = erpSimulatorStore.getSnapshot()
    const po = erp.erpPurchaseOrders.find((p) => promptLower.includes(p.poNumber.toLowerCase()))
    if (!po) return null
    const grns = erp.erpGoodsReceipts.filter((g) => g.poNumber === po.poNumber)
    const invs = erp.erpInvoices.filter((i) => i.poNumber === po.poNumber)
    return { po, grn: grns[0], grns, inv: invs[0], invs }
  },

  getReadOnlySupplierEvidence(supplierId: string): {
    supplier?: Supplier
    contracts: Contract[]
    goodsReceipts: GoodsReceiptRecord[]
    cases: AssuranceCase[]
    exceptions: ComplianceException[]
    emails: SimulatedEmail[]
    ncrs: QmsNcrRecord[]
    dmsDocs: DmsDocumentRecord[]
  } {
    const mail = emailSimulatorStore.getSnapshot()
    const qms = qmsSimulatorStore.getSnapshot()
    const dms = documentSimulatorStore.getSnapshot()
    return {
      supplier: INITIAL_SUPPLIERS.find((s) => s.id === supplierId),
      contracts: INITIAL_CONTRACTS.filter((c) => c.supplierId === supplierId),
      goodsReceipts: INITIAL_GOODS_RECEIPTS.filter((g) => g.supplierId === supplierId),
      cases: INITIAL_ASSURANCE_CASES.filter((c) => c.supplierId === supplierId),
      exceptions: INITIAL_EXCEPTIONS.filter((e) => e.supplierId === supplierId),
      emails: mail.emails.filter((e) => e.supplierId === supplierId),
      ncrs: qms.ncrs.filter((n) => n.supplierId === supplierId),
      dmsDocs: dms.documents.filter((d) => d.supplierId === supplierId),
    }
  },

  resolveCitationRecord(citation: AiCitation): ResolvedCitationRecord {
    const refUpper = citation.reference.toUpperCase()
    const erp = erpSimulatorStore.getSnapshot()
    const mail = emailSimulatorStore.getSnapshot()
    const qms = qmsSimulatorStore.getSnapshot()
    const dms = documentSimulatorStore.getSnapshot()

    if (citation.type === 'Contract') {
      const routeId = citation.route?.startsWith('/contracts/')
        ? citation.route.replace('/contracts/', '')
        : undefined
      const contract =
        INITIAL_CONTRACTS.find((c) => refUpper.includes(c.contractNumber.toUpperCase())) ??
        (routeId ? INITIAL_CONTRACTS.find((c) => c.id === routeId) : undefined)
      if (contract) {
        const dmsDocument = dms.documents.find(
          (d) =>
            d.contractNumber?.toUpperCase() === contract.contractNumber.toUpperCase() &&
            d.status === 'Published'
        )
        const clauseHint = citation.reference
          .replace(contract.contractNumber, '')
          .trim()
        return {
          kind: 'Contract',
          found: true,
          contract,
          matchedClauseHint: clauseHint || undefined,
          dmsDocument,
        }
      }
    }

    if (citation.type === 'Purchase Order') {
      const po = erp.erpPurchaseOrders.find((p) =>
        refUpper.includes(p.poNumber.toUpperCase())
      )
      if (po) {
        return {
          kind: 'Purchase Order',
          found: true,
          po,
          grn: erp.erpGoodsReceipts.find((g) => g.poNumber === po.poNumber),
          invoice: erp.erpInvoices.find((i) => i.poNumber === po.poNumber),
          goodsReceiptAudit: INITIAL_GOODS_RECEIPTS.find((g) => g.poNumber === po.poNumber),
        }
      }
    }

    if (citation.type === 'Goods Receipt') {
      const grnAudit = INITIAL_GOODS_RECEIPTS.find((g) =>
        refUpper.includes(g.grnNumber.toUpperCase())
      )
      const erpGrn = erp.erpGoodsReceipts.find((g) =>
        refUpper.includes(g.grnNumber.toUpperCase())
      )
      const qmsLot = qms.inspectionLots.find((l) =>
        refUpper.includes(l.grnNumber.toUpperCase())
      )
      if (grnAudit || erpGrn || qmsLot) {
        return {
          kind: 'Goods Receipt',
          found: true,
          grnAudit,
          erpGrn,
          qmsLot,
        }
      }
    }

    if (citation.type === 'Invoice') {
      const invoice = erp.erpInvoices.find((i) =>
        refUpper.includes(i.invoiceNumber.toUpperCase())
      )
      const grnAudit = INITIAL_GOODS_RECEIPTS.find((g) =>
        refUpper.includes(g.invoiceNumber.toUpperCase())
      )
      const poNumber = invoice?.poNumber ?? grnAudit?.poNumber
      const po = poNumber
        ? erp.erpPurchaseOrders.find((p) => p.poNumber === poNumber)
        : undefined
      if (invoice || grnAudit) {
        return {
          kind: 'Invoice',
          found: true,
          invoice,
          grnAudit,
          po,
        }
      }
    }

    if (citation.type === 'Quality NCR') {
      const ncr = qms.ncrs.find((n) => refUpper.includes(n.ncrNumber.toUpperCase()))
      if (ncr) {
        const lot = qms.inspectionLots.find(
          (l) => l.lotNumber === ncr.lotNumber || l.grnNumber === ncr.grnNumber
        )
        const certificate = qms.certificates.find((c) => c.grnNumber === ncr.grnNumber)
        return {
          kind: 'Quality NCR',
          found: true,
          ncr,
          lot,
          certificate,
        }
      }
    }

    if (citation.type === 'Email') {
      const matchedEmails: SimulatedEmail[] = []
      for (const em of mail.emails) {
        const suffix = em.emailCode.split('-').pop() ?? ''
        if (
          refUpper.includes(em.emailCode.toUpperCase()) ||
          (suffix.length === 3 && new RegExp(`\\b${suffix}\\b`).test(refUpper))
        ) {
          matchedEmails.push(em)
        }
      }
      if (matchedEmails.length > 0) {
        return {
          kind: 'Email',
          found: true,
          email: matchedEmails[0],
          additionalEmails: matchedEmails.slice(1),
        }
      }
    }

    if (citation.type === 'Document') {
      const document = dms.documents.find(
        (d) =>
          refUpper.includes(d.dmsDocId.toUpperCase()) ||
          refUpper.includes(d.fileName.toUpperCase())
      )
      if (document) {
        const linkedContract = document.contractNumber
          ? INITIAL_CONTRACTS.find(
              (c) => c.contractNumber.toUpperCase() === document.contractNumber!.toUpperCase()
            )
          : undefined
        return {
          kind: 'Document',
          found: true,
          document,
          linkedContract,
        }
      }
    }

    if (citation.type === 'Assurance Case') {
      const routeId = citation.route?.startsWith('/assurance-cases/')
        ? citation.route.replace('/assurance-cases/', '')
        : undefined
      const assuranceCase =
        INITIAL_ASSURANCE_CASES.find((c) => refUpper.includes(c.caseNumber.toUpperCase())) ??
        (routeId ? INITIAL_ASSURANCE_CASES.find((c) => c.id === routeId) : undefined)
      if (assuranceCase) {
        const linkedExceptions = INITIAL_EXCEPTIONS.filter(
          (e) =>
            assuranceCase.linkedExceptionIds.includes(e.id) ||
            e.linkedCaseId === assuranceCase.id
        )
        const recoveryClaims = RECOVERY_CLAIMS.filter((r) => r.caseId === assuranceCase.id)
        return {
          kind: 'Assurance Case',
          found: true,
          assuranceCase,
          linkedExceptions,
          recoveryClaims,
        }
      }
    }

    return { kind: 'Unresolved', found: false, citation }
  },
}
