# SCC Task 23B — Complete Worker Persistence Boundary & Locking Audit

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Scope:** Fresh end-to-end audit of every persistence operation and locking boundary reachable from `IngestionWorkerOrchestrator.run_once()` and `IngestionProcessingPipeline.execute_job()`  
**Date:** 2026-12-30

---

## 1. Classification Legend
- **A — Worker-owned and directly fenced:** Acquires `SELECT ... FOR UPDATE` on `ingestion_jobs` and validates `(worker_id, attempt_count, active_state, lease_expires_at > clock_timestamp())` in the same PostgreSQL transaction prior to mutating state.
- **B — Protected by existing transaction-scoped fencing lock:** Executes inside `PostgresOrchestrationStore.atomic_batch()` while the parent `ingestion_jobs` `FOR UPDATE` lock is already held and validated in the same transaction.
- **C — Read-only:** Tenant-scoped RLS read with no state mutation.
- **D — External side effect outside PostgreSQL transaction guarantees:** Connector HTTP/file call or external document-intelligence invocation executed strictly **outside** any `FOR UPDATE` row lock (preventing long lock-hold contention).
- **E — Operator-owned (intentionally unfenced):** Administrative API action authenticated via JWT + RBAC + RLS.

---

## 2. Complete Persistence-Path Inventory

| # | Operation & Location | Target Table / External Resource | Class | Exact Fencing / Transaction Boundary & TOCTOU Evaluation |
|---:|---|---|---:|---|
| 1 | `worker.run_once` -> `recover_abandoned_jobs()` | `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters` | **A** | `SELECT ... FOR UPDATE SKIP LOCKED WHERE lease_expires_at <= ts` (atomic single-tx reclaim; no TOCTOU) |
| 2 | `worker.run_once` -> `claim_next_job()` | `ingestion_jobs` | **A** | `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1`; monotonically increments `attempt_count` |
| 3 | `worker.run_once` -> initial `save_attempt()` | `ingestion_job_attempts` | **A** | `_assert_fenced_job_lock()` (`FOR UPDATE` + full lease validation inside same tx) |
| 4 | `pipeline.execute_job` -> `get_checkpoint()` / `get_job()` | `source_sync_checkpoints`, `ingestion_jobs` | **C** | Read-only RLS queries |
| 5 | `pipeline.execute_job` -> `transition_job(RETRIEVING)` | `ingestion_jobs` | **A** | `FOR UPDATE` + `_validate_worker_lease()` with `clock_timestamp()` |
| 6 | `pipeline.execute_job` -> `connector.fetch_page()` | External connector HTTP | **D** | Executed **outside** any DB lock; lease revalidated immediately after before any DB write |
| 7 | `pipeline.execute_job` -> `append_audit(PAGE_RETRIEVED)` | `source_retrieval_audit` | **A** | `_assert_fenced_job_lock()` (`FOR UPDATE` + full lease validation inside same tx) |
| 8 | `pipeline.execute_job` -> `transition_job(VALIDATING)` | `ingestion_jobs` | **A** | `FOR UPDATE` + `_validate_worker_lease()` |
| 9 | `pipeline.execute_job` -> `connector.fetch_file()` / `doc_intel.process_document()` | External file / ClamAV / MinIO | **D** | Executed **outside** any DB lock; lease revalidated immediately before quarantine audit or file-failure DLQ |
| 10 | `pipeline.execute_job` -> `append_audit(FILE_QUARANTINED)` / file-error `append_dead_letter()` | `source_retrieval_audit`, `ingestion_dead_letters` | **A** | `_assert_fenced_job_lock()` (`FOR UPDATE` + full lease validation inside same tx) |
| 11 | `pipeline.execute_job` (`atomic_batch`) -> `transition_job(NORMALIZING)` | `ingestion_jobs` | **A** | Acquires `FOR UPDATE` + validates lease at start of page `atomic_batch` |
| 12 | `pipeline.execute_job` (`atomic_batch`) -> page `append_dead_letter()`, `check_and_record_idempotency()`, `transition_job(PERSISTING)`, `upsert_checkpoint()` | `ingestion_dead_letters`, `ingestion_idempotency_receipts`, `ingestion_jobs`, `source_sync_checkpoints` | **B** | All execute under the held `FOR UPDATE` lock of the page `atomic_batch` (plus `**fence_kwargs` defense-in-depth on DLQ & `PERSISTING`); commit or roll back as one ACID tx |
| 13 | `pipeline.execute_job` (`final_batch_ctx`) -> `assert_active_lease()` | `ingestion_jobs` | **A** | Acquires `FOR UPDATE` + validates active lease **before** correlation handoff (**Task 23B**) |
| 14 | `pipeline.execute_job` (`final_batch_ctx`) -> `correlation_engine.correlate()` + `transition_job(COMPLETED / COMPLETED_WITH_WARNINGS)` | Injectable correlation repo + `ingestion_jobs` | **B** | Executes under held `FOR UPDATE` lock preventing concurrent reclaim; commits atomically with `COMPLETED` when sharing session (`auto_commit=False`) |
| 15 | `worker.run_once` -> final `save_attempt(SUCCEEDED)` | `ingestion_job_attempts` | **A** | `expected_attempt_count=claimed.attempt_count` under `FOR UPDATE` (prevents stale attempt overwrite post-completion) |
| 16 | `worker.run_once` (`atomic_batch` `FAILED` / `RETRY_PENDING` / `CANCELLED`) | `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`, `source_retrieval_audit` | **A + B** | First op `transition_job(..., **fence_kwargs)` locks & validates under `FOR UPDATE`; all child writes commit or roll back atomically |
| 17 | `api/v1/ingestion_orchestration.py` -> operator `cancel` / `retry` / `replay_dead_letter` | `ingestion_jobs`, `ingestion_dead_letters`, `source_retrieval_audit` | **E** | JWT + RBAC + tenant RLS; intentionally outside worker lease fencing |

---

## 3. PostgreSQL Transaction & Locking Analysis (WP-23B-03)

- **Lock Retention:** In every fenced method (`transition_job`, `heartbeat`, `save_attempt`, `append_dead_letter`, `append_audit`, `assert_active_lease`), PostgreSQL's `SELECT ... FOR UPDATE` row lock on `ingestion_jobs` is held until `self.db.commit()` or `self.db.rollback()` at the end of the single operation or enclosing `atomic_batch()`.
- **Database Time:** `_db_now()` executes `SELECT clock_timestamp()` in PostgreSQL (UTC-normalized), eliminating application-vs-DB clock drift.
- **No Long External Lock Holds:** All external I/O (`connector.fetch_page`, `connector.fetch_file`, `doc_intel_service.process_document`) runs strictly **outside** `atomic_batch()` and **outside** any `FOR UPDATE` lock.
- **No Concurrent Reclaim Mid-Transaction:** `recover_abandoned_jobs()` uses `SELECT ... FOR UPDATE SKIP LOCKED`, so any row currently locked by an active fenced transaction (`atomic_batch` or `final_batch_ctx`) is skipped cleanly and cannot be stolen mid-commit (proven in `test_02` of `test_worker_correlation_handoff_boundary_23b.py`).
