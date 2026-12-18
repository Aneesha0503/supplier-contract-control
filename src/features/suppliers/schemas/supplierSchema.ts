import { z } from 'zod'

export const createSupplierSchema = z.object({
  legalName: z.string().trim().min(3, 'Legal name must be at least 3 characters'),
  code: z
    .string()
    .trim()
    .regex(/^SUP-[A-Z]{2}-\d{4}$/i, 'Use format SUP-XX-0000 (e.g. SUP-US-8410)'),
  dunsNumber: z
    .string()
    .trim()
    .regex(/^\d{2}-\d{3}-\d{4}$/, 'Use DUNS format 00-000-0000'),
  taxId: z.string().trim().min(5, 'Enter a valid corporate tax ID / VAT'),
  category: z.enum([
    'Precision Machining & Components',
    'Specialty Alloys & Raw Materials',
    'Industrial Automation & PLC',
    'Plant Maintenance & Calibration',
    'Packaging & Logistics',
    'Surface Treatment & Coatings',
  ]),
  tier: z.enum(['Strategic', 'Preferred', 'Approved', 'Under Watch']),
  country: z.string().trim().min(2, 'Country is required'),
  region: z.enum(['North America', 'EMEA', 'APAC', 'LATAM']),
  headquarters: z.string().trim().min(3, 'Headquarters city/region is required'),
  primaryPlant: z.string().trim().min(2, 'Select at least one plant served'),
  annualContractedSpendUsd: z.coerce
    .number()
    .positive('Annual contracted spend must be greater than $0'),
  accountOwner: z.string().trim().min(2, 'Account owner is required'),
  contactName: z.string().trim().min(2, 'Primary contact name is required'),
  contactRole: z.string().trim().min(2, 'Contact title/role is required'),
  contactEmail: z.string().trim().email('Enter a valid corporate email address'),
  contactPhone: z.string().trim().min(7, 'Enter a valid phone number'),
  isoCertifications: z.string().trim().optional(),
  notes: z.string().trim().max(500, 'Keep notes under 500 characters').optional(),
})

export type CreateSupplierFormValues = z.infer<typeof createSupplierSchema>
