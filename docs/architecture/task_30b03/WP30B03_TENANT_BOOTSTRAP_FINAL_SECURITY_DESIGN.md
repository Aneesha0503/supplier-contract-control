# WP-30B-03 — Tenant Bootstrap Final Security Design (Modified Option A)

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30B-03 — Final Security Design Approval & PostgreSQL 16 Verification Readiness  
**Status:** FINAL DESIGN SPECIFICATION ONLY — **NOT CREATED / NOT APPLIED TO ANY DATABASE**  
**Finding Resolved (Design):** `SEC-30B-01` (Unrestricted `scc_app` `SELECT` on non-RLS `platform.tenants`)

---

## 1. Security Objective & Architectural Principle

In `MockEnv_SCC` (`007_runtime_role_and_sim_state.sql`), `platform.tenants` is intentionally a non-RLS root table, and `007` grants blanket `SELECT, INSERT, UPDATE` on `ALL TABLES IN SCHEMA platform` (plus `ALTER DEFAULT PRIVILEGES`) to `scc_app`. In a multi-tenant production SCC deployment, allowing the runtime application role (`scc_app`) to execute `SELECT * FROM platform.tenants` directly enables **cross-tenant enumeration** of every customer tenant UUID, code, legal name, and lifecycle status if any SQL injection, ORM bug, or missing filter occurs.

**Selected Resolution — Modified Option A:**
1. **Preserve MockEnv's canonical `platform.tenants` physical table definition** (exact columns, types, PK, constraints) and **preserve its non-RLS convention**.
2. **Revoke direct runtime access** (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) on `platform.tenants` from `scc_app` and `PUBLIC`, and **remove blanket `ALTER DEFAULT PRIVILEGES` on schema `platform`**.
3. **Establish a dedicated, minimally privileged function-owner role (`scc_tenant_resolver_owner`)** — explicitly **NOT** the `postgres` superuser — to own the narrowly scoped `SECURITY DEFINER` tenant-resolution functions.
4. **Enforce verified identity + authoritative membership resolution** with minimal returned fields, fixed safe `search_path`, explicit schema-qualified object references, restricted `EXECUTE` grants, fail-closed error handling, and immutable auditability.
5. **Use `SET LOCAL app.current_tenant_id = '<uuid>'`** for all normal tenant-scoped transactions immediately after resolution.

---

## 2. Dedicated Minimally Privileged Owner Role Specification

> **Upgrade from WP-30B-02:** Unlike WP-30B-02's initial draft (which owned the resolver by `postgres`), Modified Option A **strictly prohibits** using the PostgreSQL superuser (`postgres`) as the `SECURITY DEFINER` owner. If a logic bug ever existed in the resolver, a non-superuser owner limits blast radius to strictly `SELECT` on two columns of `platform.tenants` and `platform.users` — zero write privileges, zero DDL privileges, zero access to business tables (`contract.*`, `finance.*`, `evidence.*`, etc.), and zero `BYPASSRLS` beyond what is explicitly scoped.

### Role Definition (Design Specification Only — Do Not Execute in WP-30B-03)

```sql
-- Dedicated non-login, non-superuser owner role for tenant bootstrap resolution ONLY
CREATE ROLE scc_tenant_resolver_owner
    NOLOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOINHERIT
    NOREPLICATION
    NOBYPASSRLS;
```

### Exact Privilege Boundary of `scc_tenant_resolver_owner`

| Object | Privilege Granted | Rationale |
|---|---|---|
| Schema `platform` | `USAGE` | Required to reference `platform.tenants` and `platform.users` |
| `platform.tenants` | `SELECT (id, tenant_code, status)` | Column-level least privilege; cannot read billing/settings/extra metadata or mutate tenants |
| `platform.users` | `SELECT (id, tenant_id, email_norm, password_hash, role, is_active, locked_until, failed_login_count)` | Strictly required to verify credentials/identity and authoritative tenant membership during login/JWT validation |
| `platform.users` RLS Policy | Scoped `SELECT` policy for `scc_tenant_resolver_owner` (see §2.1) | Because `scc_tenant_resolver_owner` has `NOBYPASSRLS`, it needs an explicit read-only RLS policy on `platform.users` (or targeted pre-auth lookup policy) rather than global `BYPASSRLS` |
| All other 226 tables | **NONE (explicitly denied)** | Zero access to contracts, obligations, finance, audit logs, or any business data |
| `INSERT / UPDATE / DELETE / TRUNCATE` | **NONE** | Strictly read-only role; cannot alter any row in any table |
| Role memberships | **NONE** (`scc_app` is NOT a member of `scc_tenant_resolver_owner`; `scc_tenant_resolver_owner` is NOT a member of `postgres` or `pg_database_owner`) | Prevents privilege inheritance or escalation |

#### 2.1 Why `NOBYPASSRLS` + Scoped Policy Beats Superuser / `BYPASSRLS`
- `platform.tenants` has no RLS, so `SELECT (id, tenant_code, status)` on `platform.tenants` works directly for `scc_tenant_resolver_owner`.
- `platform.users` has `ENABLE + FORCE ROW LEVEL SECURITY` on `tenant_id = public.app_current_tenant_id()`. Because `scc_tenant_resolver_owner` is `NOBYPASSRLS`, `platform.users` defines a narrow `FOR SELECT TO scc_tenant_resolver_owner USING (true)` policy (read-only, strictly inside the `SECURITY DEFINER` function body which enforces exact `email_norm` or `(user_id, tenant_id)` predicate and `LIMIT 1`). Even if `scc_tenant_resolver_owner` were somehow compromised, it cannot read or bypass RLS on any of the other 225 tenant-scoped tables!

---

## 3. Narrowly Scoped `SECURITY DEFINER` Resolver Functions (Specification Only)

SCC requires exactly **two** narrowly scoped read-only bootstrap functions in schema `platform`, matching the two legitimate authentication boundaries identified in `WP30B03_AUTHENTICATION_COMPATIBILITY_REVIEW.md`:

### Function 1: `platform.resolve_login_principal(p_email_norm TEXT)`
**Purpose:** Pre-authentication login lookup (replaces pre-auth `set_rls_bypass(db, True)` in `backend/app/api/v1/auth.py:L39-L64`).  
**Caller:** `scc_app` ONLY during `POST /api/v1/auth/login` (and rate-limit check).  
**Input:** Normalized email address (`lower(trim(email))`). Never accepts an arbitrary `tenant_id`.  
**Behavior:**
- Rejects `NULL` or empty input (`RETURN;` — 0 rows, fail-closed).
- Looks up active/existing principal in `platform.users` joined to `platform.tenants` where `u.email_norm = lower(btrim(p_email_norm))` AND `t.status = 'active'`.
- Returns **at most 1 row** (`LIMIT 1`) with minimal authentication fields: `(user_id UUID, tenant_id UUID, tenant_code TEXT, tenant_status TEXT, password_hash TEXT, role TEXT, is_active BOOLEAN)`.
- Never leaks whether an email exists vs. belongs to a suspended tenant: both return 0 rows and the API returns identical `HTTP 401 INVALID_CREDENTIALS`.

```sql
-- DESIGN SPECIFICATION ONLY — DO NOT EXECUTE IN WP-30B-03
CREATE OR REPLACE FUNCTION platform.resolve_login_principal(p_email_norm TEXT)
RETURNS TABLE (
    user_id        UUID,
    tenant_id      UUID,
    tenant_code    TEXT,
    tenant_status  TEXT,
    password_hash  TEXT,
    role           TEXT,
    is_active      BOOLEAN
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, platform
AS $$
BEGIN
    IF p_email_norm IS NULL OR length(btrim(p_email_norm)) = 0 THEN
        RETURN;
    END IF;

    RETURN QUERY
    SELECT
        u.id            AS user_id,
        t.id            AS tenant_id,
        t.tenant_code   AS tenant_code,
        t.status        AS tenant_status,
        u.password_hash AS password_hash,
        u.role          AS role,
        u.is_active     AS is_active
    FROM platform.users u
    INNER JOIN platform.tenants t
        ON t.id = u.tenant_id
    WHERE u.email_norm = lower(btrim(p_email_norm))
      AND t.status = 'active'
    LIMIT 1;
END;
$$;

ALTER FUNCTION platform.resolve_login_principal(TEXT) OWNER TO scc_tenant_resolver_owner;
REVOKE ALL ON FUNCTION platform.resolve_login_principal(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION platform.resolve_login_principal(TEXT) TO scc_app;
```

### Function 2: `platform.resolve_tenant_for_authenticated_user(p_user_id UUID, p_claimed_tenant_id UUID)`
**Purpose:** Post-JWT verification & `/auth/me` tenant metadata lookup (replaces direct `SELECT` on `organizations`/`platform.tenants` in `auth.py:L183` and `security.py` request bootstrap).  
**Caller:** `scc_app` ONLY after the backend has cryptographically verified the JWT signature (`HS256`/`RS256`), expiry (`exp`), and `revoked_tokens` table check.  
**Input:** Cryptographically verified `sub` (`p_user_id`) and `org_id`/`tenant_id` claim (`p_claimed_tenant_id`) extracted from the verified JWT — **never** an unverified query parameter or arbitrary caller-supplied header!  
**Behavior:**
- Rejects `NULL` inputs (`RETURN;` — 0 rows, fail-closed).
- Authoritatively verifies that `p_user_id` exists in `platform.users`, is `is_active = TRUE`, belongs to `p_claimed_tenant_id` (`u.tenant_id = p_claimed_tenant_id`), AND `platform.tenants.status = 'active'`.
- Returns **minimal response fields ONLY**: `(tenant_id UUID, tenant_code TEXT, tenant_status TEXT, user_role TEXT)`.
- If the caller supplies another tenant's UUID (`Tenant B`) with a `Tenant A` user ID, the join condition `u.tenant_id = p_claimed_tenant_id` returns **0 rows**, and the backend fails closed with `HTTP 401/403`.

```sql
-- DESIGN SPECIFICATION ONLY — DO NOT EXECUTE IN WP-30B-03
CREATE OR REPLACE FUNCTION platform.resolve_tenant_for_authenticated_user(
    p_user_id          UUID,
    p_claimed_tenant_id UUID
)
RETURNS TABLE (
    tenant_id      UUID,
    tenant_code    TEXT,
    tenant_status  TEXT,
    user_role      TEXT
)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, platform
AS $$
BEGIN
    IF p_user_id IS NULL OR p_claimed_tenant_id IS NULL THEN
        RETURN;
    END IF;

    RETURN QUERY
    SELECT
        t.id           AS tenant_id,
        t.tenant_code  AS tenant_code,
        t.status       AS tenant_status,
        u.role         AS user_role
    FROM platform.users u
    INNER JOIN platform.tenants t
        ON t.id = u.tenant_id
    WHERE u.id = p_user_id
      AND u.tenant_id = p_claimed_tenant_id
      AND u.is_active = TRUE
      AND t.status = 'active'
    LIMIT 1;
END;
$$;

ALTER FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) OWNER TO scc_tenant_resolver_owner;
REVOKE ALL ON FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID) TO scc_app;
```

---

## 4. Security Properties Verification Checklist

| Requirement (WP-30B-03 §1) | How Modified Option A Satisfies It |
|---|---|
| **Dedicated minimally privileged owner** | Owned by `scc_tenant_resolver_owner` (`NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS`). Zero superuser ownership. |
| **Fixed safe `search_path`** | `SET search_path = pg_catalog, platform` pinned in function definition (`pg_proc.proconfig`). `public` and `pg_temp` are excluded, eliminating search-path / temp-table hijacking. |
| **Explicit schema-qualified references** | Every table reference uses explicit `platform.users` and `platform.tenants`. |
| **Restricted `EXECUTE` grants** | `REVOKE ALL FROM PUBLIC; GRANT EXECUTE TO scc_app;` — no `PUBLIC` execute permission. |
| **Verified identity & authoritative membership** | `resolve_tenant_for_authenticated_user` requires both JWT-verified `user_id` and `tenant_id` to match an active row in `platform.users` joined to an active `platform.tenants` row. |
| **Minimal response fields** | Returns only `(tenant_id, tenant_code, tenant_status, user_role)` — never returns full tenant lists, internal secrets, or cross-tenant metadata. |
| **Fail-closed error handling** | `NULL`, empty, inactive user, suspended tenant, or mismatched `(user_id, tenant_id)` all return **0 rows**; backend raises `401/403` and leaves `app.current_tenant_id` unset (so all 148+ RLS tables return 0 rows and reject writes with `42501`). |
| **Auditability** | Every failed login, rate-limit trigger, invalid membership attempt, and `PLATFORM_ADMIN` cross-tenant access writes an immutable row to append-only `public.audit_logs` (or `platform.login_attempts`). |
| **No arbitrary cross-tenant lookup** | `scc_app` has `REVOKE ALL ON platform.tenants`; neither function accepts a bare `tenant_id` without a matching active `user_id`. |

---

## 5. `PLATFORM_ADMIN` Audited Cross-Tenant Access & Background Workers

1. **`PLATFORM_ADMIN` Cross-Tenant Operations:**
   - Authenticated via verified JWT (`role == 'PLATFORM_ADMIN'`), verified against home tenant via `resolve_tenant_for_authenticated_user(actor.id, actor.home_tenant_id)`.
   - Cross-tenant targeting requires explicit `X-Target-Organization-Id` **and** `X-Cross-Tenant-Reason` (`len >= 10` chars; otherwise `400 CROSS_TENANT_REASON_REQUIRED`).
   - Target tenant existence is validated via a separate admin-only function `platform.resolve_tenant_for_platform_admin(p_actor_user_id UUID, p_target_tenant_id UUID)` that verifies `u.role = 'PLATFORM_ADMIN' AND u.is_active = TRUE` inside the database before returning minimal target tenant metadata — eliminating arbitrary cross-tenant lookup even if an application bug bypassed the role check!
   - Dual-tenant audit rows are written to append-only `public.audit_logs` (both home tenant and target tenant) before executing the target-scoped transaction under `SET LOCAL app.current_tenant_id = target_tenant_id`.
2. **Background Workers (`IngestionWorkerOrchestrator` / Connectors):**
   - Workers never enumerate `platform.tenants` arbitrarily. They claim tenant-tagged jobs from `integration.ingestion_jobs` using `R-01` lease fencing and immediately bind `SET LOCAL app.current_tenant_id = job.tenant_id` for the transaction scope.
   - Connection pool checkin (`backend/app/core/database.py`) unconditionally executes `RESET app.current_tenant_id` (and removes `app.rls_bypass` once retired) so pooled connections never leak tenant state across requests or jobs.

---

## 6. Required Privilege Revocations in `WP-30C` (Target State)

When `WP-30C` is separately authorized, the consolidated privilege policy (`backend/app/core/db_privileges.py`) must enforce:
1. `REVOKE ALL ON platform.tenants FROM PUBLIC, scc_app;`
2. `ALTER DEFAULT PRIVILEGES IN SCHEMA platform REVOKE ALL ON TABLES FROM scc_app;` (eliminate MockEnv `007`'s blanket default grant on `platform`).
3. Explicit per-table classification of all 228 tables in `db_privileges.py` (`SELECT`/`INSERT`/`UPDATE` only where required; `DELETE` prohibited on append-only/governed tables).
4. `GRANT EXECUTE` on `platform.resolve_login_principal`, `platform.resolve_tenant_for_authenticated_user`, and `platform.resolve_tenant_for_platform_admin` strictly to `scc_app` (revoked from `PUBLIC`).
