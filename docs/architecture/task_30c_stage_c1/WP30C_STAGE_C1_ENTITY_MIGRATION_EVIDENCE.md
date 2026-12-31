# WP-30C Stage C1 — Entity-by-Entity Adoption & Backfill Reconciliation Evidence

**Work Package:** WP-30C — Stage C1 (13 MockEnv Shared-Domain Adoption)  
**Target Verified:** `scc_v4_wp30c_sandbox` (`PostgreSQL 18.7`) & Disposable `postgres:16-alpine` (`PostgreSQL 16.16`)  
**Date:** 2026-12-30

---

## 1. 13 Shared-Domain Physical Adoption Summary (`149` Tables — `0` Column Diffs vs. MockEnv_SCC)

| # | Schema | Adopted Tables | Forced RLS Tables | Append-Only Triggers | Status |
|---:|---|---:|---:|---:|---|
| 1 | `platform` | 12 | 10 (`tenants` Modified Option A; `permissions` global ref) | 1 (`audit_events`) | **ADOPTED & VERIFIED** |
| 2 | `organisation` | 11 | 11 | 0 | **ADOPTED & VERIFIED** |
| 3 | `commercial` | 10 | 10 | 0 | **ADOPTED & VERIFIED** |
| 4 | `supplier` | 15 | 15 | 1 (`supplier_status_history`) | **ADOPTED & VERIFIED** |
| 5 | `document` | 9 | 9 | 0 | **ADOPTED & VERIFIED** |
| 6 | `contract` | 23 | 23 | 1 (`contract_events`) | **ADOPTED & VERIFIED** |
| 7 | `procurement` | 11 | 11 | 0 | **ADOPTED & VERIFIED** |
| 8 | `quality` | 11 | 11 | 0 | **ADOPTED & VERIFIED** |
| 9 | `maintenance` | 9 | 9 | 0 | **ADOPTED & VERIFIED** |
| 10 | `finance` | 14 | 14 | 1 (`credit_recovery_events`) | **ADOPTED & VERIFIED** |
| 11 | `trade` | 8 | 8 | 0 | **ADOPTED & VERIFIED** |
| 12 | `risk` | 9 | 9 | 0 | **ADOPTED & VERIFIED** |
| 13 | `communication` | 7 | 7 | 0 | **ADOPTED & VERIFIED** |
| **Total** | **13 schemas** | **149** | **147** | **4** | **`0` DIFFS VS MOCKENV** |

*MockEnv's simulation-only `public.v4_simulation_state` table is intentionally excluded from SCC.*

---

## 2. Historical Data Backfill Reconciliation (`0005_wp30c_c1_shared_backfill` on `scc_v4_wp30c_sandbox`)

| Source Table (`public.*` — Preserved Untouched) | Target Shared Table | Source Rows | Target Rows | Reconciliation |
|---|---|---:|---:|---|
| `public.organizations` | `platform.tenants` | 2 | 2 | **100% MATCH** |
| `public.users` | `platform.users` | 7 | 7 | **100% MATCH** |
| `public.organizations` | `organisation.organisations` | 2 | 2 | **100% MATCH** |
| `public.legal_entities` | `organisation.legal_entities` | 3 | 3 | **100% MATCH** |
| `public.plants` | `organisation.sites` | 4 | 4 | **100% MATCH** |
| `public.suppliers` | `supplier.suppliers` | 4 | 4 | **100% MATCH** |
| `public.contracts` | `contract.contracts` | 4 | 4 | **100% MATCH** |
| `public.contract_versions` | `contract.contract_versions` | 4 | 4 | **100% MATCH** |

*Zero legacy `public.*` tables were dropped, renamed, or truncated (`ODD-03` coexistence preserved).*
