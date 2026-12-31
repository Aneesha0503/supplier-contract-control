# WP-30C — Stage C1 (Wave 3) Shared-Domain Implementation Plan

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Scope:** Physical adoption of all **13 MockEnv_SCC shared enterprise domains** (`149` canonical entities; `public.sim_state` excluded from SCC) on **`scc_v4_wp30c_sandbox`** + disposable **PostgreSQL `16.16` & `18.7`**  
**Status:** **`READY FOR SEPARATE GATE-30C-06C1 PRODUCT OWNER AUTHORIZATION — IMPLEMENTATION NOT STARTED`**  
**Date:** 2026-12-30

---

## 1. Exact Incremental Migration Sequence (`PO-07-V4` Compliant)

Preserves `0001_v4_baseline` and `0002_wp30c_tenant_root_security` untouched:

| Order | Alembic Revision ID (≤ 32 chars) | Scope | Dependency Pattern |
|---:|---|---|---|
| 0 | `0002b_wp30c_resolver_search_path` | Tighten `platform.resolve_*` `search_path` to `pg_catalog, platform` | `down_revision = "0002_wp30c_tenant_root_security"` |
| 1 | `0003_wp30c_c1_shared_schemas` | Create 12 remaining shared schemas (`organisation`, `supplier`, `document`, `contract`, `commercial`, `procurement`, `quality`, `maintenance`, `finance`, `trade`, `risk`, `communication`; `platform` already created in `0002`), MockEnv helper routines (`app_apply_tenant_rls`, `app_make_append_only`, `app_prevent_mutation`), and all `148` remaining shared tables (`platform.tenants` already created in `0002`) matching MockEnv `001`–`005` verbatim | `down_revision = "0002b_wp30c_resolver_search_path"` |
| 2 | `0004_wp30c_c1_shared_fks_rls` | Apply all MockEnv `006_fks_and_indexes.sql` foreign keys (`345` FKs incl. `197` composite tenant FKs), `408` indexes, `148` forced-RLS policies on `public.app_current_tenant_id()`, `4` append-only triggers, and centralized `db_privileges.py` least-privilege `scc_app` grants (**preserving Modified Option A revocation on `platform.tenants`** — never applying MockEnv `007`'s blanket `platform` grants!) | `down_revision = "0003_wp30c_c1_shared_schemas"` |
| 3 | `0005_wp30c_c1_shared_backfill` | Idempotent historical data migration from existing `public.*` tables (`organizations`, `users`, `legal_entities`, `plants`, `suppliers`, `contracts`, `contract_versions`, `contract_amendments`, `documents`, etc.) into the 13 shared schemas with row-count & FK reconciliation; **zero legacy tables dropped** (`ODD-03` coexistence preserved) | `down_revision = "0004_wp30c_c1_shared_fks_rls"` |

---

## 2. 13 Shared-Domain Entity-by-Entity Crosswalk (`149` Entities)

Authoritative physical source: `MockEnv_SCC` (`06527b9925ddd23e4b7183d73ef286069778f9eb`, verified 100% parity on PG `16.16` & `18.7` in `WP-30B-04`):

| # | Target Schema | MockEnv Tables | Existing SCC `public.*` Backfill Sources | SCC Preservation Notes |
|---:|---|---:|---|---|
| 1 | `platform` | `12` (`tenants` already in `0002` + `11` new) | `organizations`, `users`, `audit_logs` (read-only copy/link; `public.audit_logs` stays protected!) | Keep Modified Option A on `platform.tenants`; switch `platform.resolve_*` from `public.users` → `platform.users` only after `platform.users` backfill verified |
| 2 | `organisation` | `11` | `legal_entities`, `plants`, `organization_settings` | Preserve 1:1 `tenant_id` ownership without duplicating `platform.tenants` |
| 3 | `supplier` | `15` | `suppliers`, `v4_supplier_*` | Preserve `supplier_status_history` append-only trigger |
| 4 | `document` | `9` | `documents`, `document_*` | Defer semantic splits (`document_assets`/`versions`, `classifications`/`runs`) to Stage C2 (`Wave 4`) |
| 5 | `contract` | `23` | `contracts`, `contract_versions`, `contract_amendments` | Preserve `contract_events` append-only trigger & C01 temporal authority |
| 6 | `commercial` | `10` | `contract_price_schedules`, `service_rate_cards` (`ODD-03` coexist) | Preserve all historical pricing/rate/amendment data (`PO-04-V4`) |
| 7 | `procurement` | `11` | `purchase_orders`, `grns`, `service_entry_sheets` | Service entry lines semantic resolution deferred to Stage C2 |
| 8 | `quality` | `11` | `quality_*`, `v4_quality_*` | Quality inspections & warranty claims semantic resolution deferred to Stage C2 |
| 9 | `maintenance` | `9` | `maintenance_*`, `v4_maintenance_*` | Maintenance work orders semantic resolution deferred to Stage C2 |
| 10 | `finance` | `14` | `invoices`, `credit_notes`, `payments`, `recovery_claims` | Preserve `credit_recovery_events` append-only trigger & exact `NUMERIC` precision (`B-03`) |
| 11 | `trade` | `8` | `v4_trade_*` | Physical adoption (`PO-05-V4`); external licensed feeds remain disabled |
| 12 | `risk` | `9` | `v4_risk_*` | Risk exposures semantic resolution deferred to Stage C2; external feeds disabled |
| 13 | `communication` | `7` | `v4_communication_*` | Preserve tenant isolation & consent tracking |
| **Total** | **13 schemas** | **`149` tables** | (`public.sim_state` excluded from SCC) | `148` forced RLS + `platform.tenants` Modified Option A |

---

## 3. Rollback, PG 16/18 Verification & Acceptance Criteria

- **Rollback:** `alembic downgrade 0002_wp30c_tenant_root_security` cleanly removes `0005` → `0004` → `0003` → `0002b` without touching `public.*`, `public.correlation_links`, or `public.audit_logs`. Cold-restore fallback from `scc_dev_pre_wp30c_stage_b0_20261230_202630.dump` remains available (`12.3s`).
- **PG 16.16 & PG 18.7 Verification:** Execute `0001` → `0005` upgrade, object-by-object MockEnv parity check (`0` unexpected diffs across all `149` shared tables, `1,150` cols, `345` FKs, `408` indexes, `148` forced RLS, `4` append-only triggers), `downgrade`, and `re-upgrade` on both `scc_v4_wp30c_sandbox` (PG `18.7`) and ephemeral `postgres:16-alpine` (PG `16.16`).
- **Security & Functional Acceptance:** Re-run `18/18` `test_tenant_security_b1_tsec.py` (with `TSEC-13` asserting exact `search_path=pg_catalog, platform`), confirm `0` data loss in backfilled rows, confirm `supplier_contract_control` / `supplier_contract_control_test` untouched, and keep `R-01` & `R-03` formally `OPEN`.
- **Application/ORM Alignment Boundary:** Stage C1 establishes the 13 physical shared schemas + backfilled data + `db_privileges.py` classification; full ORM/router/worker cutover happens cleanly in Stage C5 (`Wave 7`) after Stage C2–C4 complete, preventing broken intermediate app states.
