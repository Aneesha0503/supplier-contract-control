import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Edit3,
  FileSearch,
  History,
  Scale,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { formatDateTime } from '@/domain/formatters'
import { extractionReviewApi } from '@/services/extractionReviewApi'
import type {
  EvidenceReferenceDTO,
  ExtractionRunDetailResponseDTO,
  PendingDocumentReviewSummaryDTO,
  PersistedExtractedFactDTO,
  PersistedObligationCandidateDTO,
} from '@/types/extractionReview'

function formatEvidenceLocation(ev?: EvidenceReferenceDTO | null): string {
  if (!ev) return 'No evidence reference'
  const parts: string[] = []
  if (ev.page_number != null) parts.push(`Page ${ev.page_number}`)
  if (ev.section_heading) parts.push(ev.section_heading)
  if (ev.table_index != null) {
    const cell =
      ev.row_index != null && ev.col_index != null
        ? `R${ev.row_index}C${ev.col_index}`
        : ev.row_index != null
          ? `Row ${ev.row_index}`
          : ''
    parts.push(`Table ${ev.table_index}${cell ? ` (${cell})` : ''}`)
  }
  if (ev.sheet_name) parts.push(`Sheet ${ev.sheet_name}${ev.cell_ref ? `!${ev.cell_ref}` : ''}`)
  if (ev.email_message_id) parts.push(`Email ${ev.email_message_id}`)
  return parts.length > 0 ? parts.join(' • ') : `Document ${ev.document_version}`
}

function renderHighlightedPreview(preview: string, excerpt?: string | null) {
  if (!excerpt || !excerpt.trim()) return <span>{preview}</span>
  const idx = preview.toLowerCase().indexOf(excerpt.trim().toLowerCase())
  if (idx === -1) return <span>{preview}</span>
  const before = preview.slice(0, idx)
  const match = preview.slice(idx, idx + excerpt.trim().length)
  const after = preview.slice(idx + excerpt.trim().length)
  return (
    <span>
      {before}
      <mark className="rounded bg-amber-200/80 px-0.5 font-medium text-slate-950">{match}</mark>
      {after}
    </span>
  )
}

export function ExtractionReviewWorkspace() {
  const [pending, setPending] = React.useState<PendingDocumentReviewSummaryDTO[]>([])
  const [selectedRunId, setSelectedRunId] = React.useState<string | null>(null)
  const [detail, setDetail] = React.useState<ExtractionRunDetailResponseDTO | null>(null)
  const [selectedFactId, setSelectedFactId] = React.useState<string | null>(null)
  const [loadingList, setLoadingList] = React.useState(true)
  const [loadingDetail, setLoadingDetail] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [actionError, setActionError] = React.useState<string | null>(null)
  const [actionSuccess, setActionSuccess] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  // Correction form state
  const [correctionValue, setCorrectionValue] = React.useState('')
  const [correctionReason, setCorrectionReason] = React.useState('')
  const [decisionReason, setDecisionReason] = React.useState('Verified against source document evidence')
  const [escalateReason, setEscalateReason] = React.useState('')

  const loadPending = React.useCallback(async () => {
    setLoadingList(true)
    setError(null)
    try {
      const res = await extractionReviewApi.listPendingDocuments()
      setPending(res.data)
      if (res.data.length > 0 && !selectedRunId) {
        setSelectedRunId(res.data[0].run_id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load pending extraction reviews.')
    } finally {
      setLoadingList(false)
    }
  }, [selectedRunId])

  const loadDetail = React.useCallback(async (runId: string) => {
    setLoadingDetail(true)
    setActionError(null)
    try {
      const res = await extractionReviewApi.getRunDetail(runId)
      setDetail(res.data)
      if (res.data.facts.length > 0) {
        setSelectedFactId((prev) =>
          prev && res.data.facts.some((f) => f.fact_id === prev) ? prev : res.data.facts[0].fact_id
        )
      } else {
        setSelectedFactId(null)
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to load extraction run details.')
    } finally {
      setLoadingDetail(false)
    }
  }, [])

  React.useEffect(() => {
    void loadPending()
  }, [loadPending])

  React.useEffect(() => {
    if (selectedRunId) {
      void loadDetail(selectedRunId)
    }
  }, [selectedRunId, loadDetail])

  const selectedFact: PersistedExtractedFactDTO | null = React.useMemo(() => {
    if (!detail || !selectedFactId) return null
    return detail.facts.find((f) => f.fact_id === selectedFactId) ?? null
  }, [detail, selectedFactId])

  const runAction = async (fn: () => Promise<unknown>, successMessage: string) => {
    setBusy(true)
    setActionError(null)
    setActionSuccess(null)
    try {
      await fn()
      setActionSuccess(successMessage)
      if (selectedRunId) {
        await loadDetail(selectedRunId)
      }
      await loadPending()
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Action failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleFactDecision = (fact: PersistedExtractedFactDTO, action: 'approve' | 'reject' | 'request') => {
    const reason = decisionReason.trim() || 'Reviewed against document evidence'
    if (action === 'approve') {
      void runAction(() => extractionReviewApi.approveFact(fact.fact_id, reason), `Approved '${fact.field_name}'.`)
    } else if (action === 'reject') {
      void runAction(() => extractionReviewApi.rejectFact(fact.fact_id, reason), `Rejected '${fact.field_name}'.`)
    } else {
      void runAction(
        () => extractionReviewApi.requestFactCorrection(fact.fact_id, reason),
        `Requested correction for '${fact.field_name}'.`
      )
    }
  }

  const handleSubmitCorrection = (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedFact || !correctionValue.trim() || correctionReason.trim().length < 3) return
    void runAction(
      () =>
        extractionReviewApi.submitCorrection(
          selectedFact.fact_id,
          correctionValue.trim(),
          correctionReason.trim()
        ),
      `Submitted non-destructive correction for '${selectedFact.field_name}' (pending independent approval).`
    ).then(() => {
      setCorrectionValue('')
      setCorrectionReason('')
    })
  }

  const handleObligationDecision = (
    ob: PersistedObligationCandidateDTO,
    decision: 'APPROVE' | 'REJECT' | 'ESCALATE' | 'PROMOTE'
  ) => {
    const reason = decisionReason.trim() || 'Contractual obligation review decision'
    void runAction(
      () => extractionReviewApi.decideObligation(ob.candidate_id, { decision, reason }),
      `Obligation '${ob.clause_reference ?? ob.category}' updated (${decision}).`
    )
  }

  if (loadingList) {
    return <LoadingState variant="detail" />
  }

  if (error) {
    return <ErrorState error={new Error(error)} onRetry={() => void loadPending()} />
  }

  return (
    <div className="space-y-4">
      {/* Governance Notice */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-blue-200 bg-blue-50/60 px-4 py-2.5 text-xs text-slate-700">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-blue-700 shrink-0" />
          <span>
            <strong>Human-in-the-Loop Extraction Review:</strong> Original AI-extracted values are immutable.
            Corrections require independent SoD approval, and contractual obligations remain non-authoritative until approved.
          </span>
        </div>
        <span className="rounded border border-blue-200 bg-white px-2 py-0.5 font-mono text-[11px] text-blue-800">
          PostgreSQL Persistence (Migration 0009)
        </span>
      </div>

      {actionError && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3.5 py-2 text-xs text-red-800 flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>{actionError}</span>
        </div>
      )}
      {actionSuccess && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {pending.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-8 text-center">
          <FileSearch className="mx-auto h-8 w-8 text-slate-400" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900">
            No Document Extractions Pending Review
          </h3>
          <p className="mt-1 text-xs text-slate-500 max-w-lg mx-auto">
            Extraction runs awaiting human verification will appear here once documents are processed by the
            Document Intelligence pipeline. Source-system ingestion has not started and Migration 0009 awaits approval.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Left Queue: Pending Documents */}
          <div className="lg:col-span-3 space-y-2">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 px-1">
              Pending Review Queue ({pending.length})
            </div>
            <div className="space-y-2">
              {pending.map((item) => {
                const active = item.run_id === selectedRunId
                return (
                  <button
                    key={item.run_id}
                    type="button"
                    onClick={() => setSelectedRunId(item.run_id)}
                    className={`w-full text-left rounded-lg border p-3 transition-colors cursor-pointer ${
                      active
                        ? 'border-blue-500 bg-blue-50/50 shadow-xs'
                        : 'border-slate-200 bg-white hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900 truncate">
                        {item.document_name}
                      </span>
                      <StatusBadge status={item.review_status} />
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <span className="font-mono">{item.classification_category}</span>
                      <span>•</span>
                      <span>{Math.round(item.mean_confidence * 100)}% conf</span>
                    </div>
                    <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-600">
                      <span>{item.pending_facts} / {item.total_facts} facts pending</span>
                      {item.obligation_candidates > 0 && (
                        <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
                          {item.obligation_candidates} obligations
                        </span>
                      )}
                    </div>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Center & Right: Side-by-Side Document Preview + Extracted Facts & Actions */}
          <div className="lg:col-span-9 space-y-4">
            {loadingDetail || !detail ? (
              <LoadingState variant="detail" />
            ) : (
              <>
                {/* Run Provenance Header (No storage_key or credentials) */}
                <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-semibold text-slate-900">
                          {detail.run.document_name}
                        </h3>
                        <StatusBadge status={detail.run.review_status} />
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-slate-500 font-mono">
                        <span>Version: {detail.run.document_version}</span>
                        <span>•</span>
                        <span>SHA-256: {detail.run.document_checksum.slice(0, 12)}…</span>
                        <span>•</span>
                        <span>Parser: {detail.run.parser_name} {detail.run.parser_version}</span>
                        <span>•</span>
                        <span>Model: {detail.run.model_name} ({detail.run.prompt_version})</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={escalateReason}
                        onChange={(e) => setEscalateReason(e.target.value)}
                        placeholder="Escalation reason (ambiguous clause)..."
                        className="rounded-md border border-slate-300 px-2.5 py-1 text-xs w-56"
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy || escalateReason.trim().length < 5}
                        onClick={() =>
                          void runAction(
                            () => extractionReviewApi.escalateRun(detail.run.run_id, escalateReason.trim()),
                            'Escalated extraction run for legal/contractual review.'
                          ).then(() => setEscalateReason(''))
                        }
                      >
                        <AlertTriangle className="h-3.5 w-3.5 mr-1 text-amber-600" />
                        Escalate Run
                      </Button>
                    </div>
                  </div>

                  {/* Document Preview with Highlighted Evidence */}
                  <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3">
                    <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1.5">
                      <span>Document Preview & Highlighted Evidence</span>
                      {selectedFact?.evidence && (
                        <span className="font-mono text-blue-700 normal-case">
                          {formatEvidenceLocation(selectedFact.evidence)} ({selectedFact.evidence.text_origin})
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-800 leading-relaxed whitespace-pre-wrap max-h-36 overflow-y-auto">
                      {detail.run.document_preview_excerpt
                        ? renderHighlightedPreview(
                            detail.run.document_preview_excerpt,
                            selectedFact?.evidence?.original_text
                          )
                        : selectedFact?.evidence?.original_text ?? 'No preview text available.'}
                    </p>
                  </div>
                </div>

                {/* Extracted Fields Table + Inline Inspector */}
                <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
                  <div className="xl:col-span-7 rounded-lg border border-slate-200 bg-white overflow-hidden">
                    <div className="border-b border-slate-200 bg-slate-50 px-3.5 py-2.5 flex items-center justify-between">
                      <span className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                        <ClipboardCheck className="h-4 w-4 text-blue-700" />
                        Extracted Fields ({detail.facts.length})
                      </span>
                      <span className="text-[11px] text-slate-500">
                        Click a field to inspect evidence & review
                      </span>
                    </div>
                    <div className="divide-y divide-slate-100 max-h-[420px] overflow-y-auto">
                      {detail.facts.map((fact) => {
                        const isSelected = fact.fact_id === selectedFactId
                        return (
                          <button
                            key={fact.fact_id}
                            type="button"
                            onClick={() => setSelectedFactId(fact.fact_id)}
                            className={`w-full text-left px-3.5 py-2.5 transition-colors cursor-pointer ${
                              isSelected ? 'bg-blue-50/70' : 'hover:bg-slate-50'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-xs font-semibold text-slate-900">
                                {fact.field_name}
                              </span>
                              <div className="flex items-center gap-1.5">
                                <span className="font-mono text-[10px] text-slate-500">
                                  {Math.round(fact.confidence * 100)}%
                                </span>
                                <StatusBadge status={fact.validation_status} />
                                <StatusBadge status={fact.reviewer_status} />
                              </div>
                            </div>
                            <div className="mt-1 grid grid-cols-2 gap-2 text-[11px]">
                              <div>
                                <span className="text-slate-400">Original: </span>
                                <span className="text-slate-700 font-medium">
                                  {fact.original_extracted_value ?? '—'}
                                </span>
                              </div>
                              <div>
                                <span className="text-slate-400">Normalized: </span>
                                <span className="text-slate-900 font-mono">
                                  {fact.original_normalized_value != null
                                    ? String(fact.original_normalized_value)
                                    : '—'}
                                </span>
                              </div>
                            </div>
                            {fact.active_correction_id && (
                              <div className="mt-1 text-[11px] text-emerald-700 font-medium">
                                Effective (Corrected): {String(fact.effective_value)}
                              </div>
                            )}
                            <div className="mt-1 text-[10px] text-slate-500">
                              {formatEvidenceLocation(fact.evidence)}
                            </div>
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  {/* Selected Field Action & Correction Panel */}
                  <div className="xl:col-span-5 rounded-lg border border-slate-200 bg-white p-3.5 space-y-3">
                    {selectedFact ? (
                      <>
                        <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                          <span className="font-mono text-xs font-semibold text-slate-900">
                            {selectedFact.field_name}
                          </span>
                          <StatusBadge status={selectedFact.reviewer_status} />
                        </div>

                        {selectedFact.evidence && (
                          <div className="rounded-md border border-blue-200 bg-blue-50/50 p-2.5 text-xs">
                            <div className="text-[10px] font-semibold uppercase text-blue-800">
                              Source Evidence ({formatEvidenceLocation(selectedFact.evidence)})
                            </div>
                            <p className="mt-1 text-slate-800 italic">
                              “{selectedFact.evidence.original_text}”
                            </p>
                          </div>
                        )}

                        <div className="space-y-2">
                          <label className="block text-[11px] font-medium text-slate-600">
                            Review Decision Note
                          </label>
                          <input
                            type="text"
                            value={decisionReason}
                            onChange={(e) => setDecisionReason(e.target.value)}
                            className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs"
                          />
                          <div className="flex flex-wrap gap-2">
                            <Button
                              size="sm"
                              disabled={busy}
                              onClick={() => handleFactDecision(selectedFact, 'approve')}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5 mr-1" />
                              Approve
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => handleFactDecision(selectedFact, 'request')}
                            >
                              <Edit3 className="h-3.5 w-3.5 mr-1" />
                              Request Correction
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => handleFactDecision(selectedFact, 'reject')}
                            >
                              <XCircle className="h-3.5 w-3.5 mr-1 text-red-600" />
                              Reject
                            </Button>
                          </div>
                        </div>

                        {/* Non-Destructive Correction Form */}
                        <form onSubmit={handleSubmitCorrection} className="space-y-2 border-t border-slate-100 pt-3">
                          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                            Submit Non-Destructive Correction
                          </div>
                          <input
                            type="text"
                            value={correctionValue}
                            onChange={(e) => setCorrectionValue(e.target.value)}
                            placeholder="Corrected value (original AI value stays immutable)..."
                            className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs"
                          />
                          <input
                            type="text"
                            value={correctionReason}
                            onChange={(e) => setCorrectionReason(e.target.value)}
                            placeholder="Reason for correction (required)..."
                            className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-xs"
                          />
                          <Button
                            type="submit"
                            size="sm"
                            variant="outline"
                            disabled={busy || !correctionValue.trim() || correctionReason.trim().length < 3}
                          >
                            Submit Correction for SoD Approval
                          </Button>
                        </form>
                      </>
                    ) : (
                      <div className="text-xs text-slate-500">Select an extracted field to review.</div>
                    )}
                  </div>
                </div>

                {/* Contract Obligation Candidates Review */}
                {detail.obligations.length > 0 && (
                  <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
                    <div className="border-b border-slate-200 bg-slate-50 px-3.5 py-2.5 flex items-center justify-between">
                      <span className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                        <Scale className="h-4 w-4 text-amber-700" />
                        Contract Obligation Candidates ({detail.obligations.length})
                      </span>
                      <span className="text-[11px] text-amber-800 font-medium">
                        Non-authoritative until human approval & independent promotion
                      </span>
                    </div>
                    <div className="divide-y divide-slate-100">
                      {detail.obligations.map((ob) => (
                        <div key={ob.candidate_id} className="p-3.5 flex flex-wrap items-start justify-between gap-3">
                          <div className="space-y-1 max-w-2xl">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-xs font-semibold text-slate-900">
                                {ob.clause_reference ?? ob.category}
                              </span>
                              <StatusBadge status={ob.review_status} />
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                                {ob.authority_status}
                              </span>
                            </div>
                            <p className="text-xs text-slate-800">{ob.summary}</p>
                            {ob.threshold_or_target && (
                              <div className="text-[11px] text-slate-600">
                                Target: <strong>{ob.threshold_or_target}</strong>
                                {ob.penalty_or_remedy ? ` • Remedy: ${ob.penalty_or_remedy}` : ''}
                              </div>
                            )}
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            <Button
                              size="sm"
                              disabled={busy}
                              onClick={() => handleObligationDecision(ob, 'APPROVE')}
                            >
                              Approve Candidate
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => handleObligationDecision(ob, 'PROMOTE')}
                            >
                              Promote
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => handleObligationDecision(ob, 'ESCALATE')}
                            >
                              Escalate
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => handleObligationDecision(ob, 'REJECT')}
                            >
                              Reject
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Review & Correction History */}
                <div className="rounded-lg border border-slate-200 bg-white p-3.5 space-y-2">
                  <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                    <History className="h-4 w-4 text-slate-600" />
                    Immutable Correction & Review History ({detail.corrections.length} corrections •{' '}
                    {detail.review_history.length} decisions)
                  </div>
                  {detail.corrections.length === 0 && detail.review_history.length === 0 ? (
                    <p className="text-xs text-slate-500">No review decisions or corrections recorded yet.</p>
                  ) : (
                    <div className="space-y-1.5 text-xs">
                      {detail.corrections.map((c) => (
                        <div
                          key={c.correction_id}
                          className="rounded border border-slate-200 bg-slate-50/70 px-3 py-2 flex flex-wrap items-center justify-between gap-2"
                        >
                          <div>
                            <span className="font-mono font-semibold">{c.field_name}</span>:{' '}
                            <span className="line-through text-slate-500">{String(c.original_value)}</span> →{' '}
                            <span className="font-semibold text-emerald-700">{String(c.corrected_value)}</span>
                            <span className="text-slate-500"> • {c.reason}</span>
                          </div>
                          <div className="flex items-center gap-2">
                            <StatusBadge status={c.approval_status} />
                            {c.approval_status === 'PENDING_APPROVAL' && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={busy}
                                onClick={() =>
                                  void runAction(
                                    () =>
                                      extractionReviewApi.decideCorrection(
                                        c.correction_id,
                                        'APPROVE',
                                        'Independently verified correction'
                                      ),
                                    `Approved correction for '${c.field_name}'.`
                                  )
                                }
                              >
                                Approve Correction
                              </Button>
                            )}
                          </div>
                        </div>
                      ))}
                      {detail.review_history.map((d) => (
                        <div
                          key={d.decision_id}
                          className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-1.5 text-[11px] text-slate-600"
                        >
                          <span>
                            <strong>{d.actor_name}</strong> ({d.actor_role}) • {d.target_type}{' '}
                            <span className="font-mono">{d.previous_status} → {d.new_status}</span>: {d.reason}
                          </span>
                          <span className="font-mono text-[10px] text-slate-400">
                            {formatDateTime(d.decided_at)} • {d.audit_reference}
                          </span>
                        </div>
                      ))}
                    </div>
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
