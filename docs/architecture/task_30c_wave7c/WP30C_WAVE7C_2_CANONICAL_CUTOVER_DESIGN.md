# SCC V4 â€” Sub-Wave 7C-2 Canonical Cutover Design & Readiness Assessment (`GATE-30C-WAVE7C-2-DESIGN`)

**Mode:** STRICTLY READ-ONLY â€” Design & Readiness Assessment Only  
**Implementation Authorized:** NO  
**Database / Migrations Authorized:** NO  
**Git Commit / Push Authorized:** NO  
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)  
**Verified Baseline Commit:** `f5e87135ac2af16b5dfa00a395c8bf95635c276e`  
**Verified Live Dev DB Revision:** `0009_wp30c_c4_envelope_deepen` (PostgreSQL 18.7, inspected with `default_transaction_read_only = on`)  
**Risk Governance Status:** `R-01` = **OPEN**, `R-03` = **OPEN**

---

## 1. Executive Readiness Verdict

> [!CAUTION]
> **VERDICT: `NOT READY` (for immediate 10-file implementation cutover)**  
> **Conditional Path:** Ready to proceed to a **phased Sub-Wave 7C-2 implementation** ONLY AFTER resolving **4 Hard Blockers (`B-01` through `B-04`)** under explicitly authorized prerequisite gates.

### Why `NOT READY` (Evidence-Backed Summary)
1. **Hard Blocker `B-01` (Protected Table Mutation Violation):** `backend/app/modules/cases/escalation.py` (L36, L305, L375â€“398) directly updates `public.correlation_links.assurance_case_id` inside an atomic savepoint. Under WP-30C governance, `public.correlation_links` is a **protected legacy table** that MUST NOT be modified or destructively migrated. A canonical additive replacement design (read-only lookup of `public.correlation_links` + canonical persistence in `assurance.finding_evidence_links` / `evidence.evidence_links` / `assurance.assurance_cases.payload_json`) is required before cutting over `escalation.py`.
2. **Hard Blocker `B-02` (Migration 0008 `SECURITY DEFINER` Lifecycle Lock-In):** `backend/app/modules/contracts/versioning_service.py` (L3â€“5, L262â€“330) and `backend/app/modules/contracts/knowledge/postgres_repository.py` (L389â€“393) execute four `scc_lifecycle_owner`-owned `SECURITY DEFINER` procedures (`public.scc_attach_contract_version_document`, `public.scc_supersede_contract_version`, `public.scc_activate_scheduled_contract_version`, `public.scc_terminate_contract_version`) bound strictly to `public.contract_versions` and guarded by `public.prevent_contract_version_mutation` + `public.validate_contract_version_insert`. The canonical `contract.contract_versions` table (adopted verbatim from MockEnv) has **zero** equivalent `SECURITY DEFINER` lifecycle procedures or immutability triggers. Direct ORM `UPDATE`/`DELETE` against `contract.contract_versions` would regress SCC's immutability security contract.
3. **Hard Blocker `B-03` (`CanonicalV4Base` Model Coverage Gap):** `backend/app/models/v4_canonical_schemas.py` currently defines **21 ORM models**, whereas the 10 files in scope depend on **26 distinct legacy `public.*` tables** mapping across **24+ canonical tables** (including `document.document_extraction_runs`, `document.extracted_facts`, `document.extracted_clauses`, `document.document_classifications`, `obligation.obligation_versions`, `obligation.obligation_resolutions`, `contract.contract_disputes`, `assurance.case_approvals`, `assurance.financial_recovery_actions`, `assurance.corrective_action_plans`, `assurance.findings`, `mapping.source_entity_links`, `integration.source_systems`, `configuration.workflow_definitions`, etc.). Adding these models requires explicit authorization to modify `backend/app/models/v4_canonical_schemas.py` (outside the 10-file list).
4. **Hard Blocker `B-04` (Schema Semantic Gap for Specialized SCC Sub-Tables & Human-Review Ledger):** Several legacy SCC tables (`public.document_obligation_candidates`, `public.document_fact_corrections`, `public.document_review_decisions`, `public.obligation_state_transitions`, `public.organization_settings`) do **not** have 1:1 identically named tables in the canonical 21-domain catalog; their canonical mapping requires a formal data-contract decision (either mapping into existing canonical tables such as `obligation.obligation_versions`, `document.extracted_facts`, `configuration.configuration_sets`, `evidence.evidence_assessments` via typed + `payload_json` envelopes, or explicitly retaining audited coexistence).

---

## 2. Verified Repository & Database Baseline

All baseline facts below were verified directly via read-only Git commands and read-only PostgreSQL catalog queries (`SET default_transaction_read_only = on`).

| Verification Dimension | Expected | Actual Verified | Match |
|---|---|---|---|
| Repository | `Aneesha0503/supplier-contract-control` | `Aneesha0503/supplier-contract-control` | **EXACT** |
| Branch | `main` | `main` | **EXACT** |
| Local `HEAD` | `f5e87135ac2af16b5dfa00a395c8bf95635c276e` | `f5e87135ac2af16b5dfa00a395c8bf95635c276e` | **EXACT** |
| `origin/main` `HEAD` | `f5e87135ac2af16b5dfa00a395c8bf95635c276e` | `f5e87135ac2af16b5dfa00a395c8bf95635c276e` | **EXACT** |
| Tracked Working Tree | Clean | **0 modified / 0 staged tracked files** | **CLEAN** |
| Untracked Local Paths | Preserved | `0`, `backend/alembic/schema/`, `backend/backups/` | **PRESERVED** |
| Dev DB (`supplier_contract_control`) Revision | `0009_wp30c_c4_envelope_deepen` | `0009_wp30c_c4_envelope_deepen` (single head) | **EXACT** |
| Active Alembic Migration Files | 10 files (`0001`â€“`0009` incl. `0002b`) | 10 files in `backend/alembic/versions/` | **EXACT** |
| `CanonicalV4Base` Models Defined | 21 models | 21 classes in `backend/app/models/v4_canonical_schemas.py` | **EXACT** |

---

## 3. Complete 10-File Dependency Inventory

Every file in scope was inspected directly from committed source at `f5e87135ac2af16b5dfa00a395c8bf95635c276e`.

| # | File Path | Lines | HTTP Routes (Line) | Write Ops | Legacy `public.*` Tables Referenced | Special Security / Protected / Proc Dependencies |
|---|---|---|---|---:|---|---|
| 1 | [suppliers.py](../../../backend/app/api/v1/suppliers.py) | 603 | `GET /suppliers` (170), `POST /suppliers` (207), `PATCH /suppliers/{supplier_id}` (292), `GET /suppliers/{supplier_id}` (404), `GET /integrations/mappings` (482), `POST /integrations/mappings` (497), `PATCH /integrations/mappings/{mapping_id}` (589) | 2 (+mapping writes) | `public.suppliers`, `public.contracts`, `public.assurance_cases`, `public.external_entity_mappings`, `public.source_systems`, `public.audit_logs` | Exposes manual `POST/PATCH /suppliers` (source-master write conflict â€” see Section 7); writes `public.audit_logs`. |
| 2 | [contracts.py](../../../backend/app/api/v1/contracts.py) | 487 | `GET /contracts` (132), `POST /contracts` (167), `GET /contracts/{contract_id}` (283), `POST /contracts/{contract_id}/obligations/{obligation_id}/verify` (435) | 2 | `public.contracts`, `public.suppliers`, `public.obligations`, `public.contract_versions`, `public.documents`, `public.audit_logs` | Exposes manual `POST /contracts`; `verify_and_activate_obligation` (L436) requires `obligation:verify_activate` permission and logs `OBLIGATION_VERIFIED_ACTIVATED` to `public.audit_logs`. |
| 3 | [documents.py](../../../backend/app/api/v1/documents.py) | 213 | `GET /documents` (58), `POST /documents` (79), `GET /documents/{document_id}/versions` (181) | 1 | `public.documents`, `public.suppliers`, `public.contracts`, `public.audit_logs` | **Metadata-only registration** (no binary blob upload, no OCR/extraction trigger); uses `doc.superseded_by_id` chain (L206). |
| 4 | [cases.py](../../../backend/app/api/v1/cases.py) | 656 | `GET /assurance/cases` (131), `POST /assurance/cases` (157), `GET /assurance/cases/{case_id}` (248), `POST /assurance/cases/{case_id}/transition` (355), `POST /assurance/cases/{case_id}/evidence` (462), `PATCH /assurance/cases/{case_id}/evidence/{evidence_id}` (515), `POST /assurance/cases/{case_id}/settlement` (562), `PATCH /assurance/cases/{case_id}/capa` (636) | 3+ | `public.assurance_cases`, `public.evidence_items`, `public.recovery_claims`, `public.suppliers`, `public.contracts`, `public.obligations`, `public.audit_logs` | Enforces state machine via `validate_case_transition(TransitionContext)` (L31â€“33, L405â€“420); logs `CASE_TRANSITION_REJECTED` / `CASE_STATE_TRANSITIONED` to `public.audit_logs`. |
| 5 | [workflows.py](../../../backend/app/api/v1/workflows.py) | 262 | `GET /workflows/approvals` (63), `GET /workflows/inbox` (76), `POST /workflows/approvals` (108), `PATCH /workflows/approvals/{approval_id}` (192) | 1+ | `public.approval_workflows`, `public.assurance_cases`, `public.audit_logs` | Approval inbox & decision state transitions; writes `public.audit_logs`. |
| 6 | [governance.py](../../../backend/app/api/v1/governance.py) | 266 | `GET /dashboard/overview` (40), `GET /audit-trail` (148), `GET /settings` (180), `PUT /settings` (212) | 2 | `public.suppliers`, `public.contracts`, `public.obligations`, `public.assurance_cases`, `public.approval_workflows`, `public.audit_logs`, `public.organization_settings` | **Reads protected `public.audit_logs`** for `/audit-trail` (L148); aggregates cross-domain KPIs for `/dashboard/overview`. |
| 7 | [knowledge/postgres_repository.py](../../../backend/app/modules/contracts/knowledge/postgres_repository.py) | 1,364 | None (Repository) | 12 | `public.contract_versions`, `public.contract_amendments`, `public.contract_clauses`, `public.obligations`, `public.obligation_state_transitions`, `public.contract_authority_resolutions`, `public.contract_conflicts` | **Direct SQL call** to `SELECT public.scc_supersede_contract_version(...)` (L393); uses `SELECT ... FOR UPDATE` row locking (L18); append-only `obligation_state_transitions` ledger (L12, L128). |
| 8 | [versioning_service.py](../../../backend/app/modules/contracts/versioning_service.py) | 1,451 | None (Domain Service) | 3 | `public.contracts`, `public.contract_versions`, `public.contract_amendments`, `public.documents`, `public.audit_logs` | **Direct SQL calls to all 4 Migration 0008 `SECURITY DEFINER` procedures** (`scc_attach_contract_version_document` L262, `scc_supersede_contract_version` L286, `scc_activate_scheduled_contract_version` L308, `scc_terminate_contract_version` L330) owned by `scc_lifecycle_owner`. |
| 9 | [doc_intel/postgres_review_repository.py](../../../backend/app/modules/doc_intel/postgres_review_repository.py) | 837 | None (Repository) | 9 | `public.document_extraction_runs`, `public.document_extracted_facts`, `public.document_obligation_candidates`, `public.document_fact_corrections`, `public.document_review_decisions`, `public.obligations`, `public.obligation_state_transitions` | **Raw SQL `INSERT INTO public.obligation_state_transitions`** (L585) guarded by `sa_inspect(...).has_table("obligation_state_transitions")` (L508). |
| 10 | [cases/escalation.py](../../../backend/app/modules/cases/escalation.py) | 455 | None (Domain Service) | 2 | `public.assurance_runs`, `public.assurance_checks`, `public.assurance_cases`, `public.evidence_items`, `public.correlation_links`, `public.audit_logs` | **HARD BLOCKER `B-01`:** Imports `CorrelationLink` (L36), reads `public.correlation_links` (L274â€“276, L385â€“387), and **mutates `link.assurance_case_id = ac.id`** inside an atomic savepoint (L305, L375â€“398). |

---

## 4. Legacy-to-Canonical Mapping Matrix

Verified directly against `information_schema.tables` on `supplier_contract_control` at `0009_wp30c_c4_envelope_deepen`.

| Legacy `public.*` Table | Exists in Canonical 21-Domain Catalog? | Target Canonical Table(s) | Currently in `CanonicalV4Base`? | Mapping Classification |
|---|---|---|---|---|
| `public.suppliers` | **YES** | `supplier.suppliers` (+ `supplier.supplier_legal_entities`) | **YES** (`CanonicalSupplier`) | Direct 1:1 shared-domain table |
| `public.contracts` | **YES** | `contract.contracts` | **YES** (`CanonicalContract`) | Direct 1:1 shared-domain table |
| `public.contract_versions` | **YES** | `contract.contract_versions` | **YES** (`CanonicalContractVersion`) | **BLOCKED (`B-02`)**: Lacks Migration 0008 `SECURITY DEFINER` procs & immutability trigger |
| `public.contract_amendments` | **YES** | `contract.contract_amendments` | **YES** (`CanonicalContractAmendment`) | Direct 1:1 shared-domain table |
| `public.documents` | **YES (renamed)** | `document.document_assets` | **YES** (`CanonicalDocumentAsset`) | Semantic mapping (Wave 4 / `0006` backfill); `superseded_by_id` â†’ `version_no` + `authority_status` + `document.document_relations` |
| `public.obligations` | **YES** | `obligation.obligations` | **YES** (`CanonicalObligation`) | Direct 1:1 SCC-owned domain table |
| `public.evidence_items` | **YES** | `evidence.evidence_items` | **YES** (`CanonicalEvidenceItem`) | Direct 1:1 SCC-owned domain table |
| `public.assurance_cases` | **YES** | `assurance.assurance_cases` | **YES** (`CanonicalAssuranceCase`) | Direct 1:1 SCC-owned domain table |
| `public.assurance_runs` | **YES (renamed)** | `assurance.evaluation_runs` | **YES** (`CanonicalEvaluationRun`) | Mapped in Sub-Wave 7C-1 (`evaluation/postgres_repository.py`) |
| `public.assurance_checks` | **YES (renamed)** | `assurance.evaluation_results` | **YES** (`CanonicalEvaluationResult`) | Mapped in Sub-Wave 7C-1 (`evaluation/postgres_repository.py`) |
| `public.source_systems` | **YES** | `integration.source_systems` | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.external_entity_mappings` | **YES (renamed)** | `mapping.source_entity_links` (+ `mapping.canonical_identifiers`) | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.document_extraction_runs` | **YES** | `document.document_extraction_runs` | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.document_extracted_facts` | **YES (renamed)** | `document.extracted_facts` | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.contract_clauses` | **YES (renamed)** | `document.extracted_clauses` (+ `contract.contract_obligation_refs`) | **NO** | Exists in DB; needs ORM class + contract/clause join contract |
| `public.contract_conflicts` | **YES (renamed)** | `contract.contract_disputes` / `evidence.evidence_conflicts` | **NO** | Exists in DB; requires semantic field reconciliation |
| `public.contract_authority_resolutions` | **YES (renamed)** | `obligation.obligation_resolutions` | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.approval_workflows` | **YES (renamed)** | `assurance.case_approvals` (+ `configuration.workflow_definitions`) | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.recovery_claims` | **YES (renamed)** | `assurance.financial_recovery_actions` | **NO** | Exists in DB; needs ORM class in `CanonicalV4Base` |
| `public.document_obligation_candidates` | **NO 1:1 table** | `obligation.obligations` (status=`CANDIDATE`) + `obligation.obligation_source_links` | **Partial** (`CanonicalObligation` only) | **BLOCKER `B-04`**: Requires canonical candidate-to-obligation promotion design |
| `public.document_fact_corrections` | **NO 1:1 table** | `evidence.evidence_provenance_events` / `document.document_processing_issues` | **NO** | **BLOCKER `B-04`**: Requires canonical human-correction ledger design |
| `public.document_review_decisions` | **NO 1:1 table** | `evidence.evidence_assessments` / `assurance.case_approvals` | **NO** | **BLOCKER `B-04`**: Requires canonical review-decision contract |
| `public.obligation_state_transitions` | **NO 1:1 table** | `obligation.obligation_versions` (+ `assurance.case_events`) | **NO** | **BLOCKER `B-04`**: Append-only state ledger needs canonical append-only guarantee |
| `public.organization_settings` | **NO 1:1 table** | `configuration.configuration_sets` (config_key=`org_settings`) | **YES** (`CanonicalConfigurationSet`) | Semantic mapping into `rule_definition_json` / `payload_json` |
| `public.audit_logs` | **PROTECTED** | **RETAIN `public.audit_logs`** (Protected Object) | N/A (Protected `public`) | **DO NOT MIGRATE / DO NOT DROP** â€” keep as authoritative append-only audit log |
| `public.correlation_links` | **PROTECTED** | **RETAIN `public.correlation_links`** (Protected Object, READ-ONLY from SCC) | N/A (Protected `public`) | **BLOCKER `B-01`**: Remove write in `escalation.py`; persist case linkage additively in `assurance.finding_evidence_links` / `evidence.evidence_links` |

---

## 5. Missing Canonical ORM Models & Schema Requirements

### 5.1 Current `CanonicalV4Base` Inventory (21 Verified Classes)
In [v4_canonical_schemas.py](../../../backend/app/models/v4_canonical_schemas.py):
1. `CanonicalSupplier` (`supplier.suppliers`)
2. `CanonicalContract` (`contract.contracts`)
3. `CanonicalContractVersion` (`contract.contract_versions`)
4. `CanonicalDocumentAsset` (`document.document_assets`)
5. `CanonicalServiceEntry` (`procurement.service_entries`)
6. `CanonicalServiceEntryLine` (`procurement.service_entry_lines`)
7. `CanonicalQualityInspection` (`quality.inspections`)
8. `CanonicalMaintenanceWorkOrder` (`maintenance.work_orders`)
9. `CanonicalObligation` (`obligation.obligations`)
10. `CanonicalEvidenceItem` (`evidence.evidence_items`)
11. `CanonicalAssuranceCase` (`assurance.assurance_cases`)
12. `CanonicalEvaluationResult` (`assurance.evaluation_results`)
13. `CanonicalConfigurationSet` (`configuration.configuration_sets`)
14. `CanonicalMetricSnapshot` (`analytics.metric_snapshots`)
15. `CanonicalLegalEntity` (`organisation.legal_entities`)
16. `CanonicalSite` (`organisation.sites`)
17. `CanonicalContractAmendment` (`contract.contract_amendments`)
18. `CanonicalPurchaseOrder` (`procurement.purchase_orders`)
19. `CanonicalInvoice` (`finance.invoices`)
20. `CanonicalRiskExposure` (`risk.risk_exposures`)
21. `CanonicalEvaluationRun` (`assurance.evaluation_runs`)

### 5.2 Required New `CanonicalV4Base` Models (Prerequisite Wave `7C-2A`)
Before cutting over the 10 files, a separately authorized model-expansion prerequisite must add at least **16 new ORM classes** to `backend/app/models/v4_canonical_schemas.py` (all backing tables **already exist** in PostgreSQL at `0009_wp30c_c4_envelope_deepen`):

| Target Schema.Table | Proposed ORM Class | Consuming Sub-Wave 7C-2 Files |
|---|---|---|
| `integration.source_systems` | `CanonicalSourceSystem` | `suppliers.py` |
| `mapping.source_entity_links` | `CanonicalSourceEntityLink` | `suppliers.py` |
| `document.document_relations` | `CanonicalDocumentRelation` | `documents.py`, `versioning_service.py` |
| `document.document_extraction_runs` | `CanonicalDocumentExtractionRun` | `doc_intel/postgres_review_repository.py` |
| `document.extracted_facts` | `CanonicalExtractedFact` | `doc_intel/postgres_review_repository.py` |
| `document.extracted_clauses` | `CanonicalExtractedClause` | `knowledge/postgres_repository.py` |
| `document.document_processing_issues` | `CanonicalDocumentProcessingIssue` | `doc_intel/postgres_review_repository.py` |
| `obligation.obligation_versions` | `CanonicalObligationVersion` | `knowledge/postgres_repository.py`, `doc_intel/postgres_review_repository.py` |
| `obligation.obligation_resolutions` | `CanonicalObligationResolution` | `knowledge/postgres_repository.py` |
| `obligation.obligation_source_links` | `CanonicalObligationSourceLink` | `doc_intel/postgres_review_repository.py`, `contracts.py` |
| `contract.contract_disputes` | `CanonicalContractDispute` | `knowledge/postgres_repository.py` |
| `assurance.case_approvals` | `CanonicalCaseApproval` | `workflows.py`, `cases.py` |
| `assurance.case_events` | `CanonicalCaseEvent` | `cases.py`, `escalation.py` |
| `assurance.financial_recovery_actions` | `CanonicalFinancialRecoveryAction` | `cases.py` |
| `assurance.corrective_action_plans` | `CanonicalCorrectiveActionPlan` | `cases.py` |
| `evidence.evidence_links` | `CanonicalEvidenceLink` | `cases.py`, `escalation.py` |
| `evidence.evidence_assessments` | `CanonicalEvidenceAssessment` | `doc_intel/postgres_review_repository.py`, `escalation.py` |

### 5.3 Potential Additive Migration Requirement (Only If Approved)
- **Migration `0010_wp30c_contract_version_lifecycle_procs`** (NOT yet authorized): Needed **only** if the Product Owner chooses to port the 6 `scc_lifecycle_owner`-owned `SECURITY DEFINER` lifecycle procedures and immutability trigger from `public.contract_versions` onto `contract.contract_versions` (see Section 9).

---

## 6. Migration Dependency Reconciliation

### Verified Active Alembic Graph (`backend/alembic/versions/`)
Inspection of `backend/alembic/versions/` confirms **exactly 10 migration files** in a single linear chain:
1. `0001_v4_baseline.py` â€” Consolidated V4 baseline (absorbed legacy `0001`â€“`0018`, including historical `0008` lifecycle procedures, `0010` document intelligence tables, `0011` contract knowledge tables, `0012` ingestion orchestration, and `0013` correlation persistence).
2. `0002_wp30c_stage_b_tenant_root_security.py` â€” Modified Option A tenant-root security (`platform.resolve_*`, `scc_tenant_resolver_owner`, `app.current_tenant_id`).
3. `0002b_wp30c_resolver_path.py` â€” Hardened `search_path = pg_catalog, platform` on resolver functions.
4. `0003_wp30c_c1_shared_schemas.py` â€” 13 MockEnv shared domain schemas & 149 tables.
5. `0004_wp30c_c1_shared_fks_rls.py` â€” Shared domain FKs & forced RLS policies.
6. `0005_wp30c_c1_shared_backfill.py` â€” Shared domain deterministic backfill.
7. `0006_wp30c_c2_semantic_backfill.py` â€” 7 semantic mismatch migrations.
8. `0007_wp30c_c3_scc_domains.py` â€” 8 SCC-owned domain schemas & 76 tables.
9. `0008_wp30c_c3_scc_backfill.py` â€” SCC-owned domain deterministic backfill.
10. `0009_wp30c_c4_envelope_deepen.py` â€” 42 generic-envelope typed-column deepenings (**current single head**).

### Reconciliation of Historical References (`0008`, `0010`, `0011`, `0013`)
- **Historical `0008` (Contract Versioning `SECURITY DEFINER`):** Its DDL lives inside `0001_v4_baseline.py` (consolidated baseline) and is physically active in `public.*` on `supplier_contract_control` (verified via `pg_proc`). It does **not** exist as a separate `0008` file (`0008_wp30c_c3_scc_backfill.py` is the new WP-30C Stage C3 backfill).
- **Historical `0010`, `0011`, `0013`:** None exist as separate files in `backend/alembic/versions/`. Their physical `public.*` tables were consolidated into `0001_v4_baseline.py`. Any docstring or test referencing `0008`, `0010`, `0011`, or `0013` as standalone migration files is referring to historical pre-PO-07 revision names and must be reconciled cleanly during implementation.

---

## 7. Source-System Read-Only Boundary Assessment

SCC's product architecture establishes that **SCC is NOT an ERP or manual master-data entry system**: enterprise master data (`supplier`, `contract`, `procurement`, `finance`, `quality`, `maintenance`) originates read-only from `MockEnv_SCC` and connected enterprise systems, while SCC owns `obligation`, `evidence`, `assurance`, `mapping`, `monitoring`, `configuration`, `analytics`, and `integration`.

| Route | File (Line) | Current Behaviour | Boundary Assessment | Recommended Sub-Wave 7C-2 Disposition |
|---|---|---|---|---|
| `GET /suppliers`, `GET /suppliers/{id}` | `suppliers.py` (170, 404) | Reads `public.suppliers` + counts | **Read-only (Aligned)** | Cut over cleanly to `supplier.suppliers` + canonical counts |
| `POST /suppliers`, `PATCH /suppliers/{id}` | `suppliers.py` (207, 292) | Creates/updates `public.suppliers` | **CONFLICT with read-only source-system boundary** | **Product Owner decision required (`DEC-7C2-01`)**: Either deprecate/gate behind admin/demo-seed flag (`403` for normal users) OR maintain compatibility wrapper during coexistence without encouraging ERP master-data entry in UI |
| `GET/POST/PATCH /integrations/mappings` | `suppliers.py` (482, 497, 589) | Manages `public.external_entity_mappings` | **SCC-owned (`mapping` domain)** | Cut over to `mapping.source_entity_links` + `integration.source_systems` |
| `GET /contracts`, `GET /contracts/{id}` | `contracts.py` (132, 283) | Reads `public.contracts` + versions/obligations | **Read-only (Aligned)** | Cut over to `contract.contracts`, `contract.contract_versions`, `obligation.obligations` |
| `POST /contracts` | `contracts.py` (167) | Manual contract creation | **CONFLICT with read-only source-system boundary** | **Product Owner decision required (`DEC-7C2-01`)**: Gate/deprecate for non-demo flows; preserve read-only discovery from `contract.contracts` |
| `POST /contracts/{id}/obligations/{oid}/verify` | `contracts.py` (435) | Human verification & activation of obligation | **SCC-owned (`obligation` domain)** | Retain and cut over to `obligation.obligations` + `obligation.obligation_versions` |
| `GET/POST /documents`, `GET /documents/{id}/versions` | `documents.py` (58, 79, 181) | Registers document metadata & lists version chain | **Shared `document` domain + Demo Upload flow** | Cut over to `document.document_assets` + `document.document_relations`; preserve Demo Upload compatibility |
| All `/assurance/cases/*` routes | `cases.py` (131â€“636) | Case lifecycle, evidence, settlement, CAPA | **SCC-owned (`assurance` & `evidence` domains)** | Cut over to `assurance.assurance_cases`, `evidence.evidence_items`, `assurance.financial_recovery_actions`, `assurance.corrective_action_plans` |
| All `/workflows/*` routes | `workflows.py` (63â€“192) | Approval inbox & decisions | **SCC-owned (`assurance` / `configuration`)** | Cut over to `assurance.case_approvals` |
| `/dashboard/overview`, `/audit-trail`, `/settings` | `governance.py` (40â€“212) | KPI aggregation, audit read, tenant settings | **SCC-owned (`analytics` / `configuration` + protected `public.audit_logs`)** | Cut over KPIs to canonical schemas + settings to `configuration.configuration_sets`; **keep `/audit-trail` reading protected `public.audit_logs`** |

---

## 8. Document Intelligence & Obligation Extraction Assessment

> [!IMPORTANT]
> **Verified Reality Check (No Overclaiming):**
> 1. **`backend/app/api/v1/documents.py` (`POST /documents`, L79â€“178):** Performs **metadata-only registration** into `public.documents`. It does **NOT** accept multipart binary uploads, does **NOT** persist PDF/DOCX bytes to object storage, and does **NOT** invoke live OCR or LLM extraction.
> 2. **`backend/app/modules/doc_intel/postgres_review_repository.py` (837 lines):** Implements genuine, durable PostgreSQL persistence and human-in-the-loop review workflows (`extraction_runs`, `extracted_facts`, `obligation_candidates`, `fact_corrections`, `review_decisions`, and atomic promotion to `obligations` + `obligation_state_transitions` at L504â€“585). However, it currently targets **legacy `public.*` tables** and contains a raw SQL `INSERT INTO public.obligation_state_transitions` (L585).
> 3. **Frontend `DemoDocumentUploadDialog.tsx`:** Posts document metadata to `POST /documents` and navigates to `/documents`; it is a **demonstration upload entry point**, not a live OCR ingestion pipeline.

### Canonical Cutover Requirements for Document Intelligence
- `document.document_extraction_runs` and `document.extracted_facts` exist in PostgreSQL (`0009`), with RLS enabled, and must be mapped in `CanonicalV4Base`.
- `public.document_obligation_candidates`, `public.document_fact_corrections`, and `public.document_review_decisions` have **no 1:1 identically named canonical tables** (`B-04`). Two design options exist for Product Owner sign-off (`DEC-7C2-02`):
  - **Option A (Recommended â€” Zero-DDL Canonical Mapping):** Map candidates to `obligation.obligations` (`status = 'CANDIDATE'`) linked via `obligation.obligation_source_links`; map review decisions to `evidence.evidence_assessments`; map human fact corrections to `evidence.evidence_provenance_events` (preserving full typed fields + `payload_json`).
  - **Option B (Additive DDL):** Add dedicated canonical tables in `document.*` via a separately authorized migration `0011_wp30c_doc_intel_review_tables`.

---

## 9. Contract Versioning & Immutability Assessment

### Verified Live `pg_proc` & Trigger State (PostgreSQL 18.7)
Live read-only inspection of `pg_proc` confirmed **9 lifecycle/immutability functions in `public`**:
- **`scc_lifecycle_owner`-owned `SECURITY DEFINER` (6 functions):**
  1. `public._scc_assert_lifecycle_tenant_context`
  2. `public._scc_validate_executed_document`
  3. `public.scc_activate_scheduled_contract_version`
  4. `public.scc_attach_contract_version_document`
  5. `public.scc_supersede_contract_version`
  6. `public.scc_terminate_contract_version`
- **Trigger functions (`postgres`-owned, 3 functions):**
  7. `public.prevent_contract_version_mutation`
  8. `public.prevent_v4_version_mutation`
  9. `public.validate_contract_version_insert`

### Hard Blocker `B-02` Analysis
- `versioning_service.py` (L262, L286, L308, L330) and `knowledge/postgres_repository.py` (L393) **hardcode calls to `public.scc_*`** operating on `public.contract_versions`.
- Canonical `contract.contract_versions` (from MockEnv `001`â€“`007`) has **NO `SECURITY DEFINER` lifecycle procedures** and **NO `prevent_contract_version_mutation` trigger**.
- **Security Invariant:** Cutting over `versioning_service.py` to direct SQLAlchemy `UPDATE`/`DELETE` on `contract.contract_versions` would **weaken immutability and tenant-lifecycle enforcement**.

### Recommended Resolution (`DEC-7C2-03`)
- **Option A (Recommended â€” Hardened Canonical Cutover):** Authorize a narrow additive migration (`0010_wp30c_contract_version_lifecycle_procs`) that installs `contract.scc_attach_contract_version_document`, `contract.scc_supersede_contract_version`, `contract.scc_activate_scheduled_contract_version`, and `contract.scc_terminate_contract_version` (owned by `scc_lifecycle_owner`, `SECURITY DEFINER`, `SET search_path = pg_catalog, contract, document, platform`, enforcing `app.current_tenant_id`) plus immutability trigger on `contract.contract_versions`, verified on both PG 16.16 and PG 18.7.
- **Option B (Staged Coexistence Deferral):** Defer `versioning_service.py` and `knowledge/postgres_repository.py` contract-version writes to a dedicated Sub-Wave `7C-2C` while cutting over the non-versioning routers first.

---

## 10. Protected Legacy Table & Security Assessment

| Protected / Security Control | Current State in 10-File Scope | Required Invariant for Sub-Wave 7C-2 |
|---|---|---|
| `public.correlation_links` | **VIOLATION in `cases/escalation.py` (L375â€“398):** Updates `link.assurance_case_id = ac.id` inside savepoint | **MUST REMOVE WRITE (`B-01`).** Read `public.correlation_links` read-only only; store case-to-correlation linkage additively in `evidence.evidence_links` (or `assurance.assurance_cases.payload_json` + `assurance.case_events`). Never `ALTER`, `UPDATE`, `DELETE`, or `DROP` `public.correlation_links`. |
| `public.audit_logs` | Written by `suppliers.py`, `contracts.py`, `documents.py`, `cases.py`, `workflows.py`, `versioning_service.py`, `escalation.py`; read by `governance.py` | **PRESERVE AS-IS.** Continue appending audit records to protected `public.audit_logs` and reading via `/audit-trail`. |
| `app.current_tenant_id` (ODD-01) | Enforced via `platform.resolve_*` + RLS across all 21 canonical schemas | Every canonical query in all 10 files MUST run under `scc_app` with `app.current_tenant_id` active; **zero** new `set_rls_bypass` calls permitted. |
| `platform.tenants` (Modified Option A) | No direct `scc_app` SELECT | None of the 10 files may query `platform.tenants` directly. |
| `R-01` (Stale Worker Lease Fencing) & `R-03` (Atomic Failed-Job / DLQ) | **FORMALLY OPEN** | No changes to worker orchestration, lease fencing, or DLQ paths; regression suite must confirm `R-01`/`R-03` remain intact. |

---

## 11. API & Frontend Compatibility Assessment

Verified against `src/services/*.ts` and `src/components/DemoDocumentUploadDialog.tsx`:

| Frontend Service / Component | Backend Endpoints Consumed | Compatibility Risk During Cutover | Mitigation |
|---|---|---|---|
| `src/services/supplierService.ts` (L28â€“59) | `GET/POST /suppliers`, `GET/PATCH /suppliers/{id}` | Response DTO uses camelCase (`legalName`, `supplierCode`, `tier`, `riskScore`, `contractCount`, `openCases`) | Preserve exact Pydantic `ApiModel` response shape; project `supplier.suppliers.supplier_number` â†’ `supplierCode`, `lifecycle_status` â†’ `status`, extra metadata via canonical joins/envelope. |
| `src/services/contractService.ts` | `GET/POST /contracts`, `GET /contracts/{id}`, `POST .../obligations/{oid}/verify` | Expects `contractNumber`, `supplierId`, `obligations[]`, `versions[]` | Preserve exact response keys; map `contract.contracts.primary_supplier_id` â†’ `supplierId`. |
| `src/services/governanceService.ts` (L20â€“127) | `GET/POST /documents`, `GET /documents/{id}/versions`, `GET/POST/PATCH /workflows/approvals`, `GET /workflows/inbox`, `GET /audit-trail`, `GET/PUT /settings` | Expects `supersededById` / `status` on document versions, `ApprovalWorkflowItem`, `AuditLogEntry`, `PlatformSettings` | Preserve exact JSON contracts; derive document version status from `document.document_assets.authority_status` + `document.document_relations`. |
| `src/components/DemoDocumentUploadDialog.tsx` (L214) | `POST /documents` | Expects `201 Created` returning `RepositoryDocument` | Keep `POST /documents` returning `201` backed by `document.document_assets`. |
| `src/services/assuranceService.ts` | `GET/POST /assurance/cases`, `GET /assurance/cases/{id}`, `POST .../transition`, `POST/PATCH .../evidence`, `POST .../settlement`, `PATCH .../capa` | Expects `lifecycleState`, `evidenceItems[]`, `recoveryClaim`, `capa` | Preserve exact DTO fields by reading/writing `assurance.assurance_cases` (`payload_json` + typed columns), `evidence.evidence_items`, `assurance.financial_recovery_actions`, `assurance.corrective_action_plans`. |
| `src/services/v4DomainsApi.ts` (L203â€“290) | `/v4/domains/canonical/*` | Already canonical (Wave 7B / 7C-1) | Zero breaking impact; will naturally share the exact same canonical rows once Sub-Wave 7C-2 completes! |

---

## 12. Detailed Test & Verification Matrix (Categories Aâ€“O)

Every future Sub-Wave 7C-2 implementation gate MUST verify all 15 categories on **disposable PostgreSQL 18.7** (and **PostgreSQL 16.16** if any additive DDL migration such as `0010` is introduced), executing as non-superuser `scc_app`:

| Cat | Verification Category | Target Scope | Pass Criteria |
|---|---|---|---|
| **A** | Canonical Model & Schema Parity | All new `CanonicalV4Base` classes | Every column name, type, nullability, and schema matches live `information_schema.columns` (`0009+`). |
| **B** | Tenant Isolation & Forced RLS | Tenant A vs Tenant B across all 10 files | Tenant B receives `0` rows / `404` for Tenant A IDs under `scc_app` with `app.current_tenant_id`; zero `set_rls_bypass`. |
| **C** | Protected Object Immutability | `public.correlation_links` & `public.audit_logs` | Row checksum/count of `public.correlation_links` unchanged before & after `escalation.py` execution; `audit_logs` append-only verified. |
| **D** | Contract Version `SECURITY DEFINER` Lifecycle | `versioning_service.py` + `knowledge/postgres_repository.py` | Direct `UPDATE`/`DELETE` on `contract.contract_versions` rejected for `scc_app`; all 4 lifecycle transitions succeed exclusively via `scc_lifecycle_owner` procedures. |
| **E** | Obligation Verification & State Ledger | `contracts.py` + `knowledge/postgres_repository.py` | `POST /contracts/{id}/obligations/{oid}/verify` enforces `obligation:verify_activate`, persists canonical state + append-only transition history + audit log. |
| **F** | Document Metadata & Version Chain | `documents.py` + `DemoDocumentUploadDialog` contract | `POST /documents` â†’ `GET /documents` â†’ `GET /documents/{id}/versions` persists & resolves `document.document_assets` cleanly. |
| **G** | Doc-Intel Human Review & Promotion | `doc_intel/postgres_review_repository.py` | Extraction run â†’ fact â†’ candidate â†’ human correction â†’ approval promotion persists atomically to canonical tables with zero orphan records. |
| **H** | Assurance Case State Machine & Escalation | `cases.py` + `cases/escalation.py` | Valid/invalid transitions (`validate_case_transition`), evidence add/patch, settlement, CAPA, and escalation savepoint rollback verified without writing `public.correlation_links`. |
| **I** | Approval Workflows & Inbox | `workflows.py` | Create, list, inbox filter, approve/reject transitions persist to `assurance.case_approvals` and emit `public.audit_logs`. |
| **J** | Governance Overview, Audit Trail & Settings | `governance.py` | `/dashboard/overview` counts match canonical tables; `/audit-trail` reads `public.audit_logs`; `GET/PUT /settings` round-trips `configuration.configuration_sets`. |
| **K** | Source-System Read-Only Boundary | `suppliers.py`, `contracts.py` | Enforces PO decision `DEC-7C2-01` (deprecate/gate manual ERP writes vs compatibility mode) without breaking read-only MockEnv discovery. |
| **L** | API Contract & Frontend Regression | All 28 routes across the 6 routers | 100% Pydantic DTO backward compatibility with `src/services/*.ts` and live UI smoke test. |
| **M** | Existing Stage B1 / Wave 7B / Sub-Wave 7C-1 Suites | `test_stage_b1_*`, `test_wave7b_*`, `test_wave7c1_*` | Zero regressions (100% pass). |
| **N** | `R-01` & `R-03` Safeguard Regression | Worker lease fencing & atomic DLQ tests | Zero regressions; `R-01` and `R-03` remain formally `OPEN`. |
| **O** | Zero-Legacy-Query Verification | AST/import audit of the 10 files | Zero imports from legacy `app.models.canonical` / `public.*` (except explicitly exempted protected `public.audit_logs` and read-only `public.correlation_links`). |

---

## 13. Proposed Staged Implementation Sequence

Rather than a single high-risk 10-file cutover, split Sub-Wave 7C-2 into **four cleanly gated micro-waves**:

1. **Prerequisite Gate `7C-2A` â€” Canonical Model Expansion & PO Decisions (Zero Route Risk)**
   - Record Product Owner decisions `DEC-7C2-01` (source-system write gating), `DEC-7C2-02` (doc-intel review canonical mapping), and `DEC-7C2-03` (contract version `SECURITY DEFINER` lifecycle procedures).
   - Add the 16â€“17 missing ORM classes to `backend/app/models/v4_canonical_schemas.py` and verify 100% schema parity against live PostgreSQL `0009`.
2. **Micro-Wave `7C-2B` â€” Core Read/Write Routers & Governance (6 Files, Zero DDL Required)**
   - Cut over `suppliers.py`, `contracts.py`, `documents.py`, `cases.py`, `workflows.py`, `governance.py`.
   - Zero `correlation_links` mutation; zero Migration 0008 procedure impact.
3. **Micro-Wave `7C-2C` â€” Escalation & Doc-Intel Repositories (2 Files, Fixes `B-01` & `B-04`)**
   - Cut over `cases/escalation.py` (removing `public.correlation_links` write â†’ additive canonical linkage in `evidence.evidence_links` / `assurance.case_events`).
   - Cut over `doc_intel/postgres_review_repository.py` per approved `DEC-7C2-02`.
4. **Micro-Wave `7C-2D` â€” Contract Knowledge & Versioning Lifecycle (2 Files, Fixes `B-02`)**
   - Execute separately authorized additive migration `0010_wp30c_contract_version_lifecycle_procs` (if `DEC-7C2-03` Option A approved) on disposable PG 16.16 & 18.7 first.
   - Cut over `versioning_service.py` and `knowledge/postgres_repository.py` to `contract.contract_versions` + `contract.scc_*` `SECURITY DEFINER` procedures.

---

## 14. Risk Register

| Risk ID | Risk Description | Severity | Likelihood | Mitigation |
|---|---|---|---|---|
| `RISK-7C2-01` | `cases/escalation.py` mutates protected `public.correlation_links` | **CRITICAL** | **Confirmed (Active)** | Block cutover until write is replaced with read-only lookup + additive canonical `evidence.evidence_links` write (`B-01`). |
| `RISK-7C2-02` | Loss of contract-version immutability if `versioning_service.py` bypasses `SECURITY DEFINER` procedures | **CRITICAL** | **High** | Port `scc_lifecycle_owner` procedures + immutability trigger to `contract.contract_versions` via Migration `0010` before cutting over (`B-02`). |
| `RISK-7C2-03` | Data split-brain between `public.*` and canonical schemas during partial cutover | **HIGH** | **Medium** | Complete `7C-2B` routers atomically in one wave so UI reads & writes the same canonical tables (`supplier`, `contract`, `document`, `obligation`, `assurance`). |
| `RISK-7C2-04` | Frontend breakage from subtle DTO field renames (`supplier_number` vs `supplierCode`, `authority_status` vs `superseded_by_id`) | **HIGH** | **Medium** | Maintain strict `ApiModel` DTO mapping tests (Category L) covering every `src/services/*.ts` consumer. |
| `RISK-7C2-05` | Unintended regression of `R-01` / `R-03` or `app.current_tenant_id` RLS enforcement | **HIGH** | **Low** | Run full Stage B1 + `R-01`/`R-03` + RLS cross-tenant suites on disposable PostgreSQL before any merge. |

---

## 15. Exact Blockers Preventing Immediate Implementation

| Blocker ID | Exact File(s) & Line(s) | Root Cause | Required Resolution Before Implementation Gate |
|---|---|---|---|
| **`B-01`** | `backend/app/modules/cases/escalation.py` (L36, L305, L375â€“398) | Direct `UPDATE` of protected `public.correlation_links.assurance_case_id` | Approve additive canonical linkage (`evidence.evidence_links` / `assurance.case_events`) and read-only treatment of `public.correlation_links`. |
| **`B-02`** | `backend/app/modules/contracts/versioning_service.py` (L262â€“330); `backend/app/modules/contracts/knowledge/postgres_repository.py` (L393) | Hardcoded calls to `public.scc_*` `SECURITY DEFINER` procedures; `contract.contract_versions` lacks equivalent procedures & immutability trigger | Product Owner decision `DEC-7C2-03` (authorize additive Migration `0010` on `contract.contract_versions` OR defer these 2 files to `7C-2D`). |
| **`B-03`** | `backend/app/models/v4_canonical_schemas.py` (currently 21 models) | 16â€“17 required canonical tables lack SQLAlchemy ORM classes in `CanonicalV4Base` | Authorize Prerequisite Wave `7C-2A` to expand `v4_canonical_schemas.py` before modifying the 10 scope files. |
| **`B-04`** | `backend/app/modules/doc_intel/postgres_review_repository.py` (L508, L585); `backend/app/modules/contracts/knowledge/postgres_repository.py` (L128) | 5 specialized SCC tables (`document_obligation_candidates`, `document_fact_corrections`, `document_review_decisions`, `obligation_state_transitions`, `organization_settings`) have no 1:1 identically named canonical tables | Product Owner decision `DEC-7C2-02` (Option A zero-DDL canonical mapping vs Option B additive DDL). |

---

## 16. Explicit Acceptance Criteria for Next Implementation Gate

No implementation gate (`GATE-30C-WAVE7C-2-IMPL`) may be opened until ALL of the following are explicitly satisfied:
1. **Product Owner Decisions Recorded:** Written sign-off on `DEC-7C2-01` (source-system write policy), `DEC-7C2-02` (doc-intel review canonical mapping), and `DEC-7C2-03` (contract-version `SECURITY DEFINER` lifecycle strategy).
2. **Explicit File-Scope Authorization:** Authorization explicitly names `backend/app/models/v4_canonical_schemas.py` (for `7C-2A`) and the exact micro-wave file subset (`7C-2B`, `7C-2C`, `7C-2D`) â€” and, if `DEC-7C2-03` Option A is chosen, separately authorizes additive Migration `0010` with PG 16.16 + PG 18.7 verification.
3. **Protected Object Guarantee:** Explicit prohibition on mutating `public.correlation_links` or altering `public.audit_logs`, verified by automated checksum test (Category C).
4. **Disposable PG Test Plan Bound:** All 15 test categories (Aâ€“O) bound to disposable PostgreSQL execution as `scc_app` with zero mutations to `supplier_contract_control` during implementation testing.
5. **Governance Invariants Preserved:** `R-01` and `R-03` remain formally `OPEN`; no legacy `public.*` tables dropped or truncated.

---

## 17. Final Recommendation

**Do NOT authorize a single-shot 10-file implementation of Sub-Wave 7C-2 today (`VERDICT: NOT READY`).**

Instead, approve the following **two-step immediate action** to unblock clean, zero-regression progress:
1. **Approve Decisions `DEC-7C2-01`, `DEC-7C2-02` (Option A â€” Zero-DDL Canonical Mapping), and `DEC-7C2-03` (Option A â€” Additive Migration `0010` in `7C-2D`, deferring the 2 versioning files out of the initial router wave).**
2. **Authorize `GATE-30C-WAVE7C-2A+2B`:** Expand `CanonicalV4Base` in `backend/app/models/v4_canonical_schemas.py` (+16 models, zero DDL) and cut over the **6 API routers** (`suppliers.py`, `contracts.py`, `documents.py`, `cases.py`, `workflows.py`, `governance.py`) first, followed cleanly by `7C-2C` (`escalation.py` + `doc_intel/postgres_review_repository.py`) and `7C-2D` (`versioning_service.py` + `knowledge/postgres_repository.py`).
