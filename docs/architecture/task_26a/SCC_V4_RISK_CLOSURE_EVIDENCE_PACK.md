# SCC V4 Risk Closure Evidence Pack (`R-01` & `R-03`)

**Product:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)  
**Verified Starting Commit:** `dc422e87b095a0facb3a843ae8df983e01b20cc0` (Task 26)  
**Development Database:** `supplier_contract_control` @ `0012_ingestion_orchestration` (UNMODIFIED)  
**Date:** 2026-12-30  
**Governance Notice:** **Neither `R-01` nor `R-03` is closed by this document.** Both risks remain formally **`OPEN`** with engineering disposition **`READY_FOR_CLOSURE_REVIEW`** pending independent technical/security verification and formal risk governance sign-off.

---

## Package 1 — Risk `R-01`: Stale Worker Lease Fencing & Split-Brain Persistence Protection

| Field | Detail |
|---|---|
| **Risk ID** | `R-01` |
| **Formal Governance Status** | **`OPEN`** *(Engineering Readiness: `READY_FOR_CLOSURE_REVIEW` — NOT CLOSED)* |
| **Formal Decision Owner** | **Enterprise Risk Governance / Security Architecture Lead** *(with Independent Technical Reviewer sign-off)* |

### 1.1 Original Risk Statement
When a background ingestion worker (`IngestionWorkerOrchestrator`) suffers a pause, GC stall, or network hang exceeding its lease timeout (`lease_expires_at`), another worker can legally recover and reclaim the job (`attempt_count + 1`). Without database-enforced lease fencing on every worker-owned write, the stale first worker could wake up and overwrite job state, advance sync checkpoints, record duplicate attempts/audits/DLQs, or commit stale correlations on top of the active reclaiming worker's execution.

### 1.2 Root Cause
In the initial Task 15 / Migration `0012` PostgreSQL orchestration implementation:
1. `PostgresOrchestrationStore.transition_job()` and `heartbeat()` did not consistently validate `(claimed_by_worker_id, attempt_count, active_state, lease_expires_at > clock_timestamp())` under row-level locking (`SELECT ... FOR UPDATE`).
2. Secondary worker-owned writes (`save_attempt()`, `append_audit()`, `append_dead_letter()`) lacked fencing predicates.
3. `IngestionProcessingPipeline.execute_job()` invoked `correlation_engine.correlate()` before the final fenced `transition_job(COMPLETED)` boundary.

### 1.3 Existing Remediation (Committed, Zero Schema Migrations Required)
- **Task 23 (`7e76a48`):** Implemented `StaleWorkerLeaseError` and fenced `transition_job()` and `heartbeat()` using `SELECT ... FOR UPDATE` and database-side `clock_timestamp()` (eliminating Python wall-clock skew).
- **Task 23A (`0ac48c3`):** Extended lease fencing across `save_attempt()`, `append_audit()`, and `append_dead_letter()` so every worker-owned persistence method validates `(expected_worker_id, expected_attempt_count)` under `SELECT ... FOR UPDATE`.
- **Task 23B (`d916b30`):** Added public `assert_active_lease()` on `PostgresOrchestrationStore` & `InMemoryOrchestrationStore` and wrapped correlation handoff + final `transition_job(COMPLETED / COMPLETED_WITH_WARNINGS)` in `pipeline.py` inside one fenced `atomic_batch()`.
- **Task 23B-R (`2e4c800`):** Proved with the **real** `PostgresCorrelationRepository(db, auto_commit=False)` sharing the exact SQLAlchemy `Session` with `PostgresOrchestrationStore(db)` that correlation writes (`cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`) and final job completion commit or roll back atomically inside `atomic_batch()`, and stale workers commit `(0, 0, 0)` correlation rows.

### 1.4 Evidence From Committed Tasks
- **Commits:** `c816313` (Task 22 plan) → `7e76a48` (Task 23) → `0ac48c3` (Task 23A) → `d916b30` (Task 23B) → `2e4c800` (Task 23B-R).
- **Disposable PostgreSQL Proof Suites (under least-privilege `scc_app` + RLS `ENABLE`+`FORCE`):**
  - `backend/tests/test_worker_fencing_and_atomic_dlq_23.py` (`4/4 PASSED`)
  - `backend/tests/test_worker_fencing_complete_persistence_23a.py` (`4/4 PASSED`)
  - `backend/tests/test_worker_correlation_handoff_boundary_23b.py` (`3/3 PASSED`)
  - `backend/tests/test_persistent_correlation_atomicity_23br.py` (`5/5 PASSED`)
  - **Full 12-Suite Backend Regression (Task 23B-R):** **`52 / 52 PASSED`**, `0` failed, `0` skipped (`131.87s`).
- **Audit Artefacts:** `docs/architecture/task_23b/SCC_TASK_23B_COMPLETE_PERSISTENCE_BOUNDARY_AUDIT.md` (17/17 worker persistence operation classes audited) & `docs/architecture/task_23br/SCC_TASK_23BR_PERSISTENT_CORRELATION_ATOMICITY_VERIFICATION.md`.

### 1.5 Outstanding Exposure & Residual Risk
1. **External Read I/O Outside DB Locks (Accepted Design Boundary):** External connector HTTP/file fetches (`fetch_page`, `fetch_file`) and `doc_intel_service` run outside PostgreSQL `FOR UPDATE` locks by design to avoid holding DB row locks across network I/O; fencing prevents any stale DB commit after lease loss, though an outbound read call already in flight cannot be cancelled at the DB layer.
2. **DI Misconfiguration Guard (`PO-02` / Task 18C Dependency):** When `PostgresCorrelationRepository` is wired into production worker DI in Task 18C, callers **must** pass the worker's shared SQLAlchemy session with `auto_commit=False`. Separate-session or `auto_commit=True` wiring is explicitly unsupported and would break same-session rollback atomicity.
3. **Distributed Chaos Envelope:** Local verification proves deterministic 2-session concurrency on PostgreSQL 18.7; multi-node network-partition chaos testing is deferred to staging/pre-production infrastructure.

### 1.6 Required Independent Verification & Recommended Closure Criteria
- **Independent Verification Required:**
  1. Independent reviewer inspection of commits `7e76a48`, `0ac48c3`, `d916b30`, and `2e4c800` confirming `SELECT ... FOR UPDATE` + `clock_timestamp()` coverage on all 17 worker persistence operations.
  2. Confirmation that the Task 23B independent-review condition is satisfied by `test_persistent_correlation_atomicity_23br.py` (`5/5 PASSED`).
- **Recommended Closure Criteria for `R-01`:**
  1. Independent reviewer signs off Task 23B-R evidence.
  2. Formal acceptance of the three documented residual limitations above (with DI enforcement checklist added to Task 18C acceptance criteria).
  3. Explicit written status update of `R-01` from `OPEN` to `CLOSED` by Enterprise Risk Governance.

---

## Package 2 — Risk `R-03`: Non-Atomic Failed-Job & Dead-Letter Queue (DLQ) Persistence

| Field | Detail |
|---|---|
| **Risk ID** | `R-03` |
| **Formal Governance Status** | **`OPEN`** *(Engineering Readiness: `READY_FOR_CLOSURE_REVIEW` — NOT CLOSED)* |
| **Formal Decision Owner** | **Enterprise Risk Governance / Platform Reliability Lead** *(with Independent Technical Reviewer sign-off)* |

### 2.1 Original Risk Statement
When an ingestion job reaches a terminal failure (`FAILED` / `DEAD_LETTERED`), committing the job status transition, the failed `ingestion_job_attempts` row, and the `ingestion_dead_letters` record in separate transactions creates a crash window in which a job is marked terminally failed without a durable DLQ or attempt record (silent data loss / un-replayable failure), or a DLQ row is persisted while the job remains stuck in a non-terminal state.

### 2.2 Root Cause
Prior to Task 23, `PostgresOrchestrationStore` executed individual `self.db.commit()` calls inside `transition_job()`, `save_attempt()`, and `append_dead_letter()`, preventing multi-table rollback when a failure occurred mid-sequence.

### 2.3 Existing Remediation (Committed, Zero Schema Migrations Required)
- **Task 23 (`7e76a48` — WP-07B):** Introduced `PostgresOrchestrationStore.atomic_batch(tenant_id=...)` context manager (`_in_atomic_batch = True`, suppressing intermediate commits and issuing a single `db.commit()` on clean exit or `db.rollback()` on any exception) and wrapped terminal failure handling (`save_attempt` + `append_dead_letter` + `transition_job(FAILED/DEAD_LETTERED)`) in one atomic PostgreSQL transaction.
- **Task 23A (`0ac48c3`):** Combined `R-03` atomicity with `R-01` fencing so a stale worker's terminal failure path cannot commit a stale DLQ or attempt row.

### 2.4 Evidence From Committed Tasks
- **Commits:** `7e76a48` (Task 23 WP-07B) → `0ac48c3` (Task 23A) → `d916b30` (Task 23B) → `2e4c800` (Task 23B-R).
- **Disposable PostgreSQL Proof Suites:**
  - `test_03_wp07b_atomic_failed_job_dlq_rollback_and_retry_consistency` (`test_worker_fencing_and_atomic_dlq_23.py`) — proves simulated fault during DLQ/transition rolls back all three writes (`0` partial commits).
  - `test_04_combined_stale_worker_failure_blocked_and_current_worker_atomic_dlq` (`test_worker_fencing_and_atomic_dlq_23.py`) — proves stale worker failure is blocked while active worker commits failure + attempt + DLQ atomically.
  - `test_03_f23a03_stale_worker_blocked_on_file_dlq_quarantine_audit_and_page_dlq` (`test_worker_fencing_complete_persistence_23a.py`).
  - **Full 12-Suite Backend Regression (Task 23B-R):** **`52 / 52 PASSED`**, `0` failed, `0` skipped.

### 2.5 Outstanding Exposure & Residual Risk
1. **Crash Between DB Commit and External Log Emission:** If the worker process crashes immediately after `atomic_batch()` commits to PostgreSQL, structured stdout/application logs may miss the post-commit log line; however, durable database state (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`, `source_retrieval_audit`) remains 100% consistent.
2. **In-Memory Store Fidelity:** `InMemoryOrchestrationStore` (test-only fallback) does not provide true multi-table MVCC rollback; production runtime uses `PostgresOrchestrationStore` exclusively.

### 2.6 Required Independent Verification & Recommended Closure Criteria
- **Independent Verification Required:**
  1. Independent reviewer verification of `PostgresOrchestrationStore.atomic_batch()` exception/rollback path in `backend/app/modules/integrations/orchestration/postgres_store.py` and failure handling in `worker.py`.
  2. Confirmation that fault-injection rollback test (`test_03_wp07b_*`) and combined stale/atomic DLQ test (`test_04_combined_*`) pass on disposable PostgreSQL under `scc_app`.
- **Recommended Closure Criteria for `R-03`:**
  1. Independent reviewer signs off Task 23/23A/23B-R test evidence.
  2. Explicit written status update of `R-03` from `OPEN` to `CLOSED` by Enterprise Risk Governance.
