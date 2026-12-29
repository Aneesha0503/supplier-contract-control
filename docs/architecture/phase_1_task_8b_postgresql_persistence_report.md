# Phase 1, Task 8B — Apply Migration 0009 & Implement PostgreSQL Persistence Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Completed and verified against PostgreSQL 18 (`supplier_contract_control` and `supplier_contract_control_test`).

---

## 1. Pre-Migration Safety Checks & Verified Backup

Before modifying any database state:
- Verified target development database `supplier_contract_control` on `localhost:5432` (owner `scc_app`, strictly local development — not shared with production).
- Verified prior Alembic states:
  - `supplier_contract_control` (dev): `0006_supplier_foundation`
  - `supplier_contract_control_test` (test): `0008_cv_lifecycle_hardening`
  - Alembic head prior to Task 8B: `0008_cv_lifecycle_hardening` (`down_revision` for `0009_document_extraction_history`).
- Created and verified a restorable custom-format PostgreSQL backup of `supplier_contract_control`:
  - **Backup Path:** `C:\Users\Uday\.gemini\antigravity\brain\3892b3f7-dfcb-485c-8a0b-7e7355600577\scratch\supplier_contract_control_pre_0009.dump`
  - **Size:** `507,778` bytes
  - **Verification:** `pg_restore --list` succeeded with `759` TOC entries.
- Verified dev row counts before and after upgrade:
  - `organizations`: `2 -> 2`
  - `suppliers`: `4 -> 4`
  - `contracts`: `4 -> 4`
  - `documents`: `3 -> 3` (zero data loss, zero destructive operations).

---

## 2. Migration `0009_document_extraction_history` Implementation

Created:
- [0009_document_extraction_history.py](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0009_document_extraction_history.py) (`revision = "0009_document_extraction_history"`, `down_revision = "0008_cv_lifecycle_hardening"`)
- [doc_intel_persistence.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/doc_intel_persistence.py) (registered in [backend/app/models/__init__.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/__init__.py))

Implemented all five approved tenant-scoped tables:
1. `document_extraction_runs` — immutable run provenance (`document_id`, `document_version`, `document_checksum`, parser/OCR/model/prompt/schema versions, `validation_summary` JSONB, `processing_errors`, `review_status`).
2. `document_extracted_facts` — immutable original AI-extracted fields (`original_extracted_value`, `original_normalized_value`, `evidence_reference`, `confidence`, `extraction_status`) plus mutable review/effective columns (`effective_value`, `active_correction_id`, `reviewer_status`).
3. `document_obligation_candidates` — isolated AI-proposed obligations with nullable composite FK `(organization_id, promoted_obligation_id) -> obligations(organization_id, id)` and CHECK constraint `promoted_obligation_id IS NULL OR review_status = 'PROMOTED_TO_OBLIGATION'`.
4. `document_fact_corrections` — non-destructive human corrections with database-level SoD CHECK constraint `approved_by_id IS NULL OR approved_by_id <> reviewer_id`.
5. `document_review_decisions` — strictly append-only review transition history.

### Database Security Controls
- **Composite Foreign Keys:** All 5 tables enforce `(organization_id, <fk>)` composite foreign keys to `documents`, `users`, `contracts`, `contract_versions`, `obligations`, and parent extraction tables.
- **PostgreSQL RLS:** `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` + `tenant_isolation_<table_name>` policies on all 5 tables using transaction-local `app.current_org_id` / `app.rls_bypass`.
- **PostgreSQL Immutability Triggers:**
  - `trg_doc_extracted_facts_immutable_orig` (`prevent_doc_fact_original_mutation()`): blocks `DELETE` and blocks any `UPDATE` to original AI values, confidence, or `evidence_reference`.
  - `trg_doc_fact_corrections_immutable` (`prevent_doc_correction_mutation()`): blocks `DELETE`, blocks payload mutation, and freezes the row once `approval_status <> 'PENDING_APPROVAL'`.
  - `trg_doc_review_decisions_append_only` (`prevent_doc_review_decision_mutation()`): blocks all `UPDATE` and `DELETE`.
- **Least-Privilege Runtime Grants (`scc_app`):** `SELECT, INSERT, UPDATE` (no `DELETE`) on the first 4 tables; `SELECT, INSERT` only on `document_review_decisions`.

---

## 3. Migration Upgrade & Downgrade Verification

1. **Isolated Disposable Database (`scc_disposable_0009_test`):**
   - Full `alembic upgrade head` (`0001 -> 0009`): **Passed**
   - `alembic downgrade 0008_cv_lifecycle_hardening` (`0009 -> 0008`): **Passed** (cleanly dropped all 5 tables, triggers, functions, and policies)
   - Re-upgrade `alembic upgrade head` (`0008 -> 0009`): **Passed**
   - Disposable database dropped cleanly.
2. **Test Database (`supplier_contract_control_test`):**
   - `alembic upgrade head` (`0008_cv_lifecycle_hardening -> 0009_document_extraction_history`): **Passed**
3. **Development Database (`supplier_contract_control`):**
   - `alembic upgrade head` (`0006_supplier_foundation -> 0007_contract_versioning -> 0008_cv_lifecycle_hardening -> 0009_document_extraction_history`): **Passed**
   - `alembic current`: `0009_document_extraction_history (head)`

---

## 4. PostgreSQL Repository & Runtime Integration

- Created [postgres_review_repository.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/postgres_review_repository.py) implementing `PostgresExtractionReviewRepository`:
  - Uses `SELECT ... FOR UPDATE` row-level locking on mutating lookups (`get_run`, `get_fact`, `get_obligation`, `get_correction`) to serialize concurrent review requests and prevent duplicate decisions.
  - Persists sanitized audit records into the real append-only `audit_logs` table.
  - Creates real authoritative `Obligation` rows (`activation_state = 'VERIFIED_ACTIVE'`) on independent promotion of approved obligation candidates.
  - Never exposes internal object storage keys or credentials.
- Updated [extraction_review.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/extraction_review.py) to wire `PostgresExtractionReviewRepository(db)` into all 13 `/api/v1/doc-intel/review/*` endpoints with atomic `db.commit()` on mutations.
- Updated [review_workflow.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/review_workflow.py) to persist parent `document_extraction_runs` before child facts/obligations (satisfying PostgreSQL composite FK ordering) and use UUID identifiers while keeping `InMemoryExtractionReviewStore` available for isolated unit tests.

---

## 5. Verification & Test Results

### Backend Suite (PostgreSQL Persistence, RLS, Immutability, Concurrency & Regressions)
```powershell
cd backend; .\.venv\Scripts\pytest.exe tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short
```
- **Result:** **25 passed, 0 failed, 0 skipped** (`29.24s`)
  - [test_extraction_review_pg_p1t8b.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_extraction_review_pg_p1t8b.py): **6/6 passed**
    1. `test_01_postgres_persistence_and_application_restart_survival` — verified persisted runs, facts, decisions, and audits survive full SQLAlchemy engine disposal and fresh session creation.
    2. `test_02_postgres_rls_enforces_strict_tenant_isolation` — verified under non-superuser `scc_app` that Tenant B sees 0 rows across all 0009 tables and gets `404`.
    3. `test_03_database_immutability_triggers_and_sod_constraint` — verified PostgreSQL triggers block `UPDATE` on `original_extracted_value` and `DELETE` on `document_review_decisions`, and `ck_doc_fact_corr_sod_approver` blocks self-approval in SQL.
    4. `test_04_rbac_sod_and_authoritative_obligation_promotion_in_postgres` — verified `ORG_ADMIN` RBAC block, independent SoD promotion, and real `obligations` row creation.
    5. `test_05_concurrent_review_decisions_prevent_duplicates` — verified two simultaneous threads approving the same fact yield strictly `["APPROVED", "INVALID_REVIEW_TRANSITION"]` and strictly 1 `document_review_decisions` row.
    6. `test_06_fastapi_endpoints_backed_by_postgres` — verified live FastAPI endpoints (`pending`, `runs/{id}`, `facts/{id}/approve`, `runs/{id}/escalate`) against PostgreSQL with zero `storage_key` leakage.
  - Task 8 (`test_extraction_review_p1t8.py`): **5/5 passed**
  - Task 7 (`test_semantic_extraction_p1t7.py`): **5/5 passed**
  - Task 6 (`test_doc_intel_foundation_p1t6.py`): **5/5 passed**
  - Task 3 (`test_connection_management_p1t3.py`): **4/4 passed**

### Frontend Verification
```powershell
npm test -- --run
npm run build
```
- **Vitest:** **11 test files, 55 passed, 0 failed** (`4.76s`).
- **TypeScript + Vite Production Build (`tsc -b && vite build`):** **Passed with 0 errors** (`12.02s`).
- Updated [ExtractionReviewWorkspace.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/documents/components/ExtractionReviewWorkspace.tsx) status badge to reflect durable PostgreSQL persistence (`Migration 0009`).

---

## 6. Strict Boundary Confirmation

- **Migrations `0001`–`0008`:** Completely unmodified (verified via `git status --short backend/alembic/versions/`).
- **Existing Data & Tables:** Zero tables dropped/recreated, zero development data deleted, restorable backup verified before upgrade.
- **Source-System Ingestion & LLMs:** Zero connections to ApexERP, ApexDMS, ApexQMS, or ApexMail; zero source records ingested; zero external LLM calls; zero manufacturing demo dataset processing; zero assurance rules or investigations executed.
- **Git State:** No commit or push performed.
