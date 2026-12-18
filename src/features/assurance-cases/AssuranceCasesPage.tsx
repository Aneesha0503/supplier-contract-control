import * as React from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Plus } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { FormField } from '@/components/shared/FormField'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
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
import { contractService } from '@/services/contractService'
import { supplierService } from '@/services/supplierService'
import { formatCurrency, formatDate } from '@/domain/formatters'
import {
  createAssuranceCaseSchema,
  type CreateAssuranceCaseValues,
} from './schemas/caseSchema'
import type { AssuranceCase, AssuranceCaseStatus } from '@/types/assurance'

export function AssuranceCasesPage() {
  const navigate = useNavigate()
  const { notify } = useToast()
  const [search, setSearch] = React.useState('')
  const [statusFilter, setStatusFilter] = React.useState<AssuranceCaseStatus | 'ALL'>('ALL')
  const [createOpen, setCreateOpen] = React.useState(false)

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [casesRes, suppliersRes, contractsRes] = await Promise.all([
        assuranceService.listCases(signal),
        supplierService.list({}, signal),
        contractService.list({}, signal),
      ])
      return {
        cases: casesRes.data,
        suppliers: suppliersRes.data,
        contracts: contractsRes.data,
      }
    },
    []
  )

  const filteredCases = React.useMemo(() => {
    const list = data?.cases ?? []
    const q = search.trim().toLowerCase()
    return list.filter((c) => {
      if (statusFilter !== 'ALL' && c.status !== statusFilter) return false
      if (q) {
        const hay = `${c.caseNumber} ${c.title} ${c.supplierName} ${c.contractNumber} ${c.owner}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.cases, search, statusFilter])

  const {
    register,
    control,
    handleSubmit,
    watch,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<CreateAssuranceCaseValues>({
    resolver: zodResolver(createAssuranceCaseSchema),
    defaultValues: {
      domain: 'Pricing & Rebate',
      severity: 'High',
      claimAmountUsd: 45000,
      targetResolutionDate: '2026-12-30',
      owner: 'David Chen',
    },
  })

  const selectedSupplierId = watch('supplierId')
  const supplierContracts = React.useMemo(
    () =>
      (data?.contracts ?? []).filter(
        (c) => !selectedSupplierId || c.supplierId === selectedSupplierId
      ),
    [data?.contracts, selectedSupplierId]
  )

  const onCreateCase = async (values: CreateAssuranceCaseValues) => {
    try {
      const res = await assuranceService.createCase({
        title: values.title,
        supplierId: values.supplierId,
        contractId: values.contractId,
        domain: values.domain,
        severity: values.severity,
        claimAmountUsd: values.claimAmountUsd,
        targetResolutionDate: values.targetResolutionDate,
        owner: values.owner,
        clauseCitations: values.clauseCitations
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        nextAction: values.nextAction,
      })
      notify({
        tone: 'success',
        title: 'Supplier Assurance Case Opened',
        description: `${res.data.caseNumber} created via ${res.meta.source}.`,
      })
      reset()
      setCreateOpen(false)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Unable to Create Case',
        description: err instanceof Error ? err.message : 'Unexpected error',
      })
    }
  }

  const columns = React.useMemo<ColumnDef<AssuranceCase, unknown>[]>(
    () => [
      {
        accessorKey: 'caseNumber',
        header: 'Case ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="font-semibold text-blue-700">{row.original.caseNumber}</div>
            <div className="text-[11px] text-slate-500">{row.original.evidenceCount} evidence docs</div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Case Summary & Next Action',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="mt-0.5 text-xs text-slate-500 line-clamp-1">
              Next: {row.original.nextAction}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier & Contract',
        cell: ({ row }) => (
          <div>
            <Link
              to={`/suppliers/${row.original.supplierId}`}
              onClick={(e) => e.stopPropagation()}
              className="font-medium text-slate-900 hover:text-blue-700 hover:underline"
            >
              {row.original.supplierName}
            </Link>
            <div className="font-mono text-[11px] text-slate-500">
              {row.original.contractNumber}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'severity',
        header: 'Severity',
        cell: ({ row }) => <StatusBadge status={row.original.severity} />,
      },
      {
        accessorKey: 'claimAmountUsd',
        header: 'Claim / Agreed',
        cell: ({ row }) => (
          <div className="tabular-nums">
            <div className="font-semibold text-slate-900">
              {formatCurrency(row.original.claimAmountUsd)}
            </div>
            <div className="text-[11px] text-emerald-700">
              Agreed: {formatCurrency(row.original.agreedRecoveryUsd)}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Workflow Stage',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'targetResolutionDate',
        header: 'Target Date',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums text-slate-600">
            {formatDate(row.original.targetResolutionDate)}
          </span>
        ),
      },
    ],
    []
  )

  return (
    <div>
      <PageHeader
        title="Supplier Assurance Cases"
        description="Evidence-backed commercial dispute and contractual recovery cases linking exceptions, clause citations, and settlement progress."
        actions={
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" />
            Open Assurance Case
          </Button>
        }
      />

      {isLoading ? (
        <LoadingState variant="table" rows={5} />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : (
        <DataTable
          columns={columns}
          data={filteredCases}
          onRowClick={(c) => navigate(`/assurance-cases/${c.id}`)}
          emptyTitle="No assurance cases match this filter"
          emptyDescription="Clear filters or open a new Supplier Assurance Case from verified exceptions."
          toolbar={
            <FilterBar
              searchValue={search}
              onSearchChange={setSearch}
              searchPlaceholder="Search case ID, title, supplier, owner..."
              hasActiveFilters={Boolean(search || statusFilter !== 'ALL')}
              onResetFilters={() => {
                setSearch('')
                setStatusFilter('ALL')
              }}
            >
              <Select
                value={statusFilter}
                onValueChange={(v) => setStatusFilter(v as AssuranceCaseStatus | 'ALL')}
              >
                <SelectTrigger className="w-[195px]">
                  <SelectValue placeholder="Case Stage" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Stages</SelectItem>
                  <SelectItem value="Draft Evidence Pack">Draft Evidence Pack</SelectItem>
                  <SelectItem value="Internal Review">Internal Review</SelectItem>
                  <SelectItem value="Issued to Supplier">Issued to Supplier</SelectItem>
                  <SelectItem value="Supplier Disputed">Supplier Disputed</SelectItem>
                  <SelectItem value="Settlement Agreed">Settlement Agreed</SelectItem>
                  <SelectItem value="Closed - Recovered">Closed - Recovered</SelectItem>
                </SelectContent>
              </Select>
            </FilterBar>
          }
        />
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>Open Supplier Assurance Case</DialogTitle>
            <DialogDescription>
              Compile an evidence-backed recovery dossier anchored to contract clauses and ERP source records.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit(onCreateCase)} noValidate className="space-y-4">
            <FormField label="Case Title" htmlFor="caseTitle" required error={errors.title?.message}>
              <Input
                id="caseTitle"
                placeholder="e.g. Q4 Hydraulic Manifold Price Overbill Recovery"
                {...register('title')}
              />
            </FormField>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField label="Supplier" required error={errors.supplierId?.message}>
                <Controller
                  control={control}
                  name="supplierId"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue placeholder="Select supplier" />
                      </SelectTrigger>
                      <SelectContent>
                        {(data?.suppliers ?? []).map((s) => (
                          <SelectItem key={s.id} value={s.id}>
                            {s.legalName}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Governing Contract" required error={errors.contractId?.message}>
                <Controller
                  control={control}
                  name="contractId"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue placeholder="Select contract" />
                      </SelectTrigger>
                      <SelectContent>
                        {supplierContracts.map((c) => (
                          <SelectItem key={c.id} value={c.id}>
                            {c.contractNumber} — {c.title}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Assurance Domain" required error={errors.domain?.message}>
                <Controller
                  control={control}
                  name="domain"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Goods">Goods</SelectItem>
                        <SelectItem value="Services">Services</SelectItem>
                        <SelectItem value="Pricing & Rebate">Pricing & Rebate</SelectItem>
                        <SelectItem value="Quality">Quality</SelectItem>
                        <SelectItem value="SLA">SLA</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Severity" required error={errors.severity?.message}>
                <Controller
                  control={control}
                  name="severity"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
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
                  )}
                />
              </FormField>

              <FormField
                label="Claim Amount (USD)"
                htmlFor="claimAmountUsd"
                required
                error={errors.claimAmountUsd?.message}
              >
                <Input id="claimAmountUsd" type="number" min={0} step="any" {...register('claimAmountUsd')} />
              </FormField>

              <FormField
                label="Target Resolution Date"
                htmlFor="targetResolutionDate"
                required
                error={errors.targetResolutionDate?.message}
              >
                <Input id="targetResolutionDate" type="date" {...register('targetResolutionDate')} />
              </FormField>

              <FormField label="Case Owner" htmlFor="owner" required error={errors.owner?.message}>
                <Input id="owner" {...register('owner')} />
              </FormField>

              <FormField
                label="Clause Citations"
                htmlFor="clauseCitations"
                required
                error={errors.clauseCitations?.message}
              >
                <Input id="clauseCitations" placeholder="Sec 5.1, Schedule B" {...register('clauseCitations')} />
              </FormField>
            </div>

            <FormField label="Immediate Next Action" htmlFor="nextAction" required error={errors.nextAction?.message}>
              <Textarea
                id="nextAction"
                placeholder="Compile AP invoice extract and dock GRN scans for legal review..."
                {...register('nextAction')}
              />
            </FormField>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={isSubmitting}>
                {isSubmitting ? 'Opening Case...' : 'Open Case'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
