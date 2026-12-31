# WP-30C Stage A — R-01 & R-03 Safeguard & Rollback Readiness Assessment

**Evidence Tag:** `Verified from repository source` (codebase & test suite inventory) + `Verified by live inspection` (live DB row counts & `public.correlation_links` integrity)

---

## 1. Risk Status & Governance Rule

- **`R-01` (Stale Worker Lease Fencing):** Formally **`OPEN`** (`READY_FOR_CLOSURE_REVIEW`).
- **`R-03` (Atomic Failed-Job & DLQ Persistence):** Formally **`OPEN`** (`READY_FOR_CLOSURE_REVIEW`).
- **Mandatory Constraint (`PO` Confirmation 2026-12-30):** Both remain formally `OPEN` across `WP-30C`. Integration cutover is **prohibited** until all R-01/R-03 safeguards and `TSEC-11` pass against the migrated `integration.*` schema under `app.current_tenant_id`.

---

## 2. Existing Safeguard & Automated Test Inventory (`Verified from repository source`)

| Risk | Risk Owner | Production Code Paths Requiring Preservation | Existing Automated Regression Tests (`backend/tests/`) |
|---|---|---|---|
| **R-01** | Backend / Platform Reliability Lead (Closure: Independent Risk Reviewer + PO) | • `backend/app/modules/integrations/orchestration/postgres_store.py` (contains `app.current_org_id` reference — must cut over cleanly to `app.current_tenant_id`!)<br>• `StaleWorkerLeaseError`, `SELECT clock_timestamp()`, fenced `transition_job()` / `heartbeat()`, `atomic_batch()`<br>• `backend/app/modules/correlation/postgres_repository.py` (`auto_commit=False` same-session atomicity)<br>• `public.correlation_links` (`12` referencing files — permanently protected) | • `test_worker_fencing_and_atomic_dlq_23.py`<br>• `test_worker_fencing_complete_persistence_23a.py`<br>• `test_worker_correlation_handoff_boundary_23b.py`<br>• `test_persistent_correlation_atomicity_23br.py`<br>• `test_correlation_persistence_pg_18b.py` |
| **R-03** | Backend / Platform Reliability Lead (Closure: Independent Risk Reviewer + PO) | • `atomic_batch()` terminal-failure + attempt + `ingestion_dead_letters` single-transaction commit<br>• `backend/app/models/ingestion_orchestration.py` | • `test_worker_fencing_and_atomic_dlq_23.py`<br>• `test_ingestion_orchestration_pg_p1t15.py`<br>• `test_ingestion_orchestration_p1t12.py` |

---

## 3. Live DB Integration Data Footprint (`Verified by live inspection`)

- `public.ingestion_jobs`: `0` rows
- `public.ingestion_dead_letters`: `0` rows
- `public.correlation_links`: `0` rows (`18` cols, `postgres`-owned, forced RLS, `scc_app` grants: `INSERT, SELECT, UPDATE`)

---

## 4. Mandatory Rollback & Cutover Prerequisites

1. **Pre-Cutover Verification:** All `8` R-01/R-03/correlation tests above PLUS `TSEC-11` must pass `100%` on disposable PostgreSQL 16 and 18 against `integration.*` with `app.current_tenant_id`.
2. **Rollback Guarantee:** Legacy `public.ingestion_*` tables remain untouched under `ODD-03` coexistence until all 6 retirement gates pass; every Wave 5/Wave 7 Alembic revision must include a verified `downgrade()` that restores the prior revision cleanly without touching `public.correlation_links` or `public.audit_logs`.
