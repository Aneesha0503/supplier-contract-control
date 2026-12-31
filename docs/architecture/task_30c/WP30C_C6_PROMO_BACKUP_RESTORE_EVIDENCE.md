# WP-30C `GATE-30C-06C6-PROMO` — Fresh Backup & Restore Verification Evidence (Phase 3)

**Work Package:** WP-30C — `GATE-30C-06C6-PROMO` (Stage A)  
**Target Database Backed Up:** `supplier_contract_control` (read-only dump; zero writes to source DB)  
**Date:** 2026-12-31  
**Backup & Restore Verdict:** **`PASS (100% PARITY VERIFIED)`**

---

## 1. Fresh Custom-Format Backup Metadata

| Field | Verified Value |
|---|---|
| **Exact Backup Path** | `c:\Users\Uday\Desktop\POC_December\backend\backups\scc_dev_pre_wp30c_c6_promo_20261231_052631.dump` |
| **Backup Format** | PostgreSQL Custom Format (`pg_dump -Fc`) |
| **Backup Size** | `1,551,061` bytes |
| **SHA-256 Checksum** | `0A311282EC0AA2C89E6BF6A73BBB6B11ABA2B042085E6821354D732E8A6907AD` |
| **`pg_dump` Version** | `pg_dump (PostgreSQL) 18.7` |
| **`pg_restore --list` TOC Entries** | `2,761` |
| **Prior Stage B0 Backup Preserved?** | **YES** — `scc_dev_pre_wp30c_stage_b0_20261230_202630.dump` remains untouched alongside all historical backups |

---

## 2. Disposable Database Restore Verification

- **Disposable Restore Target:** `scc_c6_promo_restore_test_*` (created on local PG `18.7`, restored via `pg_restore --no-owner --role=postgres`, fingerprinted, then cleanly dropped in `finally:`).
- **`pg_restore` Exit Code:** **`0`** (zero errors).
- **12-Metric Schema & Data Fingerprint Parity:** **`ALL_MATCHED = True`** (`alembic_version=['0001_v4_baseline']`, `schema_count=1`, `table_count=248`, `column_count=4945`, `index_count=873`, `fk_count=598`, `rls_policy_count=240`, `rls_forced_tables=240`, `trigger_count=34`, `function_count=17`, `total_public_rows=434`, `non_empty_public_tables=56`).
- **Protected Objects in Restored Database:**
  - `public.correlation_links`: `0` rows, `18` cols — **MATCH**
  - `public.audit_logs`: `69` rows — **MATCH**
  - `public.alembic_version`: `1` row (`0001_v4_baseline`) — **MATCH**
