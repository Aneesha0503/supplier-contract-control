# SCC — Task 2A: Canonical Enterprise Transaction Schema
## Schema Design & Compatibility Review *(Revised — Task 2A.1)*

| Metadata | Value |
| :--- | :--- |
| **Product** | **SCC — Supplier Contract Control** (*Agentic Platform for Supplier Contract Compliance & Assurance*) |
| **Document Status** | Revision 2A.1 — Incorporates All 7 Architectural & Integrity Corrections; Pending Approval Before Task 2B |
| **Audit Basis** | Verified read-only against `backend/alembic/versions/0001_milestone_1_foundation.py`, `backend/app/models/entities.py`, all 8 FastAPI routers, `backend/app/core/*`, `backend/app/modules/cases/fsm.py`, `backend/app/seed.py`, `backend/tests/*`, `src/services/*`, `src/types/*`, and `src/features/settings/SettingsPage.tsx` |
| **Target Migration** | `backend/alembic/versions/0002_canonical_enterprise_transactions.py` *(design specification only — NOT yet created or applied)* |
| **Scope Boundary** | Strictly read-only architecture & schema design review. Zero code, model, migration, database, or dependency modifications performed. |

---

## A. Executive Summary

### 1. Current Schema Assessment
Milestone 1 established an enterprise backend foundation in PostgreSQL 16 + SQLAlchemy 2 + Alembic (`0001_milestone_1_foundation.py`):
- **22 PostgreSQL tables** are implemented and verified: **2 global/bootstrap tables** (`organizations`, `login_attempts`) and **20 tenant-scoped tables**.
- **Defense-in-depth multi-tenancy** is enforced at three independent layers: FastAPI query filtering (`organization_id == current_user.organization_id`), composite `(organization_id, id)` unique constraints and composite foreign keys across tenant-owned tables, and PostgreSQL **Row-Level Security (`ENABLE` + `FORCE ROW LEVEL SECURITY`)** on all 20 tenant-scoped tables keyed to `app.current_org_id` with controlled `app.rls_bypass` restricted to login lookup, seeding, and audited Platform Admin cross-tenant access.
- **Governance controls** are database- and backend-enforced: append-only `audit_logs` protected by `trg_audit_logs_immutable` (`BEFORE UPDATE OR DELETE`), `ck_approvals_segregation_of_duties` CHECK constraint + backend SoD checks, 10-state `CaseLifecycleState` FSM (`backend/app/modules/cases/fsm.py`), `NUMERIC(18, 4)` + `Decimal` `ROUND_HALF_UP` financial storage (`backend/app/core/money.py`), and org-scoped HTTP `idempotency_keys`.

### 2. Major Gaps Blocking Enterprise Integration & Deterministic Assurance
1. **Flat Single-Table Transaction Stub (`transactions`):** Collapses Purchase Orders, Goods Receipts, and Invoices into one flat row with a single `po_number`, single `quantity`, single `accepted_quantity`, and single `unit_price`. It cannot model multi-line POs, multiple partial GRNs per PO line, quality-pending vs. QMS-accepted vs. QMS-rejected quantities, post-CAPA re-inspections, line-level partial-quantity price overcharges (Audit Risk F2), UOM normalization, tax/subtotal separation, or credit/debit notes.
2. **No Quality or Communication Canonical Models:** Missing tables for QMS inspection lots, Non-Conformance Reports (NCRs), supplier email messages, and email attachments.
3. **No Integration Control Plane:** Missing `source_systems` registry, non-supplier master-entity mappings (`external_master_mappings`), incremental sync watermarks (`source_sync_checkpoints`), immutable event intake log (`ingestion_events`), batch run ledger (`ingestion_batches`), and `quarantined_records`.
4. **Supplier-Bound External Mappings:** `external_entity_mappings` enforces `supplier_id NOT NULL` and `uq_ext_mapping_org_sys_vendor`, which is correct for ERP vendor cross-referencing but cannot cleanly map non-supplier master objects (Contracts, Plants, Legal Entities, Material SKUs) without weakening constraints.
5. **Case-Only Evidence Linkage:** `evidence_items` requires `case_id NOT NULL`, so cross-system evidence correlation (Contract → Obligation → PO → GRN → QMS → Email → Invoice → Document) cannot be persisted *before* an Assurance Case is opened.

### 3. Recommended Canonical Architecture (Post-2A.1 Corrections)
Adopt a **preserve-and-extend, FK-first canonical transaction model** governed by strict source-system ownership boundaries:
- **Reuse unchanged (19 existing tables):** Preserve 2 global tables (`organizations`, `login_attempts`), 16 active tenant-scoped Milestone 1 tables, and `transactions` as a deprecated legacy compatibility ledger (preserving `evidence_items.transaction_id` and `seed.py`).
- **Extend additively (3 existing tables — strictly FK-backed, zero polymorphic drift):**
  1. `external_entity_mappings` — remains **strictly supplier-specific** (`supplier_id NOT NULL` preserved); adds `source_system_id` composite FK and sync provenance only.
  2. `documents` — adds `source_system_id`, S3-compatible object-storage metadata, and **native nullable composite FKs** (`purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `invoice_id`, `email_message_id`) instead of polymorphic `related_entity_type/id`.
  3. `evidence_items` — adds `source_system_id`, `evidence_role`, and **native nullable composite FKs** to canonical transaction/quality/invoice/email targets (with a `num_nonnulls(...) <= 1` CHECK constraint) instead of polymorphic `canonical_entity_type/id`.
- **Create 18 normalized, RLS-enforced canonical tables** across six bounded domains (bringing total tables from `22` → `40`: `2` global + `38` RLS-enforced tenant-scoped):
  1. **Integration & Ingestion (6):** `source_systems`, `external_master_mappings`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events` *(protected by immutability trigger on identity & raw payload)*, `quarantined_records`
  2. **Procurement (4):** `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`
  3. **Quality (2):** `quality_inspections`, `non_conformance_reports`
  4. **Finance (3):** `supplier_invoices` *(unified Invoices, Credit Notes & Debit Notes with verbatim `source_*` + normalized `signed_*` accounting columns)*, `supplier_invoice_lines`, `payment_references`
  5. **Communications (2):** `supplier_email_messages`, `email_attachments`
  6. **Cross-System Correlation (1):** `correlation_links` *(graph edges governed by a strict 6-point application-layer integrity & tenant-validation protocol)*
- **Defer intentionally:** `source_credentials` (use KMS/Secrets Manager), `email_threads` (indexed `external_thread_id`), `payment_allocations`, `inspection_defects`, materialized `correlation_chains`, currency-policy expansion beyond current Settings/Settlement contracts, and Services Assurance tables (`service_work_orders`, `service_timesheets`, `service_acceptances`) to Task 2D.

---

## B. Existing Schema Inventory

All **22 tables** verified in `backend/alembic/versions/0001_milestone_1_foundation.py` (`revision = "0001_milestone_1_foundation"`) and `backend/app/models/entities.py` (`lines 36–896`):

| # | Table Name | Model Class (`entities.py`) | Tenant Scoped / RLS | PK & Unique Constraints | Key Foreign Keys (`ondelete`) | Existing Indexes & Check Constraints | Existing API & Test Dependencies | Task 2B Disposition |
|---|---|---|---|---|---|---|---|---|
| 1 | `organizations` | `Organization` (L36) | **Global** (No RLS — tenant root) | PK `id`; UQ `code` | None | None | `auth.py` (`/auth/me`, `/admin/organizations`), `security.py`, `seed.py` | **Reuse unchanged** |
| 2 | `legal_entities` | `LegalEntity` (L52) | **Yes** (`tenant_isolation_legal_entities`) | PK `id`; UQ `uq_legal_entities_org_id`, `uq_legal_entities_org_code` | `organization_id → organizations.id` (`RESTRICT`) | `ix_legal_entities_organization_id` | `auth.py` (`/admin/organizations`), `seed.py` | **Reuse unchanged** |
| 3 | `plants` | `Plant` (L74) | **Yes** (`tenant_isolation_plants`) | PK `id`; UQ `uq_plants_org_id`, `uq_plants_org_code` | `organization_id → organizations.id`; Composite FK `fk_plants_org_legal_entity` → `legal_entities(organization_id, id)` (`RESTRICT`) | `ix_plants_organization_id`, `ix_plants_legal_entity_id` | `auth.py`, `transactions`, `seed.py` | **Reuse unchanged** |
| 4 | `users` | `User` (L107) | **Yes** (`tenant_isolation_users`) | PK `id`; UQ `email` (global), `uq_users_org_id` | `organization_id → organizations.id` (`RESTRICT`) | `ix_users_organization_id`, `ix_users_email` | `auth.py`, `security.py`, `cases.py`, `workflows.py`, `contracts.py`, `seed.py` | **Reuse unchanged** |
| 5 | `revoked_tokens` | `RevokedToken` (L128) | **Yes** (`tenant_isolation_revoked_tokens`) | PK `jti` | `organization_id → organizations.id`; Composite FK `fk_revoked_tokens_org_user` → `users(organization_id, id)` (`RESTRICT`) | `ix_revoked_tokens_organization_id`, `ix_revoked_tokens_user_id` | `auth.py` (`/auth/logout`), `security.py` | **Reuse unchanged** |
| 6 | `login_attempts` | `LoginAttempt` (L151) | **Global** (No RLS — pre-auth brute-force ledger) | PK `id` | None | `ix_login_attempts_email_ip_time` (`email, client_ip, attempted_at`) | `auth.py` (`/auth/login`), `security.py` | **Reuse unchanged** |
| 7 | `organization_settings` | `OrganizationSetting` (L166) | **Yes** (`tenant_isolation_organization_settings`) | PK `id`; UQ `uq_org_settings_org_id` | `organization_id → organizations.id` (`RESTRICT`) | `ix_organization_settings_organization_id` | `governance.py` (`GET/PUT /settings`), `seed.py` | **Reuse unchanged** |
| 8 | `suppliers` | `Supplier` (L195) | **Yes** (`tenant_isolation_suppliers`) | PK `id`; UQ `uq_suppliers_org_id`, `uq_suppliers_org_code` | `organization_id → organizations.id` (`RESTRICT`) | `ix_suppliers_organization_id`; CK `ck_suppliers_spend_nonneg` | `suppliers.py`, `contracts.py`, `documents.py`, `cases.py`, `governance.py`, `test_milestone_1.py` | **Reuse unchanged** |
| 9 | `external_entity_mappings` | `ExternalEntityMapping` (L243) | **Yes** (`tenant_isolation_external_entity_mappings`) | PK `id`; UQ `uq_ext_mapping_org_sys_vendor` (`organization_id, source_system, external_vendor_id`) | `organization_id → organizations.id`; Composite FK `fk_ext_mapping_org_supplier` → `suppliers(organization_id, id)` (`CASCADE`) | `ix_external_entity_mappings_organization_id`, `ix_external_entity_mappings_supplier_id` | `suppliers.py` (`GET/POST /integrations/mappings`), `seed.py` | **Extend additively (supplier-only)** |
| 10 | `contracts` | `Contract` (L280) | **Yes** (`tenant_isolation_contracts`) | PK `id`; UQ `uq_contracts_org_id`, `uq_contracts_org_number` | `organization_id → organizations.id`; Composite FK `fk_contracts_org_supplier` → `suppliers(organization_id, id)` (`RESTRICT`) | `ix_contracts_organization_id`, `ix_contracts_supplier_id`; CKs `ck_contracts_tcv_nonneg`, `ck_contracts_ytd_nonneg` | `contracts.py`, `suppliers.py`, `documents.py`, `cases.py`, `governance.py`, `test_milestone_1.py` | **Reuse unchanged** |
| 11 | `contract_versions` | `ContractVersion` (L334) | **Yes** (`tenant_isolation_contract_versions`) | PK `id`; UQ `uq_contract_versions_org_id`, `uq_contract_versions_ver` | Composite FK `fk_contract_versions_org_contract` → `contracts(organization_id, id)` (`CASCADE`) | `ix_contract_versions_organization_id`, `ix_contract_versions_contract_id` | `contracts.py`, `seed.py` | **Reuse unchanged** |
| 12 | `obligations` | `Obligation` (L371) | **Yes** (`tenant_isolation_obligations`) | PK `id`; UQ `uq_obligations_org_id` | Composite FKs to `contracts` (`CASCADE`), `contract_versions` (`RESTRICT`), `users` (`RESTRICT`) | `ix_obligations_organization_id`, `ix_obligations_contract_id`; CK `ck_obligations_exposure_nonneg` | `contracts.py`, `test_milestone_1.py` | **Reuse unchanged** |
| 13 | `documents` | `Document` (L429) | **Yes** (`tenant_isolation_documents`) | PK `id`; UQ `uq_documents_org_id`, `uq_documents_org_code` | Composite FKs to `suppliers` (`RESTRICT`), `contracts` (`RESTRICT`), self `superseded_by_id` (`RESTRICT`) | `ix_documents_organization_id`, `_supplier_id`, `_contract_id` | `documents.py`, `contracts.py`, `seed.py` | **Extend additively (native FKs)** |
| 14 | `transactions` | `Transaction` (L477) | **Yes** (`tenant_isolation_transactions`) | PK `id`; UQ `uq_transactions_org_id`, `uq_transactions_org_dedupe` | Composite FKs to `suppliers`, `contracts`, `plants` (`RESTRICT`) | `ix_transactions_organization_id`, `_supplier_id`, `_contract_id`, `_plant_id` | `evidence_items.transaction_id` FK (`cases.py`), `seed.py` (`txn_inv`) | **Preserve unchanged (deprecated legacy ledger)** |
| 15 | `assurance_runs` | `AssuranceRun` (L528) | **Yes** (`tenant_isolation_assurance_runs`) | PK `id`; UQ `uq_assurance_runs_org_id`, `_code`, `_dedupe` | Composite FKs to `suppliers`, `contracts` (`RESTRICT`) | `ix_assurance_runs_organization_id`, `_supplier_id`, `_contract_id` | `seed.py`; future Task 2C engine | **Reuse unchanged** |
| 16 | `assurance_checks` | `AssuranceCheck` (L571) | **Yes** (`tenant_isolation_assurance_checks`) | PK `id`; UQ `uq_assurance_checks_org_id`, `_dedupe` | Composite FKs to `assurance_runs` (`CASCADE`), `obligations` (`RESTRICT`) | `ix_assurance_checks_organization_id`, `_run_id` | `assurance_cases.check_id`, `seed.py` | **Reuse unchanged** |
| 17 | `assurance_cases` | `AssuranceCase` (L611) | **Yes** (`tenant_isolation_assurance_cases`) | PK `id`; UQ `uq_cases_org_id`, `uq_cases_org_number` | Composite FKs to `suppliers`, `contracts`, `obligations`, `assurance_checks`, `users` (`RESTRICT`) | `ix_assurance_cases_organization_id`, `_supplier_id`, `_contract_id`; CKs `ck_cases_claim_nonneg`, `ck_cases_recovery_nonneg` | `cases.py`, `suppliers.py`, `contracts.py`, `workflows.py`, `governance.py`, `fsm.py`, `test_milestone_1.py` | **Reuse unchanged** |
| 18 | `evidence_items` | `EvidenceItem` (L692) | **Yes** (`tenant_isolation_evidence_items`) | PK `id` | Composite FKs to `assurance_cases` (`CASCADE`), `documents`, `transactions`, `users` (`RESTRICT`) | `ix_evidence_items_organization_id`, `ix_evidence_items_case_id` | `cases.py`, `test_milestone_1.py` | **Extend additively (native FKs)** |
| 19 | `recovery_claims` | `RecoveryClaim` (L745) | **Yes** (`tenant_isolation_recovery_claims`) | PK `id`; UQ `uq_recovery_claims_org_ref` | Composite FK `fk_recovery_org_case` → `assurance_cases` (`CASCADE`) | `ix_recovery_claims_organization_id`, `_case_id`; CKs `ck_recovery_claim_positive`, `ck_recovery_recovered_nonneg` | `cases.py`, `suppliers.py`, `governance.py`, `test_milestone_1.py` | **Reuse unchanged** |
| 20 | `approval_workflows` | `ApprovalWorkflow` (L788) | **Yes** (`tenant_isolation_approval_workflows`) | PK `id`; UQ `uq_approvals_org_code` | Composite FKs to `assurance_cases`, `users` (`submitted_by_id`, `decided_by_id`) (`RESTRICT`) | `ix_approval_workflows_organization_id`, `_case_id`; CKs `ck_approvals_segregation_of_duties`, `ck_approvals_amount_nonneg` | `workflows.py`, `cases.py`, `governance.py`, `test_milestone_1.py` | **Reuse unchanged** |
| 21 | `audit_logs` | `AuditLog` (L848) | **Yes** (`tenant_isolation_audit_logs`) + **Immutability Trigger** `trg_audit_logs_immutable` | PK `id` | `organization_id → organizations.id`; `actor_id → users.id` (`SET NULL` — non-composite for Platform Admin cross-tenant audits) | `ix_audit_logs_organization_id`, `ix_audit_logs_org_created` | `audit.py`, `governance.py`, all routers, `test_milestone_1.py` | **Reuse unchanged** |
| 22 | `idempotency_keys` | `IdempotencyKey` (L879) | **Yes** (`tenant_isolation_idempotency_keys`) | PK `id`; UQ `uq_idempotency_org_key_ep` | `organization_id → organizations.id` (`RESTRICT`) | `ix_idempotency_keys_organization_id` | `audit.py`, `suppliers.py`, `contracts.py`, `documents.py`, `cases.py`, `workflows.py`, `test_milestone_1.py` | **Reuse unchanged** |

---

## C. Existing vs Proposed Entity Matrix

| Domain | Candidate Entity | Target Table | Action | Reasoning | Dependencies | Migration Impact |
|---|---|---|---|---|---|---|
| **Procurement** | Purchase Orders | `purchase_orders` | **Create** | `transactions` cannot represent PO headers, amendment versions, or multi-line / multi-GRN parent relationships. | `organizations`, `suppliers`, `contracts`, `plants`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Procurement** | Purchase Order Lines | `purchase_order_lines` | **Create** | Supports multi-SKU POs, UOM + source UOM conversion, inspection flags, and PO vs. contracted unit prices. | `purchase_orders` | Additive (`CREATE TABLE` + RLS) |
| **Procurement** | Goods Receipts | `goods_receipts` | **Create** | Supports partial deliveries and multiple GRNs per PO with dock, delivery note, and source receipt status. | `organizations`, `suppliers`, `purchase_orders`, `plants`, `documents`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Procurement** | Goods Receipt Lines | `goods_receipt_lines` | **Create** | Links received qty directly to `purchase_order_lines`, preserving UOM and separating WMS counts from QMS acceptance. | `goods_receipts`, `purchase_order_lines` | Additive (`CREATE TABLE` + RLS) |
| **Quality** | Quality Inspections & Inspection Lots | `quality_inspections` | **Create** | Unifies inspection header + lot result per GRN/GRN line, capturing `inspected_qty`, `accepted_qty`, `rejected_qty`, `disposition`, and `supersedes_inspection_id` for post-CAPA re-inspections. | `suppliers`, `purchase_orders`, `goods_receipts`, `goods_receipt_lines`, `documents`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Quality** | Non-Conformance Reports (NCRs) | `non_conformance_reports` | **Create** | Distinct QMS business record with defect category, severity, source estimated scrap, lifecycle status, and link to `assurance_cases`. | `suppliers`, `contracts`, `purchase_orders`, `goods_receipts`, `quality_inspections`, `assurance_cases`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Quality** | Quality Evidence References (MTCs / CoAs) | `documents` + `evidence_items` | **Extend** | Certificates are versioned `documents` rows linked natively via `quality_inspections.certificate_document_id` and `documents.quality_inspection_id`, and promoted to case evidence via native FKs on `evidence_items`. | `documents`, `quality_inspections`, `evidence_items` | Additive `ALTER TABLE` + composite FKs |
| **Quality** | Granular Inspection Defect Sub-Lines (SPC) | `inspection_defects` | **Defer** | Lot-level accepted/rejected counts + defect summary cover assurance workflows; store granular measurements in `quality_inspections.raw_metadata` JSONB until SPC phase. | `quality_inspections` | None in 0002 |
| **Finance** | Supplier Invoices | `supplier_invoices` | **Create** | Stores verbatim `source_*` amounts/currency AND normalized `signed_*` subtotal/tax/rounding/total amounts, duplicate fingerprint, and PDF `document_id`. | `suppliers`, `contracts`, `purchase_orders`, `documents`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Finance** | Invoice Lines | `supplier_invoice_lines` | **Create** | Captures line-level `billed_qty`, `uom`/`source_uom`, `billed_unit_price`, `tax_rate_pct`, `tax_code`, verbatim `source_*` and normalized `signed_*` line amounts, and native FKs to PO/GRN lines. Resolves Audit Risk F2 at DB level. | `supplier_invoices`, `purchase_order_lines`, `goods_receipt_lines` | Additive (`CREATE TABLE` + RLS) |
| **Finance** | Credit Notes | `supplier_invoices` (`document_type = 'CREDIT_NOTE'`) | **Fold into Create** | Unified AP ledger pattern (SAP `RBKP` / Oracle AP); preserves positive/negative verbatim source figures alongside strictly non-positive `signed_*` columns and `related_invoice_id` self-FK. | `supplier_invoices` | Handled by `supplier_invoices` |
| **Finance** | Debit Notes | `supplier_invoices` (`document_type = 'DEBIT_NOTE'`) | **Fold into Create** | Same unified AP model with `document_type = 'DEBIT_NOTE'`, non-negative `signed_*` columns, and `related_invoice_id` self-FK. | `supplier_invoices` | Handled by `supplier_invoices` |
| **Finance** | Payment References | `payment_references` | **Create** | Read-only ERP payment disbursement / remittance records linked to `supplier_invoices` with original source currency and paid amount. | `suppliers`, `supplier_invoices`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Finance** | Multi-Invoice Payment Allocations | `payment_allocations` | **Defer** | Single-invoice `payment_references.invoice_id` suffices for Task 2B/2C; add junction table when lump-sum multi-invoice wire splitting is needed. | `payment_references`, `supplier_invoices` | None in 0002 |
| **Communications** | Supplier Email Messages | `supplier_email_messages` | **Create** | Normalized email evidence (RFC 5322 `Message-ID`, `external_thread_id`, sender, recipients, subject, body, evidence relation, PO/contract/case links). | `suppliers`, `contracts`, `purchase_orders`, `assurance_cases`, `source_systems` | Additive (`CREATE TABLE` + RLS) |
| **Communications** | Email Threads | `supplier_email_messages.external_thread_id` | **Defer** | Indexed `(organization_id, source_system_id, external_thread_id, sent_at)` + `in_reply_to_ref` cleanly reconstructs conversation threads without an empty wrapper table. | `supplier_email_messages` | None in 0002 |
| **Communications** | Email Attachments | `email_attachments` | **Create** | Preserves attachment provenance (filename, MIME, SHA-256, S3-compatible pointer) and optional promotion link to `documents.id`. | `supplier_email_messages`, `documents` | Additive (`CREATE TABLE` + RLS) |
| **Communications** | Communication Evidence References | `evidence_items` + `correlation_links` | **Extend / Create** | Case evidence links directly via native `evidence_items.email_message_id` FK; pre-case cross-system links use `correlation_links`. | `evidence_items`, `correlation_links`, `supplier_email_messages` | Additive `ALTER TABLE` + `CREATE TABLE` |
| **Integration** | Source System Registry | `source_systems` | **Create** | Authoritative tenant-scoped registry of connected (or simulated) ERP, QMS, Email, DMS, and CLM source systems. | `organizations` | Additive (`CREATE TABLE` + RLS) |
| **Integration** | Source Connection Configuration | `source_systems` *(non-secret)* / `source_credentials` *(Deferred)* | **Fold / Defer** | Non-secret config lives on `source_systems`; secrets/OAuth tokens are **deferred** to KMS/Secrets Manager (never plaintext DB columns). | `source_systems` | Handled by `source_systems` |
| **Integration** | External Supplier Mappings | `external_entity_mappings` | **Extend (Supplier-Only)** | **2A.1 Fix:** Preserves `supplier_id NOT NULL` and `GET/POST /integrations/mappings` without overloading generic entity types; adds `source_system_id` FK and sync timestamps only. | `suppliers`, `source_systems` | Additive `ALTER TABLE` |
| **Integration** | Non-Supplier External Master Mappings (Contracts, Plants, Legal Entities, SKUs) | `external_master_mappings` | **Create** | **2A.1 Fix:** Dedicated, mutually-exclusive arc-constrained table with native composite FKs to `contracts`, `plants`, and `legal_entities` (plus SKU code mapping), eliminating the `supplier_id NOT NULL` conflict. | `organizations`, `source_systems`, `contracts`, `plants`, `legal_entities` | Additive (`CREATE TABLE` + RLS) |
| **Integration** | Ingestion Batches | `ingestion_batches` | **Create** | Execution ledger for scheduled syncs, historical backfills, webhook micro-batches, and quarantine replays. | `organizations`, `source_systems`, `users` | Additive (`CREATE TABLE` + RLS) |
| **Integration** | Source Record Checkpoints | `source_sync_checkpoints` | **Create** | Independent incremental watermarks & pagination cursors per `(organization_id, source_system_id, source_entity_type)`. | `organizations`, `source_systems`, `ingestion_batches` | Additive (`CREATE TABLE` + RLS) |
| **Integration** | Ingestion Events | `ingestion_events` | **Create** | Deduplicated webhook/event intake log with PostgreSQL `BEFORE UPDATE/DELETE` immutability trigger protecting identity & `raw_payload` while allowing status/retry transitions. | `organizations`, `source_systems`, `ingestion_batches` | Additive (`CREATE TABLE` + RLS + trigger) |
| **Integration** | Quarantined Records | `quarantined_records` | **Create** | Isolates unmapped vendors/contracts, out-of-order parent refs, UOM mismatches, payload-hash conflicts, or schema errors for controlled replay. | `organizations`, `source_systems`, `ingestion_events`, `suppliers`, `contracts`, `users`, `ingestion_batches` | Additive (`CREATE TABLE` + RLS) |
| **Integration** | Correlation References / Chains | `correlation_links` *(Chains deferred)* | **Create** | Persists explicit cross-domain graph edges (`from → to`) under a strict 6-point application-layer validation protocol; chains are computed dynamically from native FKs + `correlation_links`. | `organizations`, `purchase_orders`, `contracts`, `assurance_cases`, `users` | Additive (`CREATE TABLE` + RLS) |
| **Shared Refs** | Supplier & Contract References | `suppliers`, `contracts`, `contract_versions`, `obligations` | **Reuse** | Already tenant-scoped with composite FKs, human-verified obligations, and active APIs. | `organizations` | None |
| **Shared Refs** | Document References | `documents` | **Extend (Native FKs)** | **2A.1 Fix:** Adds `source_system_id`, S3 pointer metadata, and **native composite FKs** (`purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `invoice_id`, `email_message_id`) — zero polymorphic columns. | `source_systems`, `suppliers`, `contracts`, canonical tables | Additive `ALTER TABLE` |
| **Shared Refs** | Evidence References | `evidence_items` | **Extend (Native FKs)** | **2A.1 Fix:** Adds `source_system_id`, `evidence_role`, and **native composite FKs** to canonical targets with single-target arc CHECK — zero polymorphic columns. | `assurance_cases`, `documents`, `transactions`, `source_systems`, canonical tables | Additive `ALTER TABLE` |
| **Legacy** | Flat Transactions Stub | `transactions` | **Preserve (Deprecated)** | Referenced by `evidence_items.transaction_id` FK and `seed.py`. Kept intact in 0002 to avoid breaking Milestone 1 tests. | `evidence_items` | None |
| **Services** | Work Orders / Timesheets / Service Acceptances | `service_work_orders`, `service_timesheets`, `service_acceptances` | **Defer** | Keep Migration `0002` tightly scoped to Goods/ERP/QMS/Email/DMS; introduce Services canonical tables in Task 2D. | `contracts`, `suppliers`, `source_systems` | None in 0002 |

---

## D. Proposed Canonical Data Model

### Common Conventions Applied Across All 18 New Tenant-Scoped Tables
1. **Tenant Ownership & Composite Identity:** Every new table includes `id UUID PRIMARY KEY`, `organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT`, and `UNIQUE (organization_id, id)` whenever referenced by child tables via composite FK.
2. **PostgreSQL Row-Level Security:** Every new table executes `ALTER TABLE <tbl> ENABLE ROW LEVEL SECURITY; ALTER TABLE <tbl> FORCE ROW LEVEL SECURITY;` and receives the exact Milestone 1 `tenant_isolation_<tbl>` policy (`app.rls_bypass = 'on' OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`).
3. **Standard External Provenance Block** *(on every source-owned canonical entity table)*:
   - `source_system_id UUID NOT NULL` — composite FK `(organization_id, source_system_id) → source_systems(organization_id, id) ON DELETE RESTRICT`
   - `external_record_id VARCHAR(160) NOT NULL` — authoritative ID in the source system
   - `external_version VARCHAR(64) NULL` — source revision/change number/ETag if available
   - `source_updated_at TIMESTAMPTZ NULL` — last modification timestamp reported by the source system
   - `first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()` — immutable first ingestion timestamp in SCC
   - `last_synced_at TIMESTAMPTZ NOT NULL DEFAULT now()` — latest successful synchronization timestamp
   - `ingested_event_id UUID NULL` — composite FK `(organization_id, ingested_event_id) → ingestion_events(organization_id, id) ON DELETE SET NULL`
   - `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb` — lossless non-indexed source attributes
4. **Retention & Deletion Policy:** Canonical transaction, quality, invoice, and communication records are **never hard-deleted** during normal operations (`ON DELETE RESTRICT` on business FKs). Source cancellations/voids are captured via explicit status (`CANCELLED`, `VOIDED`, `REVERSED`, `SUPERSEDED`) to preserve evidence across 7–10 year statutory retention (`organizations.retention_years`).

---

### Group 1 — Integration & Ingestion Control Plane (6 New Tables)

#### 1. `source_systems`
*Registry of external (or simulated) enterprise source systems per tenant.*
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `system_code VARCHAR(64) NOT NULL`, `name VARCHAR(200) NOT NULL`, `domain_type VARCHAR(32) NOT NULL` (`ERP`, `QMS`, `EMAIL`, `DMS`, `CLM`, `WMS`, `CMMS`), `vendor_type VARCHAR(64) NOT NULL`, `integration_mode VARCHAR(32) NOT NULL` (`SIMULATED`, `REST_API`, `WEBHOOK`, `POLLING`, `SFTP`, `MANUAL_IMPORT`), `external_tenant_ref VARCHAR(120) NULL`, `is_simulated BOOLEAN NOT NULL DEFAULT true`, `connection_status VARCHAR(32) NOT NULL DEFAULT 'CONNECTED'` (`CONNECTED`, `DEGRADED`, `DISCONNECTED`, `CREDENTIAL_EXPIRED`, `DISABLED`), `sync_schedule VARCHAR(64) NULL`, `last_sync_at TIMESTAMPTZ NULL`, `config_metadata JSONB NOT NULL DEFAULT '{}'::jsonb` *(non-secret config only)*, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **Constraints & Indexes:** `uq_source_systems_org_id (organization_id, id)`, `uq_source_systems_org_code (organization_id, system_code)`, `ix_source_systems_org_domain (organization_id, domain_type)`.
- **Lifecycle & Audit:** SCC-managed status; all status/config changes append to `audit_logs`.

#### 2. `external_master_mappings` *(Added in Revision 2A.1 — Resolves Point 1 Conflict)*
*Dedicated, FK-enforced mapping table for non-supplier enterprise master entities (`CONTRACT`, `PLANT`, `LEGAL_ENTITY`, `MATERIAL_SKU`), keeping `external_entity_mappings` cleanly supplier-specific.*
- **Why Separate From `external_entity_mappings`:**
  - `external_entity_mappings` (`0001_milestone_1_foundation.py:189–208`) enforces `supplier_id NOT NULL` and `uq_ext_mapping_org_sys_vendor (organization_id, source_system, external_vendor_id)` and backs live `GET/POST /api/v1/integrations/mappings`.
  - Overloading `external_entity_mappings` with `PLANT` or `LEGAL_ENTITY` rows would force dropping `NOT NULL` on `supplier_id` (risking regressions in existing `INNER JOIN Supplier` queries at `suppliers.py:328`) or storing dummy vendor IDs.
  - Separating `external_master_mappings` preserves 100% Milestone 1 backward compatibility while giving non-supplier master mappings **true PostgreSQL composite foreign-key integrity** via a mutually-exclusive arc!
- **Key Columns:**
  - `id UUID PK`, `organization_id UUID NOT NULL`, `source_system_id UUID NOT NULL`
  - `entity_type VARCHAR(32) NOT NULL` — CHECK IN `('CONTRACT', 'PLANT', 'LEGAL_ENTITY', 'MATERIAL_SKU')`
  - `external_entity_id VARCHAR(160) NOT NULL` *(e.g. SAP Outline Agreement `OA-4600018291`, SAP `WERKS` `DE02`, SAP `BUKRS` `1000`, ERP material code)*
  - `external_version VARCHAR(64) NULL`
  - **Mutually-Exclusive Native Target Columns:**
    - `contract_id UUID NULL` — composite FK `(organization_id, contract_id) → contracts(organization_id, id) ON DELETE RESTRICT`
    - `plant_id UUID NULL` — composite FK `(organization_id, plant_id) → plants(organization_id, id) ON DELETE RESTRICT`
    - `legal_entity_id UUID NULL` — composite FK `(organization_id, legal_entity_id) → legal_entities(organization_id, id) ON DELETE RESTRICT`
    - `internal_sku_code VARCHAR(100) NULL` *(canonical SKU reference until a dedicated `materials` master table is introduced)*
  - `verified BOOLEAN NOT NULL DEFAULT false`, `verified_by_id UUID NULL` *(composite FK to `users`)*, `verified_at TIMESTAMPTZ NULL`
  - `first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `last_matched_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `source_updated_at TIMESTAMPTZ NULL`
  - `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb`
- **Exclusive Arc CHECK Constraint (`ck_ext_master_map_target_arc`):**
  ```sql
  (entity_type = 'CONTRACT'     AND contract_id IS NOT NULL AND plant_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL)
  OR (entity_type = 'PLANT'     AND plant_id IS NOT NULL AND contract_id IS NULL AND legal_entity_id IS NULL AND internal_sku_code IS NULL)
  OR (entity_type = 'LEGAL_ENTITY' AND legal_entity_id IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND internal_sku_code IS NULL)
  OR (entity_type = 'MATERIAL_SKU' AND internal_sku_code IS NOT NULL AND contract_id IS NULL AND plant_id IS NULL AND legal_entity_id IS NULL)
  ```
- **Unique & Query Indexes:**
  - `uq_ext_master_map_org_src_type_ext (organization_id, source_system_id, entity_type, external_entity_id)`
  - `ix_ext_master_map_org_contract (organization_id, contract_id) WHERE contract_id IS NOT NULL`
  - `ix_ext_master_map_org_plant (organization_id, plant_id) WHERE plant_id IS NOT NULL`
- **Foreign-Key & Tenant-Isolation Guarantee:** Because every DB-backed master target uses a composite `(organization_id, <target_id>)` FK + RLS, it is physically impossible to map Tenant A's SAP plant code to Tenant B's `plants` or `contracts` row, and `external_entity_mappings` retains its strict `supplier_id NOT NULL` guarantee!

#### 3. `ingestion_batches`
*Execution ledger for scheduled syncs, historical backfills, webhook micro-batches, and quarantine replays.*
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `source_system_id UUID NOT NULL`, `batch_code VARCHAR(64) NOT NULL`, `ingestion_mode VARCHAR(32) NOT NULL` (`WEBHOOK_MICROBATCH`, `SCHEDULED_POLL`, `HISTORICAL_BACKFILL`, `MANUAL_UPLOAD`, `QUARANTINE_REPLAY`), `entity_scope VARCHAR(64) NOT NULL`, `status VARCHAR(32) NOT NULL DEFAULT 'RUNNING'` (`QUEUED`, `RUNNING`, `SUCCEEDED`, `PARTIAL_SUCCESS`, `FAILED`, `CANCELLED`), `watermark_from TIMESTAMPTZ NULL`, `watermark_to TIMESTAMPTZ NULL`, `records_received INTEGER NOT NULL DEFAULT 0`, `records_applied INTEGER NOT NULL DEFAULT 0`, `records_skipped_duplicate INTEGER NOT NULL DEFAULT 0`, `records_quarantined INTEGER NOT NULL DEFAULT 0`, `records_failed INTEGER NOT NULL DEFAULT 0`, `initiated_by_id UUID NULL` *(composite FK to `users`)*, `error_summary TEXT NULL`, `started_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `completed_at TIMESTAMPTZ NULL`.
- **Constraints & Indexes:** `uq_ingestion_batches_org_id`, `uq_ingestion_batches_org_code`, composite FKs to `source_systems` and `users`, non-negative count CHECKs, `ix_ingestion_batches_org_src_started (organization_id, source_system_id, started_at DESC)`.

#### 4. `source_sync_checkpoints`
*Incremental polling watermarks and cursor tokens per `(organization_id, source_system_id, source_entity_type)`.*
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `source_system_id UUID NOT NULL`, `source_entity_type VARCHAR(48) NOT NULL`, `last_watermark_ts TIMESTAMPTZ NULL`, `last_cursor_token VARCHAR(512) NULL`, `last_batch_id UUID NULL`, `last_successful_sync_at TIMESTAMPTZ NULL`, `consecutive_failures INTEGER NOT NULL DEFAULT 0`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **Constraints & Indexes:** `uq_sync_checkpoints_org_src_entity (organization_id, source_system_id, source_entity_type)`, composite FKs to `source_systems` (`RESTRICT`) and `ingestion_batches` (`SET NULL`), CK `consecutive_failures >= 0`.

#### 5. `ingestion_events` *(Hardened in Revision 2A.1 — Point 5)*
*Forensic, deduplicated intake log for webhooks, event-bus deliveries, and polled change records.*
- **Immutable Event Identity & Raw Payload Fields** *(frozen once inserted; protected by PostgreSQL `BEFORE UPDATE OR DELETE` trigger `trg_ingestion_events_immutable`)*:
  - `id UUID PK`, `organization_id UUID NOT NULL`, `source_system_id UUID NOT NULL`
  - `external_event_id VARCHAR(160) NOT NULL` *(webhook delivery ID / ERP change-doc ID / deterministic poll key)*
  - `source_entity_type VARCHAR(48) NOT NULL`
  - `external_record_id VARCHAR(160) NOT NULL`
  - `external_version VARCHAR(64) NULL`
  - `event_type VARCHAR(64) NOT NULL`
  - `payload_sha256 VARCHAR(64) NOT NULL` *(SHA-256 of canonicalized JSON payload)*
  - `raw_payload JSONB NOT NULL`
  - `source_occurred_at TIMESTAMPTZ NULL`
  - `received_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Mutable Processing & Retry Lifecycle Fields** *(explicitly permitted by `trg_ingestion_events_immutable`)*:
  - `batch_id UUID NULL` *(composite FK to `ingestion_batches`; may be bound when worker picks up event)*
  - `processing_status VARCHAR(32) NOT NULL DEFAULT 'RECEIVED'` — CHECK IN `('RECEIVED', 'PROCESSING', 'PROCESSED', 'DUPLICATE_IGNORED', 'QUARANTINED', 'FAILED')`
  - `retry_count INTEGER NOT NULL DEFAULT 0` — CHECK `>= 0`
  - `next_retry_at TIMESTAMPTZ NULL`
  - `error_code VARCHAR(64) NULL`, `error_message TEXT NULL`
  - `processed_at TIMESTAMPTZ NULL`
- **Constraints & Indexes:**
  - `uq_ingestion_events_org_id (organization_id, id)`
  - `uq_ingestion_events_org_src_evt (organization_id, source_system_id, external_event_id)`
  - Composite FKs to `source_systems` (`RESTRICT`), `ingestion_batches` (`SET NULL`)
  - `ix_ingestion_events_org_status_retry (organization_id, processing_status, next_retry_at)`
  - `ix_ingestion_events_org_src_rec (organization_id, source_system_id, source_entity_type, external_record_id)`

#### 6. `quarantined_records`
*Controlled holding queue for unmatched, out-of-order, conflicting, or invalid source records.*
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `source_system_id UUID NOT NULL`, `ingestion_event_id UUID NULL`, `source_entity_type VARCHAR(48) NOT NULL`, `external_record_id VARCHAR(160) NOT NULL`, `quarantine_reason_code VARCHAR(64) NOT NULL` (`UNMAPPED_SUPPLIER`, `UNMAPPED_CONTRACT`, `MISSING_PARENT_PO`, `MISSING_PARENT_GRN`, `UOM_MISMATCH`, `EVENT_PAYLOAD_CONFLICT`, `INVALID_CURRENCY`, `SCHEMA_VALIDATION_ERROR`), `reason_detail TEXT NOT NULL`, `validation_errors JSONB NOT NULL DEFAULT '[]'::jsonb`, `raw_payload JSONB NOT NULL`, `resolution_status VARCHAR(32) NOT NULL DEFAULT 'OPEN'` (`OPEN`, `MAPPED_PENDING_REPLAY`, `REPROCESSED`, `SUPPRESSED`), `resolved_supplier_id UUID NULL`, `resolved_contract_id UUID NULL`, `resolved_by_id UUID NULL`, `resolved_at TIMESTAMPTZ NULL`, `reprocessed_batch_id UUID NULL`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **Constraints & Indexes:** `uq_quarantined_records_org_id`, composite FKs to `source_systems`, `ingestion_events`, `suppliers`, `contracts`, `users`, `ingestion_batches`; `ix_quarantined_org_status (organization_id, resolution_status, created_at DESC)`.
- **Lifecycle & Audit:** `OPEN → MAPPED_PENDING_REPLAY → REPROCESSED` or `OPEN → SUPPRESSED`. Resolution requires `mapping:resolve_quarantine` RBAC and writes to `audit_logs`.

---

### Group 2 — Procurement Canonical Tables (ERP Authoritative — 4 New Tables)

#### 7. `purchase_orders`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NOT NULL`, `contract_id UUID NULL`, `plant_id UUID NULL`, Standard External Provenance Block, `po_number VARCHAR(100) NOT NULL`, `po_status VARCHAR(32) NOT NULL` (`OPEN`, `ACKNOWLEDGED`, `PARTIALLY_DELIVERED`, `DELIVERED`, `DELAYED`, `CLOSED`, `CANCELLED`), `source_currency VARCHAR(8) NOT NULL`, `currency VARCHAR(8) NOT NULL DEFAULT 'USD'`, `source_total_amount NUMERIC(18, 4) NOT NULL`, `order_date DATE NOT NULL`, `expected_delivery_date DATE NULL`, `buyer_name VARCHAR(200) NULL`, `payment_terms VARCHAR(64) NULL`, `incoterms VARCHAR(32) NULL`.
- **Constraints & Indexes:** `uq_purchase_orders_org_id`, `uq_purchase_orders_org_src_ext`, `uq_purchase_orders_org_po_number (organization_id, po_number)`, composite FKs to `suppliers`, `contracts`, `plants`, `source_systems`, `ingestion_events`; CKs `source_total_amount >= 0`, `currency ~ '^[A-Z]{3}$'`; `ix_po_org_supplier_date`, `ix_po_org_contract`.

#### 8. `purchase_order_lines`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `purchase_order_id UUID NOT NULL`, `line_number INTEGER NOT NULL`, `external_line_id VARCHAR(120) NULL`, `material_sku VARCHAR(100) NOT NULL`, `material_description VARCHAR(255) NOT NULL`, `source_uom VARCHAR(32) NOT NULL`, `uom VARCHAR(32) NOT NULL` *(normalized UN/ECE Rec 20 code)*, `uom_conversion_factor NUMERIC(18, 6) NOT NULL DEFAULT 1.000000`, `ordered_qty NUMERIC(18, 4) NOT NULL`, `po_unit_price NUMERIC(18, 4) NOT NULL`, `source_line_total NUMERIC(18, 4) NOT NULL`, `currency VARCHAR(8) NOT NULL DEFAULT 'USD'`, `inspection_required BOOLEAN NOT NULL DEFAULT true`, `expected_delivery_date DATE NULL`, `line_status VARCHAR(32) NOT NULL DEFAULT 'OPEN'` (`OPEN`, `PARTIALLY_DELIVERED`, `DELIVERED`, `CLOSED`, `CANCELLED`), `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb`.
- **Constraints & Indexes:** `uq_po_lines_org_id`, `uq_po_lines_org_po_linenum`, composite FK to `purchase_orders` (`CASCADE`); CKs `ordered_qty > 0`, `po_unit_price >= 0`, `source_line_total >= 0`, `uom_conversion_factor > 0`, `currency ~ '^[A-Z]{3}$'`; `ix_po_lines_org_sku`.

#### 9. `goods_receipts`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NOT NULL`, `purchase_order_id UUID NOT NULL`, `plant_id UUID NULL`, `document_id UUID NULL`, Standard External Provenance Block, `grn_number VARCHAR(100) NOT NULL`, `po_number_ref VARCHAR(100) NOT NULL`, `receipt_date DATE NOT NULL`, `warehouse_dock VARCHAR(120) NULL`, `delivery_note_ref VARCHAR(120) NULL`, `carrier_ref VARCHAR(120) NULL`, `receipt_status VARCHAR(32) NOT NULL DEFAULT 'POSTED'` (`POSTED`, `REVERSED`, `CANCELLED`), `source_inspection_status VARCHAR(32) NOT NULL DEFAULT 'PENDING_INSPECTION'` (`PENDING_INSPECTION`, `PASSED`, `QUALITY_HOLD`, `INSPECTION_FAILED`, `NOT_REQUIRED`).
- **Constraints & Indexes:** `uq_goods_receipts_org_id`, `uq_goods_receipts_org_src_ext`, `uq_goods_receipts_org_grn_number`, composite FKs to `suppliers`, `purchase_orders`, `plants`, `documents`, `source_systems`, `ingestion_events`; `ix_grn_org_po_date`.

#### 10. `goods_receipt_lines`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `goods_receipt_id UUID NOT NULL`, `purchase_order_line_id UUID NOT NULL`, `line_number INTEGER NOT NULL`, `external_line_id VARCHAR(120) NULL`, `material_sku VARCHAR(100) NOT NULL`, `source_uom VARCHAR(32) NOT NULL`, `uom VARCHAR(32) NOT NULL`, `uom_conversion_factor NUMERIC(18, 6) NOT NULL DEFAULT 1.000000`, `received_qty NUMERIC(18, 4) NOT NULL`, `source_reported_accepted_qty NUMERIC(18, 4) NULL`, `source_reported_rejected_qty NUMERIC(18, 4) NULL`, `lot_batch_number VARCHAR(100) NULL`, `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb`.
- **Constraints & Indexes:** `uq_grn_lines_org_id`, `uq_grn_lines_org_grn_linenum`, composite FKs to `goods_receipts` (`CASCADE`) and `purchase_order_lines` (`RESTRICT`); CKs `received_qty > 0`, `uom_conversion_factor > 0`, non-negative `source_reported_*`; `ix_grn_lines_org_po_line`.

---

### Group 3 — Quality Canonical Tables (QMS Authoritative — 2 New Tables)

#### 11. `quality_inspections`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NOT NULL`, `purchase_order_id UUID NOT NULL`, `goods_receipt_id UUID NOT NULL`, `goods_receipt_line_id UUID NULL`, `plant_id UUID NULL`, `certificate_document_id UUID NULL`, `supersedes_inspection_id UUID NULL`, Standard External Provenance Block, `inspection_lot_number VARCHAR(100) NOT NULL`, `material_sku VARCHAR(100) NOT NULL`, `source_uom VARCHAR(32) NOT NULL DEFAULT 'EA'`, `uom VARCHAR(32) NOT NULL DEFAULT 'EA'`, `inspected_qty NUMERIC(18, 4) NOT NULL`, `accepted_qty NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`, `rejected_qty NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`, `measured_spec VARCHAR(255) NULL`, `required_spec VARCHAR(255) NULL`, `inspector_name VARCHAR(200) NULL`, `inspection_date DATE NOT NULL`, `disposition VARCHAR(32) NOT NULL` (`PENDING_INSPECTION`, `PASSED`, `QUALITY_HOLD`, `INSPECTION_FAILED`, `SUPERSEDED`), `certificate_ref VARCHAR(120) NULL`, `is_latest BOOLEAN NOT NULL DEFAULT true`.
- **Constraints & Indexes:** `uq_quality_inspections_org_id`, `uq_quality_inspections_org_src_ext`, `uq_quality_inspections_org_lot`, composite FKs to `suppliers`, `purchase_orders`, `goods_receipts`, `goods_receipt_lines`, `plants`, `documents`, `source_systems`, self `supersedes_inspection_id`; CKs `inspected_qty >= 0`, `accepted_qty >= 0`, `rejected_qty >= 0`, `(accepted_qty + rejected_qty) <= inspected_qty`, `supersedes_inspection_id IS NULL OR supersedes_inspection_id <> id`; `ix_qms_insp_org_grn_latest`.

#### 12. `non_conformance_reports`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NOT NULL`, `contract_id UUID NULL`, `purchase_order_id UUID NULL`, `goods_receipt_id UUID NULL`, `quality_inspection_id UUID NULL`, `plant_id UUID NULL`, `linked_case_id UUID NULL`, Standard External Provenance Block, `ncr_number VARCHAR(100) NOT NULL`, `severity VARCHAR(32) NOT NULL` (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `defect_category VARCHAR(100) NOT NULL`, `defect_details TEXT NOT NULL`, `uom VARCHAR(32) NOT NULL DEFAULT 'EA'`, `rejected_qty NUMERIC(18, 4) NOT NULL`, `source_currency VARCHAR(8) NOT NULL DEFAULT 'USD'`, `currency VARCHAR(8) NOT NULL DEFAULT 'USD'`, `source_estimated_scrap_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`, `ncr_status VARCHAR(32) NOT NULL` (`OPEN`, `UNDER_INVESTIGATION`, `AWAITING_SUPPLIER`, `CAPA_IN_PROGRESS`, `RESOLVED`, `CLOSED`), `opened_date DATE NOT NULL`, `closed_date DATE NULL`.
- **Constraints & Indexes:** `uq_ncrs_org_id`, `uq_ncrs_org_src_ext`, `uq_ncrs_org_number`, composite FKs to `suppliers`, `contracts`, `purchase_orders`, `goods_receipts`, `quality_inspections`, `plants`, `assurance_cases`, `source_systems`; CKs `rejected_qty >= 0`, `source_estimated_scrap_amount >= 0`, `currency ~ '^[A-Z]{3}$'`; `ix_ncrs_org_po`, `ix_ncrs_org_inspection`.

---

### Group 4 — Finance Canonical Tables (ERP / AP Authoritative — 3 New Tables)

#### 13. `supplier_invoices` *(Hardened in Revision 2A.1 — Point 3)*
*Unified AP invoice, credit note, and debit note header preserving verbatim source figures separately from normalized signed accounting amounts.*
- **Key Columns:**
  - `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NOT NULL`, `contract_id UUID NULL`, `purchase_order_id UUID NULL`, `related_invoice_id UUID NULL`, `document_id UUID NULL`
  - Standard External Provenance Block
  - `invoice_number VARCHAR(120) NOT NULL`
  - `document_type VARCHAR(24) NOT NULL DEFAULT 'INVOICE'` — CHECK IN `('INVOICE', 'CREDIT_NOTE', 'DEBIT_NOTE')`
  - `po_number_ref VARCHAR(100) NULL`, `grn_number_ref VARCHAR(100) NULL`
  - `invoice_date DATE NOT NULL`, `due_date DATE NULL`
  - **Verbatim Source-Reported Currency & Amounts** *(exact numbers emitted by ERP — NEVER sign-flipped)*:
    - `source_currency VARCHAR(8) NOT NULL`
    - `source_subtotal_amount NUMERIC(18, 4) NOT NULL`
    - `source_tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`
    - `source_total_amount NUMERIC(18, 4) NOT NULL`
  - **Normalized Accounting-Signed Currency & Amounts** *(deterministic sign convention for net AP aggregation)*:
    - `currency VARCHAR(8) NOT NULL DEFAULT 'USD'` *(uppercase ISO-4217)*
    - `signed_subtotal_amount NUMERIC(18, 4) NOT NULL`
    - `signed_tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`
    - `rounding_adjustment_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000` *(explicitly absorbs ERP header rounding / withholding deltas so header identity always balances!)*
    - `signed_total_amount NUMERIC(18, 4) NOT NULL`
  - `source_invoice_status VARCHAR(48) NOT NULL DEFAULT 'POSTED'` (`POSTED`, `MATCHED`, `EXCEPTION_FLAGGED`, `DISPUTED`, `APPROVED`, `VOIDED`, `CANCELLED`)
  - `source_payment_status VARCHAR(48) NOT NULL DEFAULT 'UNPAID'` (`UNPAID`, `PAYMENT_SCHEDULED`, `PAYMENT_HELD`, `PARTIALLY_PAID`, `PAID`, `CANCELLED`)
  - `duplicate_fingerprint VARCHAR(64) NOT NULL` *(indexed, non-unique SHA-256 of normalized `supplier_id + invoice_number + document_type + invoice_date + currency + signed_total_amount`)*
- **Constraints & Indexes:**
  - `uq_supplier_invoices_org_id (organization_id, id)`
  - `uq_supplier_invoices_org_src_ext (organization_id, source_system_id, external_record_id)`
  - Composite FKs to `suppliers`, `contracts`, `purchase_orders`, `documents`, `source_systems`, self `related_invoice_id` (`ON DELETE RESTRICT`)
  - **Accounting & Relationship CHECK Constraints:**
    - `ck_inv_currency_iso`: `currency ~ '^[A-Z]{3}$'`
    - `ck_inv_signed_convention`:
      `(document_type IN ('INVOICE', 'DEBIT_NOTE') AND signed_subtotal_amount >= 0 AND signed_tax_amount >= 0 AND signed_total_amount >= 0) OR (document_type = 'CREDIT_NOTE' AND signed_subtotal_amount <= 0 AND signed_tax_amount <= 0 AND signed_total_amount <= 0)`
    - `ck_inv_header_balance`: `signed_total_amount = signed_subtotal_amount + signed_tax_amount + rounding_adjustment_amount`
    - `ck_inv_related_not_self`: `related_invoice_id IS NULL OR related_invoice_id <> id`
    - `ck_inv_related_only_memo`: `(document_type = 'INVOICE' AND related_invoice_id IS NULL) OR (document_type IN ('CREDIT_NOTE', 'DEBIT_NOTE'))`
  - `ix_invoices_org_po (organization_id, purchase_order_id)`
  - `ix_invoices_org_related (organization_id, related_invoice_id) WHERE related_invoice_id IS NOT NULL`
  - `ix_invoices_org_supplier_num (organization_id, supplier_id, invoice_number)` *(non-unique by design)*
  - `ix_invoices_org_dup_fp (organization_id, duplicate_fingerprint)`

#### 14. `supplier_invoice_lines` *(Hardened in Revision 2A.1 — Points 3 & 4)*
*Line-level invoice, surcharge, freight, tax-adjustment, and credit-memo details.*
- **Key Columns:**
  - `id UUID PK`, `organization_id UUID NOT NULL`, `invoice_id UUID NOT NULL`, `purchase_order_line_id UUID NULL`, `goods_receipt_line_id UUID NULL`
  - `line_number INTEGER NOT NULL`, `external_line_id VARCHAR(120) NULL`
  - `charge_type VARCHAR(32) NOT NULL DEFAULT 'GOODS'` (`GOODS`, `SERVICE`, `SURCHARGE`, `FREIGHT`, `TAX_ADJUSTMENT`, `CREDIT_ADJUSTMENT`, `OTHER`)
  - `material_sku VARCHAR(100) NULL`, `description VARCHAR(255) NOT NULL`
  - `source_uom VARCHAR(32) NULL`, `uom VARCHAR(32) NULL`, `uom_conversion_factor NUMERIC(18, 6) NOT NULL DEFAULT 1.000000`
  - `billed_qty NUMERIC(18, 4) NOT NULL` *(positive magnitude; sign lives on `signed_*` monetary amounts so quantity math never inverts)*
  - `billed_unit_price NUMERIC(18, 4) NOT NULL` *(positive unit rate)*
  - `tax_code VARCHAR(32) NULL`, `tax_rate_pct NUMERIC(7, 4) NULL`
  - **Verbatim Source Line Amounts:** `source_line_subtotal NUMERIC(18, 4) NOT NULL`, `source_tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`, `source_line_total NUMERIC(18, 4) NOT NULL`
  - **Normalized Signed Line Amounts:** `signed_line_subtotal NUMERIC(18, 4) NOT NULL`, `signed_tax_amount NUMERIC(18, 4) NOT NULL DEFAULT 0.0000`, `signed_line_total NUMERIC(18, 4) NOT NULL`
  - `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb`
- **Constraints & Indexes:**
  - `uq_invoice_lines_org_id`, `uq_invoice_lines_org_inv_linenum`
  - Composite FKs to `supplier_invoices` (`CASCADE`), `purchase_order_lines` (`RESTRICT`), `goods_receipt_lines` (`RESTRICT`)
  - CKs: `billed_qty >= 0`, `billed_unit_price >= 0`, `uom_conversion_factor > 0`, `tax_rate_pct IS NULL OR (tax_rate_pct >= 0 AND tax_rate_pct <= 100)`, `signed_line_total = signed_line_subtotal + signed_tax_amount`
  - `ix_invoice_lines_org_po_line`, `ix_invoice_lines_org_grn_line`

#### 15. `payment_references`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NOT NULL`, `invoice_id UUID NULL`, Standard External Provenance Block, `payment_ref VARCHAR(120) NOT NULL`, `payment_date DATE NULL`, `source_currency VARCHAR(8) NOT NULL`, `currency VARCHAR(8) NOT NULL DEFAULT 'USD'`, `paid_amount NUMERIC(18, 4) NOT NULL`, `payment_method VARCHAR(48) NOT NULL` (`ACH`, `WIRE`, `SEPA`, `OFFSET`, `CHECK`), `payment_status VARCHAR(32) NOT NULL` (`SCHEDULED`, `HELD`, `PROCESSING`, `PAID`, `REVERSED`, `CANCELLED`), `bank_reference VARCHAR(120) NULL`.
- **Constraints & Indexes:** `uq_payment_refs_org_id`, `uq_payment_refs_org_src_ext`, composite FKs to `suppliers`, `supplier_invoices`, `source_systems`; CKs `paid_amount >= 0`, `currency ~ '^[A-Z]{3}$'`; `ix_payment_refs_org_invoice`.

---

### Group 5 — Communications Canonical Tables (Email Authoritative — 2 New Tables)

#### 16. `supplier_email_messages`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `supplier_id UUID NULL`, `contract_id UUID NULL`, `purchase_order_id UUID NULL`, `linked_case_id UUID NULL`, Standard External Provenance Block (`external_record_id` = RFC 5322 `Message-ID` / Graph ID), `email_code VARCHAR(64) NOT NULL`, `external_thread_id VARCHAR(160) NOT NULL`, `in_reply_to_ref VARCHAR(160) NULL`, `folder VARCHAR(32) NOT NULL DEFAULT 'INBOX'` (`INBOX`, `SENT`, `ARCHIVED`), `sender_address VARCHAR(255) NOT NULL`, `sender_name VARCHAR(200) NULL`, `recipient_addresses JSONB NOT NULL DEFAULT '[]'::jsonb`, `cc_addresses JSONB NOT NULL DEFAULT '[]'::jsonb`, `subject VARCHAR(500) NOT NULL`, `body_preview TEXT NOT NULL DEFAULT ''`, `body_text TEXT NOT NULL DEFAULT ''`, `sent_at TIMESTAMPTZ NOT NULL`, `is_flagged BOOLEAN NOT NULL DEFAULT false`, `evidence_relation VARCHAR(32) NOT NULL DEFAULT 'UNCLASSIFIED'` (`UNCLASSIFIED`, `SUPPORTS_CONTRACT`, `CONTRADICTS_CONTRACT`, `CLARIFICATION`, `INFORMATIONAL`).
- **Constraints & Indexes:** `uq_email_messages_org_id`, `uq_email_messages_org_src_ext`, `uq_email_messages_org_code`, composite FKs to `suppliers`, `contracts`, `purchase_orders`, `assurance_cases`, `source_systems`; `ix_email_org_thread_sent`, `ix_email_org_po`.

#### 17. `email_attachments`
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `email_message_id UUID NOT NULL`, `document_id UUID NULL`, `external_attachment_id VARCHAR(160) NOT NULL`, `file_name VARCHAR(255) NOT NULL`, `mime_type VARCHAR(120) NOT NULL`, `file_size_kb INTEGER NOT NULL DEFAULT 0`, `sha256_digest VARCHAR(64) NOT NULL`, `storage_provider VARCHAR(32) NOT NULL DEFAULT 's3_compatible'`, `storage_bucket VARCHAR(128) NULL`, `storage_key VARCHAR(512) NOT NULL`, `ingestion_status VARCHAR(32) NOT NULL DEFAULT 'DISCOVERED'` (`DISCOVERED`, `PROMOTED_TO_DMS`, `IGNORED`, `FAILED`), `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **Constraints & Indexes:** `uq_email_attachments_org_msg_ext`, composite FKs to `supplier_email_messages` (`CASCADE`), `documents` (`RESTRICT`); CK `file_size_kb >= 0`.

---

### Group 6 — Cross-System Correlation Table (SCC Authoritative — 1 New Table)

#### 18. `correlation_links` *(Hardened in Revision 2A.1 — Point 2 Polymorphic Safeguard)*
*Explicit, provenance-tracked cross-system graph edges complementing native FKs across the 10+ domain entity types.*
- **Key Columns:** `id UUID PK`, `organization_id UUID NOT NULL`, `anchor_po_id UUID NULL`, `anchor_contract_id UUID NULL`, `assurance_case_id UUID NULL`, `from_entity_type VARCHAR(48) NOT NULL`, `from_entity_id UUID NOT NULL`, `to_entity_type VARCHAR(48) NOT NULL`, `to_entity_id UUID NOT NULL`, `relationship_type VARCHAR(48) NOT NULL` (`GOVERNS`, `FULFILLS`, `INSPECTS`, `REJECTS`, `BILLS`, `CREDITS`, `PAYS`, `REFERENCES`, `SUPPORTS`, `CONTRADICTS`), `match_method VARCHAR(32) NOT NULL` (`EXACT_REF_ID`, `PO_NUMBER_MATCH`, `GRN_NUMBER_MATCH`, `HUMAN_VERIFIED`, `AI_PROPOSED`), `confidence_score NUMERIC(5, 4) NOT NULL DEFAULT 1.0000`, `verification_status VARCHAR(32) NOT NULL DEFAULT 'UNVERIFIED'` (`VERIFIED`, `UNVERIFIED`, `DISPUTED`, `SUPERSEDED`), `verified_by_id UUID NULL`, `verified_at TIMESTAMPTZ NULL`, `evidence_note TEXT NOT NULL DEFAULT ''`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- **Constraints & Indexes:**
  - `uq_corr_links_org_edge (organization_id, from_entity_type, from_entity_id, to_entity_type, to_entity_id, relationship_type)`
  - Composite FKs on `anchor_po_id`, `anchor_contract_id`, `assurance_case_id`, `verified_by_id`
  - **Strict Entity-Type Allowlist CHECK (`ck_corr_links_entity_types`):** Both `from_entity_type` and `to_entity_type` MUST be IN `('CONTRACT', 'OBLIGATION', 'PURCHASE_ORDER', 'PO_LINE', 'GOODS_RECEIPT', 'GRN_LINE', 'QUALITY_INSPECTION', 'NCR', 'SUPPLIER_INVOICE', 'INVOICE_LINE', 'PAYMENT_REFERENCE', 'EMAIL_MESSAGE', 'DOCUMENT', 'ASSURANCE_CASE')`
  - CK `confidence_score >= 0 AND confidence_score <= 1`
  - CK `NOT (from_entity_type = to_entity_type AND from_entity_id = to_entity_id)` *(no self-loops)*
  - `ix_corr_links_org_anchor_po`, `ix_corr_links_org_from`, `ix_corr_links_org_to`
- **Mandatory 6-Point Application-Layer Integrity & Tenant-Validation Protocol** *(because `from_entity_id` / `to_entity_id` are polymorphic and cannot carry native DB FKs)*:
  1. **Closed Registry Dispatch:** Service layer maps each allowed `entity_type` enum to its exact SQLAlchemy model class via a static `ENTITY_MODEL_REGISTRY` dictionary — arbitrary table names are rejected (`HTTP 422`).
  2. **Same-Transaction RLS Existence Proof:** Before inserting/updating a `correlation_links` row, the service executes `SELECT 1 FROM <model> WHERE id = :target_id AND organization_id = :org_id` for BOTH `from_entity` and `to_entity` under active `set_rls_org_context(db, org_id)` (never under `rls_bypass`). Missing or cross-tenant IDs abort with `HTTP 404 CORRELATION_TARGET_NOT_FOUND`.
  3. **Anchor Coherence Check:** Whenever `anchor_po_id`, `anchor_contract_id`, or `assurance_case_id` is supplied, composite FKs enforce same-org existence and the service validates that the linked endpoints belong to the same supplier/contract context (or marks `verification_status = 'DISPUTED'` if explicitly logging a cross-contract discrepancy).
  4. **Human Verification Guard:** `match_method = 'AI_PROPOSED'` MUST default to `verification_status = 'UNVERIFIED'` and can never auto-transition to `VERIFIED` without an authorized user (`case:verify_evidence`) setting `verified_by_id` and `verified_at`.
  5. **Audit Trail Enforcement:** Manual creation, human verification, or dispute of any `correlation_links` row appends an entry to `audit_logs`.
  6. **Orphan Integrity Verification Job:** Because canonical rows are never hard-deleted in normal operations, orphan edges should not arise; a scheduled/CI SQL integrity check verifies zero dangling `from_entity_id` / `to_entity_id` rows per tenant.

---

### Additive Extensions to 3 Existing Milestone 1 Tables *(Revised in 2A.1 — Zero Polymorphic Columns!)*

| Existing Table | Additive Columns (All Nullable or Safe Server Defaults) | Native Constraints / Indexes | Backward-Compatibility Guarantee |
|---|---|---|---|
| **`external_entity_mappings`** *(Strictly Supplier-Specific)* | `source_system_id UUID NULL`, `external_version VARCHAR(64) NULL`, `first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `source_updated_at TIMESTAMPTZ NULL`, `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb` | Composite FK `fk_ext_mapping_org_source_sys → source_systems(organization_id, id)` (`RESTRICT`); partial unique index `uq_ext_mapping_org_src_vendor` on `(organization_id, source_system_id, external_vendor_id) WHERE source_system_id IS NOT NULL` | **Point 1 Fix:** Preserves `supplier_id NOT NULL`, `source_system`, `external_vendor_id`, `uq_ext_mapping_org_sys_vendor`, and `GET/POST /api/v1/integrations/mappings` with zero semantic conflict. Non-supplier mappings live in `external_master_mappings`. |
| **`documents`** *(Native Composite FKs)* | **Provenance / S3:** `source_system_id UUID NULL`, `external_record_id VARCHAR(160) NULL`, `external_version VARCHAR(64) NULL`, `mime_type VARCHAR(120) NOT NULL DEFAULT 'application/pdf'`, `storage_provider VARCHAR(32) NOT NULL DEFAULT 's3_compatible'`, `storage_bucket VARCHAR(128) NULL`, `source_uri VARCHAR(512) NULL`, `source_updated_at TIMESTAMPTZ NULL`, `last_synced_at TIMESTAMPTZ NULL`, `raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb`<br>**Native Canonical Transaction FKs:** `purchase_order_id UUID NULL`, `goods_receipt_id UUID NULL`, `quality_inspection_id UUID NULL`, `invoice_id UUID NULL`, `email_message_id UUID NULL` | Composite FKs to `source_systems`, `purchase_orders`, `goods_receipts`, `quality_inspections`, `supplier_invoices`, `supplier_email_messages` (all `ON DELETE RESTRICT`); partial unique index `uq_documents_org_src_ext` on `(organization_id, source_system_id, external_record_id) WHERE source_system_id IS NOT NULL AND external_record_id IS NOT NULL`; partial indexes on each non-null canonical FK | **Point 2 Fix:** Replaces polymorphic `related_entity_type/id` with true PostgreSQL composite FKs. Keeps `supplier_id NOT NULL` (`GET /documents` `INNER JOIN Supplier` unaffected) and allows a single document (e.g., Invoice PDF or MTC) to link to multiple parents (`contract_id` + `purchase_order_id` + `invoice_id`). |
| **`evidence_items`** *(Native Composite FKs + Single-Target Arc)* | **Provenance:** `source_system_id UUID NULL`, `evidence_role VARCHAR(32) NOT NULL DEFAULT 'SUPPORTING'`, `external_record_id VARCHAR(160) NULL`, `source_snapshot JSONB NULL`<br>**Native Canonical Target FKs:** `purchase_order_id UUID NULL`, `purchase_order_line_id UUID NULL`, `goods_receipt_id UUID NULL`, `goods_receipt_line_id UUID NULL`, `quality_inspection_id UUID NULL`, `ncr_id UUID NULL`, `invoice_id UUID NULL`, `invoice_line_id UUID NULL`, `email_message_id UUID NULL` | Composite FKs to `source_systems`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `quality_inspections`, `non_conformance_reports`, `supplier_invoices`, `supplier_invoice_lines`, `supplier_email_messages` (all `ON DELETE RESTRICT`); CK `evidence_role IN ('SUPPORTING', 'CONTRADICTING', 'CONTEXTUAL')`; CK `ck_evidence_single_canonical_target`: `num_nonnulls(purchase_order_id, purchase_order_line_id, goods_receipt_id, goods_receipt_line_id, quality_inspection_id, ncr_id, invoice_id, invoice_line_id, email_message_id) <= 1` | **Point 2 Fix:** Eliminates polymorphic `canonical_entity_type/id` entirely! Preserves `case_id NOT NULL`, `document_id` (allowed alongside a canonical target FK as supporting PDF), legacy `transaction_id`, and all Case FSM evidence gates. |

---

## E. Relationship and ER Diagram

The Mermaid ER diagram distinguishes **Existing Milestone 1 tables** (`[EX]`), **Extended Milestone 1 tables** (`[EXT]`), and **Proposed Task 2B tables** (`[NEW]`):

```mermaid
erDiagram
    %% ── EXISTING MILESTONE 1 TENANT & MASTER TABLES ──
    organizations ||--o{ legal_entities : "owns [EX]"
    organizations ||--o{ plants : "owns [EX]"
    legal_entities ||--o{ plants : "operates [EX]"
    organizations ||--o{ suppliers : "monitors [EX]"
    suppliers ||--o{ contracts : "governed_by [EX]"
    contracts ||--o{ contract_versions : "amended_by [EX]"
    contracts ||--o{ obligations : "defines [EX]"
    contract_versions ||--o{ obligations : "versions [EX]"
    suppliers ||--o{ external_entity_mappings : "supplier_id_map [EXT]"

    %% ── NEW INTEGRATION & INGESTION CONTROL PLANE ──
    organizations ||--o{ source_systems : "connects [NEW]"
    source_systems ||--o{ external_entity_mappings : "vendor_source [EXT]"
    source_systems ||--o{ external_master_mappings : "master_source [NEW]"
    contracts ||--o{ external_master_mappings : "contract_map [NEW]"
    plants ||--o{ external_master_mappings : "plant_map [NEW]"
    legal_entities ||--o{ external_master_mappings : "entity_map [NEW]"
    source_systems ||--o{ ingestion_batches : "runs [NEW]"
    source_systems ||--o{ source_sync_checkpoints : "tracks_watermark [NEW]"
    ingestion_batches ||--o{ source_sync_checkpoints : "advances [NEW]"
    source_systems ||--o{ ingestion_events : "emits_immutable [NEW]"
    ingestion_batches ||--o{ ingestion_events : "groups [NEW]"
    ingestion_events ||--o{ quarantined_records : "quarantines [NEW]"
    source_systems ||--o{ quarantined_records : "originates [NEW]"

    %% ── NEW PROCUREMENT CANONICAL TABLES (ERP) ──
    source_systems ||--o{ purchase_orders : "owns_snapshot [NEW]"
    suppliers ||--o{ purchase_orders : "receives [NEW]"
    contracts ||--o{ purchase_orders : "governs [NEW]"
    plants ||--o{ purchase_orders : "orders_for [NEW]"
    purchase_orders ||--o{ purchase_order_lines : "contains [NEW]"

    source_systems ||--o{ goods_receipts : "owns_snapshot [NEW]"
    purchase_orders ||--o{ goods_receipts : "fulfilled_by_many [NEW]"
    goods_receipts ||--o{ goods_receipt_lines : "contains [NEW]"
    purchase_order_lines ||--o{ goods_receipt_lines : "received_against [NEW]"

    %% ── NEW QUALITY CANONICAL TABLES (QMS) ──
    source_systems ||--o{ quality_inspections : "owns_snapshot [NEW]"
    goods_receipts ||--o{ quality_inspections : "inspected_by [NEW]"
    goods_receipt_lines ||--o{ quality_inspections : "line_inspected_by [NEW]"
    quality_inspections ||--o{ quality_inspections : "supersedes_reinspection [NEW]"
    documents ||--o{ quality_inspections : "certificate_pdf [EXT]"
    quality_inspections ||--o{ non_conformance_reports : "raises [NEW]"

    %% ── NEW FINANCE CANONICAL TABLES (ERP AP) ──
    source_systems ||--o{ supplier_invoices : "owns_snapshot [NEW]"
    suppliers ||--o{ supplier_invoices : "submits [NEW]"
    purchase_orders ||--o{ supplier_invoices : "billed_against [NEW]"
    supplier_invoices ||--o{ supplier_invoices : "credit_debit_ref [NEW]"
    documents ||--o{ supplier_invoices : "invoice_pdf [EXT]"
    supplier_invoices ||--o{ supplier_invoice_lines : "itemized_by [NEW]"
    purchase_order_lines ||--o{ supplier_invoice_lines : "bills_po_line [NEW]"
    goods_receipt_lines ||--o{ supplier_invoice_lines : "bills_grn_line [NEW]"
    supplier_invoices ||--o{ payment_references : "settled_by [NEW]"

    %% ── NEW COMMUNICATIONS & EXTENDED DOCUMENTS (NATIVE FKs) ──
    source_systems ||--o{ supplier_email_messages : "owns_snapshot [NEW]"
    suppliers ||--o{ supplier_email_messages : "exchanges [NEW]"
    purchase_orders ||--o{ supplier_email_messages : "discussed_in [NEW]"
    supplier_email_messages ||--o{ email_attachments : "carries [NEW]"
    documents ||--o{ email_attachments : "promoted_to [EXT]"
    source_systems ||--o{ documents : "ingested_from [EXT]"
    purchase_orders ||--o{ documents : "po_docs [EXT]"
    goods_receipts ||--o{ documents : "grn_docs [EXT]"
    supplier_invoices ||--o{ documents : "inv_docs [EXT]"

    %% ── EXISTING SCC ASSURANCE ENGINE & NATIVE EVIDENCE FKs ──
    purchase_orders ||--o{ correlation_links : "anchored_by [NEW]"
    contracts ||--o{ correlation_links : "anchored_by [NEW]"
    assurance_cases ||--o{ correlation_links : "evidenced_by [NEW]"
    assurance_runs ||--o{ assurance_checks : "executes [EX]"
    assurance_checks ||--o{ assurance_cases : "opens [EX]"
    assurance_cases ||--o{ evidence_items : "verified_via [EXT]"
    documents ||--o{ evidence_items : "cites_doc [EXT]"
    purchase_order_lines ||--o{ evidence_items : "cites_po_line [EXT]"
    goods_receipt_lines ||--o{ evidence_items : "cites_grn_line [EXT]"
    quality_inspections ||--o{ evidence_items : "cites_qms [EXT]"
    supplier_invoice_lines ||--o{ evidence_items : "cites_inv_line [EXT]"
    supplier_email_messages ||--o{ evidence_items : "cites_email [EXT]"
    transactions ||--o{ evidence_items : "legacy_txn_fk [EX-DEPR]"
    assurance_cases ||--o{ recovery_claims : "recovers [EX]"
    assurance_cases ||--o{ approval_workflows : "approved_by_sod [EX]"
```

---

## F. Source-System Identity, Event Integrity and Idempotency Design

### 1. External Identity Strategy
- **Tenant + Source Scoping:** External IDs are never assumed globally unique; every source-owned entity enforces `UNIQUE (organization_id, source_system_id, external_record_id)`.
- **Master Entity Resolution:**
  - Suppliers resolve via `external_entity_mappings(organization_id, source_system_id, external_vendor_id)` (preserving existing `source_system` string fallback during transition).
  - Contracts, Plants, Legal Entities, and SKUs resolve via `external_master_mappings(organization_id, source_system_id, entity_type, external_entity_id)`.
  - Unmapped references route to `quarantined_records` (`UNMAPPED_SUPPLIER` / `UNMAPPED_CONTRACT`) — never fabricated or silently dropped.

### 2. Ingestion Event Immutability & Payload-Hash Conflict Handling *(Point 5)*
`ingestion_events` enforces a strict split between **immutable forensic payload identity** and **mutable worker processing state**, backed by PostgreSQL trigger `trg_ingestion_events_immutable`:
- **Immutable Columns (`UPDATE` raises `ERRCODE '55000'`; `DELETE` always raises `ERRCODE '55000'`):** `id`, `organization_id`, `source_system_id`, `external_event_id`, `source_entity_type`, `external_record_id`, `external_version`, `event_type`, `payload_sha256`, `raw_payload`, `source_occurred_at`, `received_at`.
- **Mutable Columns (Permitted in `UPDATE`):** `batch_id`, `processing_status`, `retry_count`, `next_retry_at`, `error_code`, `error_message`, `processed_at`.
- **Duplicate & Conflict Matrix on `(organization_id, source_system_id, external_event_id)`:**
  1. **New `external_event_id`:** Insert `ingestion_events` (`RECEIVED`) and enqueue/process normally.
  2. **Existing `external_event_id` + IDENTICAL `payload_sha256`:**
     - If prior `processing_status IN ('PROCESSED', 'DUPLICATE_IGNORED')`: Safe idempotent replay! Return `200 OK` (`duplicate: true, existingEventId: ...`), increment `records_skipped_duplicate`, and perform zero canonical mutations.
     - If prior `processing_status = 'FAILED'`: Allow explicit retry transition (`FAILED → PROCESSING`, `retry_count = retry_count + 1`) on the same event row without inserting a duplicate.
     - If prior `processing_status = 'QUARANTINED'`: Return `202 Accepted` referencing the existing `quarantined_records` ticket rather than creating duplicate quarantine entries.
  3. **Existing `external_event_id` + DIFFERENT `payload_sha256` (`EVENT_PAYLOAD_CONFLICT`):**
     - **NEVER overwrite `raw_payload` and NEVER silently drop!**
     - Reject synchronous webhook/API calls with **`HTTP 409 EVENT_PAYLOAD_CONFLICT`** (consistent with `IDEMPOTENCY_KEY_CONFLICT` in `backend/app/core/audit.py:80–86`).
     - Record a `quarantined_records` entry (`quarantine_reason_code = 'EVENT_PAYLOAD_CONFLICT'`, linking `ingestion_event_id` to the original event and storing the conflicting payload in `quarantined_records.raw_payload`) and append a `Flagged` security/data-integrity entry in `audit_logs`!

### 3. Two-Layer Idempotency Summary (Reusing `idempotency_keys`)

| Scenario | Enforcement Layer | Table / Constraint | Behavior |
|---|---|---|---|
| **HTTP API Retry** (`POST /suppliers`, `POST /contracts`, future `POST /ingestion/...`) | **Reuse existing `idempotency_keys`** (`audit.py`) | `uq_idempotency_org_key_ep (organization_id, idempotency_key, endpoint)` | Same key + same `request_hash` → replays stored response; different payload → `HTTP 409 IDEMPOTENCY_KEY_CONFLICT`. |
| **Webhook / Event Redelivery** | `ingestion_events` | `uq_ingestion_events_org_src_evt` + `payload_sha256` | Same hash → idempotent no-op; different hash → `HTTP 409 EVENT_PAYLOAD_CONFLICT` + quarantine + audit log. |
| **Overlapping Poll / Historical Backfill** | Canonical natural key + `source_sync_checkpoints` | `uq_<entity>_org_src_ext` + `external_version` / `source_updated_at` | Unchanged payload → skip; newer version → deterministic upsert (preserving `first_seen_at`). |
| **Post-CAPA QMS Re-Inspection** | Append-supersede pattern | `quality_inspections.supersedes_inspection_id` + `is_latest` | Inserts new lot row, flips superseded lot to `is_latest = false, disposition = 'SUPERSEDED'`; zero lab history lost. |
| **Duplicate Supplier Billing** | Non-unique fingerprint index | `supplier_invoices.duplicate_fingerprint` + `ix_invoices_org_supplier_num` | Ingests both AP documents (distinct `external_record_id`) so deterministic engine flags `RULE-INV-DUPLICATE-04C`. |

---

## G. Financial, Quantity, UOM and Currency Integrity

### 1. Monetary Precision & Rounding
Aligned strictly with `backend/app/core/money.py` (`LEDGER_QUANT = Decimal("0.0001")`, `DISPLAY_QUANT = Decimal("0.01")`, `ROUNDING_MODE = ROUND_HALF_UP`):
- All monetary columns use **`NUMERIC(18, 4)`** (never `FLOAT`/`DOUBLE PRECISION`). Four decimal places accommodate sub-cent industrial unit pricing (`$0.0425/fastener`, `$271.6700/valve`) and exact pre-rounding tax/line totals.
- Percentages use `NUMERIC(6, 2)` (or `NUMERIC(7, 4)` for `tax_rate_pct`, e.g., `8.2500%`); correlation confidence uses `NUMERIC(5, 4)`.

### 2. Invoice, Credit Note & Debit Note Accounting Semantics *(Point 3)*
1. **Source-Reported Preservation:** Every `supplier_invoices` header and `supplier_invoice_lines` row stores verbatim `source_currency`, `source_subtotal_amount`, `source_tax_amount`, and `source_total_amount` exactly as received from the ERP (whether the ERP reports a credit note as `+15000.0000` with `SHKZG='H'` or `-15000.0000`). Original source numbers are **never mutated or sign-flipped**.
2. **Normalized Accounting Sign Convention:** Every invoice header and line also stores normalized `signed_subtotal_amount`, `signed_tax_amount`, and `signed_total_amount` enforced by PostgreSQL CHECK constraints:
   - `INVOICE` and `DEBIT_NOTE`: `signed_* >= 0`.
   - `CREDIT_NOTE`: `signed_* <= 0`.
   - **Header Balance Invariant:** `signed_total_amount = signed_subtotal_amount + signed_tax_amount + rounding_adjustment_amount` (where `rounding_adjustment_amount` explicitly captures ERP header-vs-sum-of-lines tax/penny rounding deltas instead of hiding them).
   - **Line Balance Invariant:** `signed_line_total = signed_line_subtotal + signed_tax_amount`; `billed_qty >= 0` and `billed_unit_price >= 0` remain positive magnitudes while the sign resides on `signed_*` amounts, ensuring net billed exposure is simply `SUM(signed_subtotal_amount)` (pre-tax) or `SUM(signed_total_amount)` (gross) across invoices + credit notes + debit notes!
3. **Tax Treatment:** Tax is explicitly separated at both header (`signed_tax_amount`) and line (`tax_code`, `tax_rate_pct`, `signed_tax_amount`) levels. Contract price-variance calculations compare **pre-tax** `billed_unit_price` / `signed_line_subtotal` against contracted unit rates so regional VAT/sales-tax differences (`0%` vs `19%` German MwSt vs `8%` US sales tax) never trigger false price-variance findings.
4. **`related_invoice_id` Constraints & Relationship Behavior:**
   - Composite FK `(organization_id, related_invoice_id) → supplier_invoices(organization_id, id) ON DELETE RESTRICT`.
   - DB CHECK blocks self-references (`related_invoice_id <> id`) and forbids standard invoices from referencing a parent invoice (`document_type = 'INVOICE' → related_invoice_id IS NULL`).
   - `CREDIT_NOTE` and `DEBIT_NOTE` may set `related_invoice_id` (referencing a specific original invoice) OR leave it `NULL` (for standalone quarterly volume-rebate or multi-invoice settlement credit memos).
   - Service-layer rule (Task 2B/2C): when `related_invoice_id IS NOT NULL`, verify target row has `document_type = 'INVOICE'`, matching `supplier_id`, and matching `currency` (preventing nested memo-of-memo chains or cross-supplier credit attachment).

### 3. Quantity & Unit-of-Measure (UOM) Integrity *(Point 4)*
- **Quantity Precision:** All quantity columns (`ordered_qty`, `received_qty`, `inspected_qty`, `accepted_qty`, `rejected_qty`, `billed_qty`) use **`NUMERIC(18, 4)`** (matching Milestone 1 `transactions.quantity`), supporting discrete (`EA`, `PCS`: `1000.0000`) and continuous manufacturing measures (`MT`: `12.4750` = 0.1 kg resolution, `KG`: `0.0001` = 0.1 g, `M`, `L`, `HR`: `6.5000`).
- **UOM Representation & Multi-Unit Manufacturing Support:**
  - Every line-level procurement, receipt, and invoice table stores three explicit UOM columns:
    1. `source_uom VARCHAR(32)`: verbatim ERP/supplier UOM string (e.g., `'ST'`, `'PCE'`, `'TO'`, `'KGM'`, `'BOX-100'`).
    2. `uom VARCHAR(32)`: normalized UN/ECE Rec 20 canonical code (`'EA'`, `'MT'`, `'KG'`, `'LB'`, `'M'`, `'MM'`, `'L'`, `'HR'`, `'BOX'`, `'CTR'`).
    3. `uom_conversion_factor NUMERIC(18, 6) NOT NULL DEFAULT 1.000000` *(CHECK `> 0`)*: multiplier converting `source_uom` to the contract/PO base `uom` (e.g., `1 BOX-100 = 100.000000 EA`, `1 KG = 0.001000 MT`).
  - **Strict Cross-UOM Guard:** If a GRN line or Invoice line arrives in a different `uom` from its parent `purchase_order_line` without a verified conversion factor, ingestion/reconciliation flags `UOM_MISMATCH` (`quarantined_records` / incomplete verification) rather than performing invalid cross-unit arithmetic.
- **Strict Separation of Quantity Rounding vs. Currency Rounding:**
  - **Quantities are NEVER rounded to integer or 2-decimal currency display scale** (`0.01`) during storage or intermediate calculations. Exact `Decimal` precision at `NUMERIC(18, 4)` is preserved end-to-end (e.g., `12.4750 MT × $3,840.0000/MT = $47,904.0000`).
  - **Currency rounding (`ROUND_HALF_UP` to `0.0001` ledger / `0.01` display per `money.py`) applies ONLY to monetary outputs** after exact `Decimal` multiplication (`qty * unit_price`), never truncating or rounding quantities first.

### 4. Currency Policy Reassessment *(Revised Decision D5 — Point 6)*
Repository inspection verified four distinct currency scopes currently active across the codebase:

| Layer | Exact File & Line | Current Enforcement |
|---|---|---|
| **Frontend Settings & Contract Types** | `src/types/governance.ts:76`, `src/types/contract.ts:72`, `src/types/enterprise.ts:165`, `src/features/settings/SettingsPage.tsx:373–374` | Strictly `'USD' \| 'EUR'` (`SettingsPage` dropdown renders only `USD` and `EUR`). |
| **Frontend Legal Entity Type** | `src/types/enterprise.ts:155` | `'USD' \| 'EUR' \| 'INR' \| 'MXN'` (reflecting Detroit, Stuttgart, Pune, Monterrey plants). |
| **Backend Governance API** | `backend/app/api/v1/governance.py:34` | `UpdateSettingsRequest.default_currency` regex `^(USD\|EUR)$` (matches frontend Settings UI). |
| **Backend Money & Settlement API** | `backend/app/core/money.py:14`, `backend/app/api/v1/cases.py:577` | `SUPPORTED_CURRENCIES = {"USD", "EUR", "GBP"}` (applied to `POST /settlement`). |
| **PostgreSQL Database (`0001`)** | `backend/alembic/versions/0001_milestone_1_foundation.py` | `currency VARCHAR(8)` with **no enum CHECK constraint** (defaults `'USD'`). |

**Corrected Policy (Replaces Earlier D5):**
1. **Canonical Transaction Tables (`0002`):** Enforce **ISO-4217 3-letter uppercase format only** (`currency ~ '^[A-Z]{3}$'`) on `purchase_orders`, `purchase_order_lines`, `non_conformance_reports`, `supplier_invoices`, and `payment_references` (while storing verbatim `source_currency`). Do **NOT** hardcode a `USD/EUR`-only DB enum, because global manufacturing ERPs legitimately emit `USD`, `EUR`, `GBP`, `MXN`, `INR`, `JPY`, etc., and SCC must ingest original source currencies faithfully to detect contract-vs-invoice FX mismatches (`RULE-FX-MISMATCH-04D`).
2. **Existing Governance & Money APIs (`governance.py`, `money.py`):** **DO NOT expand `UpdateSettingsRequest.default_currency` or `SUPPORTED_CURRENCIES` in Task 2B!** Expanding `governance.py` to `GBP` without simultaneously updating `src/types/governance.ts`, `src/types/contract.ts`, `SettingsPage.tsx`, `src/domain/formatters.ts`, and FX rate conversion logic would create an API-to-UI contract break (saving `GBP` in backend settings would fail frontend validation / render an unmatched dropdown value). Any expansion of reporting/settlement currencies must be executed later as a coordinated full-stack task with an explicit FX-rate policy.

---

## H. Security and Tenant Isolation

### 1. Row-Level Security (RLS) Policy Plan
All **18 new tables** are tenant-scoped (`organization_id NOT NULL`). None of the new tables are global. Migration `0002` applies `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and the exact Milestone 1 `tenant_isolation_<tbl>` policy to every table in `NEW_TENANT_SCOPED_TABLES`:
```sql
ALTER TABLE <tbl> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <tbl> FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation_<tbl> ON <tbl>
USING (
    current_setting('app.rls_bypass', true) = 'on'
    OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
)
WITH CHECK (
    current_setting('app.rls_bypass', true) = 'on'
    OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
);
```
Post-0002 totals: **2 global tables** (`organizations`, `login_attempts`) + **38 RLS-enforced tenant-scoped tables** (20 existing + 18 new) = **40 tables**.

### 2. Composite Foreign Key Strategy
Every parent-child relationship across tenant-scoped tables — including all new native FKs on `external_master_mappings`, `documents`, and `evidence_items` — uses a **composite foreign key `(organization_id, <parent_id>) → <parent_table>(organization_id, id)`** backed by `UNIQUE (organization_id, id)`. Cross-tenant joins are physically impossible at the PostgreSQL constraint layer even under `app.rls_bypass = 'on'`.

### 3. Immutability & Audit Controls
- `audit_logs` remains protected by `trg_audit_logs_immutable` (`BEFORE UPDATE OR DELETE`).
- `ingestion_events` gains `trg_ingestion_events_immutable` (`BEFORE UPDATE OR DELETE`), blocking `DELETE` unconditionally and blocking `UPDATE` whenever any immutable identity/payload column (`id`, `organization_id`, `source_system_id`, `external_event_id`, `source_entity_type`, `external_record_id`, `external_version`, `event_type`, `payload_sha256`, `raw_payload`, `source_occurred_at`, `received_at`) changes via `IS DISTINCT FROM`.
- `audit_logs` records are emitted for: source system registration/status changes, external master mapping verification, quarantine resolution/suppression, `EVENT_PAYLOAD_CONFLICT` flags, manual `correlation_links` verification/dispute, and material source-version snapshot updates.

---

## I. API and Frontend Compatibility

| Existing Endpoint / Asset | Verified Repo Dependency | Impact of Revised Task 2B Schema | Compatibility Guarantee |
|---|---|---|---|
| `GET/POST /api/v1/suppliers`, `GET /api/v1/suppliers/{id}` (`suppliers.py`) | Reads `suppliers`, `contracts`, `assurance_cases`; returns hardcoded `"exceptions": [], "goodsReceipts": [], "workOrders": []` (`L286–288`). | **Zero breaking change.** Unblocks real `goodsReceipts` population in Task 2C. | Response envelopes unchanged. |
| `GET/POST /api/v1/integrations/mappings` (`suppliers.py:321–412`) | Reads/writes `external_entity_mappings` with `INNER JOIN Supplier` (`L328`) and `supplier_id NOT NULL`. | **Zero breaking change.** Keeping `external_entity_mappings` strictly supplier-specific + adding `external_master_mappings` preserves `supplier_id NOT NULL` and `uq_ext_mapping_org_sys_vendor` completely. | Zero endpoint or schema regressions. |
| `GET/POST /api/v1/contracts`, `GET /api/v1/contracts/{id}`, `POST .../verify` (`contracts.py`) | Reads `contracts`, `contract_versions`, `obligations`, `documents`. | **Zero breaking change.** | Preserves `price_schedule`, `sla_terms`, and obligation verification gate. |
| `GET/POST /api/v1/documents`, `GET /api/v1/documents/{id}/versions` (`documents.py`) | `INNER JOIN Supplier` on `documents.supplier_id`. | **Zero breaking change.** `documents.supplier_id` stays `NOT NULL`; all new provenance and canonical FK columns are nullable with safe defaults. | Existing `RegisterDocumentMetadataRequest` unchanged. |
| `GET/POST /api/v1/assurance/cases`, `POST .../transition`, `POST/PATCH .../evidence` (`cases.py`) | Depends on `evidence_items.case_id NOT NULL`, `evidence_items.transaction_id`, and Case FSM guards (`fsm.py`). | **Zero breaking change.** Legacy `transactions` table and FK remain intact; all new native target FKs on `evidence_items` are nullable. | Existing `AddEvidenceRequest` and all 10 FSM states unchanged. |
| `GET/PUT /api/v1/settings` (`governance.py`) & `SettingsPage.tsx` | Both enforce `USD \| EUR` reporting currency. | **Zero breaking change** because D5 keeps `governance.py` and `money.py` unchanged in Task 2B. | No UI-to-API currency drift. |
| `backend/app/seed.py` & `backend/tests/test_milestone_1.py` | Asserts exact Milestone 1 seeded suppliers (`SUP-1001`, `SUP-1002`, `SUP-AERO-01`), contract `MSA-2026-0041`, case `SAC-2026-101`, `txn_inv`, `ev_1`, and all 6 security/FSM tests. | **Zero breaking change** if Task 2B seed additions strictly append new `source_systems` + canonical records without altering existing Milestone 1 IDs/counts. | Existing `test_milestone_1.py` passes unmodified. |
| **Task 1 Frontend Hardening** (`moneyMath.ts`, `evidenceCorrelationEngine.ts`, 4 simulator stores, 20 Vitest tests) | Independent browser mock/simulator workflow. | **Zero breaking change.** Schema directly aligns with Task 1's line-level pricing, over-delivery, QMS re-inspection, duplicate invoice, and currency-mismatch logic. | Preserved 100% intact. |
| `src/services/enterpriseService.ts:111` vs `auth.py:206` *(Pre-existing Milestone 1 note)* | Frontend `getGovernanceDirectory()` expects `{ organizations, delegations, approvalHistory }` while `GET /admin/organizations` returns `[org]`. | Unrelated to `0002` DDL; tracked separately so `GET /admin/organizations` is not accidentally broken. | Documented for Task 2C/2D alignment. |

---

## J. Proposed Alembic Migration & Test Safety Plan

### 1. Target Revision Metadata *(Design Outline Only — File NOT Created)*
- **Filename:** `backend/alembic/versions/0002_canonical_enterprise_transactions.py`
- **Revision ID:** `0002_canonical_enterprise_transactions`
- **Down Revision:** `"0001_milestone_1_foundation"`

### 2. Zero-Circularity DDL Ordering (`upgrade()`)

| Step | Operation | Objects | Why This Exact Order |
|---|---|---|---|
| **1** | Create Integration & Ingestion tables | `source_systems` → `external_master_mappings` → `ingestion_batches` → `source_sync_checkpoints` → `ingestion_events` → `quarantined_records` | Every canonical table references `source_systems` and optionally `ingestion_events`; `external_master_mappings` references existing Milestone 1 `contracts`, `plants`, `legal_entities`. |
| **2** | Apply Phase-1 additive columns on `external_entity_mappings` & `documents` | `external_entity_mappings` (`source_system_id`, provenance); `documents` (`source_system_id`, `external_record_id`, `external_version`, `mime_type`, S3 metadata, sync timestamps, partial unique `uq_documents_org_src_ext`) | Adds source-system linkage before downstream tables reference `documents(organization_id, id)`. |
| **3** | Create Procurement tables | `purchase_orders` → `purchase_order_lines` → `goods_receipts` → `goods_receipt_lines` | Parent → child FK order (`goods_receipts` can reference `documents`). |
| **4** | Create Quality tables | `quality_inspections` → `non_conformance_reports` | References `purchase_orders`, `goods_receipts`, `goods_receipt_lines`, `documents`, `assurance_cases`. |
| **5** | Create Finance tables | `supplier_invoices` → `supplier_invoice_lines` → `payment_references` | References `purchase_orders`, `purchase_order_lines`, `goods_receipt_lines`, `documents`, self `related_invoice_id`. |
| **6** | Create Communications tables | `supplier_email_messages` → `email_attachments` | References `suppliers`, `contracts`, `purchase_orders`, `assurance_cases`, `documents`. |
| **7** | Create Correlation table | `correlation_links` | References `purchase_orders`, `contracts`, `assurance_cases`, `users`. |
| **8** | Apply Phase-2 native canonical FKs on `documents` & `evidence_items` | `documents`: add `purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `invoice_id`, `email_message_id` + composite FKs.<br>`evidence_items`: add `source_system_id`, `evidence_role`, `external_record_id`, `source_snapshot`, 9 nullable canonical target FKs + composite FKs + `ck_evidence_single_canonical_target`. | Placed AFTER Steps 3–6 so every target table already exists — **zero circular DDL dependencies!** |
| **9** | Create secondary `organization_id`-leading indexes | All `ix_*` and partial indexes on new and extended tables | Maximizes B-tree locality under RLS tenant filtering. |
| **10** | PostgreSQL Hardening (`dialect.name == "postgresql"`) | 1) Create `prevent_ingestion_event_mutation()` + `trg_ingestion_events_immutable` (`BEFORE UPDATE OR DELETE ON ingestion_events`).<br>2) Loop over all **18** `NEW_TENANT_SCOPED_TABLES`: `ENABLE` + `FORCE ROW LEVEL SECURITY` + `CREATE POLICY tenant_isolation_<table>`. | Ensures zero unprotected window and exact parity with `0001_milestone_1_foundation.py`. |

### 3. Clean Reverse-Order `downgrade()`
1. Drop all 18 `tenant_isolation_<table>` RLS policies and `trg_ingestion_events_immutable` + `prevent_ingestion_event_mutation()` (PostgreSQL only).
2. Drop Step 8 native canonical FKs, CHECK constraints, indexes, and columns from `evidence_items` and `documents` **first** (cleanly breaking mutual references with `purchase_orders`/`goods_receipts`/`quality_inspections`/`supplier_invoices`/`supplier_email_messages`).
3. Drop the 18 new tables in strict reverse dependency order: `correlation_links` → `email_attachments` → `supplier_email_messages` → `payment_references` → `supplier_invoice_lines` → `supplier_invoices` → `non_conformance_reports` → `quality_inspections` → `goods_receipt_lines` → `goods_receipts` → `purchase_order_lines` → `purchase_orders` → Step 2 extensions on `documents` & `external_entity_mappings` → `quarantined_records` → `ingestion_events` → `source_sync_checkpoints` → `ingestion_batches` → `external_master_mappings` → `source_systems`.

### 4. Safe Test Database Cleanup & Required Verification Suite *(Point 7)*
Inspecting `backend/tests/conftest.py` (`L51–61`) revealed a hardcoded 22-table `TRUNCATE TABLE ... CASCADE` list. To guarantee safe, drift-free test isolation across all 40 tables in Task 2B:
1. **Metadata-Driven Safe Test Cleanup (`conftest.py`):**
   - Keep session-scoped Alembic `upgrade head` once on the isolated `supplier_contract_control_test` database (never targeting the dev/production `supplier_contract_control` database).
   - Replace the fragile hardcoded 22-table string with an explicit `pg_tables` query scoped to `schemaname = 'public' AND tablename <> 'alembic_version'` executed inside a single transaction under `set_config('app.rls_bypass', 'on', true)` — AND include a unit test asserting `set(db_public_tables) == set(Base.metadata.tables.keys())` so ORM metadata and Alembic migrations can never drift!
   - Preserve `seed_database(session)` stability: keep all existing Milestone 1 seeded organizations (`ORG_A_ID`, `ORG_B_ID`), users, suppliers (`SUP-1001`, `SUP-1002`, `SUP-AERO-01`), contracts (`MSA-2026-0041`), `txn_inv`, `ev_1`, and `case_1` untouched so `test_milestone_1.py` passes with zero modifications.
2. **Mandatory Cross-Tenant RLS, Composite FK, Accounting & Trigger Verification Test Cases (Task 2B):**
   - **TC-RLS-01 (Cross-Tenant Read Isolation — All 18 New Tables):** Seed Org A and Org B rows across all 18 new tables; under `set_rls_org_context(db, ORG_B_ID)`, execute direct SQL `SELECT COUNT(*)` on every single new table and assert **zero Org A rows are visible**.
   - **TC-RLS-02 (Cross-Tenant Write Blocking — `WITH CHECK`):** Under `set_rls_org_context(db, ORG_B_ID)`, attempt direct SQL `INSERT` with `organization_id = ORG_A_ID` into representative new tables (`source_systems`, `purchase_orders`, `supplier_invoices`, `ingestion_events`, `correlation_links`) and assert PostgreSQL raises `InsufficientPrivilege` / RLS violation.
   - **TC-FK-03 (Composite FK Cross-Tenant Blocking Under `rls_bypass`):** With `set_rls_bypass(db, True)`, attempt cross-tenant inserts (Org B `external_master_mappings` → Org A `contracts`; Org B `goods_receipts` → Org A `purchase_orders`; Org B `supplier_invoice_lines` → Org A `purchase_order_lines`; Org B `documents` → Org A `purchase_orders`; Org B `evidence_items` → Org A `quality_inspections`) and assert PostgreSQL raises `IntegrityError`.
   - **TC-ARC-04 (Exclusive Arc & Single-Target Constraints):** Verify `external_master_mappings` rejects rows with 0 or 2 target FKs populated (`ck_ext_master_map_target_arc`), and `evidence_items` rejects rows with 2 canonical target FKs populated (`ck_evidence_single_canonical_target`) while allowing `document_id` + 1 canonical target FK together.
   - **TC-INV-05 (Invoice / Credit Note / Debit Note Accounting & Self-FK):** Verify `CREDIT_NOTE` rejects positive `signed_total_amount`, `INVOICE` rejects non-null `related_invoice_id`, `signed_total_amount <> signed_subtotal_amount + signed_tax_amount + rounding_adjustment_amount` is rejected, and `source_total_amount = +15000.0000` paired with `signed_total_amount = -15000.0000` succeeds for `CREDIT_NOTE`.
   - **TC-EVT-06 (`ingestion_events` Immutability Trigger & Conflict Handling):** Verify direct SQL `UPDATE` on `raw_payload`, `payload_sha256`, or `external_event_id` and any `DELETE` raise PostgreSQL trigger error (`ERRCODE 55000`), while `UPDATE` on `processing_status` and `retry_count` succeeds.
   - **TC-MIG-07 (Reversible Migration Round-Trip):** Execute `alembic upgrade head` → `alembic downgrade 0001_milestone_1_foundation` → `alembic upgrade head` on `supplier_contract_control_test` and confirm zero orphaned tables, policies, triggers, or indexes, followed by full `test_milestone_1.py` regression pass.

---

## K. Risks, Decisions and Open Questions

### 1. Residual Technical & Migration Risks
| Risk ID | Category | Risk Description | Mitigation |
|---|---|---|---|
| **R1** | Data Integrity | Out-of-order WMS GRN arriving before its parent ERP PO. | Keep `goods_receipts.purchase_order_id NOT NULL` and route early GRNs to `quarantined_records` (`MISSING_PARENT_PO`) for automatic replay once the PO arrives; keep `supplier_invoices.purchase_order_id NULL` for non-PO/service invoices. |
| **R2** | Data Integrity | Legacy lump-sum ERP/OCR invoices without line items. | Allow `0` `supplier_invoice_lines` rows; Task 2C reconciliation falls back to header comparison when no lines exist (matching Task 1 `hasExplicitLinePricing`). |
| **R3** | Multi-Tenancy | `correlation_links` remains the **only** table with polymorphic `from_entity_type/id` and `to_entity_type/id` pointers. | Governed by the mandatory 6-point application-layer validation protocol (Section D.18) + allowlist CHECK constraint + periodic orphan audit check. |
| **R4** | Financial Integrity | Cross-UOM ERP exports (e.g., PO in `MT`, invoice in `KG`). | Store `source_uom`, normalized `uom`, and `uom_conversion_factor NUMERIC(18, 6)`; quarantine/flag `UOM_MISMATCH` whenever conversion is absent. |
| **R5** | Compatibility | Future expansion of reporting/settlement currencies (`GBP`, `MXN`, `INR`) across backend + frontend. | Isolated from Migration `0002` (DB allows any 3-letter ISO-4217 code); existing `governance.py` (`USD\|EUR`) and `money.py` (`USD\|EUR\|GBP`) remain untouched until a coordinated full-stack FX task. |

### 2. Remaining Decisions Requiring Sign-Off Before Task 2B
1. **D1 (Unified `supplier_invoices` for Invoices, Credit Notes & Debit Notes):** Confirm unified table with verbatim `source_*` + normalized `signed_*` columns, `rounding_adjustment_amount`, and `related_invoice_id` self-FK.
2. **D2 (`goods_receipts.purchase_order_id NOT NULL` + Quarantine Replay):** Confirm strict `NOT NULL` on `goods_receipts.purchase_order_id` (with `MISSING_PARENT_PO` quarantine replay) while keeping `supplier_invoices.purchase_order_id` nullable for non-PO invoices.
3. **D3 (`ingestion_events` PostgreSQL Immutability Trigger in `0002`):** Confirm including `trg_ingestion_events_immutable` (`BEFORE UPDATE OR DELETE`) directly in Migration `0002` (recommended).
4. **D4 (Defer Services Assurance Tables to Task 2D):** Confirm deferring `service_work_orders`, `service_timesheets`, and `service_acceptances` to Task 2D so Migration `0002` stays cleanly focused on the Goods/ERP/QMS/Email/DMS canonical core.

*(Note: Earlier Decision D5 is now **resolved** by Point 6 — `0002` enforces ISO-4217 3-letter format on canonical tables and makes **zero** changes to `governance.py` or `money.py`.)*

---

## L. Implementation Readiness

### Ready for Task 2B?
**YES — Ready upon sign-off of Decisions D1–D4.** All 7 Task 2A.1 architectural corrections are resolved cleanly with zero circular DDL dependencies, zero polymorphic drift on `documents` / `evidence_items` / `external_master_mappings`, strict accounting sign & UOM discipline, forensic `ingestion_events` immutability, and explicit PostgreSQL RLS/FK/migration round-trip verification cases.

### Recommended Implementation Sequence (Post-Approval)
1. **Task 2B (Canonical Models, Migration `0002`, Seed & Security Verification Suite):**
   - Implement SQLAlchemy 2 models (`backend/app/models/canonical.py` registered in `alembic/env.py`) and `backend/alembic/versions/0002_canonical_enterprise_transactions.py`.
   - Upgrade `backend/tests/conftest.py` to metadata-verified dynamic cleanup and add `backend/tests/test_canonical_schema_2b.py` executing TC-RLS-01 through TC-MIG-07 alongside full `test_milestone_1.py` regression.
2. **Task 2C (Canonical Ingestion APIs + Deterministic Python Reconciliation Engine):**
   - Implement idempotent ingestion & quarantine-resolution endpoints (`idempotency_keys` + `ingestion_events` payload-conflict handling) and port the deterministic quality-aware reconciliation engine into Python `Decimal` services writing to `assurance_runs` / `assurance_checks`.
3. **Task 2D (Services Assurance Canonical Tables, FX Policy Alignment & Live Frontend Wiring):**
   - Add Services Assurance canonical tables, coordinate any multi-currency reporting/settlement expansion across frontend + backend, and connect SCC Evidence Correlation & Assurance pages to live FastAPI endpoints.
