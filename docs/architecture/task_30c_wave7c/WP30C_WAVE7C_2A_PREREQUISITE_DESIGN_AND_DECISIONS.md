# SCC V4 — `GATE-30C-WAVE7C-2A` Canonical Model Expansion & Cutover Prerequisite Design

**Mode:** STRICTLY DESIGN AND DOCUMENTATION ONLY  
**Migrations Proposed:** ZERO  
**Database DDL Required:** ZERO  
**Database / Source / Test Changes Made:** ZERO  
**Git Commit / Push Performed:** NONE  
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)  
**Verified Baseline Commit:** `8152c0d7e251091c57a2e9b04eb001f431e85edf`  
**Verified Live Dev DB Revision:** `0009_wp30c_c4_envelope_deepen` (PostgreSQL `18.7`, inspected strictly with `default_transaction_read_only = on`)  
**Risk Governance Status:** `R-01` = **OPEN**, `R-03` = **OPEN**

---

## 1. Executive Recommendation

> **VERDICT: `READY FOR IMPLEMENTATION APPROVAL`** (as ONE single consolidated Sub-Wave 7C-2 implementation package, with **ZERO new migrations**, **ZERO DDL**, and **ZERO weakened security guarantees**).

Live read-only inspection of `supplier_contract_control` at `0009_wp30c_c4_envelope_deepen` proved that **all 25 required canonical tables already exist physically in PostgreSQL**, **all 25 enforce forced Row-Level Security (`relrowsecurity = true`, `relforcerowsecurity = true`)**, **all 25 have active `scc_app` grants**, and **four canonical ledger tables already have PostgreSQL-enforced append-only triggers and `INSERT`/`SELECT`-only grants for `scc_app`**:
- `obligation.obligation_versions` (`trg_obligation_versions_append_only`)
- `obligation.obligation_resolutions` (`trg_obligation_resolutions_append_only`)
- `assurance.case_events` (`trg_case_events_append_only`)
- `evidence.evidence_provenance_events` (`trg_evidence_provenance_events_append_only`, which **already carries a typed `correlation_link_id` UUID column**!)

Consequently, **all four blockers (`B-01` through `B-04`) are resolved cleanly without creating Migration `0010` or any other database migration**:
- **`B-01` (Correlation Links):** Resolved by making `public.correlation_links` strictly read-only and persisting case-to-correlation linkage additively into existing append-only `evidence.evidence_provenance_events` (using its existing `correlation_link_id` column) + `assurance.case_events`.
- **`B-02` (Contract Version Immutability):** Resolved by **retaining** the existing `scc_lifecycle_owner`-owned `SECURITY DEFINER` lifecycle procedures on `public.contract_versions` during coexistence (because live catalog inspection proved `contract.contract_versions` lacks triggers and grants direct `UPDATE` to `scc_app`). Zero unprotected `UPDATE`/`DELETE` operations are introduced.
- **`B-03` (Canonical ORM Model Coverage):** Resolved by adding **exactly 17 new ORM classes** to `backend/app/models/v4_canonical_schemas.py` (expanding `CanonicalV4Base` from `21` to `38` classes, plus reusing `11` existing classes) — 100% mapped to verified existing PostgreSQL tables.
- **`B-04` (Specialized Review & Ledger Tables):** Resolved by mapping all 5 specialized SCC structures into existing canonical tables (`obligation.obligations` + `obligation.obligation_source_links`, append-only `evidence.evidence_provenance_events`, `evidence.evidence_assessments`, append-only `obligation.obligation_versions`, and existing `configuration.configuration_sets`).

---

## 2. Verified GitHub Baseline

Verified directly via read-only Git inspection and read-only PostgreSQL catalog queries (`default_transaction_read_only = on`):

| Check | Expected | Actual Verified | Status |
|---|---|---|---|
| Repository | `Aneesha0503/supplier-contract-control` | `Aneesha0503/supplier-contract-control` | **MATCH** |
| Branch | `main` | `main` | **MATCH** |
| Local `HEAD` | `8152c0d7e251091c57a2e9b04eb001f431e85edf` | `8152c0d7e251091c57a2e9b04eb001f431e85edf` | **MATCH** |
| `origin/main` `HEAD` | `8152c0d7e251091c57a2e9b04eb001f431e85edf` | `8152c0d7e251091c57a2e9b04eb001f431e85edf` | **MATCH** |
| Tracked Working Tree | Clean | Clean (only untracked `0`, `backend/alembic/schema/`, `backend/backups/` preserved) | **CLEAN** |
| Prior Design Reviewed | `docs/architecture/task_30c_wave7c/WP30C_WAVE7C_2_CANONICAL_CUTOVER_DESIGN.md` | Present & verified | **MATCH** |
| Live Dev DB Revision | `0009_wp30c_c4_envelope_deepen` | `0009_wp30c_c4_envelope_deepen` (PostgreSQL `18.7`) | **MATCH** |

---

## 3. Four Blocker Resolutions (Zero Migrations, Zero DDL)

### 3.1 `B-01` — `public.correlation_links` Read-Only Enforcement & Additive Canonical Linkage
- **Root Cause:** `backend/app/modules/cases/escalation.py` (L36, L305, L375–398) currently mutates `public.correlation_links.assurance_case_id = ac.id` inside an atomic savepoint.
- **Live Verified Canonical Targets (Zero DDL):**
  - `evidence.evidence_provenance_events` (`18` columns, `rls=True/True`, trigger `trg_evidence_provenance_events_append_only`, `scc_app` grants `['INSERT', 'SELECT']`): already contains typed `correlation_link_id: uuid`, `evidence_item_id: uuid`, `version_number: int4`, `content_sha256: varchar`, `verdict: varchar`, `confidence_score: numeric`, `assessed_by_actor_id: uuid`, `assessed_at: timestamptz`, `record_code: text`, `status: text`, and `payload_json: jsonb`.
  - `assurance.case_events` (`10` columns, `rls=True/True`, trigger `trg_case_events_append_only`, `scc_app` grants `['INSERT', 'SELECT']`): records append-only case escalation & correlation linkage events.
- **Approved Cutover Design:**
  1. Treat `public.correlation_links` as **strictly READ-ONLY** (`SELECT` only to discover existing correlation links for `anchor_po_id` / `anchor_contract_id`). Never `UPDATE`, `DELETE`, or `ALTER`.
  2. Inside the escalation savepoint, for each matched `correlation_link.id`:
     - Check idempotency via `SELECT 1 FROM evidence.evidence_provenance_events WHERE tenant_id = :tid AND record_code = :key` (where `record_code = f"case-corr:{ac.id}:{link.id}"`).
     - If absent, `INSERT` into `evidence.evidence_provenance_events` with `correlation_link_id = link.id`, `evidence_item_id = ev.id`, `version_number = 1`, `content_sha256 = ev.provenance_hash`, `verdict = 'LINKED_TO_CASE'`, `confidence_score = Decimal("1.0000")`, `assessed_at = now()`, `status = 'ACTIVE'`, and `payload_json = {"assurance_case_id": str(ac.id), "anchor_po_id": ..., "anchor_contract_id": ..., "source": "escalation"}`.
     - Append one `assurance.case_events` row summarizing the linked correlation IDs.
  3. Update the existing-case count query (`escalation.py` L274–276) to count `evidence.evidence_provenance_events` rows for `ac.id` (instead of filtering `public.correlation_links.assurance_case_id`).
- **Guarantees Preserved:** Zero mutation of `public.correlation_links`, DB-enforced append-only provenance, full tenant RLS, idempotent retries, and atomic savepoint rollback.

### 3.2 `B-02` — Contract Version Immutability Without DDL
- **Live Catalog Evidence (PostgreSQL `18.7`):**
  - `public.contract_versions`: `40` columns, `rls=True/True`, `3` triggers (`prevent_contract_version_mutation`, `validate_contract_version_insert`, etc.), `scc_app` grants `['INSERT', 'SELECT']` **only** (no `UPDATE`, no `DELETE`). All 4 lifecycle transitions (`attach-document`, `supersede`, `activate`, `terminate`) are enforced exclusively through `scc_lifecycle_owner`-owned `SECURITY DEFINER` procedures.
  - `contract.contract_versions`: `9` columns, `rls=True/True`, `0` triggers, `scc_app` grants `['INSERT', 'SELECT', 'UPDATE']`, zero `SECURITY DEFINER` procedures.
- **Approved Zero-Migration Strategy:**
  - **DO NOT** introduce direct `UPDATE` or `DELETE` statements against `contract.contract_versions`.
  - **RETAIN** the existing `public.contract_versions` + `scc_lifecycle_owner` `SECURITY DEFINER` lifecycle procedures in `versioning_service.py` (L262–330) and the `supersede` call in `knowledge/postgres_repository.py` (L393) during coexistence.
  - Canonical read surfaces (`GET /contracts`, `GET /contracts/{id}`) read `contract.contracts` and `contract.contract_versions` (joining/falling back to `public.contract_versions` only where legacy lifecycle status/document metadata is required for DTO parity).
  - Security guarantee is **100% preserved** with **zero migrations and zero DDL**.

### 3.3 `B-03` — Canonical ORM Model Coverage
- All 17 missing canonical ORM classes map to **already-existing PostgreSQL tables** verified in `information_schema.columns` (`0009_wp30c_c4_envelope_deepen`).
- Adding SQLAlchemy classes to `CanonicalV4Base` in `backend/app/models/v4_canonical_schemas.py` creates **zero database tables** and requires **zero DDL**.
- Full authoritative 17-class inventory (resolving the prior 16-vs-17 discrepancy) is defined in Section 5.

### 3.4 `B-04` — Specialized Review & Ledger Tables Mapped Without DDL
Every one of the 5 specialized SCC structures maps cleanly to an existing canonical table with full provenance, append-only guarantees (where required), and forced tenant RLS:

| Legacy `public.*` Structure | Verified Existing Canonical Target | DB-Enforced Protections | Canonical Representation Contract |
|---|---|---|---|
| `document_obligation_candidates` | `obligation.obligations` + `obligation.obligation_source_links` | `rls=True/True`; `scc_app`: `INSERT/SELECT/UPDATE` | Candidate stored in `obligation.obligations` with `status = 'CANDIDATE'` (transitions to `'ACTIVE'` on promotion or `'REJECTED'` on rejection) + source/clause/trigger/due-date metadata in `obligation.obligation_source_links` and `payload_json`. |
| `document_fact_corrections` | `evidence.evidence_provenance_events` | `rls=True/True`; **APPEND-ONLY trigger** `trg_evidence_provenance_events_append_only`; `scc_app`: `INSERT/SELECT` only | Each human correction appends an immutable event with `verdict = 'FACT_CORRECTED'`, `assessed_by_actor_id`, `assessed_at`, `content_sha256`, `version_number` (monotonic per fact), and `payload_json` containing `fact_id`, `field_name`, `previous_value`, `corrected_value`, `rationale`. |
| `document_review_decisions` | `evidence.evidence_assessments` | `rls=True/True`; `scc_app`: `INSERT/SELECT/UPDATE` | Review approval/rejection persisted with `verdict` (`APPROVED`/`REJECTED`/`NEEDS_REVISION`), `confidence_score`, `assessed_by_actor_id`, `assessed_at`, `content_sha256`, and `payload_json` (`extraction_run_id`, `candidate_id`, `decision_notes`). |
| `obligation_state_transitions` | `obligation.obligation_versions` | `rls=True/True`; **APPEND-ONLY trigger** `trg_obligation_versions_append_only`; `scc_app`: `INSERT/SELECT` only | Replaces raw SQL `INSERT INTO public.obligation_state_transitions` (`postgres_review_repository.py` L585) and `ObligationStateTransitionORM` (`knowledge/postgres_repository.py` L41). Each state change appends an immutable row with `status = to_state`, `record_code = f"obl-tr:{obl_id}:{seq}"`, and `payload_json = {"obligation_id": ..., "from_state": ..., "to_state": ..., "actor_id": ..., "reason": ...}`. |
| `organization_settings` | `configuration.configuration_sets` (already mapped as `CanonicalConfigurationSet`) | `rls=True/True`; `scc_app`: `INSERT/SELECT/UPDATE` | Stored with `config_key = 'org_settings'`, `is_active = True`, `version_number` incremented on `PUT /settings`, and settings body in `rule_definition_json` + `payload_json`. |

---

## 4. Three Product Owner Decision Recommendations

| Decision ID | Topic | Recommended Decision | Rationale |
|---|---|---|---|
| **`DEC-7C2-01`** | Source-System Read-Only Boundary (`POST/PATCH /suppliers`, `POST /contracts`) | **Gate manual master-data writes behind an explicit compatibility/admin guard (`403` for standard business users; UI removes manual ERP creation); allow read-only discovery from `supplier.suppliers` & `contract.contracts`** | Aligns SCC strictly with its read-only enterprise assurance model while preventing broken legacy admin/seed scripts during coexistence. |
| **`DEC-7C2-02`** | Specialized Doc-Intel & Obligation Ledger Mapping | **Approve Zero-DDL Canonical Mapping (Section 3.4)** | Uses 100% existing canonical tables including DB-enforced append-only `obligation.obligation_versions` and `evidence.evidence_provenance_events`; requires zero migrations. |
| **`DEC-7C2-03`** | Contract Version Lifecycle Immutability | **Retain existing `public.contract_versions` + `scc_lifecycle_owner` `SECURITY DEFINER` procedures for lifecycle mutations during coexistence** | Eliminates Migration `0010` completely while preserving 100% of PostgreSQL-enforced immutability and `scc_lifecycle_owner` security boundaries. |

---

## 5. Final Authoritative Canonical ORM Model Inventory

### 5.1 Resolution of the 16 vs 17 Inconsistency
The prior Wave 7C-2 design cited "16–17" models because `evidence.evidence_provenance_events` was referenced in prose while `evidence.evidence_links` appeared in the table. Live catalog inspection proved that **`evidence.evidence_provenance_events`** (not `evidence.evidence_links`) carries the typed `correlation_link_id` column AND has a PostgreSQL-enforced append-only trigger (`trg_evidence_provenance_events_append_only`). Therefore, `evidence.evidence_links` is excluded from the minimum set, establishing **exactly 17 new ORM classes** (expanding `CanonicalV4Base` from **21 → 38 classes**).

### 5.2 Exact 17 New ORM Classes to Add (`backend/app/models/v4_canonical_schemas.py`)

Every single table below was verified live on `supplier_contract_control` (`0009_wp30c_c4_envelope_deepen`) with `exists = True`, `rls_enabled = True`, `rls_forced = True`.

| # | New ORM Class | Existing Schema.Table | Verified Cols | `scc_app` Grants & DB Triggers | Consuming Module(s) | Required Operations |
|---|---|---|---:|---|---|---|
| 1 | `CanonicalSourceSystem` | `integration.source_systems` | 10 | `INSERT, SELECT, UPDATE` / none | `suppliers.py` | `SELECT`, `INSERT` (lookup/register source system) |
| 2 | `CanonicalSourceEntityLink` | `mapping.source_entity_links` | 12 | `INSERT, SELECT, UPDATE` / none | `suppliers.py` | `SELECT`, `INSERT`, `UPDATE` (`/integrations/mappings`) |
| 3 | `CanonicalDocumentRelation` | `document.document_relations` | 7 | `INSERT, SELECT, UPDATE` / none | `documents.py`, `versioning_service.py` | `SELECT`, `INSERT` (supersession & version lineage) |
| 4 | `CanonicalDocumentExtractionRun` | `document.document_extraction_runs` | 8 | `INSERT, SELECT, UPDATE` / none | `doc_intel/postgres_review_repository.py` | `SELECT`, `INSERT`, `UPDATE` |
| 5 | `CanonicalExtractedFact` | `document.extracted_facts` | 8 | `INSERT, SELECT, UPDATE` / none | `doc_intel/postgres_review_repository.py` | `SELECT`, `INSERT`, `UPDATE` |
| 6 | `CanonicalExtractedClause` | `document.extracted_clauses` | 8 | `INSERT, SELECT, UPDATE` / none | `knowledge/postgres_repository.py` | `SELECT`, `INSERT`, `UPDATE` |
| 7 | `CanonicalDocumentProcessingIssue` | `document.document_processing_issues` | 6 | `INSERT, SELECT, UPDATE` / none | `doc_intel/postgres_review_repository.py` | `SELECT`, `INSERT`, `UPDATE` |
| 8 | `CanonicalObligationVersion` | `obligation.obligation_versions` | 10 | `INSERT, SELECT` / **APPEND-ONLY** (`trg_obligation_versions_append_only`) | `knowledge/postgres_repository.py`, `doc_intel/postgres_review_repository.py`, `contracts.py` | `SELECT`, `INSERT` only (append-only state transition ledger) |
| 9 | `CanonicalObligationResolution` | `obligation.obligation_resolutions` | 10 | `INSERT, SELECT` / **APPEND-ONLY** (`trg_obligation_resolutions_append_only`) | `knowledge/postgres_repository.py` | `SELECT`, `INSERT` only (authority resolutions) |
| 10 | `CanonicalObligationSourceLink` | `obligation.obligation_source_links` | 18 | `INSERT, SELECT, UPDATE` / none | `doc_intel/postgres_review_repository.py`, `contracts.py` | `SELECT`, `INSERT`, `UPDATE` (candidate/clause linkage) |
| 11 | `CanonicalContractDispute` | `contract.contract_disputes` | 7 | `INSERT, SELECT, UPDATE` / none | `knowledge/postgres_repository.py` | `SELECT`, `INSERT`, `UPDATE` (contract conflicts) |
| 12 | `CanonicalCaseApproval` | `assurance.case_approvals` | 11 | `INSERT, SELECT, UPDATE` / none | `workflows.py`, `cases.py` | `SELECT`, `INSERT`, `UPDATE` (approval inbox & decisions) |
| 13 | `CanonicalCaseEvent` | `assurance.case_events` | 10 | `INSERT, SELECT` / **APPEND-ONLY** (`trg_case_events_append_only`) | `cases.py`, `cases/escalation.py` | `SELECT`, `INSERT` only (case lifecycle & escalation trail) |
| 14 | `CanonicalFinancialRecoveryAction` | `assurance.financial_recovery_actions` | 10 | `INSERT, SELECT, UPDATE` / none | `cases.py` | `SELECT`, `INSERT`, `UPDATE` (settlement / recovery claims) |
| 15 | `CanonicalCorrectiveActionPlan` | `assurance.corrective_action_plans` | 18 | `INSERT, SELECT, UPDATE` / none | `cases.py` | `SELECT`, `INSERT`, `UPDATE` (CAPA management) |
| 16 | `CanonicalEvidenceAssessment` | `evidence.evidence_assessments` | 18 | `INSERT, SELECT, UPDATE` / none | `doc_intel/postgres_review_repository.py`, `cases/escalation.py` | `SELECT`, `INSERT`, `UPDATE` (review decisions & evidence verdicts) |
| 17 | `CanonicalEvidenceProvenanceEvent` | `evidence.evidence_provenance_events` | 18 | `INSERT, SELECT` / **APPEND-ONLY** (`trg_evidence_provenance_events_append_only`) | `cases/escalation.py`, `doc_intel/postgres_review_repository.py` | `SELECT`, `INSERT` only (correlation linkage & human fact corrections) |

### 5.3 Existing `CanonicalV4Base` Models Reused (11 Classes — Zero Changes Needed)
`CanonicalSupplier` (`supplier.suppliers`), `CanonicalContract` (`contract.contracts`), `CanonicalContractVersion` (`contract.contract_versions`, read-only), `CanonicalContractAmendment` (`contract.contract_amendments`), `CanonicalDocumentAsset` (`document.document_assets`), `CanonicalObligation` (`obligation.obligations`), `CanonicalEvidenceItem` (`evidence.evidence_items`), `CanonicalAssuranceCase` (`assurance.assurance_cases`), `CanonicalEvaluationRun` (`assurance.evaluation_runs`), `CanonicalEvaluationResult` (`assurance.evaluation_results`), and `CanonicalConfigurationSet` (`configuration.configuration_sets`).

### 5.4 Supporting Python Registration Files
- `backend/app/models/v4_canonical_schemas.py` — Define and export the 17 new `CanonicalV4Base` classes.
- `backend/app/repositories/canonical_v4_repository.py` — Add typed helper methods for canonical lookups/appends (optional convenience helpers; keeps `Base.metadata` untouched).
- `backend/app/models/__init__.py` — **Do NOT** import `CanonicalV4Base` into legacy `Base.metadata`; keep `CanonicalV4Base` isolated as designed in Stage C5 so Alembic autogenerate never conflicts with legacy `public.*` tables.

---

## 6. Legacy-to-Canonical Mapping Summary

| Legacy `public.*` Table | Cutover Action | Canonical Target / Protected Disposition |
|---|---|---|
| `public.suppliers` | Cut over | `supplier.suppliers` (`CanonicalSupplier`) |
| `public.contracts` | Cut over | `contract.contracts` (`CanonicalContract`) |
| `public.contract_amendments` | Cut over | `contract.contract_amendments` (`CanonicalContractAmendment`) |
| `public.documents` | Cut over | `document.document_assets` + `document.document_relations` |
| `public.obligations` | Cut over | `obligation.obligations` (`CanonicalObligation`) |
| `public.evidence_items` | Cut over | `evidence.evidence_items` (`CanonicalEvidenceItem`) |
| `public.assurance_cases` | Cut over | `assurance.assurance_cases` (`CanonicalAssuranceCase`) |
| `public.assurance_runs` / `assurance_checks` | Cut over | `assurance.evaluation_runs` / `assurance.evaluation_results` |
| `public.source_systems` | Cut over | `integration.source_systems` (`CanonicalSourceSystem`) |
| `public.external_entity_mappings` | Cut over | `mapping.source_entity_links` (`CanonicalSourceEntityLink`) |
| `public.document_extraction_runs` | Cut over | `document.document_extraction_runs` (`CanonicalDocumentExtractionRun`) |
| `public.document_extracted_facts` | Cut over | `document.extracted_facts` (`CanonicalExtractedFact`) |
| `public.contract_clauses` | Cut over | `document.extracted_clauses` (`CanonicalExtractedClause`) |
| `public.contract_conflicts` | Cut over | `contract.contract_disputes` (`CanonicalContractDispute`) |
| `public.contract_authority_resolutions` | Cut over | `obligation.obligation_resolutions` (`CanonicalObligationResolution`, append-only) |
| `public.approval_workflows` | Cut over | `assurance.case_approvals` (`CanonicalCaseApproval`) |
| `public.recovery_claims` | Cut over | `assurance.financial_recovery_actions` (`CanonicalFinancialRecoveryAction`) |
| `public.document_obligation_candidates` | Cut over (B-04) | `obligation.obligations` (`status='CANDIDATE'`) + `obligation.obligation_source_links` |
| `public.document_fact_corrections` | Cut over (B-04) | `evidence.evidence_provenance_events` (append-only) |
| `public.document_review_decisions` | Cut over (B-04) | `evidence.evidence_assessments` |
| `public.obligation_state_transitions` | Cut over (B-04) | `obligation.obligation_versions` (append-only) |
| `public.organization_settings` | Cut over (B-04) | `configuration.configuration_sets` (`config_key='org_settings'`) |
| `public.contract_versions` | **RETAIN FOR MUTATIONS (B-02)** | Lifecycle mutations stay on `public.contract_versions` via `scc_lifecycle_owner` `SECURITY DEFINER` procs; reads use `contract.contract_versions` (+ coexistence enrichment). |
| `public.correlation_links` | **PROTECTED — READ-ONLY (B-01)** | Never mutate; read-only lookup + additive linkage in `evidence.evidence_provenance_events` + `assurance.case_events`. |
| `public.audit_logs` | **PROTECTED — RETAIN AS-IS** | Append-only audit trail preserved unchanged. |

---

## 7. Source-System Ownership & Read-Only Policy

SCC consumes existing enterprise master data read-only from `MockEnv_SCC` and connected systems:
- **Automatic Supplier & Contract Discovery:** `GET /suppliers`, `GET /suppliers/{id}`, `GET /contracts`, and `GET /contracts/{id}` read natively from `supplier.suppliers` and `contract.contracts` populated from MockEnv/canonical enterprise feeds.
- **`POST /suppliers`, `PATCH /suppliers/{id}`, `POST /contracts`:** Must NOT be exposed as ERP master-data entry workflows for normal users. Enforce `DEC-7C2-01` by restricting these write endpoints to `PLATFORM_ADMIN` / explicit compatibility-mode permission (`source_master:admin_override`) and returning `403 Forbidden` with a clear read-only source-system error code for standard business roles.
- **Source-System Mapping (`GET/POST/PATCH /integrations/mappings`):** SCC-owned (`mapping.source_entity_links` + `integration.source_systems`); remains fully operational for linking external MockEnv/ERP identifiers to canonical supplier/contract entities.
- **Duplicate & Conflicting Records:** Detected via deterministic `(tenant_id, source_system_key, source_record_key)` lookup in `mapping.source_entity_links` and surfaced in `contract.contract_disputes` / `document.document_processing_issues` rather than silently overwriting source-master records.
- **SCC-Owned Operations Retained Fully:** Obligation verification (`POST /contracts/{id}/obligations/{oid}/verify`), document review & fact corrections, assurance case lifecycle (`cases.py`), escalation (`escalation.py`), approval inbox (`workflows.py`), and governance settings (`governance.py`).

---

## 8. Contract Immutability Compatibility Strategy

To guarantee **zero security regression** with **zero migrations**:
1. **Temporary Coexistence Boundary (Explicitly Permitted):**
   - `backend/app/modules/contracts/versioning_service.py`: Retains all 4 `scc_lifecycle_owner` `SECURITY DEFINER` calls (`public.scc_attach_contract_version_document`, `public.scc_supersede_contract_version`, `public.scc_activate_scheduled_contract_version`, `public.scc_terminate_contract_version`) against `public.contract_versions`.
   - `backend/app/modules/contracts/knowledge/postgres_repository.py` (L393): Retains `SELECT public.scc_supersede_contract_version(...)` for contract-version supersession, while cutting over clauses (`document.extracted_clauses`), obligations (`obligation.obligations`), state transitions (`obligation.obligation_versions`), authority resolutions (`obligation.obligation_resolutions`), and conflicts (`contract.contract_disputes`) to canonical V4 tables.
2. **Prohibited Action:** No code in Sub-Wave 7C-2 may issue direct `UPDATE` or `DELETE` statements against `contract.contract_versions`.
3. **Future Retirement Trigger:** `public.contract_versions` lifecycle procedures will only be retired if a future, separately approved database-hardening programme installs equivalent `scc_lifecycle_owner` procedures and immutability triggers on `contract.contract_versions`.

---

## 9. API & Frontend Compatibility

All 28 existing HTTP endpoints across the 6 routers preserve their exact URL paths, HTTP status codes, and camelCase Pydantic `ApiModel` DTO shapes consumed by `src/services/supplierService.ts`, `src/services/contractService.ts`, `src/services/governanceService.ts`, `src/services/assuranceService.ts`, and `src/components/DemoDocumentUploadDialog.tsx`:
- `supplier.suppliers.supplier_number` → `supplierCode`; `lifecycle_status` → `status`.
- `contract.contracts.primary_supplier_id` → `supplierId`; `contract_number` → `contractNumber`.
- `document.document_assets.authority_status` + `document.document_relations` → `status` (`Current Authoritative` / `Superseded`) and `supersededById`.
- `assurance.assurance_cases` (`payload_json` + typed columns) + `assurance.financial_recovery_actions` + `assurance.corrective_action_plans` → exact `AssuranceCase`, `recoveryClaim`, and `capa` DTOs.
- `configuration.configuration_sets` (`config_key='org_settings'`) → exact `PlatformSettings` DTO.

---

## 10. Unified Single-Package Implementation File Scope

All Sub-Wave 7C-2 work is consolidated into **ONE single implementation authorization package** (12 Python files total — **zero migrations, zero frontend changes**):

| # | File Path | Change Summary |
|---|---|---|
| 1 | `backend/app/models/v4_canonical_schemas.py` | Add the 17 verified `CanonicalV4Base` ORM classes (Section 5.2). |
| 2 | `backend/app/repositories/canonical_v4_repository.py` | Add optional shared canonical query/append helpers for the new models. |
| 3 | `backend/app/api/v1/suppliers.py` | Cut over reads to `supplier.suppliers`, mappings to `mapping.source_entity_links` + `integration.source_systems`, and apply `DEC-7C2-01` read-only guard on `POST/PATCH /suppliers`. |
| 4 | `backend/app/api/v1/contracts.py` | Cut over reads to `contract.contracts` / `obligation.obligations`, obligation verification to `obligation.obligations` + `obligation.obligation_versions`, and apply `DEC-7C2-01` guard on `POST /contracts`. |
| 5 | `backend/app/api/v1/documents.py` | Cut over metadata registration & version listing to `document.document_assets` + `document.document_relations`. |
| 6 | `backend/app/api/v1/cases.py` | Cut over to `assurance.assurance_cases`, `evidence.evidence_items`, `assurance.case_events`, `assurance.financial_recovery_actions`, `assurance.corrective_action_plans`. |
| 7 | `backend/app/api/v1/workflows.py` | Cut over approval workflows & inbox to `assurance.case_approvals`. |
| 8 | `backend/app/api/v1/governance.py` | Cut over `/dashboard/overview` to canonical schemas & `/settings` to `configuration.configuration_sets`; keep `/audit-trail` on protected `public.audit_logs`. |
| 9 | `backend/app/modules/cases/escalation.py` | Remove `public.correlation_links` write (`B-01`); read `public.correlation_links` read-only and persist additive linkage to `evidence.evidence_provenance_events` + `assurance.case_events`; cut over case/evidence/run queries to canonical tables. |
| 10 | `backend/app/modules/doc_intel/postgres_review_repository.py` | Cut over extraction runs, facts, candidates, human corrections, review decisions, and obligation transitions to canonical tables (`B-04`); remove raw SQL `INSERT INTO public.obligation_state_transitions`. |
| 11 | `backend/app/modules/contracts/knowledge/postgres_repository.py` | Cut over clauses, obligations, append-only transitions (`obligation.obligation_versions`), authority resolutions (`obligation.obligation_resolutions`), and conflicts (`contract.contract_disputes`); retain `public.scc_supersede_contract_version` per `B-02`. |
| 12 | `backend/app/modules/contracts/versioning_service.py` | Cut over non-mutation contract/amendment/document reads to canonical tables while retaining all 4 `public.scc_*` `SECURITY DEFINER` lifecycle procedures on `public.contract_versions` per `B-02`. |

---

## 11. Disposable PostgreSQL Test Strategy

All database tests MUST execute on a **disposable PostgreSQL database** (cloned from `0009_wp30c_c4_envelope_deepen`, never mutating `supplier_contract_control`) as non-superuser `scc_app`:
1. **Canonical ORM / Schema Parity:** Introspect all 38 `CanonicalV4Base` classes against `information_schema.columns` — 100% column/type/nullability match, zero DDL executed.
2. **Tenant RLS Isolation:** Tenant A vs Tenant B cross-tenant read/write denial across all 17 new models and 10 cutover files under `app.current_tenant_id`.
3. **Protected `public.correlation_links` Immutability:** Hash/checksum `public.correlation_links` before and after `escalation.py` runs; assert 0 rows modified and verify additive rows exist in `evidence.evidence_provenance_events` + `assurance.case_events`.
4. **Protected `public.audit_logs` Preservation:** Verify audit events continue appending to `public.audit_logs` and `/audit-trail` returns them cleanly.
5. **Contract Version Immutability:** Verify all 4 lifecycle operations execute via `scc_lifecycle_owner` `SECURITY DEFINER` procedures and zero unprotected `UPDATE`/`DELETE` statements target `contract.contract_versions`.
6. **Doc-Intel Review & Correction History:** Verify extraction run → fact → candidate → human correction (append-only `evidence.evidence_provenance_events` rejects `UPDATE`/`DELETE`) → review decision (`evidence.evidence_assessments`).
7. **Obligation Promotion & State Transitions:** Verify promotion & `/verify` write to `obligation.obligations` + append-only `obligation.obligation_versions` (assert `UPDATE`/`DELETE` rejected by trigger/grants).
8. **Source-System Read-Only Behaviour:** Verify standard user receives `403` on manual `POST/PATCH /suppliers` and `POST /contracts`, while `GET` discovery and `/integrations/mappings` succeed.
9. **API & Assurance Workflow Compatibility:** End-to-end test of all 28 router endpoints, case transitions, evidence, settlement, CAPA, and approval inbox DTOs.
10. **Regression Suites:** Full Wave 7B, Sub-Wave 7C-1, Stage B1 security (`TSEC-01`–`TSEC-15`), and `R-01` / `R-03` safeguard suites pass 100%.

---

## 12. Risk Register

| Risk ID | Risk | Severity | Mitigation |
|---|---|---|---|
| `R-7C2A-01` | Accidental `UPDATE` to `public.correlation_links` during escalation refactor | **CRITICAL** | Automated pre/post checksum test on `public.correlation_links` + AST check banning writes to `CorrelationLink`. |
| `R-7C2A-02` | Unprotected `UPDATE` against `contract.contract_versions` weakening immutability | **CRITICAL** | Explicit coexistence retention of `public.contract_versions` + `scc_lifecycle_owner` procedures; zero writes to `contract.contract_versions`. |
| `R-7C2A-03` | Append-only ledger bypass (`obligation_versions`, `evidence_provenance_events`, `case_events`) | **HIGH** | Already enforced at PostgreSQL level by `trg_*_append_only` triggers and `INSERT/SELECT`-only grants for `scc_app`. |
| `R-7C2A-04` | Frontend DTO mismatch after canonical column mapping | **HIGH** | Strict Pydantic `ApiModel` contract tests for all 28 endpoints matching `src/services/*.ts`. |
| `R-7C2A-05` | `R-01` / `R-03` regression | **HIGH** | Zero edits to worker orchestration/DLQ modules; full `R-01`/`R-03` regression run required; both remain `OPEN`. |

---

## 13. Implementation Acceptance Criteria

The single consolidated Sub-Wave 7C-2 implementation gate will pass ONLY when:
1. All 17 new `CanonicalV4Base` classes pass live disposable PostgreSQL `information_schema` parity verification (zero migrations, zero DDL).
2. All 10 scope files complete canonical cutover per Section 10 with zero legacy `public.*` queries remaining outside the explicitly documented coexistence boundaries (`public.audit_logs`, read-only `public.correlation_links`, and `public.contract_versions` `SECURITY DEFINER` lifecycle procedures).
3. All 10 disposable PostgreSQL test categories (Section 11) pass 100% under `scc_app`.
4. `R-01` and `R-03` safeguards remain intact and formally `OPEN`.

---

## 14. Final Readiness Verdict & Mandatory Confirmations

### Verdict: **`READY FOR IMPLEMENTATION APPROVAL`**

Explicit mandatory confirmations for `GATE-30C-WAVE7C-2A`:
- **Zero migrations proposed:** Confirmed (Migration `0010` and all other new migrations are eliminated).
- **Zero DDL required:** Confirmed.
- **Existing database tables only:** Confirmed (all 25 canonical tables verified present with forced RLS on `supplier_contract_control` at `0009_wp30c_c4_envelope_deepen`).
- **No security guarantees weakened:** Confirmed (`public.contract_versions` `SECURITY DEFINER` lifecycle boundary retained; 4 DB-enforced append-only canonical ledgers used; forced RLS preserved).
- **No protected legacy table mutations:** Confirmed (`public.correlation_links` strictly read-only; `public.audit_logs` preserved unchanged).
- **No source-code changes:** Confirmed.
- **No database changes:** Confirmed (inspected strictly with `default_transaction_read_only = on`).
- **No Git commit or push:** Confirmed (`HEAD` remains `8152c0d7e251091c57a2e9b04eb001f431e85edf`).
- **`R-01` and `R-03` remain `OPEN`:** Confirmed.
