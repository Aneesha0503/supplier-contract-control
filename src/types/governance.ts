export type DocumentCategory =
  | 'Executed Contract'
  | 'Amendment / Addendum'
  | 'Quality Inspection Certificate'
  | 'Goods Receipt Note'
  | 'Supplier Invoice'
  | 'Service Completion Report'
  | 'Assurance Evidence Pack'

export type DocumentVerificationState = 'Indexed & Verified' | 'Pending Extraction' | 'Needs Review'

export interface RepositoryDocument {
  id: string
  documentCode: string
  fileName: string
  category: DocumentCategory
  supplierId: string
  supplierName: string
  contractId?: string
  contractNumber?: string
  plant: string
  uploadedBy: string
  uploadedAt: string
  fileSizeKb: number
  version: string
  verificationState: DocumentVerificationState
  extractedClausesCount: number
}

export type ApprovalStatus = 'Pending Approval' | 'Approved' | 'Changes Requested' | 'Escalated'

export interface ApprovalWorkflowItem {
  id: string
  workflowCode: string
  title: string
  workflowType: 'Recovery Claim Issuance' | 'Contract Deviation Waiver' | 'Supplier Probation Escalation' | 'Credit Memo Settlement'
  supplierName: string
  contractNumber: string
  amountUsd: number
  currentStage: string
  approverRole: string
  assignedApprover: string
  submittedBy: string
  submittedAt: string
  slaDueDate: string
  status: ApprovalStatus
}

export interface AuditLogEntry {
  id: string
  timestamp: string
  actorName: string
  actorRole: string
  action: string
  module:
    | 'Suppliers'
    | 'Contracts'
    | 'Goods Assurance'
    | 'Services Assurance'
    | 'Assurance Cases'
    | 'Workflows'
    | 'Settings'
  entityRef: string
  plant: string
  outcome: 'Success' | 'Flagged' | 'Rejected'
  details: string
}

export interface PlatformSettings {
  apiBaseUrl: string
  useMockData: boolean
  priceVarianceTolerancePct: number
  quantityShortfallTolerancePct: number
  autoEscalateThresholdUsd: number
  dualApprovalThresholdUsd: number
  defaultCurrency: 'USD' | 'EUR'
  erpSyncSchedule: 'Hourly' | 'Every 4 Hours' | 'Daily 02:00 UTC'
  notifyProcurementLeads: boolean
  notifyPlantControllers: boolean
}
