import type {
  AssuranceCase,
  ComplianceException,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
  RecoveryClaim,
} from '@/types/assurance'
import type { Contract, PriceScheduleItem } from '@/types/contract'
import type {
  DashboardSummaryMetrics,
  ExceptionCategoryPoint,
  PlantCompliancePoint,
} from '@/types/dashboard'
import type { ApprovalWorkflowItem } from '@/types/governance'
import type { Supplier } from '@/types/supplier'
import type {
  CaseTimelineStage,
  ComplianceRule,
  DataSourceConnector,
  DocumentIngestionJob,
  GoodsReconciliationRow,
  InboxTaskItem,
  RuleExecutionRecord,
  ServiceReconciliationRow,
} from '@/types/extensions'
import type {
  CaseClosureGateItem,
  PartialGrnDelivery,
  RecoveryCalculationLine,
} from '@/types/completeness'
import type { AssuranceEngineRun } from '@/types/engine'

/**
 * Pure domain calculation module.
 * All commercial & compliance calculations are isolated here (or served directly
 * from the FastAPI backend in live mode) so UI components never hardcode business math.
 */

export function calculateVariancePct(contracted: number, actual: number): number {
  if (contracted === 0) return 0
  return Number((((actual - contracted) / contracted) * 100).toFixed(2))
}

export function calculatePriceScheduleVariance(item: PriceScheduleItem): {
  unitDeltaUsd: number
  variancePct: number
  exceedsTolerance: boolean
  estimatedImpactUsd: number
} {
  const unitDeltaUsd = Number((item.latestInvoicedUnitPriceUsd - item.contractedUnitPriceUsd).toFixed(2))
  const variancePct = calculateVariancePct(item.contractedUnitPriceUsd, item.latestInvoicedUnitPriceUsd)
  const exceedsTolerance = variancePct > item.maxAllowedVariancePct
  const estimatedImpactUsd = Math.max(0, Math.round(unitDeltaUsd * item.ytdReceivedQty))

  return {
    unitDeltaUsd,
    variancePct,
    exceedsTolerance,
    estimatedImpactUsd,
  }
}

export function calculateContractUtilizationPct(contract: Contract): number {
  if (contract.totalContractValueUsd <= 0) return 0
  return Number(
    Math.min(100, (contract.ytdInvoicedSpendUsd / contract.totalContractValueUsd) * 100).toFixed(1)
  )
}

export function calculateDaysUntilExpiration(expirationDate: string, referenceDate = '2026-12-09'): number {
  const exp = new Date(expirationDate).getTime()
  const ref = new Date(referenceDate).getTime()
  if (Number.isNaN(exp) || Number.isNaN(ref)) return 0
  return Math.ceil((exp - ref) / (1000 * 60 * 60 * 24))
}

export function computeDashboardSummary(params: {
  suppliers: Supplier[]
  contracts: Contract[]
  exceptions: ComplianceException[]
  approvals: ApprovalWorkflowItem[]
}): DashboardSummaryMetrics {
  const { suppliers, contracts, exceptions, approvals } = params

  const activeContracts = contracts.filter((c) => c.status !== 'Terminated' && c.status !== 'Draft')
  const monitoredContractValueUsd = activeContracts.reduce(
    (sum, c) => sum + c.totalContractValueUsd,
    0
  )

  const activeSuppliersCount = suppliers.filter((s) => s.status !== 'Suspended').length
  const activeContractsCount = activeContracts.length

  const overallComplianceRatePct =
    activeContracts.length > 0
      ? Number(
          (
            activeContracts.reduce((sum, c) => sum + c.complianceScorePct, 0) /
            activeContracts.length
          ).toFixed(1)
        )
      : 0

  const openExceptions = exceptions.filter(
    (e) => e.status !== 'Recovered' && e.status !== 'Dismissed'
  )
  const criticalExceptionsCount = openExceptions.filter((e) => e.severity === 'Critical').length

  const identifiedExposureUsd = openExceptions.reduce((sum, e) => sum + e.financialImpactUsd, 0)
  const recoveredYtdUsd = suppliers.reduce((sum, s) => sum + s.recoveredYtdUsd, 0)
  const totalAddressed = identifiedExposureUsd + recoveredYtdUsd
  const recoveryConversionRatePct =
    totalAddressed > 0 ? Number(((recoveredYtdUsd / totalAddressed) * 100).toFixed(1)) : 0

  const pendingApprovalsCount = approvals.filter((a) => a.status === 'Pending Approval').length
  const expiringContractsCount = contracts.filter((c) => c.status === 'Expiring Soon').length

  return {
    monitoredContractValueUsd,
    activeSuppliersCount,
    activeContractsCount,
    overallComplianceRatePct,
    openExceptionsCount: openExceptions.length,
    criticalExceptionsCount,
    identifiedExposureUsd,
    recoveredYtdUsd,
    recoveryConversionRatePct,
    pendingApprovalsCount,
    expiringContractsCount,
  }
}

export function computeExposureByCategory(
  exceptions: ComplianceException[]
): ExceptionCategoryPoint[] {
  const buckets = new Map<string, { count: number; exposureUsd: number }>()
  for (const exc of exceptions) {
    if (exc.status === 'Dismissed') continue
    const prev = buckets.get(exc.domain) ?? { count: 0, exposureUsd: 0 }
    buckets.set(exc.domain, {
      count: prev.count + 1,
      exposureUsd: prev.exposureUsd + exc.financialImpactUsd,
    })
  }
  return Array.from(buckets.entries())
    .map(([category, vals]) => ({
      category,
      count: vals.count,
      exposureUsd: vals.exposureUsd,
    }))
    .sort((a, b) => b.exposureUsd - a.exposureUsd)
}

export function computePlantCompliance(
  exceptions: ComplianceException[],
  goods: GoodsReceiptRecord[],
  workOrders: MaintenanceWorkOrder[]
): PlantCompliancePoint[] {
  const plants = Array.from(
    new Set([
      ...exceptions.map((e) => e.plant),
      ...goods.map((g) => g.plant),
      ...workOrders.map((w) => w.plant),
    ])
  )

  return plants.map((plant) => {
    const plantGoods = goods.filter((g) => g.plant === plant)
    const plantWo = workOrders.filter((w) => w.plant === plant)
    const plantExc = exceptions.filter(
      (e) => e.plant === plant && e.status !== 'Recovered' && e.status !== 'Dismissed'
    )

    const totalChecks = plantGoods.length + plantWo.length
    const cleanChecks =
      plantGoods.filter((g) => g.matchStatus === 'Matched').length +
      plantWo.filter((w) => w.status === 'Verified').length

    const compliancePct =
      totalChecks > 0 ? Number(((cleanChecks / totalChecks) * 100).toFixed(1)) : 100

    return {
      plant,
      compliancePct,
      openExceptions: plantExc.length,
      exposureUsd: plantExc.reduce((sum, e) => sum + e.financialImpactUsd, 0),
    }
  })
}

export function computeGoodsAssuranceSummary(records: GoodsReceiptRecord[]) {
  const totalInvoicedUsd = records.reduce((sum, r) => sum + r.invoiceTotalUsd, 0)
  const totalVarianceUsd = records.reduce((sum, r) => sum + Math.max(0, r.varianceUsd), 0)
  const matchedCount = records.filter((r) => r.matchStatus === 'Matched').length
  const exceptionCount = records.length - matchedCount
  const matchRatePct = records.length > 0 ? Number(((matchedCount / records.length) * 100).toFixed(1)) : 0

  return {
    totalRecords: records.length,
    totalInvoicedUsd,
    totalVarianceUsd,
    matchedCount,
    exceptionCount,
    matchRatePct,
  }
}

export function computeServicesAssuranceSummary(records: MaintenanceWorkOrder[]) {
  const totalBilledUsd = records.reduce((sum, r) => sum + r.billedTotalUsd, 0)
  const totalVarianceUsd = records.reduce((sum, r) => sum + Math.max(0, r.varianceUsd), 0)
  const slaBreaches = records.filter((r) => r.actualResponseHours > r.slaTargetHours).length
  const verifiedCount = records.filter((r) => r.status === 'Verified').length
  const slaCompliancePct =
    records.length > 0 ? Number((((records.length - slaBreaches) / records.length) * 100).toFixed(1)) : 0

  return {
    totalWorkOrders: records.length,
    totalBilledUsd,
    totalVarianceUsd,
    slaBreaches,
    verifiedCount,
    slaCompliancePct,
  }
}

export function computeRecoverySummary(claims: RecoveryClaim[], cases: AssuranceCase[]) {
  const totalClaimedUsd = claims.reduce((sum, c) => sum + c.claimAmountUsd, 0)
  const totalRecoveredUsd = claims.reduce((sum, c) => sum + c.recoveredAmountUsd, 0)
  const openCasesCount = cases.filter((c) => c.status !== 'Closed - Recovered').length
  const disputedCasesCount = cases.filter((c) => c.status === 'Supplier Disputed').length
  const realizationRatePct =
    totalClaimedUsd > 0 ? Number(((totalRecoveredUsd / totalClaimedUsd) * 100).toFixed(1)) : 0

  return {
    totalClaimedUsd,
    totalRecoveredUsd,
    openCasesCount,
    disputedCasesCount,
    realizationRatePct,
  }
}

export function computeSupplierDirectorySummary(suppliers: Supplier[]) {
  const totalSpendUsd = suppliers.reduce((sum, s) => sum + s.annualContractedSpendUsd, 0)
  const totalExposureUsd = suppliers.reduce((sum, s) => sum + s.identifiedExposureUsd, 0)
  const highRiskCount = suppliers.filter(
    (s) => s.riskLevel === 'High' || s.riskLevel === 'Critical'
  ).length
  const avgCompliancePct =
    suppliers.length > 0
      ? Number(
          (
            suppliers.reduce((sum, s) => sum + s.complianceScorePct, 0) / suppliers.length
          ).toFixed(1)
        )
      : 0

  return {
    count: suppliers.length,
    totalSpendUsd,
    totalExposureUsd,
    highRiskCount,
    avgCompliancePct,
  }
}

export function computeContractDirectorySummary(contracts: Contract[]) {
  const totalValueUsd = contracts.reduce((sum, c) => sum + c.totalContractValueUsd, 0)
  const totalYtdSpendUsd = contracts.reduce((sum, c) => sum + c.ytdInvoicedSpendUsd, 0)
  const totalExposureUsd = contracts.reduce((sum, c) => sum + c.identifiedExposureUsd, 0)
  const underAuditOrExpiringCount = contracts.filter(
    (c) => c.status === 'Under Audit' || c.status === 'Expiring Soon'
  ).length
  const avgCompliancePct =
    contracts.length > 0
      ? Number(
          (
            contracts.reduce((sum, c) => sum + c.complianceScorePct, 0) / contracts.length
          ).toFixed(1)
        )
      : 0

  return {
    count: contracts.length,
    totalValueUsd,
    totalYtdSpendUsd,
    totalExposureUsd,
    underAuditOrExpiringCount,
    avgCompliancePct,
  }
}

export function computeIngestionQueueSummary(jobs: DocumentIngestionJob[]) {
  const total = jobs.length
  const processingCount = jobs.filter((j) => j.status === 'Queued' || j.status === 'Extracting').length
  const needsVerificationCount = jobs.filter((j) => j.status === 'Needs Verification').length
  const failedCount = jobs.filter((j) => j.status === 'Failed').length
  const verifiedCount = jobs.filter((j) => j.status === 'Verified').length
  const avgProgressPct =
    total > 0
      ? Number((jobs.reduce((sum, j) => sum + j.extractionProgressPct, 0) / total).toFixed(0))
      : 0

  return {
    total,
    processingCount,
    needsVerificationCount,
    failedCount,
    verifiedCount,
    avgProgressPct,
  }
}

export function computeReconciliationSummary(
  rows: Array<Pick<GoodsReconciliationRow | ServiceReconciliationRow, 'overallState' | 'financialDeltaUsd'>>
) {
  const total = rows.length
  const matched = rows.filter((r) => r.overallState === 'Matched').length
  const mismatched = rows.filter((r) => r.overallState === 'Mismatched').length
  const missingEvidence = rows.filter((r) => r.overallState === 'Missing Evidence').length
  const pendingEvidence = rows.filter((r) => r.overallState === 'Pending Evidence').length
  const totalDeltaUsd = rows.reduce((sum, r) => sum + Math.max(0, r.financialDeltaUsd), 0)

  return {
    total,
    matched,
    mismatched,
    missingEvidence,
    pendingEvidence,
    totalDeltaUsd,
  }
}

export function computeCaseTimelineProgress(stages: CaseTimelineStage[]) {
  const total = stages.length
  const completed = stages.filter((s) => s.status === 'Completed').length
  const blocked = stages.filter((s) => s.status === 'Blocked').length
  const current = stages.find((s) => s.status === 'In Progress' || s.status === 'Blocked')
  const completionPct = total > 0 ? Math.round((completed / total) * 100) : 0

  return {
    total,
    completed,
    blocked,
    completionPct,
    currentStageName: current?.stage ?? (completed === total && total > 0 ? 'Verified Closure' : 'Exception Detection'),
  }
}

export function computeComplianceRulesSummary(
  rules: ComplianceRule[],
  executions: RuleExecutionRecord[]
) {
  const totalRules = rules.length
  const activeRules = rules.filter((r) => r.enabled).length
  const totalEvaluated = executions.reduce((sum, e) => sum + e.recordsEvaluated, 0)
  const totalExceptions = executions.reduce((sum, e) => sum + e.exceptionsTriggered, 0)
  const totalFlaggedUsd = executions.reduce((sum, e) => sum + e.exposureFlaggedUsd, 0)

  return {
    totalRules,
    activeRules,
    totalEvaluated,
    totalExceptions,
    totalFlaggedUsd,
  }
}

export function computeTasksInboxSummary(
  approvals: ApprovalWorkflowItem[],
  tasks: InboxTaskItem[]
) {
  const pendingApprovals = approvals.filter(
    (a) => a.status === 'Pending Approval' || a.status === 'Escalated'
  ).length
  const assignedInvestigations = tasks.filter(
    (t) => t.category === 'Assigned Investigation' && t.status !== 'Completed'
  ).length
  const supplierClarifications = tasks.filter(
    (t) => t.category === 'Supplier Clarification' && t.status !== 'Completed'
  ).length
  const escalatedCases = tasks.filter(
    (t) => t.category === 'Escalated Case' && t.status !== 'Completed'
  ).length

  return {
    pendingApprovals,
    assignedInvestigations,
    supplierClarifications,
    escalatedCases,
  }
}

export function computeIntegrationsSummary(connectors: DataSourceConnector[]) {
  const total = connectors.length
  const healthy = connectors.filter((c) => c.connectionStatus === 'Simulated — Healthy').length
  const degraded = connectors.filter((c) => c.connectionStatus === 'Simulated — Degraded').length
  const failed = connectors.filter((c) => c.connectionStatus === 'Simulated — Sync Failed').length
  const totalRecordsLastRun = connectors.reduce((sum, c) => sum + c.recordsSyncedLastRun, 0)

  return {
    total,
    healthy,
    degraded,
    failed,
    totalRecordsLastRun,
  }
}

export function computePartialDeliverySummary(
  orderedQty: number,
  deliveries: PartialGrnDelivery[]
) {
  const totalReceivedQty = deliveries.reduce((sum, d) => sum + d.receivedQty, 0)
  const totalAcceptedQty = deliveries.reduce((sum, d) => sum + d.acceptedQty, 0)
  const totalRejectedQty = deliveries.reduce((sum, d) => sum + d.rejectedQty, 0)
  const totalInvoicedQty = deliveries.reduce((sum, d) => sum + d.invoicedQty, 0)
  const openBackorderQty = Math.max(0, orderedQty - totalReceivedQty)
  const overbilledQty = Math.max(0, totalInvoicedQty - totalAcceptedQty)
  const fulfillmentPct =
    orderedQty > 0 ? Number(((totalAcceptedQty / orderedQty) * 100).toFixed(1)) : 0

  return {
    grnCount: deliveries.length,
    orderedQty,
    totalReceivedQty,
    totalAcceptedQty,
    totalRejectedQty,
    totalInvoicedQty,
    openBackorderQty,
    overbilledQty,
    fulfillmentPct,
  }
}

export function computeRecoveryCalculationBreakdown(lines: RecoveryCalculationLine[]) {
  const enriched = lines.map((line) => {
    const allowedUnitRate = line.contractedUnitAmountUsd * (1 + line.allowedVariancePct / 100)
    const unitVarianceUsd = Math.max(0, Number((line.billedUnitAmountUsd - allowedUnitRate).toFixed(4)))
    const baseRecoveryUsd = Math.round(unitVarianceUsd * line.qualifyingUnits)
    const lineTotalUsd = Math.round(baseRecoveryUsd + line.adjustmentUsd)
    return {
      ...line,
      allowedUnitRateUsd: Number(allowedUnitRate.toFixed(2)),
      unitVarianceUsd: Number(unitVarianceUsd.toFixed(2)),
      baseRecoveryUsd,
      lineTotalUsd,
    }
  })

  const grossCalculatedUsd = enriched.reduce((sum, l) => sum + l.baseRecoveryUsd, 0)
  const totalAdjustmentsUsd = enriched.reduce((sum, l) => sum + l.adjustmentUsd, 0)
  const netRecoverableUsd = enriched.reduce((sum, l) => sum + l.lineTotalUsd, 0)

  return {
    lines: enriched,
    grossCalculatedUsd,
    totalAdjustmentsUsd,
    netRecoverableUsd,
  }
}

export function computeClosureReadiness(gates: CaseClosureGateItem[]) {
  const total = gates.length
  const satisfied = gates.filter((g) => g.satisfied).length
  const readyForVerifiedClosure = total > 0 && satisfied === total
  const readinessPct = total > 0 ? Math.round((satisfied / total) * 100) : 0
  return {
    total,
    satisfied,
    readyForVerifiedClosure,
    readinessPct,
  }
}

export function computeExceptionTriageSummary(exceptions: ComplianceException[]) {
  const open = exceptions.filter((e) => e.status === 'Open').length
  const investigating = exceptions.filter((e) => e.status === 'Under Investigation').length
  const criticalOpen = exceptions.filter(
    (e) => e.severity === 'Critical' && e.status !== 'Recovered' && e.status !== 'Dismissed'
  ).length
  const unlinkedExposureUsd = exceptions
    .filter((e) => !e.linkedCaseId && e.status !== 'Recovered' && e.status !== 'Dismissed')
    .reduce((sum, e) => sum + e.financialImpactUsd, 0)

  return {
    total: exceptions.length,
    open,
    investigating,
    criticalOpen,
    unlinkedExposureUsd,
  }
}

export function computeAssuranceRunsSummary(runs: AssuranceEngineRun[]) {
  const total = runs.length
  const passCount = runs.filter((r) => r.outcome === 'PASS').length
  const incompleteCount = runs.filter((r) => r.outcome === 'INCOMPLETE_PENDING').length
  const exceptionCount = runs.filter((r) => r.outcome === 'POTENTIAL_EXCEPTION').length
  const continuousCount = runs.filter((r) => r.entryPoint === 'Continuous Monitoring').length
  const onDemandCount = runs.filter((r) => r.entryPoint === 'On-Demand Investigation').length

  return {
    total,
    passCount,
    incompleteCount,
    exceptionCount,
    continuousCount,
    onDemandCount,
  }
}
