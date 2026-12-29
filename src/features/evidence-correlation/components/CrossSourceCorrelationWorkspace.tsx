import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  GitBranch,
  History,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { formatDateTime } from '@/domain/formatters'
import {
  correlationEngineApi,
  type CorrelationState,
  type CrossSourceCorrelationRecordDTO,
} from '@/services/correlationEngineApi'

const STATE_BADGE_STYLE: Record<CorrelationState, string> = {
  VERIFIED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  AI_PROPOSED: 'bg-sky-50 text-sky-800 border-sky-200',
  PENDING_REVIEW: 'bg-amber-50 text-amber-800 border-amber-200',
  AMBIGUOUS: 'bg-orange-50 text-orange-800 border-orange-200',
  REJECTED: 'bg-red-50 text-red-800 border-red-200',
  REVOKED: 'bg-slate-100 text-slate-700 border-slate-300',
}

export function CrossSourceCorrelationWorkspace() {
  const { can } = useAuthRole()
  const canVerify = can('case:verify_evidence')
  const [filterState, setFilterState] = React.useState<CorrelationState | 'ALL'>('ALL')
  const [records, setRecords] = React.useState<CrossSourceCorrelationRecordDTO[]>([])
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [actionMsg, setActionMsg] = React.useState<string | null>(null)
  const [actionErr, setActionErr] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [reason, setReason] = React.useState('Verified matching source identifiers and evidence')

  const load = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await correlationEngineApi.listRelationships(
        filterState === 'ALL' ? undefined : { state: filterState }
      )
      setRecords(res.data)
      if (res.data.length > 0 && !selectedId) {
        setSelectedId(res.data[0].correlation_id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load cross-source correlations.')
    } finally {
      setLoading(false)
    }
  }, [filterState, selectedId])

  React.useEffect(() => {
    void load()
  }, [load])

  const selected = React.useMemo(
    () => records.find((r) => r.correlation_id === selectedId) ?? null,
    [records, selectedId]
  )

  const counts = React.useMemo(() => {
    const out: Record<string, number> = {
      VERIFIED: 0,
      AI_PROPOSED: 0,
      PENDING_REVIEW: 0,
      AMBIGUOUS: 0,
      REJECTED: 0,
      REVOKED: 0,
    }
    for (const r of records) {
      out[r.state] = (out[r.state] ?? 0) + 1
    }
    return out
  }, [records])

  const runAction = async (fn: () => Promise<unknown>, okText: string) => {
    setBusy(true)
    setActionErr(null)
    setActionMsg(null)
    try {
      await fn()
      setActionMsg(okText)
      await load()
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : 'Correlation action failed.')
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <LoadingState variant="detail" />
  if (error) return <ErrorState error={new Error(error)} onRetry={() => void load()} />

  return (
    <div className="space-y-4">
      {/* Governance Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-blue-200 bg-blue-50/60 px-4 py-2.5 text-xs text-slate-700">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-blue-700 shrink-0" />
          <span>
            <strong>Cross-Source Evidence Correlation Engine (26 Relationship Families):</strong> Clearly separates{' '}
            <strong className="text-emerald-800">VERIFIED</strong> from{' '}
            <strong className="text-sky-800">AI_PROPOSED</strong> and{' '}
            <strong className="text-orange-800">AMBIGUOUS</strong> links. No AI-proposed or ambiguous relationship is silently verified.
          </span>
        </div>
        <span className="rounded border border-blue-200 bg-white px-2 py-0.5 font-mono text-[11px] text-blue-800">
          Zero Live Ingestion
        </span>
      </div>

      {/* State Filter Pills */}
      <div className="flex flex-wrap items-center gap-2">
        {(['ALL', 'VERIFIED', 'AI_PROPOSED', 'PENDING_REVIEW', 'AMBIGUOUS', 'REJECTED', 'REVOKED'] as const).map(
          (st) => (
            <button
              key={st}
              type="button"
              onClick={() => setFilterState(st)}
              className={`rounded-md border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors ${
                filterState === st
                  ? 'border-blue-600 bg-blue-600 text-white'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {st} {st !== 'ALL' ? `(${counts[st] ?? 0})` : `(${records.length})`}
            </button>
          )
        )}
      </div>

      {actionErr && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3.5 py-2 text-xs text-red-800 flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>{actionErr}</span>
        </div>
      )}
      {actionMsg && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{actionMsg}</span>
        </div>
      )}

      {records.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-8 text-center">
          <GitBranch className="mx-auto h-8 w-8 text-slate-400" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">
            No Cross-Source Correlations Recorded Yet
          </h3>
          <p className="mt-1 text-xs text-slate-500 max-w-lg mx-auto">
            Correlated relationships across ApexERP, ApexDMS, ApexQMS, and ApexMail will appear here once normalized
            records are submitted to <code className="font-mono">/api/v1/correlation/correlate</code>. Live source ingestion has not started.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Left list */}
          <div className="lg:col-span-6 rounded-lg border border-slate-200 bg-white divide-y divide-slate-100 max-h-[540px] overflow-y-auto">
            {records.map((rec) => {
              const active = rec.correlation_id === selectedId
              return (
                <button
                  key={rec.correlation_id}
                  type="button"
                  onClick={() => setSelectedId(rec.correlation_id)}
                  className={`w-full text-left px-3.5 py-3 transition-colors cursor-pointer ${
                    active ? 'bg-blue-50/70' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-900">
                      {rec.relationship_type}
                    </span>
                    <span
                      className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold ${STATE_BADGE_STYLE[rec.state]}`}
                    >
                      {rec.state}
                    </span>
                  </div>
                  <div className="mt-1 text-xs text-slate-700">
                    <span className="font-mono">{rec.source_system}:{rec.source_record_id}</span>
                    <span className="mx-1.5 text-slate-400">↔</span>
                    <span className="font-mono">{rec.target_system}:{rec.target_record_id}</span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                    <span>
                      {rec.rule_id} • Score {Math.round(rec.score.final_score * 100)}%
                    </span>
                    {rec.conflicting_evidence.length > 0 && (
                      <span className="inline-flex items-center gap-1 text-amber-700 font-medium">
                        <AlertTriangle className="h-3 w-3" />
                        {rec.conflicting_evidence.length} conflict(s)
                      </span>
                    )}
                  </div>
                </button>
              )
            })}
          </div>

          {/* Right detail & actions */}
          <div className="lg:col-span-6 rounded-lg border border-slate-200 bg-white p-4 space-y-4">
            {selected ? (
              <>
                <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <div className="font-mono text-xs font-semibold text-slate-900">
                      {selected.relationship_type}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      {selected.source_entity_type} ({selected.source_record_id}) ↔{' '}
                      {selected.target_entity_type} ({selected.target_record_id})
                    </div>
                  </div>
                  <StatusBadge status={selected.state} />
                </div>

                {/* Score Explanation */}
                <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs space-y-1">
                  <div className="font-semibold text-slate-900">
                    Deterministic Score: {(selected.score.final_score * 100).toFixed(1)}% ({selected.rule_id} v{selected.rule_version})
                  </div>
                  <p className="text-[11px] text-slate-600">{selected.score.explanation}</p>
                </div>

                {/* Matching Evidence */}
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Matching Evidence ({selected.matching_evidence.length})
                  </div>
                  {selected.matching_evidence.map((ev, idx) => (
                    <div key={idx} className="rounded border border-emerald-200 bg-emerald-50/40 p-2 text-xs">
                      <div className="font-mono text-[11px] font-semibold text-emerald-900">
                        {ev.priority_tier} • {ev.source_field} = {ev.matched_value}
                      </div>
                      <div className="text-[11px] text-slate-700 mt-0.5">{ev.description}</div>
                    </div>
                  ))}
                </div>

                {/* Conflicting Evidence */}
                {selected.conflicting_evidence.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-700">
                      Conflicting Evidence ({selected.conflicting_evidence.length})
                    </div>
                    {selected.conflicting_evidence.map((cf, idx) => (
                      <div key={idx} className="rounded border border-amber-200 bg-amber-50 p-2 text-xs">
                        <div className="font-mono text-[11px] font-semibold text-amber-900">
                          {cf.conflict_code} ({cf.severity})
                        </div>
                        <div className="text-[11px] text-amber-900/90 mt-0.5">{cf.description}</div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Governance Actions */}
                {canVerify && (
                  <div className="space-y-2 border-t border-slate-100 pt-3">
                    <input
                      type="text"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      placeholder="Review/revocation reason (min 5 chars)..."
                      className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                    <div className="flex flex-wrap gap-2">
                      {(selected.state === 'AI_PROPOSED' ||
                        selected.state === 'PENDING_REVIEW' ||
                        selected.state === 'AMBIGUOUS') && (
                        <>
                          <Button
                            size="sm"
                            disabled={busy || reason.trim().length < 5}
                            onClick={() =>
                              void runAction(
                                () => correlationEngineApi.approve(selected.correlation_id, reason.trim()),
                                'Correlation approved and marked VERIFIED.'
                              )
                            }
                          >
                            <CheckCircle2 className="h-3.5 w-3.5 mr-1" />
                            Approve (Verify)
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busy || reason.trim().length < 5}
                            onClick={() =>
                              void runAction(
                                () => correlationEngineApi.reject(selected.correlation_id, reason.trim()),
                                'Correlation marked REJECTED.'
                              )
                            }
                          >
                            <XCircle className="h-3.5 w-3.5 mr-1 text-red-600" />
                            Reject
                          </Button>
                        </>
                      )}
                      {selected.state === 'VERIFIED' && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busy || reason.trim().length < 5}
                          onClick={() =>
                            void runAction(
                              () => correlationEngineApi.revoke(selected.correlation_id, reason.trim()),
                              'Verified correlation marked REVOKED.'
                            )
                          }
                        >
                          <RotateCcw className="h-3.5 w-3.5 mr-1 text-amber-700" />
                          Revoke Verification
                        </Button>
                      )}
                    </div>
                  </div>
                )}

                {/* Relationship History */}
                <div className="space-y-1.5 border-t border-slate-100 pt-3">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1">
                    <History className="h-3.5 w-3.5" />
                    Immutable Relationship History ({selected.history.length})
                  </div>
                  <div className="space-y-1">
                    {selected.history.map((h) => (
                      <div key={h.history_id} className="text-[11px] text-slate-600 flex flex-wrap justify-between gap-1">
                        <span>
                          <strong>{h.actor_name}</strong> ({h.actor_role}):{' '}
                          <span className="font-mono">
                            {h.previous_state ?? 'INITIAL'} → {h.new_state}
                          </span>{' '}
                          — {h.reason}
                        </span>
                        <span className="font-mono text-[10px] text-slate-400">
                          {formatDateTime(h.decided_at_utc)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <div className="text-xs text-slate-500">Select a correlation record to inspect evidence and history.</div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
