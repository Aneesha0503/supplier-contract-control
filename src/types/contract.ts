export type ContractType =
  | 'Master Supply Agreement'
  | 'Equipment Maintenance SLA'
  | 'Blanket Purchase Agreement'
  | 'Tolling & Subcontracting'
  | 'Logistics & Freight Framework'

export type ContractStatus =
  | 'Active'
  | 'Expiring Soon'
  | 'In Renewal'
  | 'Under Audit'
  | 'Draft'
  | 'Terminated'

export type ObligationStatus = 'Compliant' | 'At Risk' | 'Breached' | 'Pending Verification'

export type ObligationCategory =
  | 'Pricing & Volume Rebate'
  | 'Delivery & Lead Time'
  | 'Quality & Inspection'
  | 'SLA Response & Uptime'
  | 'Warranty & Spares'
  | 'Invoicing & Payment Terms'

export interface ContractObligation {
  id: string
  clauseRef: string
  title: string
  category: ObligationCategory
  threshold: string
  actualPerformance: string
  verificationFrequency: 'Per Shipment' | 'Monthly' | 'Quarterly' | 'Per Work Order'
  status: ObligationStatus
  financialPenaltyRule: string
  estimatedExposureUsd: number
  lastVerifiedAt: string
  activationState?: 'Verified Active' | 'AI Draft — Pending Verification'
  verifiedBy?: string
}

export interface PriceScheduleItem {
  id: string
  skuCode: string
  description: string
  uom: string
  contractedUnitPriceUsd: number
  latestInvoicedUnitPriceUsd: number
  maxAllowedVariancePct: number
  annualCommittedQty: number
  ytdReceivedQty: number
}

export interface ContractSlaTerm {
  id: string
  metricName: string
  targetValue: string
  measuredValue: string
  creditRule: string
  status: ObligationStatus
}

export interface Contract {
  id: string
  contractNumber: string
  title: string
  supplierId: string
  supplierName: string
  supplierCode: string
  contractType: ContractType
  status: ContractStatus
  currency: 'USD' | 'EUR'
  totalContractValueUsd: number
  ytdInvoicedSpendUsd: number
  effectiveDate: string
  expirationDate: string
  renewalNoticeDays: number
  autoRenew: boolean
  paymentTerms: string
  coveredPlants: string[]
  contractOwner: string
  legalReviewer: string
  complianceScorePct: number
  openExceptionCount: number
  identifiedExposureUsd: number
  recoveredToDateUsd: number
  obligations: ContractObligation[]
  priceSchedule: PriceScheduleItem[]
  slaTerms: ContractSlaTerm[]
  summary: string
}

export interface CreateContractPayload {
  contractNumber: string
  title: string
  supplierId: string
  contractType: ContractType
  totalContractValueUsd: number
  effectiveDate: string
  expirationDate: string
  renewalNoticeDays: number
  autoRenew: boolean
  paymentTerms: string
  coveredPlants: string[]
  contractOwner: string
  legalReviewer: string
  summary: string
}

export interface ContractFilters {
  search?: string
  status?: ContractStatus | 'ALL'
  contractType?: ContractType | 'ALL'
  supplierId?: string | 'ALL'
}
