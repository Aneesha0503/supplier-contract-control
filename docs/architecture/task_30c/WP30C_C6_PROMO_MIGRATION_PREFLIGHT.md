# WP-30C `GATE-30C-06C6-PROMO` — Migration Preflight & Rollback Plan (Phase 4)

**Work Package:** WP-30C — `GATE-30C-06C6-PROMO` (Stage A Preflight)  
**Scope:** Additive coexistence migrations `0002_wp30c_tenant_root_security` through `0009_wp30c_c4_envelope_deepen`  
**Date:** 2026-12-31  
**Preflight Verdict:** **`PASS — 100% ADDITIVE COEXISTENCE, ZERO DESTRUCTIVE PUBLIC OPERATIONS`**

---

## 1. Per-Migration Preflight Matrix (`0002` → `0009`)

Static inspection of the `upgrade()` path of every migration from `0002` through `0009` confirmed **`0` destructive operations** (`DROP TABLE public.*`, `TRUNCATE public.*`, `RENAME TABLE public.*`, or `ALTER TABLE public.{correlation_links,audit_logs,alembic_version}`).

| Step | Revision ID | `down_revision` | Destructive `public.*` Hits | Key Operations | Locking / Downtime |
|---:|---|---|---:|---|---|
| 1 | `0002_wp30c_tenant_root_security` | `0001_v4_baseline` | `0` | Creates `platform` schema + `platform.tenants`, `scc_tenant_resolver_owner`, 3 `SECURITY DEFINER` `platform.resolve_*` functions, revokes direct `scc_app` `SELECT` on `platform.tenants`, updates `240` `public` RLS policies to `app.current_tenant_id`. | Brief metadata lock (< 2s) |
| 2 | `0002b_wp30c_resolver_path` | `0002_wp30c_tenant_root_security` | `0` | Tightens `search_path = pg_catalog, platform` on all 3 `platform.resolve_*` functions. | Negligible (< 0.2s) |
| 3 | `0003_wp30c_c1_shared_schemas` | `0002b_wp30c_resolver_path` | `0` | Creates 12 remaining shared schemas + all `149` MockEnv-aligned shared canonical tables, forced RLS, and `4` append-only triggers. | New schemas only (< 3s) |
| 4 | `0004_wp30c_c1_shared_fks_rls` | `0003_wp30c_c1_shared_schemas` | `0` | Adds `341` FKs, `407` indexes, and least-privilege `scc_app` grants (preserving zero direct grants on `platform.tenants`). | New schemas only (< 3s) |
| 5 | `0005_wp30c_c1_shared_backfill` | `0004_wp30c_c1_shared_fks_rls` | `0` | Deterministic idempotent backfill of shared entities from `public.*` into the 13 shared schemas. | Read-only on `public.*` (< 1s) |
| 6 | `0006_wp30c_c2_semantic_backfill` | `0005_wp30c_c1_shared_backfill` | `0` | Deterministic backfill across the 7 semantic mismatch areas (`9/9` reconciliations verified on sandbox). | Read-only on `public.*` (< 1s) |
| 7 | `0007_wp30c_c3_scc_domains` | `0006_wp30c_c2_semantic_backfill` | `0` | Creates 8 SCC-owned schemas, `76` canonical tables, `76` forced RLS policies, `14` append-only triggers, `scc_app` grants. | New schemas only (< 2s) |
| 8 | `0008_wp30c_c3_scc_backfill` | `0007_wp30c_c3_scc_domains` | `0` | Deterministic idempotent backfill from `public.*` into the 8 SCC-owned schemas. | Read-only on `public.*` (< 1s) |
| 9 | `0009_wp30c_c4_envelope_deepen` | `0008_wp30c_c3_scc_backfill` | `0` | Deepens `42` generic-envelope SCC-owned tables with `315` typed columns, composite tenant FKs, check constraints, and `42` typed indexes while preserving `payload_json`. | New schemas only (< 2s) |

- **Total Expected Maintenance Window:** `< 5 minutes` (total DDL/backfill execution `< 15 seconds`; proven on `scc_v4_wp30c_sandbox`, an exact 1:1 clone of `supplier_contract_control`).
- **Existing Dev Data Conflict Risk:** **NONE** — `supplier_contract_control` has exact 1:1 row/schema identity (`434` rows across `56` tables) with the pre-migration snapshot used to provision `scc_v4_wp30c_sandbox`, where all 9 migrations already executed cleanly with zero errors.

---

## 2. Planned Execution & Rollback Procedure (For Stage B After Explicit PO Authorization)

- **Execution Plan (Stage B ONLY after PO auth):** Stop any local process targeting `supplier_contract_control`, then apply each revision one by one (`alembic upgrade <rev>`) from `0002_wp30c_tenant_root_security` through `0009_wp30c_c4_envelope_deepen`, verifying exit code `0` and `alembic_version` after each step.
- **Primary Rollback Procedure (Guaranteed Point-in-Time Recovery):** Stop app connections to `supplier_contract_control`, drop/recreate `supplier_contract_control`, and restore verified backup `backend/backups/scc_dev_pre_wp30c_c6_promo_20261231_052631.dump` (SHA-256 `0A311282EC0AA2C89E6BF6A73BBB6B11ABA2B042085E6821354D732E8A6907AD`) via `pg_restore`, followed by 12-metric fingerprint parity verification.
- **Secondary Single-Step Rollback:** Individual wave `alembic downgrade <prev_rev>` is verified for single-step reversal (note `OBS-C5B-01`: full multi-wave rollback back to `0001` should always use the verified `pg_dump -Fc` backup restore).
