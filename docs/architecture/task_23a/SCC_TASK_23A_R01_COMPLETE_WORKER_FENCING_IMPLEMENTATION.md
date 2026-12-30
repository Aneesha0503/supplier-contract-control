# SCC Task 23A — R-01 Complete Worker Lease Fencing Implementation

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Starting Commit:** `7e76a4857f52814db460d3e28756a888217e8e4e` (Task 23)  
**Database Baseline:** `supplier_contract_control` @ `0012_ingestion_orchestration` (**ZERO migrations or schema changes**)  
**Date:** 2026-12-30  
**Risk Disposition Recommendation:** **`READY_FOR_CLOSURE_REVIEW`** *(Remains formally `OPEN` pending independent risk governance sign-off)*

---

## 1. Remediated Task 23 Independent-Review Findings

Task 23 fenced `transition_job()`, `heartbeat()`, and atomic terminal failure/retry/cancel transitions. Task 23A closes all remaining worker-owned persistence gaps identified during independent review:

1. **F-23A-01 — Initial & Final Attempt Persistence (`worker.py`):**
   - Added atomic `_assert_fenced_job_lock()` in `PostgresOrchestrationStore.save_attempt()` (and `_assert_fenced_job()` in `InMemoryOrchestrationStore.save_attempt()`), acquiring `SELECT ... FOR UPDATE` on the parent `ingestion_jobs` row and validating `(worker_id, attempt_count, active_state, lease_expires_at > db_now)` inside the same transaction before inserting/updating `ingestion_job_attempts`.
   - Moved `fence_kwargs` construction before the initial `save_attempt(attempt, **fence_kwargs)` in `worker.py:run_once()` and placed it inside the `StaleWorkerLeaseError`-handling block so a worker losing ownership immediately after `claim_next_job()` cannot create a stale attempt record.
   - Fenced post-completion `save_attempt(..., expected_attempt_count=claimed.attempt_count)` so a stale attempt can never overwrite a superseding attempt's row.
2. **F-23A-02 — Page Retrieval Audit Writes (`pipeline.py`):**
   - Added atomic `_assert_fenced_job_lock()` to `PostgresOrchestrationStore.append_audit()` (and `InMemoryOrchestrationStore.append_audit()`).
   - Passed `**fence_kwargs` to `append_audit(PAGE_RETRIEVED, **fence_kwargs)` immediately after `connector.fetch_page()`, guaranteeing lease revalidation occurs after the external HTTP/connector call and BEFORE any `source_retrieval_audit` row is written.
3. **F-23A-03 — File Processing, Quarantine Audit & Page-Level DLQ Writes (`pipeline.py`):**
   - Added atomic `_assert_fenced_job_lock()` to `PostgresOrchestrationStore.append_dead_letter()` (and `InMemoryOrchestrationStore.append_dead_letter()`).
   - Passed `**fence_kwargs` to:
     - `append_audit(FILE_QUARANTINED, **fence_kwargs)` after `doc_intel_service.process_document()`.
     - `append_dead_letter(..., **fence_kwargs)` on file retrieval `ConnectorError`.
     - `append_dead_letter(..., **fence_kwargs)` on unsupported-entity and normalization-rejection records inside `with batch_ctx:` (defense-in-depth inside the already-locked `atomic_batch` transaction).
4. **F-23A-04 — Complete Persistence-Surface Audit:**
   - Full operation-by-operation classification documented in [SCC_TASK_23A_PERSISTENCE_SURFACE_AUDIT.md](./SCC_TASK_23A_PERSISTENCE_SURFACE_AUDIT.md).

---

## 2. Files Changed

- `backend/app/modules/integrations/orchestration/postgres_store.py`
- `backend/app/modules/integrations/orchestration/store.py`
- `backend/app/modules/integrations/orchestration/worker.py`
- `backend/app/modules/integrations/orchestration/pipeline.py`
- `backend/tests/test_worker_fencing_complete_persistence_23a.py`
