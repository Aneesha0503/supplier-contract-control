import {
  computeComplianceRulesSummary,
  computeIntegrationsSummary,
} from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type {
  ComplianceRule,
  DataSourceConnector,
  IntegrationExecutionLog,
  RuleExecutionRecord,
  UpdateComplianceRulePayload,
} from '@/types/extensions'

export interface ComplianceRulesDto {
  rules: ComplianceRule[]
  executions: RuleExecutionRecord[]
  summary: ReturnType<typeof computeComplianceRulesSummary>
}

export interface IntegrationsOverviewDto {
  connectors: DataSourceConnector[]
  logs: IntegrationExecutionLog[]
  summary: ReturnType<typeof computeIntegrationsSummary>
}

export const rulesAndIntegrationsService = {
  async getRulesAndHistory(signal?: AbortSignal): Promise<ApiResponse<ComplianceRulesDto>> {
    return apiRequest<ComplianceRulesDto>('/compliance/rules', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const rules = mockRepository.getComplianceRules()
        const executions = mockRepository.getRuleExecutions()
        return {
          rules,
          executions,
          summary: computeComplianceRulesSummary(rules, executions),
        }
      },
    })
  },

  async updateRule(
    payload: UpdateComplianceRulePayload
  ): Promise<ApiResponse<ComplianceRule>> {
    return apiRequest<ComplianceRule>(`/compliance/rules/${payload.id}`, {
      method: 'PATCH',
      body: payload,
      mockHandler: () => mockRepository.updateComplianceRule(payload),
    })
  },

  async getIntegrationsOverview(
    signal?: AbortSignal
  ): Promise<ApiResponse<IntegrationsOverviewDto>> {
    return apiRequest<IntegrationsOverviewDto>('/integrations/connectors', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const connectors = mockRepository.getDataSourceConnectors()
        const logs = mockRepository.getIntegrationLogs()
        return {
          connectors,
          logs,
          summary: computeIntegrationsSummary(connectors),
        }
      },
    })
  },

  /**
   * Explicitly invokes the live FastAPI connector sync endpoint.
   * Never fakes a live external ERP/WMS/QMS sync when FastAPI is unavailable.
   */
  async triggerLiveConnectorSync(
    connectorCode: string
  ): Promise<ApiResponse<{ runId: string }>> {
    return apiRequest<{ runId: string }>(`/integrations/connectors/${connectorCode}/sync`, {
      method: 'POST',
    })
  },
}
