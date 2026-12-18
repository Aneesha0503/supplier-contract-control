import { z } from 'zod'

export const updateComplianceRuleSchema = z.object({
  thresholdValue: z.string().trim().min(3, 'Enter a clear contractual tolerance or threshold'),
  recoveryFormula: z.string().trim().min(5, 'Specify the commercial recovery formula'),
  severityOnBreach: z.enum(['Low', 'Medium', 'High', 'Critical']),
  enabled: z.boolean(),
})

export type UpdateComplianceRuleValues = z.infer<typeof updateComplianceRuleSchema>
