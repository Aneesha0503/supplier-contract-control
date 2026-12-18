import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Bot,
  Briefcase,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  ExternalLink,
  FileSearch,
  Network,
  PanelRightOpen,
  Play,
  ShieldAlert,
  Sparkles,
} from 'lucide-react'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { Button } from '@/components/ui/button'
import { formatCurrency } from '@/domain/formatters'
import { usePlantScope } from '@/components/layout/AppShell'
import type { AiCitation, AiStructuredBlock } from '@/types/platformWorkspaces'

interface StructuredAiResponseCardProps {
  block: AiStructuredBlock
  onFollowUpClick: (question: string) => void
  onInspectCitation?: (citation: AiCitation) => void
  activeCitationId?: string | null
}

export function StructuredAiResponseCard({
  block,
  onFollowUpClick,
  onInspectCitation,
  activeCitationId,
}: StructuredAiResponseCardProps) {
  const navigate = useNavigate()
  const { openOnDemandInvestigation } = usePlantScope()
  const [evidenceExpanded, setEvidenceExpanded] = React.useState(true)
  const [traceExpanded, setTraceExpanded] = React.useState(false)

  return (
    <div className="mt-2.5 rounded-lg border border-slate-200 bg-white divide-y divide-slate-100 shadow-2xs">
      {/* Specialized SCC Agent Header & Controlled Tool-Access Trace */}
      {block.agentMeta && (
        <div className="bg-slate-900/[0.025] px-4 py-2 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-2 py-0.5 text-[11px] font-semibold text-white">
                <Bot className="h-3 w-3 text-blue-300" />
                {block.agentMeta.agentName}
              </span>
              <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                {block.agentMeta.routingMode}
              </span>
              <span className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
                Simulated Agentic Execution
              </span>
            </div>
            <button
              type="button"
              onClick={() => setTraceExpanded((prev) => !prev)}
              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:border-blue-300 hover:text-blue-700 cursor-pointer"
            >
              <Cpu className="h-3 w-3 text-blue-600" />
              Tool-Access Trace ({block.agentMeta.toolTrace.length})
              {traceExpanded ? (
                <ChevronUp className="h-3 w-3 text-slate-400" />
              ) : (
                <ChevronDown className="h-3 w-3 text-slate-400" />
              )}
            </button>
          </div>

          {traceExpanded && (
            <div className="rounded-md border border-slate-200 bg-white divide-y divide-slate-100">
              {block.agentMeta.toolTrace.map((step) => (
                <div
                  key={step.id}
                  className="flex flex-col gap-1 px-3 py-2 text-[11px] sm:flex-row sm:items-start sm:justify-between"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-slate-100 font-mono text-[10px] font-semibold text-slate-700">
                        {step.stepOrder}
                      </span>
                      <span className="font-mono text-[11px] font-semibold text-slate-900">
                        {step.toolName}
                      </span>
                      <span className="text-[10px] text-slate-400">•</span>
                      <span className="text-[10px] text-slate-500">{step.sourceSystem}</span>
                    </div>
                    <div className="text-slate-600 pl-5">{step.actionSummary}</div>
                    {step.recordRefs.length > 0 && (
                      <div className="flex flex-wrap gap-1 pl-5 pt-0.5">
                        {step.recordRefs.map((ref) => (
                          <span
                            key={ref}
                            className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                          >
                            {ref}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                  <span
                    className={`shrink-0 self-start rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      step.mode === 'Deterministic Rule'
                        ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                        : 'bg-blue-50 text-blue-700 border border-blue-200'
                    }`}
                  >
                    {step.mode}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Header: Status + Confidence + Evidence Completeness */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-50/70 px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={block.status} />
          <span className="text-[11px] font-medium text-slate-500">
            AI Confidence:{' '}
            <strong className="text-slate-800 tabular-nums">{block.confidencePct}%</strong>
          </span>
          <span className="text-slate-300">•</span>
          <span className="text-[11px] font-medium text-slate-500">
            Evidence Completeness:{' '}
            <strong className="text-slate-800 tabular-nums">
              {block.evidenceCompletenessPct}%
            </strong>
          </span>
        </div>
        <span className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
          Illustrative Demo Evidence • Deterministic Math
        </span>
      </div>

      {/* Supplier, Obligation & Financial Impact Summary Strip */}
      {(block.supplier || block.contract || block.financialImpact) && (
        <div className="grid gap-3 px-4 py-3 sm:grid-cols-3 bg-white">
          {block.supplier && (
            <div className="min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Supplier
              </div>
              <Link
                to={`/suppliers/${block.supplier.id}`}
                className="mt-0.5 block truncate text-xs font-semibold text-blue-700 hover:underline"
              >
                {block.supplier.name}
              </Link>
              <div className="text-[11px] text-slate-500 truncate">
                {block.supplier.code}
                {block.supplier.plant ? ` • ${block.supplier.plant}` : ''}
              </div>
            </div>
          )}

          {block.contract && (
            <div className="min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Contract & Obligation
              </div>
              <Link
                to={`/contracts/${block.contract.id}`}
                className="mt-0.5 block truncate font-mono text-xs font-semibold text-blue-700 hover:underline"
              >
                {block.contract.number} — {block.contract.obligationClause}
              </Link>
              <div className="text-[11px] text-slate-500 truncate">
                {block.contract.obligationTitle}
              </div>
            </div>
          )}

          {block.financialImpact && (
            <div className="min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {block.financialImpact.label}
              </div>
              <div className="mt-0.5 text-base font-bold text-red-700 tabular-nums">
                {formatCurrency(block.financialImpact.amountUsd)}
              </div>
              <div className="text-[11px] text-slate-500 leading-snug">
                {block.financialImpact.calculationNote}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Key Findings */}
      <div className="px-4 py-3">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
          Key Findings
        </div>
        <ul className="space-y-1.5">
          {block.keyFindings.map((finding, idx) => (
            <li key={idx} className="flex items-start gap-2 text-xs text-slate-800 leading-relaxed">
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
              <span>{finding}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Expected vs Actual Comparison Table */}
      {block.expectedVsActual.length > 0 && (
        <div className="px-4 py-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
            Expected vs. Actual Performance
          </div>
          <div className="overflow-x-auto rounded-md border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] font-medium text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-3 py-2">Record / Metric</th>
                  <th className="px-3 py-2">Contracted / Expected</th>
                  <th className="px-3 py-2">Observed / Invoiced</th>
                  <th className="px-3 py-2">Variance</th>
                  <th className="px-3 py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {block.expectedVsActual.map((row, idx) => (
                  <tr key={idx} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2 font-medium text-slate-900 whitespace-nowrap">
                      {row.label}
                    </td>
                    <td className="px-3 py-2 text-slate-600 tabular-nums">{row.expected}</td>
                    <td className="px-3 py-2 text-slate-800 tabular-nums">{row.actual}</td>
                    <td className="px-3 py-2 font-semibold text-slate-900 tabular-nums whitespace-nowrap">
                      {row.variance}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <StatusBadge status={row.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Expandable Evidence & Source Citations */}
      <div className="px-4 py-3">
        <button
          type="button"
          onClick={() => setEvidenceExpanded((prev) => !prev)}
          className="flex w-full items-center justify-between text-left cursor-pointer"
        >
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-600">
            <FileSearch className="h-3.5 w-3.5 text-blue-700" />
            Supporting Evidence & Source Citations ({block.citations.length})
          </span>
          {evidenceExpanded ? (
            <ChevronUp className="h-4 w-4 text-slate-400" />
          ) : (
            <ChevronDown className="h-4 w-4 text-slate-400" />
          )}
        </button>

        {evidenceExpanded && (
          <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
            {block.citations.map((cit) => {
              const isSelected = activeCitationId === cit.id
              return (
                <div
                  key={cit.id}
                  className={`flex flex-col justify-between rounded-md border p-2.5 text-xs transition-colors ${
                    isSelected
                      ? 'border-blue-500 bg-blue-50/60 ring-1 ring-blue-300'
                      : 'border-slate-200 bg-slate-50/60 hover:border-slate-300'
                  }`}
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-slate-900">
                        {cit.reference}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 text-[10px] font-medium ${
                          cit.verified ? 'text-emerald-700' : 'text-amber-700'
                        }`}
                      >
                        <CheckCircle2 className="h-3 w-3" />
                        {cit.verified ? cit.type : `${cit.type} (Unavailable)`}
                      </span>
                    </div>
                    <div className="mt-0.5 text-[10px] text-slate-500">{cit.sourceSystem}</div>
                    <p className="mt-1.5 text-[11px] text-slate-700 leading-relaxed">
                      {cit.excerpt}
                    </p>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-3">
                    {onInspectCitation && (
                      <button
                        type="button"
                        onClick={() => onInspectCitation(cit)}
                        className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-700 hover:underline cursor-pointer"
                      >
                        <PanelRightOpen className="h-3 w-3" />
                        {isSelected ? 'Inspecting Side-by-Side' : 'Inspect Side-by-Side'}
                      </button>
                    )}
                    {cit.route && (
                      <button
                        type="button"
                        onClick={() => navigate(cit.route!)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:text-slate-800 hover:underline cursor-pointer"
                      >
                        Open page
                        <ExternalLink className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* Recommended Next Action & Direct Platform Actions */}
      <div className="px-4 py-3 bg-slate-50/50 space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="text-xs text-slate-700">
            <span className="font-semibold text-slate-900">Recommended Action: </span>
            {block.recommendedAction}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {block.relatedRefs.caseId && (
            <Button
              size="sm"
              onClick={() => navigate(`/assurance-cases/${block.relatedRefs.caseId}`)}
            >
              <Briefcase className="h-3.5 w-3.5" />
              Open Case {block.relatedRefs.caseNumber}
            </Button>
          )}
          {block.relatedRefs.correlationChainId && (
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                navigate(`/evidence-correlation?chain=${block.relatedRefs.correlationChainId}`)
              }
            >
              <Network className="h-3.5 w-3.5" />
              View Evidence Correlation
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              openOnDemandInvestigation({
                supplierId: block.supplier?.id,
                contractId: block.contract?.id,
              })
            }
          >
            <Play className="h-3.5 w-3.5" />
            Initiate Investigation
          </Button>
        </div>

        {/* Follow-Up Question Suggestions */}
        {block.followUpQuestions.length > 0 && (
          <div className="pt-2 border-t border-slate-200/70">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5 flex items-center gap-1">
              <Sparkles className="h-3 w-3 text-blue-600" />
              Follow-Up Questions
            </div>
            <div className="flex flex-wrap gap-1.5">
              {block.followUpQuestions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => onFollowUpClick(q)}
                  className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-800 cursor-pointer transition-colors"
                >
                  <span>{q}</span>
                  <ArrowRight className="h-3 w-3 text-slate-400" />
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
