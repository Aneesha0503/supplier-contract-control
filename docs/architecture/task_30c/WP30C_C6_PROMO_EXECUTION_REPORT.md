# WP-30C `GATE-30C-06C6-PROMO` — Stage B Migration Execution Report (Phase 6)

**Work Package:** WP-30C — `GATE-30C-06C6-PROMO` (Stage B: Phases 6, 7, and 8 ONLY)  
**Authorization:** `PRODUCT OWNER STATUS: APPROVED WITH CONDITIONS`  
**Target Database:** `supplier_contract_control` (PostgreSQL `18.7`)  
**Starting Alembic Revision:** `0001_v4_baseline`  
**Final Alembic Revision:** `0009_wp30c_c4_envelope_deepen`  
**Date:** 2026-12-31  
**Phase 6 Verdict:** **`PASS (9/9 INCREMENTAL MIGRATIONS APPLIED CLEANLY)`**

---

## 1. Pre-Execution Verification (Sections 2 & 3)

- **Git Baseline:** `main` @ `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`; `0001_v4_baseline.py` and `0002_wp30c_stage_b_tenant_root_security.py` unmodified (`0` diffs).
- **Approved Backup Verified Before Any Write:**
  - File: `backend/backups/scc_dev_pre_wp30c_c6_promo_20261231_052631.dump` (`1,551,061` bytes)
  - SHA-256: `0A311282EC0AA2C89E6BF6A73BBB6B11ABA2B042085E6821354D732E8A6907AD` (**EXACT MATCH**)
  - `pg_restore --list`: `2,761` TOC entries (**READABLE**)
  - Prior Stage B0 backup `scc_dev_pre_wp30c_stage_b0_20261230_202630.dump`: **UNTOUCHED**
- **Starting `supplier_contract_control` State:** PostgreSQL `18.7`, `alembic_version = ['0001_v4_baseline']`, `1` schema (`public`), `248` tables, `434` rows, `audit_logs = 69`, `correlation_links = 0`.

---

## 2. Per-Migration Incremental Execution Log (`alembic upgrade <target>`)

Every migration was executed one by one via `backend/.venv/Scripts/alembic.exe upgrade <revision>` with `DATABASE_URL=postgresql+psycopg://postgres:***@127.0.0.1:5432/supplier_contract_control` (zero migrations skipped, zero stamping):

| # | From Revision | Target Revision | Exit Code | Duration | Post `alembic_version` | Post Schemas | Post Total Tables | Preserved `public` Tables | Warnings / Errors |
|---:|---|---|---:|---:|---|---:|---:|---:|---|
| 1 | `0001_v4_baseline` | `0002_wp30c_tenant_root_security` | `0` | `~3.2s` | `0002_wp30c_tenant_root_security` | `2` | `249` | `248` | None (diagnostic query case-fix applied between steps 1 and 2; `0002` itself exited `0` on first run) |
| 2 | `0002_wp30c_tenant_root_security` | `0002b_wp30c_resolver_path` | `0` | `2.919s` | `0002b_wp30c_resolver_path` | `2` | `249` | `248` | None |
| 3 | `0002b_wp30c_resolver_path` | `0003_wp30c_c1_shared_schemas` | `0` | `5.104s` | `0003_wp30c_c1_shared_schemas` | `14` | `397` | `248` | None |
| 4 | `0003_wp30c_c1_shared_schemas` | `0004_wp30c_c1_shared_fks_rls` | `0` | `3.199s` | `0004_wp30c_c1_shared_fks_rls` | `14` | `397` | `248` | None |
| 5 | `0004_wp30c_c1_shared_fks_rls` | `0005_wp30c_c1_shared_backfill` | `0` | `3.489s` | `0005_wp30c_c1_shared_backfill` | `14` | `397` | `248` | None |
| 6 | `0005_wp30c_c1_shared_backfill` | `0006_wp30c_c2_semantic_backfill` | `0` | `3.126s` | `0006_wp30c_c2_semantic_backfill` | `14` | `397` | `248` | None |
| 7 | `0006_wp30c_c2_semantic_backfill` | `0007_wp30c_c3_scc_domains` | `0` | `4.106s` | `0007_wp30c_c3_scc_domains` | `22` | `473` | `248` | None |
| 8 | `0007_wp30c_c3_scc_domains` | `0008_wp30c_c3_scc_backfill` | `0` | `3.196s` | `0008_wp30c_c3_scc_backfill` | `22` | `473` | `248` | None |
| 9 | `0008_wp30c_c3_scc_backfill` | `0009_wp30c_c4_envelope_deepen` | `0` | `3.569s` | `0009_wp30c_c4_envelope_deepen` | `22` | `473` | `248` | None |

---

## 3. Recovery & Rollback Assessment

- **Zero failures occurred**; no rollback was required.
- Authoritative point-in-time recovery point remains verified backup `backend/backups/scc_dev_pre_wp30c_c6_promo_20261231_052631.dump` (SHA-256 `0A311282EC0AA2C89E6BF6A73BBB6B11ABA2B042085E6821354D732E8A6907AD`), which passed disposable `pg_restore` verification with `100%` parity in Stage A.
