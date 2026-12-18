import type { RiskLevel } from './supplier'

export type MatchStatus =
  | 'Matched'
  | 'Price Variance'
  | 'Quantity Shortfall'
  | 'Quality Hold'
  | 'Unapproved Surcharge'

export interface GoodsReceiptRecord {
  id: string
  poNumber: string
  grnNumber: string
  invoiceNumber: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  plant: string
  materialSku: string
  materialDescription: string
  receivedDate: string
  orderedQty: number
  receivedQty: number
  acceptedQty: number
  rejectedQty: number
  contractedUnitPriceUsd: number
  invoicedUnitPriceUsd: number
  invoiceTotalUsd: number
  expectedTotalUsd: number
  varianceUsd: number
  matchStatus: MatchStatus
  qualityCertificateRef: string
}

export type WorkOrderVerificationStatus =
  | 'Verified'
  | 'SLA Breach'
  | 'Rate Card Overbill'
  | 'Missing Sign-off'
  | 'Disputed'

export interface MaintenanceWorkOrder {
  id: string
  workOrderNumber: string
  invoiceNumber: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  plant: string
  assetTag: string
  serviceScope: string
  scheduledDate: string
  completedDate: string
  slaTargetHours: number
  actualResponseHours: number
  contractedHourlyRateUsd: number
  billedHourlyRateUsd: number
  billedHours: number
  approvedHours: number
  billedTotalUsd: number
  verifiedTotalUsd: number
  varianceUsd: number
  status: WorkOrderVerificationStatus
  plantEngineerSignOff: string | null
}

export type ExceptionDomain = 'Goods' | 'Services' | 'Pricing & Rebate' | 'Quality' | 'SLA'

export type ExceptionStatus =
  | 'Open'
  | 'Under Investigation'
  | 'Case Created'
  | 'Pending Supplier Response'
  | 'Recovered'
  | 'Dismissed'

export interface ComplianceException {
  id: string
  exceptionCode: string
  title: string
  domain: ExceptionDomain
  severity: RiskLevel
  status: ExceptionStatus
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  clauseRef: string
  plant: string
  sourceReference: string
  detectedDate: string
  financialImpactUsd: number
  confidencePct: number
  assignedTo: string
  evidenceSummary: string
  linkedCaseId?: string
}

export type AssuranceCaseStatus =
  | 'Draft Evidence Pack'
  | 'Internal Review'
  | 'Issued to Supplier'
  | 'Supplier Disputed'
  | 'Settlement Agreed'
  | 'Closed - Recovered'

export interface AssuranceCase {
  id: string
  caseNumber: string
  title: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  domain: ExceptionDomain
  severity: RiskLevel
  status: AssuranceCaseStatus
  claimAmountUsd: number
  agreedRecoveryUsd: number
  openedDate: string
  targetResolutionDate: string
  owner: string
  linkedExceptionIds: string[]
  evidenceCount: number
  clauseCitations: string[]
  nextAction: string
}

export interface CreateAssuranceCasePayload {
  title: string
  supplierId: string
  contractId: string
  domain: ExceptionDomain
  severity: RiskLevel
  claimAmountUsd: number
  targetResolutionDate: string
  owner: string
  clauseCitations: string[]
  nextAction: string
}

export type RecoveryStatus =
  | 'Identified'
  | 'Credit Note Requested'
  | 'Debit Memo Issued'
  | 'Offset Against Invoice'
  | 'Settled'

export interface RecoveryClaim {
  id: string
  claimRef: string
  caseId: string
  caseNumber: string
  supplierId: string
  supplierName: string
  contractNumber: string
  recoveryMechanism: 'Credit Note' | 'Invoice Offset' | 'SLA Service Credit' | 'Volume Rebate True-Up'
  claimAmountUsd: number
  recoveredAmountUsd: number
  status: RecoveryStatus
  dueDate: string
  financeOwner: string
}
