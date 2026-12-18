import {
  computeComplianceRulesSummary,
  computeIntegrationsSummary,
} from '@/domain/assuranceMetrics'
import { apiRequest } from './apiClient'
import { integrationsApi } from './integrationsApi'
import type { ApiResponse } from '@/types/api'
import type { SyncFixtureResponse } from '@/types/integrations'
import type {
  ComplianceRule,
  ConnectorStatus,
  DataSourceConnector,
  IntegrationDomain,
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

interface BackendRuleDef {
  ruleId: string
  ruleName: string
  ruleFamily: string
  description: string
  defaultSeverity: string
  ruleVersion: string
}

function mapRuleCategory(family: string): ComplianceRule['category'] {
  const upper = family.toUpperCase()
  if (upper === 'PRICE') return 'Price Variance'
  if (upper === 'QUANTITY') return 'Quantity Tolerance'
  if (upper === 'INVOICE' || upper === 'PAYMENT') return 'Recovery Calculation'
  return 'Quality Acceptance'
}

function mapIntegrationDomain(domain: string): IntegrationDomain {
  const upper = domain.toUpperCase()
  if (upper === 'ERP') return 'ERP'
  if (upper === 'QMS') return 'Quality / QMS'
  if (upper === 'WMS') return 'Inventory / WMS'
  if (upper === 'CMMS') return 'Maintenance / CMMS'
  return 'Procurement'
}

function mapConnectorStatus(status: string): ConnectorStatus {
  if (status === 'CONNECTED') return 'Simulated — Healthy'
  if (status === 'DEGRADED' || status === 'CREDENTIAL_EXPIRED') return 'Simulated — Degraded'
  return 'Simulated — Sync Failed'
}

export const rulesAndIntegrationsService = {
  async getRulesAndHistory(signal?: AbortSignal): Promise<ApiResponse<ComplianceRulesDto>> {
    const res = await apiRequest<BackendRuleDef[]>('/assurance/rules', {
      method: 'GET',
      signal,
    })
    const rules: ComplianceRule[] = res.data.map((r) => ({
      id: r.ruleId,
      ruleCode: r.ruleId,
      name: r.ruleName,
      category: mapRuleCategory(r.ruleFamily),
      scope: 'Organization-Wide',
      conditionExpression: r.description,
      thresholdValue: r.ruleVersion,
      recoveryFormula: `${r.ruleFamily} deterministic evaluation`,
      severityOnBreach:
        r.defaultSeverity === 'CRITICAL'
          ? 'Critical'
          : r.defaultSeverity === 'HIGH'
            ? 'High'
            : r.defaultSeverity === 'LOW'
              ? 'Low'
              : 'Medium',
      enabled: true,
      lastUpdatedAt: '',
      updatedBy: 'Deterministic Engine',
    }))
    const executions: RuleExecutionRecord[] = []
    return {
      data: {
        rules,
        executions,
        summary: computeComplianceRulesSummary(rules, executions),
      },
      meta: res.meta,
    }
  },

  async updateRule(
    payload: UpdateComplianceRulePayload
  ): Promise<ApiResponse<ComplianceRule>> {
    return apiRequest<ComplianceRule>(`/compliance/rules/${payload.id}`, {
      method: 'PATCH',
      body: payload,
    })
  },

  async getIntegrationsOverview(
    signal?: AbortSignal
  ): Promise<ApiResponse<IntegrationsOverviewDto>> {
    const [sourcesRes, batchesRes] = await Promise.all([
      integrationsApi.listSources({ signal }),
      integrationsApi.listBatches({}, { signal }),
    ])
    const sourceById = new Map(sourcesRes.data.map((s) => [s.id, s]))
    const latestBatchBySource = new Map<string, (typeof batchesRes.data)[number]>()
    for (const b of batchesRes.data) {
      if (!latestBatchBySource.has(b.sourceSystemId)) {
        latestBatchBySource.set(b.sourceSystemId, b)
      }
    }
    const connectors: DataSourceConnector[] = sourcesRes.data.map((s) => {
      const latest = latestBatchBySource.get(s.id)
      return {
        id: s.id,
        connectorCode: s.systemCode,
        systemName: s.name,
        vendorPlatform: s.vendorType,
        domain: mapIntegrationDomain(s.domainType),
        isSimulated: s.isSimulated,
        connectionStatus: mapConnectorStatus(s.connectionStatus),
        lastSyncAt: s.lastSyncAt ?? latest?.completedAt ?? 'Never',
        syncCadence: s.syncSchedule ?? 'On Demand',
        recordsSyncedLastRun: latest?.recordsApplied ?? 0,
        endpointContract: `${s.integrationMode} /api/v1/integrations/sources/${s.id}`,
        dataEntities: [s.domainType],
        lastError: s.lastErrorCode ?? undefined,
      }
    })
    const logs: IntegrationExecutionLog[] = batchesRes.data.map((b) => {
      const src = sourceById.get(b.sourceSystemId)
      return {
        id: b.id,
        runId: b.batchCode,
        connectorCode: src?.systemCode ?? b.sourceSystemId,
        systemName: src?.name ?? b.sourceSystemId,
        domain: mapIntegrationDomain(src?.domainType ?? 'ERP'),
        startedAt: b.startedAt,
        durationSec:
          b.completedAt && b.startedAt
            ? Math.max(
                0,
                Math.round(
                  (new Date(b.completedAt).getTime() - new Date(b.startedAt).getTime()) / 1000
                )
              )
            : 0,
        recordsProcessed: b.recordsApplied,
        recordsRejected: b.recordsQuarantined + b.recordsFailed,
        status:
          b.status === 'SUCCEEDED'
            ? 'Completed'
            : b.status === 'PARTIAL_SUCCESS'
              ? 'Partial Warning'
              : 'Failed',
        summary: `${b.batchCode} (${b.ingestionMode} · ${b.entityScope}): applied=${b.recordsApplied}, quarantined=${b.recordsQuarantined}, failed=${b.recordsFailed}`,
      }
    })
    return {
      data: {
        connectors,
        logs,
        summary: computeIntegrationsSummary(connectors),
      },
      meta: sourcesRes.meta,
    }
  },

  async triggerLiveConnectorSync(
    sourceId: string,
    scenario = 'full_happy_path'
  ): Promise<ApiResponse<SyncFixtureResponse>> {
    return integrationsApi.syncFixtures(sourceId, {
      scenario,
      processImmediately: true,
    })
  },
}
