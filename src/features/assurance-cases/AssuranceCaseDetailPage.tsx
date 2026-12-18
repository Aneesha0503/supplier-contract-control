import * as React from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  AlertOctagon,
  CalendarClock,
  CheckCircle2,
  Circle,
  Clock,
  DollarSign,
  FileText,
  Scale,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { ConfirmActionDialog } from '@/components/shared/ConfirmActionDialog'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { useAsyncData } from '@/hooks/useAsyncData'
import { assuranceService } from '@/services/assuranceService'
import { assuranceEngineService } from '@/services/assuranceEngineService'
import { formatCurrency, formatDate, formatDateTime, formatPercent } from '@/domain/formatters'
import { CaseAiInvestigationTab } from './components/CaseAiInvestigationTab'
import { CaseEvidenceComparisonTab } from './components/CaseEvidenceComparisonTab'
import { CaseRecoveryBreakdownTab } from './components/CaseRecoveryBreakdownTab'
import { CaseClarificationsTab } from './components/CaseClarificationsTab'
import { CaseCapaTab } from './components/CaseCapaTab'
import type { CaseTimelineStage } from '@/types/extensions'

export function AssuranceCaseDetailPage() {
  const { caseId = '' } = useParams()
  const { user, can } = useAuthRole()
  const navigate = useNavigate()
  const { notify } = useToast()
  const [activeTab, setActiveTab] = React.useState('timeline')
  const [activeStageModal, setActiveStageModal] = React.useState<CaseTimelineStage | null>(null)
  const [reviewNote, setReviewNote] = React.useState('')
  const [submitting, setSubmitting] = React.useState(false)
  const [settlementModalOpen, setSettlementModalOpen] = React.useState(false)
  const [settlementRef, setSettlementRef] = React.useState('CM-SIM-2026-089')
  const [confirmCloseOpen, setConfirmCloseOpen] = React.useState(false)
  const [closingCase, setClosingCase] = React.useState(false)

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [detailRes, aiReport] = await Promise.all([
        assuranceService.getCaseDetail(caseId, signal),
        assuranceEngineService
          .getAiInvestigation(caseId, signal)
          .then((res) => res.data)
          .catch((err) => {
            if (err && typeof err === 'object' && 'status' in err && err.status === 404) {
              return null
            }
            throw err
          }),
      ])
      return {
        ...detailRes.data,
        aiReport,
      }
    },
    [caseId]
  )

  const handleRecordSettlement = async () => {
    if (!settlementRef.trim()) return
    setSubmitting(true)
    try {
      await assuranceEngineService.recordSimulatedSettlement(caseId, settlementRef.trim(), user.name)
      notify({
        tone: 'success',
        title: 'Simulated Settlement Recorded',
        description: `Settlement ${settlementRef.trim()} recorded and Closure Gate updated.`,
      })
      setSettlementModalOpen(false)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Settlement Failed',
        description: err instanceof Error ? err.message : 'Unable to record settlement.',
      })
    } finally {
      setSubmitting(false)
    }
  }

  const handleVerifiedClosure = async () => {
    setClosingCase(true)
    try {
      await assuranceEngineService.executeVerifiedClosure(caseId, user.name)
      notify({
        tone: 'success',
        title: 'Verified Case Closure Executed',
        description: 'All 4 mandatory closure gates satisfied and permanently recorded in Audit Trail.',
      })
      setConfirmCloseOpen(false)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Closure Blocked by Governance Gate',
        description: err instanceof Error ? err.message : 'Unable to close case.',
      })
    } finally {
      setClosingCase(false)
    }
  }

  const handleCompleteStage = async () => {
    if (!activeStageModal) return
    setSubmitting(true)
    try {
      await assuranceService.completeTimelineStage(caseId, activeStageModal.id, reviewNote)
      notify({
        tone: 'success',
        title: `Stage Completed: ${activeStageModal.stage}`,
        description: 'Timeline updated and logged to the immutable Audit Trail.',
      })
      setActiveStageModal(null)
      setReviewNote('')
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Unable to Update Timeline',
        description: err instanceof Error ? err.message : 'Unexpected error',
      })
    } finally {
      setSubmitting(false)
    }
  }

  if (isLoading && !data) {
    return (
      <div>
        <PageHeader
          title="Loading Assurance Case..."
          backTo={{ label: 'Back to Assurance Cases', to: '/assurance-cases' }}
        />
        <LoadingState variant="detail" />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div>
        <PageHeader
          title="Assurance Case Not Available"
          backTo={{ label: 'Back to Assurance Cases', to: '/assurance-cases' }}
        />
        <ErrorState error={error ?? new Error('Case not found')} onRetry={refetch} />
      </div>
    )
  }

  const {
    assuranceCase,
    timeline,
    progress,
    evidenceComparisons,
    recoveryBreakdown,
    clarifications,
    capas,
    closureGates,
    closureReadiness,
    linkedExceptions,
    linkedDocuments,
    aiReport,
  } = data

  return (
    <div>
      <PageHeader
        title={assuranceCase.title}
        description={`Evidence-backed supplier assurance dossier for ${assuranceCase.supplierName} (${assuranceCase.contractNumber}).`}
        backTo={{ label: 'Back to Assurance Cases', to: '/assurance-cases' }}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-800">
              {assuranceCase.caseNumber}
            </span>
            <StatusBadge
              status={
                assuranceCase.status === 'Draft Evidence Pack'
                  ? 'Potential Exception'
                  : assuranceCase.status === 'Supplier Disputed' ||
                      assuranceCase.status === 'Settlement Agreed' ||
                      assuranceCase.status === 'Closed - Recovered'
                    ? 'Confirmed Non-Compliance'
                    : 'Evidence Insufficient'
              }
            />
            <StatusBadge status={assuranceCase.severity} />
            <StatusBadge status={assuranceCase.status} />
          </div>
        }
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const params = new URLSearchParams({
                  prompt: `Review Assurance Case ${assuranceCase.caseNumber} (${assuranceCase.title}), supporting evidence, and recovery posture for ${assuranceCase.supplierName}.`,
                  agent: 'recovery-case',
                  entityType: 'case',
                  entityId: assuranceCase.id,
                  title: `Ask SCC: ${assuranceCase.caseNumber}`,
                })
                navigate(`/ai-assistant?${params.toString()}`)
              }}
            >
              <Sparkles className="h-3.5 w-3.5 text-blue-700" />
              Ask SCC
            </Button>
            <Button variant="outline" size="sm" asChild>
              <Link to={`/contracts/${assuranceCase.contractId}`}>Open Governing Contract</Link>
            </Button>
          </>
        }
      />

      {/* Case KPIs */}
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Commercial Claim Amount"
          value={formatCurrency(assuranceCase.claimAmountUsd)}
          subtitle={`Domain: ${assuranceCase.domain}`}
          tone="red"
          icon={<Scale className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Agreed Recovery"
          value={formatCurrency(assuranceCase.agreedRecoveryUsd)}
          subtitle={`Target resolution ${formatDate(assuranceCase.targetResolutionDate)}`}
          tone="emerald"
          icon={<DollarSign className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Investigation Progress"
          value={`${progress.completed} / ${progress.total} Stages`}
          subtitle={`${progress.completionPct}% complete${progress.blocked > 0 ? ` • ${progress.blocked} blocked` : ''}`}
          tone={progress.blocked > 0 ? 'amber' : 'blue'}
          icon={<ShieldCheck className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Current Active Stage"
          value={progress.currentStageName}
          subtitle={`Owner: ${assuranceCase.owner}`}
          tone="default"
          icon={<CalendarClock className="h-4.5 w-4.5" />}
        />
      </div>

      <Tabs value={activeTab} onValueChange={setActiveTab}>
        <TabsList>
          <TabsTrigger value="timeline">Investigation Timeline ({progress.completed}/8)</TabsTrigger>
          <TabsTrigger value="ai">AI Investigation</TabsTrigger>
          <TabsTrigger value="evidence">
            Evidence Comparison & Provenance ({evidenceComparisons.length})
          </TabsTrigger>
          <TabsTrigger value="recovery">Recovery Calculation</TabsTrigger>
          <TabsTrigger value="clarifications">
            Supplier Clarifications ({clarifications.length})
          </TabsTrigger>
          <TabsTrigger value="capa">Corrective Actions ({capas.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="timeline">
          <div className="grid gap-6 lg:grid-cols-12">
        {/* 8-Stage Investigation Timeline */}
        <Card className="lg:col-span-8">
          <CardHeader className="pb-4">
            <CardTitle>8-Stage Case Investigation Timeline</CardTitle>
            <CardDescription>
              Auditable lifecycle from automated exception detection through AI analysis, human review, supplier clarification, corrective action, recovery approval, and verified closure.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="relative space-y-5 border-l-2 border-slate-200 ml-3 pl-6">
              {timeline.map((stage) => {
                const iconEl =
                  stage.status === 'Completed' ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  ) : stage.status === 'Blocked' ? (
                    <AlertOctagon className="h-4 w-4 text-red-600" />
                  ) : stage.status === 'In Progress' ? (
                    <Clock className="h-4 w-4 text-blue-700" />
                  ) : (
                    <Circle className="h-3.5 w-3.5 text-slate-300" />
                  )

                const actionable = stage.status === 'In Progress' || stage.status === 'Blocked'

                return (
                  <li key={stage.id} className="relative">
                    <span className="absolute -left-[35px] top-0.5 flex h-6 w-6 items-center justify-center rounded-full border border-slate-200 bg-white">
                      {iconEl}
                    </span>

                    <div
                      className={`rounded-md border p-4 ${
                        stage.status === 'Blocked'
                          ? 'border-red-200 bg-red-50/30'
                          : stage.status === 'In Progress'
                            ? 'border-blue-200 bg-blue-50/30'
                            : 'border-slate-200 bg-white'
                      }`}
                    >
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-[11px] font-semibold text-slate-400">
                            0{stage.order}
                          </span>
                          <h3 className="text-sm font-semibold text-slate-900">{stage.stage}</h3>
                          <StatusBadge status={stage.status} />
                          {stage.confidencePct !== undefined && (
                            <Badge variant="blue">
                              {formatPercent(stage.confidencePct)} AI confidence
                            </Badge>
                          )}
                        </div>
                        <span className="font-mono text-[11px] text-slate-500 tabular-nums">
                          {stage.timestamp ? formatDateTime(stage.timestamp) : 'Pending'}
                        </span>
                      </div>

                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                        <span className="font-medium text-slate-700">{stage.actor}</span>
                        <span>•</span>
                        <span>{stage.actorType}</span>
                      </div>

                      <p className="mt-2 text-xs text-slate-700 leading-relaxed">{stage.summary}</p>

                      {stage.evidenceRefs.length > 0 && (
                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                          {stage.evidenceRefs.map((ref) => (
                            <span
                              key={ref}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[11px] text-slate-700"
                            >
                              <FileText className="h-3 w-3 text-slate-400" />
                              {ref}
                            </span>
                          ))}
                        </div>
                      )}

                      {actionable && (
                        <div className="mt-3 pt-2.5 border-t border-slate-200/70">
                          <Button
                            size="sm"
                            onClick={() => {
                              setActiveStageModal(stage)
                              setReviewNote(stage.summary)
                            }}
                          >
                            Record Outcome & Complete Stage
                          </Button>
                        </div>
                      )}
                    </div>
                  </li>
                )
              })}
            </ol>
          </CardContent>
        </Card>

        {/* Right Dossier Context Panel */}
        <div className="space-y-4 lg:col-span-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Case Control Metadata</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <DetailPropertyGrid
                columns={2}
                items={[
                  {
                    label: 'Supplier',
                    value: (
                      <Link
                        to={`/suppliers/${assuranceCase.supplierId}`}
                        className="text-blue-700 hover:underline"
                      >
                        {assuranceCase.supplierName}
                      </Link>
                    ),
                  },
                  {
                    label: 'Contract',
                    value: (
                      <Link
                        to={`/contracts/${assuranceCase.contractId}`}
                        className="font-mono text-xs text-blue-700 hover:underline"
                      >
                        {assuranceCase.contractNumber}
                      </Link>
                    ),
                  },
                  { label: 'Opened Date', value: formatDate(assuranceCase.openedDate) },
                  { label: 'Target Date', value: formatDate(assuranceCase.targetResolutionDate) },
                  { label: 'Case Owner', value: assuranceCase.owner },
                  { label: 'Evidence Artifacts', value: `${assuranceCase.evidenceCount} files` },
                ]}
              />

              <div className="border-t border-slate-100 pt-3">
                <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Cited Contractual Clauses
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {assuranceCase.clauseCitations.map((clause) => (
                    <Badge key={clause} variant="slate">
                      {clause}
                    </Badge>
                  ))}
                </div>
              </div>

              <div className="border-t border-slate-100 pt-3">
                <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Immediate Next Action
                </div>
                <p className="mt-1 text-xs text-slate-700 leading-relaxed">
                  {assuranceCase.nextAction}
                </p>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Linked Compliance Exceptions ({linkedExceptions.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {linkedExceptions.length === 0 ? (
                <p className="text-xs text-slate-500">No open exceptions linked to this dossier.</p>
              ) : (
                linkedExceptions.map((exc) => (
                  <div
                    key={exc.id}
                    className="rounded-md border border-slate-200 bg-slate-50/60 p-3 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-900">
                        {exc.exceptionCode}
                      </span>
                      <span className="text-xs font-semibold text-red-700 tabular-nums">
                        {formatCurrency(exc.financialImpactUsd)}
                      </span>
                    </div>
                    <p className="text-xs text-slate-700">{exc.title}</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between gap-2">
                <CardTitle>Verified Case Closure Gate</CardTitle>
                <Badge variant={closureReadiness.readyForVerifiedClosure ? 'emerald' : 'amber'}>
                  {closureReadiness.satisfied}/{closureReadiness.total} Ready
                </Badge>
              </div>
              <CardDescription>
                Mandatory evidence provenance, governance, CAPA, and settlement checks required for verified closure.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {closureGates.map((gate) => (
                <div
                  key={gate.id}
                  className={`flex items-start gap-2.5 rounded-md border p-2.5 text-xs ${
                    gate.satisfied
                      ? 'border-emerald-200 bg-emerald-50/40'
                      : 'border-slate-200 bg-slate-50/50'
                  }`}
                >
                  {gate.satisfied ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  ) : (
                    <Circle className="mt-0.5 h-4 w-4 shrink-0 text-slate-300" />
                  )}
                  <div className="min-w-0">
                    <div className="font-medium text-slate-900">{gate.label}</div>
                    <div className="mt-0.5 text-[11px] text-slate-500">
                      {gate.category} • {gate.reference}
                    </div>
                  </div>
                </div>
              ))}

              {assuranceCase.status !== 'Closed - Recovered' && (
                <div className="flex flex-col gap-2 border-t border-slate-100 pt-3">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!can('recovery:record_settlement')}
                    onClick={() => setSettlementModalOpen(true)}
                  >
                    Record Simulated Settlement
                  </Button>
                  <Button
                    size="sm"
                    disabled={
                      !closureReadiness.readyForVerifiedClosure || !can('case:verified_closure')
                    }
                    onClick={() => setConfirmCloseOpen(true)}
                  >
                    Execute Verified Case Closure
                  </Button>
                  {!closureReadiness.readyForVerifiedClosure && (
                    <p className="text-[11px] text-slate-500">
                      Verified Closure unlocks only when all 4 mandatory gates above are satisfied.
                    </p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Supporting Evidence ({linkedDocuments.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {linkedDocuments.slice(0, 5).map((doc) => (
                <div
                  key={doc.id}
                  className="flex items-start justify-between gap-2 rounded border border-slate-200 p-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-medium text-slate-900 truncate" title={doc.fileName}>
                      {doc.fileName}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {doc.category} • {doc.version}
                    </div>
                  </div>
                  <StatusBadge status={doc.verificationState} showDot={false} />
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
        </TabsContent>

        <TabsContent value="ai">
          <CaseAiInvestigationTab
            caseId={caseId}
            report={aiReport}
            onUpdated={refetch}
            onDraftSentToClarifications={() => setActiveTab('clarifications')}
          />
        </TabsContent>

        <TabsContent value="evidence">
          <CaseEvidenceComparisonTab
            caseId={caseId}
            items={evidenceComparisons}
            onUpdated={refetch}
          />
        </TabsContent>

        <TabsContent value="recovery">
          <CaseRecoveryBreakdownTab
            breakdown={recoveryBreakdown}
            agreedRecoveryUsd={assuranceCase.agreedRecoveryUsd}
          />
        </TabsContent>

        <TabsContent value="clarifications">
          <CaseClarificationsTab
            caseId={caseId}
            messages={clarifications}
            onUpdated={refetch}
          />
        </TabsContent>

        <TabsContent value="capa">
          <CaseCapaTab caseId={caseId} capas={capas} onUpdated={refetch} />
        </TabsContent>
      </Tabs>

      {/* Complete Stage Modal */}
      <Dialog open={!!activeStageModal} onOpenChange={(open) => !open && setActiveStageModal(null)}>
        <DialogContent className="max-w-lg">
          {activeStageModal && (
            <>
              <DialogHeader>
                <DialogTitle>Complete Stage: {activeStageModal.stage}</DialogTitle>
                <DialogDescription>
                  Record verified findings or commercial outcome before advancing {assuranceCase.caseNumber} to the next investigation stage.
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-2">
                <label htmlFor="stageNote" className="text-xs font-medium text-slate-700">
                  Audit Outcome & Review Summary
                </label>
                <Textarea
                  id="stageNote"
                  value={reviewNote}
                  onChange={(e) => setReviewNote(e.target.value)}
                  placeholder="Document verified commercial findings, supplier commitment, or approval reference..."
                />
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setActiveStageModal(null)}>
                  Cancel
                </Button>
                <Button onClick={handleCompleteStage} disabled={submitting}>
                  {submitting ? 'Recording...' : 'Confirm & Advance Timeline'}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Record Simulated Settlement Dialog */}
      <Dialog open={settlementModalOpen} onOpenChange={setSettlementModalOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Record Simulated Commercial Settlement</DialogTitle>
            <DialogDescription>
              Log a simulated credit note or AP invoice offset reference for {assuranceCase.caseNumber} ({formatCurrency(assuranceCase.claimAmountUsd)}).
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-2">
            <label htmlFor="settlementRefInput" className="text-xs font-medium text-slate-700">
              Credit Note / AP Offset Reference
            </label>
            <Input
              id="settlementRefInput"
              value={settlementRef}
              onChange={(e) => setSettlementRef(e.target.value)}
              placeholder="e.g. CM-SIM-2026-089"
            />
            <p className="text-[11px] text-slate-500">
              Simulated in Mock Mode. Live Mode validates posting against Oracle Fusion AP / Finance ledger.
            </p>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setSettlementModalOpen(false)}>
              Cancel
            </Button>
            <Button onClick={handleRecordSettlement} disabled={submitting || !settlementRef.trim()}>
              {submitting ? 'Recording...' : 'Confirm Settlement'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={confirmCloseOpen}
        onOpenChange={setConfirmCloseOpen}
        title="Execute Verified Case Closure?"
        description={`Permanently close ${assuranceCase.caseNumber} with all 4 mandatory closure gates satisfied.`}
        consequenceNote="Verified Closure locks the case dossier, marks all 8 investigation stages completed, and writes an immutable final audit record."
        confirmLabel="Confirm Verified Closure"
        isLoading={closingCase}
        onConfirm={handleVerifiedClosure}
      />
    </div>
  )
}
