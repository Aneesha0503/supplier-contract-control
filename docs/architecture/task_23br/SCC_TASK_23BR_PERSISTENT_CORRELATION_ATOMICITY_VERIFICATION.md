# SCC Task 23B-R — Persistent Correlation Same-Session Atomicity Verification

**Date:** 2026-12-30  
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)  
**Starting Commit:** `d916b303050642d3449522367433df058e160896` (Task 23B)  
**Target Condition Closed:** Independent-review condition against Task 23B commit `d916b303050642d3449522367433df058e160896` requiring proof with the **real `PostgresCorrelationRepository`** (not a recording mock) that persistent correlation writes participate in the same PostgreSQL transaction as worker lease fencing (`assert_active_lease()`) and final job completion (`transition_job(COMPLETED)`).  
**Development Database (`supplier_contract_control`):** Strictly untouched at **`0012_ingestion_orchestration`** (`65` public tables; Migration `0013` NOT applied).

---

## 1. WP-23B-R-01 — Repository Transaction Configuration Audit

Direct inspection of `backend/app/modules/correlation/postgres_repository.py` and `backend/app/modules/integrations/orchestration/postgres_store.py` confirms:

| Verification Point | File & Symbol | Verified Behavior |
|---|---|---|
| **1. `auto_commit=False` flushes rather than commits** | `backend/app/modules/correlation/postgres_repository.py` (`PostgresCorrelationRepository.__init__`, `_maybe_commit`) | When initialized with `PostgresCorrelationRepository(db, auto_commit=False)`, `self._auto_commit` is `False` and `_maybe_commit()` calls `self.db.flush()` — it **never** calls `self.db.commit()`. |
| **2. Single transaction boundary owned by `atomic_batch()`** | `backend/app/modules/integrations/orchestration/postgres_store.py` (`PostgresOrchestrationStore.atomic_batch`) & `pipeline.py` (`execute_job`, lines 342–373) | `store.atomic_batch(tenant_id=tenant_id)` sets `self._in_atomic_batch = True`, runs `assert_active_lease()` (`SELECT ... FOR UPDATE` + DB `clock_timestamp()`), executes `correlation_engine.correlate()` (which flushes into `cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`), executes fenced `transition_job(COMPLETED)`, and performs a single `self.db.commit()` on clean exit — or `self.db.rollback()` on any exception. |
| **3. Shared SQLAlchemy `Session` & RLS context parity** | `PostgresCorrelationRepository._bind_rls()` & `PostgresOrchestrationStore._bind_rls()` | Both invoke `set_rls_org_context(self.db, org_uuid)` on the shared `Session`, keeping `app.current_organization_id` consistent across ingestion and correlation tables under PostgreSQL RLS `ENABLE` + `FORCE`. |
| **4. No silent separate session for ordinary correlation persistence** | `PostgresCorrelationRepository.upsert_correlation()`, `save()`, `get()`, `list_all()`, `list_audits()` | All ordinary correlation read/write paths execute exclusively on `self.db`. The only independent session path is `append_denied_audit_independent()`, which is intentionally scoped to human RBAC/SoD denial auditing and is never invoked by automated worker correlation writes. |

---

## 2. Explicit Configuration Classification

To prevent accidental misconfiguration when Task 18C (`PO-02`) wires persistent correlation into production worker DI, SCC explicitly distinguishes three runtime configurations:

| Configuration | Session & Commit Semantics | Same-Session Atomicity? | Status |
|---|---|---:|---|
| **A. Current Production Worker Runtime (`0012`)** | `IngestionProcessingPipeline` defaults to `CrossSourceCorrelationEngine(InMemoryCorrelationRepository())` when no persistent engine is injected. | N/A (in-memory correlation; fenced `assert_active_lease()` + `transition_job(COMPLETED)` still execute inside `atomic_batch()`). | **Verified current runtime** (Dev DB at `0012_ingestion_orchestration`) |
| **B. Supported Persistent Same-Session Configuration** | `PostgresOrchestrationStore(db, tenant_id=...)` and `PostgresCorrelationRepository(db, auto_commit=False)` share the **exact same SQLAlchemy `Session` `db`**, wrapped by `store.atomic_batch()`. | **YES — Verified on real PostgreSQL** (`test_persistent_correlation_atomicity_23br.py`, 5/5 PASSED). | **Verified supported persistent configuration** (ready for Task 18C after `PO-02`) |
| **C. Separate-Session or `auto_commit=True` Configuration** | `PostgresCorrelationRepository(db, auto_commit=True)` (default) OR `PostgresCorrelationRepository(other_session, ...)` bound to a different SQLAlchemy session than `PostgresOrchestrationStore`. | **NO — UNSAFE / UNSUPPORTED.** Correlation rows would commit independently before `transition_job(COMPLETED)` finishes, breaking rollback atomicity if final transition fails. | **Explicitly UNSUPPORTED for worker pipeline injection** |

---

## 3. Disposable PostgreSQL Schema Transparency Note

- `PostgresCorrelationRepository` physically writes to the three Migration `0013` tables (`cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`).
- Real PostgreSQL verification of `PostgresCorrelationRepository` therefore **cannot** execute against a schema lacking those tables.
- Accordingly, `backend/tests/test_persistent_correlation_atomicity_23br.py` provisions an **ephemeral disposable** PostgreSQL database (`scc_t23br_0013_<hex>`) starting from `0012_ingestion_orchestration`, upgrades only that ephemeral database to `0013_correlation_persistence`, runs all 5 tests under least-privilege `scc_app` + RLS `ENABLE` + `FORCE`, and unconditionally drops the ephemeral database in `finally:`.
- The persistent development database `supplier_contract_control` was verified read-only before and after all tests and remains **strictly unmodified at `0012_ingestion_orchestration`** (`65` public tables, `0` `cross_source_correlation*` tables).

---

## 4. Real PostgreSQL Atomicity Verification Matrix (`test_persistent_correlation_atomicity_23br.py`)

All 5 tests executed against real PostgreSQL under `scc_app` with real `PostgresCorrelationRepository(db, auto_commit=False)`, `CrossSourceCorrelationEngine`, `PostgresOrchestrationStore`, `IngestionProcessingPipeline`, and `IngestionWorkerOrchestrator`:

| Test | Scenario Proven | Result |
|---|---|---|
| `test_01_shared_session_correlation_and_completion_commit_atomically` | Shared session (`corr_repo.db is store.db`, `auto_commit=False`) ingests a real synthetic `PURCHASE_ORDER` + `INVOICE` pair; separate fresh session confirms `ingestion_jobs.state == COMPLETED`, `correlations_created >= 1`, and committed rows in all 3 tables (`cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`). | **PASSED** |
| `test_02_failed_final_fenced_transition_rolls_back_all_correlation_writes` | Injects `RuntimeError` inside `transition_job(COMPLETED)` **after** confirming real correlation rows were flushed into all 3 tables inside the open transaction (`flushed_in_tx >= 1` for main/history/audit). Separate fresh session confirms `0` committed rows across all 3 correlation tables and job NOT `COMPLETED`. | **PASSED** |
| `test_03_stale_worker_cannot_commit_correlation_writes_while_active_worker_succeeds` | Worker A loses lease right before `final_batch_ctx` (Worker B reclaims attempt 2 in a separate PG session). Worker A raises `StaleWorkerLeaseError` with `(0, 0, 0)` rows in all 3 correlation tables; Worker B retains ownership (`attempt_count == 2`) and completes with committed correlations. | **PASSED** |
| `test_04_cross_tenant_rls_isolation_across_orchestration_and_correlation` | Tenant A commits job + correlations; Tenant B sees `0` jobs and `0` rows (including unfiltered `SELECT COUNT(*)`) across all 3 correlation tables under PostgreSQL RLS `ENABLE` + `FORCE`. | **PASSED** |
| `test_05_idempotency_and_correlation_audit_integrity_across_replays` | Replaying exact source records skips via ingestion idempotency (`records_duplicate == 2`, `correlations_created == 0`); replaying with new source_record_id suffix hits `PostgresCorrelationRepository.upsert_correlation()` idempotency with **zero duplicate correlation rows** and intact `CORRELATION_CREATED` audit trail. | **PASSED** |
