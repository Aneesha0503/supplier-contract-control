import * as React from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Database,
  ExternalLink,
  Eye,
  FolderOpen,
  Info,
  Link2,
  Mail,
  Plug,
  Plus,
  RefreshCw,
  ServerCrash,
  ShieldCheck,
  UserPlus,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { EmptyState, ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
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
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { useAsyncData } from '@/hooks/useAsyncData'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { IntegrationCatalogTab } from './components/IntegrationCatalogTab'
import { loadUnifiedMappingsWithNotice } from './utils/loadUnifiedMappingsWithNotice'
import { supplierService } from '@/services/supplierService'
import { contractService } from '@/services/contractService'
import { formatDateTime, formatNumber } from '@/domain/formatters'
import type {
  IntegrationMode,
  MappingLifecycleAction,
  MasterMappingEntityType,
  QuarantinedRecordDto,
  RuntimeClassification,
  SourceDomainType,
  SourceSyncCheckpointRecord,
  SourceSystemRecord,
  UnifiedMappingRecord,
} from '@/types/integrations'

type IntegrationsTab = 'catalog' | 'sources' | 'mappings' | 'quarantine' | 'events' | 'simulators'
const VALID_TABS: IntegrationsTab[] = ['catalog', 'sources', 'mappings', 'quarantine', 'events', 'simulators']

const FIXTURE_SCENARIOS = [
  'full_happy_path',
  'supplier_onboarding_and_updates',
  'supplier_identity_conflicts',
  'services_happy_path',
  'error_quarantine_cases',
  'missing_parent_grn_before_po',
  'late_parent_po_for_replay',
] as const

const RUNTIME_LABELS: Record<RuntimeClassification, string> = {
  PRODUCTION_LIVE: 'PRODUCTION_LIVE',
  DEV_FIXTURE_BACKEND: 'DEV_FIXTURE_BACKEND',
  BROWSER_SIMULATOR: 'BROWSER_SIMULATOR',
  PLANNED_FUTURE: 'PLANNED_FUTURE',
}

function classifySourceRuntime(src: SourceSystemRecord): RuntimeClassification {
  if (!src.isSimulated && src.connectionStatus === 'CONNECTED') {
    return 'PRODUCTION_LIVE'
  }
  if (src.isSimulated) {
    return 'DEV_FIXTURE_BACKEND'
  }
  return 'PLANNED_FUTURE'
}

export function IntegrationsPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { can, requiredRolesFor, user } = useAuthRole()
  const { notify } = useToast()

  const rawTab = searchParams.get('tab') as IntegrationsTab | null
  const activeTab: IntegrationsTab = rawTab && VALID_TABS.includes(rawTab) ? rawTab : 'catalog'

  const setActiveTab = (next: IntegrationsTab) => {
    const p = new URLSearchParams(searchParams)
    if (next === 'catalog') p.delete('tab')
    else p.set('tab', next)
    setSearchParams(p)
  }

  // Filters
  const [entityTypeFilter, setEntityTypeFilter] = React.useState('ALL')
  const [verifiedFilter, setVerifiedFilter] = React.useState<'ALL' | 'true' | 'false'>('ALL')
  const [quarantineFilter, setQuarantineFilter] = React.useState('ALL')
  const [eventStatusFilter, setEventStatusFilter] = React.useState('ALL')
  const [selectedScenario, setSelectedScenario] = React.useState<string>('full_happy_path')

  // Busy & modals
  const [busyId, setBusyId] = React.useState<string | null>(null)
  const [processingQueue, setProcessingQueue] = React.useState(false)
  const [registerOpen, setRegisterOpen] = React.useState(false)
  const [srcCode, setSrcCode] = React.useState('')
  const [srcName, setSrcName] = React.useState('')
  const [srcDomain, setSrcDomain] = React.useState<SourceDomainType>('ERP')
  const [srcVendor, setSrcVendor] = React.useState('SAP S/4HANA')
  const [srcMode, setSrcMode] = React.useState<IntegrationMode>('SIMULATED')

  // Checkpoints & payload drawers
  const [checkpointSource, setCheckpointSource] = React.useState<SourceSystemRecord | null>(null)
  const [checkpoints, setCheckpoints] = React.useState<SourceSyncCheckpointRecord[]>([])
  const [loadingCheckpoints, setLoadingCheckpoints] = React.useState(false)
  const [payloadPreview, setPayloadPreview] = React.useState<{
    title: string
    body: unknown
  } | null>(null)

  // Quarantine resolve modal
  const [resolveTarget, setResolveTarget] = React.useState<QuarantinedRecordDto | null>(null)
  const [resolveSupplierId, setResolveSupplierId] = React.useState('')
  const [resolveContractId, setResolveContractId] = React.useState('')
  const [resolveNote, setResolveNote] = React.useState('')

  // New master mapping modal
  const [newMasterOpen, setNewMasterOpen] = React.useState(false)
  const [masterSrcId, setMasterSrcId] = React.useState('')
  const [masterType, setMasterType] = React.useState<MasterMappingEntityType>('CONTRACT')
  const [masterExtId, setMasterExtId] = React.useState('')
  const [masterContractId, setMasterContractId] = React.useState('')
  const [masterSkuCode, setMasterSkuCode] = React.useState('')
  const [masterServiceCode, setMasterServiceCode] = React.useState('')

  const canConfigure = can('integrations:configure')
  const canSync = can('integrations:sync')
  const canEditMapping = can('mapping:edit')
  const canVerifySupplierMap = can('supplier:verify_mapping')
  const canManageSupExceptions = can('supplier:manage_integration_exceptions')
  const canResolveQuarantine = can('mapping:resolve_quarantine')
  const canCreateSupplier = can('supplier:create')
  const canReviewIdentity = can('supplier:review_identity_candidates')

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [
        catalogRes,
        healthRes,
        sourcesRes,
        batchesRes,
        quarantineRes,
        eventsRes,
        suppliersRes,
        contractsRes,
      ] = await Promise.all([
        integrationsApi.listConnectorCatalog({ signal }),
        integrationsApi.getHealth({ signal }),
        integrationsApi.listSources({ signal }),
        integrationsApi.listBatches({ limit: 50 }, { signal }),
        integrationsApi.listQuarantine(
          { status: quarantineFilter as 'ALL', limit: 150 },
          { signal }
        ),
        integrationsApi.listEvents({ status: eventStatusFilter, limit: 100 }, { signal }),
        supplierService.list({}, signal),
        contractService.list({}, signal),
      ])

      const unifiedResult = await loadUnifiedMappingsWithNotice(
        {
          entityType: entityTypeFilter,
          verified: verifiedFilter === 'ALL' ? undefined : verifiedFilter === 'true',
          limit: 200,
        },
        { signal, sources: sourcesRes.data }
      )

      const sourceMap = new Map<string, SourceSystemRecord>()
      sourcesRes.data.forEach((s) => sourceMap.set(s.id, s))

      return {
        catalog: catalogRes.data,
        health: healthRes.data,
        sources: sourcesRes.data,
        sourceMap,
        batches: batchesRes.data,
        mappings: unifiedResult.mappings,
        unifiedEndpointError: unifiedResult.unifiedEndpointError,
        quarantines: quarantineRes.data,
        events: eventsRes.data,
        suppliers: suppliersRes.data,
        contracts: contractsRes.data,
      }
    },
    [entityTypeFilter, verifiedFilter, quarantineFilter, eventStatusFilter]
  )

  const handleRegisterSource = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!srcCode.trim() || !srcName.trim() || !srcVendor.trim()) return
    setBusyId('register-source')
    try {
      const res = await integrationsApi.createSource({
        systemCode: srcCode.trim().toUpperCase(),
        name: srcName.trim(),
        domainType: srcDomain,
        vendorType: srcVendor.trim(),
        integrationMode: srcMode,
        isSimulated: srcMode === 'SIMULATED',
      })
      notify({
        tone: 'success',
        title: `Source Registered (${res.data.systemCode})`,
        description: `Persisted in PostgreSQL source_systems.`,
      })
      setRegisterOpen(false)
      setSrcCode('')
      setSrcName('')
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Source Registration Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleSyncFixtures = async (src: SourceSystemRecord) => {
    setBusyId(src.id)
    try {
      const res = await integrationsApi.syncFixtures(src.id, {
        scenario: selectedScenario,
        processImmediately: true,
      })
      const d = res.data
      notify({
        tone: 'success',
        title: `Fixture Sync (${src.systemCode})`,
        description: `${d.batchCode} (${selectedScenario}): applied=${d.recordsApplied}, dup=${d.recordsSkippedDuplicate}, quarantined=${d.recordsQuarantined}, failed=${d.recordsFailed}.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Fixture Sync Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleProcessQueue = async () => {
    setProcessingQueue(true)
    try {
      const res = await integrationsApi.processWorkerQueue({ maxEvents: 25 })
      const d = res.data
      notify({
        tone: 'success',
        title: 'Worker Queue Processed',
        description: `Claimed ${d.claimedCount}: processed=${d.processedCount}, quarantined=${d.quarantinedCount}, failed=${d.failedCount}.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Worker Queue Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setProcessingQueue(false)
    }
  }

  const handleToggleConnection = async (src: SourceSystemRecord) => {
    setBusyId(src.id)
    const nextStatus = src.connectionStatus === 'CONNECTED' ? 'DISCONNECTED' : 'CONNECTED'
    try {
      await integrationsApi.updateSource(src.id, {
        connectionStatus: nextStatus,
        lastErrorCode: nextStatus === 'CONNECTED' ? null : undefined,
      })
      notify({
        tone: 'info',
        title: `${src.systemCode} ${nextStatus}`,
        description: `Updated source connection state in PostgreSQL.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Update Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleOpenCheckpoints = async (src: SourceSystemRecord) => {
    setCheckpointSource(src)
    setLoadingCheckpoints(true)
    setCheckpoints([])
    try {
      const res = await integrationsApi.listCheckpoints(src.id)
      setCheckpoints(res.data)
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Failed to Load Checkpoints', description: norm.userMessage })
    } finally {
      setLoadingCheckpoints(false)
    }
  }

  const handleMappingLifecycle = async (
    m: UnifiedMappingRecord,
    action: MappingLifecycleAction
  ) => {
    setBusyId(m.id)
    try {
      if (m.mappingTable === 'external_entity_mappings') {
        await integrationsApi.patchSupplierMapping(m.id, {
          action,
          note: `${action} from Integrations Hub`,
          reason: action === 'DEACTIVATE' || action === 'DEPRECATE' ? `${action} via UI` : undefined,
        })
      } else {
        await integrationsApi.patchMasterMapping(m.id, {
          action,
          note: `${action} from Integrations Hub`,
          reason: action === 'DEACTIVATE' || action === 'DEPRECATE' ? `${action} via UI` : undefined,
        })
      }
      notify({
        tone: 'success',
        title: `Mapping ${action} Applied`,
        description: `${m.entityType}:${m.externalEntityId} updated under PostgreSQL SoD rules.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: `Mapping ${action} Blocked`, description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleQuarantineResolve = async (
    rec: QuarantinedRecordDto,
    action:
      | 'MAP_PENDING_REPLAY'
      | 'CREATE_NEW_AND_REPLAY'
      | 'VERIFY_MAPPING_AND_REPLAY'
      | 'SUPPRESS',
    supplierIdArg?: string,
    contractIdArg?: string,
    noteArg?: string
  ) => {
    setBusyId(rec.id)
    try {
      await integrationsApi.resolveQuarantine(rec.id, {
        action,
        resolvedSupplierId: action === 'MAP_PENDING_REPLAY' ? supplierIdArg || null : null,
        resolvedContractId: action === 'MAP_PENDING_REPLAY' ? contractIdArg || null : null,
        resolutionNote: (noteArg ?? '').trim() || `Resolved (${action}) via Integrations Hub`,
      })
      notify({
        tone: 'success',
        title: `Quarantine Resolved (${action})`,
        description: `${rec.externalRecordId} updated cleanly.`,
      })
      setResolveTarget(null)
      setResolveNote('')
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Quarantine Action Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleReplay = async (recordIds?: string[]) => {
    setBusyId(recordIds?.[0] ?? 'replay-all')
    try {
      const res = await integrationsApi.replayQuarantine({
        recordIds,
        maxRecords: 25,
      })
      notify({
        tone: res.data.replayedCount > 0 ? 'success' : 'info',
        title: 'Quarantine Replay Executed',
        description: `Replayed=${res.data.replayedCount}, still quarantined=${res.data.stillQuarantinedCount}, skipped=${res.data.skippedCount}.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Replay Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleRetryEvent = async (eventId: string, extId: string) => {
    setBusyId(eventId)
    try {
      const res = await integrationsApi.retryEvent(eventId)
      notify({
        tone: 'success',
        title: `Event Retried (${res.data.status})`,
        description: `${extId} completed retry with status ${res.data.status}.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Retry Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleCreateMasterMapping = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!masterSrcId || !masterExtId.trim()) return
    setBusyId('create-master-map')
    try {
      await integrationsApi.createMasterMapping({
        sourceSystemId: masterSrcId,
        entityType: masterType,
        externalEntityId: masterExtId.trim(),
        contractId: masterType === 'CONTRACT' ? masterContractId || null : null,
        internalSkuCode: masterType === 'MATERIAL_SKU' ? masterSkuCode.trim() || null : null,
        internalServiceCode: masterType === 'SERVICE_CODE' ? masterServiceCode.trim() || null : null,
        verified: false,
      })
      notify({
        tone: 'success',
        title: 'Master Mapping Registered (Unverified)',
        description: 'Requires second-user verification (SoD) before active matching.',
      })
      setNewMasterOpen(false)
      setMasterExtId('')
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Registration Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const counts = data?.health.eventStatusCounts ?? {}
  const receivedCount = Object.values(counts).reduce((a, b) => a + b, 0)
  const processedCount = counts.PROCESSED ?? 0
  const failedCount = (counts.FAILED ?? 0) + (counts.DEAD_LETTERED ?? 0)

  return (
    <div className="space-y-5">
      <PageHeader
        title="Enterprise Integrations Hub"
        description="Unified Integration Gateway managing PostgreSQL source systems, SoD-enforced identity mappings, durable event batches, checkpoints, and quarantine replay."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={refetch}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            {canSync && (
              <Button
                variant="outline"
                size="sm"
                disabled={processingQueue}
                onClick={() => void handleProcessQueue()}
              >
                <Activity className="h-3.5 w-3.5" />
                {processingQueue ? 'Processing...' : 'Process Worker Queue'}
              </Button>
            )}
            {canConfigure && (
              <Button size="sm" onClick={() => setRegisterOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                Register Source System
              </Button>
            )}
          </>
        }
      />

      {/* Explicit Runtime Classification Legend */}
      <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs space-y-1.5">
        <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
          <Info className="h-4 w-4 text-blue-700" />
          <span>Integration Environment & Runtime Transparency</span>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
          <StatusBadge status={RUNTIME_LABELS.PRODUCTION_LIVE} showDot={false} />
          <span>Verified live customer system</span>
          <span>•</span>
          <StatusBadge status={RUNTIME_LABELS.DEV_FIXTURE_BACKEND} showDot={false} />
          <span>PostgreSQL Gateway + server fixture bundles</span>
          <span>•</span>
          <StatusBadge status={RUNTIME_LABELS.BROWSER_SIMULATOR} showDot={false} />
          <span>Local browser apps (not auto-synced to PostgreSQL)</span>
          <span>•</span>
          <StatusBadge status={RUNTIME_LABELS.PLANNED_FUTURE} showDot={false} />
          <span>Future webhook / connector blueprint</span>
        </div>
      </div>

      {/* Live Metrics Strip */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Registered Sources"
          value={String(data?.health.sourceCount ?? 0)}
          subtitle={data?.health.runtimeMode ?? 'POSTGRESQL_DURABLE_WORKER'}
          tone="blue"
          icon={<Database className="h-4 w-4" />}
        />
        <KpiCard
          label="Events Received / Processed"
          value={`${receivedCount} / ${processedCount}`}
          subtitle="PostgreSQL ingestion_events"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Open Quarantine Queue"
          value={String(data?.health.openQuarantineCount ?? 0)}
          subtitle="Pending identity or parent resolution"
          tone={(data?.health.openQuarantineCount ?? 0) > 0 ? 'amber' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Failed / Dead-Lettered"
          value={String(failedCount)}
          subtitle="Retryable ingestion exceptions"
          tone={failedCount > 0 ? 'red' : 'emerald'}
          icon={<ServerCrash className="h-4 w-4" />}
        />
      </div>

      {isLoading && !data ? (
        <LoadingState variant="detail" />
      ) : error || !data ? (
        <ErrorState error={error ?? new Error('Failed to load Integrations Hub')} onRetry={refetch} />
      ) : (
        <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as IntegrationsTab)}>
          <TabsList>
            <TabsTrigger value="catalog">Connector Catalog ({data.catalog.length})</TabsTrigger>
            <TabsTrigger value="sources">Sources & Sync ({data.sources.length})</TabsTrigger>
            <TabsTrigger value="mappings">
              Unified Mappings ({data.mappings.totalCount})
            </TabsTrigger>
            <TabsTrigger value="quarantine">
              Quarantine ({data.health.openQuarantineCount} Open)
            </TabsTrigger>
            <TabsTrigger value="events">Events & Batches ({data.events.length})</TabsTrigger>
            <TabsTrigger value="simulators">Browser Simulators (Local Dev)</TabsTrigger>
          </TabsList>

          {/* TAB 0: CUSTOMER-FACING CONNECTOR CATALOG & SETUP WIZARD */}
          <TabsContent value="catalog" className="space-y-4">
            <IntegrationCatalogTab
              catalog={data.catalog}
              canConfigure={canConfigure}
              organizationLabel={user.title || 'Authenticated Organization'}
              onRefresh={refetch}
            />
          </TabsContent>

          {/* TAB 1: SOURCE SYSTEMS, HEALTH, CHECKPOINTS & FIXTURE SYNC */}
          <TabsContent value="sources" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs">
              <div>
                <div className="font-semibold text-slate-900">
                  Server-Side Fixture Scenario Bundle
                </div>
                <div className="text-slate-500">
                  Select a fixture bundle in <code>MockFixtureSourceAdapter</code> before clicking <strong>Sync Fixture Bundle</strong> on any simulated source.
                </div>
              </div>
              <Select value={selectedScenario} onValueChange={setSelectedScenario}>
                <SelectTrigger className="w-[270px] bg-slate-50 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {FIXTURE_SCENARIOS.map((sc) => (
                    <SelectItem key={sc} value={sc}>
                      {sc}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {data.sources.length === 0 ? (
              <EmptyState
                icon={<Plug className="h-5 w-5 text-slate-400" />}
                title="No source systems registered"
                description="Register an enterprise source system to manage ingestion watermarks and events."
              />
            ) : (
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {data.sources.map((src) => {
                  const runtime = classifySourceRuntime(src)
                  const latestBatch = data.batches.find((b) => b.sourceSystemId === src.id)
                  const isBusy = busyId === src.id
                  return (
                    <Card key={src.id} className="flex flex-col justify-between">
                      <CardHeader className="pb-3">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="font-mono text-[11px] font-semibold text-slate-500">
                              {src.systemCode} • {src.domainType}
                            </div>
                            <CardTitle className="mt-0.5 text-sm">{src.name}</CardTitle>
                            <CardDescription>
                              {src.vendorType} • {src.integrationMode}
                            </CardDescription>
                          </div>
                          <div className="flex flex-col items-end gap-1">
                            <StatusBadge status={runtime} showDot={false} />
                            <StatusBadge status={src.connectionStatus} />
                          </div>
                        </div>
                      </CardHeader>
                      <CardContent className="space-y-3 pt-0 text-xs">
                        <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-100 bg-slate-50/70 p-2.5">
                          <div>
                            <div className="text-[10px] uppercase tracking-wider text-slate-400">
                              Last Sync
                            </div>
                            <div className="mt-0.5 font-mono text-[11px] text-slate-800">
                              {src.lastSyncAt ? formatDateTime(src.lastSyncAt) : 'Never synced'}
                            </div>
                          </div>
                          <div>
                            <div className="text-[10px] uppercase tracking-wider text-slate-400">
                              Latest Batch
                            </div>
                            <div className="mt-0.5 font-mono text-[11px] text-slate-800">
                              {latestBatch
                                ? `${latestBatch.recordsApplied}/${latestBatch.recordsReceived} applied`
                                : 'No batches yet'}
                            </div>
                          </div>
                        </div>

                        {src.lastErrorCode && (
                          <div className="rounded border border-red-200 bg-red-50 px-2.5 py-1.5 font-mono text-[11px] text-red-700">
                            Last Error: {src.lastErrorCode}
                          </div>
                        )}

                        <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void handleOpenCheckpoints(src)}
                            className="h-7.5 text-xs"
                          >
                            <Clock className="h-3 w-3" />
                            Checkpoints
                          </Button>
                          {src.isSimulated && canSync && (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={isBusy}
                              onClick={() => void handleSyncFixtures(src)}
                              className="h-7.5 text-xs"
                            >
                              <RefreshCw className="h-3 w-3" />
                              Sync Fixture Bundle
                            </Button>
                          )}
                          {canConfigure && (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={isBusy}
                              onClick={() => void handleToggleConnection(src)}
                              className="h-7.5 text-xs ml-auto"
                            >
                              {src.connectionStatus === 'CONNECTED' ? 'Disconnect' : 'Connect'}
                            </Button>
                          )}
                        </div>
                      </CardContent>
                    </Card>
                  )
                })}
              </div>
            )}
          </TabsContent>

          {/* TAB 2: UNIFIED IDENTITY MAPPINGS (SoD) */}
          <TabsContent value="mappings" className="space-y-4">
            {!canVerifySupplierMap && !canEditMapping && (
              <PermissionNotice
                actionLabel="verify or modify canonical identity mappings"
                requiredRoles={requiredRolesFor('supplier:verify_mapping')}
              />
            )}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <Select value={entityTypeFilter} onValueChange={setEntityTypeFilter}>
                  <SelectTrigger className="w-[180px] bg-white text-xs">
                    <SelectValue placeholder="Entity Type" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ALL">All Entity Types</SelectItem>
                    <SelectItem value="SUPPLIER">SUPPLIER</SelectItem>
                    <SelectItem value="CONTRACT">CONTRACT</SelectItem>
                    <SelectItem value="PLANT">PLANT</SelectItem>
                    <SelectItem value="LEGAL_ENTITY">LEGAL_ENTITY</SelectItem>
                    <SelectItem value="MATERIAL_SKU">MATERIAL_SKU</SelectItem>
                    <SelectItem value="SERVICE_CODE">SERVICE_CODE</SelectItem>
                  </SelectContent>
                </Select>

                <Select
                  value={verifiedFilter}
                  onValueChange={(v) => setVerifiedFilter(v as 'ALL' | 'true' | 'false')}
                >
                  <SelectTrigger className="w-[165px] bg-white text-xs">
                    <SelectValue placeholder="Verification" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ALL">All Verification</SelectItem>
                    <SelectItem value="true">Verified Only</SelectItem>
                    <SelectItem value="false">Unverified Only</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {canEditMapping && (
                <Button
                  size="sm"
                  onClick={() => {
                    setMasterSrcId(data.sources[0]?.id ?? '')
                    setMasterContractId(data.contracts[0]?.id ?? '')
                    setNewMasterOpen(true)
                  }}
                >
                  <Plus className="h-3.5 w-3.5" />
                  Register Master Mapping
                </Button>
              )}
            </div>

            {data.unifiedEndpointError && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-900">
                <strong className="font-semibold">Unified Mapping Index Endpoint Unavailable:</strong>{' '}
                {data.unifiedEndpointError} Showing live records from{' '}
                <code>/integrations/mappings</code> and <code>/integrations/master-mappings</code> instead.
              </div>
            )}

            {data.mappings.items.length === 0 ? (
              <EmptyState
                icon={<Link2 className="h-5 w-5 text-slate-400" />}
                title="No mappings match current filters"
                description="Register a supplier or contract external mapping, or reset filters."
              />
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-4 py-2.5">Entity Type</th>
                      <th className="px-4 py-2.5">Source & External ID</th>
                      <th className="px-4 py-2.5">Canonical Target</th>
                      <th className="px-4 py-2.5">Verification</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Last Matched</th>
                      <th className="px-4 py-2.5 text-right">SoD Lifecycle</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.mappings.items.map((m) => {
                      const isSupplier = m.mappingTable === 'external_entity_mappings'
                      const canVerify = isSupplier
                        ? canVerifySupplierMap
                        : canVerifySupplierMap || canEditMapping
                      const canLifecycle = isSupplier
                        ? canManageSupExceptions || canEditMapping || canVerifySupplierMap
                        : canVerifySupplierMap || canEditMapping

                      return (
                        <tr key={m.id} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-mono font-semibold text-slate-800">
                            {m.entityType}
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="font-mono font-semibold text-slate-900">
                              {m.externalEntityId}
                            </div>
                            <div className="text-[11px] text-slate-500">
                              {m.sourceSystemName ?? m.sourceSystemCode ?? 'Legacy'}
                              {m.isPrimarySource && (
                                <span className="ml-1.5 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                                  PRIMARY
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            {m.canonicalEntityType === 'SUPPLIER' && m.canonicalEntityId ? (
                              <Link
                                to={`/suppliers/${m.canonicalEntityId}`}
                                className="font-medium text-blue-700 hover:underline"
                              >
                                {m.canonicalName ?? m.canonicalCode}
                              </Link>
                            ) : m.canonicalEntityType === 'CONTRACT' && m.canonicalEntityId ? (
                              <Link
                                to={`/contracts/${m.canonicalEntityId}`}
                                className="font-medium text-blue-700 hover:underline"
                              >
                                {m.canonicalCode ?? m.canonicalName}
                              </Link>
                            ) : (
                              <span className="font-mono text-slate-800">
                                {m.canonicalCode ?? m.canonicalName ?? '—'}
                              </span>
                            )}
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={m.verified ? 'VERIFIED' : 'UNVERIFIED'} />
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={m.mappingStatus} />
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                            {formatDateTime(m.lastMatchedAt)}
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                              {!m.verified && canVerify && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={busyId === m.id}
                                  onClick={() => void handleMappingLifecycle(m, 'VERIFY')}
                                  className="h-7 text-[11px]"
                                >
                                  Verify
                                </Button>
                              )}
                              {m.verified &&
                                m.mappingStatus === 'ACTIVE' &&
                                !m.isPrimarySource &&
                                (canVerifySupplierMap || canEditMapping) && (
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    disabled={busyId === m.id}
                                    onClick={() => void handleMappingLifecycle(m, 'SET_PRIMARY')}
                                    className="h-7 text-[11px]"
                                  >
                                    Set Primary
                                  </Button>
                                )}
                              {m.mappingStatus === 'ACTIVE' && canLifecycle && (
                                <>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    disabled={busyId === m.id}
                                    onClick={() => void handleMappingLifecycle(m, 'DEPRECATE')}
                                    className="h-7 text-[11px] text-amber-700 hover:bg-amber-50"
                                  >
                                    Deprecate
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    disabled={busyId === m.id}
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
          </TabsContent>

          {/* TAB 3: QUARANTINE & REPLAY */}
          <TabsContent value="quarantine" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Select value={quarantineFilter} onValueChange={setQuarantineFilter}>
                <SelectTrigger className="w-[210px] bg-white text-xs">
                  <SelectValue placeholder="Quarantine Status" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Quarantine States</SelectItem>
                  <SelectItem value="OPEN">OPEN</SelectItem>
                  <SelectItem value="MAPPED_PENDING_REPLAY">MAPPED_PENDING_REPLAY</SelectItem>
                  <SelectItem value="REPROCESSED">REPROCESSED</SelectItem>
                  <SelectItem value="SUPPRESSED">SUPPRESSED</SelectItem>
                </SelectContent>
              </Select>

              {canSync && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busyId === 'replay-all'}
                  onClick={() => void handleReplay()}
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Replay All Ready Tickets
                </Button>
              )}
            </div>

            {data.quarantines.length === 0 ? (
              <EmptyState
                icon={<CheckCircle2 className="h-5 w-5 text-emerald-600" />}
                title="No quarantined records match this filter"
                description="Records failing identity, parent resolution, or validation arrive here safely without generating false non-compliance."
              />
            ) : (
              <div className="space-y-3">
                {data.quarantines.map((rec) => {
                  const src = data.sourceMap.get(rec.sourceSystemId)
                  const isOpen = rec.resolutionStatus === 'OPEN'
                  const isPendingReplay = rec.resolutionStatus === 'MAPPED_PENDING_REPLAY'
                  const isSupplierEvent =
                    rec.sourceEntityType.toUpperCase() === 'SUPPLIER' &&
                    rec.quarantineReasonCode !== 'CONFLICTING_SUPPLIER_CODE' &&
                    rec.quarantineReasonCode !== 'UNMAPPED_SUPPLIER_NON_AUTHORITATIVE'
                  const isUnverifiedReason =
                    rec.quarantineReasonCode.includes('UNVERIFIED') ||
                    rec.quarantineReasonCode.includes('INACTIVE')

                  return (
                    <Card key={rec.id}>
                      <CardContent className="p-4 space-y-2.5 text-xs">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono font-semibold text-slate-900">
                                {rec.externalRecordId}
                              </span>
                              <Badge variant="slate">{rec.sourceEntityType}</Badge>
                              <Badge variant="amber">{rec.quarantineReasonCode}</Badge>
                              <StatusBadge status={rec.resolutionStatus} />
                            </div>
                            <div className="text-slate-600">
                              Source:{' '}
                              <strong>
                                {src ? `${src.name} (${src.systemCode})` : rec.sourceSystemId}
                              </strong>{' '}
                              • Created {formatDateTime(rec.createdAt)}
                            </div>
                            <div className="text-slate-700">{rec.reasonDetail}</div>
                          </div>

                          <Button
                            size="sm"
                            variant="outline"
                            onClick={async () => {
                              try {
                                const detail = await integrationsApi.getQuarantine(rec.id)
                                setPayloadPreview({
                                  title: `Quarantine Payload: ${rec.externalRecordId}`,
                                  body: detail.data,
                                })
                              } catch {
                                setPayloadPreview({
                                  title: `Quarantine Summary: ${rec.externalRecordId}`,
                                  body: rec,
                                })
                              }
                            }}
                          >
                            <Eye className="h-3.5 w-3.5" />
                            Payload & Errors
                          </Button>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2.5">
                          {isOpen && canResolveQuarantine && (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyId === rec.id}
                              onClick={() => {
                                setResolveTarget(rec)
                                setResolveSupplierId('')
                                setResolveContractId('')
                                setResolveNote('')
                              }}
                            >
                              <Link2 className="h-3.5 w-3.5" />
                              Map to Supplier / Contract
                            </Button>
                          )}
                          {isOpen &&
                            isSupplierEvent &&
                            canCreateSupplier &&
                            canReviewIdentity && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={busyId === rec.id}
                                onClick={() =>
                                  void handleQuarantineResolve(
                                    rec,
                                    'CREATE_NEW_AND_REPLAY',
                                    undefined,
                                    undefined,
                                    'Authorized distinct supplier creation from Integrations Hub'
                                  )
                                }
                              >
                                <UserPlus className="h-3.5 w-3.5" />
                                Authorize Distinct New Supplier
                              </Button>
                            )}
                          {isOpen && isUnverifiedReason && (canVerifySupplierMap || canEditMapping) && (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyId === rec.id}
                              onClick={() =>
                                void handleQuarantineResolve(
                                  rec,
                                  'VERIFY_MAPPING_AND_REPLAY',
                                  undefined,
                                  undefined,
                                  'Verified mapping from Integrations Hub'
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
                                void handleQuarantineResolve(
                                  rec,
                                  'SUPPRESS',
                                  undefined,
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
                              onClick={() => void handleReplay([rec.id])}
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                              Replay Record
                            </Button>
                          )}
                        </div>
                      </CardContent>
                    </Card>
                  )
                })}
              </div>
            )}
          </TabsContent>

          {/* TAB 4: EVENTS & BATCHES */}
          <TabsContent value="events" className="space-y-6">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-900">
                  Ingestion Events ({data.events.length})
                </h3>
                <Select value={eventStatusFilter} onValueChange={setEventStatusFilter}>
                  <SelectTrigger className="w-[180px] bg-white text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ALL">All Event Statuses</SelectItem>
                    <SelectItem value="RECEIVED">RECEIVED</SelectItem>
                    <SelectItem value="PROCESSING">PROCESSING</SelectItem>
                    <SelectItem value="PROCESSED">PROCESSED</SelectItem>
                    <SelectItem value="QUARANTINED">QUARANTINED</SelectItem>
                    <SelectItem value="FAILED">FAILED</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-4 py-2.5">External Event ID</th>
                      <th className="px-4 py-2.5">Entity & Record</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Retries</th>
                      <th className="px-4 py-2.5">Received</th>
                      <th className="px-4 py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.events.map((evt) => (
                      <tr key={evt.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 font-mono text-slate-900">
                          {evt.externalEventId}
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="font-medium text-slate-900">{evt.sourceEntityType}</div>
                          <div className="font-mono text-[11px] text-slate-500">
                            {evt.externalRecordId}
                          </div>
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge status={evt.processingStatus} />
                          {evt.errorCode && (
                            <div className="mt-1 text-[11px] text-red-600">{evt.errorCode}</div>
                          )}
                        </td>
                        <td className="px-4 py-2.5 tabular-nums">{evt.retryCount}</td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                          {formatDateTime(evt.receivedAt)}
                        </td>
                        <td className="px-4 py-2.5 text-right space-x-1.5 whitespace-nowrap">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={async () => {
                              try {
                                const res = await integrationsApi.getEvent(evt.id)
                                setPayloadPreview({
                                  title: `Event: ${evt.externalEventId}`,
                                  body: res.data,
                                })
                              } catch {
                                setPayloadPreview({
                                  title: `Event: ${evt.externalEventId}`,
                                  body: evt,
                                })
                              }
                            }}
                          >
                            Inspect
                          </Button>
                          {evt.processingStatus !== 'PROCESSED' && canSync && (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyId === evt.id}
                              onClick={() => void handleRetryEvent(evt.id, evt.externalEventId)}
                            >
                              Retry
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Ingestion Batches ({data.batches.length})
              </h3>
              <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-4 py-2.5">Batch Code</th>
                      <th className="px-4 py-2.5">Source</th>
                      <th className="px-4 py-2.5">Scope</th>
                      <th className="px-4 py-2.5">Counts</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Started</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.batches.map((b) => {
                      const src = data.sourceMap.get(b.sourceSystemId)
                      return (
                        <tr key={b.id} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                            {b.batchCode}
                          </td>
                          <td className="px-4 py-2.5">{src?.name ?? b.sourceSystemId}</td>
                          <td className="px-4 py-2.5 font-mono text-[11px]">
                            {b.ingestionMode} • {b.entityScope}
                          </td>
                          <td className="px-4 py-2.5 tabular-nums">
                            {formatNumber(b.recordsApplied)}/{formatNumber(b.recordsReceived)} applied •{' '}
                            {b.recordsQuarantined} quar • {b.recordsFailed} fail
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={b.status} />
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                            {formatDateTime(b.startedAt)}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </TabsContent>

          {/* TAB 5: BROWSER-ONLY SIMULATORS */}
          <TabsContent value="simulators" className="space-y-4">
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
              <strong>Browser-Only External Simulators (`BROWSER_SIMULATOR`):</strong> These standalone applications run exclusively inside browser <code>localStorage</code> for interactive workflow demonstrations. They do not connect directly to external production ERP/QMS/Email systems and do not automatically push data into FastAPI PostgreSQL in Phase A. Use the <strong>Sync Fixture Bundle</strong> controls under <strong>Sources &amp; Sync</strong> to ingest deterministic server-side test scenarios into PostgreSQL.
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              {[
                {
                  name: 'ApexERP — ERP Simulator',
                  route: '/erp-simulator',
                  desc: 'Purchase orders, multi-GRN goods receipts, AP invoices, and payment references (browser localStorage).',
                  icon: Database,
                },
                {
                  name: 'ApexQMS — Quality Simulator',
                  route: '/qms-simulator',
                  desc: 'Receiving inspection lots, NCR defect reports, and MTC certificates (browser localStorage).',
                  icon: ClipboardCheck,
                },
                {
                  name: 'ApexMail — Email Simulator',
                  route: '/email-simulator',
                  desc: 'Simulated supplier email threads, surcharge notices, and attachments (browser localStorage).',
                  icon: Mail,
                },
                {
                  name: 'ApexDMS — Document Simulator',
                  route: '/document-simulator',
                  desc: 'Controlled library preview of contracts, addenda, and quality certificates (browser localStorage).',
                  icon: FolderOpen,
                },
              ].map((sim) => {
                const Icon = sim.icon
                return (
                  <Card key={sim.route}>
                    <CardHeader className="pb-2">
                      <div className="flex items-center justify-between gap-2">
                        <CardTitle className="flex items-center gap-2 text-sm">
                          <Icon className="h-4 w-4 text-amber-600" />
                          {sim.name}
                        </CardTitle>
                        <StatusBadge status={RUNTIME_LABELS.BROWSER_SIMULATOR} showDot={false} />
                      </div>
                      <CardDescription>{sim.desc}</CardDescription>
                    </CardHeader>
                    <CardContent className="pt-2">
                      <Button size="sm" variant="outline" onClick={() => navigate(sim.route)}>
                        Launch Simulator
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Button>
                    </CardContent>
                  </Card>
                )
              })}
            </div>
          </TabsContent>
        </Tabs>
      )}

      {/* Checkpoints Dialog */}
      <Dialog open={!!checkpointSource} onOpenChange={(o) => !o && setCheckpointSource(null)}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>
              Sync Checkpoints — {checkpointSource?.name} ({checkpointSource?.systemCode})
            </DialogTitle>
            <DialogDescription>
              High-watermark synchronization state from <code>source_sync_checkpoints</code>.
            </DialogDescription>
          </DialogHeader>
          {loadingCheckpoints ? (
            <LoadingState variant="table" rows={3} />
          ) : checkpoints.length === 0 ? (
            <EmptyState
              icon={<Clock className="h-5 w-5 text-slate-400" />}
              title="No sync checkpoints recorded"
              description="Checkpoints appear after at least one ingestion batch completes for this source."
            />
          ) : (
            <div className="overflow-x-auto rounded border border-slate-200 text-xs">
              <table className="w-full text-left">
                <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Entity Type</th>
                    <th className="px-3 py-2">Watermark</th>
                    <th className="px-3 py-2">Last Successful Sync</th>
                    <th className="px-3 py-2">Failures</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {checkpoints.map((cp) => (
                    <tr key={cp.id}>
                      <td className="px-3 py-2 font-mono font-semibold">{cp.sourceEntityType}</td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {cp.lastWatermarkTs ? formatDateTime(cp.lastWatermarkTs) : cp.lastCursorToken ?? '—'}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {cp.lastSuccessfulSyncAt ? formatDateTime(cp.lastSuccessfulSyncAt) : '—'}
                      </td>
                      <td className="px-3 py-2 tabular-nums">{cp.consecutiveFailures}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setCheckpointSource(null)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Register Source System Dialog */}
      <Dialog open={registerOpen} onOpenChange={setRegisterOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Register Enterprise Source System</DialogTitle>
            <DialogDescription>
              Register a source system record in PostgreSQL <code>source_systems</code>.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRegisterSource} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">System Code</label>
              <Input
                value={srcCode}
                onChange={(e) => setSrcCode(e.target.value)}
                placeholder="SAP-S4-PROD"
                required
              />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Display Name</label>
              <Input
                value={srcName}
                onChange={(e) => setSrcName(e.target.value)}
                placeholder="SAP S/4HANA ERP"
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Domain</label>
                <Select value={srcDomain} onValueChange={(v) => setSrcDomain(v as SourceDomainType)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(['ERP', 'CLM', 'QMS', 'EMAIL', 'DMS', 'CMMS', 'WMS', 'ITSM'] as SourceDomainType[]).map(
                      (d) => (
                        <SelectItem key={d} value={d}>
                          {d}
                        </SelectItem>
                      )
                    )}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Integration Mode</label>
                <Select value={srcMode} onValueChange={(v) => setSrcMode(v as IntegrationMode)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {(['SIMULATED', 'REST_API', 'WEBHOOK', 'POLLING', 'SFTP', 'MANUAL_IMPORT'] as IntegrationMode[]).map(
                      (m) => (
                        <SelectItem key={m} value={m}>
                          {m}
                        </SelectItem>
                      )
                    )}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Vendor Platform</label>
              <Input value={srcVendor} onChange={(e) => setSrcVendor(e.target.value)} required />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRegisterOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={busyId === 'register-source'}>
                {busyId === 'register-source' ? 'Registering...' : 'Register Source'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Register Master Mapping Dialog */}
      <Dialog open={newMasterOpen} onOpenChange={setNewMasterOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Register External Master Mapping</DialogTitle>
            <DialogDescription>
              Creates an unverified mapping requiring independent SoD verification before ingestion matching.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateMasterMapping} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Source System</label>
              <Select value={masterSrcId} onValueChange={setMasterSrcId}>
                <SelectTrigger>
                  <SelectValue placeholder="Choose source..." />
                </SelectTrigger>
                <SelectContent>
                  {(data?.sources ?? []).map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.name} ({s.systemCode})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Entity Type</label>
              <Select
                value={masterType}
                onValueChange={(v) => setMasterType(v as MasterMappingEntityType)}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {(['CONTRACT', 'MATERIAL_SKU', 'SERVICE_CODE', 'PLANT', 'LEGAL_ENTITY'] as MasterMappingEntityType[]).map(
                    (t) => (
                      <SelectItem key={t} value={t}>
                        {t}
                      </SelectItem>
                    )
                  )}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">External Entity ID</label>
              <Input
                value={masterExtId}
                onChange={(e) => setMasterExtId(e.target.value)}
                placeholder="e.g. CLM-10099 or SKU-EXT-42"
                required
              />
            </div>
            {masterType === 'CONTRACT' && (
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Target Contract</label>
                <Select value={masterContractId} onValueChange={setMasterContractId}>
                  <SelectTrigger>
                    <SelectValue placeholder="Choose contract..." />
                  </SelectTrigger>
                  <SelectContent>
                    {(data?.contracts ?? []).map((c) => (
                      <SelectItem key={c.id} value={c.id}>
                        {c.contractNumber} — {c.title}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
            {masterType === 'MATERIAL_SKU' && (
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Internal SKU Code</label>
                <Input
                  value={masterSkuCode}
                  onChange={(e) => setMasterSkuCode(e.target.value)}
                  placeholder="HM-4420-X"
                />
              </div>
            )}
            {masterType === 'SERVICE_CODE' && (
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Internal Service Code</label>
                <Input
                  value={masterServiceCode}
                  onChange={(e) => setMasterServiceCode(e.target.value)}
                  placeholder="SVC-PM-01"
                />
              </div>
            )}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setNewMasterOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={busyId === 'create-master-map'}>
                Register (Unverified)
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Resolve Quarantine Map Dialog */}
      <Dialog open={!!resolveTarget} onOpenChange={(o) => !o && setResolveTarget(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Map Quarantined Record ({resolveTarget?.externalRecordId})</DialogTitle>
            <DialogDescription>
              Assign an existing canonical supplier and/or contract for replay. Silent reassignment of conflicting existing mappings is rejected by backend.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Canonical Supplier (optional)</label>
              <Select value={resolveSupplierId} onValueChange={setResolveSupplierId}>
                <SelectTrigger>
                  <SelectValue placeholder="None / Select supplier..." />
                </SelectTrigger>
                <SelectContent>
                  {(data?.suppliers ?? []).map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.legalName} ({s.code})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Canonical Contract (optional)</label>
              <Select value={resolveContractId} onValueChange={setResolveContractId}>
                <SelectTrigger>
                  <SelectValue placeholder="None / Select contract..." />
                </SelectTrigger>
                <SelectContent>
                  {(data?.contracts ?? []).map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      {c.contractNumber} — {c.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Resolution Note</label>
              <Input
                value={resolveNote}
                onChange={(e) => setResolveNote(e.target.value)}
                placeholder="Min 3 chars..."
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setResolveTarget(null)}>
              Cancel
            </Button>
            <Button
              disabled={
                (!resolveSupplierId && !resolveContractId) ||
                resolveNote.trim().length < 3 ||
                (resolveTarget ? busyId === resolveTarget.id : false)
              }
              onClick={() =>
                resolveTarget &&
                void handleQuarantineResolve(
                  resolveTarget,
                  'MAP_PENDING_REPLAY',
                  resolveSupplierId || undefined,
                  resolveContractId || undefined,
                  resolveNote
                )
              }
            >
              Confirm & Queue Replay
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Payload Preview Dialog */}
      <Dialog open={!!payloadPreview} onOpenChange={(o) => !o && setPayloadPreview(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle className="font-mono text-sm">{payloadPreview?.title}</DialogTitle>
          </DialogHeader>
          <pre className="max-h-96 overflow-auto rounded-md border border-slate-200 bg-slate-950 p-3 font-mono text-[11px] text-slate-100">
            {JSON.stringify(payloadPreview?.body ?? {}, null, 2)}
          </pre>
          <DialogFooter>
            <Button variant="outline" onClick={() => setPayloadPreview(null)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
