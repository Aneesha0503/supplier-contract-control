# SCC Task 27A — V4 Domain & Entity Conformance Report

**Document ID:** `SCC-27A-DOM`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Source of Truth CSV:** [SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv](SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv) (`225` entities across `21` V4 domains)

---

## 1. Portfolio Conformance Summary

Across all `225` canonical entities defined in **SCC Canonical Data Schema v4.0**:

| Conformance Status | Count | % of 225 | Definition |
|---|---:|---:|---|
| `COMPLETE` | **11** | **4.9%** | V4 PostgreSQL table + SQLAlchemy ORM + forced RLS + V4 FastAPI router + live UI + PG verification |
| `PARTIAL` | **34** | **15.1%** | V4 table/ORM/API present, but missing canonical columns, workflows, RBAC/audit, or dedicated UI |
| `LEGACY_REUSE` | **49** | **21.8%** | Actively served by battle-tested legacy tables (`0001`–`0013`), awaiting V4 cutover/adapter |
| `MISSING` | **98** | **43.6%** | Not yet implemented in PostgreSQL, ORM, API, or UI |
| `BLOCKED` | **4** | **1.8%** | Blocked on unresolved governance/schema decisions (`PO-03`, `D12`, beneficial ownership legal scope) |
| `DEFERRED` | **29** | **12.9%** | Deferred to Phase 2C Global Automotive scope under `PO-05` |
| **TOTAL** | **225** | **100.0%** | Active footprint (`C + P + L`) = **94 / 225 (41.8%)**; V4-native (`C + P`) = **45 / 225 (20.0%)** |

---

## 2. All 21 V4 Domains — Conformance Matrix

| # | V4 Domain | Entities | C | P | L | M | B | D | Primary Existing Tables | Key Gap Summary |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| 1 | `platform` | 12 | 1 | 6 | 2 | 0 | 3 | 0 | `v4_tenants`, `v4_users`, `v4_roles`, `v4_permissions`, `audit_logs` | `tenant_regions`, `retention_policies`, `legal_holds` blocked on `PO-03`/`D12` |
| 2 | `organisation` | 11 | 2 | 1 | 2 | 3 | 0 | 3 | `v4_legal_entities`, `v4_plants`, `v4_business_units`, `organizations` | Cost centers, purchasing orgs, storage locations missing; 3 deferred |
| 3 | `supplier` | 15 | 3 | 1 | 0 | 7 | 0 | 4 | `v4_suppliers`, `v4_supplier_sites`, `v4_supplier_contacts`, `v4_supplier_bank_accounts` | Certifications, scorecards, diversity, parent-child hierarchies missing |
| 4 | `integration` *(Focus)* | 13 | 0 | 0 | 9 | 4 | 0 | 0 | `source_systems`, `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`, `source_sync_checkpoints` | No V4 webhook intake, deletion tombstones (`D11`), or schema drift monitor |
| 5 | `mapping` *(Focus)* | 6 | 1 | 2 | 2 | 1 | 0 | 0 | `v4_ref_currencies`, `v4_ref_uoms`, `v4_identity_merge_candidates`, `correlation_records` | Missing immutable `identity_merge_events` audit ledger |
| 6 | `document` | 9 | 0 | 1 | 4 | 4 | 0 | 0 | `documents`, `document_extraction_runs`, `document_extracted_facts`, `v4_document_blobs` | Missing V4 document classification taxonomy & OCR provenance alignment |
| 7 | `contract` | 23 | 0 | 6 | 6 | 11 | 0 | 0 | `contracts`, `contract_versions`, `contract_amendments`, `v4_contract_lines`, `v4_price_schedules` | `PO-04` split between legacy rates and `v4_contract_lines`; 11 sub-entities missing |
| 8 | `commercial` *(Focus)* | 10 | 0 | 0 | 0 | 6 | 0 | 4 | *(None — 0% implemented)* | Entire domain missing: escalations, volume rebates, tooling amortization, penalties |
| 9 | `procurement` *(Focus)* | 11 | 0 | 0 | 6 | 5 | 0 | 0 | `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `service_entry_sheets` | Missing `contract_line_id` FKs, delivery schedules, ASNs, returns, blanket releases |
| 10 | `quality` *(Focus)* | 11 | 0 | 1 | 2 | 5 | 0 | 3 | `v4_warranty_claims`, `quality_inspections`, `non_conformance_reports` | Missing quality profiles, certificates, PPAP/APQP, replacement links |
| 11 | `maintenance` | 9 | 0 | 3 | 1 | 5 | 0 | 0 | `v4_eam_assets`, `v4_work_orders`, `v4_service_contracts` | Missing PM schedules, spare-part catalogs, downtime SLA logs |
| 12 | `finance` | 14 | 3 | 0 | 4 | 6 | 0 | 1 | `v4_invoices`, `v4_invoice_lines`, `v4_payments`, `invoices`, `credit_notes`, `debit_notes` | Missing FX rate tables, accrual schedules, recovery ledgers, tax breakdowns |
| 13 | `trade` | 8 | 0 | 1 | 0 | 0 | 0 | 7 | `v4_customs_declarations` | 7 global trade compliance entities deferred to Phase 2C (`PO-05`) |
| 14 | `risk` | 9 | 1 | 1 | 0 | 0 | 1 | 6 | `v4_sanctions_screenings`, `v4_risk_assessments` | `beneficial_ownership_links` blocked; 6 ESG/geopolitical entities deferred |
| 15 | `obligation` | 11 | 0 | 1 | 1 | 9 | 0 | 0 | `obligations`, `v4_obligations` | Missing obligation templates, milestones, evidence bindings, breach rules, escalations |
| 16 | `evidence` *(Focus)* | 7 | 0 | 0 | 2 | 5 | 0 | 0 | `correlation_links` *(PRESERVED)*, `correlation_evidence_refs` | Missing V4 `evidence_bundles`, `evidence_assessments`, `evidence_chain_links` |
| 17 | `assurance` | 16 | 0 | 3 | 5 | 8 | 0 | 0 | `v4_evaluation_runs`, `v4_findings`, `v4_assurance_cases`, `dispute_cases` | Legacy `supplier_assurance_eval.py` still uses `InMemoryEvaluationRepository` |
| 18 | `communication` | 7 | 0 | 2 | 1 | 3 | 0 | 1 | `v4_comm_threads`, `v4_comm_messages`, `supplier_emails` | Missing templates, delivery receipts, SLA response timers |
| 19 | `monitoring` | 7 | 0 | 2 | 0 | 5 | 0 | 0 | `v4_monitoring_rules`, `v4_alert_events` | Missing anomaly baselines, digest schedules, escalation policies |
| 20 | `configuration` | 10 | 0 | 2 | 2 | 6 | 0 | 0 | `v4_rule_packs`, `v4_feature_flags`, `system_settings` | Missing tolerance matrices, approval hierarchies, currency/calendar configs |
| 21 | `analytics` | 6 | 0 | 1 | 0 | 5 | 0 | 0 | `v4_kpi_snapshots` | Missing spend cubes, leakage attribution, supplier benchmarking, executive rollups |

---

## 3. Deep-Dive on the 6 Priority Focus Domains

### 3.1 `integration` (`0` C, `0` P, `9` L, `4` M — 13 Entities)
- **Current Strength:** Migration `0012_ingestion_orchestration` provides production-grade PostgreSQL queueing (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`) hardened by Tasks 23/23A/23B/23B-R with PostgreSQL `clock_timestamp()` worker lease fencing (`R-01`) and atomic failed-job/DLQ commits (`R-03`).
- **Critical Gaps:** Missing `v4_webhook_endpoints`, `v4_webhook_deliveries`, `v4_source_deletion_tombstones` (blocked on `D11`), and `v4_connector_schema_drift`. Connectors currently cover only the `4` synthetic Apex providers; `7` enterprise source families remain unbuilt.
- **Alignment Action:** Retain `0012` tables as the durable queue backbone; extend via additive Migration `0021` (`WP-28B`) once `D11` is approved.

### 3.2 `mapping` (`1` C, `2` P, `2` L, `1` M — 6 Entities)
- **Current Strength:** Wave 1–2 established `v4_ref_*` lookup tables (`COMPLETE`), `v4_identity_merge_candidates` (`PARTIAL`), and Migration `0013` provides PostgreSQL-backed cross-source correlation (`correlation_records`, `correlation_evidence_refs`, `correlation_decisions`).
- **Critical Gaps:** Missing append-only `identity_merge_events` (needed to audit golden-record supplier/part merges) and missing SoD check on merge approvals (`WP-27B`).
- **Alignment Action:** Enforce SoD + `audit_logs` on `v4_identity_merge_candidates` immediately in `WP-27B`; add `identity_merge_events` in `WP-28A`.

### 3.3 `commercial` (`0` C, `0` P, `0` L, `6` M, `4` D — 10 Entities)
- **Current Strength:** None — **0% implemented**.
- **Critical Gaps:** Missing `v4_price_escalation_clauses`, `v4_volume_rebate_tiers`, `v4_rebate_accruals`, `v4_tooling_amortizations`, `v4_commercial_penalties`, and `v4_surcharge_schedules` (plus `4` deferred index/FX-collar entities under `PO-05`).
- **Business Impact:** Directly blocks scenarios `C02` (Volume Rebate Leakage), `C05` (Tooling Amortization Overcharge), and commercial penalty calculation in `P02`.
- **Alignment Action:** Prioritize as **`WP-27D` (Migration `0019`)** immediately after `PO-04` approval.

### 3.4 `procurement` (`0` C, `0` P, `6` L, `5` M — 11 Entities)
- **Current Strength:** Legacy `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, and `service_entry_sheets` actively power C01 and Goods/Services Assurance.
- **Critical Gaps:** `purchase_order_lines` lacks a nullable `contract_line_id` FK to `v4_contract_lines`; missing `v4_delivery_schedules`, `v4_advance_shipping_notices` (ASNs), `v4_supplier_returns`, `v4_blanket_releases`, and `v4_receipt_discrepancies`.
- **Alignment Action:** Add non-destructive `contract_line_id` bridge and the `5` missing entities in **`WP-28A` (Migration `0020`)**.

### 3.5 `quality` (`0` C, `1` P, `2` L, `5` M, `3` D — 11 Entities)
- **Current Strength:** `v4_warranty_claims` (`PARTIAL`) plus legacy `quality_inspections` and `non_conformance_reports` (`LEGACY_REUSE`).
- **Critical Gaps:** Missing `v4_quality_profiles`, `v4_supplier_certificates`, `v4_ppap_submissions`, `v4_defective_replacement_links`, and `v4_capa_verifications` (plus `3` Phase 2C automotive IATF entities under `PO-05`).
- **Alignment Action:** Implement core `5` missing entities in **`WP-28A` (Migration `0020`)** and connect to `v4_assurance_cases` for scenarios `Q01`/`Q02`.

### 3.6 `evidence` (`0` C, `0` P, `2` L, `5` M — 7 Entities)
- **Current Strength:** Legacy `public.correlation_links` (permanently preserved) + Migration `0013` `correlation_evidence_refs` provide deterministic cross-source linking.
- **Critical Gaps:** Missing V4 `v4_evidence_bundles`, `v4_evidence_assessments`, `v4_evidence_chain_links`, `v4_evidence_attestations`, and `v4_evidence_retention_locks` (`D12`).
- **Alignment Action:** Build additive V4 evidence layer in **`WP-28A`** that references `correlation_links.id` read-only without ever altering `correlation_links`.

---

## 4. Naming, Overlap & Governance Findings

1. **`v4_*` Table Prefix Convention (`SCH-GAP-02`):** All `50` Wave 1–5 tables reside in `public` with a `v4_` prefix to avoid colliding with `67` legacy tables. Until legacy tables pass the 6-gate retirement protocol, V4 SQLAlchemy models and views should expose canonical V4 domain names while keeping physical table names stable to avoid destructive renames.
2. **Duplicate Domain Concepts:** Active parallel tables exist for suppliers (`suppliers` vs `v4_suppliers`), contracts (`contracts` + `contract_rates` vs `v4_contract_lines` + `v4_price_schedules`), obligations (`obligations` vs `v4_obligations`), invoices (`invoices` vs `v4_invoices`), and cases (`dispute_cases` vs `v4_assurance_cases`).
3. **Blocked Entities (`4`):** `platform.tenant_regions`, `platform.retention_policies`, `platform.legal_holds` (require `PO-03` + `D12`), and `risk.beneficial_ownership_links` (requires legal/privacy scope sign-off).
