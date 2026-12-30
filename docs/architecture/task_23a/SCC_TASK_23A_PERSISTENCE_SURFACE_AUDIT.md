# SCC Task 23A — Worker Persistence-Surface Audit (F-23A-04)

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Scope:** Systematic audit of every persistence operation reachable from `IngestionWorkerOrchestrator.run_once()` and `IngestionProcessingPipeline.execute_job()`  
**Date:** 2026-12-30

---

## Classification Legend
1. **Worker-Owned (Directly Fenced):** Mutates authoritative worker state outside a pre-fenced batch; acquires `SELECT ... FOR UPDATE` on `ingestion_jobs` and validates `(worker_id, attempt_count, active_state, lease_expires_at > db_now)` before write.
2. **Transactionally Protected by Pre-Validated Fencing Boundary:** Executes inside `PostgresOrchestrationStore.atomic_batch()` AFTER `transition_job(..., **fence_kwargs)` has already acquired `SELECT ... FOR UPDATE` and validated the active lease in the same PostgreSQL transaction (plus defense-in-depth fencing on `append_dead_letter`).
3. **Read-Only:** Non-mutating query scoped by tenant RLS.
4. **Operator-Owned (Intentionally Unfenced):** Administrative API action triggered by an authorised human operator rather than a worker lease.

---

## Complete Persistence-Surface Inventory

| # | Entry Point & Call Site | Store Method & Target Table | Classification | Fencing / Protection Mechanism |
|---:|---|---|---|---|
| 1 | `worker.run_once` -> `recover_abandoned_jobs()` | `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters` | **1 — System Lease Reclaim** | Protected by `SELECT ... FOR UPDATE SKIP LOCKED WHERE lease_expires_at <= ts` |
| 2 | `worker.run_once` -> `claim_next_job()` | `ingestion_jobs` | **1 — Lease Acquisition** | Atomic `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1`; monotonically increments `attempt_count` |
| 3 | `worker.run_once` -> initial `save_attempt(attempt)` | `ingestion_job_attempts` | **1 — Worker-Owned (Directly Fenced — Task 23A)** | `**fence_kwargs` -> `_assert_fenced_job_lock()` (`FOR UPDATE` + lease validation) |
| 4 | `pipeline.execute_job` -> `get_checkpoint()` | `source_sync_checkpoints` | **3 — Read-Only** | Tenant-scoped RLS read |
| 5 | `pipeline.execute_job` -> `get_job()` (cancel check) | `ingestion_jobs` | **3 — Read-Only** | Tenant-scoped RLS read |
| 6 | `pipeline.execute_job` -> `transition_job(RETRIEVING)` | `ingestion_jobs` | **1 — Worker-Owned (Directly Fenced — Task 23)** | `**fence_kwargs` -> `FOR UPDATE` + `_validate_worker_lease()` |
| 7 | `pipeline.execute_job` -> `append_audit(PAGE_RETRIEVED)` | `source_retrieval_audit` | **1 — Worker-Owned (Directly Fenced — Task 23A)** | `**fence_kwargs` -> `_assert_fenced_job_lock()` after `fetch_page()` |
| 8 | `pipeline.execute_job` -> `transition_job(VALIDATING)` | `ingestion_jobs` | **1 — Worker-Owned (Directly Fenced — Task 23)** | `**fence_kwargs` -> `FOR UPDATE` + `_validate_worker_lease()` |
| 9 | `pipeline.execute_job` -> `append_audit(FILE_QUARANTINED)` | `source_retrieval_audit` | **1 — Worker-Owned (Directly Fenced — Task 23A)** | `**fence_kwargs` -> `_assert_fenced_job_lock()` after `process_document()` |
| 10 | `pipeline.execute_job` -> file error `append_dead_letter()` | `ingestion_dead_letters` | **1 — Worker-Owned (Directly Fenced — Task 23A)** | `**fence_kwargs` -> `_assert_fenced_job_lock()` after `fetch_file()` |
| 11 | `pipeline.execute_job` (`atomic_batch`) -> `transition_job(NORMALIZING)` | `ingestion_jobs` | **1 — Worker-Owned (Directly Fenced — Task 23)** | Acquires `FOR UPDATE` lock + validates lease for entire page `atomic_batch` |
| 12 | `pipeline.execute_job` (`atomic_batch`) -> unsupported/rejected `append_dead_letter()` | `ingestion_dead_letters` | **2 — Transactionally Protected (+ Fenced — Task 23A)** | Inside `atomic_batch` under held `FOR UPDATE` lock + `**fence_kwargs` defense-in-depth |
| 13 | `pipeline.execute_job` (`atomic_batch`) -> `check_and_record_idempotency()` | `ingestion_idempotency_receipts` | **2 — Transactionally Protected** | Inside `atomic_batch` under held `FOR UPDATE` lock + `ON CONFLICT (organization_id, idempotency_key)` |
| 14 | `pipeline.execute_job` (`atomic_batch`) -> `transition_job(PERSISTING)` | `ingestion_jobs` | **2 — Transactionally Protected (+ Fenced)** | Inside `atomic_batch` under held `FOR UPDATE` lock + `**fence_kwargs` |
| 15 | `pipeline.execute_job` (`atomic_batch`) -> `upsert_checkpoint()` | `source_sync_checkpoints` | **2 — Transactionally Protected** | Inside `atomic_batch` under held `FOR UPDATE` lock; rolls back if batch fails |
| 16 | `pipeline.execute_job` -> `transition_job(COMPLETED / COMPLETED_WITH_WARNINGS)` | `ingestion_jobs` | **1 — Worker-Owned (Directly Fenced — Task 23)** | `**fence_kwargs` -> `FOR UPDATE` + `_validate_worker_lease()` |
| 17 | `worker.run_once` -> final `save_attempt(SUCCEEDED)` | `ingestion_job_attempts` | **1 — Worker-Owned (Attempt-Fenced — Task 23A)** | `expected_attempt_count=claimed.attempt_count` under `FOR UPDATE` (prevents stale attempt overwrite after completion) |
| 18 | `worker.run_once` (`atomic_batch` CANCELLED) -> `transition_job` + `save_attempt` + `append_audit` | `ingestion_jobs`, `ingestion_job_attempts`, `source_retrieval_audit` | **1 + 2 — Fenced Atomic Batch (Task 23)** | First op `transition_job(CANCELLED, **fence_kwargs)` locks & validates before attempt/audit writes |
| 19 | `worker.run_once` (`atomic_batch` RETRY_PENDING) -> `transition_job` + `save_attempt` | `ingestion_jobs`, `ingestion_job_attempts` | **1 + 2 — Fenced Atomic Batch (Task 23)** | First op `transition_job(RETRY_PENDING, **fence_kwargs)` locks & validates before attempt write |
| 20 | `worker.run_once` (`atomic_batch` FAILED) -> `transition_job` + `save_attempt` + `append_dead_letter` | `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters` | **1 + 2 — Fenced Atomic Batch (Task 23)** | First op `transition_job(FAILED, **fence_kwargs)` locks & validates before attempt/DLQ writes |
| 21 | `api/v1/ingestion_orchestration.py` -> manual `cancel` / `retry` / `replay_dead_letter` | `ingestion_jobs`, `ingestion_dead_letters`, `source_retrieval_audit` | **4 — Operator-Owned (Intentionally Unfenced)** | Protected by JWT + RBAC + tenant RLS; operator actions do not hold worker leases |
