import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { AlertTriangle, CheckCircle2, Clock, FileX2 } from 'lucide-react'
import { usePlantScope } from '@/components/layout/AppShell'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ReconciliationChainDialog } from '@/components/shared/ReconciliationChainDialog'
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
import {
  reconciliationService,
  type EnrichedGoodsReconciliationRow,
} from '@/services/reconciliationService'
import { computeReconciliationSummary } from '@/domain/assuranceMetrics'
import { formatCurrency } from '@/domain/formatters'
import type { ReconciliationState } from '@/types/extensions'

export function GoodsReconciliationWorkspace() {
  const { selectedPlant } = usePlantScope()
  const [search, setSearch] = React.useState('')
  const [stateFilter, setStateFilter] = React.useState<ReconciliationState | 'ALL'>('ALL')
  const [selectedRow, setSelectedRow] = React.useState<EnrichedGoodsReconciliationRow | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => reconciliationService.listGoodsReconciliations(signal).then((res) => res.data),
    []
  )

  const filtered = React.useMemo(() => {
    const rows = data?.rows ?? []
    const q = search.trim().toLowerCase()
    return rows.filter((r) => {
      if (selectedPlant !== 'ALL' && r.plant !== selectedPlant) return false
      if (stateFilter !== 'ALL' && r.overallState !== stateFilter) return false
      if (q) {
        const hay = `${r.referenceCode} ${r.supplierName} ${r.contractNumber} ${r.materialSku} ${r.materialDescription}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.rows, selectedPlant, stateFilter, search])

  const summary = React.useMemo(() => computeReconciliationSummary(filtered), [filtered])

  const columns = React.useMemo<ColumnDef<EnrichedGoodsReconciliationRow, unknown>[]>(
    () => [
      {
        accessorKey: 'referenceCode',
        header: 'Reconciliation Ref',
        cell: ({ row }) => (
          <div className="min-w-[195px]">
            <div className="flex items-center gap-1.5">
              <span className="font-mono text-xs font-semibold text-blue-700 whitespace-nowrap">
                {row.original.referenceCode}
              </span>
              {row.original.partialDelivery && (
                <span className="rounded bg-blue-50 border border-blue-200 px-1.5 py-0.5 text-[10px] font-medium text-blue-700 whitespace-nowrap">
                  {row.original.partialDelivery.summary.grnCount} GRNs
                </span>
              )}
            </div>
            <Link
              to={`/suppliers/${row.original.supplierId}`}
              onClick={(e) => e.stopPropagation()}
              className="text-xs font-medium text-slate-900 hover:underline"
            >
              {row.original.supplierName}
            </Link>
            <div className="font-mono text-[11px] text-slate-500">
              {row.original.materialSku} • {row.original.contractNumber}
            </div>
          </div>
        ),
      },
      {
        id: 'contractVsPo',
        header: 'Contract vs PO',
        cell: ({ row }) => <StatusBadge status={row.original.contractVsPo.state} />,
      },
      {
        id: 'poVsGrn',
        header: 'PO vs GRN',
        cell: ({ row }) => <StatusBadge status={row.original.poVsGrn.state} />,
      },
      {
        id: 'grnVsQuality',
        header: 'GRN vs Quality',
        cell: ({ row }) => <StatusBadge status={row.original.grnVsQuality.state} />,
      },
      {
        id: 'acceptedVsInvoice',
        header: 'Accepted vs Invoice',
        cell: ({ row }) => <StatusBadge status={row.original.acceptedVsInvoice.state} />,
      },
      {
        accessorKey: 'financialDeltaUsd',
        header: 'Variance',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums whitespace-nowrap ${
              row.original.financialDeltaUsd > 0 ? 'text-red-700' : 'text-emerald-700'
            }`}
          >
            {formatCurrency(row.original.financialDeltaUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'overallState',
        header: 'Overall State',
        cell: ({ row }) => <StatusBadge status={row.original.overallState} />,
      },
    ],
    []
  )

  if (isLoading) return <LoadingState variant="table" rows={5} />
  if (error) return <ErrorState error={error} onRetry={refetch} />

  const hasFilters = Boolean(search || stateFilter !== 'ALL')

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Cleanly Matched"
          value={String(summary.matched)}
          subtitle={`of ${summary.total} goods reconciliation chains`}
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Commercial Mismatches"
          value={String(summary.mismatched)}
          subtitle={`Total variance ${formatCurrency(summary.totalDeltaUsd)}`}
          tone={summary.mismatched > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Missing Evidence"
          value={String(summary.missingEvidence)}
          subtitle="Blocked pending MTC / CoA / tally docs"
          tone={summary.missingEvidence > 0 ? 'red' : 'default'}
          icon={<FileX2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Pending Evidence"
          value={String(summary.pendingEvidence)}
          subtitle="Awaiting QA disposition or credit memo"
          tone="amber"
          icon={<Clock className="h-4 w-4" />}
        />
      </div>

      <DataTable
        columns={columns}
        data={filtered}
        onRowClick={(row) => setSelectedRow(row)}
        emptyTitle="No goods reconciliation chains match this filter"
        emptyDescription="Reset the reconciliation evidence state filter or plant scope to inspect all chains."
        emptyAction={
          hasFilters ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setSearch('')
                setStateFilter('ALL')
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
            searchPlaceholder="Search ref, supplier, SKU, contract..."
            hasActiveFilters={hasFilters}
            onResetFilters={() => {
              setSearch('')
              setStateFilter('ALL')
            }}
          >
            <Select
              value={stateFilter}
              onValueChange={(v) => setStateFilter(v as ReconciliationState | 'ALL')}
            >
              <SelectTrigger className="w-[190px]">
                <SelectValue placeholder="Evidence State" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Reconciliation States</SelectItem>
                <SelectItem value="Matched">Matched</SelectItem>
                <SelectItem value="Mismatched">Mismatched</SelectItem>
                <SelectItem value="Missing Evidence">Missing Evidence</SelectItem>
                <SelectItem value="Pending Evidence">Pending Evidence</SelectItem>
              </SelectContent>
            </Select>
          </FilterBar>
        }
      />

      {selectedRow && (
        <ReconciliationChainDialog
          open={!!selectedRow}
          onOpenChange={(open) => !open && setSelectedRow(null)}
          referenceCode={selectedRow.referenceCode}
          title={`${selectedRow.materialSku} — ${selectedRow.materialDescription}`}
          subtitle={`${selectedRow.supplierName} • ${selectedRow.contractNumber} • ${selectedRow.plant}`}
          overallState={selectedRow.overallState}
          financialDeltaUsd={selectedRow.financialDeltaUsd}
          contractId={selectedRow.contractId}
          steps={[
            selectedRow.contractVsPo,
            selectedRow.poVsGrn,
            selectedRow.grnVsQuality,
            selectedRow.acceptedVsInvoice,
          ]}
          partialDelivery={selectedRow.partialDelivery}
        />
      )}
    </div>
  )
}
