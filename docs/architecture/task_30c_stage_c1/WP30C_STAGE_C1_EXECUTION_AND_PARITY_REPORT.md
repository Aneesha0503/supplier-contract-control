# WP-30C Stage C1 — Execution, Parity, Security & Rollback Report

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30C — Stage C1 (Step 0 + Wave 3: 13 MockEnv Shared-Domain Adoption)  
**Authorization:** `GATE-30C-06C1 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Stage C1 Final Verdict:** **`PASS`**  
**Date:** 2026-12-30

---

## 1. Exact Changed & Created Files (Zero Unrelated Changes, Zero Git Push)

| # | File Path | Action | Purpose |
|---:|---|---|---|
| 1 | `backend/alembic/versions/0002b_wp30c_resolver_path.py` | **CREATED** | Step 0 (`revision = "0002b_wp30c_resolver_path"`, `25` chars ≤ `32`, `down_revision = "0002_wp30c_tenant_root_security"`): tightens all 3 `platform.resolve_*` functions to exact `search_path = pg_catalog, platform` |
| 2 | `backend/alembic/versions/0003_wp30c_c1_shared_schemas.py` | **CREATED** | Wave 3A (`revision = "0003_wp30c_c1_shared_schemas"`, `28` chars): creates 12 remaining shared schemas, MockEnv helper routines (preserving 0002's hardened `public.app_current_tenant_id()`), aligns `platform.tenants`, executes verbatim MockEnv `001`–`005` + `procurement.service_entries.source_record_key` (`149` tables, `1,147` cols, `147` forced RLS, `4` append-only triggers) |
| 3 | `backend/alembic/versions/0004_wp30c_c1_shared_fks_rls.py` | **CREATED** | Wave 3B (`revision = "0004_wp30c_c1_shared_fks_rls"`, `28` chars): executes verbatim MockEnv `006_fks_and_indexes.sql` + 6 canonical indexes from `007`, grants least-privilege `scc_app` privileges (`SELECT/INSERT/UPDATE` on 144 governed tables, `SELECT/INSERT` on 4 append-only tables, **0 grants on `platform.tenants`**) |
| 4 | `backend/alembic/versions/0005_wp30c_c1_shared_backfill.py` | **CREATED** | Wave 3C (`revision = "0005_wp30c_c1_shared_backfill"`, `29` chars): idempotent historical data backfill from `public.*` into the shared schemas while preserving all `public.*` tables (`ODD-03` coexistence) |
| 5 | `backend/alembic/shared_v4_sql/001..006*.sql` (6 files) | **CREATED** | Verbatim byte-for-byte MockEnv_SCC (`06527b99`) SQL assets consumed by `0003` and `0004` |
| 6 | `backend/tests/test_tenant_security_b1_tsec.py` | **MODIFIED** | Tightened `TSEC-13` assertion to exact `proconfig == ["search_path=pg_catalog, platform"]` |

*Deployed migrations `0001_v4_baseline.py` and `0002_wp30c_stage_b_tenant_root_security.py` were NEVER modified.*

---

## 2. Dual-Engine PostgreSQL `18.7` & `16.16` Verification Results

| Verification Check | PG `18.7` (`scc_v4_wp30c_sandbox`) | PG `16.16` (Disposable `postgres:16-alpine`) | Status |
|---|---|---|---|
| Step-by-step upgrade (`0002b` → `0003` → `0004` → `0005`) | All `4/4` exit `0` | Full `0001` → `0005` exit `0` | **PASS** |
| Shared schemas / tables / columns | `13` schemas / `149` tables / `1,147` cols | `13` schemas / `149` tables / `1,147` cols | **PASS** |
| Column-level object diff vs. MockEnv_SCC (`06527b99`) | **`0` diffs** | **`0` diffs** | **PASS** |
| Constraints & indexes (13 shared schemas) | `149` PKs, `341` FKs, `206` unique, `103` check, `407` indexes | Matched (PG16 stores `NOT NULL` in `attnotnull`) | **PASS** |
| Forced RLS / non-RLS tables (13 shared schemas) | `147` forced RLS (`0` unforced); `2` non-RLS (`platform.permissions`, `platform.tenants`) | Identical | **PASS** |
| `scc_app` grants (13 shared schemas) | `SELECT: 148`, `INSERT: 148`, `UPDATE: 144`, `DELETE: 0`; `platform.tenants: []` | Identical | **PASS** |
| Resolver `search_path` (`0002b`) | `["search_path=pg_catalog, platform"]` on all 3 functions | Identical | **PASS** |
| Shared-schema RLS probe under `scc_app` | Unset GUC `0/0`; Tenant A `3/3`; Tenant B `1/1`; `platform.tenants` `42501` denied | Unset GUC `0/0`; Tenant A `2/2`; Tenant B `1/1`; `platform.tenants` `42501` denied | **PASS** |
| Full rollback (`downgrade 0002` → `upgrade head`) | Exit `0` | Exit `0` | **PASS** |
| `test_tenant_security_b1_tsec.py` (`TSEC-01`–`TSEC-15` + 3 regressions) | **`18 passed in 3.15s`** | **`18 passed in 3.34s`** | **PASS** |

---

## 3. Protected Source Databases & Invariants Verified Intact

- `supplier_contract_control`: `alembic_version = ['0001_v4_baseline']`, `shared_schemas = 0` (**100% UNTOUCHED**).
- `supplier_contract_control_test`: `alembic_version = ['0001_v4_baseline']`, `shared_schemas = 0` (**100% UNTOUCHED**).
- `public.correlation_links` & `public.audit_logs`: verified intact (`test_b1_reg_03` passed on both PG `18.7` and PG `16.16`).
- `R-01` & `R-03`: remain formally **`OPEN`**; safeguards verified in `test_b1_reg_02`.
