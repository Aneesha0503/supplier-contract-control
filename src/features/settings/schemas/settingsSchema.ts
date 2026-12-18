import { z } from 'zod'

export const platformSettingsSchema = z
  .object({
    apiBaseUrl: z.string().trim().url('Enter a valid FastAPI base URL (e.g. http://localhost:8000/api/v1)'),
    useMockData: z.boolean(),
    priceVarianceTolerancePct: z.coerce
      .number()
      .min(0, 'Tolerance cannot be negative')
      .max(25, 'Tolerance cannot exceed 25%'),
    quantityShortfallTolerancePct: z.coerce
      .number()
      .min(0, 'Tolerance cannot be negative')
      .max(25, 'Tolerance cannot exceed 25%'),
    autoEscalateThresholdUsd: z.coerce.number().min(1000, 'Minimum threshold is $1,000'),
    dualApprovalThresholdUsd: z.coerce.number().min(1000, 'Minimum threshold is $1,000'),
    defaultCurrency: z.enum(['USD', 'EUR']),
    erpSyncSchedule: z.enum(['Hourly', 'Every 4 Hours', 'Daily 02:00 UTC']),
    notifyProcurementLeads: z.boolean(),
    notifyPlantControllers: z.boolean(),
  })
  .refine((data) => data.dualApprovalThresholdUsd >= data.autoEscalateThresholdUsd, {
    path: ['dualApprovalThresholdUsd'],
    message: 'Dual-approval threshold must be greater than or equal to auto-escalation threshold',
  })

export type PlatformSettingsFormValues = z.infer<typeof platformSettingsSchema>
