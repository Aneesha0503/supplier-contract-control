import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  GitBranch,
  History,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { EmptyState, ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import {
  contractKnowledgeApi,
  type AuthorityStatus,
  type ContractKnowledgeDTO,
  type ContractKnowledgeDetailDTO,
  type ContractObligationDTO,
} from '@/services/contractKnowledgeApi'

export function authorityBadgeClass(status: AuthorityStatus): string {
  switch (status) {
    case 'AUTHORITATIVE':
      return 'bg-emerald-50 text-emerald-800 border-emerald-200'
    case 'CONFLICTED':
      return 'bg-red-50 text-red-800 border-red-200'
    case 'PENDING_EXECUTION':
    case 'PENDING_EFFECTIVE_DATE':
    case 'PENDING_REVIEW':
      return 'bg-amber-50 text-amber-800 border-amber-200'
    case 'SUPERSEDED':
    case 'EXPIRED':
      return 'bg-slate-100 text-slate-700 border-slate-300'
    default:
      return 'bg-slate-50 text-slate-600 border-slate-200'
  }
}

export function isAuthoritativeStatus(status: AuthorityStatus): boolean {
  return status === 'AUTHORITATIVE'
}

export function ContractKnowledgeWorkspace() {
  const { can } = useAuthRole()
  const { notify } = useToast()

  const [contracts, setContracts] = React.useState<ContractKnowledgeDTO[]>([])
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [detail, setDetail] = React.useState<ContractKnowledgeDetailDTO | null>(null)
  const [selectedObligation, setSelectedObligation] = React.useState<ContractObligationDTO | null>(
    null
  )
  const [loadingList, setLoadingList] = React.useState(true)
  const [loadingDetail, setLoadingDetail] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const canApproveObligation = can('obligation:verify_activate')
  const canActivateObligation = can('obligation:verify_activate')
  const canResolveConflict = can('obligation:verify_activate')

  const loadContracts = React.useCallback(async () => {
    setLoadingList(true)
    setError(null)
    try {
      const res = await contractKnowledgeApi.listContracts()
      setContracts(res.data)
      if (res.data.length > 0 && !selectedId) {
        setSelectedId(res.data[0].contract_id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load Contract Knowledge register.')
    } finally {
      setLoadingList(false)
    }
  }, [selectedId])

  const loadDetail = React.useCallback(async (contractId: string) => {
    setLoadingDetail(true)
    setError(null)
    try {
      const res = await contractKnowledgeApi.getContractDetail(contractId)
      setDetail(res.data)
      setSelectedObligation((prev) => {
        if (!prev) return res.data.obligations[0] ?? null
        return (
          res.data.obligations.find((o) => o.obligation_id === prev.obligation_id) ??
          res.data.obligations[0] ??
          null
        )
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load contract knowledge details.')
    } finally {
      setLoadingDetail(false)
    }
  }, [])

  React.useEffect(() => {
    void loadContracts()
  }, [loadContracts])

  React.useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId)
    }
  }, [selectedId, loadDetail])

  const handleReviewObligation = async (
    obligationId: string,
    decision: 'APPROVE' | 'REJECT'
  ) => {
    setBusyId(obligationId)
    try {
      await contractKnowledgeApi.reviewObligation(obligationId, {
        decision,
        rationale:
          decision === 'APPROVE'
            ? 'Verified against executed contractual clause provenance.'
            : 'Rejected during human contract knowledge review.',
      })
      notify({
        tone: 'success',
        title: `Obligation ${decision === 'APPROVE' ? 'Approved' : 'Rejected'}`,
        description: 'Human review decision recorded in immutable transition history.',
      })
      if (selectedId) await loadDetail(selectedId)
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Obligation Review Blocked',
        description: err instanceof Error ? err.message : 'Unable to submit review decision.',
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleActivateObligation = async (obligationId: string) => {
    setBusyId(obligationId)
    try {
      await contractKnowledgeApi.transitionObligation(obligationId, {
        targetState: 'ACTIVE',
        reason: 'Activated after verifying authoritative executed contract and effective date.',
      })
      notify({
        tone: 'success',
        title: 'Obligation Activated',
        description: 'Obligation is now ACTIVE under authoritative contractual terms.',
      })
      if (selectedId) await loadDetail(selectedId)
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Activation Blocked',
        description: err instanceof Error ? err.message : 'Unable to activate obligation.',
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleResolveConflict = async (conflictId: string, winningEntityId: string) => {
    if (!selectedId) return
    setBusyId(conflictId)
    try {
      await contractKnowledgeApi.resolveConflict(selectedId, conflictId, {
        winningEntityId,
        resolutionRationale: 'Human legal & procurement precedence resolution recorded.',
      })
      notify({
        tone: 'success',
        title: 'Contractual Conflict Resolved',
        description: 'Precedence decision recorded in audit trail.',
      })
      await loadDetail(selectedId)
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Conflict Resolution Blocked',
        description: err instanceof Error ? err.message : 'Unable to resolve conflict.',
      })
    } finally {
      setBusyId(null)
    }
  }

  if (loadingList) {
    return <LoadingState variant="table" rows={5} />
  }

  if (error) {
    return <ErrorState error={new Error(error)} onRetry={loadContracts} />
  }

  if (contracts.length === 0) {
    return (
      <EmptyState
        icon={<Scale className="h-6 w-6" />}
        title="No Contract Knowledge Records Yet"
        description="Contract knowledge records appear here once contracts, versions, amendments, and extracted obligations are registered from governed enterprise sources. No fabricated contractual data is displayed."
        action={
          <Button variant="outline" size="sm" onClick={() => void loadContracts()}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Refresh Register
          </Button>
        }
      />
    )
  }

  const pendingObligations =
    detail?.obligations.filter((o) => o.lifecycle_state === 'PENDING_REVIEW') ?? []
  const openConflicts =
    detail?.conflicts.filter((c) => c.status === 'OPEN' || c.status === 'UNDER_REVIEW') ?? []

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-12">
        {/* 1. Contract Register */}
        <Card className="lg:col-span-4">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-base">Contract Knowledge Register</CardTitle>
                <CardDescription>
                  Authoritative vs. non-authoritative contract intelligence
                </CardDescription>
              </div>
              <Button variant="ghost" size="sm" onClick={() => void loadContracts()}>
                <RefreshCw className="h-3.5 w-3.5" />
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {contracts.map((c) => {
              const active = c.contract_id === selectedId
              return (
                <button
                  key={c.contract_id}
                  type="button"
                  onClick={() => setSelectedId(c.contract_id)}
                  className={`w-full rounded-lg border p-3 text-left transition ${
                    active
                      ? 'border-slate-900 bg-slate-50 shadow-sm'
                      : 'border-slate-200 bg-white hover:border-slate-300'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-900">
                      {c.contract_reference}
                    </span>
                    <Badge
                      variant="slate"
                      className={`text-[10px] ${authorityBadgeClass(c.authority_status)}`}
                    >
                      {c.authority_status}
                    </Badge>
                  </div>
                  <div className="mt-1 text-sm font-medium text-slate-900">{c.title}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                    <span>{c.contract_type}</span>
                    <span>•</span>
                    <span>Eff: {c.effective_date}</span>
                    <span>•</span>
                    <span>{c.source_system}</span>
                  </div>
                </button>
              )
            })}
          </CardContent>
        </Card>

        {/* 2. Contract Detail & Authority Workspace */}
        <div className="space-y-4 lg:col-span-8">
          {loadingDetail || !detail ? (
            <LoadingState variant="table" rows={4} />
          ) : (
            <>
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <CardTitle className="text-base">{detail.contract.title}</CardTitle>
                        <Badge
                          variant="slate"
                          className={authorityBadgeClass(detail.authority.overall_authority_status)}
                        >
                          {isAuthoritativeStatus(detail.authority.overall_authority_status) ? (
                            <ShieldCheck className="mr-1 h-3 w-3" />
                          ) : (
                            <ShieldAlert className="mr-1 h-3 w-3" />
                          )}
                          {detail.authority.overall_authority_status}
                        </Badge>
                      </div>
                      <CardDescription className="mt-1">
                        {detail.contract.contract_reference} • {detail.contract.contract_type} •
                        Effective {detail.contract.effective_date}
                        {detail.contract.expiry_date ? ` → ${detail.contract.expiry_date}` : ''} •
                        Source: {detail.contract.source_system} ({detail.contract.source_record_id})
                      </CardDescription>
                    </div>
                    <div className="flex gap-2 text-xs">
                      <Badge variant="slate">Pending Review: {pendingObligations.length}</Badge>
                      <Badge
                        variant="slate"
                        className={openConflicts.length > 0 ? 'border-red-300 text-red-700' : ''}
                      >
                        Open Conflicts: {openConflicts.length}
                      </Badge>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  {!isAuthoritativeStatus(detail.authority.overall_authority_status) && (
                    <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                      <div>
                        <span className="font-semibold">Non-Authoritative Contractual State:</span>{' '}
                        Terms below are{' '}
                        <span className="font-mono">{detail.authority.overall_authority_status}</span>{' '}
                        as of {detail.authority.as_of_date} and must not be treated as binding
                        assurance rules until executed, effective, and conflict-free.
                      </div>
                    </div>
                  )}

                  <div className="rounded-md border border-slate-200 bg-slate-50 p-3">
                    <div className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                      Deterministic Authority Resolution ({detail.authority.as_of_date})
                    </div>
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-slate-700">
                      {detail.authority.reasoning.map((r, idx) => (
                        <li key={idx}>{r}</li>
                      ))}
                    </ul>
                  </div>
                </CardContent>
              </Card>

              <Tabs defaultValue="obligations">
                <TabsList className="flex flex-wrap">
                  <TabsTrigger value="obligations">
                    Obligations ({detail.obligations.length})
                  </TabsTrigger>
                  <TabsTrigger value="versions">
                    Version Timeline ({detail.versions.length})
                  </TabsTrigger>
                  <TabsTrigger value="amendments">
                    Amendments ({detail.amendments.length})
                  </TabsTrigger>
                  <TabsTrigger value="clauses">
                    Clauses & Terms ({detail.clauses.length})
                  </TabsTrigger>
                  <TabsTrigger value="conflicts">
                    Conflicts ({detail.conflicts.length})
                  </TabsTrigger>
                  <TabsTrigger value="audit">
                    Audit History ({detail.auditHistory.length})
                  </TabsTrigger>
                </TabsList>

                {/* Obligations Register + Evidence & Human Review Panel */}
                <TabsContent value="obligations" className="space-y-3">
                  {!canApproveObligation && (
                    <PermissionNotice
                      actionLabel="approve or reject extracted obligations"
                      requiredRoles="VP Procurement, Procurement Lead, or Compliance Auditor"
                    />
                  )}
                  <div className="grid gap-3 md:grid-cols-2">
                    <div className="space-y-2">
                      {detail.obligations.length === 0 ? (
                        <EmptyState
                          icon={<FileText className="h-5 w-5" />}
                          title="No Obligations Registered"
                          description="No extracted or verified obligations exist for this contract."
                        />
                      ) : (
                        detail.obligations.map((o) => (
                          <div
                            key={o.obligation_id}
                            onClick={() => setSelectedObligation(o)}
                            className={`cursor-pointer rounded-lg border p-3 ${
                              selectedObligation?.obligation_id === o.obligation_id
                                ? 'border-slate-900 bg-slate-50'
                                : 'border-slate-200 bg-white'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <Badge variant="slate" className="text-[10px]">
                                {o.category}
                              </Badge>
                              <div className="flex gap-1">
                                <Badge variant="default" className="text-[10px]">
                                  {o.lifecycle_state}
                                </Badge>
                                <Badge
                                  variant="slate"
                                  className={`text-[10px] ${authorityBadgeClass(o.authority_status)}`}
                                >
                                  {o.authority_status}
                                </Badge>
                              </div>
                            </div>
                            <div className="mt-1.5 text-sm font-medium text-slate-900">{o.title}</div>
                            <div className="mt-1 text-xs text-slate-600">{o.expected_action}</div>
                          </div>
                        ))
                      )}
                    </div>

                    {/* Obligation Detail & Evidence Provenance Panel */}
                    <Card>
                      <CardHeader className="pb-2">
                        <CardTitle className="text-sm">Obligation Evidence & Review</CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3 text-xs">
                        {!selectedObligation ? (
                          <p className="text-slate-500">Select an obligation to inspect provenance.</p>
                        ) : (
                          <>
                            <div className="space-y-1">
                              <div className="font-semibold text-slate-900">
                                {selectedObligation.title}
                              </div>
                              <div className="text-slate-600">
                                Responsible: {selectedObligation.responsible_party} → Beneficiary:{' '}
                                {selectedObligation.beneficiary}
                              </div>
                              <div className="text-slate-600">
                                Origin: {selectedObligation.origin_type} • Severity:{' '}
                                {selectedObligation.severity} • Mandatory:{' '}
                                {selectedObligation.is_mandatory ? 'Yes' : 'No'}
                              </div>
                              {selectedObligation.superseded_by_obligation_id && (
                                <div className="text-amber-700">
                                  Superseded by: {selectedObligation.superseded_by_obligation_id}
                                </div>
                              )}
                            </div>

                            <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
                              <div className="font-semibold text-slate-700">Evidence Provenance</div>
                              {selectedObligation.provenance.length === 0 ? (
                                <div className="mt-1 text-slate-500">No provenance attached.</div>
                              ) : (
                                selectedObligation.provenance.map((p, idx) => (
                                  <div key={idx} className="mt-1 space-y-0.5 text-slate-700">
                                    <div>
                                      {p.source_system} / {p.source_record_id}
                                      {p.document_id ? ` • Doc: ${p.document_id}` : ''}
                                      {p.page ? ` • p.${p.page}` : ''}
                                      {p.paragraph ? ` §${p.paragraph}` : ''}
                                    </div>
                                    {p.excerpt && (
                                      <blockquote className="border-l-2 border-slate-300 pl-2 italic text-slate-600">
                                        "{p.excerpt}"
                                      </blockquote>
                                    )}
                                  </div>
                                ))
                              )}
                            </div>

                            {/* Authorized Human Review & Activation Actions */}
                            <div className="flex flex-wrap gap-2">
                              {selectedObligation.lifecycle_state === 'PENDING_REVIEW' &&
                                canApproveObligation && (
                                  <>
                                    <Button
                                      size="sm"
                                      disabled={busyId === selectedObligation.obligation_id}
                                      onClick={() =>
                                        void handleReviewObligation(
                                          selectedObligation.obligation_id,
                                          'APPROVE'
                                        )
                                      }
                                    >
                                      <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                                      Approve Obligation
                                    </Button>
                                    <Button
                                      size="sm"
                                      variant="outline"
                                      disabled={busyId === selectedObligation.obligation_id}
                                      onClick={() =>
                                        void handleReviewObligation(
                                          selectedObligation.obligation_id,
                                          'REJECT'
                                        )
                                      }
                                    >
                                      <XCircle className="mr-1 h-3.5 w-3.5" />
                                      Reject
                                    </Button>
                                  </>
                                )}
                              {selectedObligation.lifecycle_state === 'APPROVED' &&
                                canActivateObligation && (
                                  <Button
                                    size="sm"
                                    disabled={busyId === selectedObligation.obligation_id}
                                    onClick={() =>
                                      void handleActivateObligation(selectedObligation.obligation_id)
                                    }
                                  >
                                    <ShieldCheck className="mr-1 h-3.5 w-3.5" />
                                    Activate Obligation
                                  </Button>
                                )}
                            </div>
                          </>
                        )}
                      </CardContent>
                    </Card>
                  </div>
                </TabsContent>

                {/* Version Timeline */}
                <TabsContent value="versions" className="space-y-2">
                  {detail.versions.map((v) => (
                    <Card key={v.version_id}>
                      <CardContent className="flex flex-wrap items-center justify-between gap-2 p-3 text-xs">
                        <div>
                          <div className="flex items-center gap-2 font-semibold text-slate-900">
                            <GitBranch className="h-3.5 w-3.5" />
                            <span>
                              {v.version_number} (Seq #{v.sequence_number} — {v.version_kind})
                            </span>
                            {v.is_finalized && (
                              <Badge variant="default" className="text-[10px]">
                                Immutable Snapshot
                              </Badge>
                            )}
                          </div>
                          <div className="mt-1 text-slate-600">
                            Effective: {v.effective_date}
                            {v.expiry_date ? ` → ${v.expiry_date}` : ''} • Execution:{' '}
                            {v.execution_status}
                            {v.supersedes_version_id
                              ? ` • Supersedes: ${v.supersedes_version_id}`
                              : ''}
                          </div>
                        </div>
                        <Badge
                          variant="slate"
                          className={authorityBadgeClass(v.authority_status)}
                        >
                          {v.authority_status}
                        </Badge>
                      </CardContent>
                    </Card>
                  ))}
                </TabsContent>

                {/* Amendment History */}
                <TabsContent value="amendments" className="space-y-2">
                  {detail.amendments.length === 0 ? (
                    <EmptyState
                      icon={<Clock className="h-5 w-5" />}
                      title="No Amendments Recorded"
                      description="Draft, approved, executed, and effective amendments will appear here."
                    />
                  ) : (
                    detail.amendments.map((a) => (
                      <Card key={a.amendment_id}>
                        <CardContent className="space-y-1.5 p-3 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <div className="font-semibold text-slate-900">
                              {a.amendment_reference} (#{a.amendment_number}) — {a.title}
                            </div>
                            <div className="flex gap-1.5">
                              <Badge variant="default">{a.lifecycle_state}</Badge>
                              <Badge
                                variant="slate"
                                className={authorityBadgeClass(a.authority_status)}
                              >
                                {a.authority_status}
                              </Badge>
                            </div>
                          </div>
                          <div className="text-slate-600">
                            Effective: {a.effective_date} • Approval: {a.approval_status} •
                            Execution: {a.execution_status}
                            {a.changed_clauses.length > 0
                              ? ` • Clauses: ${a.changed_clauses.join(', ')}`
                              : ''}
                          </div>
                        </CardContent>
                      </Card>
                    ))
                  )}
                </TabsContent>

                {/* Clause & Term Viewer */}
                <TabsContent value="clauses" className="space-y-2">
                  {detail.clauses.length === 0 ? (
                    <EmptyState
                      icon={<FileText className="h-5 w-5" />}
                      title="No Structured Clauses Registered"
                      description="Extracted clauses preserve verbatim contractual text alongside normalized terms."
                    />
                  ) : (
                    detail.clauses.map((cls) => (
                      <Card key={cls.clause_id}>
                        <CardContent className="space-y-2 p-3 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <div className="font-semibold text-slate-900">
                              {cls.clause_ref} — {cls.clause_category}
                            </div>
                            <div className="flex gap-1.5">
                              {cls.is_ambiguous && (
                                <Badge variant="slate" className="border-amber-300 text-amber-800">
                                  Ambiguous — Manual Review Required
                                </Badge>
                              )}
                              <Badge
                                variant="slate"
                                className={authorityBadgeClass(cls.authority_status)}
                              >
                                {cls.authority_status}
                              </Badge>
                            </div>
                          </div>
                          <blockquote className="rounded border-l-2 border-slate-300 bg-slate-50 p-2 italic text-slate-700">
                            "{cls.original_clause_text}"
                          </blockquote>
                          {Object.keys(cls.normalized_terms).length > 0 && (
                            <div className="font-mono text-[11px] text-slate-700">
                              Normalized: {JSON.stringify(cls.normalized_terms)}
                            </div>
                          )}
                        </CardContent>
                      </Card>
                    ))
                  )}
                </TabsContent>

                {/* Conflict & Ambiguity Review */}
                <TabsContent value="conflicts" className="space-y-2">
                  {detail.conflicts.length === 0 ? (
                    <EmptyState
                      icon={<ShieldCheck className="h-5 w-5" />}
                      title="No Contractual Conflicts Detected"
                      description="Overlapping amendments or contradictory clauses are flagged here for human resolution."
                    />
                  ) : (
                    detail.conflicts.map((cnf) => (
                      <Card key={cnf.conflict_id} className="border-red-200">
                        <CardContent className="space-y-2 p-3 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <div className="font-semibold text-red-900">
                              {cnf.conflict_type} — {cnf.affected_clause_or_term}
                            </div>
                            <Badge variant="slate">{cnf.status}</Badge>
                          </div>
                          <p className="text-slate-700">{cnf.description}</p>
                          {cnf.status !== 'RESOLVED' && canResolveConflict && (
                            <div className="flex flex-wrap gap-2 pt-1">
                              {cnf.conflicting_entity_ids.map((eid) => (
                                <Button
                                  key={eid}
                                  size="sm"
                                  variant="outline"
                                  disabled={busyId === cnf.conflict_id}
                                  onClick={() => void handleResolveConflict(cnf.conflict_id, eid)}
                                >
                                  Select {eid} as Authoritative
                                </Button>
                              ))}
                            </div>
                          )}
                        </CardContent>
                      </Card>
                    ))
                  )}
                </TabsContent>

                {/* Audit History */}
                <TabsContent value="audit" className="space-y-1.5">
                  {detail.auditHistory.map((ev) => (
                    <div
                      key={ev.event_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white px-3 py-2 text-xs"
                    >
                      <div className="flex items-center gap-2">
                        <History className="h-3.5 w-3.5 text-slate-400" />
                        <span className="font-mono font-semibold text-slate-900">{ev.action}</span>
                        <span className="text-slate-500">
                          ({ev.entity_type} {ev.entity_id})
                        </span>
                      </div>
                      <div className="text-slate-500">
                        {ev.actor_role} • {ev.timestamp}
                      </div>
                    </div>
                  ))}
                </TabsContent>
              </Tabs>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
