# SCC Task 27A — V4 Business Workflow & End-to-End Scenario Gap Report

**Document ID:** `SCC-27A-WFL`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSV:** [SCC_V4_END_TO_END_SCENARIO_CROSSWALK.csv](SCC_V4_END_TO_END_SCENARIO_CROSSWALK.csv) (`14` business scenarios `C01`–`R02` + `15` cross-cutting requirements `X01`–`X15` = `29` rows)

---

## 1. End-to-End Chain Model (`SOURCE → AUDIT`)

Every SCC business scenario must operate continuously across 7 stages without in-memory breaks, silent mock fallbacks, or lost provenance:

`SOURCE (ERP/DMS/QMS/Mail/EAM/Risk)` → `INGEST (0012)` → `NORMALIZE & MAP (mapping)` → `CORRELATE (0013 + correlation_links)` → `EVALUATE (v4_evaluation_runs + v4_findings)` → `CASE & COMMS (v4_assurance_cases + v4_comm_*)` → `AUDIT & ANALYTICS (audit_logs + v4_kpi_snapshots)`

---

## 2. Readiness of the 14 Core Business Scenarios (`C01`–`R02`)

| Scenario | Business Case | Current Status | Working Today | Blocking Gaps to Full V4 | Target Work Package |
|---|---|---|---|---|---|
| **`C01`** | Contract Price Amendment Mismatch | `PARTIAL_OPERATIONAL` | ApexERP/ApexDMS ingest adapter (`16C`), temporal contract authority (`16B`), Decimal variance calc, case escalation (`assurance_cases` + `correlation_links`) | `supplier_assurance_eval.py` still in-memory; V4 UI still split between legacy screens and `/v4-command-center` | `WP-27B`, `WP-27C`, `WP-28C` |
| **`C02`** | Volume Rebate & Tiered Discount Leakage | `GAP` | Legacy contracts/invoices exist | `commercial` domain 0% implemented (`v4_volume_rebate_tiers`, `v4_rebate_accruals` missing) | `WP-27D` |
| **`C03`** | Unauthorized / Unexecuted Amendment Billing | `PARTIAL` | `0010` amendment lifecycle + SoD + temporal authority | Needs cutover to `v4_evaluation_runs`/`v4_findings` + unified V4 UI | `WP-27C`, `WP-28C` |
| **`C04`** | Expired Contract Continued Ordering | `PARTIAL` | Temporal validity window check in `ContractAuthorityEngine` | Missing continuous monitoring expiry alert runner (`v4_monitoring_rules` → `v4_alert_events`) | `WP-28D` |
| **`C05`** | Tooling Amortization Overcharge | `GAP` | None | Missing `v4_tooling_amortizations` in `commercial` domain | `WP-27D` |
| **`P01`** | 3-Way Match Quantity / Short-Delivery Overbilling | `PARTIAL` | Legacy Goods Assurance rules + PO/GRN/Invoice tables | Missing `contract_line_id` FK, `v4_delivery_schedules`, `v4_advance_shipping_notices`, and V4 evaluation persistence | `WP-27C`, `WP-28A` |
| **`P02`** | Late Delivery SLA & Commercial Penalty | `GAP` | Legacy PO/GRN dates | Missing `v4_delivery_schedules`, `v4_commercial_penalties`, and automated SLA breach evaluator | `WP-27D`, `WP-28A` |
| **`Q01`** | Defective Goods Invoiced Without Credit/Replacement | `PARTIAL` | Legacy `quality_inspections`, `non_conformance_reports`, `credit_notes` | Missing `v4_defective_replacement_links`, `v4_evidence_assessments`, V4 evaluation cutover | `WP-27C`, `WP-28A` |
| **`Q02`** | Expired Quality Certification / Failed PPAP | `GAP` | None | Missing `v4_quality_profiles`, `v4_supplier_certificates`, `v4_ppap_submissions` | `WP-28A` |
| **`M01`** | Maintenance / EAM Work Order & Service SLA | `PARTIAL` | `0018` `v4_maintenance_assets`, `v4_pm_plans`, `v4_work_order_task_results` + Services Assurance | Missing EAM connector, PM schedule breach rules, and V4 UI workbench | `WP-28C`, `WP-28D` |
| **`F01`** | Multi-Currency FX & Duplicate/Credit-Note Reconciliation | `PARTIAL` | `0018` append-only `v4_fx_rate_sets`, `v4_invoices`, `v4_payments`, legacy credit/debit notes | Missing FX variance rule pack, Treasury connector, and unified recovery ledger | `WP-28A`, `WP-28D` |
| **`T01`** | Tariff / Customs Duty Pass-Through Variance | `PARTIAL_DEFERRED` | `0018` `v4_tariff_measures` | 7 additional `trade` entities deferred to Phase 2C under `PO-05` | `WP-29B` |
| **`R01`** | Sanctioned / High-Risk Supplier Screening Override | `PARTIAL` | `0018` `v4_sanctions_screenings`, `v4_risk_exposure_snapshots` | Missing RBAC + SoD + `audit_logs` on `/api/v1/v4/global-automotive/*` (`WP-27B`); `beneficial_ownership_links` blocked | `WP-27B`, `WP-29B` |
| **`R02`** | Warranty Claim Cost Recovery | `PARTIAL` | `0018` `v4_warranty_terms`, `v4_warranty_claims` | Missing automated warranty-to-invoice recovery workflow and V4 UI case linkage | `WP-27C`, `WP-28C` |

---

## 3. Cross-Cutting Requirements Summary (`X01`–`X15`)

- **Strong Today:** Multi-tenant PostgreSQL RLS (`110` policies / `0` unforced), `scc_app` least-privilege parity (`0011` + `db_privileges.py`), worker lease fencing (`R-01`) and atomic DLQ (`R-03`) on `0012`, same-session PG correlation atomicity (`23B-R`), and exact `Decimal` financial math.
- **Immediate Hardening Needed (`WP-27B` / `WP-27C`):** Granular RBAC on all `36` `/api/v1/v4/*` endpoints, SoD enforcement on V4 approvals, transactional `audit_logs` emission on V4 writes, and elimination of `InMemoryEvaluationRepository`.
- **Governance-Gated (`PO-03`, `D11`, `D12`):** Deletion tombstones, retention policies, legal holds, and cross-region tenant residency.
