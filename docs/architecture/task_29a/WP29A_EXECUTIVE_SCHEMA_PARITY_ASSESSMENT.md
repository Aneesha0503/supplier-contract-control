# WP-29A — Executive Physical Schema Parity Assessment (`MockEnv_SCC` vs. `SCC`)

**Document ID:** `WP29A-EXEC`
**Assessment Date:** 2026-12-30
**Task Mode:** Strictly READ-ONLY Evidence-Based Physical Schema Parity Assessment (ZERO schema, code, ORM, migration, or database mutations)
**Overall Physical Parity Verdict:** **`CONDITIONAL HOLD`**

---

## 1. Inspected Repository Baselines

| Repository | URL | Branch | Verified Commit SHA | Commit Timestamp | Primary Inspected Schema Source |
|---|---|---|---|---|---|
| **`MockEnv_SCC`** | `https://github.com/Aneesha0503/MockEnv_SCC` | `main` | `06527b9925ddd23e4b7183d73ef286069778f9eb` | `2026-12-29 12:24:52 +0000` | `backend/migrations_v4/sql/000_bootstrap.sql` – `007_runtime_role_and_sim_state.sql` (`8` SQL files) |
| **`SCC`** | `https://github.com/Aneesha0503/supplier-contract-control` | `main` | `c5615f672ca9eedd67af7b620e266c456a6fa2dc` | `2026-12-30 18:25:37 +0000` | `backend/alembic/baseline/v4_baseline_schema.sql` + live read-only `supplier_contract_control` (PG 18.7) |
| **V4 Logical Reference** | Uploaded V4 Design Package | `v4.0` | Authoritative Logical Spec | `2026-12-29` | `SCC_Canonical_Data_Schema_v4 (1).md` (`21` domains / `225` entities: `149` shared + `76` SCC-owned) |

---

## 2. Exact Computed Parity Scorecard (Zero Manual Estimates)

All counts below are computed programmatically from [WP29A_CANONICAL_ENTITY_CROSSWALK.csv](WP29A_CANONICAL_ENTITY_CROSSWALK.csv), [WP29A_COLUMN_LEVEL_PARITY_MATRIX.csv](WP29A_COLUMN_LEVEL_PARITY_MATRIX.csv), and [WP29A_CONSTRAINT_AND_RELATIONSHIP_PARITY.csv](WP29A_CONSTRAINT_AND_RELATIONSHIP_PARITY.csv):

| Metric | Exact Computed Count | Notes |
|---|---:|---|
| **Shared Canonical V4 Entities Assessed (13 Domains)** | **`149`** | `platform`, `organisation`, `supplier`, `document`, `contract`, `commercial`, `procurement`, `quality`, `maintenance`, `finance`, `trade`, `risk`, `communication` |
| **SCC-Owned Application Entities Preserved (8 Domains)** | **`76`** | `integration`, `mapping`, `obligation`, `evidence`, `assurance`, `monitoring`, `configuration`, `analytics` |
| **`EXACT` Physical Matches** | **`0`** | Zero exact physical matches due to schema layout (`13` schemas vs `public.v4_*`) and tenant key (`tenant_id` vs `organization_id`) divergence |
| **`COMPATIBLE_WITH_TRANSFORMATION`** | **`17`** | Bespoke SCC tables with `>= 50%` column overlap requiring schema/tenant-key mapping |
| **`PARTIAL`** | **`125`** | Includes **`88`** shared entities implemented in SCC via uniform generic envelopes (`record_code`, `amount_value`, `attributes_json`) lacking bespoke typed columns & composite FKs |
| **`SEMANTIC_MISMATCH`** | **`7`** | `document.document_assets`, `document.document_classifications`, `procurement.service_entry_lines`, `quality.inspections`, `quality.warranty_claims`, `maintenance.work_orders`, `risk.risk_exposures` |
| **`MISSING_IN_MOCKENV`** | **`0`** | MockEnv implements all `149 / 149` shared canonical entities |
| **`MISSING_IN_SCC`** | **`0`** | SCC has table presence for all `149 / 149` shared entities (`+ 76 / 76` SCC-owned entities = `225 / 225`) |
| **`EXTRA_IMPLEMENTATION_TABLE`** | **`1`** | `public.v4_simulation_state` in MockEnv (`007_runtime_role_and_sim_state.sql:L8`) |
| **Total Column-Level Mismatches** | **`933`** | **`687`** `MISSING_IN_SCC_TABLE` (primarily bespoke columns absent on SCC's `88` generic-envelope tables) + **`246`** `DEF_MISMATCH` (including `tenant_id` vs `organization_id`, type/nullability diffs) |

---

## 3. Tenant & RLS Compatibility Verdict

**Verdict: `INCOMPATIBLE WITHOUT BRIDGE` (Critical Blocker `WP29A-GAP-02`)**
- **`MockEnv_SCC`:** Uses `tenant_id` referencing `platform.tenants(id)`, evaluates RLS via `public.app_current_tenant_id()` reading `current_setting('app.current_tenant_id', true)::uuid`, applies `CALL public.app_apply_tenant_rls(...)` across **`148`** tables, and grants read-only `SELECT` to `scc_app` (`000_bootstrap.sql:L25-L58`, `007_runtime_role_and_sim_state.sql:L23-L47`).
- **`SCC`:** Uses `organization_id` referencing `public.organizations(id)`, evaluates RLS via `current_setting('app.current_org_id', true)::uuid`, enforces `ENABLE` + `FORCE ROW LEVEL SECURITY` on **`240`** tables (`0` unforced, verified live on `supplier_contract_control`), and grants least-privilege `SELECT`/`INSERT`/`UPDATE` per `db_privileges.py` (zero `DELETE`).
- Both systems fail closed when tenant context is unset, but their **GUC variable names (`app.current_tenant_id` vs `app.current_org_id`)** and **tenant FK column names (`tenant_id` vs `organization_id`)** diverge.

---

## 4. Critical Blockers Preventing Direct Physical Parity

1. **`WP29A-GAP-01` (CRITICAL — Schema Namespace Divergence):** MockEnv uses `13` domain-qualified PostgreSQL schemas (`platform.*`, `contract.*`, `procurement.*`, `finance.*`, etc.); SCC places all `247` application tables in `public` (`67` legacy + `180` `v4_*`).
2. **`WP29A-GAP-02` (CRITICAL — Tenant Key & RLS GUC Divergence):** `tenant_id` / `app.current_tenant_id` vs `organization_id` / `app.current_org_id` (requires `PO-03`).
3. **`WP29A-GAP-03` (CRITICAL — `88` Generic-Envelope Shared Tables in SCC):** Accounts for `687` missing bespoke columns and untyped UUID foreign-key placeholders (`parent_entity_id`, `related_contract_id`) instead of MockEnv's `345` typed composite `(tenant_id, id)` FKs.
4. **`WP29A-GAP-04` (HIGH — `7` Semantic Mismatches):** Seven shared entities map to legacy/divergent SCC tables with `< 20%` column overlap.
5. **`WP29A-GAP-06` (HIGH — Extensions):** MockEnv requires `pgcrypto` + `btree_gist` (for half-open `[valid_from, valid_to)` temporal exclusion constraints); SCC currently installs only `plpgsql`.

---

## 5. Required Product Owner Decisions (Unresolved — Do Not Assume)

1. **`PO-03` (`PENDING_PO_APPROVAL`):** Approve dual-GUC tenant compatibility (`COALESCE(app.current_tenant_id, app.current_org_id)`) and 1:1 `v4_tenants.id == organizations.id` unification vs. full physical rename to `tenant_id`.
2. **`PO-04` (`PENDING_PO_APPROVAL`):** Approve retiring legacy split contract rate tables in favor of unified V4 `contract_lines` / `contract_pricing_terms` / `commercial` bespoke columns.
3. **`PO-08` (NEW — Required):** Approve **Recommended Option 3** ([WP29A_RECOMMENDED_CANONICAL_PHYSICAL_SCHEMA.md](WP29A_RECOMMENDED_CANONICAL_PHYSICAL_SCHEMA.md)): replace SCC's `88` generic envelopes with exact MockEnv/V4 typed columns & composite FKs inside SCC's single baseline, expose **`security_invoker = true` domain-qualified canonical views** (`platform.*`, `contract.*`, `procurement.*`, etc.) immediately with zero breakage, and permanently preserve **`public.correlation_links`** and **`public.audit_logs`**.

---

## 6. Recommended Next Implementation Sequence (Awaiting Explicit PO Approval)

1. **`WP-29B` (PO-03 + PO-08 Approval):** Implement dual-GUC RLS helper (`app.current_tenant_id` + `app.current_org_id`), add `pgcrypto` & `btree_gist`, and spin up automated cross-repo CI parity comparing `MockEnv_SCC` SQL against SCC baseline SQL.
2. **`WP-29C` (PO-04 Approval):** Replace generic envelopes with exact V4 typed columns & composite FKs for `commercial` (`10`), `contract` (`11`), `procurement` (`5`), and `quality` (`8`) + reconcile the `7` semantic mismatches.
3. **`WP-29D`:** Replace remaining generic envelopes (`supplier`, `organisation`, `document`, `maintenance`, `finance`, `trade`, `risk`, `communication`) and add `security_invoker = true` domain-qualified canonical compatibility views.
4. **`WP-29E`:** Controlled 6-gate legacy table retirement (permanently preserving `public.correlation_links` and `public.audit_logs`).
