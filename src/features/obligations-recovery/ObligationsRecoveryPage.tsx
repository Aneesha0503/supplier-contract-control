import * as React from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { CheckCircle2, DollarSign, Scale, Settings, ShieldAlert } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ExceptionTriageTab } from './components/ExceptionTriageTab'
import { useAsyncData } from '@/hooks/useAsyncData'
import { assuranceService, type ObligationWithContext } from '@/services/assuranceService'
import { formatCurrency, formatDate, formatPercent } from '@/domain/formatters'
import type { RecoveryClaim } from '@/types/assurance'

export function ObligationsRecoveryPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const activeTab = searchParams.get('tab') || 'triage'
  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => assuranceService.getObligationsAndRecovery(signal).then((res) => res.data),
    []
  )

  const obligationColumns = React.useMemo<ColumnDef<ObligationWithContext, unknown>[]>(
    () => [
      {
        accessorKey: 'clauseRef',
        header: 'Contract & Clause',
        cell: ({ row }) => (
          <div>
            <Link
              to={`/contracts/${row.original.contractId}`}
              className="font-mono text-xs font-semibold text-blue-700 hover:underline"
            >
              {row.original.contractNumber}
            </Link>
            <div className="text-xs text-slate-500">{row.original.clauseRef}</div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier',
        cell: ({ row }) => (
          <Link
            to={`/suppliers/${row.original.supplierId}`}
            className="font-medium text-slate-900 hover:text-blue-700 hover:underline"
          >
            {row.original.supplierName}
          </Link>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Obligation & Observed State',
        cell: ({ row }) => (
          <div className="min-w-[230px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="text-xs text-slate-500">{row.original.actualPerformance}</div>
          </div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'estimatedExposureUsd',
        header: 'Exposure',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.estimatedExposureUsd > 0 ? 'text-red-700' : 'text-slate-500'
            }`}
          >
            {formatCurrency(row.original.estimatedExposureUsd)}
          </span>
        ),
      },
    ],
    []
  )

  const claimColumns = React.useMemo<ColumnDef<RecoveryClaim, unknown>[]>(
    () => [
      {
        accessorKey: 'claimRef',
        header: 'Claim / Case Ref',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="font-semibold text-slate-900">{row.original.claimRef}</div>
            <div className="text-[11px] text-slate-500">{row.original.caseNumber}</div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier & Contract',
        cell: ({ row }) => (
          <div>
            <div className="font-medium text-slate-900">{row.original.supplierName}</div>
            <div className="font-mono text-[11px] text-slate-500">{row.original.contractNumber}</div>
          </div>
        ),
      },
      { accessorKey: 'recoveryMechanism', header: 'Recovery Mechanism' },
      {
        accessorKey: 'claimAmountUsd',
        header: 'Claimed',
        cell: ({ row }) => (
          <span className="font-semibold tabular-nums">
            {formatCurrency(row.original.claimAmountUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'recoveredAmountUsd',
        header: 'Recovered',
        cell: ({ row }) => (
          <span className="font-semibold text-emerald-700 tabular-nums">
            {formatCurrency(row.original.recoveredAmountUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Stage',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'dueDate',
        header: 'Target Date',
        cell: ({ row }) => <span className="text-xs tabular-nums">{formatDate(row.original.dueDate)}</span>,
      },
    ],
    []
  )

  return (
    <div>
      <PageHeader
        title="Obligations & Recovery"
        description="End-to-end obligation monitoring across active supplier agreements paired with controlled commercial recovery claims."
        actions={
          <Button variant="outline" size="sm" asChild>
            <Link to="/settings?tab=rules">
              <Settings className="h-3.5 w-3.5" />
              Compliance Rules & Tolerances
            </Link>
          </Button>
        }
      />

      {isLoading ? (
        <LoadingState variant="detail" />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : data ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Total Recovery Claimed"
              value={formatCurrency(data.summary.totalClaimedUsd)}
              subtitle={`${data.claims.length} active recovery instruments`}
              tone="blue"
              icon={<Scale className="h-4 w-4" />}
            />
            <KpiCard
              label="Settled & Offset"
              value={formatCurrency(data.summary.totalRecoveredUsd)}
              subtitle={`${formatPercent(data.summary.realizationRatePct)} realization rate`}
              tone="emerald"
              icon={<DollarSign className="h-4 w-4" />}
            />
            <KpiCard
              label="Open Assurance Cases"
              value={String(data.summary.openCasesCount)}
              subtitle={`${data.summary.disputedCasesCount} supplier-disputed`}
              tone="amber"
              icon={<ShieldAlert className="h-4 w-4" />}
            />
            <KpiCard
              label="Monitored Obligations"
              value={String(data.obligations.length)}
              subtitle="Pricing, rebate, quality & SLA clauses"
              tone="default"
              icon={<CheckCircle2 className="h-4 w-4" />}
            />
          </div>

          <Tabs
            value={activeTab}
            onValueChange={(next) => setSearchParams(next === 'triage' ? {} : { tab: next })}
          >
            <TabsList>
              <TabsTrigger value="triage">Exception Triage Queue</TabsTrigger>
              <TabsTrigger value="recovery">
                Commercial Recovery Pipeline ({data.claims.length})
              </TabsTrigger>
              <TabsTrigger value="obligations">
                Contract Obligations Registry ({data.obligations.length})
              </TabsTrigger>
            </TabsList>

            <TabsContent value="triage">
              <ExceptionTriageTab />
            </TabsContent>

            <TabsContent value="recovery">
              <DataTable columns={claimColumns} data={data.claims} />
            </TabsContent>

            <TabsContent value="obligations">
              <DataTable columns={obligationColumns} data={data.obligations} />
            </TabsContent>
          </Tabs>
        </div>
      ) : null}
    </div>
  )
}
