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
