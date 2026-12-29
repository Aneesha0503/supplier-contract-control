import * as React from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  GitBranch,
  Info,
  Link2,
  Plug,
  Plus,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { EmptyState, ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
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
import { contractService } from '@/services/contractService'
import { supplierService } from '@/services/supplierService'
import { governanceService } from '@/services/governanceService'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { loadUnifiedMappingsWithNotice } from '@/features/integrations/utils/loadUnifiedMappingsWithNotice'
import { canUseManualMasterFallback } from '@/domain/permissions'
import { computeContractDirectorySummary } from '@/domain/assuranceMetrics'
import { formatCurrency, formatDate, formatDateTime, formatPercent } from '@/domain/formatters'
import { CreateContractDialog } from './components/CreateContractDialog'
import { ContractKnowledgeWorkspace } from './components/ContractKnowledgeWorkspace'
import type { Contract, ContractStatus, ContractType } from '@/types/contract'
import type {
  MappingLifecycleAction,
  QuarantinedRecordDto,
  SourceSystemRecord,
} from '@/types/integrations'

type ContractIntelTab =
  | 'registry'
  | 'knowledge'
  | 'discovered'
  | 'exceptions'
  | 'master-mappings'
  | 'versions'
  | 'intake'

const VALID_TABS: ContractIntelTab[] = [
  'registry',
  'knowledge',
  'discovered',
  'exceptions',
  'master-mappings',
  'versions',
  'intake',
]

export function ContractsPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { user, can, requiredRolesFor } = useAuthRole()
  const { notify } = useToast()

  const rawTab = searchParams.get('tab') as ContractIntelTab | null
  const activeTab: ContractIntelTab = rawTab && VALID_TABS.includes(rawTab) ? rawTab : 'registry'

  const [search, setSearch] = React.useState(searchParams.get('q') ?? '')
  const [status, setStatus] = React.useState<ContractStatus | 'ALL'>('ALL')
  const [contractType, setContractType] = React.useState<ContractType | 'ALL'>('ALL')
  const [createOpen, setCreateOpen] = React.useState(false)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  // Contract Quarantine map dialog
  const [mapQuarantineTarget, setMapQuarantineTarget] =
    React.useState<QuarantinedRecordDto | null>(null)
  const [selectedContractId, setSelectedContractId] = React.useState('')
  const [resolutionNote, setResolutionNote] = React.useState('')

  // Create External Contract Master Mapping dialog
  const [newMapOpen, setNewMapOpen] = React.useState(false)
  const [newMapSourceId, setNewMapSourceId] = React.useState('')
  const [newMapExtId, setNewMapExtId] = React.useState('')
  const [newMapContractId, setNewMapContractId] = React.useState('')

  const canShowManualFallback = canUseManualMasterFallback(user.role, can, 'contract')
  const canEditMapping = can('mapping:edit')
  const canVerifyMapping = can('supplier:verify_mapping')
  const canResolveQuarantine = can('mapping:resolve_quarantine')
  const canSync = can('integrations:sync')

  React.useEffect(() => {
    const q = searchParams.get('q')
    if (q !== null) setSearch(q)
  }, [searchParams])

  const setActiveTab = (next: ContractIntelTab) => {
    const nextParams = new URLSearchParams(searchParams)
    if (next === 'registry') nextParams.delete('tab')
    else nextParams.set('tab', next)
    setSearchParams(nextParams)
  }

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [contractsRes, suppliersRes, quarRes, srcRes, docsRes] = await Promise.all([
        contractService.list({ search, status, contractType }, signal),
        supplierService.list({}, signal),
        integrationsApi
          .listQuarantine({ status: 'ALL', limit: 200 }, { signal })
          .catch(() => ({ data: [] as QuarantinedRecordDto[] })),
        integrationsApi
          .listSources({ signal })
          .catch(() => ({ data: [] as SourceSystemRecord[] })),
        governanceService.listDocuments(signal).catch(() => ({ data: [] })),
      ])

      const unifiedRes = await loadUnifiedMappingsWithNotice(
        { entityType: 'CONTRACT', limit: 200 },
        { signal, sources: srcRes.data }
      ).catch(() => ({
        mappings: { items: [], totalCount: 0, limit: 200, offset: 0 },
        unifiedEndpointError: null,
        usedLegacyFallback: false,
      }))

      const sourceMap = new Map<string, SourceSystemRecord>()
      srcRes.data.forEach((s) => sourceMap.set(s.id, s))

      const contractMappingsById = new Map<string, string[]>()
      for (const m of unifiedRes.mappings.items) {
        if (!m.canonicalEntityId) continue
        const list = contractMappingsById.get(m.canonicalEntityId) ?? []
        list.push(`${m.sourceSystemCode ?? 'SRC'}:${m.externalEntityId}`)
        contractMappingsById.set(m.canonicalEntityId, list)
      }

      const contractQuarantines = quarRes.data.filter((q) => {
        const reason = q.quarantineReasonCode.toUpperCase()
        const etype = q.sourceEntityType.toUpperCase()
        return (
          reason.includes('CONTRACT') ||
          etype === 'MASTER_MAPPING' ||
          reason === 'UNVERIFIED_MASTER_MAPPING' ||
          reason === 'INACTIVE_MASTER_MAPPING' ||
          (reason === 'MISSING_PARENT' &&
            Boolean(
              q.resolvedContractId ||
                q.reasonDetail.toLowerCase().includes('contract')
            ))
        )
      })

      const contractDocs = docsRes.data.filter((d) => Boolean(d.contractId))

      return {
        contracts: contractsRes.data,
        suppliers: suppliersRes.data,
        contractMappings: unifiedRes.mappings.items,
        contractMappingsById,
        contractQuarantines,
        sources: srcRes.data,
        sourceMap,
        contractDocs,
      }
    },
    [search, status, contractType]
  )

  const handleMasterMappingAction = async (mappingId: string, action: MappingLifecycleAction) => {
    setBusyId(mappingId)
    try {
      await integrationsApi.patchMasterMapping(mappingId, {
        action,
        note: `${action} from Contract Intelligence`,
        reason: action === 'DEACTIVATE' || action === 'DEPRECATE' ? `${action} via UI` : undefined,
      })
      notify({
        tone: 'success',
        title: `Contract Mapping ${action} Applied`,
        description: 'External master mapping updated in PostgreSQL.',
      })
      refetch()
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

  const handleCreateContractMapping = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newMapSourceId || !newMapExtId.trim() || !newMapContractId) return
    setBusyId('new-master-map')
    try {
      await integrationsApi.createMasterMapping({
        sourceSystemId: newMapSourceId,
        entityType: 'CONTRACT',
        externalEntityId: newMapExtId.trim(),
        contractId: newMapContractId,
        verified: false,
      })
      notify({
        tone: 'success',
        title: 'External Contract Mapping Registered (Unverified)',
        description: 'Awaiting independent SoD verification before ingestion matching activates.',
      })
      setNewMapOpen(false)
      setNewMapExtId('')
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({
        tone: 'error',
        title: 'Registration Failed',
        description: `${norm.userMessage} (${norm.code})`,
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleQuarantineAction = async (
    rec: QuarantinedRecordDto,
    action: 'MAP_PENDING_REPLAY' | 'VERIFY_MAPPING_AND_REPLAY' | 'SUPPRESS',
    contractIdArg?: string,
    noteArg?: string
  ) => {
    setBusyId(rec.id)
    try {
      await integrationsApi.resolveQuarantine(rec.id, {
        action,
        resolvedContractId: action === 'MAP_PENDING_REPLAY' ? contractIdArg || null : null,
        resolutionNote:
          (noteArg ?? '').trim() || `Resolved (${action}) via Contract Intelligence`,
      })
      notify({
        tone: 'success',
        title: `Contract Quarantine Updated (${action})`,
        description: `${rec.externalRecordId} updated cleanly.`,
      })
      setMapQuarantineTarget(null)
      setResolutionNote('')
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({
        tone: 'error',
        title: 'Resolution Failed',
        description: `${norm.userMessage} (${norm.code})`,
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleReplayQuarantine = async (rec: QuarantinedRecordDto) => {
    setBusyId(rec.id)
    try {
      const res = await integrationsApi.replayQuarantine({
        recordIds: [rec.id],
        maxRecords: 1,
      })
      notify({
        tone: res.data.replayedCount > 0 ? 'success' : 'info',
        title: 'Replay Executed',
        description: `Replayed: ${res.data.replayedCount}, still quarantined: ${res.data.stillQuarantinedCount}.`,
      })
      refetch()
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

  const hasFilters = Boolean(search || status !== 'ALL' || contractType !== 'ALL')

  const resetFilters = () => {
    setSearch('')
    setStatus('ALL')
    setContractType('ALL')
    const nextParams = new URLSearchParams(searchParams)
    nextParams.delete('q')
    setSearchParams(nextParams)
  }

  const summary = React.useMemo(
    () => computeContractDirectorySummary(data?.contracts ?? []),
    [data?.contracts]
  )

  const columns = React.useMemo<ColumnDef<Contract, unknown>[]>(
    () => [
      {
        accessorKey: 'contractNumber',
        header: 'Contract ID',
        cell: ({ row }) => (
          <div>
            <div className="font-mono text-xs font-semibold text-blue-700">
              {row.original.contractNumber}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              {row.original.currency} • {row.original.paymentTerms}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Agreement & Supplier',
        cell: ({ row }) => (
          <div className="min-w-[240px]">
            <div className="font-medium text-slate-900 line-clamp-1">{row.original.title}</div>
            <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
              <Link
                to={`/suppliers/${row.original.supplierId}`}
                onClick={(e) => e.stopPropagation()}
                className="text-slate-700 hover:text-blue-700 hover:underline"
              >
                {row.original.supplierName}
              </Link>
              <span>•</span>
              <span>{row.original.contractType}</span>
            </div>
          </div>
        ),
      },
      {
        id: 'externalMappings',
        header: 'External Mappings',
        cell: ({ row }) => {
          const refs = data?.contractMappingsById.get(row.original.id) ?? []
          if (refs.length === 0) {
            return <span className="text-[11px] text-slate-400">Unmapped</span>
          }
          return (
            <div className="flex flex-wrap gap-1 max-w-[190px]">
              {refs.map((r) => (
                <Badge key={r} variant="slate" className="font-mono text-[10px]">
                  {r}
                </Badge>
              ))}
            </div>
          )
        },
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'totalContractValueUsd',
        header: 'Contract Value',
        cell: ({ row }) => (
          <div className="tabular-nums">
            <div className="font-semibold text-slate-900">
              {formatCurrency(row.original.totalContractValueUsd, true)}
            </div>
            <div className="text-[11px] text-slate-500">
              YTD {formatCurrency(row.original.ytdInvoicedSpendUsd, true)}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'expirationDate',
        header: 'Expiration',
        cell: ({ row }) => (
          <span className="text-xs text-slate-700 tabular-nums">
            {row.original.expirationDate ? formatDate(row.original.expirationDate) : '—'}
          </span>
        ),
      },
      {
        accessorKey: 'identifiedExposureUsd',
        header: 'Open Exposure',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.identifiedExposureUsd > 0 ? 'text-red-700' : 'text-slate-500'
            }`}
          >
            {formatCurrency(row.original.identifiedExposureUsd)}
          </span>
        ),
      },
    ],
    [data?.contractMappingsById]
  )

  const openContractExceptions = (data?.contractQuarantines ?? []).filter(
    (q) => q.resolutionStatus === 'OPEN' || q.resolutionStatus === 'MAPPED_PENDING_REPLAY'
  ).length

  const totalObligations = (data?.contracts ?? []).reduce(
    (acc, c) => acc + c.obligations.length,
    0
  )
  const verifiedObligations = (data?.contracts ?? []).reduce(
    (acc, c) =>
      acc + c.obligations.filter((o) => o.activationState === 'Verified Active').length,
    0
  )

  return (
    <div className="space-y-5">
      <PageHeader
        title="Contract Intelligence"
        description="Canonical contract registry, external CLM/ERP contract mappings, obligation verification posture, and planned contract versioning."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={refetch}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/integrations')}>
              <Plug className="h-3.5 w-3.5" />
              Integrations Hub
            </Button>
            {canShowManualFallback && (
              <Button size="sm" variant="outline" onClick={() => setCreateOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                Manual Fallback
              </Button>
            )}
          </>
        }
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-950">
        <div className="flex items-start gap-2.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
          <span>
            <strong>Integration-First Contract Architecture:</strong> Customer CLM and ERP systems own contract master records. Map external contract references under <strong>External Master Mappings</strong> to correlate POs, receipts, and invoices accurately. Automated <code>CONTRACT</code> / <code>CONTRACT_AMENDMENT</code> ingestion is planned for the upcoming versioning phase.
          </span>
        </div>
        {canShowManualFallback && (
          <span className="font-mono text-[11px] text-blue-800">
            Fallback enabled ({user.roleLabel})
          </span>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Contract Registry"
          value={String(summary.count)}
          subtitle={`Total value ${formatCurrency(summary.totalValueUsd, true)}`}
          tone="blue"
          icon={<FileText className="h-4 w-4" />}
        />
        <KpiCard
          label="External Contract Mappings"
          value={String(data?.contractMappings.length ?? 0)}
          subtitle="Linked CLM / ERP contract IDs"
          tone="default"
          icon={<Link2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Contract Mapping Exceptions"
          value={String(openContractExceptions)}
          subtitle="Quarantined unmapped contract refs"
          tone={openContractExceptions > 0 ? 'amber' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Verified Obligations"
          value={`${verifiedObligations} / ${totalObligations}`}
          subtitle={`Avg. compliance ${formatPercent(summary.avgCompliancePct)}`}
          tone="emerald"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
      </div>

      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as ContractIntelTab)}>
        <TabsList>
          <TabsTrigger value="registry">Contract Registry ({summary.count})</TabsTrigger>
          <TabsTrigger value="knowledge">Contract Knowledge & Obligations</TabsTrigger>
          <TabsTrigger value="discovered">Discovered Contracts (Planned)</TabsTrigger>
          <TabsTrigger value="master-mappings">
            External Master Mappings ({data?.contractMappings.length ?? 0})
          </TabsTrigger>
          <TabsTrigger value="exceptions">
            Mapping Exceptions ({openContractExceptions})
          </TabsTrigger>
          <TabsTrigger value="versions">Version History (Planned)</TabsTrigger>
          <TabsTrigger value="intake">Document Intake & Obligations</TabsTrigger>
        </TabsList>

        <TabsContent value="registry">
          {isLoading ? (
            <LoadingState variant="table" rows={6} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <DataTable
              columns={columns}
              data={data?.contracts ?? []}
              pageSize={10}
              onRowClick={(c) => navigate(`/contracts/${c.id}`)}
              emptyTitle="No contracts match your current filters"
              emptyDescription="Reset filters to view all governed contracts."
              emptyAction={
                hasFilters ? (
                  <Button variant="outline" size="sm" onClick={resetFilters}>
                    Clear Filters
                  </Button>
                ) : undefined
              }
              toolbar={
                <FilterBar
                  searchValue={search}
                  onSearchChange={setSearch}
                  searchPlaceholder="Search contract ID, title, supplier, owner..."
                  hasActiveFilters={hasFilters}
                  onResetFilters={resetFilters}
                >
                  <Select
                    value={status}
                    onValueChange={(v) => setStatus(v as ContractStatus | 'ALL')}
                  >
                    <SelectTrigger className="w-[155px]">
                      <SelectValue placeholder="Status" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ALL">All Statuses</SelectItem>
                      <SelectItem value="Active">Active</SelectItem>
                      <SelectItem value="Under Audit">Under Audit</SelectItem>
                      <SelectItem value="Expiring Soon">Expiring Soon</SelectItem>
                      <SelectItem value="In Renewal">In Renewal</SelectItem>
                      <SelectItem value="Draft">Draft</SelectItem>
                    </SelectContent>
                  </Select>

                  <Select
                    value={contractType}
                    onValueChange={(v) => setContractType(v as ContractType | 'ALL')}
                  >
                    <SelectTrigger className="w-[215px]">
                      <SelectValue placeholder="Agreement Type" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ALL">All Agreement Types</SelectItem>
                      <SelectItem value="Master Supply Agreement">Master Supply Agreement</SelectItem>
                      <SelectItem value="Equipment Maintenance SLA">Equipment Maintenance SLA</SelectItem>
                      <SelectItem value="Blanket Purchase Agreement">Blanket Purchase Agreement</SelectItem>
                      <SelectItem value="Tolling & Subcontracting">Tolling & Subcontracting</SelectItem>
                      <SelectItem value="Logistics & Freight Framework">Logistics & Freight Framework</SelectItem>
                    </SelectContent>
                  </Select>
                </FilterBar>
              }
            />
          )}
        </TabsContent>

        <TabsContent value="knowledge">
          <ContractKnowledgeWorkspace />
        </TabsContent>

        <TabsContent value="discovered">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Clock className="h-4 w-4 text-slate-500" />
                    Automated CLM / ERP Contract Discovery
                  </CardTitle>
                  <CardDescription>
                    Ingestion pipeline for <code>CONTRACT</code> and <code>CONTRACT_AMENDMENT</code> source events.
                  </CardDescription>
                </div>
                <StatusBadge status="PLANNED_FUTURE" showDot={false} />
              </div>
            </CardHeader>
            <CardContent className="space-y-3 text-xs text-slate-600">
              <EmptyState
                icon={<Plug className="h-5 w-5 text-slate-400" />}
                title="Planned Capability — Contract Ingestion Not Yet Implemented"
                description="Live backend ingestion currently supports SUPPLIER, operational Goods/Services transactions, and MASTER_MAPPING (CONTRACT). Automated discovery of net-new contracts and amendments from CLM/ERP systems is designed in Task 2D.4.5A and scheduled for the upcoming Contract Versioning milestone."
                action={
                  <Button size="sm" variant="outline" onClick={() => setActiveTab('master-mappings')}>
                    Manage External Contract Mappings Instead
                  </Button>
                }
              />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="master-mappings">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Link2 className="h-4 w-4 text-blue-700" />
                    External Contract Master Mappings (SoD Verified)
                  </CardTitle>
                  <CardDescription>
                    Live <code>external_master_mappings (entity_type = &apos;CONTRACT&apos;)</code> connecting ERP/CLM agreement IDs to canonical SCC contracts.
                  </CardDescription>
                </div>
                {canEditMapping && (
                  <Button
                    size="sm"
                    onClick={() => {
                      setNewMapSourceId(data?.sources[0]?.id ?? '')
                      setNewMapContractId(data?.contracts[0]?.id ?? '')
                      setNewMapOpen(true)
                    }}
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Map External Contract ID
                  </Button>
                )}
              </div>
            </CardHeader>
            <CardContent>
              {!canVerifyMapping && !canEditMapping && (
                <div className="mb-3">
                  <PermissionNotice
                    actionLabel="create, verify, or modify external contract mappings"
                    requiredRoles={requiredRolesFor('mapping:edit')}
                  />
                </div>
              )}

              {(data?.contractMappings.length ?? 0) === 0 ? (
                <EmptyState
                  icon={<Link2 className="h-5 w-5 text-slate-400" />}
                  title="No external contract mappings found"
                  description="Map an external CLM or ERP contract code to link incoming Purchase Orders and Service Rate Cards."
                />
              ) : (
                <div className="overflow-x-auto rounded-md border border-slate-200">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-200 bg-slate-50 text-[11px] font-medium text-slate-500">
                      <tr>
                        <th className="px-3.5 py-2.5">Source System</th>
                        <th className="px-3.5 py-2.5">External Contract ID</th>
                        <th className="px-3.5 py-2.5">Canonical Contract</th>
                        <th className="px-3.5 py-2.5">Verification</th>
                        <th className="px-3.5 py-2.5">Lifecycle</th>
                        <th className="px-3.5 py-2.5 text-right">Actions (SoD)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {(data?.contractMappings ?? []).map((m) => (
                        <tr key={m.id} className="hover:bg-slate-50">
                          <td className="px-3.5 py-2.5 text-slate-700">
                            {m.sourceSystemName ?? m.sourceSystemCode ?? m.sourceSystemId ?? '—'}
                          </td>
                          <td className="px-3.5 py-2.5 font-mono font-semibold text-slate-900">
                            {m.externalEntityId}
                            {m.isPrimarySource && (
                              <span className="ml-1.5 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                                PRIMARY
                              </span>
                            )}
                          </td>
                          <td className="px-3.5 py-2.5">
                            {m.canonicalEntityId ? (
                              <Link
                                to={`/contracts/${m.canonicalEntityId}`}
                                className="font-mono font-semibold text-blue-700 hover:underline"
                              >
                                {m.canonicalCode ?? m.canonicalEntityId.slice(0, 8)}
                              </Link>
                            ) : (
                              '—'
                            )}
                            <div className="text-[11px] text-slate-500">{m.canonicalName ?? ''}</div>
                          </td>
                          <td className="px-3.5 py-2.5">
                            <StatusBadge status={m.verified ? 'VERIFIED' : 'UNVERIFIED'} />
                          </td>
                          <td className="px-3.5 py-2.5">
                            <StatusBadge status={m.mappingStatus} />
                          </td>
                          <td className="px-3.5 py-2.5 text-right">
                            <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                              {!m.verified && (canVerifyMapping || canEditMapping) && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={busyId === m.id}
                                  onClick={() => void handleMasterMappingAction(m.id, 'VERIFY')}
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
                                    disabled={busyId === m.id}
                                    onClick={() => void handleMasterMappingAction(m.id, 'SET_PRIMARY')}
                                    className="h-7 text-[11px]"
                                  >
                                    Set Primary
                                  </Button>
                                )}
                              {m.mappingStatus === 'ACTIVE' && (canVerifyMapping || canEditMapping) && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  disabled={busyId === m.id}
                                  onClick={() => void handleMasterMappingAction(m.id, 'DEPRECATE')}
                                  className="h-7 text-[11px] text-amber-700 hover:bg-amber-50"
                                >
                                  Deprecate
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="exceptions">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-sm">
                <AlertTriangle className="h-4 w-4 text-amber-600" />
                Contract Mapping & Parent Resolution Exceptions
              </CardTitle>
              <CardDescription>
                Live quarantined events blocked on missing or unverified contract mappings (<code>POST /integrations/quarantine/*</code>).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {(data?.contractQuarantines.length ?? 0) === 0 ? (
                <EmptyState
                  icon={<CheckCircle2 className="h-5 w-5 text-emerald-600" />}
                  title="No contract mapping exceptions open"
                  description="All ingested operational records resolved their contract references cleanly."
                />
              ) : (
                (data?.contractQuarantines ?? []).map((rec) => {
                  const src = data?.sourceMap.get(rec.sourceSystemId)
                  const isOpen = rec.resolutionStatus === 'OPEN'
                  const isPendingReplay = rec.resolutionStatus === 'MAPPED_PENDING_REPLAY'
                  const isUnverifiedMaster =
                    rec.quarantineReasonCode === 'UNVERIFIED_MASTER_MAPPING' ||
                    rec.quarantineReasonCode === 'INACTIVE_MASTER_MAPPING'

                  return (
                    <div
                      key={rec.id}
                      className="rounded-lg border border-slate-200 bg-white p-4 space-y-2.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-semibold text-slate-900">
                            {rec.externalRecordId}
                          </span>
                          <Badge variant="slate">{rec.sourceEntityType}</Badge>
                          <Badge variant="amber">{rec.quarantineReasonCode}</Badge>
                          <StatusBadge status={rec.resolutionStatus} />
                        </div>
                        <span className="font-mono text-[11px] text-slate-500">
                          {formatDateTime(rec.createdAt)}
                        </span>
                      </div>
                      <div className="text-slate-600">
                        Source: <strong>{src ? `${src.name} (${src.systemCode})` : rec.sourceSystemId}</strong> • {rec.reasonDetail}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        {isOpen && canResolveQuarantine && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyId === rec.id}
                            onClick={() => {
                              setMapQuarantineTarget(rec)
                              setSelectedContractId(data?.contracts[0]?.id ?? '')
                              setResolutionNote('')
                            }}
                          >
                            Map to Canonical Contract
                          </Button>
                        )}
                        {isOpen && isUnverifiedMaster && (canVerifyMapping || canEditMapping) && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyId === rec.id}
                            onClick={() =>
                              void handleQuarantineAction(
                                rec,
                                'VERIFY_MAPPING_AND_REPLAY',
                                undefined,
                                'Verified master contract mapping for replay'
                              )
                            }
                          >
                            Verify Master Mapping & Replay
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
                                'Suppressed obsolete contract quarantine event'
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
                            onClick={() => void handleReplayQuarantine(rec)}
                          >
                            Replay Quarantined
                          </Button>
                        )}
                      </div>
                    </div>
                  )
                })
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="versions">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <GitBranch className="h-4 w-4 text-slate-500" />
                    Contract Version History & Immutable Amendment Timeline
                  </CardTitle>
                  <CardDescription>
                    Point-in-time commercial snapshots, amendment diffs, and future-scheduled effective windows.
                  </CardDescription>
                </div>
                <StatusBadge status="PLANNED_FUTURE" showDot={false} />
              </div>
            </CardHeader>
            <CardContent>
              <EmptyState
                icon={<GitBranch className="h-5 w-5 text-slate-400" />}
                title="Immutable Contract Versioning Is Planned (Not Implemented Yet)"
                description="Portfolio-wide immutable term snapshots, side-by-side price/SLA diffs, and point-in-time AssuranceRun version pinning require the upcoming Contract Versioning milestone (Migration 0007). Open any individual contract from Contract Registry to view currently stored baseline rows."
              />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="intake">
          <div className="space-y-4">
            <Card>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="text-sm">
                      Document Intake & Obligation Verification Status
                    </CardTitle>
                    <CardDescription>
                      Live PostgreSQL contract documents and human obligation verification vs planned automated extraction.
                    </CardDescription>
                  </div>
                  <StatusBadge status="PLANNED_FUTURE" showDot={false} />
                </div>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2 text-xs">
                <div className="rounded-md border border-emerald-200 bg-emerald-50/50 p-3.5 space-y-1">
                  <div className="font-semibold text-emerald-950">
                    Operational Today (Live Backend APIs)
                  </div>
                  <p className="text-emerald-900/85">
                    • Controlled contract document metadata indexed in <code>GET/POST /api/v1/documents</code> ({data?.contractDocs.length ?? 0} contract-linked documents).
                    <br />• Human governance gate (<code>Verify &amp; Activate</code>) persisted via <code>POST /api/v1/contracts/&#123;id&#125;/obligations/&#123;oid&#125;/verify</code> ({verifiedObligations} of {totalObligations} obligations verified).
                  </p>
                </div>
                <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 space-y-1">
                  <div className="font-semibold text-slate-900">
                    Planned Capability (Not Operational Yet)
                  </div>
                  <p className="text-slate-600">
                    • Automated PDF/DOCX binary upload, OCR ingestion queue, and LLM clause extraction are planned future capabilities and are not connected in the current release.
                  </p>
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>

      {/* Map Contract Quarantine Dialog */}
      <Dialog
        open={!!mapQuarantineTarget}
        onOpenChange={(o) => !o && setMapQuarantineTarget(null)}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Map Quarantined Record to Contract</DialogTitle>
            <DialogDescription>
              Select the authoritative contract for {mapQuarantineTarget?.externalRecordId}. This records a verified contract master mapping for replay.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <Select value={selectedContractId} onValueChange={setSelectedContractId}>
              <SelectTrigger>
                <SelectValue placeholder="Choose canonical contract..." />
              </SelectTrigger>
              <SelectContent>
                {(data?.contracts ?? []).map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.contractNumber} — {c.title}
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
            <Button variant="outline" onClick={() => setMapQuarantineTarget(null)}>
              Cancel
            </Button>
            <Button
              disabled={
                !selectedContractId ||
                resolutionNote.trim().length < 3 ||
                (mapQuarantineTarget ? busyId === mapQuarantineTarget.id : false)
              }
              onClick={() =>
                mapQuarantineTarget &&
                void handleQuarantineAction(
                  mapQuarantineTarget,
                  'MAP_PENDING_REPLAY',
                  selectedContractId,
                  resolutionNote
                )
              }
            >
              Confirm Contract Mapping
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Create External Contract Master Mapping Dialog */}
      <Dialog open={newMapOpen} onOpenChange={setNewMapOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Map External Contract Identifier</DialogTitle>
            <DialogDescription>
              Register an unverified <code>CONTRACT</code> mapping in PostgreSQL. A separate authorized reviewer must verify it (SoD) before automated ingestion uses it.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateContractMapping} className="space-y-3">
            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-700">Source System</label>
              <Select value={newMapSourceId} onValueChange={setNewMapSourceId}>
                <SelectTrigger>
                  <SelectValue placeholder="Select source system" />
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
              <label className="text-xs font-medium text-slate-700">External Contract ID</label>
              <Input
                value={newMapExtId}
                onChange={(e) => setNewMapExtId(e.target.value)}
                placeholder="e.g. CLM-4600018291"
                required
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-700">Canonical SCC Contract</label>
              <Select value={newMapContractId} onValueChange={setNewMapContractId}>
                <SelectTrigger>
                  <SelectValue placeholder="Select contract" />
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

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setNewMapOpen(false)}>
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={!newMapSourceId || !newMapExtId.trim() || !newMapContractId || busyId === 'new-master-map'}
              >
                Register (Unverified)
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {canShowManualFallback && data?.suppliers && (
        <CreateContractDialog
          open={createOpen}
          onOpenChange={setCreateOpen}
          suppliers={data.suppliers}
          onCreated={() => refetch()}
        />
      )}
    </div>
  )
}
