# WP-30B — Tenant & RLS Target Architecture (`ODD-01` Option A + `ODD-06`)

**Document ID:** `WP30B-TENANT-RLS`
**Approved Decisions Enforced:** Clean single cutover to `app.current_tenant_id` (`ODD-01` Option A — NO permanent dual-GUC), `platform.tenants(id)` as authoritative tenant root (`ODD-06`), strict fail-closed `ENABLE`+`FORCE` RLS across all tenant-scoped tables in all 21 schemas.

---

## 1. Authoritative Tenant Root & 1:1 `public.organizations` Lifecycle Binding (`ODD-06`)

- **Authoritative Root:** `platform.tenants(id)` (from MockEnv `001_platform_org_commercial.sql`).
- **Protected `public.organizations` 1:1 Sync:** `public.organizations` is retained strictly to satisfy the unmodified FK on protected `public.correlation_links(organization_id)` and temporary `LEGACY REVIEW` tables.
  - **1:1 Invariant:** Every tenant created in `platform.tenants` inserts a matching row in `public.organizations` with **identical UUID (`organizations.id = tenants.id`)** inside the same transaction (enforced by a PostgreSQL `AFTER INSERT ON platform.tenants` sync trigger or explicit transactional service invariant).
  - **Disambiguation from `organisation.organisations`:** `platform.tenants` is the **SaaS multi-tenant isolation boundary** (1 per customer tenant). `organisation.organisations` represents **corporate legal entities / subsidiaries inside a tenant** (many per `tenant_id`, referencing `platform.tenants(id)`). Zero ambiguity or duplicate tenant ownership.

---

## 2. Single-Cutover RLS & Session Context Specification (`app.current_tenant_id`)

1. **Canonical Helper Function:** Adopt MockEnv's `public.app_current_tenant_id()` (`000_bootstrap.sql:L25-L31`):
   ```sql
   SELECT NULLIF(current_setting('app.current_tenant_id', true), '')::UUID;
   ```
2. **Standard Tenant RLS Policy (`148` Shared + `76` SCC-Owned Tables):**
   ```sql
   ALTER TABLE <schema>.<table> ENABLE ROW LEVEL SECURITY;
   ALTER TABLE <schema>.<table> FORCE ROW LEVEL SECURITY;
   CREATE POLICY tenant_isolation ON <schema>.<table>
     USING (tenant_id = public.app_current_tenant_id())
     WITH CHECK (tenant_id = public.app_current_tenant_id());
   ```
   *(Exception: `public.correlation_links` and `public.audit_logs` retain their existing `organization_id` column name untouched, with their RLS policies updated to evaluate `organization_id = public.app_current_tenant_id()` — single GUC `app.current_tenant_id`, ZERO column change on protected tables!)*
3. **Fail-Closed Behavior:** When `app.current_tenant_id` is unset or empty, `public.app_current_tenant_id()` returns `NULL`; `tenant_id = NULL` evaluates FALSE -> `0` rows returned on `SELECT` and `42501` RLS violation on `INSERT`/`UPDATE`.
4. **Transaction-Local Pooling Safety:** `set_rls_tenant_context(db, tenant_id)` ALWAYS uses `SET LOCAL app.current_tenant_id = :tid` (transaction-scoped, automatically cleared on `COMMIT`/`ROLLBACK`, preventing cross-tenant leakage across SQLAlchemy connection pool reuse).

---

## 3. Exact SCC Refactoring Surface (`WP-30C` Checklist)

- **`backend/app/core/database.py`:** Replace `set_rls_org_context` / `app.current_org_id` with `set_rls_tenant_context` / `app.current_tenant_id` (`SET LOCAL`).
- **`backend/app/core/security.py`:** Bind `CurrentUser.tenant_id` (alias `.organization_id` in Python only for smooth controller refactoring), preserve audited Platform Admin cross-tenant `X-Cross-Tenant-Reason` + dual-tenant `public.audit_logs` writes.
- **`31` Python files / `194` occurrences:** Update all API routers, repositories, and `0012` ingestion workers (`PostgresOrchestrationStore`, `IngestionWorkerOrchestrator`) atomically in `WP-30C`.
- **PL/pgSQL Functions:** Update `_scc_assert_lifecycle_tenant_context()` to read `app.current_tenant_id`.
- **Runtime Role `scc_app`:** Non-superuser, `NOBYPASSRLS`, denied `alembic_version`, granted `USAGE` on all `21` schemas + `public`, and exact `(schema, table)` least-privilege grants (`SELECT`/`INSERT`/`UPDATE` for mutable tables, `SELECT`/`INSERT` for immutable ledgers, zero `DELETE`) via extended `backend/app/core/db_privileges.py`.
