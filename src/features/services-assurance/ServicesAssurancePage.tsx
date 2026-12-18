import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Layers,
  Play,
  RefreshCw,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAsyncData } from '@/hooks/useAsyncData'
import { servicesAssuranceApi } from '@/services/servicesAssuranceApi'
import type { ApiError } from '@/types/api'
import type {
  ServiceEvaluationHistoryItem,
  ServiceEvaluationResponse,
  ServiceEvaluationScope,
} from '@/types/servicesAssurance'
import { RunServiceEvaluationDialog } from './components/RunServiceEvaluationDialog'
import { ServicesReconciliationWorkspace } from './components/ServicesReconciliationWorkspace'
import {
  formatDecimalAmount,
  formatDecimalPercent,
  formatIsoTimestamp,
  isDecimalNonZero,
  outcomeBadgeMeta,
  scopeLabel,
} from './utils/decimalDisplay'

const PAGE_LIMIT = 20

export interface ServicesEvaluationHistoryViewProps {
  items: ServiceEvaluationHistoryItem[]
  total: number
  offset: number
  limit: number
  isLoading: boolean
  error: ApiError | Error | null
  search: string
  scopeFilter: ServiceEvaluationScope | 'ALL'
  onSearchChange: (value: string) => void
  onScopeChange: (value: ServiceEvaluationScope | 'ALL') => void
  onResetFilters: () => void
  onRetry: () => void
  onSelectEvaluation: (evaluationId: string) => void
  onOpenRunDialog: () => void
  onPrevPage: () => void
  onNextPage: () => void
}

export function ServicesEvaluationHistoryView({
  items,
  total,
  offset,
  limit,
  isLoading,
  error,
  search,
  scopeFilter,
  onSearchChange,
  onScopeChange,
  onResetFilters,
  onRetry,
  onSelectEvaluation,
  onOpenRunDialog,
  onPrevPage,
  onNextPage,
}: ServicesEvaluationHistoryViewProps) {
  const hasFilters = Boolean(search.trim() || scopeFilter !== 'ALL')

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return items
    return items.filter((item) => {
      const hay = `${item.runCode} ${item.summary} ${item.overallOutcome} ${item.evaluationScope} ${item.workOrderId ?? ''} ${item.serviceEntrySheetId ?? ''} ${item.invoiceId ?? ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [items, search])

  const columns = React.useMemo<ColumnDef<ServiceEvaluationHistoryItem, unknown>[]>(
    () => [
      {
        accessorKey: 'runCode',
        header: 'Run Code / Target',
        cell: ({ row }) => {
          const item = row.original
          const targetId = item.workOrderId ?? item.serviceEntrySheetId ?? item.invoiceId
          return (
            <div className="font-mono text-xs">
              <div className="font-semibold text-blue-700">{item.runCode}</div>
              <div className="text-[11px] text-slate-500">
                {scopeLabel(item.evaluationScope)}
                {targetId ? ` • ${targetId.slice(0, 8)}…` : ''}
              </div>
            </div>
          )
        },
      },
      {
        accessorKey: 'overallOutcome',
        header: 'Outcome',
        cell: ({ row }) => {
          const meta = outcomeBadgeMeta(row.original.overallOutcome)
          return <Badge variant={meta.variant}>{meta.label}</Badge>
        },
      },
      {
        accessorKey: 'evidenceCompletenessPct',
        header: 'Completeness',
        cell: ({ row }) => (
          <span className="font-mono text-xs tabular-nums">
            {formatDecimalPercent(row.original.evidenceCompletenessPct)}
          </span>
        ),
      },
      {
        accessorKey: 'recommendedPayable',
        header: 'Recommended Payable',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-medium text-emerald-700 tabular-nums">
            {formatDecimalAmount(row.original.recommendedPayable, row.original.currency)}
          </span>
        ),
      },
      {
        accessorKey: 'recommendedHold',
        header: 'Recommended Hold',
        cell: ({ row }) => (
          <span
            className={`font-mono text-xs font-semibold tabular-nums ${
              isDecimalNonZero(row.original.recommendedHold) ? 'text-red-700' : 'text-slate-600'
            }`}
          >
            {formatDecimalAmount(row.original.recommendedHold, row.original.currency)}
          </span>
        ),
      },
      {
        accessorKey: 'executedAt',
        header: 'Executed',
        cell: ({ row }) => (
          <span className="font-mono text-[11px] text-slate-600 whitespace-nowrap">
            {formatIsoTimestamp(row.original.executedAt)}
          </span>
        ),
      },
      {
        id: 'actions',
        header: '',
        cell: ({ row }) => (
          <Button
            variant="outline"
            size="sm"
            className="h-7 text-xs"
            onClick={(e) => {
              e.stopPropagation()
              onSelectEvaluation(row.original.evaluationId)
            }}
          >
            Inspect
          </Button>
        ),
      },
    ],
    [onSelectEvaluation]
  )

  if (isLoading && items.length === 0) {
    return <LoadingState variant="table" rows={6} />
  }

  if (error) {
    return <ErrorState error={error} onRetry={onRetry} />
  }

  if (total === 0 && !hasFilters) {
    return (
      <EmptyState
        title="No Services Assurance evaluations yet"
        description="Run a deterministic evaluation against a Work Order, Service Entry Sheet, or Invoice UUID to persist an authoritative assurance result."
        icon={<Layers className="h-5 w-5" />}
        action={
          <Button size="sm" onClick={onOpenRunDialog}>
            <Play className="h-3.5 w-3.5" />
            Run First Evaluation
          </Button>
        }
      />
    )
  }

  const pageStart = total === 0 ? 0 : offset + 1
  const pageEnd = Math.min(offset + items.length, total)
  const canPrev = offset > 0
  const canNext = offset + limit < total

  return (
    <div className="space-y-3">
      <DataTable
        columns={columns}
        data={filtered}
        pageSize={limit}
        onRowClick={(row) => onSelectEvaluation(row.evaluationId)}
        emptyTitle="No matching evaluations"
        emptyDescription="Adjust your scope filter or search query to inspect other persisted Services Assurance runs."
        emptyAction={
          hasFilters ? (
            <Button variant="outline" size="sm" onClick={onResetFilters}>
              Reset Filters
            </Button>
          ) : undefined
        }
        toolbar={
          <FilterBar
            searchValue={search}
            onSearchChange={onSearchChange}
            searchPlaceholder="Filter by run code, outcome, summary, or UUID…"
            hasActiveFilters={hasFilters}
            onResetFilters={onResetFilters}
          >
            <Select
              value={scopeFilter}
              onValueChange={(v) => onScopeChange(v as ServiceEvaluationScope | 'ALL')}
            >
              <SelectTrigger className="w-[190px]">
                <SelectValue placeholder="Evaluation Scope" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Scopes</SelectItem>
                <SelectItem value="SERVICE_WORK_ORDER">Work Order</SelectItem>
                <SelectItem value="SERVICE_ENTRY_SHEET">Entry Sheet</SelectItem>
                <SelectItem value="SERVICE_INVOICE">Service Invoice</SelectItem>
                <SelectItem value="SERVICE_PERIOD">Service Period</SelectItem>
              </SelectContent>
            </Select>
          </FilterBar>
        }
      />

      {total > 0 && (
        <div className="flex items-center justify-between text-xs text-slate-500 px-1">
          <span>
            Showing {pageStart}–{pageEnd} of {total} persisted evaluation(s)
          </span>
          <div className="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="sm"
              className="h-7 text-xs"
              disabled={!canPrev || isLoading}
              onClick={onPrevPage}
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              className="h-7 text-xs"
              disabled={!canNext || isLoading}
              onClick={onNextPage}
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}

export function ServicesAssurancePage() {
  const [activeTab, setActiveTab] = React.useState<'history' | 'workspace'>('history')
  const [scopeFilter, setScopeFilter] = React.useState<ServiceEvaluationScope | 'ALL'>('ALL')
  const [search, setSearch] = React.useState('')
  const [offset, setOffset] = React.useState(0)
  const [runDialogOpen, setRunDialogOpen] = React.useState(false)
  const [lastBanner, setLastBanner] = React.useState<string | null>(null)

  const [selectedEvaluation, setSelectedEvaluation] =
    React.useState<ServiceEvaluationResponse | null>(null)
  const [selectedEvaluationId, setSelectedEvaluationId] = React.useState<string | null>(null)
  const [detailLoading, setDetailLoading] = React.useState(false)
  const [detailError, setDetailError] = React.useState<ApiError | Error | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) =>
      servicesAssuranceApi
        .listEvaluations(
          {
            evaluationScope: scopeFilter,
            limit: PAGE_LIMIT,
            offset,
          },
          { signal }
        )
        .then((res) => res.data),
    [scopeFilter, offset]
  )

  const items = data?.items ?? []
  const total = data?.total ?? 0
  const headline = selectedEvaluation ?? items[0] ?? null
  const headlinePayable = selectedEvaluation
    ? selectedEvaluation.exposure?.supportedInvoiceAmount ?? null
    : items[0]?.recommendedPayable ?? null
  const headlineHold = selectedEvaluation
    ? selectedEvaluation.exposure?.totalRecommendedHold ?? null
    : items[0]?.recommendedHold ?? null

  const loadEvaluationDetail = React.useCallback(async (evaluationId: string) => {
    setSelectedEvaluationId(evaluationId)
    setActiveTab('workspace')
    setDetailLoading(true)
    setDetailError(null)
    try {
      const res = await servicesAssuranceApi.getEvaluation(evaluationId)
      setSelectedEvaluation(res.data)
    } catch (err) {
      setSelectedEvaluation(null)
      setDetailError(err instanceof Error ? err : new Error('Failed to load evaluation detail.'))
    } finally {
      setDetailLoading(false)
    }
  }, [])

  const handleEvaluated = React.useCallback(
    (evaluation: ServiceEvaluationResponse) => {
      setSelectedEvaluation(evaluation)
      setSelectedEvaluationId(evaluation.evaluationId)
      setDetailError(null)
      setDetailLoading(false)
      setActiveTab('workspace')
      setLastBanner(
        evaluation.reusedExistingRun
          ? `Evaluation ${evaluation.runCode} reused an identical persisted run (unchanged evidence & rule version ${evaluation.ruleVersion}).`
          : `Evaluation ${evaluation.runCode} completed (${evaluation.overallOutcome}) and persisted.`
      )
      setOffset(0)
      refetch()
    },
    [refetch]
  )

  return (
    <div>
      <PageHeader
        title="Services Assurance"
        description="Backend-authoritative verification of service work orders, entry sheets, contractual rate cards, SLA clocks, and service/mixed invoices."
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={refetch}
              disabled={isLoading}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
            <Button size="sm" onClick={() => setRunDialogOpen(true)}>
              <Play className="h-3.5 w-3.5" />
              Run Evaluation
            </Button>
          </>
        }
      />

      {lastBanner && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-md border border-blue-200 bg-blue-50/70 px-4 py-2.5 text-xs text-blue-900">
          <span>{lastBanner}</span>
          <button
            type="button"
            onClick={() => setLastBanner(null)}
            className="font-medium text-blue-700 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* KPI Cards: strictly backend-returned values (zero browser aggregation across rows) */}
      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Persisted Evaluations"
          value={isLoading && !data ? '…' : String(total)}
          subtitle={
            scopeFilter === 'ALL' ? 'Across all service scopes' : `Scope: ${scopeLabel(scopeFilter)}`
          }
          tone="blue"
          icon={<Layers className="h-4 w-4" />}
        />
        <KpiCard
          label={selectedEvaluation ? 'Selected Outcome' : 'Latest Outcome'}
          value={headline ? outcomeBadgeMeta(headline.overallOutcome).label : 'None'}
          subtitle={headline ? `${headline.runCode} • v${headline.ruleVersion}` : 'No evaluation loaded'}
          tone={
            !headline
              ? 'default'
              : headline.overallOutcome === 'COMPLIANT'
                ? 'emerald'
                : headline.overallOutcome === 'POTENTIAL_DISCREPANCY'
                  ? 'red'
                  : 'amber'
          }
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label={selectedEvaluation ? 'Selected Payable' : 'Latest Payable'}
          value={headline ? formatDecimalAmount(headlinePayable, headline.currency) : 'Unavailable'}
          subtitle={
            headline
              ? `Completeness: ${formatDecimalPercent(headline.evidenceCompletenessPct)}`
              : 'Select or run an evaluation'
          }
          tone="emerald"
          icon={<Clock className="h-4 w-4" />}
        />
        <KpiCard
          label={selectedEvaluation ? 'Selected Hold' : 'Latest Hold'}
          value={headline ? formatDecimalAmount(headlineHold, headline.currency) : 'Unavailable'}
          subtitle="Authoritative backend Decimal value"
          tone={headline && isDecimalNonZero(headlineHold) ? 'red' : 'default'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
      </div>

      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as 'history' | 'workspace')}>
        <TabsList>
          <TabsTrigger value="history">Evaluation History ({total})</TabsTrigger>
          <TabsTrigger value="workspace">
            Reconciliation Workspace
            {selectedEvaluation ? ` • ${selectedEvaluation.runCode}` : ''}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="history">
          <ServicesEvaluationHistoryView
            items={items}
            total={total}
            offset={offset}
            limit={PAGE_LIMIT}
            isLoading={isLoading}
            error={error}
            search={search}
            scopeFilter={scopeFilter}
            onSearchChange={setSearch}
            onScopeChange={(v) => {
              setScopeFilter(v)
              setOffset(0)
            }}
            onResetFilters={() => {
              setSearch('')
              setScopeFilter('ALL')
              setOffset(0)
            }}
            onRetry={refetch}
            onSelectEvaluation={loadEvaluationDetail}
            onOpenRunDialog={() => setRunDialogOpen(true)}
            onPrevPage={() => setOffset((o) => Math.max(0, o - PAGE_LIMIT))}
            onNextPage={() => setOffset((o) => o + PAGE_LIMIT)}
          />
        </TabsContent>

        <TabsContent value="workspace">
          <ServicesReconciliationWorkspace
            evaluation={selectedEvaluation}
            isLoading={detailLoading}
            error={detailError}
            onRetry={
              selectedEvaluationId
                ? () => {
                    void loadEvaluationDetail(selectedEvaluationId)
                  }
                : undefined
            }
            onOpenRunDialog={() => setRunDialogOpen(true)}
            onBackToHistory={() => setActiveTab('history')}
          />
        </TabsContent>
      </Tabs>

      <RunServiceEvaluationDialog
        open={runDialogOpen}
        onOpenChange={setRunDialogOpen}
        historyItems={items}
        onEvaluated={handleEvaluated}
      />
    </div>
  )
}
