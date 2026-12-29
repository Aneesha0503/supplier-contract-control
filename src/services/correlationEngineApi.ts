import { apiRequest } from '@/services/apiClient'

export type CorrelationState =
  | 'VERIFIED'
  | 'AI_PROPOSED'
  | 'PENDING_REVIEW'
  | 'AMBIGUOUS'
  | 'REJECTED'
  | 'REVOKED'

export interface MatchingEvidenceDTO {
  priority_tier: string
  source_field: string
  target_field: string
  matched_value: string
  description: string
}

export interface ConflictingEvidenceDTO {
  conflict_code: string
  field_name: string
  source_value?: unknown
  target_value?: unknown
  description: string
  severity: 'ERROR' | 'WARNING'
}

export interface ScoreBreakdownDTO {
  base_tier_score: number
  corroborating_bonus: number
  conflict_penalty: number
  ambiguity_penalty: number
  final_score: number
  explanation: string
}

export interface CorrelationHistoryEntryDTO {
  history_id: string
  correlation_id: string
  tenant_id: string
  previous_state?: CorrelationState | null
  new_state: CorrelationState
  actor_id?: string | null
  actor_name: string
  actor_role: string
  reason: string
  decided_at_utc: string
  audit_reference: string
}

export interface CrossSourceCorrelationRecordDTO {
  correlation_id: string
  tenant_id: string
  relationship_type: string
  state: CorrelationState
  source_entity_type: string
  source_canonical_id: string
  source_record_id: string
  source_system: string
  target_entity_type: string
  target_canonical_id: string
  target_record_id: string
  target_system: string
  rule_id: string
  rule_version: string
  score: ScoreBreakdownDTO
  matching_evidence: MatchingEvidenceDTO[]
  conflicting_evidence: ConflictingEvidenceDTO[]
  reviewed_by_name?: string | null
  reviewed_at_utc?: string | null
  resolution_reason?: string | null
  history: CorrelationHistoryEntryDTO[]
}

export const correlationEngineApi = {
  listRelationships(
    params?: { state?: CorrelationState; entity_type?: string; entity_id?: string },
    signal?: AbortSignal
  ) {
    return apiRequest<CrossSourceCorrelationRecordDTO[]>('/correlation/relationships', {
      query: params,
      signal,
    })
  },

  listPendingReview(signal?: AbortSignal) {
    return apiRequest<CrossSourceCorrelationRecordDTO[]>('/correlation/relationships/pending', {
      signal,
    })
  },

  getDetail(correlationId: string, signal?: AbortSignal) {
    return apiRequest<CrossSourceCorrelationRecordDTO>(
      `/correlation/relationships/${encodeURIComponent(correlationId)}`,
      { signal }
    )
  },

  getHistory(correlationId: string, signal?: AbortSignal) {
    return apiRequest<CorrelationHistoryEntryDTO[]>(
      `/correlation/relationships/${encodeURIComponent(correlationId)}/history`,
      { signal }
    )
  },

  approve(correlationId: string, reason: string) {
    return apiRequest<CrossSourceCorrelationRecordDTO>(
      `/correlation/relationships/${encodeURIComponent(correlationId)}/approve`,
      { method: 'POST', body: { reason } }
    )
  },

  reject(correlationId: string, reason: string) {
    return apiRequest<CrossSourceCorrelationRecordDTO>(
      `/correlation/relationships/${encodeURIComponent(correlationId)}/reject`,
      { method: 'POST', body: { reason } }
    )
  },

  revoke(correlationId: string, reason: string) {
    return apiRequest<CrossSourceCorrelationRecordDTO>(
      `/correlation/relationships/${encodeURIComponent(correlationId)}/revoke`,
      { method: 'POST', body: { reason } }
    )
  },
}
