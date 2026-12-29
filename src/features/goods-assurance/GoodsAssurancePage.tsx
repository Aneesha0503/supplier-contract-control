import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  DollarSign,
  Info,
  PackageCheck,
  Play,
  RefreshCw,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { KpiCard } from '@/components/shared/KpiCard'
import { FilterBar } from '@/components/shared/FilterBar'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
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
import { goodsAssuranceApi } from '@/services/goodsAssuranceApi'
import type {
  GoodsEvaluationHistoryItem,
  GoodsEvaluationResponse,
  GoodsEvaluationScope,
  GoodsOverallOutcome,
} from '@/types/goodsAssurance'
import { GoodsReconciliationWorkspace } from './components/GoodsReconciliationWorkspace'
import { RunGoodsEvaluationDialog } from './components/RunGoodsEvaluationDialog'
import { SupplierAssuranceWorkspace } from './components/SupplierAssuranceWorkspace'
import {
  formatDecimalAmount,
  formatDecimalPercent,
  formatIsoTimestamp,
  outcomeBadgeMeta,
  scopeLabel,
  type DispatchedGoodsEvaluation,
} from './utils/goodsDisplay'

const DEFAULT_LIMIT = 50
const LIMIT_OPTIONS: Record<string, number> = {
  '25': 25,
  '50': 50,
  '100': 100,
  '200': 200,
}

export function GoodsAssurancePage() {
  const { can } = useAuthRole()
  const canEvaluate = can('investigation:run_on_demand')

  const [activeTab, setActiveTab] = React.useState<'history' | 'workspace' | 'supplier-eval'>('history')
  const [scopeFilter, setScopeFilter] = React.useState<GoodsEvaluationScope | 'ALL'>('ALL')
  const [outcomeFilter, setOutcomeFilter] = React.useState<GoodsOverallOutcome | 'ALL'>('ALL')
  const [limit, setLimit] = React.useState<number>(DEFAULT_LIMIT)
  const [search, setSearch] = React.useState('')

  const [history, setHistory] = React.useState<GoodsEvaluationHistoryItem[]>([])
  const [isLoadingHistory, setIsLoadingHistory] = React.useState(true)
  const [historyError, setHistoryError] = React.useState<Error | null>(null)

  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [selectedEval, setSelectedEval] = React.useState<GoodsEvaluationResponse | null>(null)
  const [isLoadingDetail, setIsLoadingDetail] = React.useState(false)
  const [detailError, setDetailError] = React.useState<Error | null>(null)

  const [runDialogOpen, setRunDialogOpen] = React.useState(false)
  const [banner, setBanner] = React.useState<string | null>(null)

  const loadHistory = React.useCallback(
    async (signal?: AbortSignal) => {
      setIsLoadingHistory(true)
      setHistoryError(null)
      try {
        const res = await goodsAssuranceApi.listEvaluations(
          { evaluationScope: scopeFilter, limit },
          { signal }
        )
        setHistory(res.data)
      } catch (err) {
        if (signal?.aborted) return
        setHistoryError(err instanceof Error ? err : new Error(String(err)))
      } finally {
        if (!signal?.aborted) {
          setIsLoadingHistory(false)
        }
      }
    },
    [scopeFilter, limit]
  )

  const loadDetail = React.useCallback(async (evaluationId: string, signal?: AbortSignal) => {
    setIsLoadingDetail(true)
    setDetailError(null)
    try {
      const res = await goodsAssuranceApi.getEvaluation(evaluationId, { signal })
      setSelectedEval(res.data)
    } catch (err) {
      if (signal?.aborted) return
      setDetailError(err instanceof Error ? err : new Error(String(err)))
      setSelectedEval(null)
    } finally {
      if (!signal?.aborted) {
        setIsLoadingDetail(false)
      }
    }
  }, [])

  React.useEffect(() => {
    const controller = new AbortController()
    void loadHistory(controller.signal)
    return () => controller.abort()
  }, [loadHistory])

  React.useEffect(() => {
    if (!selectedId) return
    const controller = new AbortController()
    void loadDetail(selectedId, controller.signal)
    return () => controller.abort()
  }, [selectedId, loadDetail])

  // Auto-select the newest evaluation once history loads for KPI context
  React.useEffect(() => {
    if (!selectedId && history.length > 0) {
      setSelectedId(history[0].evaluationId)
    }
  }, [history, selectedId])

  const filteredHistory = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    return history.filter((item) => {
      if (outcomeFilter !== 'ALL' && item.overallOutcome !== outcomeFilter) return false
      if (!q) return true
      const hay = `${item.runCode} ${item.evaluationId} ${item.purchaseOrderId ?? ''} ${item.invoiceId ?? ''} ${item.summary}`.toLowerCase()
      return hay.includes(q)
    })
  }, [history, outcomeFilter, search])

  const selectedSummary = React.useMemo(
    () => history.find((h) => h.evaluationId === selectedId) ?? null,
    [history, selectedId]
  )

  const handleOpenEvaluation = (evaluationId: string) => {
    setSelectedId(evaluationId)
    setActiveTab('workspace')
  }

  const handleEvaluated = (result: DispatchedGoodsEvaluation) => {
    const ev = result.primaryEvaluation
    setSelectedEval(ev)
    setSelectedId(ev.evaluationId)
    setDetailError(null)
    setActiveTab('workspace')
    const extra =
      result.evaluatedInvoiceCount !== undefined
        ? ` (${result.evaluatedInvoiceCount} linked invoice(s) also evaluated)`
        : ''
    setBanner(
      `Evaluation ${ev.runCode} completed (${ev.overallOutcome}) and persisted${extra}.`
    )
    void loadHistory()
  }

  const selectedOutcomeMeta = selectedEval
    ? outcomeBadgeMeta(selectedEval.overallOutcome)
    : selectedSummary
      ? outcomeBadgeMeta(selectedSummary.overallOutcome)
      : null

  const payableDisplay = selectedEval?.exposure
    ? formatDecimalAmount(selectedEval.exposure.supportedPayable, selectedEval.currency)
    : selectedSummary
      ? formatDecimalAmount(selectedSummary.recommendedPayable, selectedSummary.currency)
      : '—'

  const holdDisplay = selectedEval?.exposure
    ? formatDecimalAmount(selectedEval.exposure.totalRecommendedHold, selectedEval.currency)
    : selectedSummary
      ? formatDecimalAmount(selectedSummary.recommendedHold, selectedSummary.currency)
      : '—'

  const completenessDisplay = selectedEval
    ? `Completeness: ${formatDecimalPercent(selectedEval.evidenceCompletenessPct)}`
    : selectedSummary
      ? `Completeness: ${formatDecimalPercent(selectedSummary.evidenceCompletenessPct)}`
      : 'Select an evaluation'

  return (
    <div className="space-y-5">
      <PageHeader
        title="Goods Assurance"
        description="Backend-authoritative 4-stage reconciliation (Contract → PO → GRN → QMS → Invoice → Payment) powered by deterministic Python Decimal rules."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                void loadHistory()
                if (selectedId) void loadDetail(selectedId)
              }}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button
              size="sm"
              onClick={() => setRunDialogOpen(true)}
              variant={canEvaluate ? 'default' : 'outline'}
            >
              <Play className="h-3.5 w-3.5" />
              Run Evaluation
            </Button>
          </div>
        }
      />

      {banner && (
        <div className="flex items-center justify-between gap-3 rounded-md border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-xs text-blue-900">
          <span>{banner}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-blue-700 hover:underline font-medium cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* KPI Strip — displays selected evaluation's authoritative backend values (zero client-side summing) */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Persisted Evaluations"
          value={String(history.length)}
          subtitle={`Showing up to ${limit} most recent`}
          icon={<PackageCheck className="h-4 w-4" />}
          tone="blue"
        />
        <KpiCard
          label="Selected Outcome"
          value={selectedOutcomeMeta ? selectedOutcomeMeta.label : '—'}
          subtitle={
            selectedEval
              ? `${selectedEval.runCode} • ${selectedEval.ruleVersion}`
              : selectedSummary
                ? `${selectedSummary.runCode} • ${selectedSummary.ruleVersion}`
                : 'No evaluation selected'
          }
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone={
            selectedOutcomeMeta?.variant === 'emerald'
              ? 'emerald'
              : selectedOutcomeMeta?.variant === 'red'
                ? 'red'
                : selectedOutcomeMeta?.variant === 'amber'
                  ? 'amber'
                  : 'default'
          }
        />
        <KpiCard
          label="Selected Payable"
          value={payableDisplay}
          subtitle={completenessDisplay}
          icon={<DollarSign className="h-4 w-4" />}
          tone="emerald"
        />
        <KpiCard
          label="Selected Hold"
          value={holdDisplay}
          subtitle="Authoritative backend Decimal value"
          icon={<AlertTriangle className="h-4 w-4" />}
          tone="amber"
        />
      </div>

      <Tabs
        value={activeTab}
        onValueChange={(v) => setActiveTab(v as 'history' | 'workspace' | 'supplier-eval')}
      >
        <TabsList>
          <TabsTrigger value="history">Evaluation History ({filteredHistory.length})</TabsTrigger>
          <TabsTrigger value="workspace">
            Reconciliation Workspace
            {selectedSummary ? ` • ${selectedSummary.runCode}` : ''}
          </TabsTrigger>
          <TabsTrigger value="supplier-eval">Supplier Assurance Evaluation (Read-Only)</TabsTrigger>
        </TabsList>

        <TabsContent value="supplier-eval" className="mt-4">
          <SupplierAssuranceWorkspace />
        </TabsContent>

        <TabsContent value="history" className="mt-4 space-y-4">
          <FilterBar
            searchValue={search}
            onSearchChange={setSearch}
            searchPlaceholder="Filter by run code, PO/Invoice UUID, or summary..."
            hasActiveFilters={Boolean(search || scopeFilter !== 'ALL' || outcomeFilter !== 'ALL')}
            onResetFilters={() => {
              setSearch('')
              setScopeFilter('ALL')
              setOutcomeFilter('ALL')
            }}
          >
            <Select
              value={scopeFilter}
              onValueChange={(v) => setScopeFilter(v as GoodsEvaluationScope | 'ALL')}
            >
              <SelectTrigger className="w-[180px] h-9 text-xs">
                <SelectValue placeholder="All Scopes" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Scopes</SelectItem>
                <SelectItem value="PURCHASE_ORDER">Purchase Order</SelectItem>
                <SelectItem value="INVOICE">Supplier Invoice</SelectItem>
                <SelectItem value="PO_INVOICES">PO + All Invoices</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={outcomeFilter}
              onValueChange={(v) => setOutcomeFilter(v as GoodsOverallOutcome | 'ALL')}
            >
              <SelectTrigger className="w-[190px] h-9 text-xs">
                <SelectValue placeholder="All Outcomes" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Outcomes</SelectItem>
                <SelectItem value="COMPLIANT">Compliant</SelectItem>
                <SelectItem value="POTENTIAL_DISCREPANCY">Potential Discrepancy</SelectItem>
                <SelectItem value="REVIEW_REQUIRED">Review Required</SelectItem>
                <SelectItem value="INSUFFICIENT_EVIDENCE">Insufficient Evidence</SelectItem>
              </SelectContent>
            </Select>

            <Select
              value={String(limit)}
              onValueChange={(v) => setLimit(LIMIT_OPTIONS[v] ?? DEFAULT_LIMIT)}
            >
              <SelectTrigger className="w-[120px] h-9 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="25">Limit 25</SelectItem>
                <SelectItem value="50">Limit 50</SelectItem>
                <SelectItem value="100">Limit 100</SelectItem>
                <SelectItem value="200">Limit 200</SelectItem>
              </SelectContent>
            </Select>
          </FilterBar>

          {isLoadingHistory ? (
            <LoadingState variant="table" />
          ) : historyError ? (
            <ErrorState error={historyError} onRetry={() => void loadHistory()} />
          ) : filteredHistory.length === 0 ? (
            <EmptyState
              icon={<PackageCheck className="h-5 w-5 text-slate-400" />}
              title="No Goods Assurance evaluations found"
              description={
                history.length === 0
                  ? 'No persisted Goods Assurance evaluations exist yet. Click "Run Evaluation" with a canonical Purchase Order or Supplier Invoice UUID.'
                  : 'No evaluations match the active search or filter criteria.'
              }
            />
          ) : (
            <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-4 py-2.5">Run Code / Scope</th>
                      <th className="px-4 py-2.5">Outcome</th>
                      <th className="px-4 py-2.5 text-right">Supported Payable</th>
                      <th className="px-4 py-2.5 text-right">Recommended Hold</th>
                      <th className="px-4 py-2.5 text-right">Completeness</th>
                      <th className="px-4 py-2.5">Executed</th>
                      <th className="px-4 py-2.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {filteredHistory.map((item) => {
                      const om = outcomeBadgeMeta(item.overallOutcome)
                      const isSelected = item.evaluationId === selectedId
                      return (
                        <tr
                          key={item.evaluationId}
                          onClick={() => handleOpenEvaluation(item.evaluationId)}
                          className={`cursor-pointer transition-colors ${
                            isSelected ? 'bg-blue-50/50' : 'hover:bg-slate-50'
                          }`}
                        >
                          <td className="px-4 py-2.5">
                            <div className="font-mono font-semibold text-slate-900">
                              {item.runCode}
                            </div>
                            <div className="text-[11px] text-slate-500">
                              {scopeLabel(item.evaluationScope)} • {item.ruleVersion}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <Badge variant={om.variant}>{om.label}</Badge>
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums text-emerald-700 font-semibold">
                            {formatDecimalAmount(item.recommendedPayable, item.currency)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums text-slate-800">
                            {formatDecimalAmount(item.recommendedHold, item.currency)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums text-slate-600">
                            {formatDecimalPercent(item.evidenceCompletenessPct)}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                            {formatIsoTimestamp(item.executedAt)}
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={(e) => {
                                e.stopPropagation()
                                handleOpenEvaluation(item.evaluationId)
                              }}
                            >
                              Inspect
                            </Button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <div className="flex items-center justify-between gap-2 border-t border-slate-100 bg-slate-50/60 px-4 py-2 text-[11px] text-slate-500">
                <span>
                  Showing {filteredHistory.length} of {history.length} loaded evaluation(s)
                </span>
                <span className="inline-flex items-center gap-1">
                  <Info className="h-3 w-3" />
                  Backend returns a flat list capped by limit (offset pagination not yet supported)
                </span>
              </div>
            </div>
          )}
        </TabsContent>

        <TabsContent value="workspace" className="mt-4">
          <GoodsReconciliationWorkspace
            evaluation={selectedEval}
            isLoading={isLoadingDetail}
            error={detailError}
            onRetry={() => {
              if (selectedId) void loadDetail(selectedId)
            }}
          />
        </TabsContent>
      </Tabs>

      <RunGoodsEvaluationDialog
        open={runDialogOpen}
        onOpenChange={setRunDialogOpen}
        historyItems={history}
        onEvaluated={handleEvaluated}
      />
    </div>
  )
}
