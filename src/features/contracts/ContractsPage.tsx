import * as React from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { AlertTriangle, CheckCircle2, FileText, Plus, ShieldAlert } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { contractService } from '@/services/contractService'
import { supplierService } from '@/services/supplierService'
import { computeContractDirectorySummary } from '@/domain/assuranceMetrics'
import { formatCurrency, formatDate, formatPercent } from '@/domain/formatters'
import { CreateContractDialog } from './components/CreateContractDialog'
import type { Contract, ContractStatus, ContractType } from '@/types/contract'

export function ContractsPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [search, setSearch] = React.useState(searchParams.get('q') ?? '')
  const [status, setStatus] = React.useState<ContractStatus | 'ALL'>('ALL')
  const [contractType, setContractType] = React.useState<ContractType | 'ALL'>('ALL')
  const [createOpen, setCreateOpen] = React.useState(false)

  React.useEffect(() => {
    const q = searchParams.get('q')
    if (q !== null) setSearch(q)
  }, [searchParams])

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [contractsRes, suppliersRes] = await Promise.all([
        contractService.list({ search, status, contractType }, signal),
        supplierService.list({}, signal),
      ])
      return {
        contracts: contractsRes.data,
        suppliers: suppliersRes.data,
      }
    },
    [search, status, contractType]
  )

  const hasFilters = Boolean(search || status !== 'ALL' || contractType !== 'ALL')

  const resetFilters = () => {
    setSearch('')
    setStatus('ALL')
    setContractType('ALL')
    setSearchParams({})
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
            <div className="mt-0.5 text-[11px] text-slate-500">{row.original.paymentTerms}</div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Agreement & Supplier',
        cell: ({ row }) => (
          <div className="min-w-[250px]">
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
            {formatDate(row.original.expirationDate)}
          </span>
        ),
      },
      {
        accessorKey: 'complianceScorePct',
        header: 'Compliance',
        cell: ({ row }) => {
          const pct = row.original.complianceScorePct
          return (
            <span
              className={`text-xs font-semibold tabular-nums ${
                pct >= 92 ? 'text-emerald-700' : pct >= 84 ? 'text-amber-700' : 'text-red-700'
              }`}
            >
              {formatPercent(pct)}
            </span>
          )
        },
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
    []
  )

  return (
    <div>
      <PageHeader
        title="Contracts"
        description="Governed repository of master supply agreements, equipment maintenance SLAs, pricing schedules, and obligation rules."
        actions={
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            Register Contract
          </Button>
        }
      />

      <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Matching Agreements"
          value={String(summary.count)}
          subtitle={`Total value ${formatCurrency(summary.totalValueUsd, true)}`}
          tone="blue"
          icon={<FileText className="h-4 w-4" />}
        />
        <KpiCard
          label="Under Audit / Expiring"
          value={String(summary.underAuditOrExpiringCount)}
          subtitle="Requires renewal or compliance action"
          tone="amber"
          icon={<ShieldAlert className="h-4 w-4" />}
        />
        <KpiCard
          label="Contractual Exposure"
          value={formatCurrency(summary.totalExposureUsd)}
          subtitle="Across open clause & pricing breaches"
          tone={summary.totalExposureUsd > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Avg. Compliance Rate"
          value={formatPercent(summary.avgCompliancePct)}
          subtitle={`YTD invoiced ${formatCurrency(summary.totalYtdSpendUsd, true)}`}
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
      </div>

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
          emptyDescription="Reset the contract type or status filter to view all governed supplier agreements."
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

      {data?.suppliers && (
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
