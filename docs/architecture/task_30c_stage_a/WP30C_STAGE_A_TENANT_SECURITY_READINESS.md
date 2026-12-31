# WP-30C Stage A — Tenant-Root Security & TSEC Readiness Assessment

**Evidence Tag:** Live role/grant checks `Verified by live inspection`; codebase call sites & TSEC inventory `Verified from repository source`

---

## 1. Modified Option A Implementation Prerequisites (`SEC-30B-01`)

| Prerequisite | Current State | Evidence Tag | Stage B Implementation Requirement |
|---|---|---|---|
| **Dedicated non-superuser role `scc_tenant_resolver_owner`** | Does **not** exist in PostgreSQL yet (`scc_lifecycle_owner` exists as non-login non-superuser precedent) | `Verified by live inspection` | Create `NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS` role; grant `USAGE` on `platform` + column-level `SELECT` ONLY on `platform.tenants` & `platform.users` |
| **Canonical `platform.tenants` table** | Not yet created in SCC (`public.organizations` currently holds 2 rows, non-RLS, `scc_app` has `SELECT/INSERT/UPDATE`) | `Verified by live inspection` | Create MockEnv-exact `platform.tenants` (non-RLS), backfill 1:1 from `public.organizations`, and `REVOKE ALL ON platform.tenants FROM PUBLIC, scc_app` |
| **Narrow `SECURITY DEFINER` resolvers** | Not created yet (`platform.resolve_login_principal`, `platform.resolve_tenant_for_authenticated_user`, `platform.resolve_tenant_for_platform_admin`) | `Verified by live inspection` | Owned by `scc_tenant_resolver_owner`, fixed `SET search_path = pg_catalog, platform`, schema-qualified refs, `REVOKE ALL FROM PUBLIC; GRANT EXECUTE TO scc_app` |
| **Canonical GUC `app.current_tenant_id`** | `0` backend files use `app.current_tenant_id`; `5` files use `app.current_org_id` (`database.py`, `v4_contracts.py`, `v4_operations.py`, `v4_suppliers.py`, `postgres_store.py`) | `Verified from repository source` | Cut over `set_tenant_context()` & all 5 files + RLS policies to `SET LOCAL app.current_tenant_id` (`PO-03-V4` / `ODD-01`) |
| **Complete `set_rls_bypass` Removal Audit** | **9 files discovered** (see §2 below — 6 beyond `auth.py`/`security.py`/`database.py`!) | `Verified from repository source` | Audit & migrate ALL 9 call sites before retiring `app.rls_bypass` |

---

## 2. All 9 `set_rls_bypass` Call Sites Discovered (`Verified from repository source`)

| # | File Path | Category | Stage B / Wave 7 Action |
|---:|---|---|---|
| 1 | `backend/app/core/database.py` | Helper definition & pool checkin reset | Retain `RESET app.current_tenant_id`; retire `set_rls_bypass` only after call sites #2–#9 are migrated |
| 2 | `backend/app/api/v1/auth.py` (`L39-L64`) | Pre-auth login & rate-limit lookup | Replace with `platform.resolve_login_principal(email_norm)` in Stage B |
| 3 | `backend/app/core/security.py` (`L435-L462`) | `PLATFORM_ADMIN` dual-org audit write | Replace with `platform.resolve_tenant_for_platform_admin` + two scoped `SET LOCAL app.current_tenant_id` writes in Stage B |
| 4 | `backend/app/seed.py` | Dev/demo seed script | Run under `postgres` / explicit per-tenant `SET LOCAL app.current_tenant_id` (never runtime `scc_app` bypass) |
| 5 | `backend/app/modules/assurance/evidence_loader.py` | Assurance evidence loading | **NEWLY DISCOVERED:** Inspect why bypass is used; replace with explicit `SET LOCAL app.current_tenant_id` before removing `app.rls_bypass` |
| 6 | `backend/app/modules/assurance/result_repository.py` | Assurance result persistence | **NEWLY DISCOVERED:** Replace with explicit tenant-scoped session context |
| 7 | `backend/app/modules/assurance/services/engine.py` | Services assurance engine | **NEWLY DISCOVERED:** Replace with explicit tenant-scoped session context |
| 8 | `backend/app/modules/assurance/services/evidence_loader.py` | Services evidence loader | **NEWLY DISCOVERED:** Replace with explicit tenant-scoped session context |
| 9 | `backend/app/modules/assurance/services/result_repository.py` | Services result repository | **NEWLY DISCOVERED:** Replace with explicit tenant-scoped session context |

---

## 3. 15 TSEC Test Cases Review (`TSEC-01`–`TSEC-15`)

All 15 test cases defined in `docs/architecture/task_30b03/WP30B03_TENANT_SECURITY_TEST_READINESS.csv` are currently **`Not verified` (`DESIGNED_NOT_EXECUTED`)** against the SCC target schema:
- **Bootstrap & Auth (`TSEC-01`–`TSEC-06`):** Unauthenticated rejection, valid login/JWT resolution, invalid identity anti-enumeration, orphaned/suspended tenant fail-closed, multi-tenant explicit membership, arbitrary `tenant_id` lookup rejection.
- **Isolation & Pool/Worker Hygiene (`TSEC-07`–`TSEC-11`):** Tenant A→B cross-tenant isolation, unset GUC fail-closed, malformed/invalid GUC safety, SQLAlchemy `pool_size=1` connection reuse without context carryover, background worker per-job tenant context + R-01 fencing.
- **Admin & Privilege Hardening (`TSEC-12`–`TSEC-15`):** `PLATFORM_ADMIN` reason + dual-org `public.audit_logs` audit, `scc_tenant_resolver_owner` non-superuser & `pg_temp` search-path hijacking immunity, `42501` denial on direct `scc_app` `SELECT FROM platform.tenants`, zero default-privilege or role-membership escalation on future tables.

**Stage B Gate:** `15/15` TSEC tests must execute and pass on **both** disposable PostgreSQL 16 and PostgreSQL 18 before Stage B can close.
