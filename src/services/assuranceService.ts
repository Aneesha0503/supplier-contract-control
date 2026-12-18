import {
  computeCaseTimelineProgress,
  computeClosureReadiness,
  type computeExceptionTriageSummary,
  type computeGoodsAssuranceSummary,
  computeRecoveryCalculationBreakdown,
  computeRecoverySummary,
  type computeServicesAssuranceSummary,
} from '@/domain/assuranceMetrics'
import { apiRequest } from './apiClient'
import { contractService } from './contractService'
import type { ApiResponse } from '@/types/api'
import type {
  AssuranceCase,
  ComplianceException,
  CreateAssuranceCasePayload,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
  RecoveryClaim,
} from '@/types/assurance'
import type { ContractObligation } from '@/types/contract'
import type { CaseTimelineStage } from '@/types/extensions'
import type {
  CapaStatus,
  CaseClosureGateItem,
  CorrectiveActionItem,
  CreateCapaPayload,
  CreateClarificationPayload,
  EvidenceComparisonItem,
  SupplierClarificationMessage,
  UpdateExceptionTriagePayload,
} from '@/types/completeness'
import type { RepositoryDocument } from '@/types/governance'

export interface GoodsAssuranceDto {
  records: GoodsReceiptRecord[]
  summary: ReturnType<typeof computeGoodsAssuranceSummary>
}

export interface ServicesAssuranceDto {
  records: MaintenanceWorkOrder[]
  summary: ReturnType<typeof computeServicesAssuranceSummary>
}

export interface ObligationWithContext extends ContractObligation {
  contractId: string
  contractNumber: string
  supplierId: string
  supplierName: string
}

export interface ObligationsRecoveryDto {
  obligations: ObligationWithContext[]
  claims: RecoveryClaim[]
  summary: ReturnType<typeof computeRecoverySummary>
}

export const assuranceService = {
  async getGoodsAssurance(signal?: AbortSignal): Promise<ApiResponse<GoodsAssuranceDto>> {
    return apiRequest<GoodsAssuranceDto>('/assurance/goods', {
      method: 'GET',
      signal,
    })
  },

  async getServicesAssurance(signal?: AbortSignal): Promise<ApiResponse<ServicesAssuranceDto>> {
    return apiRequest<ServicesAssuranceDto>('/assurance/services', {
      method: 'GET',
      signal,
    })
  },

  async getObligationsAndRecovery(signal?: AbortSignal): Promise<ApiResponse<ObligationsRecoveryDto>> {
    // Compose live obligations from PostgreSQL contracts + live assurance cases
    const [contractsRes, casesRes] = await Promise.all([
      contractService.list({}, signal),
      this.listCases(signal),
    ])
    const obligations: ObligationWithContext[] = contractsRes.data.flatMap((c) =>
      c.obligations.map((obl) => ({
        ...obl,
        contractId: c.id,
        contractNumber: c.contractNumber,
        supplierId: c.supplierId,
        supplierName: c.supplierName,
      }))
    )
    const claims: RecoveryClaim[] = []
    return {
      data: {
        obligations,
        claims,
        summary: computeRecoverySummary(claims, casesRes.data),
      },
      meta: contractsRes.meta,
    }
  },

  async listExceptions(signal?: AbortSignal): Promise<ApiResponse<ComplianceException[]>> {
    return apiRequest<ComplianceException[]>('/assurance/exceptions', {
      method: 'GET',
      signal,
    })
  },

  async listCases(signal?: AbortSignal): Promise<ApiResponse<AssuranceCase[]>> {
    return apiRequest<AssuranceCase[]>('/assurance/cases', {
      method: 'GET',
      signal,
    })
  },

  async createCase(payload: CreateAssuranceCasePayload): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>('/assurance/cases', {
      method: 'POST',
      body: payload,
    })
  },

  async getCaseDetail(
    caseId: string,
    signal?: AbortSignal
  ): Promise<
    ApiResponse<{
      assuranceCase: AssuranceCase
      timeline: CaseTimelineStage[]
      progress: ReturnType<typeof computeCaseTimelineProgress>
      evidenceComparisons: EvidenceComparisonItem[]
      recoveryBreakdown: ReturnType<typeof computeRecoveryCalculationBreakdown>
      clarifications: SupplierClarificationMessage[]
      capas: CorrectiveActionItem[]
      closureGates: CaseClosureGateItem[]
      closureReadiness: ReturnType<typeof computeClosureReadiness>
      linkedExceptions: ComplianceException[]
      linkedDocuments: RepositoryDocument[]
    }>
  > {
    const res = await apiRequest<{
      assuranceCase: AssuranceCase
      timeline?: CaseTimelineStage[]
      progress?: ReturnType<typeof computeCaseTimelineProgress>
      evidenceComparisons?: EvidenceComparisonItem[]
      recoveryBreakdown?: ReturnType<typeof computeRecoveryCalculationBreakdown>
      clarifications?: SupplierClarificationMessage[]
      capas?: CorrectiveActionItem[]
      closureGates?: CaseClosureGateItem[]
      closureReadiness?: ReturnType<typeof computeClosureReadiness>
      linkedExceptions?: ComplianceException[]
      linkedDocuments?: RepositoryDocument[]
    }>(`/assurance/cases/${caseId}`, {
      method: 'GET',
      signal,
    })

    const timeline = res.data.timeline ?? []
    const closureGates = res.data.closureGates ?? []
    return {
      ...res,
      data: {
        assuranceCase: res.data.assuranceCase,
        timeline,
        progress: res.data.progress ?? computeCaseTimelineProgress(timeline),
        evidenceComparisons: res.data.evidenceComparisons ?? [],
        recoveryBreakdown:
          res.data.recoveryBreakdown ?? computeRecoveryCalculationBreakdown([]),
        clarifications: res.data.clarifications ?? [],
        capas: res.data.capas ?? [],
        closureGates,
        closureReadiness: res.data.closureReadiness ?? computeClosureReadiness(closureGates),
        linkedExceptions: res.data.linkedExceptions ?? [],
        linkedDocuments: res.data.linkedDocuments ?? [],
      },
    }
  },

  async completeTimelineStage(
    caseId: string,
    stageId: string,
    reviewNote: string
  ): Promise<ApiResponse<CaseTimelineStage[]>> {
    return apiRequest<CaseTimelineStage[]>(`/assurance/cases/${caseId}/timeline/${stageId}`, {
      method: 'PATCH',
      body: { reviewNote },
    })
  },

  async toggleEvidenceVerification(
    caseId: string,
    comparisonId: string,
    verified: boolean
  ): Promise<ApiResponse<EvidenceComparisonItem[]>> {
    return apiRequest<EvidenceComparisonItem[]>(
      `/assurance/cases/${caseId}/evidence/${comparisonId}`,
      {
        method: 'PATCH',
        body: { verified },
      }
    )
  },

  async addClarification(
    caseId: string,
    payload: CreateClarificationPayload
  ): Promise<ApiResponse<SupplierClarificationMessage>> {
    return apiRequest<SupplierClarificationMessage>(`/assurance/cases/${caseId}/clarifications`, {
      method: 'POST',
      body: payload,
    })
  },

  async addCapa(
    caseId: string,
    payload: CreateCapaPayload
  ): Promise<ApiResponse<CorrectiveActionItem>> {
    return apiRequest<CorrectiveActionItem>(`/assurance/cases/${caseId}/capas`, {
      method: 'POST',
      body: payload,
    })
  },

  async updateCapaStatus(
    caseId: string,
    capaId: string,
    status: CapaStatus
  ): Promise<ApiResponse<CorrectiveActionItem>> {
    return apiRequest<CorrectiveActionItem>(`/assurance/cases/${caseId}/capas/${capaId}`, {
      method: 'PATCH',
      body: { status },
    })
  },

  async setCaseCapaCompleted(
    caseId: string,
    capaCompleted: boolean
  ): Promise<ApiResponse<{ id: string; capaCompleted: boolean }>> {
    return apiRequest<{ id: string; capaCompleted: boolean }>(`/assurance/cases/${caseId}/capa`, {
      method: 'PATCH',
      body: { capaCompleted },
    })
  },

  async getExceptionTriageQueue(signal?: AbortSignal): Promise<
    ApiResponse<{
      exceptions: ComplianceException[]
      summary: ReturnType<typeof computeExceptionTriageSummary>
    }>
  > {
    return apiRequest<{
      exceptions: ComplianceException[]
      summary: ReturnType<typeof computeExceptionTriageSummary>
    }>('/assurance/exceptions/triage', {
      method: 'GET',
      signal,
    })
  },

  async updateExceptionTriage(
    payload: UpdateExceptionTriagePayload
  ): Promise<ApiResponse<ComplianceException>> {
    return apiRequest<ComplianceException>(`/assurance/exceptions/${payload.exceptionId}/triage`, {
      method: 'PATCH',
      body: payload,
    })
  },

  async convertExceptionToCase(exceptionId: string): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/exceptions/${exceptionId}/convert-to-case`, {
      method: 'POST',
    })
  },
}
