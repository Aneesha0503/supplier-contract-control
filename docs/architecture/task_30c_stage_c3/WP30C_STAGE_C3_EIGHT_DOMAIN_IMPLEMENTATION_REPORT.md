# WP-30C Stage C3 — Eight SCC-Owned Domain Implementation Report

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30C — Stage C3 (Wave 5: Eight SCC-Owned Domain Schema Integration)  
**Authorization:** `GATE-30C-06C3 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Migrations Created:**
- `backend/alembic/versions/0007_wp30c_c3_scc_domains.py` (`revision = "0007_wp30c_c3_scc_domains"`, `25` chars ≤ `32`, `down_revision = "0006_wp30c_c2_semantic_backfill"`)
- `backend/alembic/versions/0008_wp30c_c3_scc_backfill.py` (`revision = "0008_wp30c_c3_scc_backfill"`, `26` chars ≤ `32`, `down_revision = "0007_wp30c_c3_scc_domains"`)  
**Date:** 2026-12-30

---

## 1. Eight SCC-Owned Domain Reports (`76` Canonical Entities — Completing the 21-Domain / 228-Table Unified V4 Catalog)

| # | SCC-Owned Schema | Entities Created | Forced RLS | Append-Only Triggers | Cross-Domain FKs & Governance Controls |
|---:|---|---:|---:|---:|---|
| **1** | `integration` | `13` | `13` | `1` (`source_record_versions`) | `source_records` & `sync_cursors` → `source_systems(tenant_id, id)`. Physical schema only — **no production cutover, no live connectors activated, `R-01` & `R-03` remain formally `OPEN`** |
| **2** | `mapping` | `6` | `6` | `1` (`identity_merge_events`) | `source_entity_links` → `integration.source_systems(tenant_id, id)` & `supplier.suppliers(tenant_id, id)`; `public.correlation_links` preserved untouched |
| **3** | `obligation` | `11` | `11` | `2` (`obligation_versions`, `obligation_resolutions`) | `obligations` → `contract.contracts(tenant_id, id)` & `contract.contract_versions(tenant_id, id)` |
| **4** | `evidence` | `7` | `7` | `2` (`evidence_versions`, `evidence_provenance_events`) | `evidence_items` → `document.document_assets(tenant_id, id)` & `obligation.obligations(tenant_id, id)` |
| **5** | `assurance` | `16` | `16` | `2` (`case_events`, `case_sla_events`) | `assurance_cases` → `supplier.suppliers`, `contract.contracts`, `obligation.obligations`; `evaluation_results` → `obligation.obligations`; `case_approvals` → `assurance_cases` |
| **6** | `monitoring` | `7` | `7` | `1` (`monitoring_events`) | Tenant-scoped monitoring profiles, alerts, renewal calendars, obligation deadlines |
| **7** | `configuration` | `10` | `10` | `2` (`rule_versions`, `scenario_runs`) | Tenant-scoped rule definitions, tolerance profiles, approval matrices, auditable configuration approvals |
| **8** | `analytics` | `6` | `6` | `3` (`metric_snapshots`, `report_runs`, `data_lineage_edges`) | Immutable metric snapshots, report runs, and data lineage edges |
| **Total** | **8 SCC schemas** | **`76`** | **`76`** | **`14`** | `scc_app`: `SELECT: 76`, `INSERT: 76`, `UPDATE: 62`, `DELETE: 0` |

**Unified V4 Catalog Achieved:** `13` shared schemas (`149` tables) + `8` SCC-owned schemas (`76` tables) + `3` protected `public.*` objects (`correlation_links`, `audit_logs`, `alembic_version`) = **`228` canonical V4 tables across `21` domain schemas + `public`**.
