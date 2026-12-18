import type { DocumentCategory } from './governance'
import type { RiskLevel } from './supplier'

// 1. Document Ingestion & Processing
export type IngestionStatus =
  | 'Queued'
  | 'Extracting'
  | 'Needs Verification'
  | 'Verified'
  | 'Failed'

export interface ExtractedFieldItem {
  id: string
  fieldName: string
  extractedValue: string
  sourcePage: number
  confidencePct: number
  verified: boolean
  flaggedIssue?: string
}

export interface DocumentIngestionJob {
  id: string
  jobCode: string
  fileName: string
  category: DocumentCategory
  supplierId: string
  supplierName: string
  contractNumber?: string
  plant: string
  uploadedBy: string
  uploadedAt: string
  fileSizeKb: number
  status: IngestionStatus
  extractionProgressPct: number
  currentStep: string
  retryCount: number
  errorMessage?: string
  extractedFields: ExtractedFieldItem[]
}

export interface StageDocumentUploadPayload {
  fileName: string
  category: DocumentCategory
  supplierId: string
  contractNumber?: string
  plant: string
  uploadedBy: string
}

// 2. Reconciliation Workspace
export type ReconciliationState =
  | 'Matched'
  | 'Mismatched'
  | 'Missing Evidence'
  | 'Pending Evidence'

export interface ReconciliationStepCheck {
  stageKey: string
  stageLabel: string
  leftSourceLabel: string
  leftValue: string
  rightSourceLabel: string
  rightValue: string
  state: ReconciliationState
  varianceNote: string
}

export interface GoodsReconciliationRow {
  id: string
  referenceCode: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  plant: string
  materialSku: string
  materialDescription: string
  overallState: ReconciliationState
  financialDeltaUsd: number
  contractVsPo: ReconciliationStepCheck
  poVsGrn: ReconciliationStepCheck
  grnVsQuality: ReconciliationStepCheck
  acceptedVsInvoice: ReconciliationStepCheck
}

export interface ServiceReconciliationRow {
  id: string
  referenceCode: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  plant: string
  assetTag: string
  serviceScope: string
  overallState: ReconciliationState
  financialDeltaUsd: number
  contractedVsPerformed: ReconciliationStepCheck
  performedVsAccepted: ReconciliationStepCheck
  acceptedVsInvoiced: ReconciliationStepCheck
}

// 3. Supplier Assurance Case Investigation Timeline
export type InvestigationStageName =
  | 'Exception Detection'
  | 'Evidence Collection'
  | 'AI Investigation'
  | 'Human Review'
  | 'Supplier Clarification'
  | 'Corrective Action'
  | 'Recovery Approval'
  | 'Verified Closure'

export type InvestigationStageStatus =
  | 'Completed'
  | 'In Progress'
  | 'Blocked'
  | 'Pending'

export interface CaseTimelineStage {
  id: string
  order: number
  stage: InvestigationStageName
  status: InvestigationStageStatus
  actor: string
  actorType: 'System' | 'AI Verification Engine' | 'Human Reviewer' | 'Supplier'
  timestamp: string | null
  summary: string
  evidenceRefs: string[]
  confidencePct?: number
}

// 4. Compliance Rules & Tolerances
export type ComplianceRuleCategory =
  | 'Quantity Tolerance'
  | 'Price Variance'
  | 'Quality Acceptance'
  | 'Service SLA Threshold'
  | 'Recovery Calculation'

export interface ComplianceRule {
  id: string
  ruleCode: string
  name: string
  category: ComplianceRuleCategory
  scope: string
  conditionExpression: string
  thresholdValue: string
  recoveryFormula: string
  severityOnBreach: RiskLevel
  enabled: boolean
  lastUpdatedAt: string
  updatedBy: string
}

export interface UpdateComplianceRulePayload {
  id: string
  thresholdValue: string
  recoveryFormula: string
  severityOnBreach: RiskLevel
  enabled: boolean
}

export interface RuleExecutionRecord {
  id: string
  runCode: string
  ruleCode: string
  ruleName: string
  category: ComplianceRuleCategory
  executedAt: string
  plantScope: string
  recordsEvaluated: number
  exceptionsTriggered: number
  exposureFlaggedUsd: number
  durationMs: number
  status: 'Completed' | 'Completed with Alerts' | 'Failed'
}

// 5. My Tasks / Approval Inbox
export type InboxTaskCategory =
  | 'Assigned Investigation'
  | 'Supplier Clarification'
  | 'Escalated Case'

export type InboxTaskStatus =
  | 'Action Required'
  | 'Awaiting Supplier'
  | 'Escalated'
  | 'In Progress'
  | 'Completed'

export interface InboxTaskItem {
  id: string
  taskCode: string
  category: InboxTaskCategory
  title: string
  supplierName: string
  contractNumber: string
  linkedRoute: string
  linkedRef: string
  assignee: string
  priority: RiskLevel
  dueDate: string
  financialImpactUsd: number
  status: InboxTaskStatus
  lastUpdateNote: string
}

// 6. Data Sources & Integrations (Simulated Enterprise Connectors)
export type IntegrationDomain =
  | 'Procurement'
  | 'ERP'
  | 'Inventory / WMS'
  | 'Quality / QMS'
  | 'Finance / AP'
  | 'Maintenance / CMMS'

export type ConnectorStatus = 'Simulated — Healthy' | 'Simulated — Degraded' | 'Simulated — Sync Failed'

export interface DataSourceConnector {
  id: string
  connectorCode: string
  systemName: string
  vendorPlatform: string
  domain: IntegrationDomain
  isSimulated: boolean
  connectionStatus: ConnectorStatus
  lastSyncAt: string
  syncCadence: string
  recordsSyncedLastRun: number
  endpointContract: string
  dataEntities: string[]
  lastError?: string
}

export interface IntegrationExecutionLog {
  id: string
  runId: string
  connectorCode: string
  systemName: string
  domain: IntegrationDomain
  startedAt: string
  durationSec: number
  recordsProcessed: number
  recordsRejected: number
  status: 'Completed' | 'Partial Warning' | 'Failed'
  summary: string
}
