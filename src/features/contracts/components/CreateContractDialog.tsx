import * as React from 'react'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { FormField } from '@/components/shared/FormField'
import { useToast } from '@/components/shared/ToastProvider'
import { MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'
import { contractService } from '@/services/contractService'
import {
  createContractSchema,
  type CreateContractFormValues,
} from '../schemas/contractSchema'
import type { Contract } from '@/types/contract'
import type { Supplier } from '@/types/supplier'

const CONTRACT_TYPES = [
  'Master Supply Agreement',
  'Equipment Maintenance SLA',
  'Blanket Purchase Agreement',
  'Tolling & Subcontracting',
  'Logistics & Freight Framework',
] as const

const PAYMENT_TERMS = ['Net 30', 'Net 45', 'Net 60', 'Net 90'] as const

interface CreateContractDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  suppliers: Supplier[]
  onCreated: (contract: Contract) => void
}

export function CreateContractDialog({
  open,
  onOpenChange,
  suppliers,
  onCreated,
}: CreateContractDialogProps) {
  const { notify } = useToast()
  const [submitError, setSubmitError] = React.useState<string | null>(null)

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<CreateContractFormValues>({
    resolver: zodResolver(createContractSchema),
    defaultValues: {
      contractNumber: 'MSA-2026-0910',
      contractType: 'Master Supply Agreement',
      supplierId: suppliers[0]?.id ?? '',
      totalContractValueUsd: 5000000,
      effectiveDate: '2026-12-15',
      expirationDate: '2028-12-14',
      renewalNoticeDays: 90,
      autoRenew: false,
      paymentTerms: 'Net 45',
      coveredPlant: MANUFACTURING_PLANTS[0],
      contractOwner: 'David Chen',
      legalReviewer: 'Claire Beaumont',
    },
  })

  const onSubmit = async (values: CreateContractFormValues) => {
    setSubmitError(null)
    try {
      const response = await contractService.create({
        contractNumber: values.contractNumber.toUpperCase(),
        title: values.title,
        supplierId: values.supplierId,
        contractType: values.contractType,
        totalContractValueUsd: values.totalContractValueUsd,
        effectiveDate: values.effectiveDate,
        expirationDate: values.expirationDate,
        renewalNoticeDays: values.renewalNoticeDays,
        autoRenew: values.autoRenew,
        paymentTerms: values.paymentTerms,
        coveredPlants: [values.coveredPlant],
        contractOwner: values.contractOwner,
        legalReviewer: values.legalReviewer,
        summary: values.summary,
      })

      notify({
        tone: 'success',
        title: 'Contract Registered',
        description: `${response.data.contractNumber} recorded via ${response.meta.source}.`,
      })
      reset()
      onOpenChange(false)
      onCreated(response.data)
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Unable to register contract')
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Manual Contract Fallback Registration</DialogTitle>
          <DialogDescription>
            Restricted fallback for legacy or unmapped agreements. Automated CLM/ERP contract discovery and version ingestion are planned as the primary workflow.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
          {submitError && (
            <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {submitError}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              label="Contract Number"
              htmlFor="contractNumber"
              required
              error={errors.contractNumber?.message}
              hint="Prefixes: MSA, SLA, BPA, TOL, LOG"
            >
              <Input id="contractNumber" placeholder="MSA-2026-0910" {...register('contractNumber')} />
            </FormField>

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
                      {suppliers.map((s) => (
                        <SelectItem key={s.id} value={s.id}>
                          {s.legalName} ({s.code})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField
              label="Contract Title"
              htmlFor="title"
              required
              error={errors.title?.message}
              className="sm:col-span-2"
            >
              <Input
                id="title"
                placeholder="e.g. Precision CNC Stamping & Assembly Framework"
                {...register('title')}
              />
            </FormField>

            <FormField label="Agreement Type" required error={errors.contractType?.message}>
              <Controller
                control={control}
                name="contractType"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {CONTRACT_TYPES.map((type) => (
                        <SelectItem key={type} value={type}>
                          {type}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField
              label="Total Contract Value (USD)"
              htmlFor="totalContractValueUsd"
              required
              error={errors.totalContractValueUsd?.message}
            >
              <Input
                id="totalContractValueUsd"
                type="number"
                min={0}
                step="any"
                {...register('totalContractValueUsd')}
              />
            </FormField>

            <FormField
              label="Effective Date"
              htmlFor="effectiveDate"
              required
              error={errors.effectiveDate?.message}
            >
              <Input id="effectiveDate" type="date" {...register('effectiveDate')} />
            </FormField>

            <FormField
              label="Expiration Date"
              htmlFor="expirationDate"
              required
              error={errors.expirationDate?.message}
            >
              <Input id="expirationDate" type="date" {...register('expirationDate')} />
            </FormField>

            <FormField label="Payment Terms" required error={errors.paymentTerms?.message}>
              <Controller
                control={control}
                name="paymentTerms"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {PAYMENT_TERMS.map((term) => (
                        <SelectItem key={term} value={term}>
                          {term}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField
              label="Renewal Notice (Days)"
              htmlFor="renewalNoticeDays"
              required
              error={errors.renewalNoticeDays?.message}
            >
              <Input id="renewalNoticeDays" type="number" min={15} max={365} {...register('renewalNoticeDays')} />
            </FormField>

            <FormField label="Primary Covered Plant" required error={errors.coveredPlant?.message}>
              <Controller
                control={control}
                name="coveredPlant"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {MANUFACTURING_PLANTS.map((p) => (
                        <SelectItem key={p} value={p}>
                          {p}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <div className="flex items-end pb-2">
              <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  className="h-4 w-4 rounded border-slate-300 text-blue-700 focus:ring-blue-600"
                  {...register('autoRenew')}
                />
                Auto-renewal clause enabled
              </label>
            </div>

            <FormField
              label="Contract Owner"
              htmlFor="contractOwner"
              required
              error={errors.contractOwner?.message}
            >
              <Input id="contractOwner" {...register('contractOwner')} />
            </FormField>

            <FormField
              label="Legal Reviewer"
              htmlFor="legalReviewer"
              required
              error={errors.legalReviewer?.message}
            >
              <Input id="legalReviewer" {...register('legalReviewer')} />
            </FormField>
          </div>

          <FormField label="Commercial Scope Summary" htmlFor="summary" required error={errors.summary?.message}>
            <Textarea
              id="summary"
              placeholder="Summarize covered SKUs/services, price adjustment bands, rebate thresholds, and quality/SLA penalties..."
              {...register('summary')}
            />
          </FormField>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? 'Registering...' : 'Register Contract'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
