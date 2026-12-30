# SCC Task 23 — WP-07A (R-01) Worker Lease Fencing Implementation

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Baseline Commit:** `c816313cfc564e717b225b90b98f9d6ef9a06bf9`  
**Database Baseline:** `0012_ingestion_orchestration` (**ZERO schema or migration changes**)  
**Date:** 2026-12-30  
**Risk Disposition Recommendation:** **`READY_FOR_CLOSURE_REVIEW`** *(Remains formally `OPEN` pending independent risk governance sign-off)*

---

## 1. Root Cause Confirmed in Code

Prior to Task 23:
1. `PostgresOrchestrationStore.transition_job()` (`backend/app/modules/integrations/orchestration/postgres_store.py`) locked the job row via `SELECT ... FOR UPDATE` and validated FSM transitions, but performed **zero validation** of `claimed_by_worker_id`, `attempt_count`, active state, or `lease_expires_at > now`.
2. `PostgresOrchestrationStore.heartbeat()` checked `claimed_by_worker_id == worker_id`, but did **not** validate `attempt_count` (allowing a stale thread from the same worker ID after restart/reclaim to extend a newer attempt's lease) or `lease_expires_at > now` (allowing heartbeats on already-expired leases).
3. `IngestionProcessingPipeline.execute_job()` and `IngestionWorkerOrchestrator.run_once()` did not pass worker ownership or attempt fencing identity to `transition_job()`.

---

## 2. Implemented Zero-Migration Fencing Architecture

Because `claim_next_job()` already atomically sets `claimed_by_worker_id = worker_id` and monotonically increments `attempt_count = row.attempt_count + 1` under `SELECT ... FOR UPDATE SKIP LOCKED`, `(worker_id, attempt_count)` provides a monotonic fencing identity with **zero schema changes**:

1. **Dedicated Exception (`StaleWorkerLeaseError`):** Added in `backend/app/modules/integrations/orchestration/schemas.py` and exported in `__init__.py`, carrying structured fields (`job_id`, `expected_worker_id`, `expected_attempt_count`, `actual_worker_id`, `actual_attempt_count`, `actual_state`, `lease_expired`) so callers distinguish stale-lease rejection from missing jobs (`KeyError`), invalid FSM transitions (`ApiException`), or DB errors.
2. **Database-Consistent Time (`_db_now`):** Queries PostgreSQL `SELECT clock_timestamp()` (converted to UTC) when no explicit test timestamp `now` is supplied, eliminating Python/PostgreSQL clock skew.
3. **Atomic Conditional Fencing (`_validate_worker_lease`):** Executed inside `SELECT ... FOR UPDATE` **before** FSM validation in both `transition_job()` and `heartbeat()` (and mirrored in `InMemoryOrchestrationStore`), verifying all four conditions atomically:
   - `row.claimed_by_worker_id == expected_worker_id`
   - `row.attempt_count == expected_attempt_count`
   - `row.state in ACTIVE_JOB_STATES` (when `require_active_lease=True`)
   - `row.lease_expires_at is not None and row.lease_expires_at > ts`
4. **Caller Enforcement & Structured Observability:**
   - `pipeline.py`: passes `expected_worker_id`, `expected_attempt_count`, `require_active_lease=True` on every worker state transition (`RETRIEVING`, `VALIDATING`, `NORMALIZING`, `PERSISTING`, `COMPLETED`/`COMPLETED_WITH_WARNINGS`).
   - `worker.py`: passes fencing parameters on `CANCELLED`, `RETRY_PENDING`, and `FAILED` transitions, logs structured warning events (`ingestion_stale_worker_lease_rejected`, `ingestion_worker_aborted_stale_lease`, `ingestion_worker_stale_lease_blocked_terminal_failure`) without sensitive credentials, and propagates `StaleWorkerLeaseError` without writing stale attempts or DLQ records.
   - `heartbeat()`: raises `StaleWorkerLeaseError` whenever `expected_attempt_count` is provided or `raise_on_stale=True`, while preserving backward-compatible `None` return for legacy callers omitting `expected_attempt_count`.

---

## 3. Disposable PostgreSQL Verification Evidence

Verified in `backend/tests/test_worker_fencing_and_atomic_dlq_23.py` (`test_01`, `test_02`, `test_04`) on an ephemeral PostgreSQL `0012` database under `scc_app` + RLS `ENABLE`+`FORCE`:
- Valid current worker heartbeat & fenced transition: **PASS**
- Wrong worker ID rejection (`StaleWorkerLeaseError`): **PASS**
- Stale `attempt_count` rejection (same worker ID): **PASS**
- Expired lease rejection on both `heartbeat()` and `transition_job()`: **PASS**
- Previous worker rejected on `heartbeat()` and `transition_job()` after `recover_abandoned_jobs()` + Worker B reclaim: **PASS**
- Current Worker B continues and completes cleanly with attempt history intact: **PASS**
- Real multi-connection PostgreSQL barrier-synchronized concurrent race (`worker-A` stale `FAILED` vs `worker-B` active `COMPLETED`): `worker-A` rejected with `StaleWorkerLeaseError`, `worker-B` committed `COMPLETED`: **PASS**
