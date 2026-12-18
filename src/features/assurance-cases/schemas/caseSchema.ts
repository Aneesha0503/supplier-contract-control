import { z } from 'zod'

export const createAssuranceCaseSchema = z.object({
  title: z.string().trim().min(8, 'Case title must be at least 8 characters'),
  supplierId: z.string().min(1, 'Select a supplier'),
  contractId: z.string().min(1, 'Select a governing contract'),
  domain: z.enum(['Goods', 'Services', 'Pricing & Rebate', 'Quality', 'SLA']),
  severity: z.enum(['Low', 'Medium', 'High', 'Critical']),
  claimAmountUsd: z.coerce.number().positive('Claim amount must be greater than $0'),
  targetResolutionDate: z.string().min(1, 'Select a target resolution date'),
  owner: z.string().trim().min(2, 'Case owner is required'),
  clauseCitations: z.string().trim().min(3, 'Cite at least one contract clause'),
  nextAction: z.string().trim().min(8, 'Specify the immediate next recovery action'),
})

export type CreateAssuranceCaseValues = z.infer<typeof createAssuranceCaseSchema>
