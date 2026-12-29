import { apiRequest } from '@/services/apiClient'

export type AuthorityStatus =
  | 'AUTHORITATIVE'
  | 'PENDING_EXECUTION'
  | 'PENDING_EFFECTIVE_DATE'
  | 'PENDING_REVIEW'
  | 'CONFLICTED'
  | 'SUPERSEDED'
  | 'EXPIRED'
  | 'UNVERIFIED'

export type ObligationLifecycleState =
  | 'DETECTED'
  | 'EXTRACTED'
  | 'PENDING_REVIEW'
  | 'APPROVED'
  | 'ACTIVE'
  | 'SUSPENDED'
  | 'FULFILLED'
  | 'BREACHED'
  | 'EXPIRED'
  | 'SUPERSEDED'
  | 'REJECTED'
  | 'WITHDRAWN'

export interface EvidenceProvenanceDTO {
  source_system: string
  source_record_id: string
  document_id?: string | null
  document_sha256?: string | null
  page?: number | null
  paragraph?: string | null
  table_ref?: string | null
  cell_ref?: string | null
  extraction_run_id?: string | null
  correlation_link_id?: string | null
  correlation_status?: 'VERIFIED' | 'PROPOSED' | 'AMBIGUOUS' | 'REJECTED' | null
  excerpt?: string | null
}

export interface ContractKnowledgeDTO {
  contract_id: string
  tenant_id: string
  organization_id: string
  supplier_id: string
  supplier_name: string
  contract_reference: string
  title: string
  contract_type: string
  execution_status: string
  effective_date: string
  expiry_date?: string | null
  renewal_date?: string | null
  governing_currency: string
  contract_value?: string | null
  payment_terms: string
  delivery_terms: string
  contract_status: string
  authority_status: AuthorityStatus
  source_system: string
  source_record_id: string
  original_document_refs: string[]
  provenance: EvidenceProvenanceDTO[]
  created_at: string
  updated_at: string
}

export interface ContractVersionDTO {
  version_id: string
  contract_id: string
  sequence_number: number
  version_number: string
  version_kind: string
  source_document_ref?: string | null
  document_sha256?: string | null
  execution_status: string
  effective_date: string
  expiry_date?: string | null
  supersedes_version_id?: string | null
  superseded_by_version_id?: string | null
  approval_status: string
  authority_status: AuthorityStatus
  is_finalized: boolean
  terms_snapshot: Record<string, unknown>
  provenance: EvidenceProvenanceDTO[]
}

export interface ContractAmendmentDTO {
  amendment_id: string
  contract_id: string
  amendment_reference: string
  amendment_number: number
  title: string
  changed_clauses: string[]
  original_terms: Record<string, unknown>
  proposed_revised_terms: Record<string, unknown>
  lifecycle_state: string
  approval_status: string
  execution_status: string
  authority_status: AuthorityStatus
  effective_date: string
  expiry_date?: string | null
  executed_document_ref?: string | null
  human_review_decision?: string | null
  evidence_references: EvidenceProvenanceDTO[]
}

export interface ContractObligationDTO {
  obligation_id: string
  contract_id: string
  contract_version_id?: string | null
  amendment_reference?: string | null
  supplier_id: string
  category: string
  title: string
  description: string
  responsible_party: string
  beneficiary: string
  expected_action: string
  expected_quantity?: string | null
  expected_value?: string | null
  currency?: string | null
  unit_of_measurement?: string | null
  frequency: string
  start_date?: string | null
  due_date?: string | null
  expiry_date?: string | null
  tolerance_threshold?: string | null
  severity: string
  is_mandatory: boolean
  origin_type: string
  lifecycle_state: ObligationLifecycleState
  authority_status: AuthorityStatus
  review_status: string
  source_document_ref?: string | null
  provenance: EvidenceProvenanceDTO[]
  extraction_run_id?: string | null
  approved_by?: string | null
  approval_rationale?: string | null
  superseded_by_obligation_id?: string | null
}

export interface ContractClauseDTO {
  clause_id: string
  contract_id: string
  contract_version_id: string
  clause_ref: string
  clause_category: string
  original_clause_text: string
  normalized_terms: Record<string, unknown>
  is_ambiguous: boolean
  ambiguity_note?: string | null
  source_location?: EvidenceProvenanceDTO | null
  review_status: string
  authority_status: AuthorityStatus
}

export interface ContractConflictDTO {
  conflict_id: string
  contract_id: string
  conflict_type: string
  affected_clause_or_term: string
  conflicting_entity_ids: string[]
  description: string
  status: string
  winning_entity_id?: string | null
  resolution_rationale?: string | null
  resolved_by?: string | null
  resolved_at?: string | null
}

export interface AuthorityResolutionDTO {
  resolution_id: string
  contract_id: string
  as_of_date: string
  overall_authority_status: AuthorityStatus
  authoritative_version_id?: string | null
  applied_amendment_ids: string[]
  effective_terms: Record<string, unknown>
  conflicts: ContractConflictDTO[]
  reasoning: string[]
  evidence_references: EvidenceProvenanceDTO[]
}

export interface ContractAuditEventDTO {
  event_id: string
  entity_type: string
  entity_id: string
  action: string
  actor_id: string
  actor_role: string
  reason: string
  timestamp: string
}

export interface ContractKnowledgeDetailDTO {
  contract: ContractKnowledgeDTO
  versions: ContractVersionDTO[]
  amendments: ContractAmendmentDTO[]
  obligations: ContractObligationDTO[]
  clauses: ContractClauseDTO[]
  conflicts: ContractConflictDTO[]
  authority: AuthorityResolutionDTO
  auditHistory: ContractAuditEventDTO[]
}

export const contractKnowledgeApi = {
  listContracts(signal?: AbortSignal) {
    return apiRequest<ContractKnowledgeDTO[]>('/contract-knowledge/contracts', { signal })
  },

  getContractDetail(contractId: string, asOfDate?: string, signal?: AbortSignal) {
    return apiRequest<ContractKnowledgeDetailDTO>(
      `/contract-knowledge/contracts/${encodeURIComponent(contractId)}`,
      { query: asOfDate ? { asOfDate } : undefined, signal }
    )
  },

  listObligations(
    params?: { contractId?: string; lifecycleState?: string; authorityStatus?: string },
    signal?: AbortSignal
  ) {
    return apiRequest<ContractObligationDTO[]>('/contract-knowledge/obligations', {
      query: params,
      signal,
    })
  },

  reviewObligation(
    obligationId: string,
    payload: { decision: 'APPROVE' | 'REJECT'; rationale: string }
  ) {
    return apiRequest<ContractObligationDTO>(
      `/contract-knowledge/obligations/${encodeURIComponent(obligationId)}/review`,
      { method: 'POST', body: payload }
    )
  },

  transitionObligation(
    obligationId: string,
    payload: {
      targetState: ObligationLifecycleState
      reason: string
      asOfDate?: string
      supersededByObligationId?: string
    }
  ) {
    return apiRequest<ContractObligationDTO>(
      `/contract-knowledge/obligations/${encodeURIComponent(obligationId)}/transition`,
      { method: 'POST', body: payload }
    )
  },

  resolveConflict(
    contractId: string,
    conflictId: string,
    payload: { winningEntityId: string; resolutionRationale: string }
  ) {
    return apiRequest<ContractConflictDTO>(
      `/contract-knowledge/contracts/${encodeURIComponent(contractId)}/conflicts/${encodeURIComponent(conflictId)}/resolve`,
      { method: 'POST', body: payload }
    )
  },
}
