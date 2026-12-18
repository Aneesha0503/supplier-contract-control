import * as React from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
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
import { StatusBadge } from '@/components/shared/StatusBadge'
import { KpiCard } from '@/components/shared/KpiCard'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useAsyncData } from '@/hooks/useAsyncData'
import { supplierService } from '@/services/supplierService'
import { integrationsApi } from '@/services/integrationsApi'
import { loadUnifiedMappingsWithNotice } from '@/features/integrations/utils/loadUnifiedMappingsWithNotice'
import { canUseManualMasterFallback } from '@/domain/permissions'
import { formatCurrency, formatDateTime } from '@/domain/formatters'
import { CreateSupplierDialog } from './components/CreateSupplierDialog'
import { SupplierIdentityQueueTab } from './components/SupplierIdentityQueueTab'
import type { RiskLevel, Supplier, SupplierStatus, SupplierTier } from '@/types/supplier'
import type { SourceSystemRecord } from '@/types/integrations'

type SupplierIntelTab = 'registry' | 'discovered' | 'verified' | 'identity-queue' | 'provenance'

const VALID_TABS: SupplierIntelTab[] = [
  'registry',
  'discovered',
  'verified',
  'identity-queue',
  'provenance',
]

export function SuppliersPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { user, can } = useAuthRole()

  const rawTab = searchParams.get('tab') as SupplierIntelTab | null
  const activeTab: SupplierIntelTab = rawTab && VALID_TABS.includes(rawTab) ? rawTab : 'registry'

  const [search, setSearch] = React.useState(searchParams.get('q') ?? '')
  const [status, setStatus] = React.useState<SupplierStatus | 'ALL'>('ALL')
  const [tier, setTier] = React.useState<SupplierTier | 'ALL'>('ALL')
  const [riskLevel, setRiskLevel] = React.useState<RiskLevel | 'ALL'>('ALL')
  const [originFilter, setOriginFilter] = React.useState<string>('ALL')
  const [createOpen, setCreateOpen] = React.useState(false)

  const canShowManualFallback = canUseManualMasterFallback(user.role, can, 'supplier')

  React.useEffect(() => {
    const q = searchParams.get('q')
    if (q !== null) setSearch(q)
  }, [searchParams])

  const setActiveTab = (next: SupplierIntelTab) => {
    const nextParams = new URLSearchParams(searchParams)
    if (next === 'registry') nextParams.delete('tab')
    else nextParams.set('tab', next)
    setSearchParams(nextParams)
  }

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [supRes, srcRes, quarRes] = await Promise.all([
        supplierService.list({ search, status, tier, riskLevel }, signal),
        integrationsApi.listSources({ signal }).catch(() => ({ data: [] as SourceSystemRecord[] })),
        integrationsApi
          .listQuarantine({ status: 'ALL', limit: 200 }, { signal })
          .catch(() => ({ data: [] })),
      ])

      const mapRes = await loadUnifiedMappingsWithNotice(
        { entityType: 'SUPPLIER', limit: 200 },
        { signal, sources: srcRes.data }
      ).catch(() => ({
        mappings: { items: [], totalCount: 0, limit: 200, offset: 0 },
        unifiedEndpointError: null,
        usedLegacyFallback: false,
      }))

      const sourceMap = new Map<string, SourceSystemRecord>()
      srcRes.data.forEach((s) => sourceMap.set(s.id, s))

      const unverifiedSupplierIds = new Set(
        mapRes.mappings.items
          .filter((m) => !m.verified && m.canonicalEntityId)
          .map((m) => m.canonicalEntityId as string)
      )

      const openIdentityQuarantines = quarRes.data.filter(
        (q) =>
          (q.resolutionStatus === 'OPEN' || q.resolutionStatus === 'MAPPED_PENDING_REPLAY') &&
          (q.sourceEntityType.toUpperCase() === 'SUPPLIER' ||
            q.sourceEntityType.toUpperCase() === 'SUPPLIER_REF' ||
            q.quarantineReasonCode.toUpperCase().includes('SUPPLIER'))
      )

      return {
        suppliers: supRes.data,
        sourceMap,
        unverifiedSupplierIds,
        openIdentityQuarantineCount: openIdentityQuarantines.length,
        unverifiedMappingsCount: mapRes.mappings.items.filter((m) => !m.verified).length,
      }
    },
    [search, status, tier, riskLevel]
  )

  const suppliers = React.useMemo(() => {
    const base = data?.suppliers ?? []
    if (originFilter === 'ALL') return base
    return base.filter((s) => (s.recordOrigin ?? 'MANUAL').toUpperCase() === originFilter)
  }, [data?.suppliers, originFilter])

  const discoveredSuppliers = React.useMemo(() => {
    const unverifiedSet = data?.unverifiedSupplierIds ?? new Set<string>()
    return suppliers.filter(
      (s) =>
        (s.recordOrigin === 'INTEGRATED' && s.identityVerificationStatus !== 'VERIFIED') ||
        unverifiedSet.has(s.id) ||
        s.candidateReviewStatus === 'PENDING'
    )
  }, [suppliers, data?.unverifiedSupplierIds])

  const verifiedSuppliers = React.useMemo(() => {
    const unverifiedSet = data?.unverifiedSupplierIds ?? new Set<string>()
    return suppliers.filter(
      (s) =>
        (s.identityVerificationStatus === 'VERIFIED' || !s.identityVerificationStatus) &&
        !unverifiedSet.has(s.id) &&
        s.candidateReviewStatus !== 'PENDING'
    )
  }, [suppliers, data?.unverifiedSupplierIds])

  const hasFilters = Boolean(
    search || status !== 'ALL' || tier !== 'ALL' || riskLevel !== 'ALL' || originFilter !== 'ALL'
  )

  const resetFilters = () => {
    setSearch('')
    setStatus('ALL')
    setTier('ALL')
    setRiskLevel('ALL')
    setOriginFilter('ALL')
    const nextParams = new URLSearchParams(searchParams)
    nextParams.delete('q')
    setSearchParams(nextParams)
  }

  const columns = React.useMemo<ColumnDef<Supplier, unknown>[]>(
    () => [
      {
        accessorKey: 'legalName',
        header: 'Canonical Supplier & Reference',
        cell: ({ row }) => {
          const s = row.original
          const origin = s.recordOrigin ?? 'MANUAL'
          return (
            <div className="min-w-[230px]">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-semibold text-slate-900">{s.legalName}</span>
                <StatusBadge status={origin} showDot={false} />
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                <span className="font-mono text-[11px]">{s.code}</span>
                <span>•</span>
                <span>{s.country}</span>
                {s.legalEntityId && (
                  <>
                    <span>•</span>
                    <span className="font-mono text-[10px]">
                      LE:{s.legalEntityId.slice(0, 8)}
                    </span>
                  </>
                )}
              </div>
            </div>
          )
        },
      },
      {
        id: 'sourceProvenance',
        header: 'Source & External ID',
        cell: ({ row }) => {
          const s = row.original
          const src = s.sourceSystemId ? data?.sourceMap.get(s.sourceSystemId) : undefined
          return (
            <div className="text-xs whitespace-nowrap">
              <div className="font-medium text-slate-800">
                {src ? src.name : s.recordOrigin === 'MANUAL' ? 'Manual Entry (SCC)' : s.recordOrigin ?? 'Seeded'}
              </div>
              <div className="font-mono text-[11px] text-slate-500">
                {s.externalRecordId ?? '—'}
              </div>
            </div>
          )
        },
      },
      {
        id: 'identityVerification',
        header: 'Identity & Sync',
        cell: ({ row }) => {
          const s = row.original
          return (
            <div className="flex flex-col gap-1 items-start">
              <StatusBadge status={s.identityVerificationStatus ?? 'VERIFIED'} />
              <StatusBadge status={s.syncStatus ?? 'UNSYNCED'} showDot={false} />
            </div>
          )
        },
      },
      {
        accessorKey: 'lastSyncedAt',
        header: 'Last Synchronized',
        cell: ({ row }) => (
          <span className="font-mono text-[11px] text-slate-600 tabular-nums whitespace-nowrap">
            {row.original.lastSyncedAt ? formatDateTime(row.original.lastSyncedAt) : 'Not synced'}
          </span>
        ),
      },
      {
        id: 'findings',
        header: 'Contracts & Findings',
        cell: ({ row }) => (
          <div className="text-xs tabular-nums whitespace-nowrap">
            <div className="font-medium text-slate-800">
              {row.original.activeContractCount} contracts
            </div>
            <div className="text-[11px] text-slate-500">
              {row.original.openExceptionCount} open cases
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'identifiedExposureUsd',
        header: 'Open Exposure',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums whitespace-nowrap ${
              row.original.identifiedExposureUsd > 0 ? 'text-red-700' : 'text-slate-500'
            }`}
          >
            {formatCurrency(row.original.identifiedExposureUsd)}
          </span>
        ),
      },
    ],
    [data?.sourceMap]
  )

  const provenanceColumns = React.useMemo<ColumnDef<Supplier, unknown>[]>(
    () => [
      {
        accessorKey: 'legalName',
        header: 'Supplier',
        cell: ({ row }) => (
          <div>
            <div className="font-semibold text-slate-900">{row.original.legalName}</div>
            <div className="font-mono text-[11px] text-slate-500">{row.original.code}</div>
          </div>
        ),
      },
      {
        id: 'origin',
        header: 'Origin & Source System',
        cell: ({ row }) => {
          const s = row.original
          const src = s.sourceSystemId ? data?.sourceMap.get(s.sourceSystemId) : undefined
          return (
            <div className="space-y-0.5 text-xs">
              <StatusBadge status={s.recordOrigin ?? 'MANUAL'} showDot={false} />
              <div className="text-slate-600">{src ? `${src.name} (${src.systemCode})` : '—'}</div>
            </div>
          )
        },
      },
      {
        accessorKey: 'externalRecordId',
        header: 'External ID / Version',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="text-slate-900">{row.original.externalRecordId ?? '—'}</div>
            <div className="text-[11px] text-slate-500">
              v:{row.original.externalVersion ?? '—'}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'sourceUpdatedAt',
        header: 'Source Updated',
        cell: ({ row }) => (
          <span className="font-mono text-[11px] text-slate-600 whitespace-nowrap">
            {row.original.sourceUpdatedAt ? formatDateTime(row.original.sourceUpdatedAt) : '—'}
          </span>
        ),
      },
      {
        accessorKey: 'lastSyncedAt',
        header: 'Last Synced',
        cell: ({ row }) => (
          <span className="font-mono text-[11px] text-slate-600 whitespace-nowrap">
            {row.original.lastSyncedAt ? formatDateTime(row.original.lastSyncedAt) : '—'}
          </span>
        ),
      },
      {
        accessorKey: 'syncStatus',
        header: 'Sync Status',
        cell: ({ row }) => <StatusBadge status={row.original.syncStatus ?? 'UNSYNCED'} />,
      },
    ],
    [data?.sourceMap]
  )

  const integratedCount = suppliers.filter((s) => s.recordOrigin === 'INTEGRATED').length
  const manualCount = suppliers.filter((s) => (s.recordOrigin ?? 'MANUAL') === 'MANUAL').length

  const renderFilterToolbar = () => (
    <FilterBar
      searchValue={search}
      onSearchChange={setSearch}
      searchPlaceholder="Search name, code, country, owner..."
      hasActiveFilters={hasFilters}
      onResetFilters={resetFilters}
    >
      <Select value={originFilter} onValueChange={setOriginFilter}>
        <SelectTrigger className="w-[145px]">
          <SelectValue placeholder="Origin" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="ALL">All Origins</SelectItem>
          <SelectItem value="INTEGRATED">INTEGRATED</SelectItem>
          <SelectItem value="MANUAL">MANUAL</SelectItem>
          <SelectItem value="SEED">SEED</SelectItem>
        </SelectContent>
      </Select>

      <Select value={status} onValueChange={(v) => setStatus(v as SupplierStatus | 'ALL')}>
        <SelectTrigger className="w-[145px]">
          <SelectValue placeholder="Status" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="ALL">All Statuses</SelectItem>
          <SelectItem value="Active">Active</SelectItem>
          <SelectItem value="Under Review">Under Review</SelectItem>
          <SelectItem value="Probation">Probation</SelectItem>
          <SelectItem value="Suspended">Suspended</SelectItem>
        </SelectContent>
      </Select>

      <Select value={tier} onValueChange={(v) => setTier(v as SupplierTier | 'ALL')}>
        <SelectTrigger className="w-[135px]">
          <SelectValue placeholder="Tier" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="ALL">All Tiers</SelectItem>
          <SelectItem value="Strategic">Strategic</SelectItem>
          <SelectItem value="Preferred">Preferred</SelectItem>
          <SelectItem value="Approved">Approved</SelectItem>
          <SelectItem value="Under Watch">Under Watch</SelectItem>
        </SelectContent>
      </Select>

      <Select value={riskLevel} onValueChange={(v) => setRiskLevel(v as RiskLevel | 'ALL')}>
        <SelectTrigger className="w-[135px]">
          <SelectValue placeholder="Risk" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="ALL">All Risk</SelectItem>
          <SelectItem value="Critical">Critical</SelectItem>
          <SelectItem value="High">High</SelectItem>
          <SelectItem value="Medium">Medium</SelectItem>
          <SelectItem value="Low">Low</SelectItem>
        </SelectContent>
      </Select>
    </FilterBar>
  )

  return (
    <div className="space-y-5">
      <PageHeader
        title="Supplier Intelligence"
        description="Integration-first supplier registry, external identity provenance, candidate verification queue, and governance controls."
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
            <Button size="sm" onClick={() => setActiveTab('identity-queue')}>
              <Link2 className="h-3.5 w-3.5" />
              Identity Queue ({(data?.openIdentityQuarantineCount ?? 0) + (data?.unverifiedMappingsCount ?? 0)})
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

      {/* Integration-First Orientation Notice */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-950">
        <div className="flex items-start gap-2.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
          <span>
            <strong>Enterprise Integration-First Master Ownership:</strong> Authoritative supplier master records synchronize from customer ERP systems via <code>/api/v1/integrations/events</code>. SCC enforces human verification for candidate collisions and protects ERP-owned fields from overwrite.
          </span>
        </div>
        {canShowManualFallback && (
          <span className="font-mono text-[11px] text-blue-800">
            Role authorized for Manual Fallback ({user.roleLabel})
          </span>
        )}
      </div>

      {/* Directory Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Canonical Suppliers"
          value={String(suppliers.length)}
          subtitle={`${integratedCount} integrated • ${manualCount} manual-origin`}
          tone="blue"
          icon={<Building2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Discovered / Unverified"
          value={String(discoveredSuppliers.length)}
          subtitle="Awaiting identity or mapping sign-off"
          tone={discoveredSuppliers.length > 0 ? 'amber' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Identity Review Queue"
          value={String((data?.openIdentityQuarantineCount ?? 0) + (data?.unverifiedMappingsCount ?? 0))}
          subtitle={`${data?.openIdentityQuarantineCount ?? 0} quarantined • ${data?.unverifiedMappingsCount ?? 0} unverified`}
          tone={(data?.openIdentityQuarantineCount ?? 0) > 0 ? 'red' : 'emerald'}
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Verified Suppliers"
          value={String(verifiedSuppliers.length)}
          subtitle="Confirmed canonical vendor identities"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
      </div>

      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as SupplierIntelTab)}>
        <TabsList>
          <TabsTrigger value="registry">Supplier Registry ({suppliers.length})</TabsTrigger>
          <TabsTrigger value="discovered">
            Discovered Suppliers ({discoveredSuppliers.length})
          </TabsTrigger>
          <TabsTrigger value="verified">
            Verified Suppliers ({verifiedSuppliers.length})
          </TabsTrigger>
          <TabsTrigger value="identity-queue">
            Identity Review Queue ({(data?.openIdentityQuarantineCount ?? 0) + (data?.unverifiedMappingsCount ?? 0)})
          </TabsTrigger>
          <TabsTrigger value="provenance">Sync Status & Provenance</TabsTrigger>
        </TabsList>

        <TabsContent value="registry">
          {isLoading ? (
            <LoadingState variant="table" rows={6} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <DataTable
              columns={columns}
              data={suppliers}
              pageSize={10}
              onRowClick={(supplier) => navigate(`/suppliers/${supplier.id}`)}
              emptyTitle="No suppliers match the active filters"
              emptyDescription="Clear filters or ingest supplier records from your connected ERP fixture/source."
              emptyAction={
                hasFilters ? (
                  <Button variant="outline" size="sm" onClick={resetFilters}>
                    Clear Filters
                  </Button>
                ) : undefined
              }
              toolbar={renderFilterToolbar()}
            />
          )}
        </TabsContent>

        <TabsContent value="discovered">
          {isLoading ? (
            <LoadingState variant="table" rows={5} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : discoveredSuppliers.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 className="h-5 w-5 text-emerald-600" />}
              title="No unverified discovered suppliers pending"
              description="Suppliers ingested from external ERP/CLM systems with pending identity review or unverified source mappings appear here before full verification."
            />
          ) : (
            <DataTable
              columns={columns}
              data={discoveredSuppliers}
              pageSize={10}
              onRowClick={(supplier) => navigate(`/suppliers/${supplier.id}`)}
            />
          )}
        </TabsContent>

        <TabsContent value="verified">
          {isLoading ? (
            <LoadingState variant="table" rows={5} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <DataTable
              columns={columns}
              data={verifiedSuppliers}
              pageSize={10}
              onRowClick={(supplier) => navigate(`/suppliers/${supplier.id}`)}
              emptyTitle="No verified suppliers found"
              emptyDescription="Suppliers complete identity verification via ERP ingestion confirmation or human mapping verification."
            />
          )}
        </TabsContent>

        <TabsContent value="identity-queue">
          <SupplierIdentityQueueTab onUpdated={refetch} />
        </TabsContent>

        <TabsContent value="provenance">
          {isLoading ? (
            <LoadingState variant="table" rows={6} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <DataTable
              columns={provenanceColumns}
              data={suppliers}
              pageSize={12}
              onRowClick={(supplier) => navigate(`/suppliers/${supplier.id}`)}
              emptyTitle="No supplier provenance records"
              emptyDescription="Backend provenance fields from /api/v1/suppliers appear here."
            />
          )}
        </TabsContent>
      </Tabs>

      {canShowManualFallback && (
        <CreateSupplierDialog
          open={createOpen}
          onOpenChange={setCreateOpen}
          onCreated={() => refetch()}
        />
      )}
    </div>
  )
}
