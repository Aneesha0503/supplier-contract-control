import { computeAssuranceRunsSummary } from '@/domain/assuranceMetrics'
import { apiRequest } from './apiClient'
import { goodsAssuranceApi } from './goodsAssuranceApi'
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

const DECIMAL_PATTERN = /^(-?)(\d+)(?:\.(\d+))?$/

/**
 * Formats an `AssuranceEngineRun`'s exposure using strictly string-based decimal formatting
 * (zero floating-point parsing). Returns `—` when exposure is unavailable.
 */
export function formatRunExposure(
  run: Pick<AssuranceEngineRun, 'calculatedExposure' | 'calculatedExposureUsd' | 'currency'>
): { text: string; isPositive: boolean } {
  const raw =
    typeof run.calculatedExposure === 'string' && run.calculatedExposure.trim() !== ''
      ? run.calculatedExposure.trim()
      : typeof run.calculatedExposureUsd === 'number'
        ? String(run.calculatedExposureUsd)
        : null

  if (raw === null) {
    return { text: '—', isPositive: false }
  }

  const currency = run.currency ?? 'USD'
  const match = DECIMAL_PATTERN.exec(raw)
  if (!match) {
    return { text: `${raw} ${currency}`, isPositive: false }
  }
  const [, sign, intPart, fracPart] = match
  const grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  const formatted = fracPart !== undefined ? `${sign}${grouped}.${fracPart}` : `${sign}${grouped}`
  const isPositive = sign !== '-' && /[1-9]/.test(raw)
  return { text: `${formatted} ${currency}`, isPositive }
}

export const assuranceEngineService = {
  async listRuns(signal?: AbortSignal): Promise<
    ApiResponse<{
      runs: AssuranceEngineRun[]
      summary: ReturnType<typeof computeAssuranceRunsSummary>
    }>
  > {
    const evalsRes = await goodsAssuranceApi.listEvaluations({ limit: 50 }, { signal })
    const runs: AssuranceEngineRun[] = evalsRes.data.map((ev) => ({
      id: ev.evaluationId,
      runCode: ev.runCode,
      entryPoint: 'On-Demand Investigation',
      businessModule: 'Goods Assurance',
      supplierId: ev.supplierId,
      supplierName: ev.supplierId.slice(0, 8),
      contractId: ev.contractId ?? '',
      contractNumber: ev.contractId ? ev.contractId.slice(0, 8) : '—',
      periodStart: ev.executedAt,
      periodEnd: ev.executedAt,
      initiatedBy: ev.initiatedBy,
      executedAt: ev.executedAt,
      transactionsEvaluated: 1,
      uploadedDocsCount: 0,
      rulesExecuted: [ev.ruleVersion],
      outcome:
        ev.overallOutcome === 'COMPLIANT'
          ? 'PASS'
          : ev.overallOutcome === 'POTENTIAL_DISCREPANCY'
            ? 'POTENTIAL_EXCEPTION'
            : 'INCOMPLETE_PENDING',
      // Preserve authoritative backend DecimalString verbatim; never fabricate 0 when missing.
      calculatedExposure:
        typeof ev.calculatedExposure === 'string' && ev.calculatedExposure.trim() !== ''
          ? ev.calculatedExposure.trim()
          : null,
      currency: ev.currency ?? null,
      calculatedExposureUsd: null,
      summary: ev.summary,
      missingEvidenceNotes: [],
      dedupeKey: ev.evidenceFingerprint,
    }))
    return {
      data: {
        runs,
        summary: computeAssuranceRunsSummary(runs),
      },
      meta: evalsRes.meta,
    }
  },

  async executeOnDemandInvestigation(
    payload: ExecuteOnDemandInvestigationPayload
  ): Promise<ApiResponse<AssuranceEngineRun>> {
    return apiRequest<AssuranceEngineRun>('/assurance/investigations/run', {
      method: 'POST',
      body: payload,
    })
  },

  async openCaseFromRun(runId: string, actorName: string): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/runs/${runId}/open-case`, {
      method: 'POST',
      body: { actorName },
    })
  },

  async listExternalMappings(
    supplierId?: string,
    signal?: AbortSignal
  ): Promise<ApiResponse<ExternalEntityMapping[]>> {
    const res = await apiRequest<ExternalEntityMapping[]>('/integrations/mappings', {
      method: 'GET',
      query: { supplier_id: supplierId },
      signal,
    })
    const rows = Array.isArray(res.data) ? res.data : []
    return {
      ...res,
      data: supplierId ? rows.filter((m) => m.supplierId === supplierId) : rows,
    }
  },

  async createExternalMapping(
    payload: CreateExternalMappingPayload
  ): Promise<ApiResponse<ExternalEntityMapping>> {
    return apiRequest<ExternalEntityMapping>('/integrations/mappings', {
      method: 'POST',
      body: payload,
    })
  },

  async toggleExternalMapping(
    mappingId: string,
    monitoringEnabled: boolean
  ): Promise<ApiResponse<ExternalEntityMapping>> {
    return apiRequest<ExternalEntityMapping>(`/integrations/mappings/${mappingId}`, {
      method: 'PATCH',
      body: { monitoringEnabled },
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
      }
    )
  },

  async getAiInvestigation(
    caseId: string,
    signal?: AbortSignal
  ): Promise<ApiResponse<AiInvestigationReport | null>> {
    return apiRequest<AiInvestigationReport | null>(`/assurance/cases/${caseId}/ai-investigation`, {
      method: 'GET',
      signal,
    })
  },

  async runAiInvestigation(
    caseId: string,
    actorName: string
  ): Promise<ApiResponse<AiInvestigationReport>> {
    return apiRequest<AiInvestigationReport>(`/assurance/cases/${caseId}/ai-investigate`, {
      method: 'POST',
      body: { actorName },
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
    })
  },

  async executeVerifiedClosure(
    caseId: string,
    actorName: string
  ): Promise<ApiResponse<AssuranceCase>> {
    return apiRequest<AssuranceCase>(`/assurance/cases/${caseId}/transition`, {
      method: 'POST',
      body: {
        targetState: 'CLOSED',
        reason: `Verified closure executed by ${actorName || 'authorized reviewer'}.`,
      },
    })
  },
}
