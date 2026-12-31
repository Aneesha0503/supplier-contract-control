# WP-30C Stage C2 — PG 16/18 Verification, RLS, Rollback & Compatibility Report

**Work Package:** WP-30C — Stage C2 (Wave 4: Seven Semantic Mismatch Migrations)  
**Final Verdict:** **`PASS`**  
**Date:** 2026-12-30

---

## 1. Dual-Engine Verification Matrix (PG `18.7` Sandbox + Disposable PG `16.16`)

| Verification Check | PG `18.7` (`scc_v4_wp30c_sandbox`) | PG `16.16` (Disposable `postgres:16-alpine`) | Status |
|---|---|---|---|
| `alembic upgrade head` (`0005` → `0006_wp30c_c2_semantic_backfill`) | Exit `0` | Exit `0` (full `0001` → `0006`) | **PASS** |
| All 7 semantic source-to-target row reconciliations | `9/9` table pairs `100% MATCH` | `9/9` table pairs `100% MATCH` | **PASS** |
| Referential integrity (orphan & duplicate queries) | `0` orphans, `0` duplicates | `0` orphans, `0` duplicates | **PASS** |
| Shared-schema RLS probe (`scc_app`, unset GUC) | `0` rows across `document_assets`, `service_entry_lines`, `inspections`, `work_orders` | `0` rows (fail-closed) | **PASS** |
| Shared-schema RLS isolation (`scc_app`, Tenant A vs Tenant B) | Tenant A: `2` docs, `2` SES lines, `2` inspections, `3` WOs; Tenant B: `1` doc, `0` Tenant A leakage | Verified isolated | **PASS** |
| Rollback (`alembic downgrade 0005_wp30c_c1_shared_backfill` → `upgrade head`) | Exit `0` (zero `public.*` data loss) | Exit `0` | **PASS** |
| `test_tenant_security_b1_tsec.py` (`TSEC-01`–`TSEC-15` + 3 regressions) | **`18 passed in 2.82s`** | **`18 passed in 3.57s`** | **PASS** |
| Protected DBs (`supplier_contract_control`, `supplier_contract_control_test`) | Both untouched at `['0001_v4_baseline']` | Container destroyed cleanly | **PASS** |
| Protected objects (`public.correlation_links`, `public.audit_logs`) & `R-01`/`R-03` | Intact (`test_b1_reg_02` & `test_b1_reg_03` pass); `R-01`/`R-03` formally `OPEN` | Intact | **PASS** |
