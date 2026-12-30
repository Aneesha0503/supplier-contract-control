# WP-29A — Tenant Model & RLS Parity Assessment

**Document ID:** `WP29A-TENANT-RLS`
**Verdict:** **`INCOMPATIBLE WITHOUT DUAL-GUC BRIDGE (Requires PO-03 Approval)`**

---

## 1. Side-by-Side Comparison (`MockEnv_SCC` vs. `SCC`)

| Dimension | `MockEnv_SCC` (`06527b9`) | `SCC` (`c5615f6`) | Parity Status |
|---|---|---|---|
| **Tenant Root Table** | `platform.tenants(id)` (`001_platform_org_commercial.sql`) | `public.organizations(id)` + additive `public.v4_tenants(id)` (`v4_baseline_schema.sql`) | **DIVERGENT** (dual root in SCC) |
| **Tenant FK Column Name** | `tenant_id UUID NOT NULL` | `organization_id UUID NOT NULL` | **DIVERGENT** |
| **Composite Tenant FKs** | `FOREIGN KEY (tenant_id, <fk>) REFERENCES <schema>.<parent>(tenant_id, id)` (`345` FKs) | Composite `(organization_id, <fk>)` on legacy + Wave 1–5 (`598` FKs), single `organization_id` on `88` envelope tables | **PARTIAL** |
| **RLS Session GUC** | `current_setting('app.current_tenant_id', true)::uuid` via `public.app_current_tenant_id()` (`000_bootstrap.sql:L25-L31`) | `current_setting('app.current_org_id', true)::uuid` (plus `app.rls_bypass` for Platform Admin cross-tenant audit) | **INCOMPATIBLE GUC NAME** |
| **RLS Enable + Force** | `148` tables via `CALL public.app_apply_tenant_rls(...)` (`000_bootstrap.sql:L44-L58`) — **source SQL verified; live DB NOT VERIFIED** | **`240` tables enabled & forced (`0` unforced)** — verified both in `v4_baseline_schema.sql` AND live on `supplier_contract_control` | **EQUIVALENT STRENGTH** |
| **Missing-Context Fail-Closed** | `NULLIF(current_setting('app.current_tenant_id', true), '')::uuid` returns `NULL` -> `tenant_id = NULL` evaluates FALSE -> 0 rows | `NULLIF(current_setting('app.current_org_id', true), '')::uuid` returns `NULL` -> `organization_id = NULL` evaluates FALSE -> 0 rows (tested live in `test_single_v4_baseline_parity.py`) | **COMPATIBLE (BOTH FAIL-CLOSED)** |
| **Runtime Role (`scc_app`)** | `NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS`, **read-only `SELECT`** (`007_runtime_role_and_sim_state.sql:L23-L47`) | `NOSUPERUSER NOBYPASSRLS`, least-privilege `SELECT`/`INSERT`/`UPDATE` per `db_privileges.py`, zero `DELETE`, `alembic_version` denied (`0` grant mismatches live) | **COMPATIBLE BY DESIGN** |

---

## 2. Why Blindly Renaming `organization_id` -> `tenant_id` in SCC Is Unsafe Today

1. **`240` Active RLS Policies & `598` Foreign Keys** in SCC reference `organization_id` and `public.organizations(id)`.
2. **All `23` FastAPI Routers, `17` PL/pgSQL Functions** (including `_scc_assert_lifecycle_tenant_context` reading `app.current_org_id`), and **`40+` Backend Test Suites** bind `organization_id` and `set_rls_org_context(db, current_user.organization_id)`.
3. A blind column rename without a phased transition would break every contract lifecycle trigger, extraction review gate, and ingestion worker lease fence.

---

## 3. Recommended Safe Tenant Convergence Path (Pending `PO-03`)

1. **Step 1 (Zero-Breaking Dual-GUC Context):** Update SCC's `set_rls_org_context(db, org_id)` to set **both** `SET LOCAL app.current_org_id = :id` and `SET LOCAL app.current_tenant_id = :id`, and introduce `public.app_current_tenant_id()` returning `COALESCE(NULLIF(current_setting('app.current_tenant_id', true), '')::uuid, NULLIF(current_setting('app.current_org_id', true), '')::uuid)`.
2. **Step 2 (1:1 Tenant Root Invariant):** Enforce `v4_tenants.id == organizations.id` via deterministic trigger/constraint so every tenant UUID is identical across `MockEnv_SCC` payloads (`tenant_id`) and SCC records (`organization_id`).
3. **Step 3 (Canonical Views / Future Rename):** Expose `tenant_id` as an alias column on domain-qualified canonical views immediately; defer physical `organization_id` -> `tenant_id` column rename until a dedicated major-release maintenance window approved under `PO-03`.
