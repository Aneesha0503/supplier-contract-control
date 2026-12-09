import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { AlertTriangle, CheckCircle2, Clock, Wrench } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { usePlantScope } from '@/components/layout/AppShell'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ServicesReconciliationWorkspace } from './components/ServicesReconciliationWorkspace'
import { useAsyncData } from '@/hooks/useAsyncData'
import { assuranceService } from '@/services/assuranceService'
import { computeServicesAssuranceSummary } from '@/domain/assuranceMetrics'
import { formatCurrency, formatPercent, formatUnitPrice } from '@/domain/formatters'
import type { MaintenanceWorkOrder, WorkOrderVerificationStatus } from '@/types/assurance'

export function ServicesAssurancePage() {
  const { selectedPlant } = usePlantScope()
  const [search, setSearch] = React.useState('')
  const [statusFilter, setStatusFilter] = React.useState<WorkOrderVerificationStatus | 'ALL'>('ALL')

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => assuranceService.getServicesAssurance(signal).then((res) => res.data),
    []
  )

  const filtered = React.useMemo(() => {
    const records = data?.records ?? []
    const q = search.trim().toLowerCase()
    return records.filter((w) => {
      if (selectedPlant !== 'ALL' && w.plant !== selectedPlant) return false
      if (statusFilter !== 'ALL' && w.status !== statusFilter) return false
      if (q) {
        const hay = `${w.workOrderNumber} ${w.invoiceNumber} ${w.assetTag} ${w.supplierName} ${w.serviceScope}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.records, selectedPlant, statusFilter, search])

  const summary = React.useMemo(() => computeServicesAssuranceSummary(filtered), [filtered])
  const hasFilters = Boolean(search || statusFilter !== 'ALL')

  const columns = React.useMemo<ColumnDef<MaintenanceWorkOrder, unknown>[]>(
    () => [
      {
        accessorKey: 'workOrderNumber',
        header: 'Work Order / Asset',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="font-semibold text-slate-900">{row.original.workOrderNumber}</div>
            <div className="text-[11px] text-slate-500">
              {row.original.assetTag} • {row.original.invoiceNumber}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Service Vendor & Scope',
        cell: ({ row }) => (
          <div className="min-w-[230px]">
            <Link
              to={`/suppliers/${row.original.supplierId}`}
              className="font-medium text-blue-700 hover:underline"
            >
              {row.original.supplierName}
            </Link>
            <div className="mt-0.5 text-xs text-slate-600 line-clamp-1">
              {row.original.serviceScope}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'actualResponseHours',
        header: 'SLA Response',
        cell: ({ row }) => {
          const breached = row.original.actualResponseHours > row.original.slaTargetHours
          return (
            <span
              className={`text-xs font-semibold tabular-nums ${
                breached ? 'text-red-700' : 'text-emerald-700'
              }`}
            >
              {row.original.actualResponseHours}h / {row.original.slaTargetHours}h
            </span>
          )
        },
      },
      {
        accessorKey: 'billedHourlyRateUsd',
        header: 'Rate (Contract / Billed)',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums">
            {formatUnitPrice(row.original.contractedHourlyRateUsd)} /{' '}
            <strong
              className={
                row.original.billedHourlyRateUsd > row.original.contractedHourlyRateUsd
                  ? 'text-red-700'
                  : 'text-slate-900'
              }
            >
              {formatUnitPrice(row.original.billedHourlyRateUsd)}
            </strong>
          </span>
        ),
      },
      {
        accessorKey: 'plantEngineerSignOff',
        header: 'Plant Sign-Off',
        cell: ({ row }) =>
          row.original.plantEngineerSignOff ? (
            <span className="text-xs text-slate-700">{row.original.plantEngineerSignOff}</span>
          ) : (
            <span className="text-xs font-medium text-amber-700">Missing Sign-Off</span>
          ),
      },
      {
        accessorKey: 'varianceUsd',
        header: 'Variance',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.varianceUsd > 0 ? 'text-red-700' : 'text-emerald-700'
            }`}
          >
            {formatCurrency(row.original.varianceUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  return (
    <div>
      <PageHeader
        title="Services Assurance"
        description="Verification of plant maintenance work orders, technician rate cards, emergency SLA response credits, and engineer completion sign-offs."
      />

      <Tabs defaultValue="reconciliation">
        <TabsList>
          <TabsTrigger value="reconciliation">Service Reconciliation Workspace</TabsTrigger>
          <TabsTrigger value="ledger">Work Orders Ledger ({filtered.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="reconciliation">
          <ServicesReconciliationWorkspace />
        </TabsContent>

        <TabsContent value="ledger">
          <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Audited Work Orders"
              value={String(summary.totalWorkOrders)}
              subtitle={`${summary.verifiedCount} cleanly verified`}
              tone="blue"
              icon={<Wrench className="h-4 w-4" />}
            />
            <KpiCard
              label="SLA Compliance"
              value={formatPercent(summary.slaCompliancePct)}
              subtitle={`${summary.slaBreaches} response-window breach(es)`}
              tone={summary.slaBreaches > 0 ? 'amber' : 'emerald'}
              icon={<Clock className="h-4 w-4" />}
            />
            <KpiCard
              label="Billed Services Total"
              value={formatCurrency(summary.totalBilledUsd)}
              subtitle="Across CMMS-linked invoices"
              tone="default"
              icon={<CheckCircle2 className="h-4 w-4" />}
            />
            <KpiCard
              label="Disputed / Overbilled"
              value={formatCurrency(summary.totalVarianceUsd)}
              subtitle="Rate card, SLA credit & missing sign-off"
              tone={summary.totalVarianceUsd > 0 ? 'red' : 'emerald'}
              icon={<AlertTriangle className="h-4 w-4" />}
            />
          </div>

          {isLoading ? (
            <LoadingState variant="table" rows={6} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <DataTable
              columns={columns}
              data={filtered}
              emptyTitle="No maintenance work orders found"
              emptyDescription="Adjust your plant scope or verification status filter to inspect all plant service records."
              emptyAction={
                hasFilters ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setSearch('')
                      setStatusFilter('ALL')
                    }}
                  >
                    Reset Filters
                  </Button>
                ) : undefined
              }
              toolbar={
                <FilterBar
                  searchValue={search}
                  onSearchChange={setSearch}
                  searchPlaceholder="Search WO number, asset tag, supplier..."
                  hasActiveFilters={hasFilters}
                  onResetFilters={() => {
                    setSearch('')
                    setStatusFilter('ALL')
                  }}
                >
                  <Select
                    value={statusFilter}
                    onValueChange={(v) => setStatusFilter(v as WorkOrderVerificationStatus | 'ALL')}
                  >
                    <SelectTrigger className="w-[190px]">
                      <SelectValue placeholder="Verification Status" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ALL">All Statuses</SelectItem>
                      <SelectItem value="Verified">Verified</SelectItem>
                      <SelectItem value="SLA Breach">SLA Breach</SelectItem>
                      <SelectItem value="Rate Card Overbill">Rate Card Overbill</SelectItem>
                      <SelectItem value="Missing Sign-off">Missing Sign-off</SelectItem>
                      <SelectItem value="Disputed">Disputed</SelectItem>
                    </SelectContent>
                  </Select>
                </FilterBar>
              }
            />
          )}
        </TabsContent>
      </Tabs>
    </div>
  )
}
