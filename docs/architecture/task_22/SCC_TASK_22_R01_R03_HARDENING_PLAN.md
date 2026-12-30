# SCC Task 22 — R-01 & R-03 Backend Hardening Plan

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Target Module:** `backend/app/modules/ingestion_orchestration/` (`postgres_store.py`, `worker.py`, `pipeline.py`, `store.py`)  
**Target Database Baseline:** `0012_ingestion_orchestration` (**ZERO schema migrations required**)  
**Current Risk Status:** `R-01` (**OPEN**) | `R-03` (**OPEN**) *(Not closed by this plan; requires completed implementation, passing PG tests, and review)*  
**Date:** 2026-12-30

---

## 1. R-01 — Worker Lease Fencing Token Hardening (`WP-07A`)

### A. Verified Current Vulnerability (From Source Inspection)
- **`PostgresOrchestrationStore.claim_next_job()` (`postgres_store.py:482–489`):** Atomically sets `claimed_by_worker_id = worker_id`, `lease_expires_at = ts + lease_seconds`, and increments `attempt_count = row.attempt_count + 1` under `FOR UPDATE SKIP LOCKED`.
- **`PostgresOrchestrationStore.transition_job()` (`postgres_store.py:372–418`):** Locks the job row by `(organization_id, id)` and validates FSM transitions, **but performs ZERO verification of `claimed_by_worker_id`, `attempt_count` (fencing token), or `lease_expires_at > now`**.
- **`PostgresOrchestrationStore.heartbeat()` (`postgres_store.py:495–523`):** Filters by `claimed_by_worker_id == worker_id`, **but does NOT verify `attempt_count` or `lease_expires_at > now`**.
- **Unsafe Split-Brain Scenario:** Worker A claims Job J (`attempt_count=1`), stalls past `lease_expires_at`, `recover_abandoned_jobs()` reclaims Job J, Worker B claims Job J (`attempt_count=2`). Stale Worker A resumes and calls `transition_job(..., target_state=COMPLETED)` or `FAILED` — **silently overwriting Worker B's active job state, counters, and cursor**.

### B. Minimum Safe No-Migration Hardening Design
Because `ingestion_jobs.attempt_count` is already persisted on `0012` and monotonically incremented on every claim under `FOR UPDATE SKIP LOCKED`, `(worker_id, attempt_count)` serves as a **zero-migration monotonic fencing token**:
1. Introduce a dedicated exception `StaleWorkerLeaseError(RuntimeError)` in `backend/app/modules/integrations/orchestration/schemas.py` (or `store.py`).
2. Add optional fencing parameters (`expected_worker_id: Optional[str] = None`, `expected_attempt_number: Optional[int] = None`, `require_active_lease: bool = False`, `now: Optional[datetime] = None`) to `transition_job()`, `heartbeat()`, and `save_checkpoint()` in both `PostgresOrchestrationStore` and `InMemoryOrchestrationStore`.
3. When fencing parameters are supplied (mandatory for all worker/pipeline calls; omitted only for administrative API cancellation/retry):
   - Verify under `SELECT ... FOR UPDATE`:
     - `row.claimed_by_worker_id == expected_worker_id`
     - `row.attempt_count == expected_attempt_number`
     - `row.lease_expires_at is not None and row.lease_expires_at > ts` (when `require_active_lease=True`)
   - If any check fails, **roll back** and raise `StaleWorkerLeaseError` without mutating job state, counters, or checkpoints.
4. Update `IngestionWorkerOrchestrator.run_once()` (`worker.py`) and `IngestionProcessingPipeline.execute_job()` (`pipeline.py`) to pass `expected_worker_id=self.worker_id, expected_attempt_number=claimed.attempt_count` on every state transition, heartbeat, and checkpoint update, and catch `StaleWorkerLeaseError` cleanly (aborting execution without overwriting the superseding worker's state).

### C. Required Invariants, Tests & Acceptance Criteria (`R-01`)
- **Invariants:**
  1. An expired or superseded worker can NEVER transition job state (`RETRIEVING`, `COMPLETED`, `RETRY_PENDING`, `FAILED`, `CANCELLED`).
  2. An expired or superseded worker can NEVER extend a lease via `heartbeat()` or advance `source_sync_checkpoints`.
  3. The superseding worker (`attempt_count = N + 1`) completes cleanly and commits the sole authoritative cursor and job outcome.
- **Mandatory Disposable PostgreSQL Tests:**
  1. *Stale Worker Transition Rejection:* Worker A (`attempt=1`) stalls past expiry -> `recover_abandoned_jobs()` -> Worker B claims (`attempt=2`) -> Worker A attempts `transition_job(COMPLETED)` and `transition_job(FAILED)` -> both raise `StaleWorkerLeaseError`, Job remains `RUNNING` under Worker B (`attempt=2`).
  2. *Same-Worker-ID Restart Collision:* Worker A (`attempt=1`) expires -> Worker A restarts and re-claims (`attempt=2`) -> stale thread with `attempt=1` attempts `heartbeat()` / `transition_job()` -> rejected by `attempt_count` mismatch.
  3. *Concurrent Multi-Connection Race:* Two real PostgreSQL connections race stale transition vs active worker completion -> zero state corruption, Worker B succeeds cleanly.

---

## 2. R-03 — Atomic Failed-Job / DLQ Commit Boundary (`WP-07B`)

### A. Verified Current Vulnerability (From Source Inspection)
- **`IngestionWorkerOrchestrator.run_once()` (`worker.py:180–213`):** On non-retryable or retry-exhausted `ConnectorError`, executes **three independent auto-committed transactions**:
  1. `self.store.transition_job(..., target_state=IngestionJobState.FAILED)` (commits immediately)
  2. `self.store.save_attempt(..., outcome="FAILED")` (separate commit)
  3. `self.store.append_dead_letter(...)` (separate commit)
- Same multi-commit split occurs on `JobCancelledError` (`worker.py:117–151`) and `RETRY_PENDING` scheduling (`worker.py:158–178`).
- **Crash Inconsistency Scenario:** Process termination or DB failure after step 1 leaves `ingestion_jobs.state = 'FAILED'` permanently committed with **zero `ingestion_dead_letters` row** and `ingestion_job_attempts.outcome = 'RUNNING'` orphaned forever.

### B. Minimum Safe No-Migration Hardening Design
`PostgresOrchestrationStore` already implements `@contextmanager def atomic_batch(self, *, tenant_id: str)` (`postgres_store.py:229–252`), which suppresses intermediate `_maybe_commit()` calls (flushing instead) and commits or rolls back all enclosed writes in **one PostgreSQL ACID transaction**:
1. Add a matching no-op / transactional `atomic_batch(tenant_id=...)` context manager on `InMemoryOrchestrationStore` (snapshotting/restoring state on exception) so both stores share identical semantics.
2. Wrap all multi-table worker terminal/retry transitions in `worker.py` inside `with self.store.atomic_batch(tenant_id=claimed.tenant_id):`:
   - **Terminal Failure (`FAILED`):** `transition_job(FAILED, fenced)` + `save_attempt(FAILED)` + `append_dead_letter(...)` + `append_audit(JOB_FAILED_DLQ)` in **one ACID transaction**.
   - **Retry Scheduling (`RETRY_PENDING`):** `transition_job(RETRY_PENDING, fenced)` + `save_attempt(RETRY_SCHEDULED)` in **one ACID transaction**.
   - **Cancellation (`CANCELLED`):** `transition_job(CANCELLED, fenced)` + `save_attempt(CANCELLED)` + `append_audit(JOB_CANCELLED)` in **one ACID transaction**.
   - **Success (`COMPLETED` / `COMPLETED_WITH_WARNINGS`):** `save_attempt(SUCCEEDED)` committed alongside final state transition (or fenced).
3. Also catch unexpected non-`ConnectorError` runtime exceptions cleanly or ensure they roll back without stranding partial DLQ/attempt state.

### C. Required Atomicity Guarantees, Tests & Acceptance Criteria (`R-03`)
- **Atomicity Guarantees:**
  1. It is impossible for a job to commit `state = 'FAILED'` without its corresponding `ingestion_job_attempts.outcome = 'FAILED'` and `ingestion_dead_letters` row in the same transaction.
  2. If `append_dead_letter()` raises a database error or simulated crash mid-block, the entire transaction rolls back: `ingestion_jobs` does **NOT** become `FAILED` (remains reclaimable upon lease expiry by `recover_abandoned_jobs()`), and no orphaned attempt/DLQ rows exist.
- **Mandatory Disposable PostgreSQL Tests:**
  1. *Fault-Injection Mid-Failure Rollback:* Inject failure inside `append_dead_letter()` -> assert full transaction rollback (`ingestion_jobs.state` NOT `FAILED`, `ingestion_dead_letters` count == `0`, attempt NOT falsely marked `FAILED`).
  2. *Crash Recovery After Rolled-Back Failure:* Advance clock past `lease_expires_at` -> `recover_abandoned_jobs()` reclaims job -> subsequent worker run executes terminal failure cleanly -> `ingestion_jobs.state == 'FAILED'`, attempt `outcome == 'FAILED'`, and `1` `ingestion_dead_letters` row all committed atomically.
  3. *Fenced Terminal Failure Under Concurrency:* Stale worker attempting atomic failure+DLQ after lease expiry raises `StaleWorkerLeaseError` and writes **0** DLQ rows and **0** state mutations.

---

## 3. Closure Governance

`R-01` and `R-03` remain **OPEN** until:
1. Explicit Product Owner go-ahead is granted for Wave 0A / `WP-07`.
2. `WP-07A` and `WP-07B` are implemented and verified with all disposable PostgreSQL concurrency & fault-injection tests passing.
3. Full backend regression passes and an independent review confirms both risks are closed.
