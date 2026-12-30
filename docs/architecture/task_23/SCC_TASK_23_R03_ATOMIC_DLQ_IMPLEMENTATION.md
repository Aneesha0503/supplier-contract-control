# SCC Task 23 — WP-07B (R-03) Atomic Failed-Job & DLQ Persistence Implementation

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Baseline Commit:** `c816313cfc564e717b225b90b98f9d6ef9a06bf9`  
**Database Baseline:** `0012_ingestion_orchestration` (**ZERO schema or migration changes**)  
**Date:** 2026-12-30  
**Risk Disposition Recommendation:** **`READY_FOR_CLOSURE_REVIEW`** *(Remains formally `OPEN` pending independent risk governance sign-off)*

---

## 1. Root Cause Confirmed in Code

Prior to Task 23, `IngestionWorkerOrchestrator.run_once()` (`backend/app/modules/integrations/orchestration/worker.py`) executed separate auto-committed transactions via `PostgresOrchestrationStore._maybe_commit()` for:
- **Terminal Failure (`ConnectorError`, non-retryable or retries exhausted):** (1) `transition_job(FAILED)` -> commit; (2) `save_attempt(FAILED)` -> commit; (3) `append_dead_letter(...)` -> commit.
- **Retry Scheduling (`ConnectorError`, retryable):** (1) `transition_job(RETRY_PENDING)` -> commit; (2) `save_attempt(RETRY_SCHEDULED)` -> commit.
- **Cancellation (`JobCancelledError`):** (1) `transition_job(CANCELLED)` -> commit; (2) `save_attempt(CANCELLED)` -> commit; (3) `append_audit(JOB_CANCELLED)` -> commit.

A process crash or DB error between step (1) and step (3) stranded `ingestion_jobs` in terminal `FAILED` state with zero `ingestion_dead_letters` record and an orphaned `RUNNING` attempt.

---

## 2. Atomic Transaction Boundary Verification & Implementation

1. **Verified `PostgresOrchestrationStore.atomic_batch()` (`postgres_store.py:229–252`):** Confirmed that while `self._in_atomic_batch` is `True`, `_maybe_commit()` executes `self.db.flush()` instead of `self.db.commit()`, so all enclosed `transition_job()`, `save_attempt()`, `append_dead_letter()`, and `append_audit()` calls execute inside **one shared PostgreSQL ACID transaction**, committing together on block exit or executing `self.db.rollback()` on any exception.
2. **Parity in `InMemoryOrchestrationStore.atomic_batch()` (`store.py`):** Added transactional snapshot/rollback support so in-memory unit tests enforce identical all-or-nothing rollback semantics.
3. **Atomic Worker Boundaries (`worker.py`):**
   - **Terminal `FAILED` path:** Enclosed `transition_job(FAILED, fenced)` + `save_attempt(FAILED)` + `append_dead_letter(...)` inside one `with _atomic_ctx():` block. Logged structured error (`ingestion_worker_atomic_failure_persistence_rolled_back`) if persistence fails.
   - **Retry Scheduling path:** Enclosed `transition_job(RETRY_PENDING, fenced)` + `save_attempt(RETRY_SCHEDULED)` inside one `with _atomic_ctx():` block.
   - **Cancellation path:** Enclosed `transition_job(CANCELLED, fenced)` + `save_attempt(CANCELLED)` + `append_audit(JOB_CANCELLED)` inside one `with _atomic_ctx():` block.
4. **Interaction with WP-07A (`R-01`):** Because `transition_job(..., **fence_kwargs)` executes first inside the atomic block, any stale worker raises `StaleWorkerLeaseError` immediately, aborting the transaction before `save_attempt()` or `append_dead_letter()` can execute.

---

## 3. Disposable PostgreSQL Verification Evidence

Verified in `backend/tests/test_worker_fencing_and_atomic_dlq_23.py` (`test_03`, `test_04`) on an ephemeral PostgreSQL `0012` database under `scc_app` + RLS `ENABLE`+`FORCE`:
- Successful terminal failure commits all 3 records (`FAILED` job + `FAILED` attempt + `1` DLQ row) atomically: **PASS**
- Fault injected in `save_attempt(FAILED)` rolls back `transition_job(FAILED)` (`job.state != FAILED`, `0` DLQ): **PASS**
- Fault injected in `append_dead_letter()` rolls back BOTH `transition_job(FAILED)` and `save_attempt(FAILED)` (`job.state != FAILED`, attempt remains `RUNNING`, `0` DLQ): **PASS**
- Simulated `session.commit()` failure rolls back all 3 writes atomically (`job.state != FAILED`, `0` DLQ): **PASS**
- Atomic retry scheduling (`RETRY_PENDING` + `RETRY_SCHEDULED` attempt): **PASS**
- Duplicate failure transition on already-`FAILED` job rejected with `StaleWorkerLeaseError`: **PASS**
- Successful job execution unchanged (`COMPLETED`): **PASS**
- Combined stale-worker failure after Worker B reclaim: stale Worker A raises `StaleWorkerLeaseError` with `0` DLQ rows written; Worker B subsequently fails atomically with `1` `FAILED` job + `1` `FAILED` attempt + `1` DLQ row: **PASS**
