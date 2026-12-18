// Two Entry Points converging into One Common Assurance Engine
export type AssuranceEntryPoint = 'Continuous Monitoring' | 'On-Demand Investigation'

export type AssuranceDecisionOutcome = 'PASS' | 'INCOMPLETE_PENDING' | 'POTENTIAL_EXCEPTION'

export type BusinessModuleType = 'Goods Assurance' | 'Services Assurance' | 'Obligations & Recovery'

export interface ExternalEntityMapping {
  id: string
  supplierId: string
  supplierName: string
  sourceSystem:
    | 'SAP S/4HANA MM'
    | 'SAP Ariba CLM'
    | 'Manhattan WMS'
    | 'ETQ Reliance QMS'
    | 'Oracle Fusion AP'
    | 'IBM Maximo CMMS'
  externalVendorId: string
  externalContractRef?: string
  businessUnit: string
  monitoringEnabled: boolean
  syncCadence: 'Webhook + Hourly' | 'Every 4 Hours' | 'Daily'
  verified: boolean
  lastMatchedAt: string
}

export interface CreateExternalMappingPayload {
  supplierId: string
  sourceSystem: ExternalEntityMapping['sourceSystem']
  externalVendorId: string
  externalContractRef?: string
  businessUnit: string
  monitoringEnabled: boolean
  syncCadence: ExternalEntityMapping['syncCadence']
}

export interface AssuranceEngineRun {
  id: string
  runCode: string
  entryPoint: AssuranceEntryPoint
  businessModule: BusinessModuleType
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  periodStart: string
  periodEnd: string
  initiatedBy: string
  executedAt: string
  transactionsEvaluated: number
  uploadedDocsCount: number
  rulesExecuted: string[]
  outcome: AssuranceDecisionOutcome
  /** Exact backend Python Decimal string when available; `null` if unavailable. */
  calculatedExposure?: string | null
  currency?: string | null
  /** Legacy numeric field; `null` for live backend runs (use `calculatedExposure`). */
  calculatedExposureUsd: number | null
  summary: string
  missingEvidenceNotes: string[]
  linkedCaseId?: string
  linkedCaseNumber?: string
  dedupeKey: string
}

export interface ExecuteOnDemandInvestigationPayload {
  supplierId: string
  contractId: string
  businessModule: BusinessModuleType
  periodStart: string
  periodEnd: string
  selectedTransactionRefs: string[]
  uploadedFileNames: string[]
  initiatedBy: string
  investigationNotes?: string
}

// AI Investigation Workspace (LangGraph Advisory Output)
export interface AiInvestigationCitation {
  id: string
  sourceType: 'Contract Clause' | 'Invoice' | 'GRN' | 'Quality NCR' | 'Work Order' | 'MES Log'
  reference: string
  excerpt: string
  provenanceHash: string
}

export interface AiInvestigationReport {
  id: string
  caseId: string
  runCode: string
  modelLabel: string
  executedAt: string
  confidencePct: number
  executiveSummary: string
  clauseInterpretation: string
  discrepancyExplanation: string
  missingEvidenceChecks: string[]
  recommendedSteps: string[]
  draftClarificationSubject: string
  draftClarificationBody: string
  recommendedCapas: string[]
  citations: AiInvestigationCitation[]
  isSimulatedAdvisory: boolean
}
