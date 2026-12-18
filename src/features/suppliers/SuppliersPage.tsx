import * as React from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { Plus, Building2, AlertTriangle, CheckCircle2, DollarSign } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { KpiCard } from '@/components/shared/KpiCard'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { supplierService } from '@/services/supplierService'
import { formatCurrency, formatPercent } from '@/domain/formatters'
import { computeSupplierDirectorySummary } from '@/domain/assuranceMetrics'
import { CreateSupplierDialog } from './components/CreateSupplierDialog'
import type { RiskLevel, Supplier, SupplierStatus, SupplierTier } from '@/types/supplier'

export function SuppliersPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [search, setSearch] = React.useState(searchParams.get('q') ?? '')
  const [status, setStatus] = React.useState<SupplierStatus | 'ALL'>('ALL')
  const [tier, setTier] = React.useState<SupplierTier | 'ALL'>('ALL')
  const [riskLevel, setRiskLevel] = React.useState<RiskLevel | 'ALL'>('ALL')
  const [createOpen, setCreateOpen] = React.useState(false)

  React.useEffect(() => {
    const q = searchParams.get('q')
    if (q !== null) {
      setSearch(q)
    }
  }, [searchParams])

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) =>
      supplierService
        .list({ search, status, tier, riskLevel }, signal)
        .then((res) => res.data),
    [search, status, tier, riskLevel]
  )

  const hasFilters = Boolean(search || status !== 'ALL' || tier !== 'ALL' || riskLevel !== 'ALL')

  const resetFilters = () => {
    setSearch('')
    setStatus('ALL')
    setTier('ALL')
    setRiskLevel('ALL')
    setSearchParams({})
  }

  const columns = React.useMemo<ColumnDef<Supplier, unknown>[]>(
    () => [
      {
        accessorKey: 'legalName',
        header: 'Supplier Entity',
        cell: ({ row }) => (
          <div className="min-w-[220px]">
            <div className="font-semibold text-slate-900">{row.original.legalName}</div>
            <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
              <span className="font-mono text-[11px]">{row.original.code}</span>
              <span>•</span>
              <span>{row.original.country}</span>
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'category',
        header: 'Category',
        cell: ({ row }) => (
          <span className="text-xs text-slate-700">{row.original.category}</span>
        ),
      },
      {
        accessorKey: 'tier',
        header: 'Tier',
        cell: ({ row }) => <StatusBadge status={row.original.tier} showDot={false} />,
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'riskLevel',
        header: 'Risk',
        cell: ({ row }) => <StatusBadge status={row.original.riskLevel} />,
      },
      {
        accessorKey: 'annualContractedSpendUsd',
        header: 'Annual Spend',
        cell: ({ row }) => (
          <span className="font-medium text-slate-900 tabular-nums">
            {formatCurrency(row.original.annualContractedSpendUsd, true)}
          </span>
        ),
      },
      {
        accessorKey: 'complianceScorePct',
        header: 'Compliance',
        cell: ({ row }) => {
          const score = row.original.complianceScorePct
          return (
            <div className="flex items-center gap-2 tabular-nums">
              <span
                className={`text-xs font-semibold ${
                  score >= 92
                    ? 'text-emerald-700'
                    : score >= 85
                      ? 'text-amber-700'
                      : 'text-red-700'
                }`}
              >
                {formatPercent(score)}
              </span>
            </div>
          )
        },
      },
      {
        accessorKey: 'identifiedExposureUsd',
        header: 'Open Exposure',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.identifiedExposureUsd > 0 ? 'text-red-700' : 'text-slate-500'
            }`}
          >
            {formatCurrency(row.original.identifiedExposureUsd)}
          </span>
        ),
      },
    ],
    []
  )

  const summary = React.useMemo(
    () => computeSupplierDirectorySummary(data ?? []),
    [data]
  )

  return (
    <div>
      <PageHeader
        title="Suppliers"
        description="Manufacturing supplier master directory with contractual risk ratings, compliance performance, and open financial exposure."
        actions={
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            Onboard Supplier
          </Button>
        }
      />

      {/* Directory Metrics */}
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Matching Suppliers"
          value={String(summary.count)}
          subtitle="Across monitored manufacturing plants"
          tone="blue"
          icon={<Building2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Annual Contracted Spend"
          value={formatCurrency(summary.totalSpendUsd, true)}
          subtitle="Active supplier portfolio spend"
          tone="default"
          icon={<DollarSign className="h-4 w-4" />}
        />
        <KpiCard
          label="High / Critical Risk"
          value={String(summary.highRiskCount)}
          subtitle={`Total exposure ${formatCurrency(summary.totalExposureUsd)}`}
          tone={summary.highRiskCount > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Avg. Compliance Score"
          value={formatPercent(summary.avgCompliancePct)}
          subtitle="Weighted across active obligations"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
      </div>

      {isLoading ? (
        <LoadingState variant="table" rows={6} />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : (
        <DataTable
          columns={columns}
          data={data ?? []}
          pageSize={10}
          onRowClick={(supplier) => navigate(`/suppliers/${supplier.id}`)}
          emptyTitle="No suppliers match the active filters"
          emptyDescription="Clear one or more status, tier, or risk filters to inspect all registered manufacturing suppliers."
          emptyAction={
            hasFilters ? (
              <Button variant="outline" size="sm" onClick={resetFilters}>
                Clear Filters
              </Button>
            ) : undefined
          }
          toolbar={
            <FilterBar
              searchValue={search}
              onSearchChange={setSearch}
              searchPlaceholder="Search name, code, country, owner..."
              hasActiveFilters={hasFilters}
              onResetFilters={resetFilters}
            >
              <Select
                value={status}
                onValueChange={(v) => setStatus(v as SupplierStatus | 'ALL')}
              >
                <SelectTrigger className="w-[155px]">
                  <SelectValue placeholder="Status" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Statuses</SelectItem>
                  <SelectItem value="Active">Active</SelectItem>
                  <SelectItem value="Under Review">Under Review</SelectItem>
                  <SelectItem value="Probation">Probation</SelectItem>
                  <SelectItem value="Suspended">Suspended</SelectItem>
                </SelectContent>
              </Select>

              <Select value={tier} onValueChange={(v) => setTier(v as SupplierTier | 'ALL')}>
                <SelectTrigger className="w-[145px]">
                  <SelectValue placeholder="Tier" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Tiers</SelectItem>
                  <SelectItem value="Strategic">Strategic</SelectItem>
                  <SelectItem value="Preferred">Preferred</SelectItem>
                  <SelectItem value="Approved">Approved</SelectItem>
                  <SelectItem value="Under Watch">Under Watch</SelectItem>
                </SelectContent>
              </Select>

              <Select
                value={riskLevel}
                onValueChange={(v) => setRiskLevel(v as RiskLevel | 'ALL')}
              >
                <SelectTrigger className="w-[145px]">
                  <SelectValue placeholder="Risk Level" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Risk Levels</SelectItem>
                  <SelectItem value="Critical">Critical</SelectItem>
                  <SelectItem value="High">High</SelectItem>
                  <SelectItem value="Medium">Medium</SelectItem>
                  <SelectItem value="Low">Low</SelectItem>
                </SelectContent>
              </Select>
            </FilterBar>
          }
        />
      )}

      <CreateSupplierDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        onCreated={() => refetch()}
      />
    </div>
  )
}
