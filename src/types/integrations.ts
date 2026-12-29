/**
 * Task 2D.3.7 — Exact TypeScript Contracts for the Enterprise Integration Gateway API.
 *
 * Mirrors:
 * - `backend/app/api/v1/integrations.py` (24 endpoints under `/api/v1/integrations`)
 * - `backend/app/modules/integrations/schemas.py`
 * - `backend/app/modules/integrations/registry.py` (`get_integrations_health`)
 * - `backend/app/modules/integrations/worker.py` (`run_fixture_sync`)
 */
import type { ApiErrorDetail } from './api'

export type DecimalString = string

export type SourceDomainType =
  | 'ERP'
  | 'QMS'
  | 'EMAIL'
  | 'DMS'
  | 'CLM'
  | 'WMS'
  | 'CMMS'
  | 'ITSM'
  | 'EAM'
  | 'WFM'
  | 'TMS'

export type IntegrationMode =
  | 'SIMULATED'
  | 'REST_API'
  | 'WEBHOOK'
  | 'POLLING'
  | 'SFTP'
  | 'MANUAL_IMPORT'

export type SourceConnectionStatus =
  | 'CONNECTED'
  | 'DEGRADED'
  | 'DISCONNECTED'
  | 'CREDENTIAL_EXPIRED'
  | 'DISABLED'

export type MasterMappingEntityType =
  | 'CONTRACT'
  | 'PLANT'
  | 'LEGAL_ENTITY'
  | 'MATERIAL_SKU'
  | 'SERVICE_CODE'

export type IngestionProcessingStatus =
  | 'RECEIVED'
  | 'PROCESSING'
  | 'PROCESSED'
  | 'QUARANTINED'
  | 'FAILED'
  | 'DEAD_LETTERED'

export type QuarantineResolutionStatus =
  | 'OPEN'
  | 'MAPPED_PENDING_REPLAY'
  | 'REPROCESSED'
  | 'SUPPRESSED'

export type CorrelationVerificationStatus =
  | 'VERIFIED'
  | 'UNVERIFIED'
  | 'DISPUTED'
  | 'SUPERSEDED'

export type RuntimeClassification =
  | 'PRODUCTION_LIVE'
  | 'DEV_FIXTURE_BACKEND'
  | 'BROWSER_SIMULATOR'
  | 'PLANNED_FUTURE'

export type MappingLifecycleAction = 'VERIFY' | 'DEACTIVATE' | 'DEPRECATE' | 'SET_PRIMARY'

export const SUPPORTED_INGESTION_ENTITY_TYPES = [
  'SUPPLIER',
  'SUPPLIER_REF',
  'MASTER_MAPPING',
  'PURCHASE_ORDER',
  'GOODS_RECEIPT',
  'QUALITY_INSPECTION',
  'NCR',
  'SUPPLIER_INVOICE',
  'PAYMENT_REFERENCE',
  'EMAIL_MESSAGE',
  'DOCUMENT',
  'SERVICE_RATE_CARD',
  'SERVICE_SLA_DEFINITION',
  'SERVICE_WORK_ORDER',
  'SERVICE_ENTRY_SHEET',
  'SERVICE_MILESTONE',
  'SERVICE_TIMESHEET',
  'SERVICE_INCIDENT',
  'SERVICE_SLA_MEASUREMENT',
] as const

export type SupportedIngestionEntityType = (typeof SUPPORTED_INGESTION_ENTITY_TYPES)[number]

// ── Serialized Response DTOs ─────────────────────────────────────────────────

export interface SourceSystemRecord {
  id: string
  organizationId: string
  systemCode: string
  name: string
  domainType: SourceDomainType | string
  vendorType: string
  integrationMode: IntegrationMode | string
  externalTenantRef: string | null
  isSimulated: boolean
  connectionStatus: SourceConnectionStatus | string
  syncSchedule: string | null
  lastSyncAt: string | null
  lastErrorCode: string | null
  configMetadata: Record<string, unknown>
  createdAt: string
  updatedAt: string
}

export interface IngestionEventRecord {
  id: string
  organizationId: string
  sourceSystemId: string
  externalEventId: string
  envelopeSchemaVersion: string
  traceId: string
  sourceEntityType: string
  externalRecordId: string
  externalVersion: string | null
  eventType: string
  payloadSha256: string
  sourceOccurredAt: string | null
  receivedAt: string
  batchId: string | null
  processingStatus: IngestionProcessingStatus | string
  retryCount: number
  nextRetryAt: string | null
  errorCode: string | null
  errorMessage: string | null
  processedAt: string | null
  rawPayload?: Record<string, unknown>
}

export interface IngestionBatchRecord {
  id: string
  sourceSystemId: string
  batchCode: string
  ingestionMode: string
  entityScope: string
  status: string
  recordsReceived: number
  recordsApplied: number
  recordsSkippedDuplicate: number
  recordsQuarantined: number
  recordsFailed: number
  errorSummary: string | null
  startedAt: string
  completedAt: string | null
}

export interface SourceSyncCheckpointRecord {
  id: string
  sourceSystemId: string
  sourceEntityType: string
  lastWatermarkTs: string | null
  lastCursorToken: string | null
  lastBatchId: string | null
  lastSuccessfulSyncAt: string | null
  consecutiveFailures: number
  updatedAt: string
}

export interface ExternalMasterMappingRecord {
  id: string
  sourceSystemId: string
  entityType: MasterMappingEntityType | string
  externalEntityId: string
  externalVersion: string | null
  contractId: string | null
  plantId: string | null
  legalEntityId: string | null
  internalSkuCode: string | null
  internalServiceCode: string | null
  verified: boolean
  verifiedById?: string | null
  verifiedAt: string | null
  mappingStatus?: string
  isPrimarySource?: boolean
  deactivatedAt?: string | null
  deactivationReason?: string | null
  sourceUpdatedAt?: string | null
  lastMatchedAt: string
}

export interface SupplierMappingRecord {
  id: string
  supplierId: string
  supplierName: string
  sourceSystem: string
  sourceSystemId: string | null
  externalVendorId: string
  externalContractRef: string | null
  externalVersion: string | null
  businessUnit: string
  monitoringEnabled: boolean
  syncCadence: string
  verified: boolean
  verifiedById: string | null
  verifiedAt: string | null
  mappingStatus: string
  isPrimarySource: boolean
  deactivatedAt: string | null
  deactivationReason: string | null
  sourceUpdatedAt: string | null
  lastMatchedAt: string
}

export interface UnifiedMappingRecord {
  id: string
  mappingTable: 'external_entity_mappings' | 'external_master_mappings' | string
  entityType: string
  sourceSystemId: string | null
  sourceSystemCode: string | null
  sourceSystemName: string | null
  sourceDomainType: string | null
  externalEntityId: string
  externalVersion: string | null
  canonicalEntityType: string
  canonicalEntityId: string | null
  canonicalCode: string | null
  canonicalName: string | null
  mappingStatus: string
  verified: boolean
  verifiedById: string | null
  verifiedAt: string | null
  isPrimarySource: boolean
  sourceUpdatedAt: string | null
  lastMatchedAt: string
  provenance: Record<string, unknown>
}

export interface UnifiedMappingsResponse {
  items: UnifiedMappingRecord[]
  totalCount: number
  limit: number
  offset: number
}

export interface QuarantinedRecordDto {
  id: string
  sourceSystemId: string
  ingestionEventId: string | null
  sourceEntityType: string
  externalRecordId: string
  quarantineReasonCode: string
  reasonDetail: string
  validationErrors: Array<Record<string, unknown>>
  resolutionStatus: QuarantineResolutionStatus | string
  resolvedSupplierId: string | null
  resolvedContractId: string | null
  resolvedById: string | null
  resolvedAt: string | null
  resolutionNote: string | null
  reprocessedBatchId: string | null
  createdAt: string
  rawPayload?: Record<string, unknown>
}

export interface CorrelationLinkRecord {
  id: string
  anchorPoId: string | null
  anchorContractId: string | null
  anchorWorkOrderId: string | null
  assuranceCaseId: string | null
  fromEntityType: string
  fromEntityId: string
  toEntityType: string
  toEntityId: string
  relationshipType: string
  matchMethod: string
  confidenceScore: DecimalString
  verificationStatus: CorrelationVerificationStatus | string
  verifiedById: string | null
  verifiedAt: string | null
  evidenceNote: string
  createdAt: string
}

export interface SourceAdapterHealth {
  status: string
  isSimulated: boolean
  checkedAt: string
  detail: string
}

export interface IntegrationsHealthSourceReport {
  id: string
  systemCode: string
  name: string
  domainType: string
  integrationMode: string
  isSimulated: boolean
  connectionStatus: string
  lastSyncAt: string | null
  lastErrorCode: string | null
  adapterHealth: SourceAdapterHealth | null
}

export interface IntegrationsHealthResponse {
  organizationId?: string
  runtimeMode?: string
  sourceCount: number
  eventStatusCounts: Record<string, number>
  openQuarantineCount: number
  sources: IntegrationsHealthSourceReport[]
}

// ── Requests & Action Responses ──────────────────────────────────────────────

export interface CreateSourceSystemRequest {
  systemCode: string
  name: string
  domainType: SourceDomainType
  vendorType: string
  integrationMode?: IntegrationMode
  externalTenantRef?: string | null
  isSimulated?: boolean
  syncSchedule?: string | null
  configMetadata?: Record<string, unknown>
}

export interface UpdateSourceSystemRequest {
  name?: string
  connectionStatus?: SourceConnectionStatus
  syncSchedule?: string | null
  lastErrorCode?: string | null
  configMetadata?: Record<string, unknown>
}

export interface IngestionEventEnvelopeRequest {
  envelopeSchemaVersion?: string
  traceId?: string | null
  sourceSystemId: string
  externalEventId: string
  sourceEntityType: string
  externalRecordId: string
  externalVersion?: string | null
  eventType: string
  payloadSha256?: string | null
  rawPayload: Record<string, unknown>
  sourceOccurredAt?: string | null
}

export interface SyncFixtureRequest {
  scenario?: string
  processImmediately?: boolean
  maxEvents?: number
}

export interface EventProcessingOutcome {
  eventId: string
  externalEventId: string
  status: string
  canonicalEntityType: string | null
  canonicalEntityId: string | null
  errorCode: string | null
  quarantinedRecordId: string | null
}

export interface SyncFixtureResponse {
  batchId: string
  batchCode: string
  scenario: string
  status: string
  recordsReceived: number
  recordsApplied: number
  recordsSkippedDuplicate: number
  recordsQuarantined: number
  recordsFailed: number
  acceptedEventCount: number
  outcomes: EventProcessingOutcome[]
}

export interface WorkerProcessRequest {
  maxEvents?: number
  leaseSeconds?: number
}

export interface WorkerProcessResponse {
  claimedCount: number
  processedCount: number
  quarantinedCount: number
  failedCount: number
  deadLetteredCount: number
  outcomes: EventProcessingOutcome[]
}

export interface CreateExternalMasterMappingRequest {
  sourceSystemId: string
  entityType: MasterMappingEntityType
  externalEntityId: string
  externalVersion?: string | null
  contractId?: string | null
  plantId?: string | null
  legalEntityId?: string | null
  internalSkuCode?: string | null
  internalServiceCode?: string | null
  verified?: boolean
  rawMetadata?: Record<string, unknown>
}

export interface QuarantineResolveRequest {
  action:
    | 'MAP_PENDING_REPLAY'
    | 'SUPPRESS'
    | 'CREATE_NEW_AND_REPLAY'
    | 'VERIFY_MAPPING_AND_REPLAY'
  resolvedSupplierId?: string | null
  resolvedContractId?: string | null
  mappingId?: string | null
  resolutionNote: string
}

export interface SupplierMappingPatchRequest {
  action?: MappingLifecycleAction | null
  reason?: string | null
  note?: string | null
  monitoringEnabled?: boolean | null
  syncCadence?: string | null
}

export interface ExternalMasterMappingPatchRequest {
  action: MappingLifecycleAction
  reason?: string | null
  note?: string | null
}

export interface ListUnifiedMappingsParams {
  entityType?: string
  sourceSystemId?: string
  mappingStatus?: string
  verified?: boolean
  supplierId?: string
  limit?: number
  offset?: number
}

export interface QuarantineReplayRequest {
  recordIds?: string[] | null
  maxRecords?: number
}

export interface QuarantineReplayResponse {
  replayedCount: number
  stillQuarantinedCount: number
  skippedCount: number
  batchIds: string[]
  results: Array<Record<string, unknown>>
}

export interface CreateCorrelationLinkRequest {
  anchorPoId?: string | null
  anchorContractId?: string | null
  anchorWorkOrderId?: string | null
  assuranceCaseId?: string | null
  fromEntityType: string
  fromEntityId: string
  toEntityType: string
  toEntityId: string
  relationshipType: string
  matchMethod: string
  confidenceScore?: DecimalString
  verificationStatus?: CorrelationVerificationStatus
  evidenceNote?: string
}

export interface VerifyCorrelationLinkRequest {
  evidenceNote?: string
}

export interface DisputeCorrelationLinkRequest {
  evidenceNote: string
}

export interface ListEventsParams {
  status?: string
  sourceSystemId?: string
  traceId?: string
  limit?: number
}

export interface ListBatchesParams {
  sourceSystemId?: string
  limit?: number
}

export interface ListMasterMappingsParams {
  entityType?: MasterMappingEntityType | 'ALL'
}

export interface ListQuarantineParams {
  status?: QuarantineResolutionStatus | 'ALL'
  sourceSystemId?: string
  limit?: number
}

export interface ListCorrelationLinksParams {
  anchorPoId?: string
  anchorContractId?: string
  anchorWorkOrderId?: string
  verificationStatus?: CorrelationVerificationStatus | 'ALL'
  limit?: number
}

export type IntegrationsErrorKind =
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'CONFLICT'
  | 'VALIDATION_ERROR'
  | 'BAD_REQUEST'
  | 'NETWORK_ERROR'
  | 'SERVER_ERROR'
  | 'UNKNOWN'

export interface NormalizedIntegrationsError {
  kind: IntegrationsErrorKind
  status: number
  code: string
  message: string
  userMessage: string
  endpoint: string
  details?: ApiErrorDetail[]
}

// ── Phase 1, Task 3: UI-Driven Connection Management (No Ingestion) ──────────

export type ApexSourceSystemCode = 'APEX_ERP' | 'APEX_DMS' | 'APEX_QMS' | 'APEX_MAIL'

export type ConnectionLifecycleState =
  | 'NOT_CONFIGURED'
  | 'CONFIGURED'
  | 'TESTING'
  | 'CONNECTED'
  | 'CONNECTION_FAILED'
  | 'DISABLED'

export type ConnectionTestOutcome =
  | 'SUCCESS'
  | 'AUTHENTICATION_FAILED'
  | 'TENANT_UNAUTHORIZED'
  | 'SOURCE_UNAVAILABLE'
  | 'INVALID_CONFIGURATION'
  | 'UNSUPPORTED_API_VERSION'
  | 'TIMEOUT'

export interface SourceConnectionRecord {
  connectionId: string
  organizationId: string
  sourceSystemCode: ApexSourceSystemCode
  displayName: string
  category: string
  connectionName: string
  description: string
  apiBaseUrl: string
  authMethod: string
  hasCredential: boolean
  credentialKeyId: string | null
  credentialRotatedAt: string | null
  externalTenantRef: string | null
  configurationStatus: ConnectionLifecycleState
  dbConnectionStatus: SourceConnectionStatus
  apiVersion: string | null
  capabilities: string[]
  capabilitiesVerified: boolean
  lastTestAt: string | null
  lastSuccessfulTestAt: string | null
  lastTestOutcome: ConnectionTestOutcome | null
  lastErrorCategory: string | null
  lastErrorMessage: string | null
  ownerUserId: string | null
  ownerName: string | null
  createdAt: string
  updatedAt: string
}

export interface ConnectorCatalogItem {
  sourceSystemCode: ApexSourceSystemCode
  displayName: string
  category: string
  domainType: SourceDomainType
  description: string
  defaultInternalUrl: string
  authMethod: string
  authHeaderName: string
  tenantHeaderName: string
  capabilities: string[]
  configurationStatus: ConnectionLifecycleState
  connection: SourceConnectionRecord | null
}

export interface CreateSourceConnectionRequest {
  sourceSystemCode: ApexSourceSystemCode
  connectionName: string
  description?: string
  apiBaseUrl: string
  apiKey: string
  externalTenantRef: string
}

export interface UpdateSourceConnectionRequest {
  connectionName?: string
  description?: string
  apiBaseUrl?: string
  apiKey?: string
  externalTenantRef?: string
}

export interface DraftConnectionTestRequest {
  sourceSystemCode: ApexSourceSystemCode
  apiBaseUrl: string
  apiKey: string
  externalTenantRef: string
}

export interface ConnectionTestResult {
  sourceSystemCode?: ApexSourceSystemCode
  outcome: ConnectionTestOutcome
  message: string
  apiVersion: string | null
  capabilitiesVerified: boolean
  testedAt: string
  connection?: SourceConnectionRecord
}
