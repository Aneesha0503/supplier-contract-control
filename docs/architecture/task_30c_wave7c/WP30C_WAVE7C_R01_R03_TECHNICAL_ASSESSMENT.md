# WP-30C Wave 7C — R-01 & R-03 Technical Assessment (Deliverables 4 & 5)

**Work Package:** WP-30C — Wave 7C Assessment  
**Governance Status:** Both **`R-01`** and **`R-03`** remain formally **`OPEN`** (neither is closed by this assessment).  
**Date:** 2026-12-31

---

## 1. `R-01` — Stale Worker Lease Fencing Technical Assessment (Deliverable 4)

- **Root Cause (Historical):** Background workers reclaiming expired leases could race with a paused/slow prior worker, allowing the stale worker to commit page-audit, correlation, or terminal job-state mutations after losing ownership.
- **Implemented Safeguards (`backend/app/modules/integrations/orchestration/postgres_store.py`):**
  - PostgreSQL-consistent clock via `SELECT clock_timestamp()`.
  - Atomic lease fencing predicates `(expected_worker_id, expected_attempt_count)` in `transition_job()`, `heartbeat()`, and all worker-owned persistence boundaries; raises `StaleWorkerLeaseError` on mismatch.
  - Same-session `atomic_batch()` shared with `PostgresCorrelationRepository(auto_commit=False)` so a failed final fenced transition rolls back correlation writes atomically.
  - Tenant GUC cut over cleanly to `app.current_tenant_id` under `FORCE RLS`.
- **Verified Current Evidence (On `public.ingestion_*`):**
  - `test_worker_fencing_and_atomic_dlq_23.py` (`4/4` PG `18.7` & `16.16`)
  - `test_worker_fencing_complete_persistence_23a.py` (`4/4` PG `18.7` & `16.16`)
  - `test_worker_correlation_handoff_boundary_23b.py` (`3/3` PG `18.7` & `16.16`)
  - `test_persistent_correlation_atomicity_23br.py` (`5/5` PG `18.7` & `16.16`)
  - `test_b1_reg_02` & `test_tsec_11` (`PASS` on PG `18.7` & `16.16`)
- **Wave 7C Cutover Requirement & Closure Gate:**
  - Before `postgres_store.py` is switched from `public.ingestion_*` to canonical `integration.*` in **Sub-Wave 7C-4**, every single R-01 fencing predicate, `FOR UPDATE SKIP LOCKED` claim query, `clock_timestamp()` lease check, and `atomic_batch()` boundary must be verified with **`100%` pass rate across all `5` suites above + `TSEC-11` on disposable PG `18.7` and PG `16.16` against `integration.*`**, followed by independent risk-governance sign-off.

---

## 2. `R-03` — Atomic Failed-Job & DLQ Rollback Technical Assessment (Deliverable 5)

- **Root Cause (Historical):** Terminal job failure transitions and dead-letter queue (`ingestion_dead_letters`) inserts previously risked partial commits across separate transaction boundaries, leaving jobs marked `FAILED` without corresponding attempt/DLQ records (or vice versa).
- **Implemented Safeguards (`postgres_store.py`):**
  - Single-transaction `atomic_batch()` wraps terminal state transition + attempt log + dead-letter insert; any SQL/constraint/fencing error triggers a full transaction rollback.
  - Idempotency receipts (`record_or_check_idempotency`) prevent duplicate replay processing (`NEW` vs. `DUPLICATE`) under `app.current_tenant_id`.
- **Verified Current Evidence (On `public.ingestion_*`):**
  - `test_worker_fencing_and_atomic_dlq_23.py` (`test_03` & `test_04` — PG `18.7` & `16.16`)
  - `test_ingestion_orchestration_pg_p1t15.py` (`5/5` PG `18.7`)
  - `test_stage_c5_v4_alignment.py::test_c5_06` (`PASS` on PG `18.7` & `16.16`)
- **Wave 7C Cutover Requirement & Closure Gate:**
  - In **Sub-Wave 7C-4**, canonical `integration.*` DLQ/attempt/job tables must preserve exact single-transaction rollback semantics, append-only immutability on audit/attempt records, and `scc_app` least-privilege grants (`DELETE` denied), verified on disposable PG `18.7` & `16.16` before independent risk-governance closure of `R-03`.
