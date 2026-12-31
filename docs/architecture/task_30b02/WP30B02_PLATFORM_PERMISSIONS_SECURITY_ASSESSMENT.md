# WP-30B-02 — `platform.permissions` Security Assessment

**Document ID:** `WP30B02-PERMS`
**Source Evidence:** `MockEnv_SCC/backend/migrations_v4/sql/001_platform_org_commercial.sql:L68-L74`

---

## 1. Table Definition Inspection
```sql
CREATE TABLE IF NOT EXISTS platform.permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    permission_key TEXT NOT NULL UNIQUE,
    resource TEXT NOT NULL,
    action TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

## 2. Security Evaluation
1. **Is it genuinely global reference data?** **YES.** Every column (`id`, `permission_key`, `resource`, `action`, `created_at`) defines canonical RBAC capability keys shared across all tenants (equivalent to `ROLE_PERMISSIONS` in `backend/app/core/security.py`).
2. **Are any tenant-specific values or sensitive data present?** **NO.** Zero `tenant_id`, zero PII, zero customer-specific data.
3. **Is direct runtime `SELECT` necessary?** **YES** — RBAC authorization checks and `/api/v1/v4/foundation/reference-data` read canonical permission definitions.
4. **Are writes restricted to authorized administrative roles?** Under SCC's `db_privileges.py`, `platform.permissions` MUST be classified as **`READ_ONLY_REFERENCE`** (`SELECT` only for `scc_app`; zero `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`). Only the DBA migration role (`postgres`) may seed or update permission definitions.
5. **Is RLS required?** **NO.** Per Section 6, do NOT add artificial RLS to intentionally global reference tables.
