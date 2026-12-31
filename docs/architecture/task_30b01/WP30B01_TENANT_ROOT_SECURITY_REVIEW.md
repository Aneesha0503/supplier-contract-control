# WP-30B-01 — Tenant-Root Security Review (`platform.tenants` & `platform.permissions`)

**Document ID:** `WP30B01-SEC`
**Gate:** `GATE-30C-05`
**Verdict:** **`CONDITIONAL — SECURITY REMEDIATION REQUIRED ON platform.tenants BEFORE WP-30C`**

---

## 1. Independent Security Inspection of `platform.tenants`

- **Source Evidence:** `MockEnv_SCC/backend/migrations_v4/sql/001_platform_org_commercial.sql:L7-L18` and `007_runtime_role_and_sim_state.sql:L36-L39`.
- **Columns:** `id`, `tenant_key`, `name`, `status`, `residency_policy_id`, `default_currency`, `default_language`, `hq_timezone`, `created_at`, `updated_at`.
- **RLS Status:** `relrowsecurity = false` (**NO RLS enabled or forced**).
- **Runtime Role Grants (`007_runtime_role_and_sim_state.sql:L36-L39`):** `GRANT SELECT ON ALL TABLES IN SCHEMA platform, ... TO scc_app;` grants `scc_app` unrestricted `SELECT` on `platform.tenants`.
- **CRITICAL SECURITY FINDING (`SEC-30B-01` — Cross-Tenant Enumeration Exposure):**
  - Because `platform.tenants` has **no RLS** AND `scc_app` has direct `SELECT` on `platform.tenants`, **any query running under `scc_app` can read every tenant row in the multi-tenant database** (`tenant_key`, `name`, `status`, `hq_timezone`), even when `app.current_tenant_id` is unset or set to a different tenant!
  - In MockEnv (synthetic demo source), this was tolerated for bootstrap convenience, **but in SCC (multi-tenant enterprise compliance platform), direct cross-tenant enumeration via `scc_app` violates tenant isolation.**
- **Recommended Remediation for `WP-30C` (Requires Separate PO Approval — NOT Applied Here):**
  1. Enable & force RLS on `platform.tenants` in SCC:
     ```sql
     ALTER TABLE platform.tenants ENABLE ROW LEVEL SECURITY;
     ALTER TABLE platform.tenants FORCE ROW LEVEL SECURITY;
     CREATE POLICY tenant_self_isolation ON platform.tenants
       USING (id = public.app_current_tenant_id())
       WITH CHECK (id = public.app_current_tenant_id());
     ```
  2. Restrict unauthenticated/login tenant resolution to a tightly scoped, audited `SECURITY DEFINER` lookup function (returning ONLY `(id, status)` for an exact `tenant_key` match, never listing all tenants) or authenticated JWT `tenant_id` claim.
  3. Preserve the approved 1:1 `public.organizations(id) == platform.tenants(id)` lifecycle binding under DBA/admin provisioning only.

---

## 2. Independent Security Inspection of `platform.permissions`

- **Source Evidence:** `MockEnv_SCC/backend/migrations_v4/sql/001_platform_org_commercial.sql:L68-L74`.
- **Columns:** `id`, `permission_key`, `resource`, `action`, `created_at`.
- **Assessment:**
  - Contains **zero tenant-specific columns or data** — purely global RBAC permission catalog reference data.
  - Read-only `SELECT` for `scc_app` (zero `INSERT`/`UPDATE`/`DELETE`) without RLS is **SAFE AND APPROPRIATE**; RLS is NOT required on `platform.permissions`.
