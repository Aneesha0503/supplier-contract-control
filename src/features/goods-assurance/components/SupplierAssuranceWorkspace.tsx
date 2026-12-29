import * as React from 'react'
import {
  AlertTriangle,
  ClipboardCheck,
  Scale,
  ShieldCheck,
} from 'lucide-react'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { formatDateTime } from '@/domain/formatters'
import {
  supplierAssuranceEvalApi,
  type SupplierAssuranceEvaluationDTO,
} from '@/services/supplierAssuranceEvalApi'

function formatMoneyString(amount: string | null | undefined, currency?: string | null): string {
  if (!amount) return '—'
  return `${currency ? `${currency} ` : ''}${amount}`
}

export function SupplierAssuranceWorkspace() {
  const [history, setHistory] = React.useState<SupplierAssuranceEvaluationDTO[]>([])
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await supplierAssuranceEvalApi.listHistory()
      setHistory(res.data)
      if (res.data.length > 0 && !selectedId) {
        setSelectedId(res.data[0].evaluation_id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load supplier assurance evaluations.')
    } finally {
      setLoading(false)
    }
  }, [selectedId])

  React.useEffect(() => {
    void load()
  }, [load])

  const selected = React.useMemo(
    () => history.find((h) => h.evaluation_id === selectedId) ?? null,
    [history, selectedId]
  )

  if (loading) return <LoadingState variant="detail" />
  if (error) return <ErrorState error={new Error(error)} onRetry={() => void load()} />

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-blue-200 bg-blue-50/60 px-4 py-2.5 text-xs text-slate-700">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-blue-700 shrink-0" />
          <span>
            <strong>Read-Only Supplier Assurance Evaluation Engine:</strong> Deterministic Decimal-only verification
            across Contractual, Delivery, Quantity, Quality, Financial, and Email evidence. Proposed recovery amounts
            are advisory only and require human approval.
          </span>
        </div>
        <span className="rounded border border-blue-200 bg-white px-2 py-0.5 font-mono text-[11px] text-blue-800">
          Read-Only • No Auto-Cases
        </span>
      </div>

      {history.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-8 text-center">
          <Scale className="mx-auto h-8 w-8 text-slate-400" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">
            No Read-Only Supplier Assurance Evaluations Recorded Yet
          </h3>
          <p className="mt-1 text-xs text-slate-500 max-w-lg mx-auto">
            Evaluations run via <code className="font-mono">/api/v1/assurance/supplier-evaluations/evaluate/*</code> will
            appear here with full finding provenance, Decimal exposure breakdowns, and case-readiness recommendations.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-4 rounded-lg border border-slate-200 bg-white divide-y divide-slate-100 max-h-[560px] overflow-y-auto">
            {history.map((item) => {
              const active = item.evaluation_id === selectedId
              return (
                <button
                  key={item.evaluation_id}
                  type="button"
                  onClick={() => setSelectedId(item.evaluation_id)}
                  className={`w-full text-left px-3.5 py-3 cursor-pointer ${
                    active ? 'bg-blue-50/70' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-900">
                      {item.scope}: {item.target_identifier}
                    </span>
                    <StatusBadge status={item.overall_classification} />
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500 flex items-center justify-between">
                    <span>v{item.provenance.evaluation_version} • {item.findings.length} finding(s)</span>
                    <span className="font-mono">{item.highest_severity}</span>
                  </div>
                  <div className="mt-1 text-[11px] font-mono text-slate-700">
                    Confirmed Variance: {formatMoneyString(item.financial_summary.confirmed_variance, item.financial_summary.currency)}
                  </div>
                </button>
              )
            })}
          </div>

          <div className="lg:col-span-8 space-y-4">
            {selected && (
              <>
                {/* Quantity & Financial Breakdown */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="rounded-lg border border-slate-200 bg-white p-3.5 space-y-2 text-xs">
                    <div className="font-semibold text-slate-900">Quantity &amp; QMS Acceptance</div>
                    <div className="grid grid-cols-2 gap-1.5 font-mono text-[11px]">
                      <span>Ordered: {selected.quantity_summary.ordered_qty}</span>
                      <span>Delivered: {selected.quantity_summary.delivered_qty}</span>
                      <span className="text-emerald-700">QMS Accepted: {selected.quantity_summary.accepted_qty}</span>
                      <span className="text-red-700">QMS Rejected: {selected.quantity_summary.rejected_qty}</span>
                      <span className="text-amber-700">Quality Pending: {selected.quantity_summary.quality_pending_qty}</span>
                      <span>Invoiced: {selected.quantity_summary.invoiced_qty}</span>
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3.5 space-y-2 text-xs">
                    <div className="font-semibold text-slate-900">
                      Financial Exposure ({selected.financial_summary.currency ?? 'No Currency'})
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 font-mono text-[11px]">
                      <span>Total Invoiced: {selected.financial_summary.total_invoiced}</span>
                      <span>Credit/Debit Offset: {selected.financial_summary.credit_debit_offset}</span>
                      <span>Gross Exposure: {selected.financial_summary.gross_exposure}</span>
                      <span className="font-semibold text-red-700">
                        Confirmed Variance: {selected.financial_summary.confirmed_variance}
                      </span>
                      <span className="col-span-2 text-amber-800">
                        Proposed Recoverable (Unconfirmed — Requires Approval):{' '}
                        {selected.financial_summary.proposed_recoverable_amount}
                      </span>
                    </div>
                  </div>
                </div>

                {/* Case Readiness Advisory */}
                <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3.5 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900 flex items-center gap-1.5">
                      <ClipboardCheck className="h-4 w-4 text-amber-700" />
                      Case Readiness Recommendation: {selected.case_readiness.readiness_level}
                    </span>
                    <span className="font-mono text-[10px] text-amber-900">
                      Human Approval Required • Auto-Created Case: False
                    </span>
                  </div>
                  <p className="text-slate-700">{selected.case_readiness.rationale}</p>
                </div>

                {/* Findings List */}
                <div className="rounded-lg border border-slate-200 bg-white divide-y divide-slate-100">
                  <div className="px-3.5 py-2.5 bg-slate-50 text-xs font-semibold text-slate-900">
                    Deterministic Findings ({selected.findings.length}) • Evaluated{' '}
                    {formatDateTime(selected.provenance.evaluated_at_utc)}
                  </div>
                  {selected.findings.length === 0 ? (
                    <div className="p-4 text-xs text-emerald-700">
                      No contractual, delivery, quality, or financial deviations detected.
                    </div>
                  ) : (
                    selected.findings.map((f) => (
                      <div key={f.finding_id} className="p-3.5 space-y-1.5 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-semibold text-slate-900">{f.rule_id}</span>
                            <StatusBadge status={f.classification} />
                            <StatusBadge status={f.severity} />
                          </div>
                          {f.financial_exposure && (
                            <span className="font-mono font-semibold text-red-700">
                              Exposure: {formatMoneyString(f.financial_exposure, f.currency)}
                            </span>
                          )}
                        </div>
                        <p className="text-slate-800">{f.explanation}</p>
                        {f.missing_evidence.length > 0 && (
                          <div className="text-[11px] text-amber-800 flex items-center gap-1">
                            <AlertTriangle className="h-3 w-3 shrink-0" />
                            Missing evidence: {f.missing_evidence.join('; ')}
                          </div>
                        )}
                        {f.conflicting_evidence.length > 0 && (
                          <div className="text-[11px] text-orange-800">
                            Conflicting evidence: {f.conflicting_evidence.join('; ')}
                          </div>
                        )}
                        <div className="text-[11px] text-slate-500">
                          Recommended Action: {f.recommended_next_action}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
