# WP-30C Stage C6-A — Six Legacy Retirement Gates Assessment (`ODD-03`)

**Work Package:** WP-30C — Stage C6-A: Legacy Retirement Readiness & Promotion Assessment  
**Policy Authority:** `ODD-03` Option A (Temporary Coexistence; Mandatory 6-Gate Retirement Protocol)  
**Date:** 2026-12-30  
**Overall 6-Gate Verdict:** **`FAIL (0 of 6 Gates Fully Passed — Retirement BLOCKED)`**

---

## 1. Gate-by-Gate Evidence Evaluation

| Gate # | Retirement Gate Requirement (`ODD-03`) | Live Repository & Sandbox Evidence | Gate Status | Blocking Gap |
|---|---|---|---|---|
| **Gate 1** | **Data Migration Verified** (100% source-to-target reconciliation, zero unmapped data loss) | Stages C1–C3 reconciled core shared, semantic, and SCC-owned tables. However, **`16` of the `26` `LEGACY REVIEW` tables still hold `178` live rows** in `public.*` (e.g., `assurance_checks`: 123, `ingestion_events`: 26, `ingestion_batches`: 5, `suppliers`: 4, `assurance_runs`: 3, `documents`: 3, `organizations`: 2, `service_rate_cards`: 2, `external_entity_mappings`: 2, `external_master_mappings`: 2, `organization_settings`: 2, `service_incidents`: 1, `service_sla_measurements`: 1, `supplier_email_messages`: 1, `transactions`: 1), and several pre-V4 operational tables have not yet been reconciled into canonical target equivalents. | **FAIL (PARTIAL)** | Complete row-level reconciliation for all `16` non-empty `LEGACY REVIEW` tables. |
| **Gate 2** | **Application Dependencies Migrated** (Zero ORM/service/repository dependencies on retired `public.*` tables) | Live codebase scan of `backend/app/`: `Base` (`public.*`) still defines **`247` tables across `14` ORM model files** (`CanonicalV4Base` currently covers `14` tables in `1` file). **`36` files in `app/{modules,services,core}`** still import legacy `public.*` ORM models (`0` import `CanonicalV4Base`). Every single one of the `26` `LEGACY REVIEW` tables has **`2` to `23` active file references** in `backend/app/`. | **FAIL** | Complete Wave 7B migration of ORM models, services, and repositories off `public.*`. |
| **Gate 3** | **API & Worker Dependencies Migrated** (Zero API routers or background workers querying retired `public.*` tables) | **`16` of `23` API routers** still import legacy `public.*` ORM models (only `v4_domains.py` queries the 21 canonical schemas). Worker and correlation modules (`postgres_store.py`, `worker.py`, `correlation.py`, `postgres_repository.py`) still operate against `public.*` tables. | **FAIL** | Migrate remaining `16` API routers and `4` worker/correlation persistence modules to canonical schemas. |
| **Gate 4** | **Business Functionality Verified on Canonical Targets** (Full regression suite green on canonical schemas) | Stage C5 verified `24/24` core security, ORM, canonical API, E2E workflow, and worker idempotency tests on PG `18.7` and PG `16.16`. However, full-app legacy router workflows still run against `public.*`, and **`6` legacy test files (`DEF-C5-01`)** remain broken due to hardcoded `0012_ingestion_orchestration`. | **FAIL (PARTIAL)** | Remediate `DEF-C5-01` (`6` test files) and pass full end-to-end suite against canonical schemas after Wave 7B. |
| **Gate 5** | **Zero-Hit Deprecation / Observation Window** (Verified zero reads/writes against candidate tables over observation window) | **Not executed.** Candidate tables are still actively read/written by existing `/api/v1/*` routes and seed/worker paths during `ODD-03` coexistence. | **FAIL (NOT EXECUTED)** | Execute post-Wave-7B observation window (`pg_stat_user_tables` / read-only guard) confirming `0` reads and `0` writes. |
| **Gate 6** | **Verified Cold Archive & Rollback Feasibility** (Table-level archive dump verified via `pg_restore --list` + documented restore procedure) | **Not executed.** Stage B0 backup (`scc_dev_pre_wp30c_stage_b0_20261230_202630.dump`) covers the pre-WP-30C Dev DB baseline, not a post-cutover cold archive of the 26 `LEGACY REVIEW` tables. | **FAIL (NOT EXECUTED)** | Generate and verify dedicated cold archive of candidate tables immediately prior to any authorized retirement wave. |

---

## 2. Structural Hard Constraint Discovered (`public.organizations`)

- `public.correlation_links` (permanently protected invariant — **NEVER** drop, rename, truncate, or alter) holds an active foreign key `organization_id -> public.organizations(id)`.
- Therefore, **`public.organizations` CANNOT be retired** while `public.correlation_links` retains its unmodified FK constraint, and must be reclassified from `LEGACY REVIEW` to **`PROTECTED COEXISTENCE DEPENDENCY`** (synchronized 1:1 with `platform.tenants` per `ODD-06`).
- Total `public.*` internal foreign keys: **`598`**; cross-schema FKs touching `public.*`: **`0`** (confirming the 21 canonical schemas are cleanly self-contained with zero reverse dependencies on `public.*`).

---

## 3. Gate Determination

**Do all six retirement gates pass?** **NO — `0` of `6` gates pass.**  
**Is sandbox legacy table retirement authorized or ready?** **NO — `BLOCKED`.**
