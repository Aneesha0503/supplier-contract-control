import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  GitBranch,
  Layers,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { enterpriseService } from '@/services/enterpriseService'
import { supplierService } from '@/services/supplierService'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { formatCurrency, formatDateTime } from '@/domain/formatters'
import type {
  FieldMappingRule,
  MappingVersionEntry,
  QuarantinedRecord,
} from '@/types/enterprise'

export function DataMappingQualityTab() {
  const { notify } = useToast()
  const { can, requiredRolesFor } = useAuthRole()
  const [search, setSearch] = React.useState('')
  const [systemFilter, setSystemFilter] = React.useState('ALL')
  const [busyId, setBusyId] = React.useState<string | null>(null)
  const [mapTarget, setMapTarget] = React.useState<QuarantinedRecord | null>(null)
  const [selectedSupplierId, setSelectedSupplierId] = React.useState('')

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [centerRes, supRes] = await Promise.all([
        enterpriseService.getDataMappingCenter(signal),
        supplierService.list({}, signal),
      ])
      return { ...centerRes.data, suppliers: supRes.data }
    },
    []
  )

  const canResolve = can('mapping:resolve_quarantine')
  const canSync = can('integrations:sync')

  const handleResolve = React.useCallback(
    async (rec: QuarantinedRecord, action: 'map' | 'suppress' | 'reprocess', supplierId?: string) => {
      if (action === 'map' && !supplierId) {
        setMapTarget(rec)
        setSelectedSupplierId('')
        return
      }
      setBusyId(rec.id)
      try {
        const res = await enterpriseService.resolveQuarantinedRecord(rec.id, action, supplierId)
        notify({
          tone: 'success',
          title:
            action === 'reprocess'
              ? 'Quarantine Replay Triggered'
              : `Quarantine Resolved (${res.data.status ?? action})`,
          description: `${rec.quarantineCode} (${rec.externalRef}) updated and logged to Audit Trail.`,
        })
        setMapTarget(null)
        refetch()
      } catch (err) {
        notify({
          tone: 'error',
          title: 'Resolution Failed',
          description: err instanceof Error ? err.message : 'Unable to resolve record.',
        })
      } finally {
        setBusyId(null)
      }
    },
    [notify, refetch]
  )

  const filteredMappings = React.useMemo(() => {
    const rows = data?.fieldMappings ?? []
    const q = search.trim().toLowerCase()
    return rows.filter((m) => {
      if (systemFilter !== 'ALL' && m.sourceSystem !== systemFilter) return false
      if (q) {
        const hay = `${m.sourceSystem} ${m.sourceField} ${m.targetEntity} ${m.targetField} ${m.transformationRule}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.fieldMappings, search, systemFilter])

  const mappingColumns = React.useMemo<ColumnDef<FieldMappingRule, unknown>[]>(
    () => [
      {
        accessorKey: 'sourceSystem',
        header: 'Source Field',
        cell: ({ row }) => (
          <div className="min-w-[180px]">
            <div className="font-mono text-xs font-semibold text-slate-900">
              {row.original.sourceField}
            </div>
            <div className="text-[11px] text-slate-500">
              {row.original.sourceSystem} ({row.original.sourceEntity}) •{' '}
              <code>{row.original.sourceType}</code>
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'targetField',
        header: 'Canonical Target',
        cell: ({ row }) => (
          <div className="flex items-center gap-2 min-w-[190px]">
            <ArrowRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            <div>
              <div className="font-mono text-xs font-semibold text-blue-700">
                {row.original.targetEntity}.{row.original.targetField}
              </div>
              <div className="text-[11px] text-slate-500">
                <code>{row.original.targetType}</code> •{' '}
                {row.original.mandatory ? 'Mandatory' : 'Optional'}
              </div>
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'transformationRule',
        header: 'Normalization & Default',
        cell: ({ row }) => (
          <div className="min-w-[230px]">
            <div className="font-mono text-[11px] text-slate-800">
              {row.original.transformationRule}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              Fallback: <code>{row.original.defaultValue}</code>
            </div>
          </div>
        ),
      },
      {
        id: 'preview',
        header: 'Mapped Preview',
        cell: ({ row }) => (
          <div className="font-mono text-[11px] whitespace-nowrap">
            <div className="text-slate-400">{row.original.sampleSourceValue}</div>
            <div className="font-semibold text-emerald-700">→ {row.original.sampleMappedValue}</div>
          </div>
        ),
      },
      {
        accessorKey: 'validationStatus',
        header: 'Validation',
        cell: ({ row }) => <StatusBadge status={row.original.validationStatus} />,
      },
    ],
    []
  )

  const quarantineColumns = React.useMemo<ColumnDef<QuarantinedRecord, unknown>[]>(
    () => [
      {
        accessorKey: 'quarantineCode',
        header: 'Quarantine ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.quarantineCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.sourceSystem}</div>
          </div>
        ),
      },
      {
        accessorKey: 'externalRef',
        header: 'Record & Data Quality Issue',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-xs font-semibold text-blue-700">
                {row.original.externalRef}
              </span>
              <Badge variant="slate">{row.original.entityType}</Badge>
              <Badge variant="amber">{row.original.issueType}</Badge>
            </div>
            <div className="mt-1 text-xs text-slate-700">{row.original.details}</div>
          </div>
        ),
      },
      {
        accessorKey: 'amountUsd',
        header: 'Value',
        cell: ({ row }) => (
          <span className="font-semibold tabular-nums whitespace-nowrap text-slate-900">
            {formatCurrency(row.original.amountUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'State',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        id: 'actions',
        header: 'Resolution',
        enableSorting: false,
        cell: ({ row }) => {
          const rec = row.original
          if (rec.status !== 'Quarantined') {
            return <span className="text-xs text-emerald-700 font-medium">Resolved</span>
          }
          return (
            <div className="flex flex-wrap items-center gap-1.5">
              {rec.issueType === 'Unmatched Supplier' && (
                <Button
                  size="sm"
                  disabled={!canResolve || busyId === rec.id}
                  onClick={() => handleResolve(rec, 'map')}
                >
                  Map to Supplier
                </Button>
              )}
              {rec.issueType === 'Duplicate Transaction' && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!canResolve || busyId === rec.id}
                  onClick={() => handleResolve(rec, 'suppress')}
                >
                  Suppress Duplicate
                </Button>
              )}
              <Button
                size="sm"
                variant="outline"
                disabled={!canSync || busyId === rec.id}
                onClick={() => handleResolve(rec, 'reprocess')}
              >
                <RefreshCw className="h-3 w-3" />
                Reprocess
              </Button>
            </div>
          )
        },
      },
    ],
    [busyId, canResolve, canSync, handleResolve]
  )

  const versionColumns = React.useMemo<ColumnDef<MappingVersionEntry, unknown>[]>(
    () => [
      {
        accessorKey: 'version',
        header: 'Version',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-semibold text-blue-700">{row.original.version}</span>
        ),
      },
      { accessorKey: 'sourceSystem', header: 'Scope' },
      { accessorKey: 'changeSummary', header: 'Change Summary' },
      {
        accessorKey: 'updatedAt',
        header: 'Updated (UTC)',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.updatedAt)} • {row.original.updatedBy}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  if (isLoading && !data) return <LoadingState variant="detail" />
  if (error || !data) {
    return <ErrorState error={error ?? new Error('Unable to load data mappings')} onRetry={refetch} />
  }

  const openQuarantineCount = data.quarantined.filter((q) => q.status === 'Quarantined').length
  const validRules = data.fieldMappings.filter((m) => m.validationStatus === 'Valid').length

  return (
    <div className="space-y-6">
      {!canResolve && (
        <PermissionNotice
          actionLabel="resolve quarantined records or modify canonical field mappings"
          requiredRoles={requiredRolesFor('mapping:resolve_quarantine')}
        />
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Canonical Field Mappings"
          value={String(data.fieldMappings.length)}
          subtitle={`${validRules} valid • active schema v2.4`}
          tone="blue"
          icon={<Layers className="h-4 w-4" />}
        />
        <KpiCard
          label="Quarantined Records"
          value={String(openQuarantineCount)}
          subtitle="Unmatched suppliers, duplicates & conflicts"
          tone={openQuarantineCount > 0 ? 'red' : 'emerald'}
          icon={<ShieldAlert className="h-4 w-4" />}
        />
        <KpiCard
          label="Normalization Rules"
          value="ISO / FX / UOM"
          subtitle="Date, currency snapshot & KG→MT conversion"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Mapping Revisions"
          value={String(data.versions.length)}
          subtitle="Full versioned lineage with rollback audit"
          tone="default"
          icon={<GitBranch className="h-4 w-4" />}
        />
      </div>

      {/* Quarantine & Duplicate Resolution Queue */}
      <div className="space-y-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            Data Quality Quarantine, Unmatched Supplier & Duplicate Resolution Queue
          </h3>
          <p className="text-xs text-slate-500">
            Records failing vendor identity matching, deduplication checks, or cross-source consistency are quarantined safely without generating false supplier breaches.
          </p>
        </div>
        <DataTable columns={quarantineColumns} data={data.quarantined} pageSize={6} />
      </div>

      {/* Source-to-Target Field Mapping Studio */}
      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Source-to-Target Canonical Field Mapping & Normalization Preview
          </h3>
          <p className="text-xs text-slate-500">
            Maps heterogeneous SAP, Oracle, WMS, and CMMS fields into one canonical Supplier Contract Control data model.
          </p>
        </div>
        <DataTable
          columns={mappingColumns}
          data={filteredMappings}
          toolbar={
            <FilterBar
              searchValue={search}
              onSearchChange={setSearch}
              searchPlaceholder="Search SAP LIFNR, EBELN, UOM, target field..."
              hasActiveFilters={Boolean(search || systemFilter !== 'ALL')}
              onResetFilters={() => {
                setSearch('')
                setSystemFilter('ALL')
              }}
            >
              <Select value={systemFilter} onValueChange={setSystemFilter}>
                <SelectTrigger className="w-[210px]">
                  <SelectValue placeholder="Source System" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Source Systems</SelectItem>
                  <SelectItem value="SAP S/4HANA">SAP S/4HANA</SelectItem>
                  <SelectItem value="Oracle Fusion ERP / AP">Oracle Fusion ERP / AP</SelectItem>
                  <SelectItem value="Manhattan WMS">Manhattan WMS</SelectItem>
                  <SelectItem value="IBM Maximo CMMS">IBM Maximo CMMS</SelectItem>
                </SelectContent>
              </Select>
            </FilterBar>
          }
        />
      </div>

      {/* Canonical External Master Mappings (from GET /api/v1/integrations/master-mappings) */}
      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Canonical External Master Mappings ({data.masterMappings.length})
          </h3>
          <p className="text-xs text-slate-500">
            Live cross-system identity mappings for contracts, plants, legal entities, SKUs, and service codes stored in PostgreSQL.
          </p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
          {data.masterMappings.length === 0 ? (
            <div className="px-4 py-4 text-xs text-slate-500">
              No canonical master mappings registered yet.
            </div>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-medium text-slate-500">
                <tr>
                  <th className="px-4 py-2">Entity Type</th>
                  <th className="px-4 py-2">External ID</th>
                  <th className="px-4 py-2">Internal Target</th>
                  <th className="px-4 py-2">Verified</th>
                  <th className="px-4 py-2">Last Matched</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.masterMappings.map((m) => (
                  <tr key={m.id}>
                    <td className="px-4 py-2 font-mono">{m.entityType}</td>
                    <td className="px-4 py-2 font-mono font-semibold text-slate-900">
                      {m.externalEntityId}
                    </td>
                    <td className="px-4 py-2 font-mono text-slate-600">
                      {m.internalSkuCode ||
                        m.internalServiceCode ||
                        (m.contractId ? `contract:${m.contractId.slice(0, 8)}…` : '') ||
                        (m.plantId ? `plant:${m.plantId.slice(0, 8)}…` : '') ||
                        (m.legalEntityId ? `entity:${m.legalEntityId.slice(0, 8)}…` : '—')}
                    </td>
                    <td className="px-4 py-2">
                      <Badge variant={m.verified ? 'emerald' : 'amber'}>
                        {m.verified ? 'Verified' : 'Unverified'}
                      </Badge>
                    </td>
                    <td className="px-4 py-2 font-mono text-[11px] text-slate-500">
                      {formatDateTime(m.lastMatchedAt)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Mapping Version History */}
      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Mapping Version History</h3>
        </div>
        <DataTable columns={versionColumns} data={data.versions} pageSize={5} />
      </div>

      {/* Supplier Selector Dialog for Quarantine Mapping */}
      <Dialog open={!!mapTarget} onOpenChange={(o) => !o && setMapTarget(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Map Quarantined Record to Supplier</DialogTitle>
            <DialogDescription>
              Select the authoritative PostgreSQL supplier for {mapTarget?.externalRef}.
            </DialogDescription>
          </DialogHeader>
          <div className="py-2">
            <Select value={selectedSupplierId} onValueChange={setSelectedSupplierId}>
              <SelectTrigger>
                <SelectValue placeholder="Choose a supplier..." />
              </SelectTrigger>
              <SelectContent>
                {data.suppliers.map((s) => (
                  <SelectItem key={s.id} value={s.id}>
                    {s.legalName} ({s.code})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setMapTarget(null)}>
              Cancel
            </Button>
            <Button
              disabled={!selectedSupplierId || (mapTarget ? busyId === mapTarget.id : false)}
              onClick={() => mapTarget && void handleResolve(mapTarget, 'map', selectedSupplierId)}
            >
              Confirm Mapping
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
