# WP-30B-02 — Tenant Bootstrap & Authentication Flow Specification

**Document ID:** `WP30B02-AUTH-FLOW`
**Inspected SCC Source Evidence:** `backend/app/api/v1/auth.py:L29-L160`, `backend/app/core/security.py:L253-L477`

---

## 1. Current SCC Authentication & Tenant-Resolution Flow (Verified in Source)

1. **Pre-Auth Rate Limit (`auth.py:L35-L57`):** `check_login_rate_limit(db, email, client_ip)` queries `public.login_attempts` (non-RLS operational table).
2. **Pre-Auth User Lookup (`auth.py:L59-L65`):** Currently sets `set_rls_bypass(db, True)` to query `User` by normalized email (`email_norm`), then resets `set_rls_bypass(db, False)`.
3. **Credential Verification (`auth.py:L66-L87`):** Verifies `user.is_active` and bcrypt `verify_password(payload.password, user.password_hash)`. Returns generic `401 INVALID_CREDENTIALS` on any failure (prevents user/tenant enumeration).
4. **Tenant Context & JWT Issuance (`auth.py:L88-L122`):** Calls `set_rls_org_context(db, user.organization_id)`, records `LoginAttempt`, mints signed JWT containing `sub` (`user.id`), `org_id` (`user.organization_id`), `jti`, and `exp`, and writes `USER_LOGIN` to `public.audit_logs`.
5. **Per-Request Validation (`security.py:L291-L360`):** `get_current_user()` decodes signed JWT, calls `set_rls_org_context(db, home_org_id)`, checks `revoked_tokens`, verifies `User` is active & belongs to `home_org_id`.
6. **Platform Admin Cross-Tenant Access (`security.py:L410-L463`):** Strictly restricted to `PLATFORM_ADMIN` with mandatory `X-Cross-Tenant-Reason` (`>= 10` chars), validated against target org, and audited via **dual-organization** `public.audit_logs` rows.

---

## 2. Target V4 Unified Auth & Tenant Bootstrap Flow (Under `ODD-01` + `SEC-30B-01` Option A)

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI Auth / Security
    participant Fn as platform.resolve_* (SECURITY DEFINER)
    participant PG as PostgreSQL (21 Schemas, FORCE RLS)

    Client->>API: POST /api/v1/auth/login (email, password)
    API->>PG: check_login_rate_limit(email, ip)
    API->>Fn: resolve_login_principal(email_norm) [NO rls_bypass!]
    Fn-->>API: {user_id, tenant_id, password_hash, role, is_active} (or 0 rows)
    API->>API: bcrypt verify_password() -> fail-closed 401 on mismatch
    API->>PG: SET LOCAL app.current_tenant_id = :tenant_id
    API->>PG: INSERT public.audit_logs (USER_LOGIN) + COMMIT
    API-->>Client: Signed JWT {sub: user_id, tenant_id, jti, exp}

    Client->>API: Authenticated Request (Bearer JWT)
    API->>API: Verify JWT signature & claims (sub, tenant_id, jti)
    API->>PG: SET LOCAL app.current_tenant_id = :tenant_id
    API->>PG: Check revoked_tokens + active user (under FORCE RLS)
    API->>PG: Execute domain query (transaction-local RLS isolated)
    API->>PG: COMMIT/ROLLBACK (SET LOCAL auto-cleared before pool return)
```

---

## 3. Background Workers & Connection-Pool Isolation

- **Connection Pooling:** `SET LOCAL app.current_tenant_id = :tid` is strictly transaction-scoped; PostgreSQL automatically resets it on `COMMIT` or `ROLLBACK`. `backend/app/core/database.py` additionally calls `clear_rls_context()` on session teardown as defense-in-depth.
- **Background Workers (`0012` Ingestion Queue):** Worker jobs store explicit `tenant_id` (`organization_id`) on `ingestion_jobs`. Each claimed job starts a fresh transaction, executes `SET LOCAL app.current_tenant_id = :job_tenant_id` under `scc_app`, and verifies R-01 worker lease fencing inside that exact tenant scope.
- **Zero Email-Domain Heuristics:** Tenant identity is NEVER inferred from email domains — always resolved strictly from verified database user-to-tenant membership (`platform.users.tenant_id`).
