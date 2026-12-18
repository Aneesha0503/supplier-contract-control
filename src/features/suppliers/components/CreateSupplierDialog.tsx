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
import { supplierService } from '@/services/supplierService'
import {
  createSupplierSchema,
  type CreateSupplierFormValues,
} from '../schemas/supplierSchema'
import type { Supplier } from '@/types/supplier'

const CATEGORIES = [
  'Precision Machining & Components',
  'Specialty Alloys & Raw Materials',
  'Industrial Automation & PLC',
  'Plant Maintenance & Calibration',
  'Packaging & Logistics',
  'Surface Treatment & Coatings',
] as const

const TIERS = ['Strategic', 'Preferred', 'Approved', 'Under Watch'] as const
const REGIONS = ['North America', 'EMEA', 'APAC', 'LATAM'] as const

interface CreateSupplierDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (supplier: Supplier) => void
}

export function CreateSupplierDialog({
  open,
  onOpenChange,
  onCreated,
}: CreateSupplierDialogProps) {
  const { notify } = useToast()
  const [submitError, setSubmitError] = React.useState<string | null>(null)

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<CreateSupplierFormValues>({
    resolver: zodResolver(createSupplierSchema),
    defaultValues: {
      category: 'Precision Machining & Components',
      tier: 'Preferred',
      region: 'North America',
      primaryPlant: MANUFACTURING_PLANTS[0],
      annualContractedSpendUsd: 2500000,
      isoCertifications: 'ISO 9001:2015, IATF 16949',
    },
  })

  const onSubmit = async (values: CreateSupplierFormValues) => {
    setSubmitError(null)
    try {
      const response = await supplierService.create({
        legalName: values.legalName,
        code: values.code.toUpperCase(),
        dunsNumber: values.dunsNumber,
        taxId: values.taxId,
        category: values.category,
        tier: values.tier,
        country: values.country,
        region: values.region,
        headquarters: values.headquarters,
        plantsServed: [values.primaryPlant],
        annualContractedSpendUsd: values.annualContractedSpendUsd,
        accountOwner: values.accountOwner,
        primaryContact: {
          name: values.contactName,
          role: values.contactRole,
          email: values.contactEmail,
          phone: values.contactPhone,
        },
        isoCertifications: values.isoCertifications
          ? values.isoCertifications
              .split(',')
              .map((c) => c.trim())
              .filter(Boolean)
          : [],
        notes: values.notes,
      })

      notify({
        tone: 'success',
        title: 'Supplier Registered',
        description: `${response.data.legalName} (${response.data.code}) added via ${response.meta.source}.`,
      })
      reset()
      onOpenChange(false)
      onCreated(response.data)
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to create supplier')
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Manual Supplier Fallback Registration</DialogTitle>
          <DialogDescription>
            Restricted fallback for historical or unmapped exception suppliers (<code>recordOrigin: MANUAL</code>). Authoritative supplier master records are expected to synchronize via ERP/enterprise integrations.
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
              label="Legal Entity Name"
              htmlFor="legalName"
              required
              error={errors.legalName?.message}
            >
              <Input
                id="legalName"
                placeholder="e.g. Precision Forgings Corp."
                {...register('legalName')}
              />
            </FormField>

            <FormField
              label="Supplier Code"
              htmlFor="code"
              required
              error={errors.code?.message}
              hint="Format: SUP-XX-0000"
            >
              <Input id="code" placeholder="SUP-US-8410" {...register('code')} />
            </FormField>

            <FormField
              label="DUNS Number"
              htmlFor="dunsNumber"
              required
              error={errors.dunsNumber?.message}
            >
              <Input id="dunsNumber" placeholder="14-582-9014" {...register('dunsNumber')} />
            </FormField>

            <FormField label="Tax ID / VAT" htmlFor="taxId" required error={errors.taxId?.message}>
              <Input id="taxId" placeholder="US-42-8910422" {...register('taxId')} />
            </FormField>

            <FormField label="Manufacturing Category" required error={errors.category?.message}>
              <Controller
                control={control}
                name="category"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {CATEGORIES.map((c) => (
                        <SelectItem key={c} value={c}>
                          {c}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField label="Supplier Tier" required error={errors.tier?.message}>
              <Controller
                control={control}
                name="tier"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {TIERS.map((t) => (
                        <SelectItem key={t} value={t}>
                          {t}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField label="Country" htmlFor="country" required error={errors.country?.message}>
              <Input id="country" placeholder="United States" {...register('country')} />
            </FormField>

            <FormField label="Region" required error={errors.region?.message}>
              <Controller
                control={control}
                name="region"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {REGIONS.map((r) => (
                        <SelectItem key={r} value={r}>
                          {r}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField
              label="Headquarters"
              htmlFor="headquarters"
              required
              error={errors.headquarters?.message}
            >
              <Input id="headquarters" placeholder="Pittsburgh, PA, USA" {...register('headquarters')} />
            </FormField>

            <FormField label="Primary Plant Served" required error={errors.primaryPlant?.message}>
              <Controller
                control={control}
                name="primaryPlant"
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

            <FormField
              label="Annual Contracted Spend (USD)"
              htmlFor="annualContractedSpendUsd"
              required
              error={errors.annualContractedSpendUsd?.message}
            >
              <Input
                id="annualContractedSpendUsd"
                type="number"
                min={0}
                step="any"
                {...register('annualContractedSpendUsd')}
              />
            </FormField>

            <FormField
              label="Internal Account Owner"
              htmlFor="accountOwner"
              required
              error={errors.accountOwner?.message}
            >
              <Input id="accountOwner" placeholder="David Chen" {...register('accountOwner')} />
            </FormField>
          </div>

          <div className="border-t border-slate-100 pt-3">
            <h4 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Primary Commercial Contact
            </h4>
            <div className="grid gap-4 sm:grid-cols-2">
              <FormField
                label="Contact Name"
                htmlFor="contactName"
                required
                error={errors.contactName?.message}
              >
                <Input id="contactName" placeholder="Alex Rivera" {...register('contactName')} />
              </FormField>
              <FormField
                label="Title / Role"
                htmlFor="contactRole"
                required
                error={errors.contactRole?.message}
              >
                <Input id="contactRole" placeholder="Director of Key Accounts" {...register('contactRole')} />
              </FormField>
              <FormField
                label="Corporate Email"
                htmlFor="contactEmail"
                required
                error={errors.contactEmail?.message}
              >
                <Input id="contactEmail" type="email" placeholder="arivera@supplier.com" {...register('contactEmail')} />
              </FormField>
              <FormField
                label="Phone"
                htmlFor="contactPhone"
                required
                error={errors.contactPhone?.message}
              >
                <Input id="contactPhone" placeholder="+1 (412) 555-0192" {...register('contactPhone')} />
              </FormField>
            </div>
          </div>

          <FormField
            label="ISO / Quality Certifications"
            htmlFor="isoCertifications"
            hint="Comma-separated list (e.g. ISO 9001:2015, IATF 16949)"
          >
            <Input id="isoCertifications" {...register('isoCertifications')} />
          </FormField>

          <FormField label="Commercial Notes" htmlFor="notes" error={errors.notes?.message}>
            <Textarea
              id="notes"
              placeholder="Optional compliance context, rebate terms, or quality watch notes..."
              {...register('notes')}
            />
          </FormField>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? 'Registering...' : 'Register Supplier'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
