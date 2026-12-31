# WP-30B-02 — Canonical Tenant-Root Security Architecture (`SEC-30B-01`)

**Document ID:** `WP30B02-TENANT-SEC`
**Recommended Decision:** **OPTION A (PREFERRED) — Preserve MockEnv's Canonical `platform.tenants` Table Definition (Zero RLS Deviation) + Revoke Direct `scc_app` `SELECT` on `platform.tenants` + Enforce Narrowly Scoped Authenticated `SECURITY DEFINER` Tenant Resolution Function**
**Implementation Status:** **DESIGN ONLY — NOT CREATED OR EXECUTED IN WP-30B-02.**

---

## 1. Security Problem Being Solved (`SEC-30B-01`)

In `MockEnv_SCC`:
- `platform.tenants` (`001_platform_org_commercial.sql:L7-L18`) intentionally has `relrowsecurity = false`.
- `007_runtime_role_and_sim_state.sql:L36-L47` executes `GRANT SELECT ON ALL TABLES IN SCHEMA platform, ... TO scc_app;` and `ALTER DEFAULT PRIVILEGES ... GRANT SELECT ON TABLES TO scc_app;`.
- Consequently, any session running as `scc_app` can execute `SELECT * FROM platform.tenants` and enumerate every customer tenant in the multi-tenant database.

---

## 2. Recommended Architecture (Option A — Privileged Revocation + Authenticated `SECURITY DEFINER` Resolver)

### Control 1 — Revoke Direct `platform.tenants` Access from Runtime Role
- `REVOKE ALL ON TABLE platform.tenants FROM PUBLIC, scc_app;`
- Remove blanket `GRANT SELECT ON ALL TABLES IN SCHEMA platform` and `ALTER DEFAULT PRIVILEGES IN SCHEMA platform GRANT SELECT ON TABLES TO scc_app;` in SCC; replace with explicit table-by-table least-privilege grants managed strictly by `backend/app/core/db_privileges.py`.
- Result: Direct `SELECT * FROM platform.tenants` under `scc_app` raises `42501 permission denied for table tenants`, **100% blocking cross-tenant enumeration while keeping `platform.tenants` physically identical to MockEnv.**

### Control 2 — Narrowly Scoped `SECURITY DEFINER` Tenant Resolution Function (Specification Only — NOT Created)
- **Function Name:** `platform.resolve_tenant_for_authenticated_user(p_user_id UUID, p_claimed_tenant_id UUID)` (for post-JWT verification) and `platform.resolve_login_principal(p_email TEXT)` (for pre-JWT bcrypt login — replacing SCC's current `set_rls_bypass(db, True)` in `auth.py:L60`!).
- **Function Owner:** `postgres` (DBA migration owner; `REVOKE ALL ON FUNCTION ... FROM PUBLIC; GRANT EXECUTE ON FUNCTION ... TO scc_app;`).
- **Fixed Safe `search_path`:** `SET search_path = pg_catalog, platform, public` (immune to search_path shadowing).
- **Object Qualification:** Every table and operator inside the function body is fully schema-qualified (`platform.tenants`, `platform.users`, `pg_catalog.lower(...)`).
- **Trusted Input & Anti-Enumeration Guard:**
  - `resolve_login_principal(p_email)` returns ONLY `(user_id, tenant_id, password_hash, is_active, role)` for an exact normalized email match — **never** returns a list of tenants, **never** accepts a caller-supplied `tenant_id`, and returns `0` rows (fail-closed) for unknown/inactive users or non-active tenants (`status <> 'active'`).
  - `resolve_tenant_for_authenticated_user(p_user_id, p_claimed_tenant_id)` verifies the user row exists, is active, AND belongs to `p_claimed_tenant_id`, returning ONLY minimal `{tenant_id, tenant_key, status, default_currency, hq_timezone}`. An arbitrary caller-supplied `p_claimed_tenant_id` without a matching active user membership returns `0` rows (fail-closed).
- **Injection Protection:** Strictly parameterized SQL (`UUID` / `TEXT` typed parameters, zero dynamic `EXECUTE` string concatenation).
- **Audit Logging & Rotation:** Login failures, rate-limit blocks, and Platform Admin cross-tenant resolutions append immutable rows to `public.audit_logs`. Function `EXECUTE` privileges are tracked in `db_privileges.py` and revocable instantly without schema changes.

---

## 3. Comparison vs. Alternative Approach (Option B — Enable + FORCE RLS on `platform.tenants`)

| Criterion | **Option A (RECOMMENDED): Revoke Direct `SELECT` + Authenticated `SECURITY DEFINER` Resolver** | Option B (Alternative): `ENABLE` + `FORCE` RLS on `platform.tenants` (`id = app_current_tenant_id()`) |
|---|---|---|
| **Cross-Tenant Enumeration Prevention** | **100% blocked** (`42501 permission denied` on direct `SELECT`; resolver returns only caller's verified tenant) | **100% blocked** (`0` rows without context), **still requires** a bootstrap `SECURITY DEFINER` function for login! |
| **MockEnv Physical Parity** | **100% EXACT** (`platform.tenants` DDL & RLS flags match MockEnv verbatim) | **DEVIATES** from MockEnv `platform.tenants` (`relrowsecurity` mismatch in parity checks) |
| **Authentication Compatibility** | **Eliminates `set_rls_bypass(db, True)`** in `auth.py:L60` cleanly | Still requires `SECURITY DEFINER` or `rls_bypass` before JWT sets `app.current_tenant_id` |
| **Privilege Management** | Centralized in `db_privileges.py` (`REVOKE ALL` on `platform.tenants` + explicit `GRANT EXECUTE` on resolver) | Adds RLS exception + still needs bootstrap function privileges |
| **Migration & Operational Risk** | **LOW** — pure privilege + function boundary, zero table divergence | **MEDIUM** — introduces physical RLS divergence from MockEnv authority |

**Decision:** **Recommend Option A.** It achieves identical or stronger security (eliminating both direct `platform.tenants` reads AND `set_rls_bypass` during login) while preserving **100% physical parity** with MockEnv's `platform.tenants` definition.
