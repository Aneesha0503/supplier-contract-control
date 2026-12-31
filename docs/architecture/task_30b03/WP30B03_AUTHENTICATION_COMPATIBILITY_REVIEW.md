# WP-30B-03 — Authentication Compatibility Review

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30B-03 — Final Security Design Approval & PostgreSQL 16 Verification Readiness  
**Status:** READ-ONLY CODE AUDIT COMPLETED (Zero Code Modified)  
**Verified Baseline:** `HEAD = d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`

---

## 1. Executive Conclusion

**COMPATIBLE WITH SEQUENCED `WP-30C` REFACTORING.**  
SCC's existing authentication, session, JWT, token revocation, and `PLATFORM_ADMIN` architecture (`auth.py`, `security.py`, `database.py`) **can cleanly support Modified Option A** without breaking login, token verification, tenant switching, or audited admin cross-tenant access.

However, this read-only audit identified **three exact code dependencies** that must be migrated together in `WP-30C` before revoking direct `platform.tenants` access and retiring pre-auth `set_rls_bypass(db, True)`:
1. **Pre-auth `set_rls_bypass(db, True)` in `auth.py:L39-L64`** (2 call sites: rate-limit audit lookup and email login lookup).
2. **Direct `Organization` queries in `auth.py:L183` (`/auth/me`) and `auth.py:L212` (`/admin/organizations`)** (hidden dependency that would fail once `organizations` is superseded by `platform.tenants` + `organisation.organisations`).
3. **`PLATFORM_ADMIN` dual-org audit write in `security.py:L435-L462`** (1 call site using `set_rls_bypass(db, True)` to write `public.audit_logs` across home and target orgs).

---

## 2. Complete Inventory of `set_rls_bypass` & Tenant Bootstrap Code Paths

Every occurrence of `set_rls_bypass` and tenant bootstrap logic across `backend/app/` was audited directly from source:

| # | File & Lines | Current Behavior | Compatibility with Modified Option A | Required `WP-30C` Action |
|---|---|---|---|---|
| **1** | `backend/app/api/v1/auth.py:L39-L56` | On login rate-limit trigger (`_check_rate_limit`), calls `set_rls_bypass(db, True)` to query `User` by `email_norm` so it can write a tenant-attributed `AuditLog` (`LOGIN_RATE_LIMITED`). | **SAFE TO REMOVE** | Replace `set_rls_bypass` + `select(User)` with `SELECT * FROM platform.resolve_login_principal(:email_norm)`. If a row is returned, bind `SET LOCAL app.current_tenant_id = row.tenant_id` and write the rate-limit audit log normally without bypass. |
| **2** | `backend/app/api/v1/auth.py:L60-L64` | During `POST /api/v1/auth/login`, calls `set_rls_bypass(db, True)` to look up `User` by `email_norm`, verifies bcrypt password hash, then calls `set_rls_bypass(db, False)` and `set_tenant_context(db, str(user.organization_id))`. | **SAFE TO REMOVE** | Replace `set_rls_bypass` + `select(User)` with `SELECT * FROM platform.resolve_login_principal(:email_norm)`. Verify password hash in Python, then immediately bind `SET LOCAL app.current_tenant_id = row.tenant_id` for token issuance and `LOGIN_SUCCESS`/`LOGIN_FAILED` audit logging. |
| **3** | `backend/app/core/security.py:L435-L462` | `PLATFORM_ADMIN` cross-tenant access: validates `X-Cross-Tenant-Reason` (`>= 10` chars), then uses `set_rls_bypass(db, True)` to write dual-tenant rows into `public.audit_logs` (home org + target org) before switching context to target org. | **REQUIRES TARGETED REPLACEMENT** | Validate target tenant existence and actor's `PLATFORM_ADMIN` status via `platform.resolve_tenant_for_platform_admin(actor.id, target_tenant_id)`. Write home-org audit row under `SET LOCAL app.current_tenant_id = home_tenant_id` and target-org audit row under `SET LOCAL app.current_tenant_id = target_tenant_id` (two scoped `SET LOCAL` statements), eliminating `set_rls_bypass` completely! |
| **4** | `backend/app/core/database.py:L19-L26, L80, L153-L162` | Defines `set_tenant_context()` (currently `app.current_org_id`), `set_rls_bypass()` (`app.rls_bypass`), and SQLAlchemy connection-pool `checkin` listener resetting both GUCs. | **COMPATIBLE** | Cut over `set_tenant_context()` to `SET LOCAL app.current_tenant_id` (`ODD-01`). Retain pool-checkin `RESET app.current_tenant_id` unconditionally. Remove `set_rls_bypass()` once call sites #1, #2, #3 are migrated. |

---

## 3. Hidden Dependencies & Post-Auth Endpoints Audited

| Endpoint / Flow | File & Lines | Current Implementation | Impact Under Modified Option A | `WP-30C` Migration Requirement |
|---|---|---|---|---|
| **`GET /api/v1/auth/me`** | `backend/app/api/v1/auth.py:L181-L203` | Calls `select(Organization).where(Organization.id == current_user.organization_id)` after JWT auth. | Would hit `42501 permission denied` if redirected naively to `platform.tenants`. | Resolve minimal tenant header (`tenant_id`, `tenant_code`, `tenant_status`) via `platform.resolve_tenant_for_authenticated_user(user.id, user.tenant_id)` and query business org profile from RLS-protected `organisation.organisations` under `app.current_tenant_id`. |
| **`GET /api/v1/admin/organizations`** | `backend/app/api/v1/auth.py:L206-L260` | Lists organizations for `PLATFORM_ADMIN` (or single org for non-admin) by querying `Organization`. | Non-admin path is tenant-scoped; `PLATFORM_ADMIN` listing of all tenants must not grant direct `SELECT` on `platform.tenants` to `scc_app`. | Non-admin path queries RLS-protected `organisation.organisations`. `PLATFORM_ADMIN` tenant directory (if retained) uses an explicit admin-verified `SECURITY DEFINER` function owned by `scc_tenant_resolver_owner` that verifies `u.role = 'PLATFORM_ADMIN' AND u.is_active = TRUE` in DB and emits an immutable `public.audit_logs` record. |
| **JWT Verification & `revoked_tokens`** | `backend/app/core/security.py` | Verifies JWT signature & `exp`, extracts `sub` (`user_id`) and `org_id` (`tenant_id`), checks `revoked_tokens` table, and binds tenant context. | **FULLY COMPATIBLE** | Immediately after JWT signature verification, call `platform.resolve_tenant_for_authenticated_user(jwt.sub, jwt.tenant_id)`. Only if 1 active row is returned, bind `SET LOCAL app.current_tenant_id = row.tenant_id` and perform the RLS-protected `revoked_tokens` check. |
| **Logout / Token Revocation** | `backend/app/api/v1/auth.py` | Inserts `jti` into `revoked_tokens` under authenticated user's tenant context. | **FULLY COMPATIBLE** | Continues unchanged under `SET LOCAL app.current_tenant_id`. |
| **Background Workers** | `backend/app/modules/ingestion_orchestration/` | Claims tenant-scoped jobs with `R-01` lease fencing and executes inside `atomic_batch()` under tenant context. | **FULLY COMPATIBLE** | Switch `set_tenant_context()` GUC from `app.current_org_id` to `app.current_tenant_id` (`ODD-01`). Workers never query `platform.tenants` directly. |

---

## 4. Assessment: Is Removing Pre-Auth `set_rls_bypass(db, True)` Safe?

**YES — 100% safe when sequenced in `WP-30C` as follows:**
1. Create `scc_tenant_resolver_owner` and the narrowly scoped `SECURITY DEFINER` functions (`platform.resolve_login_principal`, `platform.resolve_tenant_for_authenticated_user`, `platform.resolve_tenant_for_platform_admin`).
2. Update `auth.py` (`L39-L64`, `L181-L260`), `security.py` (`L435-L462`), and `database.py` to use the resolver functions and `app.current_tenant_id`.
3. Revoke `SELECT/INSERT/UPDATE/DELETE` on `platform.tenants` from `scc_app` and drop `app.rls_bypass` from RLS policies and `database.py`.
4. Execute the full 15-test security suite (`TSEC-01`–`TSEC-15`) on disposable PostgreSQL to confirm zero regressions in login, JWT validation, logout, pool reuse, worker execution, and `PLATFORM_ADMIN` audited access.
