// Complete Enterprise UI Data Contracts (Integrations, Data Mapping, Document Intelligence, Org Admin, Delegation/SoD)

export type IntegrationCategory =
  | 'ERP'
  | 'Procurement & Operations'
  | 'Email'
  | 'Cloud Storage'
  | 'File & API'

export type EnterpriseConnectorStatus =
  | 'Connected'
  | 'Simulated — Connected'
  | 'Simulated — Degraded'
  | 'Simulated — Credential Expired'
  | 'Simulated — Sync Failed'
  | 'Disconnected'
  | 'Planned (Not Configured)'

export type AuthMethod =
  | 'OAuth 2.0 Client Credentials'
  | 'OAuth 2.0 Delegated Mailbox'
  | 'API Key + HMAC Signature'
  | 'SSH Key / SFTP'
  | 'Basic / Service Principal'
  | 'None (Manual Upload)'

export interface EnterpriseConnector {
  id: string
  connectorCode: string
  providerName: string
  category: IntegrationCategory
  domain: string
  isSimulated: boolean
  status: EnterpriseConnectorStatus
  authMethod: AuthMethod
  permissionScope: string
  endpointUrl: string
  syncMode: 'Initial + Incremental' | 'Event Webhook + Incremental' | 'Scheduled Pull' | 'On-Demand'
  syncSchedule: string
  lastSyncAt: string | null
  credentialExpiresAt: string | null
  recordsSyncedLastRun: number
  selectedPlants: string[]
  selectedSupplierCount: number
  dataEntities: string[]
  lastError?: string
}

export interface UpdateConnectorConfigPayload {
  id: string
  endpointUrl: string
  authMethod: AuthMethod
  permissionScope: string
  syncMode: EnterpriseConnector['syncMode']
  syncSchedule: string
  selectedPlants: string[]
}

// Email Ingestion Feed (Outlook / Exchange / Gmail)
export interface IngestedEmailEvidence {
  id: string
  messageCode: string
  provider: 'Microsoft Outlook / Exchange' | 'Gmail'
  senderEmail: string
  supplierId: string
  supplierName: string
  contractNumber: string
  subject: string
  receivedAt: string
  attachmentName: string
  attachmentType: 'PDF' | 'XLSX' | 'CSV' | 'Image'
  classification: 'Supplier Invoice' | 'Credit Note' | 'Quality Certificate' | 'Rate Card Revision' | 'Clarification Reply'
  status: 'Extracted' | 'Pending Verification' | 'Duplicate Flagged'
  routedJobCode?: string
}

// Enterprise Data Mapping & Quality Center
export type FieldDataType = 'string' | 'number' | 'decimal' | 'date' | 'currency' | 'uom' | 'boolean'

export interface FieldMappingRule {
  id: string
  version: string
  sourceSystem: string
  sourceEntity: string
  sourceField: string
  sourceType: FieldDataType
  targetEntity: string
  targetField: string
  targetType: FieldDataType
  compatible: boolean
  mandatory: boolean
  transformationRule: string
  defaultValue: string
  sampleSourceValue: string
  sampleMappedValue: string
  validationStatus: 'Valid' | 'Warning' | 'Invalid'
}

export interface MappingVersionEntry {
  id: string
  version: string
  sourceSystem: string
  updatedAt: string
  updatedBy: string
  changeSummary: string
  status: 'Active' | 'Superseded'
}

export type QuarantineIssueType =
  | 'Unmatched Supplier'
  | 'Duplicate Transaction'
  | 'Conflicting Amount'
  | 'Missing Mandatory Field'

export interface QuarantinedRecord {
  id: string
  quarantineCode: string
  sourceSystem: string
  externalRef: string
  entityType: 'Purchase Order' | 'Goods Receipt' | 'Supplier Invoice' | 'Maintenance Work Order'
  issueType: QuarantineIssueType
  rawSupplierName: string
  rawExternalVendorId: string
  plant: string
  amountUsd: number
  detectedAt: string
  details: string
  status: 'Quarantined' | 'Resolved — Mapped' | 'Suppressed Duplicate' | 'Reprocessed'
}

// Excel / Spreadsheet Ingestion & Sheet/Column Mapping
export interface ExcelColumnMappingItem {
  sourceColumn: string
  targetField: string
  sampleValue: string
  required: boolean
}

export interface ExcelImportPayload {
  fileName: string
  sheetName: string
  supplierId: string
  contractNumber: string
  plant: string
  rowCount: number
  columnMappings: ExcelColumnMappingItem[]
}

// Multi-Org / Legal Entity / Plant Hierarchy & Governance
export interface LegalEntityUnit {
  id: string
  code: string
  name: string
  country: string
  taxRegistration: string
  functionalCurrency: 'USD' | 'EUR' | 'INR' | 'MXN'
  plants: Array<{ code: string; name: string; timezone: string }>
}

export interface TenantOrganization {
  id: string
  code: string
  name: string
  industry: string
  headquarters: string
  defaultCurrency: 'USD' | 'EUR'
  defaultTimezone: string
  retentionYears: number
  legalEntities: LegalEntityUnit[]
}

export interface DelegationRecord {
  id: string
  delegatorName: string
  delegatorRole: string
  delegateName: string
  delegateRole: string
  maxAmountUsd: number
  validFrom: string
  validTo: string
  status: 'Active' | 'Expired'
  reason: string
}

export interface ApprovalHistoryRecord {
  id: string
  workflowCode: string
  title: string
  supplierName: string
  amountUsd: number
  submittedBy: string
  decidedBy: string
  decision: 'Approved' | 'Returned' | 'Escalated' | 'Delegated'
  decidedAt: string
  sodVerified: boolean
  notes: string
}

// Case Classification (aligned with Part 4 Stage 4)
export type CaseClassification =
  | 'Potential Exception'
  | 'Evidence Insufficient'
  | 'Confirmed Non-Compliance'
