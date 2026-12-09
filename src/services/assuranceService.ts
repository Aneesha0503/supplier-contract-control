import {
  computeCaseTimelineProgress,
  computeClosureReadiness,
  computeExceptionTriageSummary,
  computeGoodsAssuranceSummary,
  computeRecoveryCalculationBreakdown,
  computeRecoverySummary,
  computeServicesAssuranceSummary,
} from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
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
      mockHandler: () => {
        const records = mockRepository.getGoodsReceipts()
        return {
          records,
          summary: computeGoodsAssuranceSummary(records),
        }
      },
    })
  },

  async getServicesAssurance(signal?: AbortSignal): Promise<ApiResponse<ServicesAssuranceDto>> {
    return apiRequest<ServicesAssuranceDto>('/assurance/services', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const records = mockRepository.getWorkOrders()
        return {
          records,
          summary: computeServicesAssuranceSummary(records),
        }
      },
    })
  },

  async getObligationsAndRecovery(signal?: AbortSignal): Promise<ApiResponse<ObligationsRecoveryDto>> {
    return apiRequest<ObligationsRecoveryDto>('/assurance/obligations-recovery', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const obligations: ObligationWithContext[] = mockRepository.getContracts().flatMap((c) =>
          c.obligations.map((obl) => ({
            ...obl,
            contractId: c.id,
            contractNumber: c.contractNumber,
            supplierId: c.supplierId,
            supplierName: c.supplierName,
          }))
        )
        const claims = mockRepository.getRecoveryClaims()
        const cases = mockRepository.getAssuranceCases()
        return {
          obligations,
          claims,
          summary: computeRecoverySummary(claims, cases),
        }
      },
    })
  },

  async listExceptions(signal?: AbortSignal): Promise<ApiResponse<ComplianceException[]>> {
    return apiRequest<ComplianceException[]>('/assurance/exceptions', {
      method: 'GET',
      signal,
      mockHandler: () => mockRepository.getExceptions(),
    })
  },

  async listCases(signal?: AbortSignal): Promise<ApiResponse<AssuranceCase[]>> {
    return apiRequest<AssuranceCase[]>('/assurance/cases', {
      method: 'GET',
      signal,
      mockHandler: () => mockRepository.getAssuranceCases(),
    })
  },

  async createCase(payload: CreateAssuranceCasePayload): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>('/assurance/cases', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.createAssuranceCase(payload),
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
    return apiRequest(`/assurance/cases/${caseId}`, {
      method: 'GET',
      signal,
      mockHandler: () => {
        const assuranceCase = mockRepository.getAssuranceCaseById(caseId)
        if (!assuranceCase) {
          throw new Error(`Assurance case "${caseId}" was not found.`)
        }
        const timeline = mockRepository.getCaseTimeline(caseId)
        const evidenceComparisons = mockRepository.getCaseEvidenceComparisons(caseId)
        const recoveryLines = mockRepository.getCaseRecoveryLines(caseId)
        const clarifications = mockRepository.getCaseClarifications(caseId)
        const capas = mockRepository.getCaseCapas(caseId)
        const closureGates = mockRepository.getCaseClosureGates(caseId)
        const linkedExceptions = mockRepository
          .getExceptions()
          .filter(
            (e) =>
              assuranceCase.linkedExceptionIds.includes(e.id) ||
              e.linkedCaseId === assuranceCase.id
          )
        const linkedDocuments = mockRepository
          .getDocuments()
          .filter(
            (d) =>
              d.contractId === assuranceCase.contractId ||
              d.supplierId === assuranceCase.supplierId
          )
        return {
          assuranceCase,
          timeline,
          progress: computeCaseTimelineProgress(timeline),
          evidenceComparisons,
          recoveryBreakdown: computeRecoveryCalculationBreakdown(recoveryLines),
          clarifications,
          capas,
          closureGates,
          closureReadiness: computeClosureReadiness(closureGates),
          linkedExceptions,
          linkedDocuments,
        }
      },
    })
  },

  async completeTimelineStage(
    caseId: string,
    stageId: string,
    reviewNote: string
  ): Promise<ApiResponse<CaseTimelineStage[]>> {
    return apiRequest<CaseTimelineStage[]>(`/assurance/cases/${caseId}/timeline/${stageId}`, {
      method: 'PATCH',
      body: { reviewNote },
      mockHandler: () => mockRepository.completeCaseTimelineStage(caseId, stageId, reviewNote),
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
        mockHandler: () => mockRepository.toggleEvidenceVerification(caseId, comparisonId, verified),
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
      mockHandler: () => mockRepository.addCaseClarification(caseId, payload),
    })
  },

  async addCapa(
    caseId: string,
    payload: CreateCapaPayload
  ): Promise<ApiResponse<CorrectiveActionItem>> {
    return apiRequest<CorrectiveActionItem>(`/assurance/cases/${caseId}/capas`, {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.addCaseCapa(caseId, payload),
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
      mockHandler: () => mockRepository.updateCapaStatus(caseId, capaId, status),
    })
  },

  async getExceptionTriageQueue(signal?: AbortSignal): Promise<
    ApiResponse<{
      exceptions: ComplianceException[]
      summary: ReturnType<typeof computeExceptionTriageSummary>
    }>
  > {
    return apiRequest('/assurance/exceptions/triage', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const exceptions = mockRepository.getExceptions()
        return {
          exceptions,
          summary: computeExceptionTriageSummary(exceptions),
        }
      },
    })
  },

  async updateExceptionTriage(
    payload: UpdateExceptionTriagePayload
  ): Promise<ApiResponse<ComplianceException>> {
    return apiRequest<ComplianceException>(`/assurance/exceptions/${payload.exceptionId}/triage`, {
      method: 'PATCH',
      body: payload,
      mockHandler: () => mockRepository.updateExceptionTriage(payload),
    })
  },

  async convertExceptionToCase(exceptionId: string): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/exceptions/${exceptionId}/convert-to-case`, {
      method: 'POST',
      mockHandler: () => mockRepository.convertExceptionToCase(exceptionId),
    })
  },
}
