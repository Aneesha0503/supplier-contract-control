import { apiRequest } from '@/services/apiClient'

export type FindingClassification =
  | 'CONFIRMED_DEVIATION'
  | 'POTENTIAL_DEVIATION'
  | 'INSUFFICIENT_EVIDENCE'
  | 'CONFLICTING_EVIDENCE'
  | 'NO_DEVIATION'

export type FindingSeverity = 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export interface EvidencePointerDTO {
  source_system: string
  entity_type: string
  source_record_id: string
  canonical_id?: string | null
  correlation_id?: string | null
  correlation_state?: string | null
  evidence_role: 'AUTHORITATIVE' | 'OPERATIONAL' | 'SUPPLIER_CLAIM_UNVERIFIED' | 'CONFLICTING'
  excerpt?: string | null
}

export interface AssuranceFindingDTO {
  finding_id: string
  tenant_id: string
  supplier_code?: string | null
  contract_number?: string | null
  po_number?: string | null
  invoice_number?: string | null
  category: string
  rule_id: string
  rule_version: string
  classification: FindingClassification
  severity: FindingSeverity
  financial_exposure?: string | null
  currency?: string | null
  explanation: string
  expected_value?: unknown
  observed_value?: unknown
  supporting_evidence: EvidencePointerDTO[]
  correlation_states: string[]
  missing_evidence: string[]
  conflicting_evidence: string[]
  recommended_next_action: string
  evaluated_at_utc: string
  evaluation_version: number
}

export interface SupplierAssuranceEvaluationDTO {
  evaluation_id: string
  tenant_id: string
  scope: 'SUPPLIER' | 'PURCHASE_ORDER' | 'INVOICE' | 'CONTRACT'
  target_identifier: string
  supplier_code?: string | null
  contract_number?: string | null
  po_number?: string | null
  invoice_number?: string | null
  overall_classification: FindingClassification
  highest_severity: FindingSeverity
  authoritative_contract_version?: string | null
  unsigned_drafts_excluded: string[]
  quantity_summary: {
    ordered_qty: string
    delivered_qty: string
    accepted_qty: string
    rejected_qty: string
    quality_pending_qty: string
    invoiced_qty: string
  }
  financial_summary: {
    currency?: string | null
    currencies_observed: string[]
    currency_mismatch_detected: boolean
    ordered_value: string
    accepted_payable_value: string
    rejected_value: string
    quality_pending_value: string
    total_invoiced: string
    credit_debit_offset: string
    net_invoiced: string
    gross_exposure: string
    confirmed_variance: string
    proposed_recoverable_amount: string
  }
  findings: AssuranceFindingDTO[]
  case_readiness: {
    readiness_level: string
    human_approval_required: true
    auto_created_case: false
    recommended_case_type?: string | null
    triggering_finding_ids: string[]
    rationale: string
  }
  provenance: {
    evaluation_version: number
    input_fingerprint: string
    evaluated_at_utc: string
    evaluated_by_name: string
    record_count: number
    correlation_count: number
  }
  read_only_mode: true
}

export const supplierAssuranceEvalApi = {
  listHistory(signal?: AbortSignal) {
    return apiRequest<SupplierAssuranceEvaluationDTO[]>('/assurance/supplier-evaluations/history', {
      signal,
    })
  },
  getEvaluation(evaluationId: string, signal?: AbortSignal) {
    return apiRequest<SupplierAssuranceEvaluationDTO>(
      `/assurance/supplier-evaluations/${encodeURIComponent(evaluationId)}`,
      { signal }
    )
  },
  listFindings(params?: { evaluation_id?: string; supplier_code?: string }, signal?: AbortSignal) {
    return apiRequest<AssuranceFindingDTO[]>('/assurance/supplier-evaluations/findings', {
      query: params,
      signal,
    })
  },
}
