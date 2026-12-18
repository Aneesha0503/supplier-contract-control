import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Briefcase,
  CheckCircle2,
  DollarSign,
  FileWarning,
  Network,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Legend,
} from 'recharts'
import { PageHeader } from '@/components/layout/PageHeader'
import { usePlantScope } from '@/components/layout/AppShell'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { DataTable } from '@/components/shared/DataTable'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { useAsyncData } from '@/hooks/useAsyncData'
import { dashboardService } from '@/services/dashboardService'
import { supplierService } from '@/services/supplierService'
import { contractService } from '@/services/contractService'
import { assuranceService } from '@/services/assuranceService'
import { governanceService } from '@/services/governanceService'
import { apiRequest } from '@/services/apiClient'
import { formatCurrency, formatDate, formatPercent } from '@/domain/formatters'
import type { AssuranceCase, ComplianceException } from '@/types/assurance'
import type { Supplier } from '@/types/supplier'

interface IntegrationsHealthDto {
  sourceCount: number
  eventStatusCounts: Record<string, number>
  openQuarantineCount: number
  sources: Array<{
    id: string
    systemCode: string
    name: string
    connectionStatus: string
  }>
}

interface LiveIngestionEventRow {
  id: string
  externalEventId: string
  sourceEntityType: string
  externalRecordId: string
  eventType: string
  processingStatus: string
  receivedAt: string
}

interface LiveEvaluationRow {
  evaluationId: string
  runCode: string
  overallOutcome: string
  recommendedPayable: string
  recommendedHold: string
}

export function DashboardPage() {
  const navigate = useNavigate()
  const { selectedPlant, openOnDemandInvestigation } = usePlantScope()
  const [selectedException, setSelectedException] = React.useState<ComplianceException | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [overviewRes, suppliersRes, contractsRes, casesRes, approvalsRes, healthRes, eventsRes, evalsRes] =
        await Promise.all([
          dashboardService.getOverview(selectedPlant, signal),
          supplierService.list({}, signal),
          contractService.list({}, signal),
          assuranceService.listCases(signal),
          governanceService.listApprovals(signal),
          apiRequest<IntegrationsHealthDto>('/integrations/health', { method: 'GET', signal }),
          apiRequest<LiveIngestionEventRow[]>('/integrations/events', {
            method: 'GET',
            query: { limit: 6 },
            signal,
          }),
          apiRequest<LiveEvaluationRow[]>('/assurance/evaluations', {
            method: 'GET',
            query: { limit: 50 },
            signal,
          }),
        ])

      const suppliers: Supplier[] = suppliersRes.data
      const contracts = contractsRes.data
      const cases: AssuranceCase[] = casesRes.data
      const approvals = approvalsRes.data
      const totalObligations = contracts.reduce((acc, c) => acc + c.obligations.length, 0)
      const openCases = cases.filter((c) => c.status !== 'Closed - Recovered')
      const criticalCases = openCases.filter(
        (c) => c.severity === 'Critical' || c.severity === 'High'
      )
      const pendingRecoveryUsd = approvals
        .filter((a) => a.status === 'Pending Approval')
        .reduce((acc, a) => acc + a.amountUsd, 0)
      const highRiskSuppliers = [...suppliers]
        .sort((a, b) => b.identifiedExposureUsd - a.identifiedExposureUsd)
        .slice(0, 5)

      return {
        overview: overviewRes.data,
        totalObligations,
        evaluationsCount: evalsRes.data.length,
        openCasesCount: openCases.length,
        investigationsInProgress: openCases.filter(
          (c) =>
            c.status === 'Internal Review' ||
            c.status === 'Issued to Supplier' ||
            c.status === 'Supplier Disputed'
        ).length,
        pendingRecoveryUsd,
        criticalCases,
        highRiskSuppliers,
        integrationHealth: healthRes.data,
        recentEvents: eventsRes.data,
      }
    },
    [selectedPlant]
  )

  const exceptionColumns = React.useMemo<ColumnDef<ComplianceException, unknown>[]>(
    () => [
      {
        accessorKey: 'exceptionCode',
        header: 'Exception ID',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-medium text-slate-900 whitespace-nowrap">
            {row.original.exceptionCode}
          </span>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Discrepancy & Clause',
        cell: ({ row }) => (
          <div className="min-w-[240px]">
            <div className="font-medium text-slate-900 line-clamp-1">{row.original.title}</div>
            <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
              <span className="font-mono text-[11px]">{row.original.contractNumber}</span>
              <span>•</span>
              <span>{row.original.clauseRef}</span>
              <span>•</span>
              <span>{row.original.domain}</span>
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier',
        cell: ({ row }) => (
          <Link
            to={`/suppliers/${row.original.supplierId}`}
            onClick={(e) => e.stopPropagation()}
            className="font-medium text-blue-700 hover:underline"
          >
            {row.original.supplierName}
          </Link>
        ),
      },
      {
        accessorKey: 'severity',
        header: 'Severity',
        cell: ({ row }) => <StatusBadge status={row.original.severity} />,
      },
      {
        accessorKey: 'financialImpactUsd',
        header: 'Exposure',
        cell: ({ row }) => (
          <span className="font-semibold text-slate-900 tabular-nums">
            {formatCurrency(row.original.financialImpactUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'detectedDate',
        header: 'Detected',
        cell: ({ row }) => (
          <span className="text-xs text-slate-500 tabular-nums whitespace-nowrap">
            {formatDate(row.original.detectedDate)}
          </span>
        ),
      },
    ],
    []
  )

  const overview = data?.overview
  const failedEventsCount =
    (data?.integrationHealth.eventStatusCounts?.FAILED ?? 0) +
    (data?.integrationHealth.eventStatusCounts?.QUARANTINED ?? 0)
  const totalEventsCount = Object.values(data?.integrationHealth.eventStatusCounts ?? {}).reduce(
    (acc, n) => acc + n,
    0
  )

  return (
    <div>
      <PageHeader
        title="Executive Dashboard"
        description={
          selectedPlant === 'ALL'
            ? 'Live PostgreSQL supplier obligation compliance, operational evidence assurance, financial exposure, and recovery posture.'
            : `Scoped to manufacturing site: ${selectedPlant}`
        }
        actions={
          <>
            <Button variant="outline" size="sm" onClick={refetch}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/ai-assistant')}>
              <Sparkles className="h-3.5 w-3.5 text-blue-700" />
              Conversational AI
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate('/evidence-correlation')}
            >
              <Network className="h-3.5 w-3.5" />
              Evidence Correlation
            </Button>
            <Button size="sm" onClick={() => openOnDemandInvestigation()}>
              <Play className="h-3.5 w-3.5" />
              On-Demand Check
            </Button>
          </>
        }
      />

      {isLoading ? (
        <LoadingState variant="dashboard" />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : data && overview ? (
        <div className="space-y-6">
          {/* KPI Strip */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard
              label="Monitored Contract Value"
              value={formatCurrency(overview.metrics.monitoredContractValueUsd, true)}
              subtitle={`${overview.metrics.activeContractsCount} active contracts across ${overview.metrics.activeSuppliersCount} suppliers`}
              tone="blue"
              icon={<ShieldCheck className="h-4.5 w-4.5" />}
              onClick={() => navigate('/contracts')}
            />
            <KpiCard
              label="Open Financial Exposure"
              value={formatCurrency(overview.metrics.identifiedExposureUsd)}
              subtitle={`${overview.metrics.openExceptionsCount} open cases (${overview.metrics.criticalExceptionsCount} critical)`}
              tone="red"
              icon={<AlertTriangle className="h-4.5 w-4.5" />}
              onClick={() => navigate('/obligations-recovery')}
            />
            <KpiCard
              label="Commercial Recovery YTD"
              value={formatCurrency(overview.metrics.recoveredYtdUsd)}
              subtitle={`${formatPercent(overview.metrics.recoveryConversionRatePct)} recovery realization rate`}
              tone="emerald"
              icon={<DollarSign className="h-4.5 w-4.5" />}
              onClick={() => navigate('/assurance-cases')}
            />
            <KpiCard
              label="Portfolio Compliance Score"
              value={formatPercent(overview.metrics.overallComplianceRatePct)}
              subtitle={`${overview.metrics.pendingApprovalsCount} pending approvals • ${overview.metrics.expiringContractsCount} expiring soon`}
              tone={overview.metrics.overallComplianceRatePct >= 90 ? 'emerald' : 'amber'}
              icon={<CheckCircle2 className="h-4.5 w-4.5" />}
              onClick={() => navigate('/workflows')}
            />
          </div>

          {/* Secondary Compact Operational Metric Strip (Live PostgreSQL Counts) */}
          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 sm:grid-cols-3 lg:grid-cols-6">
            {[
              {
                label: 'Obligations Monitored',
                value: String(data.totalObligations),
                to: '/obligations-recovery?tab=obligations',
              },
              {
                label: 'Assurance Evaluations',
                value: String(data.evaluationsCount),
                to: '/evidence-correlation',
              },
              {
                label: 'Open Assurance Cases',
                value: String(data.openCasesCount),
                to: '/assurance-cases',
              },
              {
                label: 'Investigations Active',
                value: String(data.investigationsInProgress),
                to: '/assurance-cases',
              },
              {
                label: 'Recovery Pending Approval',
                value: formatCurrency(data.pendingRecoveryUsd, true),
                to: '/workflows',
              },
              {
                label: 'Quarantined Records',
                value: String(data.integrationHealth.openQuarantineCount),
                to: '/settings?tab=mapping',
              },
            ].map((metric) => (
              <button
                key={metric.label}
                type="button"
                onClick={() => navigate(metric.to)}
                className="bg-white px-4 py-3 text-left hover:bg-slate-50 transition-colors cursor-pointer"
              >
                <div className="text-[11px] font-medium text-slate-500 truncate">{metric.label}</div>
                <div className="mt-0.5 text-base font-semibold text-slate-900 tabular-nums">
                  {metric.value}
                </div>
              </button>
            ))}
          </div>

          {/* Live Platform Health Strip */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <button
              type="button"
              onClick={() => navigate('/settings?tab=integrations')}
              className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 text-left hover:border-slate-300 hover:bg-slate-50/70 cursor-pointer"
            >
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Integration Sources
                </div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900">
                  {data.integrationHealth.sourceCount} Registered
                </div>
              </div>
              <StatusBadge
                status={data.integrationHealth.sourceCount > 0 ? 'Connected' : 'Not Connected'}
                showDot={false}
              />
            </button>

            <button
              type="button"
              onClick={() => navigate('/event-monitoring')}
              className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 text-left hover:border-slate-300 hover:bg-slate-50/70 cursor-pointer"
            >
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Ingestion Events
                </div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900">
                  {totalEventsCount} Total • {failedEventsCount} Attention
                </div>
              </div>
              <StatusBadge
                status={failedEventsCount > 0 ? 'Needs Verification' : 'Healthy'}
                showDot={false}
              />
            </button>

            <button
              type="button"
              onClick={() => navigate('/settings?tab=mapping')}
              className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 text-left hover:border-slate-300 hover:bg-slate-50/70 cursor-pointer"
            >
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Data Quality Quarantine
                </div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900">
                  {data.integrationHealth.openQuarantineCount} Open Holds
                </div>
              </div>
              <StatusBadge
                status={data.integrationHealth.openQuarantineCount > 0 ? 'Quarantined' : 'Clean'}
                showDot={false}
              />
            </button>

            <button
              type="button"
              onClick={() => navigate('/workflows')}
              className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-4 py-3 text-left hover:border-slate-300 hover:bg-slate-50/70 cursor-pointer"
            >
              <div>
                <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Approvals &amp; Critical Cases
                </div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900">
                  {overview.metrics.pendingApprovalsCount} Pending • {data.criticalCases.length} High/Critical
                </div>
              </div>
              <StatusBadge
                status={overview.metrics.pendingApprovalsCount > 0 ? 'Pending Approval' : 'Clear'}
                showDot={false}
              />
            </button>
          </div>

          {/* Analytics Row */}
          <div className="grid gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-7">
              <CardHeader className="pb-3">
                <CardTitle>Exposure Identified vs. Commercial Recovery</CardTitle>
                <CardDescription>
                  Live PostgreSQL open case exposure against settled recoveries (USD)
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="h-[290px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={overview.monthlyTrend} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                      <XAxis
                        dataKey="month"
                        tick={{ fontSize: 12, fill: '#64748b' }}
                        axisLine={{ stroke: '#cbd5e1' }}
                        tickLine={false}
                      />
                      <YAxis
                        tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
                        tick={{ fontSize: 12, fill: '#64748b' }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <Tooltip
                        formatter={(value: number) => formatCurrency(value)}
                        contentStyle={{
                          borderRadius: '8px',
                          borderColor: '#e2e8f0',
                          fontSize: '12px',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
                      <Bar
                        dataKey="identifiedExposureUsd"
                        name="Identified Exposure"
                        fill="#1d4ed8"
                        radius={[3, 3, 0, 0]}
                        maxBarSize={26}
                      />
                      <Bar
                        dataKey="recoveredUsd"
                        name="Recovered"
                        fill="#059669"
                        radius={[3, 3, 0, 0]}
                        maxBarSize={26}
                      />
                      <Bar
                        dataKey="inDisputeUsd"
                        name="In Dispute"
                        fill="#d97706"
                        radius={[3, 3, 0, 0]}
                        maxBarSize={26}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader className="pb-3">
                <CardTitle>Exposure by Verification Domain</CardTitle>
                <CardDescription>
                  Open commercial variance value across assurance domains
                </CardDescription>
              </CardHeader>
              <CardContent>
                {overview.exposureByCategory.length === 0 ? (
                  <div className="flex h-[290px] items-center justify-center text-xs text-slate-500">
                    No open domain exposure recorded in PostgreSQL.
                  </div>
                ) : (
                  <div className="h-[290px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={overview.exposureByCategory}
                        layout="vertical"
                        margin={{ top: 8, right: 16, left: 8, bottom: 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#e2e8f0" />
                        <XAxis
                          type="number"
                          tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
                          tick={{ fontSize: 11, fill: '#64748b' }}
                          axisLine={{ stroke: '#cbd5e1' }}
                          tickLine={false}
                        />
                        <YAxis
                          type="category"
                          dataKey="category"
                          width={112}
                          tick={{ fontSize: 12, fill: '#334155' }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip
                          formatter={(value: number) => formatCurrency(value)}
                          contentStyle={{
                            borderRadius: '8px',
                            borderColor: '#e2e8f0',
                            fontSize: '12px',
                          }}
                        />
                        <Bar
                          dataKey="exposureUsd"
                          name="Exposure"
                          fill="#0f172a"
                          radius={[0, 4, 4, 0]}
                          maxBarSize={24}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Supplier Risk & Delivery Performance + Live Ingestion Events */}
          <div className="grid gap-4 lg:grid-cols-12">
            <div className="lg:col-span-7 rounded-lg border border-slate-200 bg-white overflow-hidden">
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Supplier Risk &amp; Delivery Performance
                  </h2>
                  <p className="text-xs text-slate-500">
                    Live suppliers ranked by open financial exposure
                  </p>
                </div>
                <Button variant="outline" size="sm" onClick={() => navigate('/suppliers')}>
                  All Suppliers
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
              {data.highRiskSuppliers.length === 0 ? (
                <div className="px-4 py-10 text-center text-xs text-slate-500">
                  No suppliers registered in this organization yet.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] font-medium text-slate-500 border-b border-slate-200">
                      <tr>
                        <th className="px-4 py-2">Supplier</th>
                        <th className="px-4 py-2">Risk</th>
                        <th className="px-4 py-2">OTD %</th>
                        <th className="px-4 py-2">Quality %</th>
                        <th className="px-4 py-2 text-right">Exposure</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.highRiskSuppliers.map((sup) => (
                        <tr
                          key={sup.id}
                          onClick={() => navigate(`/suppliers/${sup.id}`)}
                          className="hover:bg-slate-50 cursor-pointer"
                        >
                          <td className="px-4 py-2.5">
                            <div className="font-medium text-slate-900">{sup.legalName}</div>
                            <div className="text-[11px] text-slate-400 font-mono">{sup.code}</div>
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={sup.riskLevel} />
                          </td>
                          <td className="px-4 py-2.5 tabular-nums font-medium text-slate-700">
                            {formatPercent(sup.onTimeDeliveryPct)}
                          </td>
                          <td className="px-4 py-2.5 tabular-nums font-medium text-slate-700">
                            {formatPercent(sup.qualityAcceptancePct)}
                          </td>
                          <td className="px-4 py-2.5 text-right tabular-nums font-semibold text-slate-900">
                            {formatCurrency(sup.identifiedExposureUsd)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="lg:col-span-5 rounded-lg border border-slate-200 bg-white overflow-hidden flex flex-col">
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Recent Ingestion Events &amp; Critical Cases
                  </h2>
                  <p className="text-xs text-slate-500">
                    Live events persisted in PostgreSQL ingestion_events
                  </p>
                </div>
                <Button variant="outline" size="sm" onClick={() => navigate('/event-monitoring')}>
                  <Activity className="h-3.5 w-3.5" />
                  Events
                </Button>
              </div>
              <div className="divide-y divide-slate-100 flex-1">
                {data.recentEvents.length === 0 ? (
                  <div className="px-4 py-10 text-center text-xs text-slate-500">
                    No integration events ingested yet. Events synced via /api/v1/integrations/events will appear here.
                  </div>
                ) : (
                  data.recentEvents.map((evt) => (
                    <button
                      key={evt.id}
                      type="button"
                      onClick={() => navigate('/event-monitoring')}
                      className="flex w-full items-start justify-between gap-3 px-4 py-2.5 text-left hover:bg-slate-50 transition-colors cursor-pointer"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[11px] font-semibold text-blue-700">
                            {evt.externalRecordId}
                          </span>
                          <span className="text-xs font-medium text-slate-900 truncate">
                            {evt.eventType}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500 line-clamp-1">
                          {evt.sourceEntityType} • {evt.externalEventId}
                        </div>
                      </div>
                      <StatusBadge status={evt.processingStatus} className="shrink-0" />
                    </button>
                  ))
                )}
              </div>
              <div className="border-t border-slate-200 bg-slate-50/70 px-4 py-2.5 flex items-center justify-between text-xs">
                <span className="text-slate-600">
                  <strong className="text-slate-900">{data.criticalCases.length}</strong>{' '}
                  high/critical cases awaiting resolution
                </span>
                <button
                  type="button"
                  onClick={() => navigate('/assurance-cases')}
                  className="inline-flex items-center gap-1 font-medium text-blue-700 hover:underline cursor-pointer"
                >
                  <Briefcase className="h-3.5 w-3.5" />
                  Open Cases
                </button>
              </div>
            </div>
          </div>

          {/* Recent Compliance Exceptions */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">Recent Compliance Exceptions</h2>
                <p className="text-xs text-slate-500">
                  Live discrepancies returned by the backend overview service.
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={() => navigate('/obligations-recovery')}>
                <FileWarning className="h-3.5 w-3.5" />
                View Obligations
              </Button>
            </div>

            <DataTable
              columns={exceptionColumns}
              data={overview.recentExceptions}
              pageSize={8}
              onRowClick={(exc) => setSelectedException(exc)}
              emptyTitle="No compliance exceptions recorded"
              emptyDescription="Live compliance exceptions generated by assurance runs will appear here."
            />
          </div>
        </div>
      ) : null}

      {/* Exception Evidence Inspector Dialog */}
      <Dialog open={!!selectedException} onOpenChange={(open) => !open && setSelectedException(null)}>
        <DialogContent>
          {selectedException && (
            <>
              <DialogHeader>
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {selectedException.exceptionCode}
                  </span>
                  <StatusBadge status={selectedException.severity} />
                  <StatusBadge status={selectedException.status} />
                </div>
                <DialogTitle>{selectedException.title}</DialogTitle>
                <DialogDescription>
                  Detected on {formatDate(selectedException.detectedDate)} • Verification Confidence{' '}
                  {formatPercent(selectedException.confidencePct)}
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-4">
                <DetailPropertyGrid
                  columns={2}
                  items={[
                    { label: 'Supplier', value: selectedException.supplierName },
                    { label: 'Contract & Clause', value: `${selectedException.contractNumber} (${selectedException.clauseRef})`, mono: true },
                    { label: 'Manufacturing Plant', value: selectedException.plant },
                    { label: 'Financial Exposure', value: formatCurrency(selectedException.financialImpactUsd) },
                    { label: 'Source Reference', value: selectedException.sourceReference, mono: true },
                    { label: 'Assigned Owner', value: selectedException.assignedTo },
                  ]}
                />

                <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Audit Evidence Summary
                  </div>
                  <p className="mt-1.5 text-sm text-slate-800 leading-relaxed">
                    {selectedException.evidenceSummary}
                  </p>
                </div>
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setSelectedException(null)}>
                  Close
                </Button>
                <Button
                  variant="outline"
                  onClick={() => {
                    const id = selectedException.contractId
                    setSelectedException(null)
                    navigate(`/contracts/${id}`)
                  }}
                >
                  Open Contract
                </Button>
                <Button
                  onClick={() => {
                    const targetCase = selectedException.linkedCaseId
                    setSelectedException(null)
                    navigate(targetCase ? `/assurance-cases/${targetCase}` : '/assurance-cases')
                  }}
                >
                  {selectedException.linkedCaseId ? 'Open Investigation Timeline' : 'Manage in Assurance Cases'}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
