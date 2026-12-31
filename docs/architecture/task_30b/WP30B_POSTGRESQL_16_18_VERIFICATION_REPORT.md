# WP-30B — PostgreSQL 16 & PostgreSQL 18 Verification Report (`ODD-08`)

**Document ID:** `WP30B-PG-VERIF`
**Verification Date:** 2026-12-30
**Target Verified:** `Aneesha0503/MockEnv_SCC` (`main` @ `06527b9925ddd23e4b7183d73ef286069778f9eb`) — `backend/migrations_v4/sql/000_bootstrap.sql` through `007_runtime_role_and_sim_state.sql` executed **VERBATIM** (zero modifications to MockEnv SQL; zero mutations to SCC live DB).

---

## 1. Environment Verification Summary

| Environment | Status | Server Version | Result |
|---|---|---|---|
| **Disposable PostgreSQL 18 (Local)** | **`VERIFIED — PASS`** | PostgreSQL `18.7` | **All `8 / 8` MockEnv SQL files executed with exit code `0`** (`5,517.2 ms` total); `150` tables, `1,150` columns, `345` FKs, `408` indexes, `148` forced RLS (`0` unforced), fail-closed `scc_app` verified; disposable DB dropped cleanly. |
| **Disposable PostgreSQL 16 (Docker `postgres:16-alpine`)** | **`NOT VERIFIED (Environment Unavailable)`** | N/A | Local Docker Desktop daemon not running (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`). **Static PG16 syntax inspection:** zero PG17/18-only constructs (`transaction_timeout`, `\restrict`) found in `000`–`007`. Mandatory pre-`WP-30C` CI gate: run `verify_mockenv_pg.py` against a live `postgres:16-alpine` container. |

---

## 2. Exact Per-File Execution Log (Disposable PostgreSQL 18.7)

| Seq | File | Exit Code | Duration (ms) | Notes |
|---:|---|---:|---:|---|
| 1 | `000_bootstrap.sql` | `0` | `724.6` | Installed `pgcrypto`, `btree_gist`, `13` schemas, `4` helper functions/procedures |
| 2 | `001_platform_org_commercial.sql` | `0` | `617.5` | Clean (`NOTICE: policy ... does not exist, skipping` from idempotent `DROP POLICY IF EXISTS`) |
| 3 | `002_supplier_document.sql` | `0` | `488.2` | Clean |
| 4 | `003_contract.sql` | `0` | `470.5` | Clean |
| 5 | `004_procurement_quality_maintenance.sql` | `0` | `684.9` | Clean |
| 6 | `005_finance_trade_risk_communication.sql` | `0` | `672.2` | Clean |
| 7 | `006_fks_and_indexes.sql` | `0` | `398.4` | Deferred cross-domain composite FKs & indexes applied cleanly with zero circular FK errors |
| 8 | `007_runtime_role_and_sim_state.sql` | `0` | `1,460.9` | Created `public.v4_simulation_state`, `scc_app` role (`NOBYPASSRLS`), read-only `SELECT` grants |

---

## 3. Live Introspected PostgreSQL 18.7 Catalog Evidence

- **Schemas (`14`):** `commercial`, `communication`, `contract`, `document`, `finance`, `maintenance`, `organisation`, `platform`, `procurement`, `public`, `quality`, `risk`, `supplier`, `trade`.
- **Tables & Columns:** **`150` tables** (`149` canonical shared + `public.v4_simulation_state`), **`1,150` columns**.
- **Constraints:** **`150` Primary Keys (`p`)**, **`345` Foreign Keys (`f`)**, **`206` Unique (`u`)**, **`103` Check (`c`)**, **`408` Indexes**.
- **RLS & Policies:** **`148` RLS enabled**, **`148` RLS forced**, **`0` unforced**, **`148` active `pg_policies`**. Intentional non-RLS tables (`2`): `platform.permissions`, `platform.tenants`.
- **Custom Routines (`4`):** `public.app_apply_tenant_rls(p)`, `public.app_current_tenant_id(f)`, `public.app_make_append_only(p)`, `public.app_prevent_mutation(f)`.
- **Append-Only Triggers (`4`):** `contract.contract_events`, `finance.credit_recovery_events`, `platform.audit_events`, `supplier.supplier_status_history`.
- **Extensions (`3`):** `btree_gist`, `pgcrypto`, `plpgsql`.
- **Runtime Role (`scc_app`) & Fail-Closed Proof:** `SELECT` granted on `150` tables; under `SET LOCAL ROLE scc_app` with unset `app.current_tenant_id`, `SELECT count(*) FROM contract.contracts` returned **`0`** (fail-closed verified!).
