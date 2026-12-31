# WP-30C Stage C6-A — Table-by-Table Legacy Retirement Eligibility Register

**Work Package:** WP-30C — Stage C6-A: Legacy Retirement Readiness & Promotion Assessment  
**Source Evidence:** Live `scc_v4_wp30c_sandbox` (`0009_wp30c_c4_envelope_deepen`) + `backend/app/` AST/reference scan + `WP30A_COMPLETE_SCC_DATABASE_OBJECT_INVENTORY.csv`  
**Date:** 2026-12-30

---

## 1. Permanently Excluded Protected Objects (NEVER Eligible for Retirement)

| Table (`public.*`) | Live Rows | Forced RLS | Protection Rule | Eligibility |
|---|---:|---|---|---|
| `public.correlation_links` | Live protected | `True` | **Absolute invariant** — never drop, rename, truncate, or alter | **PERMANENTLY EXCLUDED** |
| `public.audit_logs` | Live protected | `True` | **Protected compliance ledger (`ODD-04`)** — `prevent_audit_log_mutation` trigger, powers SoD | **PERMANENTLY EXCLUDED** |
| `public.alembic_version` | `1` | `False` | **Migration metadata** — DBA-owned (`postgres`), revoked from `scc_app` | **PERMANENTLY EXCLUDED** |
| `public.organizations` | `2` | `False` | **FK parent of `public.correlation_links(organization_id)`** — 1:1 synced with `platform.tenants` (`ODD-06`) | **PERMANENTLY CONSTRAINED (DO NOT RETIRE)** |

---

## 2. All 26 `LEGACY REVIEW` Tables — Full Retirement Eligibility Register

> **Rule:** *No table may be retired merely because it appears unused or has 0 rows.* Every table below is evaluated across live row count, FK count, forced RLS, active app/API/service/worker references, canonical replacement, data reconciliation, and rollback feasibility.

| # | Legacy Table (`public.*`) | Business Purpose | Live Rows | FKs | Forced RLS | Active Refs (API / Svc / Wrk / Live Files) | Canonical V4 Replacement | Data Reconciled? | Audit / Provenance | Rollback Feasibility | Retirement Eligibility |
|---|---|---|---:|---:|---|---|---|---|---|---|---|
| 1 | `assurance_checks` | Pre-V4 rule check results | 123 | 3 | Yes | 0 / 4 / 0 / **6** | `assurance.evaluation_results` | No (legacy rows only in `public`) | Preserved via `public.audit_logs` | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 2 | `assurance_runs` | Pre-V4 assurance batch runs | 3 | 8 | Yes | 2 / 5 / 0 / **7** | `assurance.evaluation_runs` | No | Preserved via `public.audit_logs` | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 3 | `cross_source_correlation_audit` | Correlation audit log (Task 18B) | 0 | 3 | Yes | 0 / 1 / 0 / **2** | `mapping.correlation_audit` | N/A (0 rows) | Append-only audit | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 4 | `cross_source_correlation_history` | Correlation history (Task 18B) | 0 | 3 | Yes | 0 / 1 / 0 / **2** | `mapping.correlation_history` | N/A (0 rows) | Provenance lineage | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 5 | `documents` | Pre-V4 document registry | 3 | 16 | Yes | 3 / 5 / 2 / **23** | `document.document_assets` + `document_versions` | Yes (Stage C2 `0006`) | Source IDs preserved in C2 | Cold archive required | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 6 | `external_entity_mappings` | Legacy external ID crosswalk | 2 | 5 | Yes | 1 / 3 / 0 / **8** | `mapping.entity_crosswalks` | No | Source lineage | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 7 | `external_master_mappings` | Legacy master entity crosswalk | 2 | 7 | Yes | 1 / 3 / 0 / **5** | `mapping.entity_crosswalks` | No | Source lineage | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 8 | `ingestion_batches` | Pre-V4 ingestion batch header | 5 | 3 | Yes | 1 / 3 / 1 / **2** | `integration.ingestion_runs` | No | Batch provenance | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6; R-01/R-03 OPEN)** |
| 9 | `ingestion_events` | Pre-V4 ingestion event log | 26 | 3 | Yes | 1 / 3 / 1 / **7** | `integration.ingestion_events` | No | Event provenance | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6; R-01/R-03 OPEN)** |
| 10 | `obligation_state_transitions` | Obligation lifecycle history | 0 | 2 | Yes | 0 / 2 / 0 / **4** | `obligation.obligation_status_history` | N/A (0 rows) | Audit history | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 5, 6)** |
| 11 | `organization_settings` | Legacy org configuration KV | 2 | 1 | Yes | 1 / 2 / 0 / **2** | `configuration.configuration_sets` | No | Config audit | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 12 | `organizations` | Legacy tenant/org root | 2 | 0 | No | 2 / 3 / 1 / **18** | `platform.tenants` (1:1 synced) | Yes (Stage B1/C1) | Protected FK parent of `correlation_links` | **Cannot drop while `correlation_links` FK exists** | **PERMANENTLY CONSTRAINED (DO NOT RETIRE)** |
| 13 | `quarantined_records` | Legacy ingestion quarantine | 0 | 7 | Yes | 1 / 3 / 1 / **5** | `integration.dead_letter_records` | N/A (0 rows) | Quarantine audit | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6; R-03 OPEN)** |
| 14 | `recovery_claims` | Legacy commercial recovery claims | 0 | 2 | Yes | 3 / 0 / 0 / **2** | `assurance.recovery_claims` | N/A (0 rows) | Financial audit | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 15 | `service_incidents` | Legacy service SLA incidents | 1 | 8 | Yes | 0 / 3 / 0 / **3** | `quality.nonconformance_reports` / `monitoring.alerts` | No | Incident audit | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 16 | `service_milestones` | Legacy service delivery milestones | 0 | 9 | Yes | 0 / 3 / 0 / **4** | `contract.contract_milestones` | N/A (0 rows) | Contract provenance | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 5, 6)** |
| 17 | `service_rate_cards` | Legacy service rate schedules | 2 | 7 | Yes | 0 / 3 / 0 / **5** | `commercial.price_lists` / `rate_cards` | No | Commercial pricing history (`PO-04-V4`) | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 18 | `service_sla_measurements` | Legacy SLA metric records | 1 | 11 | Yes | 0 / 3 / 0 / **4** | `monitoring.sla_measurements` | No | SLA audit | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 19 | `service_timesheets` | Legacy T&M timesheets | 0 | 11 | Yes | 0 / 3 / 0 / **3** | `procurement.service_entries` | N/A (0 rows) | Service entry provenance | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 5, 6)** |
| 20 | `supplier_email_messages` | Legacy supplier email log | 1 | 8 | Yes | 0 / 3 / 0 / **4** | `communication.messages` | No | Communication audit | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 21 | `suppliers` | Legacy supplier master | 4 | 3 | Yes | 3 / 6 / 0 / **23** | `supplier.suppliers` | Yes (Stage C1 `0005`) | Source IDs preserved | Cold archive required | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 22 | `transactions` | Legacy unified transaction ledger | 1 | 4 | Yes | 0 / 6 / 2 / **6** | `finance.invoices` / `procurement.purchase_orders` | No | Financial audit | Cold archive required | **INELIGIBLE (HOLD — Gates 1–6)** |
| 23 | `v4_identity_merge_candidates` | Pre-WP30C V4 merge candidates | 0 | 1 | Yes | 1 / 0 / 0 / **3** | `mapping.identity_merge_candidates` | N/A (0 rows) | MDM lineage | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 24 | `v4_monitoring_rules` | Pre-WP30C V4 monitoring rules | 0 | 1 | Yes | 1 / 0 / 0 / **3** | `monitoring.monitoring_rules` | N/A (0 rows) | Rule audit | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 3, 5, 6)** |
| 25 | `v4_site_holidays` | Pre-WP30C V4 site holidays | 0 | 2 | Yes | 0 / 0 / 0 / **2** | `organisation.site_calendars` | N/A (0 rows) | Reference data | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 5, 6)** |
| 26 | `v4_supplier_identifiers` | Pre-WP30C V4 supplier IDs | 0 | 2 | Yes | 0 / 0 / 0 / **2** | `supplier.supplier_identifiers` | N/A (0 rows) | MDM lineage | Cold archive + schema DDL | **INELIGIBLE (HOLD — Gates 2, 5, 6)** |

---

## 3. Eligibility Tally

- **Eligible for immediate retirement:** **`0` of `26`**
- **Permanently constrained (must remain in coexistence):** **`1`** (`public.organizations`)
- **Ineligible — held pending Wave 7B cutover & Gates 1–6:** **`25`**
- **Permanently excluded protected objects:** **`3`** (`public.correlation_links`, `public.audit_logs`, `public.alembic_version`)
