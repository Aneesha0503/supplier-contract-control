/**
 * TypeScript Contracts for Document Extraction Persistence & Human Review (Phase 1, Task 8).
 * Mirrors `backend/app/modules/doc_intel/review_schemas.py`.
 * Never exposes internal object storage keys or credentials.
 */

export type ReviewDecisionStatus =
  | 'PENDING_REVIEW'
  | 'APPROVED'
  | 'REJECTED'
  | 'NEEDS_CORRECTION'
  | 'ESCALATED'

export type CorrectionApprovalStatus = 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED'

export type ObligationReviewStatus =
  | 'PENDING_REVIEW'
  | 'APPROVED_CANDIDATE'
  | 'PROMOTED_TO_OBLIGATION'
  | 'REJECTED'
  | 'ESCALATED'

export type FieldExtractionStatus = 'EXTRACTED' | 'MISSING' | 'AMBIGUOUS' | 'INVALID' | 'NEEDS_REVIEW'

export type FieldValidationStatus =
  | 'VALID'
  | 'INVALID_FORMAT'
  | 'ARITHMETIC_MISMATCH'
  | 'MISSING_EVIDENCE'
  | 'PENDING_REVIEW'
  | 'HUMAN_VERIFIED'
  | 'HUMAN_CORRECTED'

export interface EvidenceReferenceDTO {
  tenant_id: string
  document_id: string
  document_version: string
  sha256: string
  page_number?: number | null
  section_heading?: string | null
  paragraph_index?: number | null
  table_index?: number | null
  row_index?: number | null
  col_index?: number | null
  sheet_name?: string | null
  cell_ref?: string | null
  email_message_id?: string | null
  original_text: string
  text_origin: 'NATIVE_TEXT' | 'OCR_TEXT'
}

export interface PersistedValidationSummaryDTO {
  mean_extraction_confidence: number
  structural_valid: boolean
  evidence_complete: boolean
  cross_field_consistent: boolean
  human_review_required: boolean
  review_reasons: string[]
  structural_errors: string[]
  consistency_warnings: string[]
}

export interface PersistedExtractionRunDTO {
  run_id: string
  tenant_id: string
  document_id: string
  document_name: string
  document_version: string
  document_checksum: string
  document_preview_excerpt?: string | null
  classification_category: string
  classification_confidence: number
  classification_method: string
  extraction_status: 'SUCCEEDED' | 'PARTIAL' | 'FAILED'
  parser_name: string
  parser_version: string
  ocr_engine?: string | null
  ocr_version?: string | null
  model_name: string
  model_version: string
  prompt_version: string
  schema_version: string
  extracted_at: string
  validation_summary: PersistedValidationSummaryDTO
  processing_errors: string[]
  prompt_injection_detected: boolean
  review_status: ReviewDecisionStatus
  fact_count: number
  pending_fact_count: number
  obligation_candidate_count: number
}

export interface PersistedExtractedFactDTO {
  fact_id: string
  run_id: string
  tenant_id: string
  document_id: string
  field_name: string
  original_extracted_value?: string | null
  original_normalized_value?: unknown
  effective_value?: unknown
  active_correction_id?: string | null
  data_type: string
  confidence: number
  extraction_status: FieldExtractionStatus
  validation_status: FieldValidationStatus
  evidence?: EvidenceReferenceDTO | null
  reviewer_status: ReviewDecisionStatus
  last_reviewed_by_id?: string | null
  last_reviewed_by_name?: string | null
  last_reviewed_at?: string | null
  last_submitted_correction_by_id?: string | null
}

export interface PersistedObligationCandidateDTO {
  candidate_id: string
  run_id: string
  tenant_id: string
  document_id: string
  contract_id?: string | null
  contract_version_id?: string | null
  authority_status: string
  category: string
  clause_reference?: string | null
  summary: string
  responsible_party: string
  threshold_or_target?: string | null
  penalty_or_remedy?: string | null
  confidence: number
  evidence?: EvidenceReferenceDTO | null
  review_status: ObligationReviewStatus
  reviewed_by_id?: string | null
  reviewed_by_name?: string | null
  reviewed_at?: string | null
  promoted_obligation_id?: string | null
  escalation_reason?: string | null
}

export interface HumanCorrectionDTO {
  correction_id: string
  tenant_id: string
  run_id: string
  fact_id: string
  document_id: string
  field_name: string
  original_value: unknown
  corrected_value: unknown
  reviewer_id: string
  reviewer_name: string
  reviewer_role: string
  reason: string
  submitted_at: string
  approval_status: CorrectionApprovalStatus
  approved_by_id?: string | null
  approved_by_name?: string | null
  approved_at?: string | null
  approval_note?: string | null
  audit_reference: string
}

export interface ReviewDecisionRecordDTO {
  decision_id: string
  tenant_id: string
  target_type: 'EXTRACTION_RUN' | 'EXTRACTED_FACT' | 'OBLIGATION_CANDIDATE' | 'CORRECTION'
  target_id: string
  previous_status: string
  new_status: string
  actor_id: string
  actor_name: string
  actor_role: string
  reason: string
  decided_at: string
  audit_reference: string
}

export interface PendingDocumentReviewSummaryDTO {
  run_id: string
  document_id: string
  document_name: string
  document_version: string
  document_checksum: string
  classification_category: string
  review_status: ReviewDecisionStatus
  mean_confidence: number
  human_review_required: boolean
  review_reasons: string[]
  total_facts: number
  pending_facts: number
  obligation_candidates: number
  extracted_at: string
}

export interface ExtractionRunDetailResponseDTO {
  run: PersistedExtractionRunDTO
  facts: PersistedExtractedFactDTO[]
  obligations: PersistedObligationCandidateDTO[]
  corrections: HumanCorrectionDTO[]
  review_history: ReviewDecisionRecordDTO[]
}
