import { apiRequest } from '@/services/apiClient'
import type {
  EvidenceReferenceDTO,
  ExtractionRunDetailResponseDTO,
  HumanCorrectionDTO,
  PendingDocumentReviewSummaryDTO,
  PersistedExtractedFactDTO,
  PersistedExtractionRunDTO,
  PersistedObligationCandidateDTO,
  ReviewDecisionStatus,
} from '@/types/extractionReview'

export const extractionReviewApi = {
  listPendingDocuments(signal?: AbortSignal) {
    return apiRequest<PendingDocumentReviewSummaryDTO[]>('/doc-intel/review/pending', { signal })
  },

  listRuns(
    params?: { document_id?: string; review_status?: ReviewDecisionStatus },
    signal?: AbortSignal
  ) {
    return apiRequest<PersistedExtractionRunDTO[]>('/doc-intel/review/runs', {
      query: params,
      signal,
    })
  },

  getRunDetail(runId: string, signal?: AbortSignal) {
    return apiRequest<ExtractionRunDetailResponseDTO>(
      `/doc-intel/review/runs/${encodeURIComponent(runId)}`,
      { signal }
    )
  },

  listFacts(runId: string, signal?: AbortSignal) {
    return apiRequest<PersistedExtractedFactDTO[]>(
      `/doc-intel/review/runs/${encodeURIComponent(runId)}/facts`,
      { signal }
    )
  },

  getFactEvidence(factId: string, signal?: AbortSignal) {
    return apiRequest<EvidenceReferenceDTO | null>(
      `/doc-intel/review/facts/${encodeURIComponent(factId)}/evidence`,
      { signal }
    )
  },

  approveFact(factId: string, reason: string) {
    return apiRequest<PersistedExtractedFactDTO>(
      `/doc-intel/review/facts/${encodeURIComponent(factId)}/approve`,
      { method: 'POST', body: { reason } }
    )
  },

  rejectFact(factId: string, reason: string) {
    return apiRequest<PersistedExtractedFactDTO>(
      `/doc-intel/review/facts/${encodeURIComponent(factId)}/reject`,
      { method: 'POST', body: { reason } }
    )
  },

  requestFactCorrection(factId: string, reason: string) {
    return apiRequest<PersistedExtractedFactDTO>(
      `/doc-intel/review/facts/${encodeURIComponent(factId)}/request-correction`,
      { method: 'POST', body: { reason } }
    )
  },

  submitCorrection(factId: string, correctedValue: unknown, reason: string) {
    return apiRequest<HumanCorrectionDTO>(
      `/doc-intel/review/facts/${encodeURIComponent(factId)}/corrections`,
      { method: 'POST', body: { corrected_value: correctedValue, reason } }
    )
  },

  listCorrectionHistory(factId: string, signal?: AbortSignal) {
    return apiRequest<HumanCorrectionDTO[]>(
      `/doc-intel/review/facts/${encodeURIComponent(factId)}/corrections`,
      { signal }
    )
  },

  decideCorrection(correctionId: string, decision: 'APPROVE' | 'REJECT', note: string) {
    return apiRequest<HumanCorrectionDTO>(
      `/doc-intel/review/corrections/${encodeURIComponent(correctionId)}/decision`,
      { method: 'POST', body: { decision, note } }
    )
  },

  decideObligation(
    obligationId: string,
    payload: {
      decision: 'APPROVE' | 'REJECT' | 'ESCALATE' | 'PROMOTE'
      reason: string
      contract_id?: string
      contract_version_id?: string
    }
  ) {
    return apiRequest<PersistedObligationCandidateDTO>(
      `/doc-intel/review/obligations/${encodeURIComponent(obligationId)}/decision`,
      { method: 'POST', body: payload }
    )
  },

  escalateRun(runId: string, reason: string, clauseReference?: string) {
    return apiRequest<PersistedExtractionRunDTO>(
      `/doc-intel/review/runs/${encodeURIComponent(runId)}/escalate`,
      { method: 'POST', body: { reason, clause_reference: clauseReference } }
    )
  },
}
