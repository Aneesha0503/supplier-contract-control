# WP-30C — `SECURITY DEFINER` `search_path` Security Assessment & Remediation Proposal

**Subject:** Discrepancy between approved contract (`search_path = pg_catalog, platform`) and implemented `0002_wp30c_tenant_root_security` catalog (`search_path = pg_catalog, platform, public`)  
**Assessment Verdict:** **SAFE UNDER CURRENT PRIVILEGE MODEL — LOW-RISK DEFENSE-IN-DEPTH CORRECTIVE MIGRATION RECOMMENDED (NOT YET EXECUTED)**  
**Date:** 2026-12-30

---

## 1. Evidence-Based Answers to All Six Investigation Questions

1. **Why was `public` included?**  
   During `ODD-03` temporary coexistence (before Wave 3 creates `platform.users`), the three `platform.resolve_*` functions join `platform.tenants` against `public.users`. `public` was conservatively added to `SET search_path` during `0002` authoring, even though every reference to `public.users` inside all three function bodies was already explicitly schema-qualified.
2. **Does any function use unqualified table, function, operator, or type references?**  
   **NO (Verified from `0002_wp30c_stage_b_tenant_root_security.py` source):**
   - Tables: `public.users` and `platform.tenants` — **100% explicitly schema-qualified**.
   - Functions: `length()`, `btrim()`, `lower()` — all built-in `pg_catalog` functions.
   - Types & Operators: `uuid`, `text`, `boolean`, `char(3)`, `=`, `AND`, `IS NULL` — all built-in `pg_catalog` primitives.
   - Zero references resolve via `public`.
3. **Do untrusted roles have `CREATE` privileges on `public` (or `platform`)?**  
   **NO (`Verified by live inspection` on `scc_v4_wp30c_sandbox`):**
   - `public` schema ACL: `{pg_database_owner=UC/pg_database_owner,=U/pg_database_owner,scc_lifecycle_owner=U/pg_database_owner,scc_app=U/pg_database_owner,scc_tenant_resolver_owner=U/pg_database_owner}`.
   - `has_schema_privilege('public', 'public', 'CREATE') = False`
   - `has_schema_privilege('scc_app', 'public', 'CREATE') = False`
   - `has_schema_privilege('scc_tenant_resolver_owner', 'public', 'CREATE') = False`
   - `NON_SUPER_CREATE_PUBLIC = []` and `NON_SUPER_CREATE_PLATFORM = []` (zero non-superuser roles hold `CREATE` on either schema).
4. **Are writable schemas or object-shadowing attacks possible?**  
   **NO.** `pg_temp` is excluded from `search_path` (explicitly tested by `TSEC-13`), `pg_catalog` is first, and zero non-superuser roles can create objects in `platform` or `public`.
5. **Is function execution safe under the current role and privilege model?**  
   **YES.** The implementation is not exploitable under the current hardened PostgreSQL 16/18 role and schema privilege model.
6. **Is removing `public` safe and compatible?**  
   **YES — 100% safe and compatible.** Because all `public.users` references are explicitly schema-qualified and all built-ins live in `pg_catalog`, tightening `SET search_path = pg_catalog, platform` works identically on both PostgreSQL `16.16` and `18.7` while providing defense-in-depth and 100% literal compliance with the approved `WP-30B-03` security contract.

---

## 2. Proposed Additive Corrective Migration (NOT YET CREATED OR EXECUTED)

Per `PO-07-V4`, deployed migrations `0001_v4_baseline` and `0002_wp30c_tenant_root_security` are **NEVER modified**. Upon explicit Product Owner authorization, add a tiny additive migration:

- **File:** `backend/alembic/versions/0002b_wp30c_resolver_search_path.py`
- **Revision:** `0002b_wp30c_resolver_search_path` (`32` chars ≤ `varchar(32)`)
- **Down revision:** `0002_wp30c_tenant_root_security`

```sql
-- upgrade()
ALTER FUNCTION platform.resolve_login_principal(TEXT)
    SET search_path = pg_catalog, platform;
ALTER FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID)
    SET search_path = pg_catalog, platform;
ALTER FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID)
    SET search_path = pg_catalog, platform;

-- downgrade()
ALTER FUNCTION platform.resolve_login_principal(TEXT)
    SET search_path = pg_catalog, platform, public;
ALTER FUNCTION platform.resolve_tenant_for_authenticated_user(UUID, UUID)
    SET search_path = pg_catalog, platform, public;
ALTER FUNCTION platform.resolve_tenant_for_platform_admin(UUID, UUID)
    SET search_path = pg_catalog, platform, public;
```

**Verification Plan (Post-Authorization):** Execute `upgrade` + `downgrade` + `re-upgrade` and re-run `18/18` `test_tenant_security_b1_tsec.py` (updating `TSEC-13` to assert `proconfig == ["search_path=pg_catalog, platform"]`) on both `scc_v4_wp30c_sandbox` (PG `18.7`) and disposable PG `16.16`.
