# SCC V4 Domain Relationship, Invariant & Polymorphic Reference Assessment

**Project:** SCC — Global Automotive Supplier Assurance Platform  
**Baseline:** `main` @ `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0` | Dev DB `0012_ingestion_orchestration`  
**Date:** 2026-12-29

---

## 1. Domain-by-Domain Relationship & Design Weakness Review

### 1.1 Platform & Organisation (`platform`, `organisation`)
- **Target V4 Relationships:** `tenants (1:N) -> organisations (self-hierarchy) -> legal_entities (1:N) -> business_units` and `legal_entities / geographies -> sites (1:N) -> site_addresses, site_calendars, organisation_site_assignments`.
- **Current Physical Weaknesses:**
  - `organizations` conflates `platform.tenants` (security boundary) with `organisation.organisations` (corporate hierarchy). Preserved for Release 1 under pending `PO-03`.
  - `plants` represents only manufacturing plants, lacking `site_type`, `geography_id`, `site_addresses`, and `site_calendars` (prevents `X13` local timezone/holiday SLA clocks).
  - RBAC is currently a flat `users.role` string rather than scoped `groups`, `roles`, `permissions`, `group_memberships`, and `role_bindings` (cannot scope a user to specific legal entities or plants without ABAC/role_bindings).

### 1.2 Supplier (`supplier`)
- **Target V4 Relationships:** `suppliers (global group, self-parent) -> supplier_legal_entities (1:N) -> supplier_sites (1:N) -> supplier_addresses, supplier_site_approvals`; M:N `supplier_category_assignments`; `supplier_buyer_relationships`; `supplier_relationships`.
- **Current Physical Weaknesses:**
  - Single-tier `suppliers` table mixes group identity, legal registration (`duns_number`, `tax_id`), and single category string. Fails `X01` (4 legal entities / 12 sites), `X02` (M:N buyer legal entities), and `X14` (effective-dated category changes).

### 1.3 Integration & Mapping (`integration`, `mapping`)
- **Target V4 Relationships:** `source_systems -> source_objects -> source_records -> source_record_versions`; `source_records -> source_entity_links / entity_match_candidates / record_relationship_links`.
- **Current Physical Weaknesses:**
  - `source_systems`, `source_sync_checkpoints`, `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_dead_letters`, `ingestion_idempotency_receipts`, and `source_retrieval_audit` are deployed (`0002/0012`), with `R-01` (lease fencing) and `R-03` (atomic DLQ commit) open.
  - `ingestion_events` stores `raw_payload` inline without an object-storage `payload_ref` pointer or separate `source_record_versions`.
  - `mapping.record_relationship_links` is bridged by `0013` `cross_source_correlations` in code/disposable PG (not yet deployed on Dev DB pending `PO-02`), while `pipeline.py` still defaults to `InMemoryCorrelationRepository` (`F-03`).

### 1.4 Document, Contract & Commercial (`document`, `contract`, `commercial`)
- **Target V4 Relationships:** `document_assets` (logical + immutable versions) -> `document_extraction_runs` -> `extracted_facts / extracted_clauses`; `contracts -> contract_parties, contract_versions -> contract_scopes, contract_lines -> contract_pricing_terms -> contract_price_components`; `contracts -> contract_amendments -> amendment_parties, amendment_changes, amendment_approvals`.
- **Current Physical Weaknesses:**
  - `documents` conflates logical document identity with immutable versions (`X12` risk when DMS replaces a file).
  - `contracts` has a single `supplier_id` (no `contract_parties` M:N) and stores goods pricing in `contracts.price_schedule` JSONB while services use `service_rate_cards` (`PO-04` split). Hybrid contracts (`X03`) cannot share a unified `contract_lines` parent yet.
  - `contract_amendments` stores diffs in JSONB rather than typed `amendment_changes`, and lacks `amendment_parties` + `approval_matrices` (blocks `A03` unauthorised signatory check).
  - Entire `commercial` domain (10 entities: item/service catalogs, commodities, UOM conversions, programs) is absent; SKUs and UOMs are unvalidated strings.

### 1.5 Procurement & Finance (`procurement`, `finance`)
- **Target V4 Relationships:** `purchase_orders -> purchase_order_lines -> purchase_order_schedules -> delivery_events`; `purchase_order_lines -> goods_receipt_lines / service_entry_lines`; `invoices -> invoice_lines -> invoice_tax_lines`; `credit_entitlements -> credit_recovery_events / credit_note_applications -> invoices`.
- **Current Physical Weaknesses:**
  - `purchase_orders` and `supplier_invoices` reference `supplier_id` rather than `supplier_legal_entity_id` and lack `buyer_entity_id` FKs.
  - `supplier_invoices` overloads invoices, credit notes, and debit notes via `document_type`; missing `credit_entitlements`, `credit_recovery_events`, and `credit_note_applications` (blocks `A01` and `X15` partial credit balance tracking).
  - `fx_rate_sets` and `fx_calculations` are deferred under `PO-05` (blocks `E04` and `X11`).

### 1.6 Quality & Maintenance (`quality`, `maintenance`)
- **Target V4 Relationships:** `inspections -> inspection_measurements, nonconformance_reports -> corrective_actions`; `warranty_claims -> replacement_requests -> replacement_receipts, replacement_commercial_links`; `functional_locations -> assets -> maintenance_plans -> maintenance_plan_tasks`; `work_orders -> work_order_operations, work_order_task_results, maintenance_acceptances`.
- **Current Physical Weaknesses:**
  - `quality_inspections` and `non_conformance_reports` exist, but `corrective_actions` (CAPA) and `quality_certificates` are missing (`Q02`), and all 4 warranty tables are deferred (`PO-05`, blocks `G02`).
  - `service_work_orders` (`0005`) lacks `asset_id` and all 8 companion EAM/PM entities (blocks `S07` and `M01`).

### 1.7 Obligation, Evidence & Assurance (`obligation`, `evidence`, `assurance`)
- **Target V4 Relationships:** `obligations -> obligation_versions -> obligation_scopes, obligation_triggers, obligation_deadlines, obligation_evidence_requirements, obligation_applicability_instances`; `evidence_items -> evidence_versions -> evidence_links, evidence_assessments, evidence_conflicts, evidence_provenance_events`; `evaluation_runs -> evaluation_targets -> evaluation_results -> findings <-> (case_findings) <-> assurance_cases`.
- **Current Physical Weaknesses:**
  - `obligations` is flat (no version/scope/trigger/deadline child tables).
  - `evidence_items` lacks immutable `evidence_versions` and `evidence_assessments`.
  - `assurance_cases.check_id` is 1:1 (cannot group multiple findings into one case via M:N `case_findings`).
  - Task 11 unified evaluation API (`/api/v1/assurance-eval/*`) still uses `InMemoryAssuranceEvaluationRepository` (`GAP-03`).

### 1.8 Communication, Monitoring, Configuration & Analytics (`communication`, `monitoring`, `configuration`, `analytics`)
- **Current Physical Weaknesses:**
  - `communication`: inbound `supplier_email_messages` only — no threads, templates, outbound delivery events (`GAP-07`).
  - `monitoring`: `0/7` tables — no event fan-out, impact assessments, renewal calendars, or deadline clocks (`GAP-06`).
  - `configuration`: flat `organization_settings` — no scoped `tolerance_profiles`, DB-persisted `rule_versions`, or `approval_matrices`.
  - `analytics`: `0/6` tables — dashboard reads live operational tables with no `metric_snapshots`, reconciled `spend_facts` (`D12`), or `data_lineage_edges` (`GAP-08`).

---

## 2. Critical Cross-Cutting Schema Invariants Audit

| V4 Invariant | Current Implementation Status | Gaps & Required Guardrails |
|---|---|---|
| **Tenant Isolation & Composite FKs** | **STRONG (0001–0012 + 0013 code):** 64 Dev DB tables + 3 `0013` tables use `organization_id`, composite `(organization_id, id)` FKs, RLS `ENABLE`+`FORCE`, `postgres` owner, least-privilege `scc_app`. | Preserve `organization_id` for Release 1 pending `PO-03`; never introduce single-column cross-tenant FKs. |
| **Supplier & Source Identity** | **PARTIAL:** Source IDs separated from canonical UUIDs via `external_entity_mappings` / `external_master_mappings`. | Missing global group -> legal entity -> site 3-tier hierarchy (`D02`) and `identity_merge_events`. |
| **Contract Authority & Temporal Reproducibility** | **STRONG (C01):** `contract_versions` immutable (`0007/0008` `SECURITY DEFINER`), `contract_authority_resolutions` append-only (`0010`), unsigned drafts non-binding (`16B/16C`). | Missing typed `amendment_changes` (`D05`), `amendment_parties`/`approval_matrices` (`A03`), and formal `contract_disputes`. |
| **Commercial & Financial Precision** | **STRONG (Decimal):** Python `Decimal` / PostgreSQL `NUMERIC` enforced everywhere (`B-03`). | Goods/services split retained pending `PO-04`; FX provider/rounding lineage deferred pending `PO-05`/`D07`. |
| **Evidence & Audit Immutability** | **STRONG (Append-Only):** `audit_logs`, `contract_versions`, `document_review_decisions`, `obligation_state_transitions`, `contract_authority_resolutions`, `source_retrieval_audit`, and `0013` history/audit protected by triggers + `SELECT, INSERT` grants. | Missing `evidence_versions` & `finding_evidence_links` normalized graph. |

---

## 3. Polymorphic Relationship Audit (V4 Rule 12)

V4 Modelling Rule 12 prohibits unconstrained `(entity_type, entity_id)` pairs for critical relationships.

| Table / V4 Entity | Polymorphic Columns | Current Enforcement Strategy | Risk Level & Required V4 Target Strategy |
|---|---|---|---|
| `external_master_mappings` (`0002/0006`) | `entity_type` + exclusive-arc typed FKs (`contract_id`, `plant_id`, `legal_entity_id`, `internal_sku_code`) | **Typed Exclusive-Arc Composite FKs** (strongest pattern) | **LOW RISK (Compliant)** — extend exclusive-arc columns or domain link tables when adding new master types. |
| `correlation_links` (`0002`) | `from_entity_type`, `from_entity_id`, `to_entity_type`, `to_entity_id` | Unconstrained UUID pair (no FK to target tables; app-layer 6-point validator) | **MEDIUM RISK** — keep untouched for legacy compatibility; enforce typed target registry in V4. |
| `cross_source_correlations` (`0013` code) | `source_entity_type`, `source_canonical_id`, `target_entity_type`, `target_canonical_id` | `CHECK` constraint on 26 `relationship_type` values + `ck_cs_corr_no_self_edge` + deterministic provenance | **MEDIUM-LOW RISK** — acceptable for cross-source correlation registry; critical downstream links (`case_findings`, `finding_evidence_links`) MUST use strict typed composite FKs. |
| `document_review_decisions` (`0009`) | `target_type`, `target_id` | `CHECK` constraint on `target_type` (`FACT`, `OBLIGATION_CANDIDATE`, `EXTRACTION_RUN`) | **LOW RISK** — bounded target enum; consider typed nullable FK columns in Phase 2B. |
| `audit_logs` (`0001`) | `entity_type`, `entity_ref` | Append-only audit log (intentionally decoupled from target lifecycle) | **ACCEPTABLE** — standard audit-log pattern. |
| **Future V4 Polymorphic Entities** (`role_bindings.scope_id`, `contract_scopes.scope_id`, `obligation_scopes.scope_id`, `evaluation_targets.target_id`, `evidence_links.target_id`, `monitoring_subscriptions.subject_id`) | `*_type` + `*_id` | **Not yet built** | **MANDATORY DESIGN RULE:** Implement via typed exclusive-arc nullable composite FKs with `CHECK (num_nonnulls(...) = 1)` OR domain-specific junction tables — NEVER unconstrained string/UUID pairs. |
