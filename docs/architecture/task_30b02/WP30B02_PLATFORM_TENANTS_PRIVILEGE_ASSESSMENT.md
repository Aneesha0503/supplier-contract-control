# WP-30B-02 — `platform.tenants` Privilege & Escalation Surface Assessment

**Document ID:** `WP30B02-PRIV`
**Scope:** Complete privilege, ownership, default-privilege, and dependency audit of `platform.tenants`

---

## 1. Privilege Audit (`MockEnv_SCC` Verbatim vs. Target SCC Hardening)

| Privilege Vector | MockEnv `007_runtime_role_and_sim_state.sql` | Security Risk in Multi-Tenant SCC | Target SCC Hardening (`WP-30C`) |
|---|---|---|---|
| **Direct Table Grants** | `GRANT SELECT ON ALL TABLES IN SCHEMA platform ... TO scc_app` (`L36-L39`) | **HIGH (`SEC-30B-01`):** Allows `scc_app` to `SELECT * FROM platform.tenants` and enumerate all tenants | `REVOKE ALL ON TABLE platform.tenants FROM PUBLIC, scc_app;` (zero direct table grants) |
| **Schema-Level Grants** | `GRANT USAGE ON SCHEMA platform ... TO scc_app` (`L31-L34`) | Safe (`USAGE` alone grants no table reads; required to access other RLS-protected `platform.*` tables & `EXECUTE` resolver) | Retain `USAGE` only; `REVOKE CREATE ON SCHEMA platform FROM PUBLIC, scc_app;` |
| **Default Privileges** | `ALTER DEFAULT PRIVILEGES IN SCHEMA platform GRANT SELECT ON TABLES TO scc_app` (`L44-L47`) | **MEDIUM:** Any future non-RLS platform table created by migrator would automatically be readable by `scc_app` | **Remove blanket `ALTER DEFAULT PRIVILEGES`** in SCC; all grants must be explicit in `backend/app/core/db_privileges.py` |
| **Role Memberships & Attributes** | `scc_app`: `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS` (`L24`) | **STRONG** — non-superuser, cannot bypass RLS, cannot inherit owner privileges | Preserve exact role attributes; assert `scc_app` is NOT a member of `pg_database_owner` or `postgres` |
| **Table & Function Ownership** | Owned by `postgres` (DBA migrator role) | **STRONG** | Keep all `228` tables and `SECURITY DEFINER` resolver owned by `postgres` |
| **Application / Worker Dependencies** | MockEnv source APIs read `platform.tenants` directly | SCC `v4_foundation.py` (`GET /hierarchy`) and `security.py` (`PLATFORM_ADMIN` cross-tenant check) read tenant metadata | Route both through `platform.resolve_tenant_for_authenticated_user()` / `platform.verify_target_tenant_for_admin()` |
