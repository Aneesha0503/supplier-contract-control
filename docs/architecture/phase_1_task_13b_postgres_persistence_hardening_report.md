# Phase 1 — Task 13B: Contract Knowledge PostgreSQL Persistence & Enterprise Hardening — Completion Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-24  
**Status:** Completed & Verified Against Disposable PostgreSQL (`0001`–`0009` + Proposed `0013`). **Migration `0013` is staged as proposed and NOT applied to development or shared test databases.**

---

## 1. Before-and-After Architecture

| Dimension | Before Task 13B (Task 13 Baseline) | After Task 13B (Hardened Architecture) |
|---|---|---|
| **Production FastAPI Repository** | Process-local in-memory `ContractKnowledgeRepository` singleton (`dict`/`list`) | Durable `PostgresContractKnowledgeRepository(db)` wired via `Depends(get_db)` in `backend/app/api/v1/contract_knowledge.py`. In-memory repository removed from production execution (retained strictly for isolated unit tests). |
| **Contract, Version, Amendment & Audit Storage** | Duplicated in-memory copies | Reuses existing PostgreSQL `contracts`, `contract_versions` (respecting `0008` `INSERT`/`SELECT`-only grants & `trg_contract_versions_insert_integrity`), `contract_amendments`, `obligations`, and append-only `audit_logs`. |
| **Concurrency Control** | Single-process `threading.Lock` | PostgreSQL transactions (`commit`/`rollback`) with row-level `SELECT ... FOR UPDATE` across `obligations`, `contract_amendments`, and `contract_conflicts`, plus `version_stamp` increment on obligations. |
| **Task 8B ↔ Task 13 Obligation Promotion** | Split (Task 8B wrote to PostgreSQL `obligations`; Task 13 wrote to in-memory store) | Unified on PostgreSQL `obligations` + `obligation_state_transitions` with `SELECT ... FOR UPDATE` + partial unique index `uq_obligations_org_extraction_candidate` preventing duplicate promotion across both APIs. |
| **Restart Durability** | All Task 13 state lost on restart | Full durability verified across SQLAlchemy engine disposal & fresh FastAPI application startup. |

---

## 2. Existing Tables Reused

Task 13B reuses five existing PostgreSQL tables from Migrations `0001`–`0009` without duplicating contract headers, versions, or amendments:

1. `contracts` (`0001`–`0007`) — canonical contract knowledge records (extended metadata stored in `provenance_metadata` JSONB).
2. `contract_versions` (`0001`, `0007`, `0008`) — immutable contract version snapshots (`INSERT`/`SELECT` only for `scc_app`; `0008` `SECURITY DEFINER` `scc_supersede_contract_version` invoked for supersession; `trg_contract_versions_insert_integrity` preserved).
3. `contract_amendments` (`0007`) — amendment lifecycle records with row-level `SELECT ... FOR UPDATE`.
4. `obligations` (`0001`, `0007`) — authoritative obligation records, safely extended via additive columns in proposed Migration `0013` (preserving 100% of Milestone 1 and Task 8B rows without requiring a separate `contract_obligations_v2` table).
5. `audit_logs` (`0001`) — append-only audit trail protected by `trg_audit_logs_immutable`.

---

## 3. Proposed New Tables (Migration `0013`)

Only four new tables are proposed where existing schemas cannot represent the required domain entities:

1. `contract_clauses` — 14-category structured clause & term knowledge preserving verbatim `original_clause_text`, `normalized_terms_json`, `is_ambiguous`, `source_location_json`, `review_status`, and `authority_status`.
2. `obligation_state_transitions` — strictly append-only 12-state transition ledger (`previous_state`, `new_state`, `actor_id`, `actor_role`, `reason`, `comments`, `evidence_references_json`, `created_at`).
3. `contract_authority_resolutions` — strictly append-only deterministic authority evaluation history (`as_of_date`, `overall_authority_status`, `authoritative_version_id`, `applied_amendment_ids_json`, `effective_terms_json`, `assessments_json`, `reasoning_json`).
4. `contract_conflicts` — overlapping amendment & contradictory clause conflict registry (`conflict_type`, `conflicting_entity_ids_json`, `status`, `winning_entity_id`, `resolution_rationale`, `resolved_by_id`, `resolved_at`).

---

## 4. Repository & ORM Implementation Details

- **SQLAlchemy 2 ORM Models:** `backend/app/models/contract_knowledge.py` (`ContractClauseORM`, `ObligationStateTransitionORM`, `ContractAuthorityResolutionORM`, `ContractConflictORM`) on a dedicated `ContractKnowledgeBase` so `app.core.database.Base.metadata` remains cleanly aligned with applied head `0009` until Migration `0013` is approved.
- **PostgreSQL Repository:** `backend/app/modules/contracts/knowledge/postgres_repository.py` (`PostgresContractKnowledgeRepository`).
  - Sets transaction-local PostgreSQL RLS context (`set_rls_org_context(self.db, org_uuid)`) on every operation.
  - When connected to a `0009` database (prior to `0013` approval), persists `contracts`, `contract_versions`, `contract_amendments`, `obligations`, and `audit_logs` directly to PostgreSQL, returns empty lists for unmigrated child tables on read, and raises explicit `503 MIGRATION_0013_REQUIRED` on writes requiring `0013` tables (zero silent in-memory fallback).
- **FastAPI Integration:** `backend/app/api/v1/contract_knowledge.py` (`get_contract_knowledge_service(db: Session = Depends(get_db))`).

---

## 5. Proposed Migration `0013` Design (Staged — NOT Applied)

- **File:** `backend/alembic/proposed/0013_contract_knowledge_model.py`
- **Revision:** `0013_contract_knowledge_model` (`down_revision = "0009_document_extraction_history"`)
- **Decision on `obligations`:** Safely extends existing `obligations` with additive columns + backfill of existing `VERIFIED_ACTIVE` rows to `lifecycle_state='ACTIVE'`, `authority_status='AUTHORITATIVE'`, `review_status='APPROVED'`, avoiding duplicate obligation tables.
- **Controls Included:**
  - Tenant-scoped composite FKs (`(organization_id, contract_id)`, `(organization_id, contract_version_id)`, `(organization_id, obligation_id)`, `(organization_id, proposed_by_id)`, `(organization_id, superseded_by_obligation_id)`).
  - Partial unique index `uq_obligations_org_extraction_candidate` on `(organization_id, extraction_candidate_id) WHERE extraction_candidate_id IS NOT NULL`.
  - SoD CHECK constraint `ck_obligations_sod_proposer_verifier`.
  - `ENABLE` + `FORCE ROW LEVEL SECURITY` with tenant isolation policies on all 4 new tables.
  - Append-only trigger function `prevent_append_only_mutation()` attached to `obligation_state_transitions` and `contract_authority_resolutions`.
  - Least-privilege grants: revokes `DELETE` from `scc_app` on `contracts`, `contract_amendments`, `obligations`, `document_obligation_candidates`, `contract_clauses`, and `contract_conflicts`; revokes `UPDATE` and `DELETE` from `scc_app` on `audit_logs`, `obligation_state_transitions`, and `contract_authority_resolutions`.
  - Full `downgrade()` reversing every trigger, table, constraint, index, and column.

---

## 6. PostgreSQL Transaction & Locking Strategy

- `ContractKnowledgeService` acquires row-level locks (`for_update=True` → `SELECT ... FOR UPDATE`) before validating and applying:
  - Obligation reviews (`review_obligation`) & lifecycle transitions (`transition_obligation`)
  - Amendment lifecycle transitions (`transition_amendment`)
  - Conflict resolutions (`resolve_conflict`)
  - Obligation promotions (`find_obligation_by_candidate` / `create_promoted_obligation`)
- Every mutating workflow commits atomically via `self._commit_if_pg()` and rolls back cleanly via `self._rollback_if_pg()` on any validation, RBAC, SoD, or integrity error.

---

## 7. Task 8B ↔ Task 13 Unified Obligation Promotion

- Updated `PostgresExtractionReviewRepository.create_promoted_obligation()` in `backend/app/modules/doc_intel/postgres_review_repository.py` and `ContractKnowledgeService.promote_from_extraction_candidate()` in `backend/app/modules/contracts/knowledge/service.py`.
- Both pathways enforce `AI_REVIEW_GATE_REQUIRED`, `UNSIGNED_CONTRACT_OBLIGATION_BLOCKED`, human approval, and SoD, write to the exact same `public.obligations` + `public.obligation_state_transitions` rows in one transaction, and reject duplicate promotion with `409 DUPLICATE_OBLIGATION_PROMOTION` backed by `SELECT ... FOR UPDATE` and `uq_obligations_org_extraction_candidate`.

---

## 8. RLS, Grants & Immutability Verification (Disposable PostgreSQL)

Empirically verified under the unprivileged `scc_app` role in `backend/tests/test_contract_knowledge_pg_p1t13b.py`:
- **RLS `ENABLE` + `FORCE`:** Confirmed `relrowsecurity = true` and `relforcerowsecurity = true` on all 4 new tables plus existing tables; Tenant B sees 0 records of Tenant A.
- **Cross-Tenant FK Rejection:** Org B inserting a `contract_clauses` row referencing Org A's `contract_id` rejected with PostgreSQL `IntegrityError`.
- **Least-Privilege Grants & Append-Only Triggers:** Direct `DELETE` on `contracts`, `obligations`, `contract_clauses`, `contract_versions`, and direct `UPDATE`/`DELETE` on `audit_logs`, `obligation_state_transitions`, and `contract_authority_resolutions` all rejected with PostgreSQL `ProgrammingError` under `scc_app`.

---

## 9. Application Restart Recovery

Verified in `test_01_full_persistence_restart_recovery_and_fastapi_postgres`:
- Process 1 persisted a contract, immutable version, clause, 2 conflicting amendments, conflict record, authority resolution, obligation, transition history, and audit events, then completely disposed its SQLAlchemy engine (`eng1.dispose()`).
- Process 2 created a brand-new SQLAlchemy engine, session factory, and FastAPI app (`create_app()`) and retrieved every single persisted entity and history via HTTP `GET /api/v1/contract-knowledge/*`.

---

## 10. Backend & Frontend Test Results

- **Backend Pytest (Complete Phase 1 Suite — Task 13B + Task 13 + Tasks 3 & 6–12):**
  ```powershell
  cd backend; .\.venv\Scripts\pytest.exe tests/test_contract_knowledge_pg_p1t13b.py tests/test_contract_knowledge_p1t13.py tests/test_ingestion_orchestration_p1t12.py tests/test_supplier_assurance_eval_p1t11.py tests/test_evidence_correlation_p1t10.py tests/test_structured_normalization_p1t9.py tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short
  ```
  - **Result:** **55 passed, 0 failed** (`48.72s`) — including **4/4** new disposable PostgreSQL tests in `test_contract_knowledge_pg_p1t13b.py` and **51/51** regressions.
- **Frontend Vitest + Production Build (`tsc -b && vite build`):**
  - **Vitest:** **12 test files passed (12), 59 tests passed (59), 0 failed** (`3.24s`).
  - **Build:** **0 errors**, built cleanly in `9.23s`.

---

## 11. Remaining Limitations & Approval Gate

1. **Migration `0013` Awaiting Explicit Approval:** `backend/alembic/proposed/0013_contract_knowledge_model.py` has **NOT** been moved into `backend/alembic/versions/` and has **NOT** been applied to `supplier_contract_control` or `supplier_contract_control_test`. Until approved and applied, writes to `contract_clauses`, `contract_conflicts`, `obligation_state_transitions`, and `contract_authority_resolutions` on the live `0009` development database will return `503 MIGRATION_0013_REQUIRED` (while `contracts`, `contract_versions`, `contract_amendments`, `obligations`, and `audit_logs` persist directly in PostgreSQL).
2. **Zero Live Ingestion & Zero Git Changes:** No live source calls, no live ingestion, no external LLM calls, no development database modifications, and no Git commits/pushes were performed.
