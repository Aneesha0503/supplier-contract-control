import type { RiskLevel } from './supplier'

// 1 & 12. Evidence Comparison & Provenance + Verified Closure Gate
export interface EvidenceComparisonItem {
  id: string
  topic: string
  contractClauseRef: string
  contractExcerpt: string
  sourceSystem: 'SAP S/4HANA MM' | 'Manhattan WMS' | 'ETQ Reliance QMS' | 'Oracle Fusion AP' | 'IBM Maximo CMMS'
  sourceDocumentRef: string
  sourceExcerpt: string
  provenanceHash: string
  capturedAt: string
  discrepancyFinding: string
  verifiedByHuman: boolean
  verifiedBy?: string
}

export interface CaseClosureGateItem {
  id: string
  label: string
  category: 'Evidence Provenance' | 'Financial Settlement' | 'Corrective Action' | 'Governance Approval'
  satisfied: boolean
  reference: string
}

// 3. Supplier Communication & Clarification
export type ClarificationDirection = 'Outbound Request' | 'Supplier Response' | 'Internal Escalation Note'

export interface SupplierClarificationMessage {
  id: string
  direction: ClarificationDirection
  senderName: string
  senderOrganization: string
  sentAt: string
  subject: string
  body: string
  responseDueDate?: string
  attachmentRef?: string
  isSimulatedDispatch: boolean
}

export interface CreateClarificationPayload {
  direction: ClarificationDirection
  subject: string
  body: string
  responseDueDate?: string
  attachmentRef?: string
}

// 4. Corrective Action Tracking (CAPA / 8D)
export type CapaStatus = 'Open' | 'In Progress' | 'Verification Pending' | 'Verified Closed'

export interface CorrectiveActionItem {
  id: string
  capaCode: string
  title: string
  rootCauseCategory: 'Pricing & Billing Controls' | 'Process / Quality Spec' | 'Inventory & Logistics' | 'SLA Dispatch'
  ownerName: string
  ownerOrganization: 'Supplier' | 'Internal Quality' | 'Internal Procurement'
  dueDate: string
  status: CapaStatus
  verificationCriteria: string
  lastUpdatedAt: string
}

export interface CreateCapaPayload {
  title: string
  rootCauseCategory: CorrectiveActionItem['rootCauseCategory']
  ownerName: string
  ownerOrganization: CorrectiveActionItem['ownerOrganization']
  dueDate: string
  verificationCriteria: string
}

// 7. Contract Amendment & Version History
export type AmendmentStatus = 'Executed' | 'Executed Active' | 'Superseded' | 'In Legal Review'

export interface ContractAmendmentVersion {
  id: string
  contractId?: string
  versionNumber?: string
  /** Backend serializer emits `version`; normalized in `contractService.ts`. */
  version?: string
  amendmentCode: string
  title: string
  effectiveDate: string
  status: AmendmentStatus | string
  commercialDeltaUsd: number | null
  modifiedClauses?: string[]
  legalApprover?: string | null
  changeSummary?: string
  /** Backend serializer emits `summary`; normalized in `contractService.ts`. */
  summary?: string
}

// 8. Partial Delivery & Multiple GRN Reconciliation
export interface PartialGrnDelivery {
  grnNumber: string
  deliveryDate: string
  bolRef: string
  receivedQty: number
  acceptedQty: number
  rejectedQty: number
  invoiceRef: string
  invoicedQty: number
  status: 'Accepted' | 'Short-Shipped' | 'Quality Hold'
}

// 9. Recovery Calculation Breakdown
export interface RecoveryCalculationLine {
  id: string
  lineLabel: string
  ruleCode: string
  clauseRef: string
  basisDescription: string
  contractedUnitAmountUsd: number
  billedUnitAmountUsd: number
  allowedVariancePct: number
  qualifyingUnits: number
  uom: string
  adjustmentUsd: number
}

// 10. Document Version & Superseded Lineage
export interface DocumentVersionRecord {
  id: string
  version: string
  documentCode: string
  fileName: string
  uploadedAt: string
  uploadedBy: string
  status: 'Active' | 'Superseded' | 'Draft'
  supersededByVersion?: string
  changeNote: string
  sha256Short: string
}

// 2. Exception Triage Mutation
export interface UpdateExceptionTriagePayload {
  exceptionId: string
  status?: 'Open' | 'Under Investigation' | 'Case Created' | 'Pending Supplier Response' | 'Recovered' | 'Dismissed'
  severity?: RiskLevel
  assignedTo?: string
}
