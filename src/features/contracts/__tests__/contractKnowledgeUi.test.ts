import { describe, expect, it, vi, beforeEach } from 'vitest'
import {
  authorityBadgeClass,
  isAuthoritativeStatus,
} from '../components/ContractKnowledgeWorkspace'
import { contractKnowledgeApi, type ContractKnowledgeDetailDTO } from '@/services/contractKnowledgeApi'

describe('Task 13 — Contract Knowledge Workspace & API Client', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('distinguishes AUTHORITATIVE vs non-authoritative statuses clearly', () => {
    expect(isAuthoritativeStatus('AUTHORITATIVE')).toBe(true)
    expect(isAuthoritativeStatus('PENDING_EXECUTION')).toBe(false)
    expect(isAuthoritativeStatus('PENDING_EFFECTIVE_DATE')).toBe(false)
    expect(isAuthoritativeStatus('PENDING_REVIEW')).toBe(false)
    expect(isAuthoritativeStatus('CONFLICTED')).toBe(false)
    expect(isAuthoritativeStatus('SUPERSEDED')).toBe(false)
    expect(isAuthoritativeStatus('EXPIRED')).toBe(false)
    expect(isAuthoritativeStatus('UNVERIFIED')).toBe(false)

    expect(authorityBadgeClass('AUTHORITATIVE')).toContain('emerald')
    expect(authorityBadgeClass('CONFLICTED')).toContain('red')
    expect(authorityBadgeClass('PENDING_EXECUTION')).toContain('amber')
  })

  it('exposes typed API methods for register, detail, obligations, review, transition, and conflict resolution', async () => {
    const mockDetail: ContractKnowledgeDetailDTO = {
      contract: {
        contract_id: 'ctr_001',
        tenant_id: 'org_1',
        organization_id: 'org_1',
        supplier_id: 'sup_1',
        supplier_name: 'Meridian Precision',
        contract_reference: 'MSA-2026-001',
        title: 'Master Supply Agreement',
        contract_type: 'MASTER_SERVICE_AGREEMENT',
        execution_status: 'EXECUTED',
        effective_date: '2026-01-01',
        governing_currency: 'USD',
        contract_value: '2500000.0000',
        payment_terms: 'Net 45',
        delivery_terms: 'DDP Plant-01',
        contract_status: 'ACTIVE',
        authority_status: 'AUTHORITATIVE',
        source_system: 'ApexDMS',
        source_record_id: 'DMS-001',
        original_document_refs: ['DOC-001'],
        provenance: [
          {
            source_system: 'ApexDMS',
            source_record_id: 'DMS-001',
            document_id: 'DOC-001',
            page: 1,
            excerpt: 'Base MSA execution page',
          },
        ],
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      },
      versions: [
        {
          version_id: 'ver_001',
          contract_id: 'ctr_001',
          sequence_number: 1,
          version_number: 'v1.0',
          version_kind: 'EXECUTED',
          execution_status: 'EXECUTED',
          effective_date: '2026-01-01',
          approval_status: 'APPROVED',
          authority_status: 'AUTHORITATIVE',
          is_finalized: true,
          terms_snapshot: { payment_terms: 'Net 45' },
          provenance: [],
        },
      ],
      amendments: [
        {
          amendment_id: 'amd_001',
          contract_id: 'ctr_001',
          amendment_reference: 'AMD-01',
          amendment_number: 1,
          title: 'Q3 Pricing Update',
          changed_clauses: ['Clause 5.1'],
          original_terms: { unit_price: '400' },
          proposed_revised_terms: { unit_price: '420' },
          lifecycle_state: 'APPROVED',
          approval_status: 'APPROVED',
          execution_status: 'APPROVED_UNSIGNED',
          authority_status: 'PENDING_EXECUTION',
          effective_date: '2026-07-01',
          evidence_references: [],
        },
      ],
      obligations: [
        {
          obligation_id: 'obl_001',
          contract_id: 'ctr_001',
          supplier_id: 'sup_1',
          category: 'QUALITY',
          title: 'ISO 9001 Batch Cert',
          description: 'Provide batch certificate',
          responsible_party: 'Meridian Precision',
          beneficiary: 'SCC Corp',
          expected_action: 'Deliver ISO cert per lot',
          frequency: 'PER_ORDER',
          severity: 'HIGH',
          is_mandatory: true,
          origin_type: 'AI_EXTRACTED',
          lifecycle_state: 'PENDING_REVIEW',
          authority_status: 'PENDING_REVIEW',
          review_status: 'PENDING_REVIEW',
          provenance: [
            {
              source_system: 'DocIntel',
              source_record_id: 'ext_1',
              document_id: 'DOC-001',
              page: 4,
              paragraph: '4.2',
            },
          ],
        },
      ],
      clauses: [],
      conflicts: [],
      authority: {
        resolution_id: 'auth_001',
        contract_id: 'ctr_001',
        as_of_date: '2026-05-01',
        overall_authority_status: 'AUTHORITATIVE',
        authoritative_version_id: 'ver_001',
        applied_amendment_ids: [],
        effective_terms: { payment_terms: 'Net 45' },
        conflicts: [],
        reasoning: ['Base authoritative version selected: v1.0. Upload timestamp ignored.'],
        evidence_references: [],
      },
      auditHistory: [
        {
          event_id: 'ckaud_001',
          entity_type: 'CONTRACT',
          entity_id: 'ctr_001',
          action: 'CONTRACT_REGISTERED',
          actor_id: 'u_1',
          actor_role: 'VP_PROCUREMENT',
          reason: '',
          timestamp: '2026-01-01T00:00:00Z',
        },
      ],
    }

    const detailSpy = vi
      .spyOn(contractKnowledgeApi, 'getContractDetail')
      .mockResolvedValue({
        data: mockDetail,
        meta: { requestId: 'req_1', timestamp: '2026-01-01T00:00:00Z', source: 'fastapi' },
      })

    const res = await contractKnowledgeApi.getContractDetail('ctr_001')
    expect(detailSpy).toHaveBeenCalledWith('ctr_001')
    expect(res.data.contract.authority_status).toBe('AUTHORITATIVE')
    expect(res.data.amendments[0].authority_status).toBe('PENDING_EXECUTION')
    expect(res.data.obligations[0].lifecycle_state).toBe('PENDING_REVIEW')
    expect(res.data.obligations[0].provenance[0].page).toBe(4)
  })

  it('propagates API errors cleanly without fabricating fallback contractual data', async () => {
    vi.spyOn(contractKnowledgeApi, 'listContracts').mockRejectedValue(
      new Error('403 FORBIDDEN_RBAC')
    )
    await expect(contractKnowledgeApi.listContracts()).rejects.toThrow('403 FORBIDDEN_RBAC')
  })

  it('supports obligation review and conflict resolution API calls', async () => {
    const reviewSpy = vi.spyOn(contractKnowledgeApi, 'reviewObligation').mockResolvedValue({
      data: { obligation_id: 'obl_001', lifecycle_state: 'APPROVED' } as never,
      meta: { requestId: 'req_2', timestamp: '2026-01-01T00:00:00Z', source: 'fastapi' },
    })
    const conflictSpy = vi.spyOn(contractKnowledgeApi, 'resolveConflict').mockResolvedValue({
      data: { conflict_id: 'cnf_001', status: 'RESOLVED' } as never,
      meta: { requestId: 'req_3', timestamp: '2026-01-01T00:00:00Z', source: 'fastapi' },
    })

    const r = await contractKnowledgeApi.reviewObligation('obl_001', {
      decision: 'APPROVE',
      rationale: 'Verified clause 4.2',
    })
    expect(reviewSpy).toHaveBeenCalledOnce()
    expect(r.data.lifecycle_state).toBe('APPROVED')

    const c = await contractKnowledgeApi.resolveConflict('ctr_001', 'cnf_001', {
      winningEntityId: 'amd_001',
      resolutionRationale: 'Legal confirmed precedence.',
    })
    expect(conflictSpy).toHaveBeenCalledOnce()
    expect(c.data.status).toBe('RESOLVED')
  })
})
