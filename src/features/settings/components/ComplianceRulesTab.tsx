import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import { AlertTriangle, CheckCircle2, DollarSign, ShieldCheck } from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { rulesAndIntegrationsService } from '@/services/rulesAndIntegrationsService'
import { formatCurrency, formatDateTime, formatNumber } from '@/domain/formatters'
import type {
  ComplianceRule,
  ComplianceRuleCategory,
  RuleExecutionRecord,
} from '@/types/extensions'

export function ComplianceRulesTab() {
  const [search, setSearch] = React.useState('')
  const [categoryFilter, setCategoryFilter] = React.useState<ComplianceRuleCategory | 'ALL'>('ALL')

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => rulesAndIntegrationsService.getRulesAndHistory(signal).then((res) => res.data),
    []
  )

  const filteredRules = React.useMemo(() => {
    const list = data?.rules ?? []
    const q = search.trim().toLowerCase()
    return list.filter((r) => {
      if (categoryFilter !== 'ALL' && r.category !== categoryFilter) return false
      if (q) {
        const hay = `${r.ruleCode} ${r.name} ${r.category} ${r.thresholdValue} ${r.scope}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.rules, search, categoryFilter])

  const ruleColumns = React.useMemo<ColumnDef<ComplianceRule, unknown>[]>(
    () => [
      {
        accessorKey: 'ruleCode',
        header: 'Rule ID',
        cell: ({ row }) => (
          <div className="whitespace-nowrap">
            <div className="font-mono text-xs font-semibold text-blue-700">
              {row.original.ruleCode}
            </div>
            <div className="text-[11px] text-slate-500">{row.original.category}</div>
          </div>
        ),
      },
      {
        accessorKey: 'name',
        header: 'Rule Definition & Recovery Formula',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.name}</div>
            <div className="mt-0.5 text-xs text-slate-600">
              Threshold: <strong className="text-slate-800">{row.original.thresholdValue}</strong>
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-slate-500">
              Recovery: {row.original.recoveryFormula}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'severityOnBreach',
        header: 'Breach Severity',
        cell: ({ row }) => <StatusBadge status={row.original.severityOnBreach} />,
      },
      {
        accessorKey: 'enabled',
        header: 'State',
        cell: ({ row }) => (
          <StatusBadge status={row.original.enabled ? 'Active' : 'Draft'} />
        ),
      },
      {
        id: 'governanceMode',
        header: 'Governance',
        enableSorting: false,
        cell: () => <StatusBadge status="Executed Active" />,
      },
    ],
    []
  )

  const executionColumns = React.useMemo<ColumnDef<RuleExecutionRecord, unknown>[]>(
    () => [
      {
        accessorKey: 'runCode',
        header: 'Run ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.runCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.ruleCode}</div>
          </div>
        ),
      },
      {
        accessorKey: 'ruleName',
        header: 'Executed Rule & Plant Scope',
        cell: ({ row }) => (
          <div className="min-w-[230px]">
            <div className="font-medium text-slate-900">{row.original.ruleName}</div>
            <div className="text-xs text-slate-500">
              {row.original.category} • {row.original.plantScope}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'recordsEvaluated',
        header: 'Evaluated / Triggered',
        cell: ({ row }) => (
          <div className="text-xs tabular-nums whitespace-nowrap">
            <span className="font-medium text-slate-800">
              {formatNumber(row.original.recordsEvaluated)}
            </span>{' '}
            /{' '}
            <span
              className={
                row.original.exceptionsTriggered > 0
                  ? 'font-semibold text-red-700'
                  : 'text-emerald-700'
              }
            >
              {row.original.exceptionsTriggered} flagged
            </span>
          </div>
        ),
      },
      {
        accessorKey: 'exposureFlaggedUsd',
        header: 'Exposure Flagged',
        cell: ({ row }) => (
          <span className="font-semibold text-slate-900 tabular-nums whitespace-nowrap">
            {formatCurrency(row.original.exposureFlaggedUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'executedAt',
        header: 'Executed (UTC)',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.executedAt)} ({row.original.durationMs}ms)
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Outcome',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  if (isLoading) return <LoadingState variant="table" rows={5} />
  if (error || !data) return <ErrorState error={error ?? new Error('Unable to load rules')} onRetry={refetch} />

  const { summary, executions } = data

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Active Compliance Rules"
          value={`${summary.activeRules} / ${summary.totalRules}`}
          subtitle="Quantity, Price, Quality, SLA & Recovery"
          tone="blue"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Records Evaluated"
          value={formatNumber(summary.totalEvaluated)}
          subtitle="Across recent automated batch runs"
          tone="default"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Exceptions Triggered"
          value={String(summary.totalExceptions)}
          subtitle="Routed to assurance & recovery workflow"
          tone="amber"
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Exposure Flagged"
          value={formatCurrency(summary.totalFlaggedUsd)}
          subtitle="Identified by automated rule engine"
          tone="red"
          icon={<DollarSign className="h-4 w-4" />}
        />
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Compliance Rules & Tolerance Registry (Read-Only Deterministic Catalog)
            </h3>
            <p className="text-xs text-slate-500">
              Live rule definitions returned by <code>GET /api/v1/assurance/rules</code>. Runtime rule-threshold editing via UI is planned for a future release.
            </p>
          </div>
          <StatusBadge status="PLANNED_FUTURE" showDot={false} />
        </div>

        <DataTable
          columns={ruleColumns}
          data={filteredRules}
          emptyTitle="No compliance rules match your filter"
          emptyDescription="Reset the category filter to view all five compliance rule domains."
          toolbar={
            <FilterBar
              searchValue={search}
              onSearchChange={setSearch}
              searchPlaceholder="Search rule ID, name, threshold..."
              hasActiveFilters={Boolean(search || categoryFilter !== 'ALL')}
              onResetFilters={() => {
                setSearch('')
                setCategoryFilter('ALL')
              }}
            >
              <Select
                value={categoryFilter}
                onValueChange={(v) => setCategoryFilter(v as ComplianceRuleCategory | 'ALL')}
              >
                <SelectTrigger className="w-[215px]">
                  <SelectValue placeholder="Rule Category" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Rule Categories</SelectItem>
                  <SelectItem value="Quantity Tolerance">Quantity Tolerance</SelectItem>
                  <SelectItem value="Price Variance">Price Variance</SelectItem>
                  <SelectItem value="Quality Acceptance">Quality Acceptance</SelectItem>
                  <SelectItem value="Service SLA Threshold">Service SLA Threshold</SelectItem>
                  <SelectItem value="Recovery Calculation">Recovery Calculation</SelectItem>
                </SelectContent>
              </Select>
            </FilterBar>
          }
        />
      </div>

      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Rule Execution History</h3>
          <p className="text-xs text-slate-500">
            Audit log of scheduled and triggered compliance rule engine evaluations across manufacturing plants.
          </p>
        </div>
        <DataTable columns={executionColumns} data={executions} pageSize={8} />
      </div>
    </div>
  )
}
