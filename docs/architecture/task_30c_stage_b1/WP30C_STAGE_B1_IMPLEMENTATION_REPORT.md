# WP-30C Stage B1 — Implementation, Security Verification & Rollback Report

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30C — Stage B1 (Waves 1–2): Migration Foundation & Modified Option A Tenant-Root Security  
**Authorization:** `GATE-30C-06B1 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Stage B1 Final Verdict:** **`PASS`**  
**Date:** 2026-12-30

---

## 1. Changed-File Inventory (Zero Unrelated Changes, Zero Git Push)

| # | File Path | Action | Purpose |
|---:|---|---|---|
| 1 | `backend/alembic/versions/0002_wp30c_stage_b_tenant_root_security.py` | **CREATED** | Incremental Alembic revision `0002_wp30c_tenant_root_security` (`down_revision = "0001_v4_baseline"`; 31-char revision ID preserving `public.alembic_version`'s `varchar(32)` unmodified) |
| 2 | `backend/app/core/database.py` | **MODIFIED** | Cut over `set_rls_org_context()` (+ `set_tenant_context` alias), `_CLEAR_RLS_SQL`, and pool checkin `RESET` to `app.current_tenant_id`; removed `set_rls_bypass()`; added `resolve_login_principal()`, `resolve_tenant_for_authenticated_user()`, and `resolve_tenant_for_platform_admin()` |
| 3 | `backend/app/api/v1/auth.py` | **MODIFIED** | Removed `set_rls_bypass` from rate-limit audit & `/auth/login`; routed `/auth/login`, `/auth/me`, and `/admin/organizations` through `platform.resolve_*` |
| 4 | `backend/app/core/security.py` | **MODIFIED** | Verified JWT principal via `platform.resolve_tenant_for_authenticated_user()` before binding `app.current_tenant_id`; replaced `set_rls_bypass` in `PLATFORM_ADMIN` cross-tenant access with `platform.resolve_tenant_for_platform_admin()` + dual scoped `SET LOCAL app.current_tenant_id` writes to `public.audit_logs` |
| 5 | `backend/app/seed.py` | **MODIFIED** | Removed `set_rls_bypass`; bound explicit tenant context via `set_rls_org_context()` |
| 6 | `backend/app/core/db_privileges.py` | **MODIFIED** | Registered `TENANT_RESOLVER_OWNER_ROLE = "scc_tenant_resolver_owner"`, `PLATFORM_TENANT_RESOLVER_FUNCTIONS`, and `RESTRICTED_NO_DIRECT_APP_ACCESS_TABLES = ("platform.tenants",)` |
| 7 | `backend/app/modules/integrations/orchestration/postgres_store.py` | **MODIFIED** | Updated `current_setting('app.current_org_id', true)` → `current_setting('app.current_tenant_id', true)` while preserving all R-01/R-03 safeguards |
| 8 | `backend/app/api/v1/v4_contracts.py`, `v4_operations.py`, `v4_suppliers.py` | **MODIFIED** | Updated module docstrings from `app.current_org_id` → `app.current_tenant_id` |
| 9 | `backend/tests/test_tenant_security_b1_tsec.py` | **CREATED** | Automated `TSEC-01`–`TSEC-15` + logout/revocation + R-01/R-03 + protected-object regression suite (18 tests) |

*Note: `backend/alembic/versions/0001_v4_baseline.py` and `backend/alembic/baseline/*` were NOT modified.*

---

## 2. Live Migration, Role, Grant, Ownership & Rollback Evidence

Verified live on **both** `scc_v4_wp30c_sandbox` (`PostgreSQL 18.7`) and ephemeral `postgres:16-alpine` (`PostgreSQL 16.16`):

| Invariant Verified Live | PG `18.7` (`scc_v4_wp30c_sandbox`) | PG `16.16` (Disposable `postgres:16-alpine`) | Status |
|---|---|---|---|
| `alembic upgrade head` (`0001_v4_baseline` → `0002_wp30c_tenant_root_security`) | Exit `0` | Exit `0` | **PASS** |
| `alembic downgrade 0001_v4_baseline` + re-upgrade `head` | Exit `0` (`platform` removed on downgrade, `69` `audit_logs` preserved, re-upgraded cleanly) | Exit `0` | **PASS** |
| `scc_tenant_resolver_owner` role attributes | `super=False, inherit=False, createrole=False, createdb=False, login=False, bypassrls=False` | Identical | **PASS** |
| 3 `platform.resolve_*` functions ownership & `SECURITY DEFINER` | `owner = scc_tenant_resolver_owner`, `secdef = True` | Identical | **PASS** |
| Fixed `search_path` (`pg_proc.proconfig`) | `["search_path=pg_catalog, platform, public"]` on all 3 functions | Identical | **PASS** |
| Function `EXECUTE` grants | `PUBLIC = False`, `scc_app = True` on all 3 functions | Identical | **PASS** |
| `platform.tenants` direct `scc_app` grants | `[]` (ZERO grants; `SELECT` raises `42501`) | `[]` (ZERO grants; `SELECT` raises `42501`) | **PASS** |
| `public` RLS policies cut over to `public.app_current_tenant_id()` | `240` new / `0` old (`app.current_org_id` / `app.rls_bypass` completely removed) | `240` new / `0` old | **PASS** |
| Protected objects intact | `public.audit_logs` (`69` rows + `trg_audit_logs_immutable`), `public.correlation_links` (`0` rows, `18` cols, forced RLS) | Verified intact | **PASS** |

---

## 3. Mandatory Acceptance Test Results (`18/18` PASSED on Both PG `18.7` and PG `16.16`)

Executed via `pytest tests/test_tenant_security_b1_tsec.py -v` strictly under least-privilege runtime role **`scc_app`**:

- **PG `18.7` (`scc_v4_wp30c_sandbox`):** **`18 passed in 2.91s`** (`TSEC-01`–`TSEC-15` + `b1_reg_01` logout/revocation + `b1_reg_02` R-01 `StaleWorkerLeaseError` & R-03 `atomic_batch` rollback + `b1_reg_03` `correlation_links` & `audit_logs` immutability).
- **PG `16.16` (Disposable `postgres:16-alpine`):** **`18 passed in 3.50s`** (exact 18/18 pass, container destroyed unconditionally).
- **Note on Legacy Pre-`PO-07` Task 23 Test Files:** The 4 historical files (`test_worker_fencing_*_23*.py`, `test_persistent_correlation_atomicity_23br.py`) still hardcode `alembic upgrade 0012_ingestion_orchestration` (removed during `PO-07` consolidation before Stage B1). Live R-01 lease fencing and R-03 atomic DLQ rollback under `app.current_tenant_id` were verified directly in `test_b1_reg_02_r01_r03_worker_lease_fencing_and_atomic_dlq` on both PG `18.7` and PG `16.16`. Both `R-01` and `R-03` remain **formally `OPEN`**.

---

## 4. Protected Source Database Verification

- `supplier_contract_control`: `alembic_version = ['0001_v4_baseline']`, `platform_schema_exists = False` (**100% UNTOUCHED**).
- `supplier_contract_control_test`: `alembic_version = ['0001_v4_baseline']`, `platform_schema_exists = False` (**100% UNTOUCHED**).
- Production: None configured / **100% UNTOUCHED**.
