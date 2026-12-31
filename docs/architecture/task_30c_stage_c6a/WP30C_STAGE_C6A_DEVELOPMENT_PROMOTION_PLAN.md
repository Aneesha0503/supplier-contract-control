# WP-30C Stage C6-A — Development Database (`supplier_contract_control`) Promotion Plan

**Work Package:** WP-30C — Stage C6-A: Legacy Retirement Readiness & Promotion Assessment  
**Target Database (NOT MODIFIED IN THIS ASSESSMENT):** `supplier_contract_control` (currently untouched at `['0001_v4_baseline']`, `1` schema, `248` tables)  
**Reference Verified Sandbox:** `scc_v4_wp30c_sandbox` (exact pre-WP-30C clone, currently at `['0009_wp30c_c4_envelope_deepen']`, `22` schemas, `473` tables)  
**Date:** 2026-12-30

---

## 1. Critical Separation: Additive Coexistence Promotion vs. Destructive Retirement

| Promotion Mode | Scope | Technical Readiness | Recommendation |
|---|---|---|---|
| **Mode A — Additive Coexistence Promotion (`0001` → `0009`, ZERO Legacy Drops)** | Applies verified migrations `0002` through `0009` to `supplier_contract_control`, establishing Modified Option A tenant-root security, all 21 canonical schemas (`225` new tables), C1–C3 backfills, and C4 `315` typed columns while retaining all `248` `public.*` tables in `ODD-03` coexistence. | **READY WITH CONDITIONS** (already proven 1:1 on `scc_v4_wp30c_sandbox` and disposable PG `16.16`; `24/24` tests passing) | **Recommended next controlled promotion step** *after* remediating `DEF-C5-01` (`6` test files), taking a fresh backup, and receiving explicit PO authorization (`GATE-30C-06C6-PROMO`). |
| **Mode B — Destructive Legacy Retirement Promotion** | Drops any `public.*` `LEGACY REVIEW` tables in `supplier_contract_control`. | **NOT READY (`BLOCKED`)** — `0/6` retirement gates pass; `0/26` tables eligible. | **PROHIBITED** until Wave 7B full application cutover and all 6 `ODD-03` gates pass. |

---

## 2. Exact Controlled Promotion Sequence (Mode A — Additive Coexistence Only)

1. **Pre-Promotion Gate (Mandatory Before Any Write):**
   - Remediate `DEF-C5-01` (`6` test files) and verify full test suite green on `scc_v4_wp30c_sandbox`.
   - Confirm `supplier_contract_control` identity, PG version (`18.7`), active connections = `0`, and `alembic_version = ['0001_v4_baseline']`.
2. **Fresh Backup & Restore Verification:**
   - Execute `pg_dump -Fc -h 127.0.0.1 -p 5432 -U postgres -d supplier_contract_control -f backend/backups/scc_dev_pre_wp30c_promo_<timestamp>.dump`.
   - Record SHA-256 checksum, verify `pg_restore --list`, and perform a test restore into a disposable database before touching `supplier_contract_control`.
3. **Controlled Maintenance Window & Downtime:**
   - Stop local SCC API/worker processes targeting `supplier_contract_control`.
   - Estimated migration execution time (based on `scc_v4_wp30c_sandbox` timings): **< 15 seconds** for `0002` → `0009` inclusive; total maintenance window **< 5 minutes** including verification.
4. **Exact Incremental Alembic Migration Sequence (`alembic upgrade head`):**
   1. `0002_wp30c_tenant_root_security` (Modified Option A, `scc_tenant_resolver_owner`, 3 `platform.resolve_*` functions, `app.current_tenant_id` GUC cutover)
   2. `0002b_wp30c_resolver_path` (`search_path = pg_catalog, platform`)
   3. `0003_wp30c_c1_shared_schemas` (13 shared schemas, `149` tables, `0` diffs vs. `MockEnv_SCC`)
   4. `0004_wp30c_c1_shared_fks_rls` (`341` FKs, `407` indexes, `147` forced RLS, `4` append-only triggers, `scc_app` grants)
   5. `0005_wp30c_c1_shared_backfill` (deterministic shared-domain backfill)
   6. `0006_wp30c_c2_semantic_backfill` (7 semantic mismatch migrations, `9/9` reconciliations)
   7. `0007_wp30c_c3_scc_domains` (8 SCC-owned schemas, `76` tables, `76` forced RLS, `14` append-only triggers)
   8. `0008_wp30c_c3_scc_backfill` (deterministic SCC-owned backfill)
   9. `0009_wp30c_c4_envelope_deepen` (`42` generic-envelope tables deepened with `315` typed columns; `payload_json` preserved)
5. **Post-Promotion Reconciliation & Verification:**
   - Verify `alembic_version = ['0009_wp30c_c4_envelope_deepen']`, `22` schemas (`21` canonical + `public`), `473` tables, `0` diffs on `public.correlation_links` & `public.audit_logs`, and `100%` row reconciliation across C1–C3 backfills.
   - Run `test_tenant_security_b1_tsec.py` + `test_stage_c5_v4_alignment.py` (`24/24`) + remediated `DEF-C5-01` tests under `scc_app`.
   - Confirm `supplier_contract_control_test` and production remain untouched unless separately authorized.

---

## 3. Rollback Procedure

- **Fast Schema Rollback (Alembic):** `alembic downgrade 0001_v4_baseline` (every migration `0002`–`0009` has already passed upgrade/downgrade/re-upgrade verification on PG `18.7` and PG `16.16`).
- **Guaranteed Point-in-Time Recovery (Primary):** Drop/recreate `supplier_contract_control` and restore `backend/backups/scc_dev_pre_wp30c_promo_<timestamp>.dump` via `pg_restore --clean --if-exists`, restoring the exact byte-verified pre-promotion state.

---

## 4. Required Product Owner Approval

- **Promotion is NOT authorized by Stage C6-A.** Requires separate explicit Product Owner approval under **`GATE-30C-06C6-PROMO`** (for Mode A additive coexistence promotion) and **`GATE-30C-06C6-GIT`** (if Git commit/push of WP-30C artifacts is also desired).
