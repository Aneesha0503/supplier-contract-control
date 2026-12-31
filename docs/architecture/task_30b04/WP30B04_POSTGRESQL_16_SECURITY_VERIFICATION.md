# WP-30B-04 — PostgreSQL 16 Live Security Verification Report

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30B-04 — Disposable PostgreSQL 16 Verification & Catalog Parity  
**Target Tested:** Disposable `postgres:16-alpine` (`PostgreSQL 16.16`), MockEnv SQL `000`–`007` verbatim (`06527b9925ddd23e4b7183d73ef286069778f9eb`, zero modifications)  
**Timestamp (UTC):** `2026-12-30T19:55:12.145876+00:00`

---

## 1. Live Security Verification Matrix (Executed on Disposable PostgreSQL `16.16`)

| Check Area | Test Executed on Live PG `16.16` | Observed Live Result | Status |
|---|---|---|---|
| **Fail-closed when `app.current_tenant_id` is unset** | Seeded 2 active tenants (`TENANT_A`, `TENANT_B`) + suppliers (`SUP-A1`, `SUP-B1`). Executed `SET LOCAL ROLE scc_app` without setting `app.current_tenant_id`; queried `contract.contracts` and `supplier.suppliers`. | `contracts_visible = 0`, `suppliers_visible = 0` | **PASS** |
| **Tenant-context isolation (`scc_app`)** | Under `SET LOCAL ROLE scc_app`: set `app.current_tenant_id = TENANT_A` → queried `supplier.suppliers`; then switched to `TENANT_B` → queried `supplier.suppliers`. | `TENANT_A` saw strictly `['SUP-A1']`; `TENANT_B` saw strictly `['SUP-B1']`. Zero cross-tenant bleed. | **PASS** |
| **Runtime role least-privilege write denial (`scc_app`)** | Under `SET LOCAL ROLE scc_app` with active tenant context, attempted `DELETE FROM supplier.suppliers WHERE id = :sb`. | Raised `psycopg.errors.InsufficientPrivilege: permission denied for table suppliers` (`42501`). | **PASS** |
| **RLS enabled & forced enforcement** | Inspected `pg_class.relrowsecurity` and `pg_class.relforcerowsecurity` across all 150 tables. | `148/148` tenant-scoped tables have BOTH `relrowsecurity = true` AND `relforcerowsecurity = true` (`0` enabled-but-unforced tables). `148` tenant isolation policies active. | **PASS** |
| **Append-only trigger enforcement** | Seeded a row in `platform.audit_events` and attempted `UPDATE` and `DELETE` as table owner `postgres` (with tenant context set). | **Both blocked:** `UPDATE` raised `RaiseException: Table platform.audit_events is append-only; UPDATE is not permitted`; `DELETE` raised `RaiseException: Table platform.audit_events is append-only; DELETE is not permitted`. All 4 append-only triggers verified present. | **PASS** |
| **Privileged role separation (`scc_app`)** | Inspected `pg_roles` and `pg_auth_members` for `scc_app`. | `rolsuper = false`, `rolinherit = false`, `rolcreaterole = false`, `rolcreatedb = false`, `rolcanlogin = true`, `rolbypassrls = false`, `member_of = []` (zero membership in `postgres` or `pg_database_owner`). | **PASS** |
| **Default privileges inspection** | Inspected `pg_default_acl`. | 13 domain schemas have `{scc_app=r/postgres}` from MockEnv `007_runtime_role_and_sim_state.sql` (exact match with PG 18.7; see §2 below for SCC remediation requirement). | **RECORDED** |

---

## 2. Known Security Finding Recorded Separately — `SEC-30B-01` (NOT Resolved by PG16 Compatibility)

> **CRITICAL GOVERNANCE DISTINCTION:** Passing PostgreSQL 16 compatibility verification does **NOT** resolve `SEC-30B-01`.

- **Finding Reproduced Live on PostgreSQL `16.16`:**
  - `tenants_seeded = 2` (`TENANT_A`, `TENANT_B`).
  - Under `SET LOCAL ROLE scc_app` with `app.current_tenant_id` unset, `SELECT count(*) FROM platform.tenants` returned **`2`** (both tenants visible without tenant context).
  - Additionally, `pg_default_acl` contains `{scc_app=r/postgres}` on schema `platform`.
- **Why It Remains Open Until `WP-30C`:**
  - MockEnv SQL `007_runtime_role_and_sim_state.sql` was intentionally executed **unmodified** in WP-30B-04.
  - Implementing the approved **Modified Option A** tenant-root security architecture (`WP30B03_TENANT_BOOTSTRAP_FINAL_SECURITY_DESIGN.md` — revoking direct `scc_app` `SELECT` on `platform.tenants`, removing blanket `platform` default privileges, creating dedicated minimally privileged non-superuser role `scc_tenant_resolver_owner`, and routing bootstrap through `platform.resolve_*` `SECURITY DEFINER` functions with `SET search_path = pg_catalog, platform`) remains a **mandatory separate SCC implementation requirement in `WP-30C`** and must pass all 15 tests (`TSEC-01`–`TSEC-15`) before cutover.
