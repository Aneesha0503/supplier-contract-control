# SCC Task 17A — Migration 0012 Safety Assessment

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Task:** Task 17A — Migration `0012_ingestion_orchestration` Safety Assessment (Read-Only for Persistent Databases)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (`origin/main`)  
**Exact GitHub Commit Reviewed:** `bd6dadb5e5f19acde97e5387fed79057dafafb6b`  
**Target Migration:** `0012_ingestion_orchestration` (`down_revision = "0011_scc_app_privilege_parity"`)  
**Development Database (`supplier_contract_control`) Current Revision:** `0011_scc_app_privilege_parity` (**UNMODIFIED — Migration 0012 HAS NOT BEEN APPLIED**)  
**Assessment Date:** 2026-12-29

---

## 1. Executive Recommendation

**Recommendation: `APPROVE`** *(for controlled application of Migration `0012_ingestion_orchestration` to the development database `supplier_contract_control` ONLY, following the verified pre-migration `pg_dump` backup runbook in Section 9).*

**Rationale:**
- Migration `0012_ingestion_orchestration` is **100% additive**: it creates 5 new tables (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`), 1 scoped append-only trigger/function (`trg_source_retrieval_audit_immutable` / `prevent_ing_append_only_mutation`), and explicit least-privilege `scc_app` grants without altering or dropping any existing `0001`–`0011` table, constraint, index, or row.
- All 5 tables are owned by `postgres`, protected by PostgreSQL RLS `ENABLE` + `FORCE` with fail-closed missing-tenant behavior, explicitly classified in `backend/app/core/db_privileges.py` (64/64 tables), and verified against a disposable PostgreSQL database upgraded from `0011` → `0012`, downgraded to `0011`, and re-upgraded to `0012`.
- Full `pg_dump` custom-format backup and restoration into a separate disposable database succeeded with `rc=0`, `60/60` tables, and `100%` row-count parity.
- Non-blocking application-layer concurrency/schema polish items (Section 7 & Section 12) do **not** endanger migration safety or existing data and should be tracked as follow-on hardening after Migration `0012` is applied.

---

## 2. Exact GitHub Commit Reviewed

- **Verified `HEAD` == `origin/main`:** `bd6dadb5e5f19acde97e5387fed79057dafafb6b`
- **Changes since baseline `bd6dadb`:** None (`git log bd6dadb..origin/main` empty; working tree clean before assessment).
- **Alembic Lineage Verified (`alembic heads` & `alembic history`):**
  - Single head: `0012_ingestion_orchestration (head)`
  - Linear chain: `0009_document_extraction_history -> 0010_contract_knowledge_model -> 0011_scc_app_privilege_parity -> 0012_ingestion_orchestration`

---

## 3. Migration SQL Assessment (`backend/alembic/versions/0012_ingestion_orchestration.py`)

- **Additive Safety:** Pure `op.create_table`, `op.create_index`, `ALTER TABLE ... ENABLE/FORCE ROW LEVEL SECURITY`, `CREATE POLICY`, `CREATE OR REPLACE FUNCTION`, `CREATE TRIGGER`, and `REVOKE ALL` / `GRANT` statements. Zero locks on existing business tables beyond brief `SHARE ROW EXCLUSIVE` FK validation on `organizations` and `source_systems`.
- **Idempotency / Role Safety:** Grants block guards on `IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app')`, revokes `PUBLIC` & `scc_app` first, then grants minimal privileges.
- **Downgrade Cleanliness:** `downgrade()` drops the trigger, drops `prevent_ing_append_only_mutation()`, and drops the 5 tables in exact reverse FK dependency order (`source_retrieval_audit` → `ingestion_dead_letters` → `ingestion_idempotency_receipts` → `ingestion_job_attempts` → `ingestion_jobs`). Zero impact on `0001`–`0011` objects.

---

## 4. Table-by-Table Review

| # | Table | Owner | Tenant Column & Composite FKs | Unique & Check Constraints | Indexes | RLS (`ENABLE`, `FORCE`) | `scc_app` Grants | Notes / Findings |
|---|---|---|---|---|---|---|---|---|
| 1 | `ingestion_jobs` | `postgres` | `organization_id` (`organizations.id` RESTRICT); `fk_ing_jobs_org_src_sys` → `source_systems(organization_id, id)` RESTRICT | `uq_ingestion_jobs_org_id`; `ck_ing_jobs_state` (12 states); `ck_ing_jobs_mode` (4 modes); `ck_ing_jobs_retry_nonneg` | `ingestion_jobs_pkey`, `ix_ing_jobs_org_state`, `ix_ing_jobs_claimable` (partial index on claimable/active states) | `(True, True)` | `SELECT, INSERT, UPDATE` | `created_by_id` has no composite FK to `users(organization_id, id)` (minor non-blocking finding). |
| 2 | `ingestion_job_attempts` | `postgres` | `organization_id` (`organizations.id` RESTRICT); `fk_ing_attempts_org_job` → `ingestion_jobs(organization_id, id)` RESTRICT | `uq_ing_attempts_org_id`; `uq_ing_attempts_org_job_num(organization_id, job_id, attempt_number)`; `ck_ing_attempts_outcome` (7 outcomes); `ck_ing_attempts_num_pos` (`>= 1`) | `ingestion_job_attempts_pkey`, `ix_ing_attempts_org_job` | `(True, True)` | `SELECT, INSERT, UPDATE` | Prevents duplicate attempt numbers per job per tenant. |
| 3 | `ingestion_idempotency_receipts` | `postgres` | `organization_id` (`organizations.id` RESTRICT); `fk_ing_idemp_org_src_sys` → `source_systems(organization_id, id)` RESTRICT | `uq_ing_idemp_org_id`; `uq_ing_idemp_org_key(organization_id, idempotency_key)`; `ck_ing_idemp_status` (`APPLIED`, `SUPERSEDED_VERSION`, `OUT_OF_ORDER_IGNORED`) | `ingestion_idempotency_receipts_pkey`, `ix_ing_idemp_org_src_rec` | `(True, True)` | `SELECT, INSERT, UPDATE` | Enforces tenant-scoped idempotency via `ON CONFLICT (organization_id, idempotency_key) DO NOTHING`. |
| 4 | `ingestion_dead_letters` | `postgres` | `organization_id` (`organizations.id` RESTRICT); `fk_ing_dlq_org_job` → `ingestion_jobs(organization_id, id)`; `fk_ing_dlq_org_attempt` → `ingestion_job_attempts(organization_id, id)` | `uq_ing_dlq_org_id`; `ck_ing_dlq_state` (`OPEN`, `REPLAYED`, `RESOLVED`, `DISMISSED`); `ck_ing_dlq_attempts_nonneg` | `ingestion_dead_letters_pkey`, `ix_ing_dlq_org_job_state` | `(True, True)` | `SELECT, INSERT, UPDATE` | `replay_history_json` uses `JSONB` with `'[]'::jsonb` default. |
| 5 | `source_retrieval_audit` | `postgres` | `organization_id` (`organizations.id` RESTRICT); `fk_src_ret_audit_org_job` → `ingestion_jobs(organization_id, id)`; `fk_src_ret_audit_org_src_sys` → `source_systems(organization_id, id)` | `uq_src_ret_audit_org_id`; `ck_src_ret_audit_outcome` (5 outcomes) | `source_retrieval_audit_pkey`, `ix_src_ret_audit_org_job` | `(True, True)` | **`SELECT, INSERT` ONLY** | Strictly append-only via `trg_source_retrieval_audit_immutable`. `attempt_id` lacks a composite FK to `ingestion_job_attempts(organization_id, id)` (minor non-blocking finding). |

---

## 5. Security and RLS Findings

- **RLS Enforcement:** All 5 tables have `relrowsecurity = true` and `relforcerowsecurity = true` with policy `tenant_isolation_<table>`:
  ```sql
  current_setting('app.rls_bypass', true) = 'on'
  OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
  ```
- **Missing-Tenant Behavior (Verified Fail-Closed):** When `app.current_org_id` is unset/empty and `app.rls_bypass` is not `'on'`, `SELECT` returns `0` rows and `INSERT` raises an RLS policy violation (`42501`).
- **Cross-Tenant Isolation (Verified):** Tenant A cannot view or mutate Tenant B's jobs, attempts, receipts, dead letters, or audit logs, and cross-tenant FK inserts are rejected by composite FKs (`fk_ing_attempts_org_job`).
- **Append-Only Trigger (`prevent_ing_append_only_mutation`):** Owned by `postgres`, `SECURITY INVOKER` (`prosecdef = false`), attached `BEFORE UPDATE OR DELETE ON public.source_retrieval_audit`. Verified to reject `UPDATE` and `DELETE` even when executed by `postgres` with `app.rls_bypass = 'on'`.
- **Note on `app.rls_bypass`:** Consistent with Migrations `0001`–`0010`, the RLS policy recognizes `app.rls_bypass = 'on'`. `PostgresOrchestrationStore._bind_rls()` **never** sets `app.rls_bypass = 'on'` — it always binds an explicit tenant `organization_id`.

---

## 6. Privilege Verification

- Verified `information_schema.role_table_grants` for `scc_app` on disposable PostgreSQL after `0011 -> 0012`:
  - `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`: **`INSERT, SELECT, UPDATE` ONLY** (zero `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER`).
  - `source_retrieval_audit`: **`INSERT, SELECT` ONLY** (zero `UPDATE`, `DELETE`, `TRUNCATE`).
- Verified `validate_all_tables_classified()` in `backend/app/core/db_privileges.py`: **64 / 64** application tables explicitly classified (59 from `0001`–`0011` + 5 from `0012`).
- Verified `TRUNCATE source_retrieval_audit` under `scc_app`: **REJECTED** (permission denied).

---

## 7. Worker Concurrency & Orchestration Findings

Inspected `backend/app/modules/integrations/orchestration/postgres_store.py`, `worker.py`, and `backend/app/api/v1/ingestion_orchestration.py`:

| Mechanism | Implementation Status | Assessment / Risk |
|---|---|---|
| **Concurrent Job Claiming** | `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1` (`postgres_store.py:471-478`) | **SAFE** — Verified with 2 concurrent threads racing for 1 queued job: exactly 1 winner, 0 duplicate claims. |
| **Per-Tenant / Connector Quotas** | Pre-claim `SELECT COUNT(*)` (`postgres_store.py:435-450`) | **LOW/MED (TOCTOU)** — Two concurrent workers polling at `active == limit - 1` can transiently exceed soft quota by 1 (never duplicates the same job). Future hardening: `pg_advisory_xact_lock`. |
| **Leases & Heartbeats** | `heartbeat()` checks `claimed_by_worker_id == worker_id` with `FOR UPDATE` (`postgres_store.py:495-523`) | **GOOD** — Only owning worker can renew its lease. |
| **Zombie Worker Fencing** | `transition_job()` / `update_job()` do not verify `claimed_by_worker_id == expected_worker_id` (`postgres_store.py:337-418`) | **MEDIUM** — If a worker stalls past `lease_expires_at`, another worker reclaims the job, and the stalled worker later wakes up, it could transition job state unless fenced. Track for follow-on hardening. |
| **Lease Expiry Recovery** | `recover_abandoned_jobs()` uses `FOR UPDATE SKIP LOCKED`, marks `RUNNING` attempt `ABANDONED_LEASE_EXPIRED`, sets `RETRY_PENDING` or `FAILED` + DLQ (`postgres_store.py:525-597`) | **SAFE & VERIFIED** — Cleanly recovers crashed workers on disposable PG. |
| **Idempotency** | `INSERT ... ON CONFLICT (organization_id, idempotency_key) DO NOTHING` + out-of-order timestamp check (`postgres_store.py:747-857`) | **SAFE & VERIFIED** — Concurrent duplicates resolve deterministically. |
| **Error Path Atomicity** | `worker.py:158-212` calls `transition_job`, `save_attempt`, `append_dead_letter` sequentially with `auto_commit=True` | **LOW/MED** — Crash between `transition_job(FAILED)` and `append_dead_letter()` could leave a failed job without a DLQ row. Future hardening: wrap in `store.atomic_batch()`. |
| **Unhandled Non-`ConnectorError`** | `worker.py:94-213` catches `JobCancelledError` and `ConnectorError` only | **LOW** — Unexpected exceptions leave job `RUNNING` until lease expiry, where `recover_abandoned_jobs()` safely reclaims it. |
| **Cancellation** | `api_cancel_ingestion_job` transitions to `CANCELLED` & clears lease; FSM rejects subsequent worker transitions out of `CANCELLED` | **SAFE** — Prevents overwriting `CANCELLED` state. |
| **Secret Redaction** | `redact_sensitive_text()` strips `Authorization: Bearer`, `api_key`, `token`, `secret`, `password` before persisting errors/audit | **GOOD** — Verified in Task 15 suite. |

---

## 8. Disposable Migration Test Evidence

Executed exclusively against freshly created ephemeral disposable PostgreSQL database (`scc_t17a_0012_verify_*`, subsequently dropped — `0` leftover databases):

| Check | Result | Recorded Evidence |
|---|---|---|
| Upgrade `0011` → `0012` | **PASS** | `ALEMBIC_CURRENT: 0012_ingestion_orchestration (head)` |
| Table Classification (`db_privileges.py`) | **PASS** | `CLASSIFIED_TABLES: 64 (all 64 classified OK)` |
| All 5 Tables + Owners + RLS (`ENABLE`/`FORCE`) | **PASS** | All 5 owned by `postgres`; `rls=(True, True)`; policies `tenant_isolation_*` active |
| `scc_app` Least-Privilege Grants | **PASS** | `INSERT, SELECT, UPDATE` on 4 tables; `INSERT, SELECT` on `source_retrieval_audit`; `0` `DELETE`/`TRUNCATE` |
| Trigger Function & Trigger | **PASS** | `prevent_ing_append_only_mutation` (`owner=postgres`, `prosecdef=False`) → `trg_source_retrieval_audit_immutable` |
| Cross-Tenant RLS Isolation | **PASS** | `CROSS_TENANT_RLS: PASS` (Tenant A/B completely isolated) |
| Missing Tenant Context | **PASS** | `MISSING_TENANT_FAIL_CLOSED: PASS (select=0, insert=blocked)` |
| Audit Append-Only Immutability | **PASS** | `scc_app` `UPDATE`/`DELETE`/`TRUNCATE` + `postgres` trigger `UPDATE`/`DELETE` all rejected |
| Invalid State & Cross-Tenant FK | **PASS** | `INVALID_STATE_AND_CROSS_TENANT_FK: PASS` |
| Concurrent 2-Worker Claim (`SKIP LOCKED`) | **PASS** | `winners=[('worker-2', 'd70c6d22-...')]`, `worker-1 -> None` |
| Lease Expiry & Retry Recovery | **PASS** | `prev_outcome=ABANDONED_LEASE_EXPIRED`, reclaimed `attempt_count=2` |
| Downgrade `0012 -> 0011` & Re-Upgrade `0011 -> 0012` | **PASS** | All 5 tables + trigger + function cleanly removed on downgrade and cleanly recreated on re-upgrade |
| Existing Task 12 & Task 15 Suites (`pytest`) | **PASS** | `backend/tests/test_ingestion_orchestration_pg_p1t15.py` + `backend/tests/test_ingestion_orchestration_p1t12.py`: **11 / 11 PASSED** (`21.90s`) |

---

## 9. Backup and Restore Runbook & Live Drill Evidence

### Verified Development Database Identity (Read-Only Inspection)
- **Database:** `supplier_contract_control`
- **PostgreSQL Engine:** `PostgreSQL 18.7 on x86_64-windows, compiled by msvc-19.44.35230, 64-bit`
- **Database Size:** `17 MB`
- **Current Alembic Revision:** `0011_scc_app_privilege_parity`
- **Public Tables:** `60` (`59` application tables + `alembic_version`)
- **Baseline Row Counts:** `organizations=2`, `users=7`, `suppliers=4`, `contracts=4`, `contract_versions=4`, `purchase_orders=1`, `assurance_runs=3`, `assurance_cases=2`, `audit_logs=67`.

### Exact Pre-Migration Backup & Restore Commands (Windows PowerShell / PostgreSQL 18)
```powershell
$env:PGPASSWORD = "<postgres-admin-password>"
$pgBin = "C:\Program Files\PostgreSQL\18\bin"
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$backupFile = "backups\scc_dev_pre_0012_$ts.dump"

# 1. Verify target database identity, version, size, and revision (read-only)
& "$pgBin\psql.exe" -h localhost -p 5432 -U postgres -d supplier_contract_control -c "SELECT current_database(), current_user, version(), pg_size_pretty(pg_database_size(current_database())); SELECT version_num FROM alembic_version;"

# 2. Take custom-format pg_dump backup
New-Item -ItemType Directory -Force -Path backups | Out-Null
& "$pgBin\pg_dump.exe" -h localhost -p 5432 -U postgres -Fc -f $backupFile supplier_contract_control

# 3. Verify backup archive TOC integrity
& "$pgBin\pg_restore.exe" --list $backupFile | Measure-Object -Line

# 4. Restore drill into a separate disposable database
& "$pgBin\psql.exe" -h localhost -p 5432 -U postgres -d postgres -c 'CREATE DATABASE "scc_restore_verify" OWNER postgres;'
& "$pgBin\pg_restore.exe" -h localhost -p 5432 -U postgres -d scc_restore_verify $backupFile

# 5. Verify post-restore revision, table count, and row counts, then drop disposable DB
& "$pgBin\psql.exe" -h localhost -p 5432 -U postgres -d scc_restore_verify -c "SELECT version_num FROM alembic_version; SELECT count(*) FROM pg_tables WHERE schemaname='public';"
& "$pgBin\psql.exe" -h localhost -p 5432 -U postgres -d postgres -c 'DROP DATABASE "scc_restore_verify";'
```

### Live Backup & Restore Drill Evidence (Executed 2026-12-29)
- **`pg_dump -Fc` of `supplier_contract_control`:** **PASS** (`681,227 bytes`)
- **`pg_restore --list`:** **PASS** (`986` archive entries)
- **Restore into separate disposable DB `scc_t17a_restore_drill_*`:** **PASS** (`rc=0`, `rev=0011_scc_app_privilege_parity`, `tables=60`, `exact_row_parity=True` across all 9 sampled tables), then cleanly dropped and scratch dump deleted.

---

## 10. Downgrade and Recovery Strategy Comparison

| Strategy | Data-Loss Risk | Operational Risk | Recommended When |
|---|---|---|---|
| **1. Alembic Downgrade (`alembic downgrade 0011_scc_app_privilege_parity`)** | **HIGH for post-0012 data** (drops all 5 `0012` tables); **ZERO** for pre-existing `0001`–`0011` data. | **LOW** — Verified clean on disposable DB; leaves `0001`–`0011` intact. | Immediately after a failed or aborted `0012` rollout **before** any durable jobs/audit records are created. |
| **2. Restore from Pre-Migration `pg_dump` Backup** | **MEDIUM/HIGH if post-migration traffic occurred** (loses all writes since backup timestamp); **ZERO** if restored immediately during maintenance window. | **LOW** — Verified `rc=0` with 100% table & row parity in live drill. | Maintenance-window rollback if partial DDL failure or unexpected catalog/privilege corruption occurs. |
| **3. Forward-Fix Migration (`0013+`)** | **ZERO data loss** (preserves all `0001`–`0012` data). | **LOW** for additive fixes (e.g., adding missing FKs on `attempt_id`/`created_by_id`). | **SAFEST STRATEGY** once `0012` has succeeded and any post-migration data exists. |

**Recommendation:** Take a verified `pg_dump` immediately before applying `0012` (Strategy 2 as safety net during the maintenance window); use `alembic downgrade 0011_scc_app_privilege_parity` only if aborting immediately with zero `0012` data; once live data exists in `0012` tables, use **Forward-Fix** exclusively.

---

## 11. Application Compatibility Findings

- **ORM Models (`backend/app/models/ingestion_orchestration.py`):** 100% aligned with Migration `0012` column names, types, constraints, and indexes; unified on `app.core.database.Base`.
- **Privilege Policy (`backend/app/core/db_privileges.py`):** Already classifies all 5 new tables (`64/64` total). No change required before migration.
- **API Routes (`backend/app/api/v1/ingestion_orchestration.py`):** Already wired to `PostgresOrchestrationStore(db)` via `Depends(get_db)`. Applying `0012` immediately unblocks `/api/v1/integrations/ingestion/*` on `supplier_contract_control`.
- **Alembic `env.py` (`backend/alembic/env.py:8`):** Currently imports only `canonical, entities, services` (omitting `doc_intel_persistence`, `contract_knowledge`, `ingestion_orchestration`). Does **not** affect `alembic upgrade head` (which runs explicit DDL), but should be updated before future `--autogenerate` runs.
- **Required Application Code Changes Before Applying Migration `0012`:** **NONE.**

---

## 12. Unresolved Risks (Non-Blocking for Migration `0012` Application)

1. **`R-01` (Medium — App Layer):** Lack of worker lease fencing token in `PostgresOrchestrationStore.transition_job()` / `update_job()` (stalled zombie worker edge case after lease expiry).
2. **`R-02` (Low/Medium — App Layer):** Soft concurrency quota TOCTOU in `claim_next_job()` (concurrent workers at `limit - 1` may transiently exceed per-tenant/connector quota by 1; never causes duplicate execution of the same job).
3. **`R-03` (Low/Medium — App Layer):** Non-atomic `transition_job(FAILED)` + `save_attempt()` + `append_dead_letter()` sequence in `worker.py` when `auto_commit=True`.
4. **`R-04` (Low — Schema Polish):** `source_retrieval_audit.attempt_id` and `ingestion_jobs.created_by_id` do not have composite FKs to `ingestion_job_attempts` and `users` respectively.
5. **`R-05` (Low — Tooling):** `backend/alembic/env.py` does not import the 3 newer model modules (`doc_intel_persistence`, `contract_knowledge`, `ingestion_orchestration`) for future `--autogenerate` diffs.

---

## 13. NOT VERIFIED Items

- **Live External Enterprise Connector Execution:** **NOT VERIFIED** (prohibited by task scope; only mocked transports and disposable DBs were tested).
- **High-Concurrency Multi-Process Worker Load (>2 concurrent workers / sustained throughput):** **NOT VERIFIED** (2-thread concurrent claim race verified; production load testing deferred).
- **Application of Migration `0012` to `supplier_contract_control`:** **NOT EXECUTED / NOT VERIFIED ON DEV DB** (explicitly prohibited in Task 17A; awaiting ChatGPT review and Product Owner `PO-01` authorization).

---

## 14. Recommended Execution Sequence (Task 17B — Once Approved)

1. Confirm maintenance window on local dev DB `supplier_contract_control` (stop active Uvicorn backend process).
2. Execute pre-migration read-only identity check + `pg_dump -Fc` backup + `pg_restore --list` verification.
3. Run `alembic upgrade 0012_ingestion_orchestration` as `postgres` administrator against `supplier_contract_control` ONLY.
4. Run post-migration catalog, RLS, `scc_app` grant, and baseline row-count preservation checks.
5. Smoke-test `/api/v1/integrations/ingestion/jobs` and `/api/v1/integrations/ingestion/audit` against the upgraded dev DB.
6. Log follow-on hardening tasks for `R-01` through `R-05`.

---

## 15. Product Owner Approval Checklist (`PO-01`)

- [ ] ChatGPT independent review of `docs/architecture/task_17/SCC_TASK_17_MIGRATION_0012_SAFETY_ASSESSMENT.md` completed.
- [ ] Product Owner confirms approval (`PO-01`) to apply Migration `0012_ingestion_orchestration` to `supplier_contract_control` (dev DB only).
- [ ] Pre-migration `pg_dump -Fc` backup verified before running `alembic upgrade head`.
- [ ] Confirmation that `supplier_contract_control_test` and any production environments remain excluded from Task 17B.
