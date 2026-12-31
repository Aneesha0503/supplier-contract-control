# WP-30A — Tenant & RLS Transition Assessment

**Document ID:** `WP30A-TENANT-RLS`
**Target Convention (Authoritative from `MockEnv_SCC`):** `tenant_id UUID NOT NULL` referencing `platform.tenants(id)`, `app.current_tenant_id` session GUC via `public.app_current_tenant_id()`, and domain-qualified schemas (`13` shared schemas + SCC-owned schemas).

---

## 1. Complete Quantitative Impact of Tenant Transition in SCC

Codebase and SQL tracing (`analyze_wp30a.py`) established the exact refactoring surface:

| Component | Current SCC Convention | Target MockEnv V4 Convention | Exact Verified Surface Area |
|---|---|---|---|
| **Tenant Root Table** | `public.organizations(id)` + additive `public.v4_tenants(id)` | `platform.tenants(id)` | `2` tables to unify (`organizations.id == platform.tenants.id` 1:1) |
| **Tenant Column & FKs** | `organization_id` across `240` tenant-scoped tables | `tenant_id` with composite `(tenant_id, id)` FKs | **`240` tables / `598` FKs** in `v4_baseline_schema.sql` |
| **RLS Policies** | `organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid` | `tenant_id = public.app_current_tenant_id()` (`app.current_tenant_id`) | **`240` forced RLS policies** (`0` unforced) |
| **PL/pgSQL Functions** | `_scc_assert_lifecycle_tenant_context()` reads `app.current_org_id` | Read `app.current_tenant_id` | **`17` public PL/pgSQL functions** (`1` reads GUC directly) |
| **Backend Python Call Sites** | `set_rls_org_context(db, ...)` / `app.current_org_id` | `set_rls_tenant_context(db, ...)` / `app.current_tenant_id` | **`31` Python files / `194` occurrences** across `backend/app/` (API routers, repositories, ingestion workers, security middleware) |
| **Runtime DB Role** | `scc_app` (least-privilege `SELECT`/`INSERT`/`UPDATE`, zero `DELETE`, `alembic_version` denied) | `scc_app` (`NOSUPERUSER NOBYPASSRLS`) | Must retain SCC's granular `db_privileges.py` write grants for SCC-owned & mutable tables (NOT MockEnv's read-only grant!) |

---

## 2. Critical Security & Integration Rules for Tenant Transition

1. **No Unapproved Dual-GUC Assumption:** Per WP-30A Section 9, this assessment does **NOT** assume a permanent dual-GUC bridge (`app.current_org_id` + `app.current_tenant_id`). Whether `WP-30C` performs a clean single-cutover to `app.current_tenant_id` (recommended for pre-production PoC under `PO-07` single-baseline workflow) or uses a time-boxed transitional GUC is recorded explicitly as **Open Design Decision `ODD-01`** in [WP30A_OPEN_DESIGN_DECISIONS.md](WP30A_OPEN_DESIGN_DECISIONS.md).
2. **Fail-Closed Guarantee Must Never Weaken:** Every tenant-scoped table across both the `13` shared schemas and `8` SCC-owned domains MUST keep `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` + `NULLIF(current_setting('app.current_tenant_id', true), '')::uuid` returning `0` rows when unset.
3. **SCC-Owned Domain Integration:** All `8` SCC-owned domains (`integration`, `mapping`, `obligation`, `evidence`, `assurance`, `monitoring`, `configuration`, `analytics`) can cleanly adopt `tenant_id` referencing `platform.tenants(id)` and `public.app_current_tenant_id()`, EXCEPT **`public.correlation_links`** (which MUST retain its exact existing `organization_id` column and structure per the Protected Invariant — mapped 1:1 with `platform.tenants.id`!).
4. **Platform Admin Cross-Tenant Audit (`app.rls_bypass`):** SCC's `security.py` supports audited Platform Admin cross-tenant access (`X-Cross-Tenant-Reason` + dual-org `audit_logs`). This MUST be preserved when switching the primary GUC to `app.current_tenant_id`.
5. **Background Workers (`0012` Ingestion Queue):** `PostgresOrchestrationStore` and `IngestionWorkerOrchestrator` set tenant context per claimed job under `scc_app`. All worker call sites (`backend/app/modules/ingestion_orchestration/`) must switch atomically alongside `set_rls_org_context()`.
