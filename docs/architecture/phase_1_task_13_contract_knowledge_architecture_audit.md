# Phase 1 — Task 13: Contract Knowledge Model & Obligation Lifecycle — Architecture Audit

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Audit Scope:** Strictly pre-implementation repository, schema, security, and UI audit  
**Current Applied Migration Head:** `0009_document_extraction_history`  
**Proposed Unapplied Migrations:** `0010` (Task 10 Correlation), `0011` (Task 11 Assurance Evaluation), `0012` (Task 12 Ingestion Orchestration), `0013` (Proposed below — **NOT created or applied**)

---

## 1. Existing Capabilities

Inspection of the current repository confirms a substantial contract, extraction, normalization, correlation, assurance, and governance foundation that Task 13 **must reuse rather than duplicate**:

| Layer | Existing Implementation | Verified Capabilities |
|---|---|---|
| **Core Contract & Versioning ORM** | `backend/app/models/entities.py` (`Contract`, `ContractVersion`, `ContractAmendment`, `Obligation`, `Document`, `AuditLog`) | Multi-tenant composite FKs (`organization_id, id`), PostgreSQL RLS (`ENABLE` + `FORCE`), `contract_versions` immutability trigger (`prevent_contract_version_mutation`), `0008` `SECURITY DEFINER` lifecycle procedures owned by `scc_lifecycle_owner`. |
| **Amendment FSM & Versioning Service** | `backend/app/modules/contracts/amendment_fsm.py`, `versioning_service.py`, `schemas.py` | 10-state PostgreSQL-backed amendment FSM (`DRAFT`, `RECEIVED`, `UNDER_REVIEW`, `APPROVED`, `EXECUTED`, `SCHEDULED`, `EFFECTIVE`, `SUPERSEDED`, `REJECTED`, `WITHDRAWN`), RBAC (`contract:amend`, `contract:review_amendment`, `contract:verify_version`), SoD (`submitted_by_id != actor.id`), `AI_REVIEW_GATE_REQUIRED` guard, strict `Decimal` parsing. |
| **Existing Contract APIs** | `backend/app/api/v1/contracts.py`, `backend/app/api/v1/contract_versioning.py` | `/api/v1/contracts`, `/api/v1/contracts/{id}`, `/api/v1/contracts/{id}/versions*`, `/api/v1/contracts/{id}/amendments*`, `/api/v1/contracts/{id}/obligations/{oid}/verify`. |
| **Document Intelligence & Extraction Review** | `backend/app/modules/doc_intel/` (`storage.py`, `parsers.py`, `classification.py`, `extraction_engine.py`, `review_workflow.py`, `postgres_review_repository.py`) & `backend/app/models/doc_intel_persistence.py` | Migration `0009` tables (`document_extraction_runs`, `document_extracted_facts`, `document_obligation_candidates`, `document_fact_corrections`, `document_review_decisions`). Enforces `OBLIGATION_APPROVAL_GATE_BLOCKED`, `UNSIGNED_CONTRACT_OBLIGATION_BLOCKED`, traceable clause evidence requirement, and SoD promotion. |
| **Structured Normalization** | `backend/app/modules/normalization/` (`dms.py`, `erp.py`, `qms.py`, `mail.py`, `registry.py`) | 23 canonical entity families including `CONTRACT`, `CONTRACT_VERSION`, `CONTRACT_AMENDMENT`, preserving source provenance and original raw fields. |
| **Cross-Source Evidence Correlation** | `backend/app/modules/correlation/` & `backend/app/api/v1/correlation.py` | 26 relationship families distinguishing `VERIFIED`, `PROPOSED`, `AMBIGUOUS`, and `REJECTED` links with evidence provenance. |
| **Supplier Assurance Evaluation** | `backend/app/modules/assurance/evaluation/` (`rules/contractual.py`) | Read-only `AuthoritativeContractContext` consuming effective signed versions/amendments for deterministic goods/services rule packs. |
| **Durable Ingestion Orchestration** | `backend/app/modules/integrations/orchestration/` & `connectors/` | Connector framework (`ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail` mocked transports), durable checkpoints, idempotency, quarantine, and `FOR UPDATE SKIP LOCKED` worker claim (live ingestion disabled). |
| **Security & Governance** | `backend/app/core/security.py`, `database.py`, `audit.py` | 6 RBAC roles (`VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `ORG_ADMIN`, `PLATFORM_ADMIN`), transaction-local `SET LOCAL app.current_org_id`, append-only `audit_logs` table. |
| **Frontend Contracts UI** | `src/features/contracts/ContractsPage.tsx`, `ContractDetailPage.tsx` | Integration-first Contract Intelligence tabs (`registry`, `discovered`, `exceptions`, `master-mappings`, `versions`, `intake`), contract detail view, obligation verification dialog. |

---

## 2. Existing Database Entities & Relationships

Applied migrations `0001` through `0009` provide:
- **`contracts`**: `organization_id`, `supplier_id`, `legal_entity_id`, `parent_contract_id`, `source_system_id`, `current_version_id`, `contract_number`, `title`, `contract_type`, `status`, `currency`, `total_contract_value`, `effective_date`, `expiration_date`, `payment_terms`, `price_schedule` (JSONB), `sla_terms` (JSONB).
- **`contract_versions`**: Immutable snapshots (`sequence_number`, `version_number`, `amendment_code`, `version_kind`, `version_status`, `is_current`, `supersedes_version_id`, `originating_amendment_id`, `executed_document_id`, `executed_document_sha256`, `effective_from`, `effective_to`, `commercial_delta`, `obligations_snapshot`, `modified_clauses`). Protected by `trg_contract_versions_immutable` and `0008` `SECURITY DEFINER` lifecycle functions.
- **`contract_amendments`**: Workflow records (`target_base_version_id`, `resulting_version_id`, `amendment_code`, `proposed_version_number`, `amendment_kind`, `amendment_state`, `effective_from`, `effective_to`, `commercial_delta`, `modified_clauses`, `proposed_terms_delta`, `origin_type`, `source_document_id`, `executed_document_id`, `submitted_by_id`, `reviewed_by_id`, `approved_by_id`, `executed_by_id`, `decision_reason`).
- **`obligations`**: Basic Milestone 1 table (`contract_id`, `contract_version_id`, `clause_ref`, `title`, `category`, `threshold`, `actual_performance`, `verification_frequency`, `financial_penalty_rule`, `activation_state` (`DRAFT_AI_EXTRACTED` | `VERIFIED_ACTIVE`), `compliance_status`, `estimated_exposure`, `verified_by_id`, `verified_at`).
- **`document_obligation_candidates`** (Migration `0009`): AI-extracted candidates linked to `document_extraction_runs` with `review_status` (`PENDING_REVIEW`, `APPROVED_CANDIDATE`, `PROMOTED_TO_OBLIGATION`, `REJECTED`, `ESCALATED`), `agreement_execution_status`, and `promoted_obligation_id`.

Previously proposed (unapplied) migrations:
- `0010`: Cross-Source Correlation persistence (`correlation_runs`, `correlation_candidates`, `correlation_decisions`, `correlation_evidence_links`).
- `0011`: Supplier Assurance Evaluation persistence (`assurance_evaluation_runs`, `assurance_findings`, `assurance_evidence_refs`).
- `0012`: Ingestion Orchestration persistence (`ingestion_jobs`, `ingestion_checkpoints`, `ingestion_idempotency_keys`, `ingestion_dead_letters`).

---

## 3. Missing Capabilities (Task 13 Scope)

1. **Unified Canonical Contract Knowledge Model**: Existing `contracts` table covers basic header fields, but lacks structured representation across all 12 contractual instrument types (MSA, SOW, Purchase/Service/Delivery/Quality Agreements, Schedules/Annexures, Supporting Contractual Documents), contracting parties metadata, explicit delivery terms, and unified source/evidence provenance.
2. **Deterministic Contractual Authority & Precedence Engine**: `resolve_effective_version_for_date()` in `versioning_service.py` resolves a single PostgreSQL `ContractVersion` row by date, but there is no deterministic authority-resolution engine that evaluates the full 8-level contractual hierarchy (Executed Base Contract, Executed & Effective Amendments, Executed Not-Yet-Effective Amendments, Approved-But-Unsigned Amendments, Unsigned Drafts, Unverified Supplier Claims, AI-Extracted Candidates, Human-Reviewed Authoritative Obligations), detects overlapping/conflicting amendments or clauses, prevents upload-timestamp precedence, and returns the 8 explicit explainable authority outcomes (`AUTHORITATIVE`, `PENDING_EXECUTION`, `PENDING_EFFECTIVE_DATE`, `PENDING_REVIEW`, `CONFLICTED`, `SUPERSEDED`, `EXPIRED`, `UNVERIFIED`).
3. **16-Category Structured Obligation Knowledge Model**: Existing `obligations` table uses a free-text `threshold` string and 2-state `activation_state`. It lacks the 16 canonical categories, typed structured fields (responsible party, beneficiary, trigger condition, expected action, expected quantity/value as `Decimal`, currency, UoM, frequency, start/due/expiry dates, tolerance/threshold, severity, mandatory flag), authority status, review status, and page/paragraph/table/cell provenance.
4. **12-State Obligation Lifecycle FSM & Supersession Graph**: No explicit transition engine enforcing `DETECTED → EXTRACTED → PENDING_REVIEW → APPROVED → ACTIVE → SUSPENDED/FULFILLED/BREACHED/EXPIRED/SUPERSEDED/REJECTED/WITHDRAWN`, blocking arbitrary state mutation, blocking `BREACHED → FULFILLED` silent conversion, enforcing authority + effective-date gating before `ACTIVE`, and preserving replacement links on supersession.
5. **Structured Clause & Term Knowledge**: No dedicated typed clause/term model covering the 14 commercial/operational clause categories while preserving verbatim original contractual text alongside normalized structured values and ambiguity flags.
6. **Contractual Conflict & Ambiguity Review Queue**: No explicit conflict entity, detection logic (e.g., overlapping effective-date amendments modifying the same clause/term, or contradictory clause values), or human conflict-resolution audit workflow.
7. **Frontend Contract Knowledge Workspace**: `ContractsPage.tsx` currently shows integration-first registry/mappings/quarantine tabs, but has no unified Contract Knowledge Workspace displaying version timelines, amendment authority states, 16-category obligation register, obligation evidence & provenance panel, human review actions, clause viewer, or conflict resolution queue.

---

## 4. Contractual Authority Requirements

The deterministic Authority & Precedence Engine must enforce:
1. **Execution Gate**: Drafts (`DRAFT`) and unsigned amendments (`SUBMITTED`, `UNDER_REVIEW`, `APPROVED` without execution evidence) **never** produce `AUTHORITATIVE` terms. Approved-but-unsigned records resolve to `PENDING_EXECUTION`.
2. **Effective-Date Gate**: Executed amendments with `effective_from > as_of_date` resolve to `PENDING_EFFECTIVE_DATE` and do not override current authoritative terms until their effective date arrives.
3. **Expiry & Supersession Gate**: Versions/amendments past `expiry_date` resolve to `EXPIRED`; superseded records resolve to `SUPERSEDED` while remaining recoverable for historical `as_of_date` queries.
4. **No Upload-Timestamp Precedence**: Document upload or ingestion timestamp is **never** used to decide contractual precedence. Precedence is strictly determined by execution status, explicit supersession chain, contract hierarchy (Base < Executed Effective Amendment by effective date & sequence), and human review approval.
5. **No Silent Conflict Resolution**: If two executed effective amendments modify the same clause/term on the same effective date without an explicit supersession link, the engine returns `CONFLICTED` and creates/flags a reviewable conflict record rather than guessing a winner.
6. **AI Review Gate**: AI-extracted obligations or clauses cannot resolve to `AUTHORITATIVE` until human-approved (`PENDING_REVIEW` / `AI_REVIEW_GATE_REQUIRED`).

---

## 5. Obligation Lifecycle Requirements

- **12 Explicit States**: `DETECTED`, `EXTRACTED`, `PENDING_REVIEW`, `APPROVED`, `ACTIVE`, `SUSPENDED`, `FULFILLED`, `BREACHED`, `EXPIRED`, `SUPERSEDED`, `REJECTED`, `WITHDRAWN`.
- **Activation Gate**: Transitioning `APPROVED → ACTIVE` requires: (a) human approval already recorded with SoD (`approver != proposer/extractor`), (b) underlying contract/version/amendment authority status is `AUTHORITATIVE`, and (c) `effective_date <= as_of_date` (and not expired).
- **Non-Erasure & History**: `FULFILLED` retains full transition history; `BREACHED` cannot transition directly to `FULFILLED` (must preserve breach history; only supersession/remediation via explicit documented workflow is allowed); `SUPERSEDED` requires a `superseded_by_obligation_id` link to the replacement obligation.
- **No Generic Update Bypass**: Generic PATCH/PUT updates to `lifecycle_state` are prohibited; all state changes flow exclusively through validated FSM transition endpoints with actor, role, reason, evidence references, timestamp, and append-only audit logging.

---

## 6. Proposed Architecture & Data Flow

```text
[Existing Task 6–9 Sources: Doc Intel / Extraction Review / Normalization / Correlation]
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│        backend/app/modules/contracts/knowledge/ (Task 13 Package)          │
│                                                                             │
│  schemas.py          ─ Canonical Contract, Version, Amendment, Obligation, │
│                        Clause, Conflict, Authority & Transition DTOs        │
│  amendment_fsm.py    ─ Adapter + 9/10-state Amendment Lifecycle & Guards   │
│  obligation_fsm.py   ─ 12-state Obligation FSM, Guards & Supersession      │
│  authority_engine.py ─ Deterministic 8-outcome Authority & Precedence      │
│  clauses.py          ─ 14-category Structured Clause & Term Knowledge      │
│  repository.py       ─ Tenant-isolated store + concurrency lock            │
│  service.py          ─ Orchestration, RBAC, SoD, ExtractionReview bridge,  │
│                        Conflict resolution, Append-only Audit Trail        │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  backend/app/api/v1/contract_knowledge.py (/api/v1/contract-knowledge/...)  │
│  + Preserved /api/v1/contracts* & /api/v1/contracts/{id}/versions*          │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  src/services/contractKnowledgeApi.ts                                       │
│  src/features/contracts/components/ContractKnowledgeWorkspace.tsx           │
│  (Embedded as "Knowledge & Obligations" tab in existing ContractsPage.tsx)  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 7. Schema Gaps & Proposed Migration `0013_contract_knowledge_model` (DO NOT CREATE/APPLY)

### Exact Schema Gaps in Migrations `0001`–`0009`
1. `obligations` lacks: `supplier_id`, `amendment_id`, `responsible_party`, `beneficiary`, `trigger_condition`, `expected_action`, `expected_quantity`, `expected_value`, `currency`, `uom`, `start_date`, `due_date`, `expiry_date`, `tolerance`, `severity`, `is_mandatory`, `lifecycle_state` (12-state CHECK), `authority_status` (8-state CHECK), `review_status`, `source_document_id`, `provenance_json`, `extraction_run_id`, `superseded_by_obligation_id`, `proposed_by_id`.
2. Missing `obligation_state_transitions` (append-only transition ledger with `from_state`, `to_state`, `actor_id`, `reason`, `evidence_refs`, `created_at`).
3. Missing `contract_clauses` (structured clause & term knowledge table with `clause_category`, `original_text`, `normalized_terms_json`, `is_ambiguous`, `source_location_json`, `review_status`, `authority_status`).
4. Missing `contract_authority_resolutions` (append-only authority evaluation snapshots for audit reproducibility).
5. Missing `contract_conflicts` (explicit amendment/clause conflict registry with `conflict_type`, `status`, `conflicting_entity_ids`, `resolution_decision`, `resolved_by_id`, `resolved_at`, SoD guard).

### Proposed Future Migration `0013_contract_knowledge_model` (Design Only — Unapplied)
- **Revision:** `0013_contract_knowledge_model` (down_revision: `0012_ingestion_orchestration`, or `0009_document_extraction_history` if sequenced independently upon approval).
- **Tables:**
  1. `contract_clauses` (composite PK/unique `(organization_id, id)`, composite FKs to `contracts` and `contract_versions`, CHECK constraints on `clause_category`, `review_status`, `authority_status`).
  2. `contract_obligations_v2` (or additive columns on `obligations` preserving Milestone 1 rows) with composite FKs to `contracts`, `contract_versions`, `contract_amendments`, `suppliers`, `documents`, `document_extraction_runs`, self-FK `superseded_by_obligation_id`, CHECK constraints for 12 lifecycle states, 16 categories, 8 authority outcomes, and SoD CHECK `approved_by_id IS NULL OR proposed_by_id IS NULL OR approved_by_id <> proposed_by_id`.
  3. `obligation_state_transitions` (append-only; `BEFORE UPDATE OR DELETE` immutability trigger).
  4. `contract_authority_resolutions` (append-only; `BEFORE UPDATE OR DELETE` immutability trigger).
  5. `contract_conflicts` (composite FK to `contracts`, SoD CHECK `resolved_by_id IS NULL OR detected_by_id IS NULL OR resolved_by_id <> detected_by_id`).
- **RLS:** `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on all new tables with `organization_id = current_setting('app.current_org_id', true)::uuid`.
- **Indexes:** Tenant-prefixed B-tree indexes on `(organization_id, contract_id, authority_status)`, `(organization_id, contract_id, lifecycle_state)`, `(organization_id, contract_version_id, clause_category)`, and partial index on open conflicts `WHERE status = 'OPEN'`.
- **Least-Privilege Grants:** `SELECT, INSERT` on append-only tables (`obligation_state_transitions`, `contract_authority_resolutions`) for `scc_app`; `SELECT, INSERT, UPDATE` (no `DELETE`) on `contract_clauses` and `contract_conflicts`.
- **Rollback Design:** Drop triggers, RLS policies, indexes, and new tables in reverse FK dependency order inside `downgrade()`.
- **Disposable PostgreSQL Verification Plan:** Spin up isolated test DB, apply `0001`–`0013`, verify RLS cross-tenant isolation under `scc_app`, verify immutability triggers block `UPDATE`/`DELETE` on transition/authority logs, verify SoD CHECK constraints reject self-approval, and verify clean `downgrade()` + re-`upgrade()`.

**Status:** Migration `0013` is **NOT created and NOT applied** in Task 13. Task 13 implements the full domain engine, APIs, and UI using a clean tenant-isolated repository architecture with PostgreSQL RLS verification against existing `0001`–`0009` tables (`contracts`, `obligations`).
