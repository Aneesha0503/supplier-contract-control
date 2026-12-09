import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { AlertTriangle, Briefcase, CheckCircle2, DollarSign, SlidersHorizontal } from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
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
import { useAsyncData } from '@/hooks/useAsyncData'
import { assuranceService } from '@/services/assuranceService'
import { formatCurrency, formatPercent } from '@/domain/formatters'
import type { ComplianceException, ExceptionDomain, ExceptionStatus } from '@/types/assurance'
import type { RiskLevel } from '@/types/supplier'

const OWNERS = ['David Chen', 'Elena Rostova', 'Priya Nair', 'Catherine Alvarez']

export function ExceptionTriageTab() {
  const navigate = useNavigate()
  const { notify } = useToast()
  const [search, setSearch] = React.useState('')
  const [severityFilter, setSeverityFilter] = React.useState<RiskLevel | 'ALL'>('ALL')
  const [domainFilter, setDomainFilter] = React.useState<ExceptionDomain | 'ALL'>('ALL')
  const [statusFilter, setStatusFilter] = React.useState<ExceptionStatus | 'ALL'>('ALL')
  const [triageTarget, setTriageTarget] = React.useState<ComplianceException | null>(null)
  const [nextStatus, setNextStatus] = React.useState<ExceptionStatus>('Under Investigation')
  const [nextSeverity, setNextSeverity] = React.useState<RiskLevel>('High')
  const [nextOwner, setNextOwner] = React.useState('David Chen')
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => assuranceService.getExceptionTriageQueue(signal).then((res) => res.data),
    []
  )

  const filtered = React.useMemo(() => {
    const list = data?.exceptions ?? []
    const q = search.trim().toLowerCase()
    const severityRank: Record<RiskLevel, number> = { Critical: 0, High: 1, Medium: 2, Low: 3 }
    return list
      .filter((e) => {
        if (severityFilter !== 'ALL' && e.severity !== severityFilter) return false
        if (domainFilter !== 'ALL' && e.domain !== domainFilter) return false
        if (statusFilter !== 'ALL' && e.status !== statusFilter) return false
        if (q) {
          const hay = `${e.exceptionCode} ${e.title} ${e.supplierName} ${e.contractNumber} ${e.assignedTo}`.toLowerCase()
          if (!hay.includes(q)) return false
        }
        return true
      })
      .sort(
        (a, b) =>
          severityRank[a.severity] - severityRank[b.severity] ||
          b.financialImpactUsd - a.financialImpactUsd
      )
  }, [data?.exceptions, search, severityFilter, domainFilter, statusFilter])

  const openTriageDialog = (exc: ComplianceException) => {
    setTriageTarget(exc)
    setNextStatus(exc.status)
    setNextSeverity(exc.severity)
    setNextOwner(exc.assignedTo)
  }

  const handleSaveTriage = async () => {
    if (!triageTarget) return
    setBusyId(triageTarget.id)
    try {
      const res = await assuranceService.updateExceptionTriage({
        exceptionId: triageTarget.id,
        status: nextStatus,
        severity: nextSeverity,
        assignedTo: nextOwner,
      })
      notify({
        tone: 'success',
        title: 'Exception Triaged',
        description: `${res.data.exceptionCode} updated (${res.data.severity}, ${res.data.status}, ${res.data.assignedTo}).`,
      })
      setTriageTarget(null)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Triage Update Failed',
        description: err instanceof Error ? err.message : 'Unable to update exception.',
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleConvertToCase = React.useCallback(
    async (exc: ComplianceException) => {
      setBusyId(exc.id)
      try {
        const res = await assuranceService.convertExceptionToCase(exc.id)
        notify({
          tone: 'success',
          title: 'Assurance Case Created',
          description: `${exc.exceptionCode} escalated into ${res.data.caseNumber}.`,
        })
        navigate(`/assurance-cases/${res.data.id}`)
      } catch (err) {
        notify({
          tone: 'error',
          title: 'Conversion Failed',
          description: err instanceof Error ? err.message : 'Unable to open assurance case.',
        })
      } finally {
        setBusyId(null)
      }
    },
    [navigate, notify]
  )

  const columns = React.useMemo<ColumnDef<ComplianceException, unknown>[]>(
    () => [
      {
        accessorKey: 'exceptionCode',
        header: 'Exception ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.exceptionCode}</div>
            <div className="text-[11px] text-slate-500">
              {formatPercent(row.original.confidencePct)} conf.
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Discrepancy & Clause',
        cell: ({ row }) => (
          <div className="min-w-[240px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              <Link
                to={`/suppliers/${row.original.supplierId}`}
                className="text-blue-700 hover:underline"
              >
                {row.original.supplierName}
              </Link>{' '}
              • <span className="font-mono text-[11px]">{row.original.contractNumber}</span> (
              {row.original.clauseRef})
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'severity',
        header: 'Priority',
        cell: ({ row }) => <StatusBadge status={row.original.severity} />,
      },
      {
        accessorKey: 'financialImpactUsd',
        header: 'Exposure',
        cell: ({ row }) => (
          <span className="font-semibold text-red-700 tabular-nums whitespace-nowrap">
            {formatCurrency(row.original.financialImpactUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'assignedTo',
        header: 'Owner / Status',
        cell: ({ row }) => (
          <div className="space-y-1">
            <div className="text-xs font-medium text-slate-800">{row.original.assignedTo}</div>
            <StatusBadge status={row.original.status} />
          </div>
        ),
      },
      {
        id: 'actions',
        header: 'Triage Actions',
        enableSorting: false,
        cell: ({ row }) => {
          const exc = row.original
          return (
            <div className="flex items-center gap-1.5">
              <Button size="sm" variant="outline" onClick={() => openTriageDialog(exc)}>
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Triage
              </Button>
              {exc.linkedCaseId ? (
                <Button size="sm" variant="outline" asChild>
                  <Link to={`/assurance-cases/${exc.linkedCaseId}`}>
                    <Briefcase className="h-3.5 w-3.5" />
                    Case
                  </Link>
                </Button>
              ) : (
                <Button
                  size="sm"
                  disabled={busyId === exc.id || exc.status === 'Dismissed'}
                  onClick={() => handleConvertToCase(exc)}
                >
                  <Briefcase className="h-3.5 w-3.5" />
                  Open Case
                </Button>
              )}
            </div>
          )
        },
      },
    ],
    [busyId, handleConvertToCase]
  )

  if (isLoading) return <LoadingState variant="table" rows={6} />
  if (error || !data) {
    return <ErrorState error={error ?? new Error('Unable to load exception queue')} onRetry={refetch} />
  }

  const { summary } = data
  const hasFilters = Boolean(
    search || severityFilter !== 'ALL' || domainFilter !== 'ALL' || statusFilter !== 'ALL'
  )

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Untriaged Open Exceptions"
          value={String(summary.open)}
          subtitle={`of ${summary.total} detected compliance discrepancies`}
          tone="amber"
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Under Active Investigation"
          value={String(summary.investigating)}
          subtitle="Assigned for analyst evidence review"
          tone="blue"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Critical Priority Open"
          value={String(summary.criticalOpen)}
          subtitle="Requires immediate commercial escalation"
          tone={summary.criticalOpen > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Unlinked Exposure"
          value={formatCurrency(summary.unlinkedExposureUsd)}
          subtitle="Open exceptions not yet converted to a case"
          tone="red"
          icon={<DollarSign className="h-4 w-4" />}
        />
      </div>

      <DataTable
        columns={columns}
        data={filtered}
        emptyTitle="No exceptions match the triage filters"
        emptyDescription="Reset severity, domain, or status filters to prioritize other open compliance exceptions."
        toolbar={
          <FilterBar
            searchValue={search}
            onSearchChange={setSearch}
            searchPlaceholder="Search exception ID, supplier, contract, owner..."
            hasActiveFilters={hasFilters}
            onResetFilters={() => {
              setSearch('')
              setSeverityFilter('ALL')
              setDomainFilter('ALL')
              setStatusFilter('ALL')
            }}
          >
            <Select value={severityFilter} onValueChange={(v) => setSeverityFilter(v as RiskLevel | 'ALL')}>
              <SelectTrigger className="w-[140px]">
                <SelectValue placeholder="Priority" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Priorities</SelectItem>
                <SelectItem value="Critical">Critical</SelectItem>
                <SelectItem value="High">High</SelectItem>
                <SelectItem value="Medium">Medium</SelectItem>
                <SelectItem value="Low">Low</SelectItem>
              </SelectContent>
            </Select>

            <Select value={domainFilter} onValueChange={(v) => setDomainFilter(v as ExceptionDomain | 'ALL')}>
              <SelectTrigger className="w-[165px]">
                <SelectValue placeholder="Domain" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Domains</SelectItem>
                <SelectItem value="Goods">Goods</SelectItem>
                <SelectItem value="Services">Services</SelectItem>
                <SelectItem value="Pricing & Rebate">Pricing & Rebate</SelectItem>
                <SelectItem value="Quality">Quality</SelectItem>
                <SelectItem value="SLA">SLA</SelectItem>
              </SelectContent>
            </Select>

            <Select value={statusFilter} onValueChange={(v) => setStatusFilter(v as ExceptionStatus | 'ALL')}>
              <SelectTrigger className="w-[185px]">
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Statuses</SelectItem>
                <SelectItem value="Open">Open</SelectItem>
                <SelectItem value="Under Investigation">Under Investigation</SelectItem>
                <SelectItem value="Case Created">Case Created</SelectItem>
                <SelectItem value="Pending Supplier Response">Pending Supplier Response</SelectItem>
                <SelectItem value="Dismissed">Dismissed</SelectItem>
              </SelectContent>
            </Select>
          </FilterBar>
        }
      />

      {/* Triage Dialog */}
      <Dialog open={!!triageTarget} onOpenChange={(open) => !open && setTriageTarget(null)}>
        <DialogContent className="max-w-md">
          {triageTarget && (
            <>
              <DialogHeader>
                <DialogTitle>Triage {triageTarget.exceptionCode}</DialogTitle>
                <DialogDescription>{triageTarget.title}</DialogDescription>
              </DialogHeader>

              <div className="space-y-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">Triage Priority</label>
                  <Select value={nextSeverity} onValueChange={(v) => setNextSeverity(v as RiskLevel)}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="Critical">Critical</SelectItem>
                      <SelectItem value="High">High</SelectItem>
                      <SelectItem value="Medium">Medium</SelectItem>
                      <SelectItem value="Low">Low</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">Workflow Status</label>
                  <Select value={nextStatus} onValueChange={(v) => setNextStatus(v as ExceptionStatus)}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="Open">Open</SelectItem>
                      <SelectItem value="Under Investigation">Under Investigation</SelectItem>
                      <SelectItem value="Pending Supplier Response">Pending Supplier Response</SelectItem>
                      <SelectItem value="Dismissed">Dismissed</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-700">Assigned Analyst / Owner</label>
                  <Select value={nextOwner} onValueChange={setNextOwner}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {OWNERS.map((owner) => (
                        <SelectItem key={owner} value={owner}>
                          {owner}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setTriageTarget(null)}>
                  Cancel
                </Button>
                <Button onClick={handleSaveTriage} disabled={busyId === triageTarget.id}>
                  Save Triage Decision
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
