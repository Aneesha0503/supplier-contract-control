# WP-30C-00 — Risk R-01 & R-03 Preservation Register

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30C-00 — Product Owner Governance Reconciliation & Controlled Implementation Authorization  
**Risk Governance Status:** **`R-01` AND `R-03` REMAIN FORMALLY `OPEN` (`READY_FOR_CLOSURE_REVIEW`)**  
**Date:** 2026-12-30

---

## 1. Governing Risk Rule

> **Starting `WP-30C` does NOT close `R-01` or `R-03`.** Both risks remain formally `OPEN` until independently closed by risk governance. No `WP-30C` integration cutover may proceed while any `R-01` or `R-03` safeguard is unverified against the migrated `integration.*` schema and `app.current_tenant_id` GUC.

---

## 2. Risk Register & `WP-30C` Safeguard Preservation Matrix

| Risk ID | Risk Statement & Current Status | Risk Owner | Existing Implemented Safeguards (Must Be Preserved) | Affected `WP-30C` Schemas, Tables & Code Paths | Mandatory Verification & Rollback Requirements |
|---|---|---|---|---|---|
| **R-01** | **Stale Worker Lease Fencing** (`OPEN — READY_FOR_CLOSURE_REVIEW`; remediated in Tasks 23, 23A, 23B, 23B-R) | Backend / Platform Reliability Lead (Governance Closure: Independent Risk Reviewer + Product Owner) | 1. `StaleWorkerLeaseError` on expired/reassigned leases.<br>2. PostgreSQL-consistent `SELECT clock_timestamp()` lease checks.<br>3. Atomic worker lease validation in `transition_job()` and `heartbeat()` with `(expected_worker_id, expected_attempt_count, require_active_lease)`.<br>4. Same-session correlation atomicity (`PostgresCorrelationRepository(auto_commit=False)` inside `atomic_batch()`).<br>5. Protected `public.correlation_links` untouched. | - `integration.ingestion_jobs`<br>- `integration.ingestion_job_attempts`<br>- `integration.ingestion_idempotency_receipts`<br>- `public.correlation_links` (protected)<br>- `backend/app/modules/ingestion_orchestration/`<br>- `backend/app/core/database.py` (`app.current_tenant_id` cutover) | **Verification before integration cutover:** Re-run full R-01 stale-worker fencing & same-session correlation atomicity test suite on disposable PostgreSQL 16 & 18 under `scc_app` with `SET LOCAL app.current_tenant_id` + `TSEC-11`.<br>**Rollback:** If any fencing test fails, halt integration cutover and roll back the Wave 5/Wave 7 migration revision before touching any persistent DB. |
| **R-03** | **Atomic Failed-Job & Dead-Letter Queue (DLQ) Persistence** (`OPEN — READY_FOR_CLOSURE_REVIEW`; remediated in Task 23) | Backend / Platform Reliability Lead (Governance Closure: Independent Risk Reviewer + Product Owner) | 1. Single-transaction `atomic_batch()` committing terminal job failure, attempt record, and `ingestion_dead_letters` row together.<br>2. Rollback guarantees zero partial terminal-failure states without DLQ record.<br>3. Tenant-isolated RLS (`ENABLE + FORCE`) on all ingestion/DLQ tables. | - `integration.ingestion_jobs`<br>- `integration.ingestion_job_attempts`<br>- `integration.ingestion_dead_letters`<br>- `integration.source_retrieval_audit`<br>- `backend/app/modules/ingestion_orchestration/store.py` | **Verification before integration cutover:** Re-run R-03 atomic failure/retry/cancellation/DLQ rollback tests on disposable PostgreSQL 16 & 18 under `scc_app` with `app.current_tenant_id`.<br>**Rollback:** Halt cutover immediately on any non-atomic commit or RLS error; preserve original tables via `ODD-03` coexistence until all 6 retirement gates pass. |

---

## 3. Hard Cutover Gate for `integration.*`

No legacy ingestion table (`public.ingestion_jobs`, `public.ingestion_job_attempts`, `public.ingestion_dead_letters`, `public.ingestion_idempotency_receipts`, `public.source_retrieval_audit`) may be retired or switched off in `WP-30C` until:
1. All `R-01` and `R-03` integration tests pass `100%` against `integration.*` under `app.current_tenant_id` on disposable PostgreSQL `16` and `18`.
2. `TSEC-11` (Background worker tenant context) passes `100%`.
3. `public.correlation_links` row count, schema, constraints, and triggers are verified `100%` unchanged.
