import {
  DEFAULT_PLATFORM_SETTINGS,
  INITIAL_APPROVAL_WORKFLOWS,
  INITIAL_ASSURANCE_CASES,
  INITIAL_AUDIT_LOGS,
  INITIAL_CONTRACTS,
  INITIAL_DOCUMENTS,
  INITIAL_EXCEPTIONS,
  INITIAL_GOODS_RECEIPTS,
  INITIAL_SUPPLIERS,
  INITIAL_WORK_ORDERS,
  MONTHLY_EXPOSURE_TREND,
  RECOVERY_CLAIMS,
} from './manufacturingData'
import {
  INITIAL_APPROVAL_HISTORY,
  INITIAL_DELEGATIONS,
  INITIAL_ENTERPRISE_CONNECTORS,
  INITIAL_FIELD_MAPPINGS,
  INITIAL_INGESTED_EMAILS,
  INITIAL_MAPPING_VERSIONS,
  INITIAL_ORGANIZATIONS,
  INITIAL_QUARANTINED_RECORDS,
} from './enterpriseData'
import type {
  ApprovalHistoryRecord,
  DelegationRecord,
  EnterpriseConnector,
  ExcelImportPayload,
  FieldMappingRule,
  IngestedEmailEvidence,
  MappingVersionEntry,
  QuarantinedRecord,
  TenantOrganization,
  UpdateConnectorConfigPayload,
} from '@/types/enterprise'
import {
  INITIAL_AI_INVESTIGATIONS,
  INITIAL_ASSURANCE_RUNS,
  INITIAL_EXTERNAL_MAPPINGS,
} from './engineData'
import type {
  AiInvestigationReport,
  AssuranceDecisionOutcome,
  AssuranceEngineRun,
  CreateExternalMappingPayload,
  ExecuteOnDemandInvestigationPayload,
  ExternalEntityMapping,
} from '@/types/engine'
import {
  INITIAL_CASE_CAPAS,
  INITIAL_CASE_CLARIFICATIONS,
  INITIAL_CASE_CLOSURE_GATES,
  INITIAL_CASE_EVIDENCE_COMPARISONS,
  INITIAL_CASE_RECOVERY_LINES,
  INITIAL_CONTRACT_AMENDMENTS,
  INITIAL_DOCUMENT_VERSIONS,
  INITIAL_PARTIAL_GRN_BREAKDOWNS,
} from './completenessData'
import {
  INITIAL_CASE_TIMELINES,
  INITIAL_COMPLIANCE_RULES,
  INITIAL_CONNECTORS,
  INITIAL_GOODS_RECONCILIATIONS,
  INITIAL_INBOX_TASKS,
  INITIAL_INGESTION_JOBS,
  INITIAL_INTEGRATION_LOGS,
  INITIAL_RULE_EXECUTIONS,
  INITIAL_SERVICE_RECONCILIATIONS,
} from './extensionData'
import type {
  CapaStatus,
  CaseClosureGateItem,
  ContractAmendmentVersion,
  CorrectiveActionItem,
  CreateCapaPayload,
  CreateClarificationPayload,
  DocumentVersionRecord,
  EvidenceComparisonItem,
  PartialGrnDelivery,
  RecoveryCalculationLine,
  SupplierClarificationMessage,
  UpdateExceptionTriagePayload,
} from '@/types/completeness'
import type {
  CaseTimelineStage,
  ComplianceRule,
  DataSourceConnector,
  DocumentIngestionJob,
  GoodsReconciliationRow,
  InboxTaskItem,
  InboxTaskStatus,
  IntegrationExecutionLog,
  RuleExecutionRecord,
  ServiceReconciliationRow,
  StageDocumentUploadPayload,
  UpdateComplianceRulePayload,
} from '@/types/extensions'
import type {
  AssuranceCase,
  ComplianceException,
  CreateAssuranceCasePayload,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
  RecoveryClaim,
} from '@/types/assurance'
import type { Contract, CreateContractPayload } from '@/types/contract'
import type { MonthlyExposurePoint } from '@/types/dashboard'
import type {
  ApprovalStatus,
  ApprovalWorkflowItem,
  AuditLogEntry,
  PlatformSettings,
  RepositoryDocument,
} from '@/types/governance'
import type { CreateSupplierPayload, Supplier } from '@/types/supplier'

/**
 * Stateful in-memory mock repository for standalone frontend execution.
 * Replaced seamlessly by FastAPI REST responses when live API mode is enabled.
 */
class MockManufacturingRepository {
  private suppliers: Supplier[] = structuredClone(INITIAL_SUPPLIERS)
  private contracts: Contract[] = structuredClone(INITIAL_CONTRACTS)
  private goodsReceipts: GoodsReceiptRecord[] = structuredClone(INITIAL_GOODS_RECEIPTS)
  private workOrders: MaintenanceWorkOrder[] = structuredClone(INITIAL_WORK_ORDERS)
  private exceptions: ComplianceException[] = structuredClone(INITIAL_EXCEPTIONS)
  private assuranceCases: AssuranceCase[] = structuredClone(INITIAL_ASSURANCE_CASES)
  private recoveryClaims: RecoveryClaim[] = structuredClone(RECOVERY_CLAIMS)
  private documents: RepositoryDocument[] = structuredClone(INITIAL_DOCUMENTS)
  private approvals: ApprovalWorkflowItem[] = structuredClone(INITIAL_APPROVAL_WORKFLOWS)
  private auditLogs: AuditLogEntry[] = structuredClone(INITIAL_AUDIT_LOGS)
  private settings: PlatformSettings = structuredClone(DEFAULT_PLATFORM_SETTINGS)
  private monthlyTrend: MonthlyExposurePoint[] = structuredClone(MONTHLY_EXPOSURE_TREND)
  private ingestionJobs: DocumentIngestionJob[] = structuredClone(INITIAL_INGESTION_JOBS)
  private goodsReconciliations: GoodsReconciliationRow[] = structuredClone(INITIAL_GOODS_RECONCILIATIONS)
  private serviceReconciliations: ServiceReconciliationRow[] = structuredClone(INITIAL_SERVICE_RECONCILIATIONS)
  private caseTimelines: Record<string, CaseTimelineStage[]> = structuredClone(INITIAL_CASE_TIMELINES)
  private complianceRules: ComplianceRule[] = structuredClone(INITIAL_COMPLIANCE_RULES)
  private ruleExecutions: RuleExecutionRecord[] = structuredClone(INITIAL_RULE_EXECUTIONS)
  private inboxTasks: InboxTaskItem[] = structuredClone(INITIAL_INBOX_TASKS)
  private connectors: DataSourceConnector[] = structuredClone(INITIAL_CONNECTORS)
  private integrationLogs: IntegrationExecutionLog[] = structuredClone(INITIAL_INTEGRATION_LOGS)
  private contractAmendments: Record<string, ContractAmendmentVersion[]> = structuredClone(INITIAL_CONTRACT_AMENDMENTS)
  private partialGrns: Record<string, { poNumber: string; orderedQty: number; uom: string; deliveries: PartialGrnDelivery[] }> = structuredClone(INITIAL_PARTIAL_GRN_BREAKDOWNS)
  private caseComparisons: Record<string, EvidenceComparisonItem[]> = structuredClone(INITIAL_CASE_EVIDENCE_COMPARISONS)
  private caseRecoveryLines: Record<string, RecoveryCalculationLine[]> = structuredClone(INITIAL_CASE_RECOVERY_LINES)
  private caseClarifications: Record<string, SupplierClarificationMessage[]> = structuredClone(INITIAL_CASE_CLARIFICATIONS)
  private caseCapas: Record<string, CorrectiveActionItem[]> = structuredClone(INITIAL_CASE_CAPAS)
  private caseClosureGates: Record<string, CaseClosureGateItem[]> = structuredClone(INITIAL_CASE_CLOSURE_GATES)
  private documentVersions: Record<string, DocumentVersionRecord[]> = structuredClone(INITIAL_DOCUMENT_VERSIONS)
  private externalMappings: ExternalEntityMapping[] = structuredClone(INITIAL_EXTERNAL_MAPPINGS)
  private assuranceRuns: AssuranceEngineRun[] = structuredClone(INITIAL_ASSURANCE_RUNS)
  private aiInvestigations: Record<string, AiInvestigationReport> = structuredClone(INITIAL_AI_INVESTIGATIONS)
  private enterpriseConnectors: EnterpriseConnector[] = structuredClone(INITIAL_ENTERPRISE_CONNECTORS)
  private ingestedEmails: IngestedEmailEvidence[] = structuredClone(INITIAL_INGESTED_EMAILS)
  private fieldMappings: FieldMappingRule[] = structuredClone(INITIAL_FIELD_MAPPINGS)
  private mappingVersions: MappingVersionEntry[] = structuredClone(INITIAL_MAPPING_VERSIONS)
  private quarantinedRecords: QuarantinedRecord[] = structuredClone(INITIAL_QUARANTINED_RECORDS)
  private organizations: TenantOrganization[] = structuredClone(INITIAL_ORGANIZATIONS)
  private delegations: DelegationRecord[] = structuredClone(INITIAL_DELEGATIONS)
  private approvalHistory: ApprovalHistoryRecord[] = structuredClone(INITIAL_APPROVAL_HISTORY)

  getSuppliers(): Supplier[] {
    return this.suppliers
  }

  getSupplierById(id: string): Supplier | undefined {
    return this.suppliers.find((s) => s.id === id)
  }

  createSupplier(payload: CreateSupplierPayload): Supplier {
    const id = `sup-${String(this.suppliers.length + 1).padStart(3, '0')}`
    const created: Supplier = {
      id,
      code: payload.code.toUpperCase(),
      legalName: payload.legalName,
      dunsNumber: payload.dunsNumber,
      taxId: payload.taxId,
      category: payload.category,
      tier: payload.tier,
      status: 'Active',
      riskLevel: 'Low',
      country: payload.country,
      region: payload.region,
      headquarters: payload.headquarters,
      plantsServed: payload.plantsServed,
      annualContractedSpendUsd: payload.annualContractedSpendUsd,
      activeContractCount: 0,
      openExceptionCount: 0,
      identifiedExposureUsd: 0,
      recoveredYtdUsd: 0,
      complianceScorePct: 100,
      onTimeDeliveryPct: 100,
      qualityAcceptancePct: 100,
      lastAuditDate: new Date().toISOString().slice(0, 10),
      primaryContact: payload.primaryContact,
      accountOwner: payload.accountOwner,
      isoCertifications: payload.isoCertifications,
      notes: payload.notes || 'Onboarded via Supplier Contract Control workspace.',
    }
    this.suppliers = [created, ...this.suppliers]
    this.appendAudit({
      actorName: payload.accountOwner,
      actorRole: 'Procurement Lead',
      action: 'Onboarded New Supplier Profile',
      module: 'Suppliers',
      entityRef: created.code,
      plant: created.plantsServed[0] || 'Global',
      outcome: 'Success',
      details: `Registered ${created.legalName} (${created.tier}) in supplier master repository.`,
    })
    return created
  }

  getContracts(): Contract[] {
    return this.contracts
  }

  getContractById(id: string): Contract | undefined {
    return this.contracts.find((c) => c.id === id)
  }

  createContract(payload: CreateContractPayload): Contract {
    const supplier = this.getSupplierById(payload.supplierId)
    if (!supplier) {
      throw new Error(`Supplier ${payload.supplierId} not found`)
    }
    const id = `ctr-${String(this.contracts.length + 1).padStart(3, '0')}`
    const created: Contract = {
      id,
      contractNumber: payload.contractNumber.toUpperCase(),
      title: payload.title,
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      supplierCode: supplier.code,
      contractType: payload.contractType,
      status: 'Active',
      currency: 'USD',
      totalContractValueUsd: payload.totalContractValueUsd,
      ytdInvoicedSpendUsd: 0,
      effectiveDate: payload.effectiveDate,
      expirationDate: payload.expirationDate,
      renewalNoticeDays: payload.renewalNoticeDays,
      autoRenew: payload.autoRenew,
      paymentTerms: payload.paymentTerms,
      coveredPlants: payload.coveredPlants,
      contractOwner: payload.contractOwner,
      legalReviewer: payload.legalReviewer,
      complianceScorePct: 100,
      openExceptionCount: 0,
      identifiedExposureUsd: 0,
      recoveredToDateUsd: 0,
      obligations: [],
      priceSchedule: [],
      slaTerms: [],
      summary: payload.summary,
    }
    this.contracts = [created, ...this.contracts]
    supplier.activeContractCount += 1
    this.appendAudit({
      actorName: payload.contractOwner,
      actorRole: 'Contract Owner',
      action: 'Registered Supplier Contract',
      module: 'Contracts',
      entityRef: created.contractNumber,
      plant: created.coveredPlants[0] || 'Global',
      outcome: 'Success',
      details: `Created ${created.contractType} with ${supplier.legalName} valued at $${created.totalContractValueUsd.toLocaleString()}.`,
    })
    return created
  }

  getGoodsReceipts(): GoodsReceiptRecord[] {
    return this.goodsReceipts
  }

  getWorkOrders(): MaintenanceWorkOrder[] {
    return this.workOrders
  }

  getExceptions(): ComplianceException[] {
    return this.exceptions
  }

  getAssuranceCases(): AssuranceCase[] {
    return this.assuranceCases
  }

  createAssuranceCase(payload: CreateAssuranceCasePayload): AssuranceCase {
    const supplier = this.getSupplierById(payload.supplierId)
    const contract = this.getContractById(payload.contractId)
    if (!supplier || !contract) {
      throw new Error('Selected supplier or contract does not exist')
    }
    const id = `cas-${String(this.assuranceCases.length + 1).padStart(3, '0')}`
    const caseNumber = `SAC-2026-${String(115 + this.assuranceCases.length).padStart(4, '0')}`
    const created: AssuranceCase = {
      id,
      caseNumber,
      title: payload.title,
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      contractId: contract.id,
      contractNumber: contract.contractNumber,
      domain: payload.domain,
      severity: payload.severity,
      status: 'Draft Evidence Pack',
      claimAmountUsd: payload.claimAmountUsd,
      agreedRecoveryUsd: 0,
      openedDate: new Date().toISOString().slice(0, 10),
      targetResolutionDate: payload.targetResolutionDate,
      owner: payload.owner,
      linkedExceptionIds: [],
      evidenceCount: 1,
      clauseCitations: payload.clauseCitations,
      nextAction: payload.nextAction,
    }
    this.assuranceCases = [created, ...this.assuranceCases]
    this.appendAudit({
      actorName: payload.owner,
      actorRole: 'Assurance Lead',
      action: 'Opened Supplier Assurance Case',
      module: 'Assurance Cases',
      entityRef: caseNumber,
      plant: contract.coveredPlants[0] || 'Global',
      outcome: 'Success',
      details: `Opened case for ${supplier.legalName} (${contract.contractNumber}) claiming $${payload.claimAmountUsd.toLocaleString()}.`,
    })
    return created
  }

  getRecoveryClaims(): RecoveryClaim[] {
    return this.recoveryClaims
  }

  getDocuments(): RepositoryDocument[] {
    return this.documents
  }

  getApprovals(): ApprovalWorkflowItem[] {
    return this.approvals
  }

  updateApprovalStatus(id: string, status: ApprovalStatus, actorName: string): ApprovalWorkflowItem {
    const item = this.approvals.find((a) => a.id === id)
    if (!item) {
      throw new Error(`Approval workflow ${id} not found`)
    }
    item.status = status
    item.currentStage =
      status === 'Approved'
        ? 'Completed — Approved for Execution'
        : status === 'Changes Requested'
          ? 'Returned to Submitter for Evidence Clarification'
          : item.currentStage
    this.appendAudit({
      actorName,
      actorRole: item.approverRole,
      action: `Workflow Decision: ${status}`,
      module: 'Workflows',
      entityRef: item.workflowCode,
      plant: 'Global',
      outcome: status === 'Approved' ? 'Success' : 'Flagged',
      details: `${item.title} marked as ${status}.`,
    })
    return item
  }

  getAuditLogs(): AuditLogEntry[] {
    return this.auditLogs
  }

  getMonthlyTrend(): MonthlyExposurePoint[] {
    return this.monthlyTrend
  }

  getSettings(): PlatformSettings {
    return this.settings
  }

  updateSettings(next: PlatformSettings): PlatformSettings {
    this.settings = structuredClone(next)
    this.appendAudit({
      actorName: 'Platform Administrator',
      actorRole: 'System Admin',
      action: 'Updated Governance & Threshold Settings',
      module: 'Settings',
      entityRef: 'PLATFORM-CONFIG',
      plant: 'Global',
      outcome: 'Success',
      details: `Mode=${next.useMockData ? 'Mock Repository' : 'FastAPI Live'}, Price Tolerance=${next.priceVarianceTolerancePct}%, Dual Approval=$${next.dualApprovalThresholdUsd.toLocaleString()}.`,
    })
    return this.settings
  }

  // --- P0.1 Document Ingestion & Processing ---
  getIngestionJobs(): DocumentIngestionJob[] {
    return this.ingestionJobs
  }

  stageDocumentUpload(payload: StageDocumentUploadPayload): DocumentIngestionJob {
    const supplier = this.getSupplierById(payload.supplierId)
    if (!supplier) {
      throw new Error(`Supplier "${payload.supplierId}" not found`)
    }
    const id = `ing-${String(this.ingestionJobs.length + 1).padStart(3, '0')}`
    const jobCode = `ING-2026-${String(915 + this.ingestionJobs.length).padStart(4, '0')}`
    const job: DocumentIngestionJob = {
      id,
      jobCode,
      fileName: payload.fileName,
      category: payload.category,
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      contractNumber: payload.contractNumber || undefined,
      plant: payload.plant,
      uploadedBy: payload.uploadedBy,
      uploadedAt: new Date().toISOString(),
      fileSizeKb: 1280,
      status: 'Needs Verification',
      extractionProgressPct: 100,
      currentStep: 'Staged in mock repository — extracted sample fields ready for human verification',
      retryCount: 0,
      extractedFields: [
        {
          id: `${id}-f1`,
          fieldName: 'Document Category',
          extractedValue: payload.category,
          sourcePage: 1,
          confidencePct: 98.5,
          verified: false,
        },
        {
          id: `${id}-f2`,
          fieldName: 'Supplier Entity',
          extractedValue: supplier.legalName,
          sourcePage: 1,
          confidencePct: 99.2,
          verified: false,
        },
        {
          id: `${id}-f3`,
          fieldName: 'Contract Reference',
          extractedValue: payload.contractNumber || 'Pending Link',
          sourcePage: 1,
          confidencePct: 93.4,
          verified: false,
        },
      ],
    }
    this.ingestionJobs = [job, ...this.ingestionJobs]
    this.appendAudit({
      actorName: payload.uploadedBy,
      actorRole: 'Document Controller',
      action: 'Staged Document in Ingestion Queue',
      module: 'Contracts',
      entityRef: jobCode,
      plant: payload.plant,
      outcome: 'Success',
      details: `Queued ${payload.fileName} (${payload.category}) for ${supplier.legalName}.`,
    })
    return job
  }

  retryIngestionJob(jobId: string): DocumentIngestionJob {
    const job = this.ingestionJobs.find((j) => j.id === jobId)
    if (!job) throw new Error(`Ingestion job "${jobId}" not found`)
    job.retryCount += 1
    job.status = 'Needs Verification'
    job.extractionProgressPct = 100
    job.errorMessage = undefined
    job.currentStep = `Retry #${job.retryCount} completed via high-DPI deskew pass — verify extracted metrology fields`
    if (job.extractedFields.length === 0) {
      job.extractedFields = [
        {
          id: `${job.id}-r1`,
          fieldName: 'NCR Lot Reference',
          extractedValue: 'NCR-STR-2026-0451',
          sourcePage: 1,
          confidencePct: 96.8,
          verified: false,
        },
        {
          id: `${job.id}-r2`,
          fieldName: 'Measured TBC Coating Thickness',
          extractedValue: '61.4 microns (Spec >= 90 microns)',
          sourcePage: 3,
          confidencePct: 92.1,
          verified: false,
          flaggedIssue: 'Below Annex D minimum thickness specification',
        },
        {
          id: `${job.id}-r3`,
          fieldName: 'Rejected Core Quantity',
          extractedValue: '197 EA',
          sourcePage: 3,
          confidencePct: 95.3,
          verified: false,
        },
      ]
    }
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: 'Retried Failed Document Ingestion Job',
      module: 'Contracts',
      entityRef: job.jobCode,
      plant: job.plant,
      outcome: 'Success',
      details: `Re-processed ${job.fileName} (attempt #${job.retryCount}).`,
    })
    return job
  }

  verifyExtractedField(jobId: string, fieldId: string, verified: boolean): DocumentIngestionJob {
    const job = this.ingestionJobs.find((j) => j.id === jobId)
    if (!job) throw new Error(`Ingestion job "${jobId}" not found`)
    const field = job.extractedFields.find((f) => f.id === fieldId)
    if (!field) throw new Error(`Field "${fieldId}" not found`)
    field.verified = verified
    const allVerified =
      job.extractedFields.length > 0 && job.extractedFields.every((f) => f.verified)
    if (allVerified) {
      job.status = 'Verified'
      job.currentStep = `All ${job.extractedFields.length} extracted fields verified and indexed`
      const alreadyIndexed = this.documents.some((d) => d.fileName === job.fileName)
      if (!alreadyIndexed) {
        this.documents = [
          {
            id: `doc-${String(this.documents.length + 1).padStart(3, '0')}`,
            documentCode: `DOC-2026-${String(8940 + this.documents.length)}`,
            fileName: job.fileName,
            category: job.category,
            supplierId: job.supplierId,
            supplierName: job.supplierName,
            contractNumber: job.contractNumber,
            plant: job.plant,
            uploadedBy: job.uploadedBy,
            uploadedAt: job.uploadedAt,
            fileSizeKb: job.fileSizeKb,
            version: 'v1.0',
            verificationState: 'Indexed & Verified',
            extractedClausesCount: job.extractedFields.length,
          },
          ...this.documents,
        ]
      }
    } else if (job.status === 'Verified') {
      job.status = 'Needs Verification'
      job.currentStep = 'Pending human verification on remaining fields'
    }
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: verified ? 'Verified Extracted Document Field' : 'Unverified Extracted Field',
      module: 'Contracts',
      entityRef: job.jobCode,
      plant: job.plant,
      outcome: 'Success',
      details: `${field.fieldName} = "${field.extractedValue}" marked ${verified ? 'verified' : 'pending'}.`,
    })
    return job
  }

  // --- P0.2 Reconciliation Workspace ---
  getGoodsReconciliations(): GoodsReconciliationRow[] {
    return this.goodsReconciliations
  }

  getServiceReconciliations(): ServiceReconciliationRow[] {
    return this.serviceReconciliations
  }

  // --- P0.3 Case Investigation Timeline ---
  getAssuranceCaseById(caseId: string): AssuranceCase | undefined {
    return this.assuranceCases.find((c) => c.id === caseId)
  }

  getCaseTimeline(caseId: string): CaseTimelineStage[] {
    if (this.caseTimelines[caseId]) {
      return this.caseTimelines[caseId]
    }
    const c = this.getAssuranceCaseById(caseId)
    const stageNames: CaseTimelineStage['stage'][] = [
      'Exception Detection',
      'Evidence Collection',
      'AI Investigation',
      'Human Review',
      'Supplier Clarification',
      'Corrective Action',
      'Recovery Approval',
      'Verified Closure',
    ]
    const completedUpTo =
      c?.status === 'Closed - Recovered'
        ? 8
        : c?.status === 'Settlement Agreed'
          ? 6
          : c?.status === 'Issued to Supplier' || c?.status === 'Supplier Disputed'
            ? 4
            : c?.status === 'Internal Review'
              ? 3
              : 2

    const synthesized: CaseTimelineStage[] = stageNames.map((stage, idx) => {
      const order = idx + 1
      const status: CaseTimelineStage['status'] =
        order <= completedUpTo
          ? 'Completed'
          : order === completedUpTo + 1
            ? c?.status === 'Supplier Disputed'
              ? 'Blocked'
              : 'In Progress'
            : 'Pending'

      return {
        id: `${caseId}-st-${order}`,
        order,
        stage,
        status,
        actor:
          order <= 2
            ? 'Automated Verification Pipeline'
            : order === 3
              ? 'Contract Assurance Analyzer'
              : order === 5 || order === 6
                ? c?.supplierName ?? 'Supplier'
                : c?.owner ?? 'Assurance Lead',
        actorType:
          order <= 2
            ? 'System'
            : order === 3
              ? 'AI Verification Engine'
              : order === 5 || order === 6
                ? 'Supplier'
                : 'Human Reviewer',
        timestamp: order <= completedUpTo + 1 ? c?.openedDate ?? new Date().toISOString() : null,
        summary:
          order === 1
            ? `Exception detected under ${c?.contractNumber ?? 'contract'} for ${c?.domain ?? 'compliance'}.`
            : order === 2
              ? `Compiled ${c?.evidenceCount ?? 1} supporting ERP, quality, and contract artifacts.`
              : order === 3
                ? `Mapped evidence to ${(c?.clauseCitations ?? []).join(', ') || 'contract clauses'}.`
                : order === completedUpTo + 1
                  ? c?.nextAction ?? 'Active stage awaiting reviewer action.'
                  : order <= completedUpTo
                    ? `Stage verified and completed by ${c?.owner ?? 'reviewer'}.`
                    : 'Pending completion of preceding workflow stages.',
        evidenceRefs: order <= 3 ? c?.clauseCitations ?? [] : [],
        confidencePct: order === 3 ? 96.5 : undefined,
      }
    })
    this.caseTimelines[caseId] = synthesized
    return synthesized
  }

  completeCaseTimelineStage(caseId: string, stageId: string, reviewNote: string): CaseTimelineStage[] {
    const stages = this.getCaseTimeline(caseId)
    const idx = stages.findIndex((s) => s.id === stageId)
    if (idx === -1) throw new Error('Investigation stage not found')
    const target = stages[idx]
    target.status = 'Completed'
    target.timestamp = new Date().toISOString()
    if (reviewNote.trim()) {
      target.summary = reviewNote.trim()
    }
    const next = stages[idx + 1]
    if (next && next.status === 'Pending') {
      next.status = 'In Progress'
      next.timestamp = new Date().toISOString()
    }
    const assuranceCase = this.getAssuranceCaseById(caseId)
    if (assuranceCase) {
      if (idx === stages.length - 1) {
        assuranceCase.status = 'Closed - Recovered'
      } else if (next?.stage === 'Supplier Clarification') {
        assuranceCase.status = 'Issued to Supplier'
      } else if (next?.stage === 'Recovery Approval') {
        assuranceCase.status = 'Settlement Agreed'
      }
      this.appendAudit({
        actorName: 'Catherine Alvarez',
        actorRole: 'VP Global Procurement',
        action: `Completed Investigation Stage: ${target.stage}`,
        module: 'Assurance Cases',
        entityRef: assuranceCase.caseNumber,
        plant: 'Global',
        outcome: 'Success',
        details: target.summary,
      })
    }
    return stages
  }

  // --- P0.4 Compliance Rules & Tolerances ---
  getComplianceRules(): ComplianceRule[] {
    return this.complianceRules
  }

  updateComplianceRule(payload: UpdateComplianceRulePayload): ComplianceRule {
    const rule = this.complianceRules.find((r) => r.id === payload.id)
    if (!rule) throw new Error(`Compliance rule "${payload.id}" not found`)
    rule.thresholdValue = payload.thresholdValue
    rule.recoveryFormula = payload.recoveryFormula
    rule.severityOnBreach = payload.severityOnBreach
    rule.enabled = payload.enabled
    rule.lastUpdatedAt = new Date().toISOString().slice(0, 10)
    rule.updatedBy = 'Catherine Alvarez'
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: 'Updated Compliance Rule Definition',
      module: 'Settings',
      entityRef: rule.ruleCode,
      plant: 'Global',
      outcome: 'Success',
      details: `${rule.name}: enabled=${rule.enabled}, threshold="${rule.thresholdValue}".`,
    })
    return rule
  }

  getRuleExecutions(): RuleExecutionRecord[] {
    return this.ruleExecutions
  }

  // --- P1.5 My Tasks / Approval Inbox ---
  getInboxTasks(): InboxTaskItem[] {
    return this.inboxTasks
  }

  updateInboxTaskStatus(taskId: string, status: InboxTaskStatus): InboxTaskItem {
    const task = this.inboxTasks.find((t) => t.id === taskId)
    if (!task) throw new Error(`Task "${taskId}" not found`)
    task.status = status
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: `Updated Inbox Task Status -> ${status}`,
      module: 'Workflows',
      entityRef: task.taskCode,
      plant: 'Global',
      outcome: 'Success',
      details: `${task.title} (${task.linkedRef}) marked as ${status}.`,
    })
    return task
  }

  // --- P1.6 Data Sources & Integrations (Simulated) ---
  getDataSourceConnectors(): DataSourceConnector[] {
    return this.connectors
  }

  getIntegrationLogs(): IntegrationExecutionLog[] {
    return this.integrationLogs
  }

  // --- Final Completeness Audit P0 Extensions ---
  updateExceptionTriage(payload: UpdateExceptionTriagePayload): ComplianceException {
    const exc = this.exceptions.find((e) => e.id === payload.exceptionId)
    if (!exc) throw new Error(`Exception "${payload.exceptionId}" not found`)
    if (payload.status) exc.status = payload.status
    if (payload.severity) exc.severity = payload.severity
    if (payload.assignedTo) exc.assignedTo = payload.assignedTo
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: 'Updated Exception Triage State',
      module: 'Assurance Cases',
      entityRef: exc.exceptionCode,
      plant: exc.plant,
      outcome: 'Success',
      details: `Status=${exc.status}, Severity=${exc.severity}, Owner=${exc.assignedTo}.`,
    })
    return exc
  }

  convertExceptionToCase(exceptionId: string): AssuranceCase {
    const exc = this.exceptions.find((e) => e.id === exceptionId)
    if (!exc) throw new Error(`Exception "${exceptionId}" not found`)
    if (exc.linkedCaseId) {
      const existing = this.getAssuranceCaseById(exc.linkedCaseId)
      if (existing) return existing
    }
    const created = this.createAssuranceCase({
      title: exc.title,
      supplierId: exc.supplierId,
      contractId: exc.contractId,
      domain: exc.domain,
      severity: exc.severity,
      claimAmountUsd: exc.financialImpactUsd,
      targetResolutionDate: '2026-12-30',
      owner: exc.assignedTo,
      clauseCitations: [exc.clauseRef],
      nextAction: `Complete human evidence review for ${exc.exceptionCode} (${exc.sourceReference}).`,
    })
    created.linkedExceptionIds = [exc.id]
    exc.linkedCaseId = created.id
    exc.status = 'Case Created'
    return created
  }

  getContractAmendments(contractId: string): ContractAmendmentVersion[] {
    if (this.contractAmendments[contractId]) {
      return this.contractAmendments[contractId]
    }
    const c = this.getContractById(contractId)
    if (!c) return []
    return [
      {
        id: `${contractId}-base`,
        versionNumber: 'v1.0',
        amendmentCode: 'BASE',
        title: `Executed Base Agreement — ${c.title}`,
        effectiveDate: c.effectiveDate,
        status: 'Executed',
        commercialDeltaUsd: c.totalContractValueUsd,
        modifiedClauses: ['All Base Schedules'],
        legalApprover: c.legalReviewer,
        changeSummary: c.summary,
      },
    ]
  }

  getPartialGrnBreakdown(reconciliationId: string) {
    return this.partialGrns[reconciliationId] ?? null
  }

  getCaseEvidenceComparisons(caseId: string): EvidenceComparisonItem[] {
    if (this.caseComparisons[caseId]) return this.caseComparisons[caseId]
    const c = this.getAssuranceCaseById(caseId)
    if (!c) return []
    const synthesized: EvidenceComparisonItem[] = [
      {
        id: `${caseId}-evc-1`,
        topic: `${c.domain} Obligation Verification`,
        contractClauseRef: `${c.contractNumber} • ${c.clauseCitations[0] ?? 'Commercial Terms'}`,
        contractExcerpt: `Governing contract clause cited under ${c.contractNumber} obligates supplier compliance with contracted pricing, delivery, quality, and SLA schedules.`,
        sourceSystem: 'Oracle Fusion AP',
        sourceDocumentRef: `${c.caseNumber} Source Evidence Pack`,
        sourceExcerpt: `ERP and plant execution records document a commercial variance totaling $${c.claimAmountUsd.toLocaleString()}.`,
        provenanceHash: `sha256:${caseId}a91c...f302`,
        capturedAt: `${c.openedDate}T09:00:00Z`,
        discrepancyFinding: c.nextAction,
        verifiedByHuman: false,
      },
    ]
    this.caseComparisons[caseId] = synthesized
    return synthesized
  }

  toggleEvidenceVerification(caseId: string, comparisonId: string, verified: boolean): EvidenceComparisonItem[] {
    const items = this.getCaseEvidenceComparisons(caseId)
    const target = items.find((i) => i.id === comparisonId)
    if (!target) throw new Error('Evidence comparison item not found')
    target.verifiedByHuman = verified
    target.verifiedBy = verified ? 'Catherine Alvarez' : undefined
    const gates = this.getCaseClosureGates(caseId)
    const provGate = gates.find((g) => g.category === 'Evidence Provenance')
    if (provGate) {
      const verifiedCount = items.filter((i) => i.verifiedByHuman).length
      provGate.satisfied = verifiedCount === items.length
      provGate.reference = `${verifiedCount} / ${items.length} evidence items verified`
    }
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: verified ? 'Verified Evidence Comparison & Provenance' : 'Flagged Evidence for Re-Review',
      module: 'Assurance Cases',
      entityRef: target.sourceDocumentRef,
      plant: 'Global',
      outcome: 'Success',
      details: `${target.topic} (${target.provenanceHash}) verified=${verified}.`,
    })
    return items
  }

  getCaseRecoveryLines(caseId: string): RecoveryCalculationLine[] {
    if (this.caseRecoveryLines[caseId]) return this.caseRecoveryLines[caseId]
    const c = this.getAssuranceCaseById(caseId)
    if (!c) return []
    return [
      {
        id: `${caseId}-rcl-1`,
        lineLabel: c.title,
        ruleCode: 'RULE-REC-001',
        clauseRef: c.clauseCitations[0] ?? 'Sec 4.1',
        basisDescription: `Quantified commercial recovery claim under ${c.contractNumber}`,
        contractedUnitAmountUsd: 0,
        billedUnitAmountUsd: c.claimAmountUsd,
        allowedVariancePct: 0,
        qualifyingUnits: 1,
        uom: 'CLAIM',
        adjustmentUsd: 0,
      },
    ]
  }

  getCaseClarifications(caseId: string): SupplierClarificationMessage[] {
    if (!this.caseClarifications[caseId]) {
      this.caseClarifications[caseId] = []
    }
    return this.caseClarifications[caseId]
  }

  addCaseClarification(caseId: string, payload: CreateClarificationPayload): SupplierClarificationMessage {
    const c = this.getAssuranceCaseById(caseId)
    if (!c) throw new Error(`Case "${caseId}" not found`)
    const list = this.getCaseClarifications(caseId)
    const msg: SupplierClarificationMessage = {
      id: `clr-${Date.now()}`,
      direction: payload.direction,
      senderName: payload.direction === 'Supplier Response' ? `${c.supplierName} Commercial Desk` : 'Catherine Alvarez',
      senderOrganization:
        payload.direction === 'Supplier Response' ? c.supplierName : 'Supplier Contract Control (Procurement)',
      sentAt: new Date().toISOString(),
      subject: payload.subject,
      body: payload.body,
      responseDueDate: payload.responseDueDate || undefined,
      attachmentRef: payload.attachmentRef || undefined,
      isSimulatedDispatch: true,
    }
    this.caseClarifications[caseId] = [...list, msg]
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: `Logged ${payload.direction}`,
      module: 'Assurance Cases',
      entityRef: c.caseNumber,
      plant: 'Global',
      outcome: 'Success',
      details: `${payload.subject} (simulated local log).`,
    })
    return msg
  }

  getCaseCapas(caseId: string): CorrectiveActionItem[] {
    if (!this.caseCapas[caseId]) {
      this.caseCapas[caseId] = []
    }
    return this.caseCapas[caseId]
  }

  addCaseCapa(caseId: string, payload: CreateCapaPayload): CorrectiveActionItem {
    const c = this.getAssuranceCaseById(caseId)
    if (!c) throw new Error(`Case "${caseId}" not found`)
    const list = this.getCaseCapas(caseId)
    const created: CorrectiveActionItem = {
      id: `capa-${Date.now()}`,
      capaCode: `CAPA-2026-${String(43 + list.length).padStart(3, '0')}`,
      title: payload.title,
      rootCauseCategory: payload.rootCauseCategory,
      ownerName: payload.ownerName,
      ownerOrganization: payload.ownerOrganization,
      dueDate: payload.dueDate,
      status: 'Open',
      verificationCriteria: payload.verificationCriteria,
      lastUpdatedAt: new Date().toISOString().slice(0, 10),
    }
    this.caseCapas[caseId] = [created, ...list]
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: 'Created Corrective Action (CAPA)',
      module: 'Assurance Cases',
      entityRef: created.capaCode,
      plant: 'Global',
      outcome: 'Success',
      details: `${created.title} assigned to ${created.ownerName} (${created.ownerOrganization}).`,
    })
    return created
  }

  updateCapaStatus(caseId: string, capaId: string, status: CapaStatus): CorrectiveActionItem {
    const list = this.getCaseCapas(caseId)
    const item = list.find((a) => a.id === capaId)
    if (!item) throw new Error(`CAPA "${capaId}" not found`)
    item.status = status
    item.lastUpdatedAt = new Date().toISOString().slice(0, 10)
    const gates = this.getCaseClosureGates(caseId)
    const capaGate = gates.find((g) => g.category === 'Corrective Action')
    if (capaGate && list.length > 0) {
      const closedCount = list.filter((a) => a.status === 'Verified Closed').length
      capaGate.satisfied = closedCount === list.length
      capaGate.reference = `${closedCount} / ${list.length} CAPA items verified closed`
    }
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: `Updated CAPA Status -> ${status}`,
      module: 'Assurance Cases',
      entityRef: item.capaCode,
      plant: 'Global',
      outcome: 'Success',
      details: `${item.title} marked as ${status}.`,
    })
    return item
  }

  getCaseClosureGates(caseId: string): CaseClosureGateItem[] {
    if (this.caseClosureGates[caseId]) return this.caseClosureGates[caseId]
    const c = this.getAssuranceCaseById(caseId)
    const isClosed = c?.status === 'Closed - Recovered'
    const synthesized: CaseClosureGateItem[] = [
      {
        id: `${caseId}-cg-1`,
        label: 'All source evidence provenance hashes verified by human reviewer',
        category: 'Evidence Provenance',
        satisfied: isClosed,
        reference: isClosed ? 'Verified' : 'Pending reviewer verification',
      },
      {
        id: `${caseId}-cg-2`,
        label: 'Recovery approval sign-off obtained',
        category: 'Governance Approval',
        satisfied: isClosed || c?.status === 'Settlement Agreed',
        reference: isClosed ? 'Approved' : 'Pending workflow authorization',
      },
      {
        id: `${caseId}-cg-3`,
        label: 'Corrective actions (CAPA) verified closed',
        category: 'Corrective Action',
        satisfied: isClosed,
        reference: isClosed ? 'Closed' : 'Open / In Progress',
      },
      {
        id: `${caseId}-cg-4`,
        label: 'Credit note or AP invoice offset verified in Finance ledger',
        category: 'Financial Settlement',
        satisfied: isClosed,
        reference: isClosed ? 'Settled' : 'Pending settlement posting',
      },
    ]
    this.caseClosureGates[caseId] = synthesized
    return synthesized
  }

  getDocumentVersions(documentId: string): DocumentVersionRecord[] {
    if (this.documentVersions[documentId]) return this.documentVersions[documentId]
    const doc = this.documents.find((d) => d.id === documentId)
    if (!doc) return []
    return [
      {
        id: `${documentId}-v-cur`,
        version: doc.version,
        documentCode: doc.documentCode,
        fileName: doc.fileName,
        uploadedAt: doc.uploadedAt,
        uploadedBy: doc.uploadedBy,
        status: doc.version.includes('draft') ? 'Draft' : 'Active',
        changeNote: 'Current indexed document revision.',
        sha256Short: `${documentId.replace('-', '')}9a4f02`,
      },
    ]
  }

  // --- UI Finalization: Two Entry Points, Obligation Gate, AI Workspace & Verified Closure ---
  getExternalMappings(supplierId?: string): ExternalEntityMapping[] {
    if (!supplierId) return this.externalMappings
    return this.externalMappings.filter((m) => m.supplierId === supplierId)
  }

  createExternalMapping(payload: CreateExternalMappingPayload): ExternalEntityMapping {
    const supplier = this.getSupplierById(payload.supplierId)
    if (!supplier) throw new Error(`Supplier "${payload.supplierId}" not found`)
    const created: ExternalEntityMapping = {
      id: `map-${String(this.externalMappings.length + 1).padStart(3, '0')}`,
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      sourceSystem: payload.sourceSystem,
      externalVendorId: payload.externalVendorId.toUpperCase(),
      externalContractRef: payload.externalContractRef || undefined,
      businessUnit: payload.businessUnit,
      monitoringEnabled: payload.monitoringEnabled,
      syncCadence: payload.syncCadence,
      verified: true,
      lastMatchedAt: new Date().toISOString(),
    }
    this.externalMappings = [created, ...this.externalMappings]
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: 'Mapped External ERP Vendor Identity',
      module: 'Settings',
      entityRef: `${payload.sourceSystem}:${created.externalVendorId}`,
      plant: payload.businessUnit,
      outcome: 'Success',
      details: `Linked ${supplier.legalName} (${supplier.code}) to ${payload.sourceSystem} ID ${created.externalVendorId}.`,
    })
    return created
  }

  toggleExternalMapping(mappingId: string, monitoringEnabled: boolean): ExternalEntityMapping {
    const m = this.externalMappings.find((item) => item.id === mappingId)
    if (!m) throw new Error(`Mapping "${mappingId}" not found`)
    m.monitoringEnabled = monitoringEnabled
    this.appendAudit({
      actorName: 'Catherine Alvarez',
      actorRole: 'VP Global Procurement',
      action: monitoringEnabled ? 'Enabled Continuous Monitoring Scope' : 'Paused Continuous Monitoring Scope',
      module: 'Settings',
      entityRef: m.externalVendorId,
      plant: m.businessUnit,
      outcome: 'Success',
      details: `${m.supplierName} (${m.sourceSystem}) continuous monitoring set to ${monitoringEnabled ? 'Active' : 'Paused'}.`,
    })
    return m
  }

  getAssuranceRuns(): AssuranceEngineRun[] {
    return this.assuranceRuns
  }

  executeOnDemandInvestigation(payload: ExecuteOnDemandInvestigationPayload): AssuranceEngineRun {
    const supplier = this.getSupplierById(payload.supplierId)
    const contract = this.getContractById(payload.contractId)
    if (!supplier || !contract) {
      throw new Error('Selected supplier or governing contract not found')
    }

    const matchingGoods = this.goodsReceipts.filter(
      (g) =>
        g.contractId === contract.id &&
        (payload.selectedTransactionRefs.length === 0 ||
          payload.selectedTransactionRefs.includes(g.grnNumber) ||
          payload.selectedTransactionRefs.includes(g.invoiceNumber))
    )
    const matchingWorkOrders = this.workOrders.filter(
      (w) =>
        w.contractId === contract.id &&
        (payload.selectedTransactionRefs.length === 0 ||
          payload.selectedTransactionRefs.includes(w.workOrderNumber))
    )

    const goodsVariance = matchingGoods.reduce((sum, g) => sum + Math.max(0, g.varianceUsd), 0)
    const serviceVariance = matchingWorkOrders.reduce((sum, w) => sum + Math.max(0, w.varianceUsd), 0)
    const missingEvidenceNotes: string[] = []

    matchingGoods.forEach((g) => {
      if (g.matchStatus === 'Quality Hold') {
        missingEvidenceNotes.push(`Quality disposition / MTC pending on ${g.grnNumber} (${g.qualityCertificateRef}).`)
      }
    })
    matchingWorkOrders.forEach((w) => {
      if (!w.plantEngineerSignOff) {
        missingEvidenceNotes.push(`Missing plant engineer completion sign-off on ${w.workOrderNumber}.`)
      }
    })

    const totalTxns = matchingGoods.length + matchingWorkOrders.length
    const totalVariance =
      payload.businessModule === 'Services Assurance'
        ? serviceVariance
        : payload.businessModule === 'Goods Assurance'
          ? goodsVariance
          : goodsVariance + serviceVariance + contract.identifiedExposureUsd

    let outcome: AssuranceDecisionOutcome = 'PASS'
    if (totalTxns === 0 && payload.uploadedFileNames.length === 0 && contract.identifiedExposureUsd === 0) {
      outcome = 'INCOMPLETE_PENDING'
      missingEvidenceNotes.push('No connected ERP/WMS/CMMS transactions or uploaded documents found in selected window.')
    } else if (totalVariance > 0) {
      outcome = 'POTENTIAL_EXCEPTION'
    } else if (missingEvidenceNotes.length > 0) {
      outcome = 'INCOMPLETE_PENDING'
    }

    const runCode = `ASR-2026-${String(1043 + this.assuranceRuns.length).padStart(4, '0')}`
    const rulesExecuted =
      payload.businessModule === 'Services Assurance'
        ? ['RULE-SLA-003']
        : payload.businessModule === 'Goods Assurance'
          ? ['RULE-PRC-002', 'RULE-QTY-001', 'RULE-QA-001']
          : ['RULE-REC-001', 'RULE-PRC-002']

    const existingCase = this.assuranceCases.find((c) => c.contractId === contract.id)
    const created: AssuranceEngineRun = {
      id: `run-${String(this.assuranceRuns.length + 1).padStart(3, '0')}`,
      runCode,
      entryPoint: 'On-Demand Investigation',
      businessModule: payload.businessModule,
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      contractId: contract.id,
      contractNumber: contract.contractNumber,
      periodStart: payload.periodStart,
      periodEnd: payload.periodEnd,
      initiatedBy: payload.initiatedBy,
      executedAt: new Date().toISOString(),
      transactionsEvaluated: totalTxns,
      uploadedDocsCount: payload.uploadedFileNames.length,
      rulesExecuted,
      outcome,
      calculatedExposureUsd: totalVariance,
      summary:
        outcome === 'POTENTIAL_EXCEPTION'
          ? `Common Assurance Engine evaluated ${totalTxns} record(s) + ${payload.uploadedFileNames.length} uploaded file(s) for ${contract.contractNumber} (${payload.periodStart} to ${payload.periodEnd}) and detected $${totalVariance.toLocaleString()} deterministic variance.`
          : outcome === 'INCOMPLETE_PENDING'
            ? `Common Assurance Engine held check in INCOMPLETE_PENDING due to missing or unverified supporting evidence. Supplier is not marked non-compliant.`
            : `All ${totalTxns} evaluated record(s) under ${contract.contractNumber} complied with verified contractual rules (0% variance).`,
      missingEvidenceNotes,
      linkedCaseId: outcome === 'POTENTIAL_EXCEPTION' ? existingCase?.id : undefined,
      linkedCaseNumber: outcome === 'POTENTIAL_EXCEPTION' ? existingCase?.caseNumber : undefined,
      dedupeKey: `${contract.contractNumber}:${payload.periodStart}:${payload.periodEnd}:${payload.businessModule}`,
    }

    this.assuranceRuns = [created, ...this.assuranceRuns]
    this.appendAudit({
      actorName: payload.initiatedBy,
      actorRole: 'Assurance Investigator',
      action: `Executed On-Demand Investigation (${outcome})`,
      module: payload.businessModule === 'Services Assurance' ? 'Services Assurance' : 'Goods Assurance',
      entityRef: runCode,
      plant: contract.coveredPlants[0] ?? 'Global',
      outcome: outcome === 'POTENTIAL_EXCEPTION' ? 'Flagged' : 'Success',
      details: created.summary,
    })
    return created
  }

  openCaseFromRun(runId: string, actorName: string): AssuranceCase {
    const run = this.assuranceRuns.find((r) => r.id === runId)
    if (!run) throw new Error(`Assurance run "${runId}" not found`)
    if (run.linkedCaseId) {
      const existing = this.getAssuranceCaseById(run.linkedCaseId)
      if (existing) return existing
    }
    if (run.calculatedExposureUsd === null) {
      throw new Error(
        `Assurance run "${runId}" has unavailable exposure (null); cannot open mock case without a numeric exposure.`
      )
    }
    const created = this.createAssuranceCase({
      title: `${run.businessModule} Variance — ${run.contractNumber} (${run.runCode})`,
      supplierId: run.supplierId,
      contractId: run.contractId,
      domain: run.businessModule === 'Services Assurance' ? 'Services' : 'Goods',
      severity: run.calculatedExposureUsd >= 100000 ? 'Critical' : 'High',
      claimAmountUsd: Math.max(1000, run.calculatedExposureUsd),
      targetResolutionDate: '2027-01-12',
      owner: actorName,
      clauseCitations: run.rulesExecuted,
      nextAction: `Review deterministic variance from ${run.runCode} (${run.entryPoint}) and verify evidence provenance.`,
    })
    run.linkedCaseId = created.id
    run.linkedCaseNumber = created.caseNumber
    return created
  }

  verifyContractObligation(contractId: string, obligationId: string, actorName: string) {
    const contract = this.getContractById(contractId)
    if (!contract) throw new Error(`Contract "${contractId}" not found`)
    const obl = contract.obligations.find((o) => o.id === obligationId)
    if (!obl) throw new Error(`Obligation "${obligationId}" not found`)
    obl.activationState = 'Verified Active'
    obl.verifiedBy = actorName
    obl.lastVerifiedAt = new Date().toISOString().slice(0, 10)
    this.appendAudit({
      actorName,
      actorRole: 'Authorized Verifier',
      action: 'Verified & Activated Contractual Obligation',
      module: 'Contracts',
      entityRef: `${contract.contractNumber} / ${obl.clauseRef}`,
      plant: contract.coveredPlants[0] ?? 'Global',
      outcome: 'Success',
      details: `Activated "${obl.title}" for automated compliance decisions.`,
    })
    return obl
  }

  getAiInvestigation(caseId: string): AiInvestigationReport | null {
    return this.aiInvestigations[caseId] ?? null
  }

  runAiInvestigation(caseId: string, actorName: string): AiInvestigationReport {
    const c = this.getAssuranceCaseById(caseId)
    if (!c) throw new Error(`Case "${caseId}" not found`)
    const comps = this.getCaseEvidenceComparisons(caseId)
    const report: AiInvestigationReport = {
      id: `ai-inv-${Date.now()}`,
      caseId,
      runCode: `LG-2026-${String(815 + Object.keys(this.aiInvestigations).length).padStart(4, '0')}`,
      modelLabel: 'LangGraph Investigation Graph (Simulated Advisory Run)',
      executedAt: new Date().toISOString(),
      confidencePct: 96.8,
      executiveSummary: `Advisory synthesis for ${c.caseNumber} (${c.supplierName}) confirms ${c.domain} discrepancy valued deterministically at $${c.claimAmountUsd.toLocaleString()} under ${c.contractNumber}.`,
      clauseInterpretation: `Reviewed governing citations (${c.clauseCitations.join(', ')}) against active contract version and amendment lineage. No bilateral waiver found overriding these terms.`,
      discrepancyExplanation:
        comps[0]?.discrepancyFinding ??
        `Source transaction evidence diverges from contracted rate/delivery obligation under ${c.contractNumber}. Deterministic Python calculation remains authoritative.`,
      missingEvidenceChecks: [
        `Checked ${comps.length} linked provenance record(s) across connected enterprise systems.`,
        'Verify whether any offline commercial email waiver was granted outside CLM.',
      ],
      recommendedSteps: [
        'Complete human analyst sign-off on all side-by-side evidence comparison cards.',
        'Transmit formal clarification notice citing exact clause and source document hash.',
        'Route finalized deterministic recovery worksheet through dual-control approval workflow.',
      ],
      draftClarificationSubject: `Formal Assurance Inquiry — ${c.caseNumber} (${c.contractNumber})`,
      draftClarificationBody: `Dear ${c.supplierName} Commercial Team,\n\nDuring our compliance review of ${c.contractNumber} (${c.clauseCitations.join(', ')}), we identified a quantified variance of $${c.claimAmountUsd.toLocaleString()} under ${c.caseNumber}.\n\nPlease review the attached evidence dossier and confirm credit memo issuance or provide supporting counter-evidence by ${c.targetResolutionDate}.\n\nRegards,\n${actorName}`,
      recommendedCapas: [
        `Implement automated pre-billing validation against ${c.contractNumber} verified schedules.`,
        'Track 3 consecutive compliant periods before lifting elevated monitoring watch.',
      ],
      citations: comps.map((item, idx) => ({
        id: `cit-${caseId}-${idx}`,
        sourceType: 'Contract Clause',
        reference: `${item.contractClauseRef} / ${item.sourceDocumentRef}`,
        excerpt: item.discrepancyFinding,
        provenanceHash: item.provenanceHash,
      })),
      isSimulatedAdvisory: true,
    }
    this.aiInvestigations[caseId] = report
    this.appendAudit({
      actorName,
      actorRole: 'Assurance Investigator',
      action: 'Executed Advisory AI Investigation (LangGraph)',
      module: 'Assurance Cases',
      entityRef: `${c.caseNumber} / ${report.runCode}`,
      plant: 'Global',
      outcome: 'Success',
      details: `Generated evidence-cited advisory report (${report.confidencePct}% confidence). Deterministic recovery figures unchanged.`,
    })
    return report
  }

  recordSimulatedSettlement(caseId: string, settlementRef: string, actorName: string): AssuranceCase {
    const c = this.getAssuranceCaseById(caseId)
    if (!c) throw new Error(`Case "${caseId}" not found`)
    c.agreedRecoveryUsd = c.claimAmountUsd
    c.status = 'Settlement Agreed'
    const gates = this.getCaseClosureGates(caseId)
    const finGate = gates.find((g) => g.category === 'Financial Settlement')
    if (finGate) {
      finGate.satisfied = true
      finGate.reference = `Simulated Settlement ${settlementRef} ($${c.agreedRecoveryUsd.toLocaleString()})`
    }
    const govGate = gates.find((g) => g.category === 'Governance Approval')
    if (govGate && !govGate.satisfied) {
      govGate.satisfied = true
      govGate.reference = `Authorized by ${actorName} (${settlementRef})`
    }
    this.appendAudit({
      actorName,
      actorRole: 'Finance / Recovery Approver',
      action: 'Recorded Simulated Commercial Settlement',
      module: 'Assurance Cases',
      entityRef: `${c.caseNumber} / ${settlementRef}`,
      plant: 'Global',
      outcome: 'Success',
      details: `Recorded simulated settlement of $${c.agreedRecoveryUsd.toLocaleString()} (${settlementRef}).`,
    })
    return c
  }

  executeVerifiedCaseClosure(caseId: string, actorName: string): AssuranceCase {
    const c = this.getAssuranceCaseById(caseId)
    if (!c) throw new Error(`Case "${caseId}" not found`)
    const gates = this.getCaseClosureGates(caseId)
    const unsatisfied = gates.filter((g) => !g.satisfied)
    if (unsatisfied.length > 0) {
      throw new Error(
        `Verified Closure blocked: ${unsatisfied.length} mandatory closure gate(s) remain unsatisfied (${unsatisfied.map((g) => g.category).join(', ')}).`
      )
    }
    c.status = 'Closed - Recovered'
    const timeline = this.getCaseTimeline(caseId)
    timeline.forEach((stage) => {
      stage.status = 'Completed'
      if (!stage.timestamp) stage.timestamp = new Date().toISOString()
    })
    this.appendAudit({
      actorName,
      actorRole: 'Closure Authority',
      action: 'Executed Verified Case Closure (4/4 Gates Satisfied)',
      module: 'Assurance Cases',
      entityRef: c.caseNumber,
      plant: 'Global',
      outcome: 'Success',
      details: `Closed ${c.caseNumber} with verified provenance, approvals, CAPA closure, and settlement evidence.`,
    })
    return c
  }

  // --- Master Enterprise Integration, Data Mapping, Excel Import & Governance ---
  getEnterpriseConnectors(): EnterpriseConnector[] {
    return this.enterpriseConnectors
  }

  updateEnterpriseConnector(payload: UpdateConnectorConfigPayload): EnterpriseConnector {
    const conn = this.enterpriseConnectors.find((c) => c.id === payload.id)
    if (!conn) throw new Error(`Connector "${payload.id}" not found`)
    conn.endpointUrl = payload.endpointUrl
    conn.authMethod = payload.authMethod
    conn.permissionScope = payload.permissionScope
    conn.syncMode = payload.syncMode
    conn.syncSchedule = payload.syncSchedule
    conn.selectedPlants = payload.selectedPlants
    if (conn.status === 'Planned (Not Configured)') {
      conn.status = 'Simulated — Connected'
      conn.lastSyncAt = new Date().toISOString()
    }
    this.appendAudit({
      actorName: 'Rajesh Verma',
      actorRole: 'Platform Admin',
      action: 'Updated Enterprise Connector Configuration',
      module: 'Settings',
      entityRef: conn.connectorCode,
      plant: conn.selectedPlants[0] ?? 'Global',
      outcome: 'Success',
      details: `Configured ${conn.providerName} (${conn.syncMode}, ${conn.syncSchedule}).`,
    })
    return conn
  }

  reconnectEnterpriseConnector(id: string): EnterpriseConnector {
    const conn = this.enterpriseConnectors.find((c) => c.id === id)
    if (!conn) throw new Error(`Connector "${id}" not found`)
    conn.status = 'Simulated — Connected'
    conn.lastError = undefined
    conn.credentialExpiresAt = '2027-12-09'
    conn.lastSyncAt = new Date().toISOString()
    this.appendAudit({
      actorName: 'Rajesh Verma',
      actorRole: 'Platform Admin',
      action: 'Reconnected Enterprise Connector (Simulated OAuth Refresh)',
      module: 'Settings',
      entityRef: conn.connectorCode,
      plant: 'Global',
      outcome: 'Success',
      details: `Refreshed simulated token for ${conn.providerName}.`,
    })
    return conn
  }

  disconnectEnterpriseConnector(id: string): EnterpriseConnector {
    const conn = this.enterpriseConnectors.find((c) => c.id === id)
    if (!conn) throw new Error(`Connector "${id}" not found`)
    conn.status = 'Disconnected'
    conn.credentialExpiresAt = null
    this.appendAudit({
      actorName: 'Rajesh Verma',
      actorRole: 'Platform Admin',
      action: 'Disconnected & Revoked Connector Access',
      module: 'Settings',
      entityRef: conn.connectorCode,
      plant: 'Global',
      outcome: 'Flagged',
      details: `Revoked simulated credentials for ${conn.providerName}.`,
    })
    return conn
  }

  getIngestedEmails(): IngestedEmailEvidence[] {
    return this.ingestedEmails
  }

  routeEmailToIngestion(emailId: string): DocumentIngestionJob {
    const email = this.ingestedEmails.find((e) => e.id === emailId)
    if (!email) throw new Error(`Email "${emailId}" not found`)
    const job = this.stageDocumentUpload({
      fileName: email.attachmentName,
      category:
        email.classification === 'Quality Certificate'
          ? 'Quality Inspection Certificate'
          : 'Supplier Invoice',
      supplierId: email.supplierId,
      contractNumber: email.contractNumber,
      plant: 'Detroit Assembly (US-DET-01)',
      uploadedBy: `${email.provider} Connector`,
    })
    email.status = 'Extracted'
    email.routedJobCode = job.jobCode
    return job
  }

  getFieldMappings(): FieldMappingRule[] {
    return this.fieldMappings
  }

  getMappingVersions(): MappingVersionEntry[] {
    return this.mappingVersions
  }

  getQuarantinedRecords(): QuarantinedRecord[] {
    return this.quarantinedRecords
  }

  resolveQuarantinedRecord(
    id: string,
    action: 'map' | 'suppress' | 'reprocess',
    supplierId?: string
  ): QuarantinedRecord {
    const rec = this.quarantinedRecords.find((q) => q.id === id)
    if (!rec) throw new Error(`Quarantined record "${id}" not found`)
    if (action === 'map') {
      rec.status = 'Resolved — Mapped'
      if (supplierId) {
        this.createExternalMapping({
          supplierId,
          sourceSystem: 'SAP S/4HANA MM',
          externalVendorId: rec.rawExternalVendorId,
          businessUnit: rec.plant,
          monitoringEnabled: true,
          syncCadence: 'Every 4 Hours',
        })
      }
    } else if (action === 'suppress') {
      rec.status = 'Suppressed Duplicate'
    } else {
      rec.status = 'Reprocessed'
    }
    this.appendAudit({
      actorName: 'Sophia Lindholm',
      actorRole: 'Organization Admin',
      action: `Resolved Quarantined Record (${rec.status})`,
      module: 'Settings',
      entityRef: rec.quarantineCode,
      plant: rec.plant,
      outcome: 'Success',
      details: `${rec.externalRef} (${rec.issueType}) resolved via action=${action}.`,
    })
    return rec
  }

  importExcelWorkbook(payload: ExcelImportPayload): DocumentIngestionJob {
    const supplier = this.getSupplierById(payload.supplierId)
    if (!supplier) throw new Error(`Supplier "${payload.supplierId}" not found`)
    const id = `ing-${String(this.ingestionJobs.length + 1).padStart(3, '0')}`
    const jobCode = `ING-2026-${String(920 + this.ingestionJobs.length).padStart(4, '0')}`
    const job: DocumentIngestionJob = {
      id,
      jobCode,
      fileName: `${payload.fileName} [${payload.sheetName}]`,
      category: 'Supplier Invoice',
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      contractNumber: payload.contractNumber,
      plant: payload.plant,
      uploadedBy: 'Excel Column Mapper',
      uploadedAt: new Date().toISOString(),
      fileSizeKb: 640,
      status: 'Needs Verification',
      extractionProgressPct: 100,
      currentStep: `Mapped ${payload.columnMappings.length} columns across ${payload.rowCount} rows from sheet "${payload.sheetName}" — verify extracted cells`,
      retryCount: 0,
      extractedFields: payload.columnMappings.slice(0, 5).map((m, idx) => ({
        id: `${id}-xl-${idx}`,
        fieldName: `${m.targetField} (Sheet ${payload.sheetName} • Col ${m.sourceColumn})`,
        extractedValue: m.sampleValue,
        sourcePage: 1,
        confidencePct: 99.4,
        verified: false,
      })),
    }
    this.ingestionJobs = [job, ...this.ingestionJobs]
    this.appendAudit({
      actorName: 'David Chen',
      actorRole: 'Procurement Lead',
      action: 'Imported Mapped Excel Workbook',
      module: 'Goods Assurance',
      entityRef: jobCode,
      plant: payload.plant,
      outcome: 'Success',
      details: `Mapped sheet "${payload.sheetName}" (${payload.rowCount} rows) from ${payload.fileName}.`,
    })
    return job
  }

  getOrganizations(): TenantOrganization[] {
    return this.organizations
  }

  getDelegations(): DelegationRecord[] {
    return this.delegations
  }

  addDelegation(payload: Omit<DelegationRecord, 'id' | 'status'>): DelegationRecord {
    const created: DelegationRecord = {
      ...payload,
      id: `del-${String(this.delegations.length + 1).padStart(2, '0')}`,
      status: 'Active',
    }
    this.delegations = [created, ...this.delegations]
    this.appendAudit({
      actorName: payload.delegatorName,
      actorRole: payload.delegatorRole,
      action: 'Configured Approval Authority Delegation',
      module: 'Workflows',
      entityRef: created.id.toUpperCase(),
      plant: 'Global',
      outcome: 'Success',
      details: `Delegated up to $${payload.maxAmountUsd.toLocaleString()} to ${payload.delegateName} (${payload.validFrom} to ${payload.validTo}).`,
    })
    return created
  }

  getApprovalHistory(): ApprovalHistoryRecord[] {
    return this.approvalHistory
  }

  private appendAudit(entry: Omit<AuditLogEntry, 'id' | 'timestamp'>): void {
    const created: AuditLogEntry = {
      ...entry,
      id: `aud-${String(this.auditLogs.length + 1).padStart(3, '0')}`,
      timestamp: new Date().toISOString(),
    }
    this.auditLogs = [created, ...this.auditLogs]
  }
}

export const mockRepository = new MockManufacturingRepository()
