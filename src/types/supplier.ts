export type SupplierTier = 'Strategic' | 'Preferred' | 'Approved' | 'Under Watch'

export type SupplierStatus = 'Active' | 'Under Review' | 'Probation' | 'Suspended'

export type RiskLevel = 'Low' | 'Medium' | 'High' | 'Critical'

export type ManufacturingCategory =
  | 'Precision Machining & Components'
  | 'Specialty Alloys & Raw Materials'
  | 'Industrial Automation & PLC'
  | 'Plant Maintenance & Calibration'
  | 'Packaging & Logistics'
  | 'Surface Treatment & Coatings'

export interface SupplierContact {
  name: string
  role: string
  email: string
  phone: string
}

export interface Supplier {
  id: string
  code: string
  legalName: string
  dunsNumber: string
  taxId: string
  category: ManufacturingCategory
  tier: SupplierTier
  status: SupplierStatus
  riskLevel: RiskLevel
  country: string
  region: string
  headquarters: string
  plantsServed: string[]
  annualContractedSpendUsd: number
  activeContractCount: number
  openExceptionCount: number
  identifiedExposureUsd: number
  recoveredYtdUsd: number
  complianceScorePct: number
  onTimeDeliveryPct: number
  qualityAcceptancePct: number
  lastAuditDate: string
  primaryContact: SupplierContact
  accountOwner: string
  isoCertifications: string[]
  notes: string
}

export interface CreateSupplierPayload {
  legalName: string
  code: string
  dunsNumber: string
  taxId: string
  category: ManufacturingCategory
  tier: SupplierTier
  country: string
  region: string
  headquarters: string
  plantsServed: string[]
  annualContractedSpendUsd: number
  accountOwner: string
  primaryContact: SupplierContact
  isoCertifications: string[]
  notes?: string
}

export interface SupplierFilters {
  search?: string
  status?: SupplierStatus | 'ALL'
  tier?: SupplierTier | 'ALL'
  riskLevel?: RiskLevel | 'ALL'
  category?: ManufacturingCategory | 'ALL'
}
