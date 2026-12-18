import * as React from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  Info,
  Link2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserPlus,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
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
import { StatusBadge } from '@/components/shared/StatusBadge'
import { EmptyState, ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { useAsyncData } from '@/hooks/useAsyncData'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { loadUnifiedMappingsWithNotice } from '@/features/integrations/utils/loadUnifiedMappingsWithNotice'
import { supplierService } from '@/services/supplierService'
import { formatDateTime } from '@/domain/formatters'
import type {
  MappingLifecycleAction,
  QuarantinedRecordDto,
  SourceSystemRecord,
  UnifiedMappingRecord,
} from '@/types/integrations'
import type { Supplier } from '@/types/supplier'

interface CandidateMatch {
  supplierId?: string
  supplierCode?: string
  legalName?: string
  matchReasons?: string[]
}

function extractCandidates(rec: QuarantinedRecordDto): CandidateMatch[] {
  const out: CandidateMatch[] = []
  for (const err of rec.validationErrors ?? []) {
    if (!err || typeof err !== 'object') continue
    const list = (err as { candidates?: unknown }).candidates
    if (Array.isArray(list)) {
      for (const c of list) {
        if (c && typeof c === 'object') {
          out.push(c as CandidateMatch)
        }
      }
    }
  }
  return out
}

interface SupplierIdentityQueueTabProps {
  onUpdated?: () => void
}

export function SupplierIdentityQueueTab({ onUpdated }: SupplierIdentityQueueTabProps) {
  const { can, requiredRolesFor } = useAuthRole()
  const { notify } = useToast()

  const [busyId, setBusyId] = React.useState<string | null>(null)
  const [inspectRecord, setInspectRecord] = React.useState<QuarantinedRecordDto | null>(null)
  const [linkTarget, setLinkTarget] = React.useState<QuarantinedRecordDto | null>(null)
  const [selectedSupplierId, setSelectedSupplierId] = React.useState('')
  const [resolutionNote, setResolutionNote] = React.useState('')

  const canReviewCandidates = can('supplier:review_identity_candidates')
  const canVerifyMapping = can('supplier:verify_mapping')
  const canCreateSupplier = can('supplier:create')
  const canManageExceptions = can('supplier:manage_integration_exceptions')
  const canEditMapping = can('mapping:edit')
  const canResolveQuarantine = can('mapping:resolve_quarantine')
  const canSync = can('integrations:sync')

  const { data, isLoading, error, refetch } = useAsyncData(async (signal) => {
    const [quarRes, srcRes, supRes] = await Promise.all([
      integrationsApi.listQuarantine({ status: 'ALL', limit: 200 }, { signal }),
      integrationsApi.listSources({ signal }),
      supplierService.list({}, signal),
    ])

    const unifiedResult = await loadUnifiedMappingsWithNotice(
      { entityType: 'SUPPLIER', limit: 200 },
      { signal, sources: srcRes.data }
    )

    const sourceMap = new Map<string, SourceSystemRecord>()
    srcRes.data.forEach((s) => sourceMap.set(s.id, s))

    const supplierQuarantines = quarRes.data.filter(
      (q) =>
        q.sourceEntityType.toUpperCase() === 'SUPPLIER' ||
        q.sourceEntityType.toUpperCase() === 'SUPPLIER_REF' ||
        q.quarantineReasonCode.toUpperCase().includes('SUPPLIER')
    )

    return {
      mappings: unifiedResult.mappings.items,
      unifiedEndpointError: unifiedResult.unifiedEndpointError,
      quarantines: supplierQuarantines,
      sourceMap,
      suppliers: supRes.data,
    }
  }, [])

  const openInspect = async (rec: QuarantinedRecordDto) => {
    setInspectRecord(rec)
    if (!rec.rawPayload) {
      try {
        const detail = await integrationsApi.getQuarantine(rec.id)
        setInspectRecord(detail.data)
      } catch {
        // Preserve already loaded summary if detail request fails
      }
    }
  }

  const handleMappingLifecycle = async (
    mapping: UnifiedMappingRecord,
    action: MappingLifecycleAction
  ) => {
    setBusyId(mapping.id)
    try {
      await integrationsApi.patchSupplierMapping(mapping.id, {
        action,
        note: `${action} executed via Supplier Identity Review Queue`,
        reason: action === 'DEACTIVATE' || action === 'DEPRECATE' ? `${action} via UI` : undefined,
      })
      notify({
        tone: 'success',
        title: `Mapping ${action} Applied`,
        description: `${mapping.externalEntityId} (${mapping.sourceSystemName ?? 'Source'}) updated and logged to Audit Trail.`,
      })
      refetch()
      onUpdated?.()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({
        tone: 'error',
        title: `Mapping ${action} Blocked`,
        description: `${norm.userMessage} (${norm.code})`,
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleQuarantineAction = async (
    rec: QuarantinedRecordDto,
    action:
      | 'MAP_PENDING_REPLAY'
      | 'CREATE_NEW_AND_REPLAY'
      | 'VERIFY_MAPPING_AND_REPLAY'
      | 'SUPPRESS',
    supplierIdArg?: string,
    noteArg?: string
  ) => {
    const note = (noteArg ?? '').trim() || `Resolved (${action}) via Supplier Identity Review Queue`
    setBusyId(rec.id)
    try {
      await integrationsApi.resolveQuarantine(rec.id, {
        action,
        resolvedSupplierId: action === 'MAP_PENDING_REPLAY' ? supplierIdArg || null : null,
        resolutionNote: note,
      })
      notify({
        tone: 'success',
        title: `Quarantine Updated (${action})`,
        description: `${rec.externalRecordId} updated cleanly.`,
      })
      setLinkTarget(null)
      setResolutionNote('')
      refetch()
      onUpdated?.()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({
        tone: 'error',
        title: 'Identity Action Failed',
        description: `${norm.userMessage} (${norm.code})`,
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleReplay = async (rec: QuarantinedRecordDto) => {
    setBusyId(rec.id)
    try {
      const res = await integrationsApi.replayQuarantine({
        recordIds: [rec.id],
        maxRecords: 1,
      })
      notify({
        tone: res.data.replayedCount > 0 ? 'success' : 'info',
        title: 'Quarantine Replay Executed',
        description: `Replayed: ${res.data.replayedCount}, still quarantined: ${res.data.stillQuarantinedCount}, skipped: ${res.data.skippedCount}.`,
      })
      refetch()
      onUpdated?.()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({
        tone: 'error',
        title: 'Replay Failed',
        description: `${norm.userMessage} (${norm.code})`,
      })
    } finally {
      setBusyId(null)
    }
  }

  if (isLoading) return <LoadingState variant="table" rows={5} />
  if (error || !data) {
    return <ErrorState error={error ?? new Error('Unable to load identity queue')} onRetry={refetch} />
  }

  const openQuarantines = data.quarantines.filter(
    (q) => q.resolutionStatus === 'OPEN' || q.resolutionStatus === 'MAPPED_PENDING_REPLAY'
  )

  return (
    <div className="space-y-6">
      {/* Critical Non-Auto-Merge Governance Banner */}
      <div className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
        <div className="space-y-1">
          <div className="font-semibold">
            Human Identity Governance & Segregation of Duties (D-1 / SoD Enforced)
          </div>
          <p className="text-amber-900/90">
            SCC never auto-merges suppliers based on normalized legal names, Tax IDs, or DUNS numbers. Candidate collisions remain quarantined until an authorized reviewer chooses whether to map to an existing candidate or authorize a distinct supplier record. Users cannot verify mappings they created.
          </p>
        </div>
      </div>

      {!canReviewCandidates && (
        <PermissionNotice
          actionLabel="review supplier identity candidates"
          requiredRoles={requiredRolesFor('supplier:review_identity_candidates')}
        />
      )}

      {/* Section 1: Quarantined Supplier Identity & Collision Queue */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle className="flex items-center gap-2 text-sm">
                <AlertTriangle className="h-4 w-4 text-amber-600" />
                Supplier Identity Collision & Quarantine Queue ({openQuarantines.length} Active / {data.quarantines.length} Total)
              </CardTitle>
              <CardDescription>
                Live records from <code>GET /api/v1/integrations/quarantine</code> requiring human identity resolution or replay.
              </CardDescription>
            </div>
            <Button variant="outline" size="sm" onClick={refetch}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Queue
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          {data.quarantines.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 className="h-5 w-5 text-emerald-600" />}
              title="No supplier identity conflicts or quarantines"
              description="All ingested supplier events have resolved cleanly without candidate collisions or unverified mappings."
            />
          ) : (
            data.quarantines.map((rec) => {
              const src = data.sourceMap.get(rec.sourceSystemId)
              const candidates = extractCandidates(rec)
              const isOpen = rec.resolutionStatus === 'OPEN'
              const isPendingReplay = rec.resolutionStatus === 'MAPPED_PENDING_REPLAY'
              const canCreateDistinct =
                canCreateSupplier &&
                canReviewCandidates &&
                rec.sourceEntityType.toUpperCase() === 'SUPPLIER' &&
                rec.quarantineReasonCode !== 'CONFLICTING_SUPPLIER_CODE' &&
                rec.quarantineReasonCode !== 'UNMAPPED_SUPPLIER_NON_AUTHORITATIVE'
              const isUnverifiedReason =
                rec.quarantineReasonCode === 'UNVERIFIED_SUPPLIER_MAPPING' ||
                rec.quarantineReasonCode === 'INACTIVE_SUPPLIER_MAPPING'

              return (
                <div
                  key={rec.id}
                  className="rounded-lg border border-slate-200 bg-white p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-900">
                          {rec.externalRecordId}
                        </span>
                        <Badge variant="slate">{rec.sourceEntityType}</Badge>
                        <Badge variant="amber">{rec.quarantineReasonCode}</Badge>
                        <StatusBadge status={rec.resolutionStatus} />
                      </div>
                      <div className="text-xs text-slate-600">
                        Source:{' '}
                        <strong className="text-slate-900">
                          {src ? `${src.name} (${src.systemCode})` : rec.sourceSystemId}
                        </strong>{' '}
                        • Detected {formatDateTime(rec.createdAt)}
                      </div>
                      <p className="text-xs text-slate-700">{rec.reasonDetail}</p>
                    </div>

                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void openInspect(rec)}
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Inspect Payload
                    </Button>
                  </div>

                  {/* Candidate Matches Display */}
                  {candidates.length > 0 && (
                    <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3 space-y-2">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Detected Candidate Matches (Not Auto-Merged)
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {candidates.map((cand, idx) => (
                          <div
                            key={`${cand.supplierId ?? idx}`}
                            className="flex items-center justify-between gap-2 rounded border border-slate-200 bg-white px-3 py-2 text-xs"
                          >
                            <div className="min-w-0">
                              <div className="font-semibold text-slate-900 truncate">
                                {cand.legalName ?? 'Candidate Supplier'}
                              </div>
                              <div className="font-mono text-[11px] text-slate-500">
                                {cand.supplierCode ?? cand.supplierId ?? '—'} • Match:{' '}
                                {(cand.matchReasons ?? []).join(', ') || 'Identifier'}
                              </div>
                            </div>
                            {isOpen && cand.supplierId && canResolveQuarantine && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={busyId === rec.id}
                                onClick={() => {
                                  setLinkTarget(rec)
                                  setSelectedSupplierId(cand.supplierId ?? '')
                                  setResolutionNote(
                                    `Human confirmed match to candidate ${cand.supplierCode ?? cand.supplierId}`
                                  )
                                }}
                              >
                                Link Candidate
                              </Button>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Actions */}
                  <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2.5">
                    {isOpen && canResolveQuarantine && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === rec.id}
                        onClick={() => {
                          setLinkTarget(rec)
                          setSelectedSupplierId(candidates[0]?.supplierId ?? '')
                          setResolutionNote('')
                        }}
                      >
                        <Link2 className="h-3.5 w-3.5" />
                        Map to Existing Supplier
                      </Button>
                    )}

                    {isOpen && canCreateDistinct && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === rec.id}
                        onClick={() =>
                          void handleQuarantineAction(
                            rec,
                            'CREATE_NEW_AND_REPLAY',
                            undefined,
                            'Authorized creation of distinct supplier entity (non-merge review)'
                          )
                        }
                      >
                        <UserPlus className="h-3.5 w-3.5" />
                        Authorize Distinct New Supplier
                      </Button>
                    )}

                    {isOpen && isUnverifiedReason && canVerifyMapping && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === rec.id}
                        onClick={() =>
                          void handleQuarantineAction(
                            rec,
                            'VERIFY_MAPPING_AND_REPLAY',
                            undefined,
                            'Verified external supplier mapping for replay'
                          )
                        }
                      >
                        <ShieldCheck className="h-3.5 w-3.5" />
                        Verify Mapping & Queue Replay
                      </Button>
                    )}

                    {isOpen && canResolveQuarantine && (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busyId === rec.id}
                        onClick={() =>
                          void handleQuarantineAction(
                            rec,
                            'SUPPRESS',
                            undefined,
                            'Suppressed duplicate or obsolete quarantine ticket'
                          )
                        }
                      >
                        Suppress
                      </Button>
                    )}

                    {isPendingReplay && canSync && (
                      <Button
                        size="sm"
                        disabled={busyId === rec.id}
                        onClick={() => void handleReplay(rec)}
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        {busyId === rec.id ? 'Replaying...' : 'Execute Bounded Replay'}
                      </Button>
                    )}
                  </div>
                </div>
              )
            })
          )}
        </CardContent>
      </Card>

      {/* Section 2: Supplier External Identity Mappings & SoD Lifecycle */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Link2 className="h-4 w-4 text-blue-700" />
            Supplier External Identity Mappings ({data.mappings.length})
          </CardTitle>
          <CardDescription>
            Live from <code>GET /api/v1/integrations/mappings/unified?entity_type=SUPPLIER</code>. Verification and Primary designation enforce backend SoD.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {data.unifiedEndpointError && (
            <div className="rounded-md border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
              <strong className="font-semibold">Unified Mapping Index Endpoint Unavailable:</strong>{' '}
              {data.unifiedEndpointError} Showing live records from{' '}
              <code>GET /api/v1/integrations/mappings</code>.
            </div>
          )}
          {data.mappings.length === 0 ? (
            <EmptyState
              icon={<Info className="h-5 w-5 text-slate-400" />}
              title="No supplier external mappings registered"
              description="Ingest an ERP supplier event or create a vendor mapping via Integrations Hub."
            />
          ) : (
            <div className="overflow-x-auto rounded-md border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-500">
                  <tr>
                    <th className="px-3.5 py-2.5">Canonical Supplier</th>
                    <th className="px-3.5 py-2.5">Source & External ID</th>
                    <th className="px-3.5 py-2.5">Verification</th>
                    <th className="px-3.5 py-2.5">Lifecycle</th>
                    <th className="px-3.5 py-2.5">Last Matched</th>
                    <th className="px-3.5 py-2.5 text-right">SoD Lifecycle Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.mappings.map((m) => {
                    const isBusy = busyId === m.id
                    return (
                      <tr key={m.id} className="hover:bg-slate-50">
                        <td className="px-3.5 py-2.5">
                          {m.canonicalEntityId ? (
                            <Link
                              to={`/suppliers/${m.canonicalEntityId}`}
                              className="font-semibold text-blue-700 hover:underline"
                            >
                              {m.canonicalName ?? m.canonicalCode}
                            </Link>
                          ) : (
                            <span className="font-semibold text-slate-900">
                              {m.canonicalName ?? '—'}
                            </span>
                          )}
                          <div className="font-mono text-[11px] text-slate-500">
                            {m.canonicalCode ?? '—'}
                          </div>
                        </td>
                        <td className="px-3.5 py-2.5">
                          <div className="font-mono font-semibold text-slate-900">
                            {m.externalEntityId}
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {m.sourceSystemName ?? m.sourceSystemCode ?? 'External Source'}
                            {m.isPrimarySource && (
                              <span className="ml-1.5 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                                PRIMARY
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-3.5 py-2.5">
                          <StatusBadge status={m.verified ? 'VERIFIED' : 'UNVERIFIED'} />
                        </td>
                        <td className="px-3.5 py-2.5">
                          <StatusBadge status={m.mappingStatus} />
                        </td>
                        <td className="px-3.5 py-2.5 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                          {formatDateTime(m.lastMatchedAt)}
                        </td>
                        <td className="px-3.5 py-2.5 text-right">
                          <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                            {!m.verified && canVerifyMapping && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isBusy}
                                onClick={() => void handleMappingLifecycle(m, 'VERIFY')}
                                className="h-7 text-[11px]"
                              >
                                Verify
                              </Button>
                            )}
                            {m.verified &&
                              m.mappingStatus === 'ACTIVE' &&
                              !m.isPrimarySource &&
                              (canVerifyMapping || canEditMapping) && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={isBusy}
                                  onClick={() => void handleMappingLifecycle(m, 'SET_PRIMARY')}
                                  className="h-7 text-[11px]"
                                >
                                  Set Primary
                                </Button>
                              )}
                            {m.mappingStatus === 'ACTIVE' &&
                              (canManageExceptions || canEditMapping || canVerifyMapping) && (
                                <>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    disabled={isBusy}
                                    onClick={() => void handleMappingLifecycle(m, 'DEPRECATE')}
                                    className="h-7 text-[11px] text-amber-700 hover:bg-amber-50"
                                  >
                                    Deprecate
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    disabled={isBusy}
                                    onClick={() => void handleMappingLifecycle(m, 'DEACTIVATE')}
                                    className="h-7 text-[11px] text-red-700 hover:bg-red-50"
                                  >
                                    Deactivate
                                  </Button>
                                </>
                              )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Link to Existing Supplier Dialog */}
      <Dialog open={!!linkTarget} onOpenChange={(o) => !o && setLinkTarget(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Map Quarantined Record to Canonical Supplier</DialogTitle>
            <DialogDescription>
              Select an existing supplier in PostgreSQL for {linkTarget?.externalRecordId}. Existing mappings to a different supplier are blocked from silent reassignment.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <Select value={selectedSupplierId} onValueChange={setSelectedSupplierId}>
              <SelectTrigger>
                <SelectValue placeholder="Choose canonical supplier..." />
              </SelectTrigger>
              <SelectContent>
                {data.suppliers.map((s: Supplier) => (
                  <SelectItem key={s.id} value={s.id}>
                    {s.legalName} ({s.code})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Input
              value={resolutionNote}
              onChange={(e) => setResolutionNote(e.target.value)}
              placeholder="Audit resolution note (min 3 chars)..."
              className="text-xs"
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setLinkTarget(null)}>
              Cancel
            </Button>
            <Button
              disabled={
                !selectedSupplierId ||
                resolutionNote.trim().length < 3 ||
                (linkTarget ? busyId === linkTarget.id : false)
              }
              onClick={() =>
                linkTarget &&
                void handleQuarantineAction(
                  linkTarget,
                  'MAP_PENDING_REPLAY',
                  selectedSupplierId,
                  resolutionNote
                )
              }
            >
              Confirm Mapping
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Payload & Provenance Inspector Dialog */}
      <Dialog open={!!inspectRecord} onOpenChange={(o) => !o && setInspectRecord(null)}>
        <DialogContent className="max-w-2xl">
          {inspectRecord && (
            <>
              <DialogHeader>
                <DialogTitle className="font-mono text-sm">
                  Quarantine Payload — {inspectRecord.externalRecordId}
                </DialogTitle>
                <DialogDescription>
                  {inspectRecord.quarantineReasonCode} • {inspectRecord.reasonDetail}
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-3 text-xs">
                <div className="rounded-md border border-slate-200 bg-slate-950 p-3 text-slate-100 font-mono text-[11px] max-h-72 overflow-auto">
                  <pre>
                    {JSON.stringify(
                      inspectRecord.rawPayload ?? { validationErrors: inspectRecord.validationErrors },
                      null,
                      2
                    )}
                  </pre>
                </div>
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setInspectRecord(null)}>
                  Close
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
