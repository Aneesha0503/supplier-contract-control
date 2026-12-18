import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { AlertTriangle, CheckCircle2, DollarSign, PackageCheck } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { usePlantScope } from '@/components/layout/AppShell'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { GoodsReconciliationWorkspace } from './components/GoodsReconciliationWorkspace'
import { useAsyncData } from '@/hooks/useAsyncData'
import { assuranceService } from '@/services/assuranceService'
import { computeGoodsAssuranceSummary } from '@/domain/assuranceMetrics'
import {
  formatCurrency,
  formatDate,
  formatNumber,
  formatPercent,
  formatUnitPrice,
} from '@/domain/formatters'
import type { GoodsReceiptRecord, MatchStatus } from '@/types/assurance'

export function GoodsAssurancePage() {
  const { selectedPlant } = usePlantScope()
  const [search, setSearch] = React.useState('')
  const [matchStatus, setMatchStatus] = React.useState<MatchStatus | 'ALL'>('ALL')
  const [selectedRecord, setSelectedRecord] = React.useState<GoodsReceiptRecord | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => assuranceService.getGoodsAssurance(signal).then((res) => res.data),
    []
  )

  const filteredRecords = React.useMemo(() => {
    const records = data?.records ?? []
    const q = search.trim().toLowerCase()
    return records.filter((r) => {
      if (selectedPlant !== 'ALL' && r.plant !== selectedPlant) return false
      if (matchStatus !== 'ALL' && r.matchStatus !== matchStatus) return false
      if (q) {
        const hay = `${r.poNumber} ${r.grnNumber} ${r.invoiceNumber} ${r.supplierName} ${r.materialSku} ${r.materialDescription}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.records, selectedPlant, matchStatus, search])

  const summary = React.useMemo(
    () => computeGoodsAssuranceSummary(filteredRecords),
    [filteredRecords]
  )

  const hasFilters = Boolean(search || matchStatus !== 'ALL')

  const columns = React.useMemo<ColumnDef<GoodsReceiptRecord, unknown>[]>(
    () => [
      {
        accessorKey: 'grnNumber',
        header: 'PO / GRN / Invoice',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="font-semibold text-slate-900">{row.original.grnNumber}</div>
            <div className="text-[11px] text-slate-500">
              {row.original.poNumber} • {row.original.invoiceNumber}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier & Contract',
        cell: ({ row }) => (
          <div className="min-w-[200px]">
            <Link
              to={`/suppliers/${row.original.supplierId}`}
              onClick={(e) => e.stopPropagation()}
              className="font-medium text-blue-700 hover:underline"
            >
              {row.original.supplierName}
            </Link>
            <div className="text-xs text-slate-500">
              <span className="font-mono text-[11px]">{row.original.contractNumber}</span> •{' '}
              {row.original.plant}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'materialSku',
        header: 'Material SKU',
        cell: ({ row }) => (
          <div className="min-w-[180px]">
            <div className="font-mono text-xs font-medium text-slate-900">
              {row.original.materialSku}
            </div>
            <div className="text-xs text-slate-500 line-clamp-1">
              {row.original.materialDescription}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'acceptedQty',
        header: 'Qty (Ord / Acc / Rej)',
        cell: ({ row }) => (
          <div className="text-xs tabular-nums">
            <span>{formatNumber(row.original.orderedQty)}</span> /{' '}
            <span className="font-semibold text-slate-900">
              {formatNumber(row.original.acceptedQty)}
            </span>{' '}
            /{' '}
            <span className={row.original.rejectedQty > 0 ? 'font-semibold text-red-700' : 'text-slate-400'}>
              {formatNumber(row.original.rejectedQty)}
            </span>
          </div>
        ),
      },
      {
        accessorKey: 'varianceUsd',
        header: 'Invoice Variance',
        cell: ({ row }) => (
          <div className="tabular-nums">
            <div
              className={`font-semibold ${
                row.original.varianceUsd > 0 ? 'text-red-700' : 'text-emerald-700'
              }`}
            >
              {formatCurrency(row.original.varianceUsd)}
            </div>
            <div className="text-[11px] text-slate-500">
              of {formatCurrency(row.original.invoiceTotalUsd)}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'matchStatus',
        header: '3-Way Match',
        cell: ({ row }) => <StatusBadge status={row.original.matchStatus} />,
      },
    ],
    []
  )

  return (
    <div>
      <PageHeader
        title="Goods Assurance"
        description="Automated 4-point reconciliation verifying contracted unit prices, purchase orders, plant receiving GRNs, quality acceptance lots, and supplier invoices."
      />

      <Tabs defaultValue="reconciliation">
        <TabsList>
          <TabsTrigger value="reconciliation">Reconciliation Workspace (4-Stage Matrix)</TabsTrigger>
          <TabsTrigger value="ledger">Goods Receipts Ledger ({filteredRecords.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="reconciliation">
          <GoodsReconciliationWorkspace />
        </TabsContent>

        <TabsContent value="ledger">
          <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Verified Shipments"
              value={String(summary.totalRecords)}
              subtitle={`${summary.matchedCount} matched • ${summary.exceptionCount} flagged`}
              tone="blue"
              icon={<PackageCheck className="h-4 w-4" />}
            />
            <KpiCard
              label="3-Way Match Rate"
              value={formatPercent(summary.matchRatePct)}
              subtitle="Price, quantity & quality acceptance"
              tone={summary.matchRatePct >= 80 ? 'emerald' : 'amber'}
              icon={<CheckCircle2 className="h-4 w-4" />}
            />
            <KpiCard
              label="Invoiced Goods Value"
              value={formatCurrency(summary.totalInvoicedUsd, true)}
              subtitle="Current reconciliation window"
              tone="default"
              icon={<DollarSign className="h-4 w-4" />}
            />
            <KpiCard
              label="Commercial Variance"
              value={formatCurrency(summary.totalVarianceUsd)}
              subtitle="Overbilling, shortfalls & quality holds"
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
              data={filteredRecords}
              onRowClick={(rec) => setSelectedRecord(rec)}
              emptyTitle="No goods receipts match your filter"
              emptyDescription="Reset search or match status filters to inspect all plant receiving records."
              emptyAction={
                hasFilters ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setSearch('')
                      setMatchStatus('ALL')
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
                  searchPlaceholder="Search PO, GRN, invoice, SKU, supplier..."
                  hasActiveFilters={hasFilters}
                  onResetFilters={() => {
                    setSearch('')
                    setMatchStatus('ALL')
                  }}
                >
                  <Select
                    value={matchStatus}
                    onValueChange={(v) => setMatchStatus(v as MatchStatus | 'ALL')}
                  >
                    <SelectTrigger className="w-[195px]">
                      <SelectValue placeholder="Match Status" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ALL">All Match Statuses</SelectItem>
                      <SelectItem value="Matched">Matched</SelectItem>
                      <SelectItem value="Price Variance">Price Variance</SelectItem>
                      <SelectItem value="Unapproved Surcharge">Unapproved Surcharge</SelectItem>
                      <SelectItem value="Quantity Shortfall">Quantity Shortfall</SelectItem>
                      <SelectItem value="Quality Hold">Quality Hold</SelectItem>
                    </SelectContent>
                  </Select>
                </FilterBar>
              }
            />
          )}
        </TabsContent>
      </Tabs>

      <Dialog open={!!selectedRecord} onOpenChange={(open) => !open && setSelectedRecord(null)}>
        <DialogContent>
          {selectedRecord && (
            <>
              <DialogHeader>
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {selectedRecord.grnNumber}
                  </span>
                  <StatusBadge status={selectedRecord.matchStatus} />
                </div>
                <DialogTitle>{selectedRecord.materialDescription}</DialogTitle>
                <DialogDescription>
                  Received {formatDate(selectedRecord.receivedDate)} at {selectedRecord.plant}
                </DialogDescription>
              </DialogHeader>

              <DetailPropertyGrid
                columns={2}
                items={[
                  { label: 'Supplier', value: selectedRecord.supplierName },
                  { label: 'Contract Number', value: selectedRecord.contractNumber, mono: true },
                  { label: 'PO / Invoice', value: `${selectedRecord.poNumber} / ${selectedRecord.invoiceNumber}`, mono: true },
                  { label: 'QA / Inspection Ref', value: selectedRecord.qualityCertificateRef, mono: true },
                  { label: 'Contracted Unit Price', value: formatUnitPrice(selectedRecord.contractedUnitPriceUsd) },
                  { label: 'Invoiced Unit Price', value: formatUnitPrice(selectedRecord.invoicedUnitPriceUsd) },
                  { label: 'Ordered / Received / Accepted', value: `${formatNumber(selectedRecord.orderedQty)} / ${formatNumber(selectedRecord.receivedQty)} / ${formatNumber(selectedRecord.acceptedQty)}` },
                  { label: 'Expected vs Invoiced Total', value: `${formatCurrency(selectedRecord.expectedTotalUsd)} vs ${formatCurrency(selectedRecord.invoiceTotalUsd)}` },
                ]}
              />

              <DialogFooter>
                <Button variant="outline" onClick={() => setSelectedRecord(null)}>
                  Close
                </Button>
                <Button asChild>
                  <Link to={`/contracts/${selectedRecord.contractId}`}>Inspect Contract Terms</Link>
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
