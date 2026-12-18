import { computeAssuranceRunsSummary } from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type { AssuranceCase } from '@/types/assurance'
import type { ContractObligation } from '@/types/contract'
import type {
  AiInvestigationReport,
  AssuranceEngineRun,
  CreateExternalMappingPayload,
  ExecuteOnDemandInvestigationPayload,
  ExternalEntityMapping,
} from '@/types/engine'

export const assuranceEngineService = {
  async listRuns(signal?: AbortSignal): Promise<
    ApiResponse<{
      runs: AssuranceEngineRun[]
      summary: ReturnType<typeof computeAssuranceRunsSummary>
    }>
  > {
    return apiRequest('/assurance/runs', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const runs = mockRepository.getAssuranceRuns()
        return {
          runs,
          summary: computeAssuranceRunsSummary(runs),
        }
      },
    })
  },

  async executeOnDemandInvestigation(
    payload: ExecuteOnDemandInvestigationPayload
  ): Promise<ApiResponse<AssuranceEngineRun>> {
    return apiRequest<AssuranceEngineRun>('/assurance/investigations/run', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.executeOnDemandInvestigation(payload),
    })
  },

  async openCaseFromRun(runId: string, actorName: string): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/runs/${runId}/open-case`, {
      method: 'POST',
      body: { actorName },
      mockHandler: () => mockRepository.openCaseFromRun(runId, actorName),
    })
  },

  async listExternalMappings(
    supplierId?: string,
    signal?: AbortSignal
  ): Promise<ApiResponse<ExternalEntityMapping[]>> {
    return apiRequest<ExternalEntityMapping[]>('/integrations/mappings', {
      method: 'GET',
      query: { supplier_id: supplierId },
      signal,
      mockHandler: () => mockRepository.getExternalMappings(supplierId),
    })
  },

  async createExternalMapping(
    payload: CreateExternalMappingPayload
  ): Promise<ApiResponse<ExternalEntityMapping>> {
    return apiRequest<ExternalEntityMapping>('/integrations/mappings', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.createExternalMapping(payload),
    })
  },

  async toggleExternalMapping(
    mappingId: string,
    monitoringEnabled: boolean
  ): Promise<ApiResponse<ExternalEntityMapping>> {
    return apiRequest<ExternalEntityMapping>(`/integrations/mappings/${mappingId}`, {
      method: 'PATCH',
      body: { monitoringEnabled },
      mockHandler: () => mockRepository.toggleExternalMapping(mappingId, monitoringEnabled),
    })
  },

  async verifyObligation(
    contractId: string,
    obligationId: string,
    actorName: string
  ): Promise<ApiResponse<ContractObligation>> {
    return apiRequest<ContractObligation>(
      `/contracts/${contractId}/obligations/${obligationId}/verify`,
      {
        method: 'POST',
        body: { actorName },
        mockHandler: () =>
          mockRepository.verifyContractObligation(contractId, obligationId, actorName),
      }
    )
  },

  async getAiInvestigation(
    caseId: string,
    signal?: AbortSignal
  ): Promise<ApiResponse<AiInvestigationReport | null>> {
    return apiRequest<AiInvestigationReport | null>(
      `/assurance/cases/${caseId}/ai-investigation`,
      {
        method: 'GET',
        signal,
        mockHandler: () => mockRepository.getAiInvestigation(caseId),
      }
    )
  },

  async runAiInvestigation(
    caseId: string,
    actorName: string
  ): Promise<ApiResponse<AiInvestigationReport>> {
    return apiRequest<AiInvestigationReport>(`/assurance/cases/${caseId}/ai-investigate`, {
      method: 'POST',
      body: { actorName },
      mockHandler: () => mockRepository.runAiInvestigation(caseId, actorName),
    })
  },

  async recordSimulatedSettlement(
    caseId: string,
    settlementRef: string,
    actorName: string
  ): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/cases/${caseId}/settlement`, {
      method: 'POST',
      body: { settlementRef, actorName },
      mockHandler: () =>
        mockRepository.recordSimulatedSettlement(caseId, settlementRef, actorName),
    })
  },

  async executeVerifiedClosure(
    caseId: string,
    actorName: string
  ): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/cases/${caseId}/close`, {
      method: 'POST',
      body: { actorName },
      mockHandler: () => mockRepository.executeVerifiedCaseClosure(caseId, actorName),
    })
  },
}
