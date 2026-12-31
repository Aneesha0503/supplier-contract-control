# WP-30C Stage C3 — Reconciliation, Cross-Domain Integrity, PG 16/18 & Rollback Report

**Work Package:** WP-30C — Stage C3 (Wave 5: Eight SCC-Owned Domain Schema Integration)  
**Final Verdict:** **`PASS`**  
**Date:** 2026-12-30

---

## 1. Historical Data Backfill Reconciliation (`0008_wp30c_c3_scc_backfill` on `scc_v4_wp30c_sandbox`)

| Target SCC-Owned Table | Source `public.*` Table (Preserved Untouched) | Source Rows | Target Rows | Reconciliation |
|---|---|---:|---:|---|
| `integration.source_systems` | `public.source_systems` | 1 | 1 | **100% MATCH** |
| `integration.source_records` | `public.ingestion_events` | 26 | 26 | **100% MATCH** |
| `integration.sync_cursors` | `public.source_sync_checkpoints` | 16 | 16 | **100% MATCH** |
| `mapping.source_entity_links` | `public.external_entity_mappings` | 2 | 2 | **100% MATCH** |
| `obligation.obligations` | `public.obligations` | 2 | 2 | **100% MATCH** |
| `evidence.evidence_items` | `public.evidence_items` | 1 | 1 | **100% MATCH** |
| `assurance.evaluation_results` | `public.assurance_checks` | 123 | 123 | **100% MATCH** |
| `assurance.assurance_cases` | `public.assurance_cases` | 2 | 2 | **100% MATCH** |
| `assurance.case_approvals` | `public.approval_workflows` | 1 | 1 | **100% MATCH** |
| `configuration.rule_definitions` | `public.organization_settings` | 2 | 2 | **100% MATCH** |
| **Total Historical Rows Backfilled** | **10 tables** | **176** | **176** | **100% MATCH (`0` LOSS)** |

---

## 2. Dual-Engine PG `18.7` & PG `16.16` Verification Matrix

| Check | PG `18.7` (`scc_v4_wp30c_sandbox`) | PG `16.16` (Disposable `postgres:16-alpine`) | Status |
|---|---|---|---|
| Upgrade `0007` → `0008` | Exit `0` | Exit `0` (full `0001` → `0008`) | **PASS** |
| 8 SCC schemas / 76 tables / 76 forced RLS / 14 append-only triggers | `8 / 76 / 76 / 14` | `8 / 76 / 76 / 14` | **PASS** |
| `scc_app` grants | `SELECT: 76`, `INSERT: 76`, `UPDATE: 62`, `DELETE: 0` | Identical | **PASS** |
| Live append-only tamper check (`UPDATE` on `analytics.metric_snapshots` as `postgres`) | Blocked (`append-only` exception) | Blocked (`append-only` exception) | **PASS** |
| Cross-domain FK join (`assurance.assurance_cases` ↔ `contract.contracts` ↔ `supplier.suppliers`) | `2/2` cases resolved cleanly | Verified | **PASS** |
| SCC-owned RLS isolation probe (`scc_app`: `obligation.obligations`, `assurance.assurance_cases`) | Unset: `(0, 0)`; Tenant A: `(2, 1)`; Tenant B: `(0, 1)` | Unset: `(0, 0)` | **PASS** |
| Rollback (`alembic downgrade 0006_wp30c_c2_semantic_backfill` → `upgrade head`) | Exit `0` | Exit `0` | **PASS** |
| `test_tenant_security_b1_tsec.py` (`TSEC-01`–`TSEC-15` + 3 regressions) | **`18 passed in 2.74s`** | **`18 passed in 3.09s`** | **PASS** |
| Protected DBs (`supplier_contract_control`, `supplier_contract_control_test`) | Both untouched at `['0001_v4_baseline']`, `scc_schemas = 0` | Container destroyed cleanly | **PASS** |
