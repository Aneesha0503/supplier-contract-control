# Phase 1 — Task 13: Contract Knowledge Model & Obligation Lifecycle — Completion Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-24  
**Status:** Completed (All Backend & Frontend Suites Verified; Zero Live Ingestion; Zero Unauthorized Migrations)

---

## 1. Architecture Audit

A strictly pre-implementation audit of migrations `0001`–`0009`, proposed unapplied migrations `0010`–`0012`, contract/versioning/amendment/obligation ORM models, Task 6–12 modules, RBAC/SoD/RLS security controls, and frontend contracts screens was completed and documented in:

- `docs/architecture/phase_1_task_13_contract_knowledge_architecture_audit.md`

---

## 2. Existing Functionality Reused

Task 13 reused and extended existing SCC foundations without duplicating business logic or breaking existing routes:

- **Strict Financial & ISO-4217 Parsing:** Reused `parse_decimal_4` and `validate_iso4217` from `backend/app/modules/contracts/schemas.py`.
- **RBAC, CurrentUser & SoD Conventions:** Reused `CurrentUser`, `ROLE_PERMISSIONS`, and permission checks (`contract:create`, `contract:amend`, `contract:review_amendment`, `contract:verify_version`, `obligation:verify_activate`, `doc_intel:approve_obligation`, `doc_intel:submit_correction`) from `backend/app/core/security.py` and `backend/app/modules/contracts/amendment_fsm.py`.
- **Task 8/8B Extraction Review Integration:** Directly integrated `PersistedObligationCandidateDTO`, `ObligationReviewStatus`, and `ContractAuthorityStatus` from `backend/app/modules/doc_intel/` to enforce `AI_REVIEW_GATE_REQUIRED`, `UNSIGNED_CONTRACT_OBLIGATION_BLOCKED`, and SoD promotion gates.
- **Preserved Routes & Schema:** Preserved `/api/v1/contracts*`, `/api/v1/contracts/{id}/versions*`, and migrations `0001`–`0009` untouched.
- **Existing Frontend Contracts Workspace:** Embedded the new Contract Knowledge Workspace directly inside `src/features/contracts/ContractsPage.tsx` as a dedicated tab rather than creating a separate customer-facing application.

---

## 3. Contract Knowledge Model

Implemented in `backend/app/modules/contracts/knowledge/schemas.py`:

- **12 Canonical Contract Types:** `SUPPLIER_CONTRACT`, `MASTER_SERVICE_AGREEMENT`, `STATEMENT_OF_WORK`, `PURCHASE_AGREEMENT`, `SERVICE_AGREEMENT`, `DELIVERY_AGREEMENT`, `QUALITY_AGREEMENT`, `AMENDMENT`, `CONTRACT_SCHEDULE`, `ANNEXURE`, `SUPPORTING_DOCUMENT`, `OTHER`.
- **Canonical Fields:** Tenant/organization ownership, supplier association, contract reference/title, contracting parties (`BUYER`, `SUPPLIER`, `GUARANTOR`, `AFFILIATE`, `SUBCONTRACTOR`), execution status, effective/expiry/renewal dates, ISO-4217 governing currency, strict `Decimal` contract value, payment/delivery terms, authority status, source system & source record ID, original document refs, and structured `EvidenceProvenance`.

---

## 4. Contract Version Management

Implemented in `schemas.py`, `repository.py`, and `service.py`:

- Supports `ORIGINAL`, `EXECUTED`, `DRAFT`, `REVISED`, `SUPERSEDED`, `AMENDMENT_LINKED`, `RENEWAL`, `TERMINATED`, `EXPIRED`, `CORRECTION`.
- Retains version ID, parent contract ID, monotonic sequence number, version number, document ref & SHA-256 checksum, execution/approval/authority statuses, effective/expiry dates, bidirectional supersession links (`supersedes_version_id` / `superseded_by_version_id`), terms snapshot, and provenance.
- **Immutability Enforcement:** Once `is_finalized=True`, attempting to overwrite `terms_snapshot`, `document_sha256`, `version_number`, or `effective_date` raises `409 CONTRACT_VERSION_IMMUTABLE`.

---

## 5. Amendment Lifecycle

Implemented in `backend/app/modules/contracts/knowledge/amendment_fsm.py` and `service.py`:

- **9 Explicit States:** `DRAFT`, `SUBMITTED`, `UNDER_REVIEW`, `APPROVED`, `REJECTED`, `EXECUTED`, `EFFECTIVE`, `SUPERSEDED`, `WITHDRAWN`.
- **Enforced Invariants:**
  1. Drafts cannot alter authoritative terms.
  2. Unsigned amendments cannot transition to `EFFECTIVE` (`409 UNSIGNED_AMENDMENT_CANNOT_BE_EFFECTIVE`).
  3. Approved-but-unsigned amendments resolve to `PENDING_EXECUTION` and remain distinct from `EXECUTED` amendments.
  4. Execution requires signed document reference + SHA-256 (`422 EXECUTED_DOCUMENT_REQUIRED`).
  5. SoD blocks submitters from approving or executing their own amendments (`403 SOD_VIOLATION`).
  6. `AI_EXTRACTED` amendments cannot skip human review (`409 AI_REVIEW_GATE_REQUIRED`).

---

## 6. Obligation Schema & Lifecycle

Implemented in `schemas.py` and `backend/app/modules/contracts/knowledge/obligation_fsm.py`:

- **16 Canonical Categories:** `DELIVERY`, `QUANTITY`, `QUALITY`, `PRICING`, `PAYMENT`, `SERVICE_LEVEL`, `WARRANTY`, `CERTIFICATION`, `COMPLIANCE`, `DOCUMENTATION`, `REPORTING`, `RENEWAL`, `TERMINATION`, `PENALTY`, `LIABILITY`, `OTHER`.
- **12-State FSM:** `DETECTED`, `EXTRACTED`, `PENDING_REVIEW`, `APPROVED`, `ACTIVE`, `SUSPENDED`, `FULFILLED`, `BREACHED`, `EXPIRED`, `SUPERSEDED`, `REJECTED`, `WITHDRAWN`.
- **Enforced Invariants:**
  - `AI_REVIEW_GATE_REQUIRED` blocks AI self-approval and blocks activation without human approval.
  - `APPROVED → ACTIVE` requires `AUTHORITATIVE` underlying contract authority and `start_date <= as_of_date <= expiry_date`.
  - `BREACHED → FULFILLED` is explicitly rejected (`409 BREACHED_OBLIGATION_CANNOT_BECOME_FULFILLED`).
  - `SUPERSEDED` requires `superseded_by_obligation_id` on the same contract/tenant.
  - Generic fact correction endpoint blocks arbitrary mutations to `lifecycle_state`, `authority_status`, `approved_by`, or `review_status` (`409 ARBITRARY_STATE_CHANGE_FORBIDDEN`).
  - Immutable `ObligationTransitionRecord` history records every transition with actor, role, reason, comments, evidence references, and timestamp.

---

## 7. Contract Authority Resolution

Implemented in `backend/app/modules/contracts/knowledge/authority_engine.py`:

- Deterministically evaluates all 8 contractual authority levels and returns explicit outcomes: `AUTHORITATIVE`, `PENDING_EXECUTION`, `PENDING_EFFECTIVE_DATE`, `PENDING_REVIEW`, `CONFLICTED`, `SUPERSEDED`, `EXPIRED`, `UNVERIFIED`.
- **Never uses upload/ingestion timestamps** (`uploaded_at` / `created_at`) to decide precedence; orders strictly by `effective_date` and sequence/amendment number + explicit supersession links.
- **Conflict Detection Without Auto-Resolution:** Same-date executed amendments modifying overlapping clauses/terms without an explicit supersession chain resolve to `CONFLICTED`, preserve the unconflicted baseline terms, and create a reviewable `ContractConflictRecord`.
- Human conflict resolution (`resolve_conflict`) records rationale, actor, and winning entity ID before subsequent authority resolutions apply the winning amendment.

---

## 8. Clause & Term Representation

Implemented in `schemas.py` and `service.py`:

- **14 Clause Categories:** `PAYMENT_TERMS`, `DELIVERY_SCHEDULE`, `LEAD_TIME`, `MIN_ORDER_QUANTITY`, `MAX_ORDER_QUANTITY`, `PRICING_ADJUSTMENT`, `QUALITY_ACCEPTANCE`, `REJECTION_THRESHOLD`, `WARRANTY`, `SERVICE_LEVEL_AGREEMENT`, `PENALTY_LIQUIDATED_DAMAGES`, `CERTIFICATION`, `RENEWAL`, `TERMINATION`.
- Preserves verbatim `original_clause_text` alongside `normalized_terms`, `source_location` provenance, `review_status`, and `authority_status`.
- Ambiguous clauses (`is_ambiguous=True`) are never auto-converted into deterministic rules (`normalized_terms` remains empty `{}` until human resolution).

---

## 9. Human Review Integration

- Integrates with Task 8/8B `PersistedObligationCandidateDTO` via `ContractKnowledgeService.promote_from_extraction_candidate()`.
- Enforces tenant match, `ObligationReviewStatus.APPROVED_CANDIDATE` / `PROMOTED_TO_OBLIGATION` gate (`AI_REVIEW_GATE_REQUIRED`), `UNSIGNED_DRAFT` rejection (`UNSIGNED_CONTRACT_OBLIGATION_BLOCKED`), and independent reviewer SoD (`SOD_VIOLATION`).
- Per-entity concurrency locks (`self.repo.entity_lock(...)`) prevent concurrent double-approval race conditions.

---

## 10. API Implementation

Mounted at `/api/v1/contract-knowledge` in `backend/app/api/v1/contract_knowledge.py` and registered in `backend/app/main.py`:

- `POST /contracts`, `GET /contracts`, `GET /contracts/{contract_id}`
- `GET /contracts/{contract_id}/versions`, `POST /contracts/{contract_id}/versions`
- `GET /contracts/{contract_id}/amendments`, `POST /contracts/{contract_id}/amendments`, `POST /contracts/{contract_id}/amendments/{amendment_id}/transition`
- `GET /contracts/{contract_id}/authoritative-terms`, `GET /contracts/{contract_id}/authority-history`
- `GET /obligations`, `POST /contracts/{contract_id}/obligations`, `GET /obligations/{obligation_id}`
- `POST /obligations/{obligation_id}/review`, `POST /obligations/{obligation_id}/correct`, `POST /obligations/{obligation_id}/transition`, `GET /obligations/{obligation_id}/history`
- `GET /contracts/{contract_id}/clauses`, `POST /contracts/{contract_id}/clauses`, `GET /clauses/{clause_id}`
- `POST /contracts/{contract_id}/conflicts/{conflict_id}/resolve`
- `GET /contracts/{contract_id}/evidence`

No credentials, internal object-storage paths, or sensitive connector secrets are exposed.

---

## 11. Frontend Implementation

- **`src/services/contractKnowledgeApi.ts`:** Typed API client bound to `/api/v1/contract-knowledge/*` via `apiRequest` (zero fallback mock fabrication).
- **`src/features/contracts/components/ContractKnowledgeWorkspace.tsx`:** Integrated into `src/features/contracts/ContractsPage.tsx` under the **Contract Knowledge & Obligations** tab, providing:
  1. Contract register with authority badges
  2. Contract detail & deterministic authority reasoning banner (distinctly calling out non-authoritative states)
  3. Version timeline with immutability indicators & supersession links
  4. Amendment history showing approval vs. execution status & effective dates
  5. Obligations register with lifecycle & authority badges
  6. Obligation detail & evidence provenance panel (source system, document ref, page/paragraph, excerpt)
  7. RBAC-gated Approve / Reject / Activate actions with `PermissionNotice`
  8. Clause & term viewer preserving verbatim clause text and ambiguity indicators
  9. Conflict & ambiguity review queue with human resolution actions
  10. Immutable audit history view

---

## 12. Database Gaps & Proposed Migration

Detailed in Section 7 of `docs/architecture/phase_1_task_13_contract_knowledge_architecture_audit.md`:

- **Proposed Migration (Unapplied):** `0013_contract_knowledge_model` adding `contract_clauses`, structured `contract_obligations_v2` (or additive columns on `obligations`), append-only `obligation_state_transitions`, append-only `contract_authority_resolutions`, and `contract_conflicts` with tenant-scoped composite FKs, `ENABLE` + `FORCE` RLS, immutability triggers, SoD CHECK constraints, least-privilege grants, rollback design, and disposable PostgreSQL verification plan.
- **Not Created / Not Applied:** Migrations `0001`–`0009` were not modified, and `0010`–`0013` were not created or applied.

---

## 13. Security & Tenant Isolation

- Every service and repository method scopes reads and writes by `str(actor.organization_id)` (`tenant_id`). Cross-tenant lookups return `404`.
- RBAC enforced per transition/action (`403 FORBIDDEN_RBAC`); SoD enforced on amendment approval/execution and obligation approval/promotion (`403 SOD_VIOLATION`).
- Append-only audit trail (`ContractKnowledgeAuditEvent` frozen Pydantic model + explicit `403 AUDIT_LOG_IMMUTABLE` guard on mutation/deletion).
- PostgreSQL RLS empirically verified on `supplier_contract_control_test` under `scc_app` confirming `ENABLE` + `FORCE` RLS on `contracts`, `contract_versions`, `contract_amendments`, and `obligations` with zero cross-tenant visibility.

---

## 14. Backend Test Results

Command:
```powershell
cd backend; .\.venv\Scripts\pytest.exe tests/test_contract_knowledge_p1t13.py tests/test_ingestion_orchestration_p1t12.py tests/test_supplier_assurance_eval_p1t11.py tests/test_evidence_correlation_p1t10.py tests/test_structured_normalization_p1t9.py tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short
```

- **Result:** **51 passed, 0 failed** (`42.27s`), including **6/6** new Task 13 tests (`test_contract_knowledge_p1t13.py`) and **45/45** Phase 1 regression tests (Tasks 3, 6, 7, 8, 8B, 9, 10, 11, 12).

---

## 15. Frontend Test & Build Results

Command:
```powershell
npm test -- --run; if ($LASTEXITCODE -eq 0) { npm run build }
```

- **Vitest:** **12 test files passed (12), 59 tests passed (59), 0 failed** (`2.66s`), including **4/4** new tests in `src/features/contracts/__tests__/contractKnowledgeUi.test.ts`.
- **Production Build (`tsc -b && vite build`):** **0 TypeScript errors, built cleanly in `16.72s`**.

---

## 16. Known Limitations

1. **In-Memory Repository Pending Migration `0013` Approval:** Because Task 13 prohibits creating or applying new database migrations without separate approval, the new Task 13 Contract Knowledge records (clauses, 12-state obligations, transition ledgers, authority history, and conflict records) are persisted in the thread-safe tenant-isolated `ContractKnowledgeRepository` rather than PostgreSQL tables. PostgreSQL durability for these entities requires separate approval and execution of proposed Migration `0013`.
2. **Mocked Fixtures Only:** All tests use controlled synthetic fixtures and mocked dependencies; production readiness cannot be claimed until Migration `0013` is applied and live enterprise connector ingestion is separately authorized and verified.

---

## 17. Confirmation of Zero Live Ingestion & Zero Unauthorized Database Changes

- **Zero live source calls:** ApexERP, ApexDMS, ApexQMS, and ApexMail were not called.
- **Zero live ingestion / scheduling:** No live ingestion jobs, scheduled syncs, external LLM calls, or processing of the 129-artifact dataset were executed.
- **Zero unauthorized database changes:** Migrations `0001`–`0009` were untouched; migrations `0010`–`0013` were neither created nor applied; the development database (`supplier_contract_control`) was not modified.
- **Zero Git commits/pushes:** No changes were committed or pushed.
