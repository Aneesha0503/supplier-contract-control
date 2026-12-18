import { z } from 'zod'

export const createContractSchema = z
  .object({
    contractNumber: z
      .string()
      .trim()
      .regex(/^(MSA|SLA|BPA|TOL|LOG)-\d{4}-\d{4}$/i, 'Use format MSA-2026-0001 (prefix MSA/SLA/BPA/TOL/LOG)'),
    title: z.string().trim().min(5, 'Contract title must be at least 5 characters'),
    supplierId: z.string().trim().min(1, 'Select a registered supplier'),
    contractType: z.enum([
      'Master Supply Agreement',
      'Equipment Maintenance SLA',
      'Blanket Purchase Agreement',
      'Tolling & Subcontracting',
      'Logistics & Freight Framework',
    ]),
    totalContractValueUsd: z.coerce
      .number()
      .positive('Total contract value must be greater than $0'),
    effectiveDate: z.string().min(1, 'Effective date is required'),
    expirationDate: z.string().min(1, 'Expiration date is required'),
    renewalNoticeDays: z.coerce.number().int().min(15, 'Minimum 15 days').max(365, 'Maximum 365 days'),
    autoRenew: z.boolean(),
    paymentTerms: z.enum(['Net 30', 'Net 45', 'Net 60', 'Net 90']),
    coveredPlant: z.string().min(1, 'Select at least one covered plant'),
    contractOwner: z.string().trim().min(2, 'Contract owner is required'),
    legalReviewer: z.string().trim().min(2, 'Legal reviewer is required'),
    summary: z.string().trim().min(15, 'Provide a concise scope summary (min 15 characters)'),
  })
  .refine(
    (data) => {
      const start = new Date(data.effectiveDate).getTime()
      const end = new Date(data.expirationDate).getTime()
      return !Number.isNaN(start) && !Number.isNaN(end) && end > start
    },
    {
      path: ['expirationDate'],
      message: 'Expiration date must be after the effective date',
    }
  )

export type CreateContractFormValues = z.infer<typeof createContractSchema>
