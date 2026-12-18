import { z } from 'zod'

export const stageDocumentUploadSchema = z.object({
  fileName: z
    .string()
    .trim()
    .min(5, 'Enter a document file name (e.g. INV-RM-90540.pdf)')
    .regex(/\.(pdf|xlsx|csv|zip|docx)$/i, 'Supported formats: .pdf, .xlsx, .csv, .docx, .zip'),
  category: z.enum([
    'Executed Contract',
    'Amendment / Addendum',
    'Quality Inspection Certificate',
    'Goods Receipt Note',
    'Supplier Invoice',
    'Service Completion Report',
    'Assurance Evidence Pack',
  ]),
  supplierId: z.string().min(1, 'Select a supplier'),
  contractNumber: z.string().trim().optional(),
  plant: z.string().min(1, 'Select a manufacturing plant'),
  uploadedBy: z.string().trim().min(2, 'Uploader name is required'),
})

export type StageDocumentUploadValues = z.infer<typeof stageDocumentUploadSchema>
