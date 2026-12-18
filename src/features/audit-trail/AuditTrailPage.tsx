import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { governanceService } from '@/services/governanceService'
import { formatDateTime } from '@/domain/formatters'
import type { AuditLogEntry } from '@/types/governance'

export function AuditTrailPage() {
  const [search, setSearch] = React.useState('')
  const [moduleFilter, setModuleFilter] = React.useState<string>('ALL')

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => governanceService.listAuditLogs(signal).then((res) => res.data),
    []
  )

  const filtered = React.useMemo(() => {
    const rows = data ?? []
    const q = search.trim().toLowerCase()
    return rows.filter((entry) => {
      if (moduleFilter !== 'ALL' && entry.module !== moduleFilter) return false
      if (q) {
        const hay = `${entry.actorName} ${entry.action} ${entry.entityRef} ${entry.details} ${entry.plant}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data, search, moduleFilter])

  const columns = React.useMemo<ColumnDef<AuditLogEntry, unknown>[]>(
    () => [
      {
        accessorKey: 'timestamp',
        header: 'Timestamp (UTC)',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.timestamp)}
          </span>
        ),
      },
      {
        accessorKey: 'actorName',
        header: 'Actor',
        cell: ({ row }) => (
          <div>
            <div className="font-medium text-slate-900">{row.original.actorName}</div>
            <div className="text-[11px] text-slate-500">{row.original.actorRole}</div>
          </div>
        ),
      },
      {
        accessorKey: 'module',
        header: 'Module & Entity',
        cell: ({ row }) => (
          <div>
            <div className="text-xs font-medium text-slate-800">{row.original.module}</div>
            <div className="font-mono text-[11px] text-blue-700">{row.original.entityRef}</div>
          </div>
        ),
      },
      {
        accessorKey: 'action',
        header: 'Action & Audit Details',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.action}</div>
            <div className="text-xs text-slate-500">{row.original.details}</div>
          </div>
        ),
      },
      {
        accessorKey: 'outcome',
        header: 'Outcome',
        cell: ({ row }) => <StatusBadge status={row.original.outcome} />,
      },
    ],
    []
  )

  return (
    <div>
      <PageHeader
        title="Audit Trail"
        description="Immutable record of automated ERP/WMS/CMMS compliance checks, supplier profile updates, case escalations, and approval sign-offs."
      />

      {isLoading ? (
        <LoadingState variant="table" rows={6} />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : (
        <DataTable
          columns={columns}
          data={filtered}
          toolbar={
            <FilterBar
              searchValue={search}
              onSearchChange={setSearch}
              searchPlaceholder="Search actor, entity ref, action, details..."
              hasActiveFilters={Boolean(search || moduleFilter !== 'ALL')}
              onResetFilters={() => {
                setSearch('')
                setModuleFilter('ALL')
              }}
            >
              <Select value={moduleFilter} onValueChange={setModuleFilter}>
                <SelectTrigger className="w-[185px]">
                  <SelectValue placeholder="Module" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Modules</SelectItem>
                  <SelectItem value="Suppliers">Suppliers</SelectItem>
                  <SelectItem value="Contracts">Contracts</SelectItem>
                  <SelectItem value="Goods Assurance">Goods Assurance</SelectItem>
                  <SelectItem value="Services Assurance">Services Assurance</SelectItem>
                  <SelectItem value="Assurance Cases">Assurance Cases</SelectItem>
                  <SelectItem value="Workflows">Workflows</SelectItem>
                  <SelectItem value="Settings">Settings</SelectItem>
                </SelectContent>
              </Select>
            </FilterBar>
          }
        />
      )}
    </div>
  )
}
