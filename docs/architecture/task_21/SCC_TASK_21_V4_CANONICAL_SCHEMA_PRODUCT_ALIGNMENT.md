# SCC Task 21 — Complete V4 Canonical Schema Alignment & Product Architecture Review

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch / Verified Starting Commit:** `main` @ `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0`  
**Assessment Mode:** Strictly Read-Only Architecture & Product Alignment Review (zero code, migration, ORM, or database modifications)  
**Date:** 2026-12-29

---

## 1. Executive Summary & Verified Baseline

This assessment establishes a complete, evidence-backed alignment between the authoritative **SCC Canonical Data Schema v4.0** (**21 domains / 225 canonical entities**), the **SCC Global Automotive Reference Architecture v4.0**, the **SCC v4 Scenario Coverage & Decision Register**, and the current committed repository (`49f9a9aff26545ef2e1f471a0adaed2d8550ddc0`) + physical development database (`supplier_contract_control`).

### Verified Environment Baseline (Read-Only)
| Dimension | Verified State |
|---|---|
| **Git HEAD (`origin/main`)** | `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0` (Task 18B implementation; Task 18B Independent Review: `ACCEPT WITH CONDITIONS`, untracked & unpushed) |
| **Development DB (`supplier_contract_control`)** | **`0012_ingestion_orchestration`** (`65` public tables = `64` application tables + `alembic_version`; Migration `0013` **NOT APPLIED**) |
| **SQLAlchemy `Base.metadata` / `db_privileges.py`** | **`67 / 67`** tables unified and classified (`64` on Dev DB + `3` Migration `0013` correlation tables verified on disposable PostgreSQL only) |
| **Authoritative V4 Sources Inspected** | `SCC_Canonical_Data_Schema_v4 (1).md` (515 lines), `SCC_Global_Automotive_Reference_Architecture_v4 (2).md` (107 lines), `SCC_v4_Scenario_Coverage_and_Decision_Register (1).md` (71 lines) |
| **Open Operational Hardening Risks** | `R-01` (worker lease fencing token) & `R-03` (atomic failed-job/DLQ commit) remain explicitly **OPEN** |
| **Pending Product Owner Decisions** | `PO-02`, `PO-03`, `PO-04`, `PO-05` remain **PENDING** (`PO-01` executed in Task 17B; `PO-06` active for GitHub doc/report sync only) |

---

## 2. Refreshed 225-Entity Alignment Summary & Delta vs Task 0 Baseline

| Logical Alignment Status | Task 0 Baseline (`ad71a97`) | Task 21 Refreshed (`49f9a9a`) | Net Delta | Evidence-Backed Explanation |
|---|---:|---:|---:|---|
| **`EXISTING`** | 30 (13.3%) | **22 (9.8%)** | **-8** | Strict Task 21 standard applied: 8 entities previously labeled `EXISTING` lack required V4 relationships/structures and were re-classified to `PARTIAL` (`contract.contracts`, `procurement.purchase_orders`, `procurement.purchase_order_lines`, `procurement.goods_receipt_lines`, `finance.invoices`, `obligation.obligations`, `assurance.findings`, `assurance.assurance_cases`). Meanwhile, `integration.ingestion_jobs`, `ingestion_attempts`, and `dead_letter_items` advanced from pending-dev-apply to **physically deployed on Dev DB (`0012`)** in Task 17B. |
| **`PARTIAL`** | 28 (12.4%) | **38 (16.9%)** | **+10** | `+8` strict re-classifications from `EXISTING` + `+2` real Dev DB tables previously missed as `MISSING` in Task 0 (`assurance.financial_recovery_actions` -> `recovery_claims`; `configuration.tolerance_profiles` -> `organization_settings`). |
| **`MISSING`** | 128 (56.9%) | **126 (56.0%)** | **-2** | `-2` entities reclassified to `PARTIAL` after direct Dev DB table inspection (`recovery_claims`, `organization_settings`). |
| **`DEFERRED`** | 39 (17.3%) | **39 (17.3%)** | **0** | Preserved unchanged per pending `PO-05` (Phase 2C global automotive domains: `trade` 8, `risk` 9, `warranty/replacement` 4, `fx` 2, residency/retention/holds 3, global geography/calendars 4, supplier hierarchy/risk/fin profiles 4, programs/PPAP/indexation/rebates 4, communication consents 1). |
| **Total** | **225 (100%)** | **225 (100%)** | **0** | **Exact 21 domains / 225 canonical entities accounted for.** |

### Physical Dev DB (`0012`) vs Code/Disposable-PG (`0013`) Distinction
| Development Database Status | Entity Count | Notes |
|---|---:|---|
| `DEPLOYED_DEV_0012` | **22** | Fully aligned canonical entities physically deployed on `supplier_contract_control` at `0012` |
| `DEPLOYED_DEV_0012_PARTIAL` | **36** | Partially aligned entities physically deployed on `supplier_contract_control` at `0012` |
| `PARTIAL_DEV_0002_PLUS_0013_NOT_DEPLOYED_PENDING_PO02` | **2** | `mapping.record_relationship_links` & `evidence.evidence_links`: Migration `0013` tables (`cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`) are implemented in ORM/code and verified on disposable PostgreSQL, but **NOT deployed on `supplier_contract_control`** (pending `PO-02`). `pipeline.py` still defaults to `InMemoryCorrelationRepository` (Review `F-03`). |
| `NOT_DEPLOYED` | **126** | Missing core/near-term V4 canonical entities |
| `NOT_DEPLOYED_DEFERRED_PHASE_2C` | **39** | Deferred Phase 2C entities (`PO-05`) |

Complete entity-by-entity matrix: [SCC_V4_CANONICAL_SCHEMA_ALIGNMENT.csv](./SCC_V4_CANONICAL_SCHEMA_ALIGNMENT.csv) (225 rows, 21 columns — `existing_fields` corrected & independently validated in Task 21A: 60 mapped rows verified against Dev DB `0012` & ORM `Base.metadata`, 165 `MISSING`/`DEFERRED` rows intentionally `None`; see [SCC_TASK_21A_DOCUMENTATION_CORRECTION_REPORT.md](./SCC_TASK_21A_DOCUMENTATION_CORRECTION_REPORT.md)).

---

## 3. Domain-by-Domain Alignment Distribution (All 21 Domains)

| # | V4 Domain | Total | EXISTING | PARTIAL | MISSING | DEFERRED | Key Architectural Observation |
|---:|---|---:|---:|---:|---:|---:|---|
| 1 | `platform` | 12 | 1 | 2 | 6 | 3 | `organization_id` conflates `tenants` & `organisations` (`PO-03`); lacks RBAC `groups`/`roles`/`role_bindings`/`service_accounts` tables. |
| 2 | `organisation` | 11 | 0 | 3 | 4 | 4 | `legal_entities` & `plants` exist; lacks `business_units`, `cost_centres`, `procurement_categories`, `organisation_site_assignments`. |
| 3 | `supplier` | 15 | 0 | 1 | 10 | 4 | Single-tier `suppliers` table; lacks `supplier_legal_entities`, `supplier_sites`, `supplier_contacts`, M:N categories, capabilities, certifications, site approvals. |
| 4 | `integration` | 13 | 5 | 4 | 4 | 0 | Strongest deployed domain (`0002` + `0012` on Dev DB); lacks `source_objects`, `source_record_versions`, `connector_mappings`, `data_quality_issues`. |
| 5 | `mapping` | 6 | 1 | 1 | 4 | 0 | `external_entity_mappings`/`external_master_mappings` deployed; `0013` correlation code verified on disposable PG (not Dev DB); lacks `canonical_identifiers`, `entity_match_candidates`, `identity_merge_events`, `reference_data_mappings`. |
| 6 | `document` | 9 | 3 | 2 | 4 | 0 | `0009`/`0010` extraction & review deployed; `documents` conflates logical document & immutable version; lacks `document_relations`, `document_sections`, `document_access_policies`, `document_processing_issues`. |
| 7 | `contract` | 23 | 4 | 4 | 15 | 0 | Immutable `contract_versions` (`0007/0008`) & `contract_authority_resolutions` (`0010`) strong; lacks `contract_parties`, `contract_scopes`, unified `contract_lines` (`PO-04`), typed `amendment_changes`/`amendment_parties`/`amendment_approvals`, `contract_renewal_options`. |
| 8 | `commercial` | 10 | 0 | 0 | 6 | 4 | Entire commercial catalog domain (`goods_catalog_items`, `service_catalog_items`, `commodities`, `units_of_measure`, `uom_conversions`, `commercial_schedules`) currently absent (SKUs/UOMs stored as strings). |
| 9 | `procurement` | 11 | 3 | 3 | 5 | 0 | PO/GRN/SES tables deployed (`0002/0005`); lacks `purchase_requisitions`, `purchase_order_schedules`, `purchase_order_change_orders`, `delivery_events`, `returns_and_rejections`. |
| 10 | `quality` | 11 | 2 | 0 | 5 | 4 | `quality_inspections` & `non_conformance_reports` deployed; lacks `quality_profiles`, `inspection_plans`, `inspection_measurements`, `corrective_actions` (CAPA), `quality_certificates`; 4 warranty tables deferred (`PO-05`). |
| 11 | `maintenance` | 9 | 0 | 1 | 8 | 0 | Only `service_work_orders` (`0005`) exists; lacks `assets`, `functional_locations`, `maintenance_plans`, `maintenance_plan_tasks`, `work_order_operations`, `work_order_task_results`, `maintenance_acceptances`, `downtime_events` (blocks `S07`/`M01`). |
| 12 | `finance` | 14 | 2 | 2 | 8 | 2 | Invoices, lines, payment references deployed; lacks `credit_entitlements`, `credit_recovery_events`, `credit_note_applications` (blocks `A01`), `invoice_tax_lines`, `invoice_holds`, `financial_adjustments`, `cost_allocations`; 2 FX tables deferred (`PO-05`). |
| 13 | `trade` | 8 | 0 | 0 | 0 | 8 | 100% deferred to Phase 2C (`PO-05`, `D07`; blocks `E03`). |
| 14 | `risk` | 9 | 0 | 0 | 0 | 9 | 100% deferred to Phase 2C (`PO-05`, `D07`, `D08`; blocks `E01`/`R02`). |
| 15 | `obligation` | 11 | 1 | 1 | 9 | 0 | `obligations` & `obligation_state_transitions` (`0010`) deployed; lacks `obligation_types`, `obligation_versions`, `obligation_scopes`, `obligation_triggers`, `obligation_deadlines`, `obligation_evidence_requirements`, `obligation_applicability_instances`. |
| 16 | `evidence` | 7 | 0 | 2 | 5 | 0 | Flat `evidence_items` + `correlation_links` (`0002`) deployed; lacks `evidence_versions`, `evidence_requirements`, `evidence_assessments`, `evidence_conflicts`, `evidence_provenance_events`. |
| 17 | `assurance` | 16 | 0 | 7 | 9 | 0 | Goods/Services runs/checks/cases/recovery deployed (`0001/0004/0005`); Task 11 unified eval API still InMemory (`GAP-03`); lacks `evaluation_targets`, cross-run `findings`, M:N `case_findings`, `case_tasks`, `corrective_action_plans/items`, `supplier_responses`, `case_sla_policies/events`. |
| 18 | `communication` | 7 | 0 | 2 | 4 | 1 | Inbound `supplier_email_messages` & `email_attachments` only; lacks `communication_channels`, `communication_threads`, `communication_templates`, `communication_delivery_events` (`GAP-07`); consents deferred. |
| 19 | `monitoring` | 7 | 0 | 0 | 7 | 0 | **0 / 7 implemented** (`GAP-06`) — no subscriptions, profiles, events, impact assessments, alerts, renewal calendars, or deadline clocks. |
| 20 | `configuration` | 10 | 0 | 3 | 7 | 0 | Flat `organization_settings` & `approval_workflows` only; lacks `configuration_sets`, `rule_versions`, `kpi_definitions`, `approval_matrices`, `configuration_approvals`, `scenario_definitions`, `scenario_runs`. |
| 21 | `analytics` | 6 | 0 | 0 | 6 | 0 | **0 / 6 implemented** (`GAP-08`) — Dashboard uses live operational queries with zero `metric_snapshots`, `spend_facts`, `supplier_scorecards`, `report_definitions`, `report_runs`, or `data_lineage_edges`. |

---

## 4. Scenario Coverage Assessment (All 14 Business Scenarios + X01–X15)

### A. Seven Critical Acceptance Scenarios (Detailed in `SCC_SEVEN_CRITICAL_SCENARIO_TRACEABILITY.csv`)
- **C01 — Contract price amendment mismatch:** **HIGH readiness** — end-to-end vertical slice proven on `0011/0012` (`SCN-03` `+$9,600.0000`, `SCN-08` compliant, `SCN-07` unsigned draft ignored, idempotent case escalation). Full V4 durability requires `0013` Dev DB apply (`PO-02`) + `0014` unified evaluation (`GAP-03`).
- **S07 — Preventive maintenance billed but not completed:** **MEDIUM-LOW** — Services billing/SES engine (`0005`) exists, but EAM/PM asset, plan, task-result, and technical-vs-contractual acceptance entities are missing.
- **A01 — Supplier credit not received:** **MEDIUM-LOW** — `recovery_claims` and credit-note ingestion exist, but `credit_entitlements`, `credit_recovery_events`, `credit_note_applications`, and overdue deadline clocks are missing.
- **G02 — Warranty replacement incorrectly charged:** **LOW (Deferred `PO-05`)** — Quality inspections/NCRs/invoices exist, but all 4 warranty/replacement entities & `contract_warranty_terms` are deferred to Phase 2C.
- **E03 (Tariff), E04 (FX), E01 (Sanctions):** **NOT READY / DEFERRED (`PO-05`, `D07`, `D08`)** — `0/8` trade entities, `0/2` FX entities, `0/9` risk entities. All three require Phase 2C schema + licensed external provider governance.

### B. Other Seven V4 Business Scenarios (Preserved — Not Lost)
| ID | Scenario | Priority | Current Readiness & Primary Missing Entities |
|---|---|---|---|
| **G03** | Goods short delivery / acceptance discrepancy | High | **HIGH-MEDIUM:** Goods Assurance rules (`0002/0004`) already detect billed qty > accepted qty; lacks `purchase_order_schedules`, `delivery_events`, `returns_and_rejections`. |
| **S03** | Service SLA breach | High | **MEDIUM:** `service_sla_definitions` & `service_sla_measurements` (`0005`) deployed; lacks `site_calendars` (`X13`) for local timezone/holiday SLA pauses. |
| **Q02** | Quality certificate expired or out of scope | High | **LOW:** `documents` holds certificates, but `supplier_site_approvals` and `quality_certificates` scope/validity tables are missing. |
| **L02** | Supplier delivery delay across multiple plants | High | **LOW:** Lacks `purchase_order_schedules`, `delivery_events`, `site_calendars`, and `monitoring.*` fan-out. |
| **M01** | Maintenance invoice unsupported by asset/work evidence | High | **LOW:** Same EAM/PM gap as `S07` (`assets`, `maintenance_plans`, `work_order_operations`, `work_order_task_results`, `maintenance_acceptances`). |
| **A03** | Amendment signed by unauthorised party | Critical | **MEDIUM-LOW:** `contract_amendments` + SoD exist, but `amendment_parties`, `approval_matrices`, and delegation-of-authority validation are missing. |
| **R02** | Supplier parent/related-party risk affects subsidiary exposure | High | **DEFERRED (`PO-05`):** Lacks `supplier_legal_entities`, `supplier_relationships`, and `risk.*` exposure graph. |

### C. Cross-Cutting Validation Scenarios (`X01–X15`)
- **Supported Today (on `0012` / `0013` code):** `X04` (multi-contract/multi-amendment), `X05` (mid-month effective boundary via `temporal_authority.py`), `X06` (unsigned draft non-binding), `X07` (multi-ERP supplier mapping via `external_entity_mappings`), `X08` (idempotent replay & DLQ via `0012`), `X09` (cross-tenant composite FK + RLS `ENABLE`+`FORCE`), `X12` (non-destructive extraction & versioned document checks — partial until `document_versions` split).
- **Not Yet Supported (Blocked by Missing/Deferred V4 Entities):** `X01` (4-entity/12-site supplier hierarchy), `X02` (M:N buyer-supplier effective-dated scope), `X03` (unified hybrid goods+service contract lines per `PO-04`), `X10` (sanctions human review per `PO-05`), `X11` (FX rate republication per `PO-05`), `X13` (site timezone/holiday calendars), `X14` (effective-dated supplier category history), `X15` (partial credit entitlement balance without double-counting).

---

## 5. Companion Task 21 Deliverables

1. [SCC_V4_CANONICAL_SCHEMA_ALIGNMENT.csv](./SCC_V4_CANONICAL_SCHEMA_ALIGNMENT.csv) — Exact 225 canonical entity rows across 21 domains with 21 audit columns.
2. [SCC_SEVEN_CRITICAL_SCENARIO_TRACEABILITY.csv](./SCC_SEVEN_CRITICAL_SCENARIO_TRACEABILITY.csv) — Exact 7 critical scenario rows with full canonical entity, adapter, logic, persistence, and governance traceability.
3. [SCC_V4_DOMAIN_RELATIONSHIP_ASSESSMENT.md](./SCC_V4_DOMAIN_RELATIONSHIP_ASSESSMENT.md) — Domain relationships, cardinalities, temporal semantics, tenant invariants, and polymorphic reference audit.
4. [SCC_PRODUCT_CAPABILITY_ROADMAP.md](./SCC_PRODUCT_CAPABILITY_ROADMAP.md) — Business-capability-ordered roadmap separating logical design, no-migration delivery, product workflows, physical persistence, and governance gates.
5. [SCC_V4_SCHEMA_DECISION_GAPS.md](./SCC_V4_SCHEMA_DECISION_GAPS.md) — Full reconciliation of `PO-02`–`PO-06`, `D01`–`D14`, and logical vs physical sign-off gates.
