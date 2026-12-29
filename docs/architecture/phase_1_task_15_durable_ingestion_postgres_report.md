# Phase 1, Task 15 — Durable Ingestion PostgreSQL Persistence & Production Repository Integration Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-24  
**Scope:** Replace process-local in-memory ingestion orchestration persistence (`InMemoryOrchestrationStore`) with durable PostgreSQL persistence (`PostgresOrchestrationStore`), implement Migration `0012_ingestion_orchestration`, integrate with production FastAPI routes and workers, and validate exclusively against ephemeral disposable PostgreSQL databases.

---

## 1. Executive Summary

Task 15 is **complete and verified** with zero regressions:

- **Migration `0012_ingestion_orchestration`** (`down_revision = "0011_scc_app_privilege_parity"`) created cleanly with single-head Alembic lineage and full `downgrade()` support (`0012 -> 0011` and re-upgrade `0011 -> 0012`).
- **5 new tenant-scoped, RLS-enforced tables** (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`) unified on `app.core.database.Base` and registered in `backend/app/core/db_privileges.py` (**64/64** classified tables with exact least-privilege parity).
- **Existing canonical tables reused**: `source_systems` and `source_sync_checkpoints` are reused directly with zero duplicate connector-registry or checkpoint tables.
- **Production FastAPI DI wired**: `/api/v1/integrations/ingestion/*` routes now resolve `PostgresOrchestrationStore(db)` via `Depends(get_db)` (removing `default_orchestration_store` from production execution) and include auditable dead-letter replay (`POST /api/v1/integrations/ingestion/errors/{dead_letter_id}/replay`).
- **Real PostgreSQL concurrency & crash recovery verified**: `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1` job claiming, active-lease blocking, heartbeat renewal, expired-lease reclamation (`ABANDONED_LEASE_EXPIRED` -> `RETRY_PENDING`), DB-enforced concurrent idempotency (`ON CONFLICT (organization_id, idempotency_key) DO NOTHING`), atomic batch rollback without checkpoint advancement, secret/token redaction, and full application restart survival.
- **Regression Results:**
  - **Backend Phase 1 Suite (13 files, ephemeral PostgreSQL DB):** **63 / 63 passed** (`0` failures, `0` errors).
  - **Frontend Vitest Suite (12 files):** **59 / 59 passed**.
  - **Frontend Production Build (`tsc -b && vite build`):** **Passed** (`0` errors).
- **Strict Boundaries Respected:**
  - Development database (`supplier_contract_control`) remains untouched at `0011_scc_app_privilege_parity`.
  - Shared test database (`supplier_contract_control_test`) remains untouched at `0009_document_extraction_history`.
  - Zero live calls to ApexERP, ApexDMS, ApexQMS, or ApexMail; zero live ingestion executed; zero modifications to migrations `0001`–`0011`.

---

## 2. Files Created & Modified

| File | Action | Purpose |
|---|---|---|
| `backend/alembic/versions/0012_ingestion_orchestration.py` | Created | Additive Migration `0012_ingestion_orchestration` (`down_revision = "0011_scc_app_privilege_parity"`): 5 tables, composite tenant FKs, partial `FOR UPDATE SKIP LOCKED` index, RLS `ENABLE`+`FORCE`, scoped append-only trigger `public.prevent_ing_append_only_mutation()`, explicit least-privilege `scc_app` grants, clean `downgrade()`. |
| `backend/app/models/ingestion_orchestration.py` | Created | SQLAlchemy 2 ORM models (`IngestionJobORM`, `IngestionJobAttemptORM`, `IngestionIdempotencyReceiptORM`, `IngestionDeadLetterORM`, `SourceRetrievalAuditORM`) unified on `app.core.database.Base`. |
| `backend/app/models/__init__.py` | Modified | Registered `ingestion_orchestration` module so `Base.metadata` includes all 5 new tables. |
| `backend/app/core/db_privileges.py` | Modified | Added all 5 Migration `0012` tables to `TABLE_PRIVILEGE_POLICY` (total **64** tables: 6 `IMMUTABLE_APPEND_ONLY`, 55 `GOVERNED_BUSINESS_ENTITY`, 3 `EPHEMERAL_OPERATIONAL`). |
| `backend/app/modules/integrations/orchestration/postgres_store.py` | Created | Production `PostgresOrchestrationStore(db: Session)` implementing full orchestration contract with transaction-local RLS, `FOR UPDATE SKIP LOCKED LIMIT 1`, lease heartbeat & crash recovery, `ON CONFLICT DO NOTHING` idempotency, `source_sync_checkpoints` reuse, `atomic_batch()` ACID context, auditable `replay_dead_letter()`, and credential/token redaction. |
| `backend/app/modules/integrations/orchestration/pipeline.py` | Modified | Wrapped per-page normalization, idempotency receipt recording, `PERSISTING` transition, and checkpoint upsert in `store.atomic_batch(tenant_id=...)` so failed batches roll back cleanly without advancing checkpoints. |
| `backend/app/modules/integrations/orchestration/worker.py` | Modified | Broadened store typing for `PostgresOrchestrationStore` and added optional `tenant_id` propagation to `recover_abandoned_jobs()` and `claim_next_job()`. |
| `backend/app/api/v1/ingestion_orchestration.py` | Modified | Replaced `InMemoryOrchestrationStore` (`default_orchestration_store`) with `PostgresOrchestrationStore(db)` via `Depends(get_db)`; added `POST /api/v1/integrations/ingestion/errors/{dead_letter_id}/replay`. |
| `backend/tests/test_ingestion_orchestration_pg_p1t15.py` | Created | 5 comprehensive disposable-PostgreSQL tests verifying Migration `0012` parity/privileges/downgrade, multi-worker `FOR UPDATE SKIP LOCKED` & crash recovery, concurrent idempotency & atomic batch rollback, dead-letter replay + secret redaction + full restart survival, and RLS/FK/append-only security enforcement. |
| `backend/tests/test_privilege_parity_p1t13g.py` | Modified | Updated expected policy table count (`59 -> 64`) and single Alembic head (`0012_ingestion_orchestration`). |
| `backend/tests/test_contract_knowledge_pg_p1t13b.py` | Modified | Updated single Alembic head assertion to `0012_ingestion_orchestration`. |

---

## 3. Schema, Privilege Policy & Security Invariants

### 3.1 Migration `0012_ingestion_orchestration` Tables

| Table | Privilege Class | `scc_app` Grants | RLS | Key Constraints & Indexes |
|---|---|---|---|---|
| `ingestion_jobs` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` | Composite FK `(organization_id, source_system_id) -> source_systems`; partial index `ix_ing_jobs_claimable` for `FOR UPDATE SKIP LOCKED` |
| `ingestion_job_attempts` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` | Composite FK `(organization_id, job_id) -> ingestion_jobs`; unique `(organization_id, job_id, attempt_number)` |
| `ingestion_idempotency_receipts` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` | Tenant-scoped unique `uq_ing_idemp_org_key (organization_id, idempotency_key)`; composite FK to `source_systems` |
| `ingestion_dead_letters` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | `ENABLE` + `FORCE` | Composite FKs to `ingestion_jobs` and `ingestion_job_attempts`; `replay_history_json` JSONB audit trail |
| `source_retrieval_audit` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | `ENABLE` + `FORCE` | Append-only trigger `trg_source_retrieval_audit_append_only` (`prevent_ing_append_only_mutation()`); zero `UPDATE`/`DELETE` grants |

### 3.2 Concurrency Bug Caught & Fixed During Verification

During `test_02_multi_worker_skip_locked_lease_recovery_and_crash_survival`, an uncommitted `FOR UPDATE SKIP LOCKED` test across two separate PostgreSQL sessions caught a subtle row-locking issue: an initial `.limit(10)` clause caused Session 1 to lock multiple queued jobs even though it only claimed one, temporarily hiding Job 3 from Session 2. Filtering exhausted connectors in the `WHERE` clause and using **`.with_for_update(skip_locked=True).limit(1)`** fixed this permanently so every worker locks strictly 1 job row at a time.

---

## 4. Verification Summary

| Verification Gate | Result |
|---|---|
| `test_ingestion_orchestration_pg_p1t15.py` (5 disposable-PG tests) | **5 / 5 passed** |
| `test_privilege_parity_p1t13g.py` (64-table fresh & historical parity) | **2 / 2 passed** |
| Full Phase 1 backend regression (13 files, ephemeral PostgreSQL DB) | **63 / 63 passed** |
| Frontend Vitest regression (`npm test -- --run`) | **59 / 59 passed** |
| Frontend TypeScript + Vite build (`npm run build`) | **Passed** |
| Development DB (`supplier_contract_control`) untouched | **Verified (`0011_scc_app_privilege_parity`)** |
| Shared Test DB (`supplier_contract_control_test`) untouched | **Verified (`0009_document_extraction_history`)** |
| Ephemeral test databases cleaned up | **Verified (`0` remaining)** |

---

## 5. Next Steps (Awaiting Approval)

1. Controlled application of Migration `0012_ingestion_orchestration` to `supplier_contract_control` (with pre-migration backup & post-migration verification), once approved.
2. Proceed to **Task 16 (Migration `0013` — Cross-Source Correlation Persistence)** and **Task 17 (Migration `0014` — Supplier Assurance Evaluation Persistence)** per the approved Task 14 roadmap.
