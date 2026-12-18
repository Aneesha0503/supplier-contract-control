import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  FileText,
  Fingerprint,
  Info,
  Mail,
  ShieldAlert,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { EmptyState, PendingProcessingBanner, PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { assuranceEngineService } from '@/services/assuranceEngineService'
import { assuranceService } from '@/services/assuranceService'
import { formatDateTime, formatPercent } from '@/domain/formatters'
import type { AiInvestigationReport } from '@/types/engine'

interface CaseAiInvestigationTabProps {
  caseId: string
  report: AiInvestigationReport | null
  onUpdated: () => void
  onDraftSentToClarifications: () => void
}

export function CaseAiInvestigationTab({
  caseId,
  report,
  onUpdated,
  onDraftSentToClarifications,
}: CaseAiInvestigationTabProps) {
  const { user, can, requiredRolesFor } = useAuthRole()
  const { notify } = useToast()
  const [running, setRunning] = React.useState(false)
  const [sendingDraft, setSendingDraft] = React.useState(false)

  const canRunAi = can('case:run_ai_investigation')

  const handleRunAi = async () => {
    setRunning(true)
    try {
      const res = await assuranceEngineService.runAiInvestigation(caseId, user.name)
      notify({
        tone: 'success',
        title: `AI Investigation Completed (${res.data.runCode})`,
        description: `Generated evidence-cited advisory synthesis (${formatPercent(res.data.confidencePct)} confidence).`,
      })
      onUpdated()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'AI Investigation Failed',
        description: err instanceof Error ? err.message : 'Unable to execute investigation.',
      })
    } finally {
      setRunning(false)
    }
  }

  const handleCopyDraftToClarifications = async () => {
    if (!report) return
    setSendingDraft(true)
    try {
      await assuranceService.addClarification(caseId, {
        direction: 'Outbound Request',
        subject: report.draftClarificationSubject,
        body: report.draftClarificationBody,
        responseDueDate: '2026-12-20',
      })
      notify({
        tone: 'success',
        title: 'Draft Logged to Supplier Clarifications',
        description: 'Human-reviewed draft added to the case communication thread.',
      })
      onUpdated()
      onDraftSentToClarifications()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Unable to Log Draft',
        description: err instanceof Error ? err.message : 'Unexpected error',
      })
    } finally {
      setSendingDraft(false)
    }
  }

  return (
    <div className="space-y-4">
      {/* Explicit AI Guardrails Notice */}
      <div className="flex flex-col gap-3 rounded-lg border border-blue-200 bg-blue-50/70 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5 text-xs text-blue-950">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
          <div>
            <div className="font-semibold">
              AI Investigation Workspace — Evidence-Grounded Advisory Only (Planned LangGraph Backend)
            </div>
            <p className="mt-0.5 text-blue-900/85">
              AI interprets contract clauses, retrieves linked evidence, identifies missing documents, and drafts supplier clarifications. It cannot modify deterministic financial exposure, confirm breaches, or authorize payments.
            </p>
          </div>
        </div>
        <Button size="sm" onClick={handleRunAi} disabled={!canRunAi || running} className="shrink-0">
          <Cpu className="h-3.5 w-3.5" />
          {running ? 'Running Graph...' : report ? 'Re-Run AI Investigation' : 'Run AI Investigation'}
        </Button>
      </div>

      {!canRunAi && (
        <PermissionNotice
          actionLabel="run an AI investigation"
          requiredRoles={requiredRolesFor('case:run_ai_investigation')}
        />
      )}

      {running && (
        <PendingProcessingBanner
          title="Running Multi-Step Investigation Workflow..."
          description="Retrieving verified contract clauses, cross-checking ERP/WMS/QMS evidence provenance, and assembling cited advisory findings."
        />
      )}

      {!report && !running ? (
        <EmptyState
          title="No AI investigation report generated yet"
          description="Run the LangGraph advisory investigation to synthesize clause interpretation, missing evidence checks, and draft supplier communications."
          icon={<Cpu className="h-5 w-5" />}
          action={
            <Button size="sm" onClick={handleRunAi} disabled={!canRunAi}>
              <Cpu className="h-3.5 w-3.5" />
              Run AI Investigation
            </Button>
          }
        />
      ) : report ? (
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-8">
            <Card>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <CardTitle>Investigation Synthesis</CardTitle>
                    <Badge variant="blue">{report.runCode}</Badge>
                    <Badge variant="emerald">{formatPercent(report.confidencePct)} confidence</Badge>
                    {report.isSimulatedAdvisory && <Badge variant="slate">Simulated Advisory</Badge>}
                  </div>
                  <span className="font-mono text-[11px] text-slate-500 tabular-nums">
                    {formatDateTime(report.executedAt)}
                  </span>
                </div>
                <CardDescription>{report.modelLabel}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4 text-xs text-slate-700 leading-relaxed">
                <div>
                  <div className="font-semibold text-slate-900 mb-1">Executive Summary</div>
                  <p>{report.executiveSummary}</p>
                </div>
                <div className="border-t border-slate-100 pt-3">
                  <div className="font-semibold text-slate-900 mb-1">Contract Clause Interpretation</div>
                  <p>{report.clauseInterpretation}</p>
                </div>
                <div className="border-t border-slate-100 pt-3">
                  <div className="font-semibold text-slate-900 mb-1">Discrepancy Explanation</div>
                  <p>{report.discrepancyExplanation}</p>
                </div>
              </CardContent>
            </Card>

            {/* Draft Supplier Clarification Email */}
            <Card>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="flex items-center gap-2">
                      <Mail className="h-4 w-4 text-blue-700" />
                      AI-Drafted Supplier Clarification Notice
                    </CardTitle>
                    <CardDescription>
                      Requires human review before transmitting to supplier via Clarifications tab.
                    </CardDescription>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={sendingDraft}
                    onClick={handleCopyDraftToClarifications}
                  >
                    {sendingDraft ? 'Logging...' : 'Send Draft to Clarifications Tab'}
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2 font-medium text-slate-900">
                  Subject: {report.draftClarificationSubject}
                </div>
                <pre className="whitespace-pre-wrap rounded border border-slate-200 bg-white p-3 font-sans text-xs text-slate-700 leading-relaxed">
                  {report.draftClarificationBody}
                </pre>
              </CardContent>
            </Card>
          </div>

          <div className="space-y-4 lg:col-span-4">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle>Evidence Provenance Citations ({report.citations.length})</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {report.citations.map((cit) => (
                  <div key={cit.id} className="rounded-md border border-slate-200 bg-slate-50/70 p-2.5 text-xs space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 font-semibold text-slate-900">
                        <FileText className="h-3 w-3 text-blue-700" />
                        {cit.sourceType}
                      </span>
                      <span className="inline-flex items-center gap-1 font-mono text-[10px] text-slate-500">
                        <Fingerprint className="h-3 w-3" />
                        {cit.provenanceHash}
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-blue-700">{cit.reference}</div>
                    <p className="text-[11px] text-slate-600">{cit.excerpt}</p>
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle>Missing Evidence & Next Steps</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Evidence Completeness Check
                  </div>
                  {report.missingEvidenceChecks.map((check) => (
                    <div key={check} className="flex items-start gap-1.5 text-slate-700">
                      {check.startsWith('Confirmed:') ? (
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                      ) : (
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                      )}
                      <span>{check}</span>
                    </div>
                  ))}
                </div>

                <div className="border-t border-slate-100 pt-3 space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Recommended Actions
                  </div>
                  {report.recommendedSteps.map((step) => (
                    <div key={step} className="flex items-start gap-1.5 text-slate-700">
                      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-700" />
                      <span>{step}</span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}
    </div>
  )
}
