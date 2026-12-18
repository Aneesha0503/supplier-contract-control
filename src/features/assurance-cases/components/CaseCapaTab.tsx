import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { CheckCircle2, Plus } from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { FormField } from '@/components/shared/FormField'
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
import { assuranceService } from '@/services/assuranceService'
import { formatDate } from '@/domain/formatters'
import type { CapaStatus, CorrectiveActionItem } from '@/types/completeness'

const createCapaSchema = z.object({
  title: z.string().trim().min(6, 'Describe the corrective action (min 6 characters)'),
  rootCauseCategory: z.enum([
    'Pricing & Billing Controls',
    'Process / Quality Spec',
    'Inventory & Logistics',
    'SLA Dispatch',
  ]),
  ownerName: z.string().trim().min(2, 'Action owner name is required'),
  ownerOrganization: z.enum(['Supplier', 'Internal Quality', 'Internal Procurement']),
  dueDate: z.string().min(1, 'Due date is required'),
  verificationCriteria: z.string().trim().min(8, 'Define objective closure verification criteria'),
})

type CreateCapaValues = z.infer<typeof createCapaSchema>

const NEXT_STATUS_MAP: Record<CapaStatus, CapaStatus | null> = {
  Open: 'In Progress',
  'In Progress': 'Verification Pending',
  'Verification Pending': 'Verified Closed',
  'Verified Closed': null,
}

interface CaseCapaTabProps {
  caseId: string
  capas: CorrectiveActionItem[]
  onUpdated: () => void
}

export function CaseCapaTab({ caseId, capas, onUpdated }: CaseCapaTabProps) {
  const { notify } = useToast()
  const [createOpen, setCreateOpen] = React.useState(false)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<CreateCapaValues>({
    resolver: zodResolver(createCapaSchema),
    defaultValues: {
      rootCauseCategory: 'Pricing & Billing Controls',
      ownerOrganization: 'Supplier',
      dueDate: '2026-12-28',
    },
  })

  const handleAdvanceStatus = React.useCallback(
    async (item: CorrectiveActionItem) => {
      const next = NEXT_STATUS_MAP[item.status]
      if (!next) return
      setBusyId(item.id)
      try {
        await assuranceService.updateCapaStatus(caseId, item.id, next)
        notify({
          tone: 'success',
          title: `CAPA Advanced -> ${next}`,
          description: `${item.capaCode} updated and synced with Verified Closure readiness gate.`,
        })
        onUpdated()
      } catch (err) {
        notify({
          tone: 'error',
          title: 'CAPA Update Failed',
          description: err instanceof Error ? err.message : 'Unable to update CAPA.',
        })
      } finally {
        setBusyId(null)
      }
    },
    [caseId, notify, onUpdated]
  )

  const onAddCapa = async (values: CreateCapaValues) => {
    try {
      const res = await assuranceService.addCapa(caseId, values)
      notify({
        tone: 'success',
        title: 'Corrective Action Created',
        description: `${res.data.capaCode} assigned to ${res.data.ownerName}.`,
      })
      reset()
      setCreateOpen(false)
      onUpdated()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Unable to Add CAPA',
        description: err instanceof Error ? err.message : 'Unexpected error',
      })
    }
  }

  const columns = React.useMemo<ColumnDef<CorrectiveActionItem, unknown>[]>(
    () => [
      {
        accessorKey: 'capaCode',
        header: 'CAPA ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-blue-700">{row.original.capaCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.rootCauseCategory}</div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Corrective Action & Verification Criteria',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              Verification: {row.original.verificationCriteria}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'ownerName',
        header: 'Owner',
        cell: ({ row }) => (
          <div className="text-xs whitespace-nowrap">
            <div className="font-medium text-slate-800">{row.original.ownerName}</div>
            <div className="text-[11px] text-slate-500">{row.original.ownerOrganization}</div>
          </div>
        ),
      },
      {
        accessorKey: 'dueDate',
        header: 'Due Date',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums whitespace-nowrap text-slate-600">
            {formatDate(row.original.dueDate)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        id: 'actions',
        header: 'Progress',
        enableSorting: false,
        cell: ({ row }) => {
          const next = NEXT_STATUS_MAP[row.original.status]
          if (!next) {
            return <span className="text-xs text-emerald-700 font-medium">Closed</span>
          }
          return (
            <Button
              size="sm"
              variant="outline"
              disabled={busyId === row.original.id}
              onClick={() => handleAdvanceStatus(row.original)}
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Mark {next}
            </Button>
          )
        },
      },
    ],
    [busyId, handleAdvanceStatus]
  )

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Corrective Actions & Preventive Controls (CAPA / 8D)
          </h3>
          <p className="text-xs text-slate-500">
            Track systemic supplier and internal controls required before Verified Case Closure.
          </p>
        </div>
        <Button size="sm" onClick={() => setCreateOpen(true)}>
          <Plus className="h-3.5 w-3.5" />
          Add Corrective Action
        </Button>
      </div>

      <DataTable
        columns={columns}
        data={capas}
        emptyTitle="No corrective actions defined"
        emptyDescription="Add an 8D/CAPA action item to track root-cause remediation before closing this assurance case."
      />

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Add Corrective Action (CAPA)</DialogTitle>
            <DialogDescription>
              Assign a supplier or internal preventive action tied to this assurance case.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit(onAddCapa)} noValidate className="space-y-4">
            <FormField label="Corrective Action Title" htmlFor="capaTitle" required error={errors.title?.message}>
              <Input
                id="capaTitle"
                placeholder="e.g. Lock EDI rate table to Schedule B contracted prices"
                {...register('title')}
              />
            </FormField>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField label="Root Cause Category" required error={errors.rootCauseCategory?.message}>
                <Controller
                  control={control}
                  name="rootCauseCategory"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Pricing & Billing Controls">Pricing & Billing Controls</SelectItem>
                        <SelectItem value="Process / Quality Spec">Process / Quality Spec</SelectItem>
                        <SelectItem value="Inventory & Logistics">Inventory & Logistics</SelectItem>
                        <SelectItem value="SLA Dispatch">SLA Dispatch</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Owner Organization" required error={errors.ownerOrganization?.message}>
                <Controller
                  control={control}
                  name="ownerOrganization"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Supplier">Supplier</SelectItem>
                        <SelectItem value="Internal Quality">Internal Quality</SelectItem>
                        <SelectItem value="Internal Procurement">Internal Procurement</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Owner Name" htmlFor="capaOwner" required error={errors.ownerName?.message}>
                <Input id="capaOwner" placeholder="e.g. Marcus Vance" {...register('ownerName')} />
              </FormField>

              <FormField label="Target Due Date" htmlFor="capaDue" required error={errors.dueDate?.message}>
                <Input id="capaDue" type="date" {...register('dueDate')} />
              </FormField>
            </div>

            <FormField
              label="Objective Verification Criteria"
              htmlFor="capaCriteria"
              required
              error={errors.verificationCriteria?.message}
            >
              <Textarea
                id="capaCriteria"
                placeholder="Define evidence required to verify closure (e.g. 3 clean consecutive lots or dry-run EDI test)..."
                {...register('verificationCriteria')}
              />
            </FormField>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={isSubmitting}>
                {isSubmitting ? 'Saving...' : 'Create CAPA'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
