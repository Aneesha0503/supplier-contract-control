import type { ComplianceException } from './assurance'

export interface MonthlyExposurePoint {
  month: string
  identifiedExposureUsd: number
  recoveredUsd: number
  inDisputeUsd: number
}

export interface ExceptionCategoryPoint {
  category: string
  count: number
  exposureUsd: number
}

export interface PlantCompliancePoint {
  plant: string
  compliancePct: number
  openExceptions: number
  exposureUsd: number
}

export interface DashboardSummaryMetrics {
  monitoredContractValueUsd: number
  activeSuppliersCount: number
  activeContractsCount: number
  overallComplianceRatePct: number
  openExceptionsCount: number
  criticalExceptionsCount: number
  identifiedExposureUsd: number
  recoveredYtdUsd: number
  recoveryConversionRatePct: number
  pendingApprovalsCount: number
  expiringContractsCount: number
}

export interface DashboardOverviewDto {
  metrics: DashboardSummaryMetrics
  monthlyTrend: MonthlyExposurePoint[]
  exposureByCategory: ExceptionCategoryPoint[]
  plantCompliance: PlantCompliancePoint[]
  recentExceptions: ComplianceException[]
}
