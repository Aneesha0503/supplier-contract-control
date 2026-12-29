# SCC Development Baseline Report (Task 0 — Read-Only Audit & Schema v4 Alignment)

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Audit Date:** 2026-12-29  
**Audit Mode:** Strictly Read-Only — Zero code, migration, database, or Git modifications  
**Baseline Commit:** `ad71a97` on branch `main` (clean working tree)

---

## 1. Executive Summary

This baseline audit compares the live SCC repository (`main @ ad71a97`) against the approved **SCC Canonical Data Schema v4.0** (**21 domains, 225 canonical entities** — verified directly from `SCC_Canonical_Data_Schema_v4 (1).md`), **SCC Global Automotive Reference Architecture v4.0**, and **SCC v4 Scenario Coverage & Architecture Decision Register**.

### Verified Baseline Metrics

| Dimension | Verified Current State | v4 Target / Reference | Alignment Verdict |
|---|---|---|---|
| **Schema Domains / Entities** | 64 SQLAlchemy ORM tables (`0001`–`0012`) | 21 domains / 225 canonical entities | **30 EXISTING (13.3%), 28 PARTIAL (12.4%), 128 MISSING (56.9%), 39 DEFERRED (17.3%)** |
| **PostgreSQL Dev DB (`supplier_contract_control`)** | Revision `0011_scc_app_privilege_parity` (59 app tables, 57 RLS ENABLE+FORCE, owner `postgres`, 0 tables owned by `scc_app`) | Physical DDL aligned to v4 after sign-off | Strong security foundation; **behind code head `0012` by 1 migration** |
| **PostgreSQL Shared Test DB (`supplier_contract_control_test`)** | Revision `0009_document_extraction_history` (55 app tables, 53 RLS ENABLE+FORCE) | Isolated test DB | **Behind code head `0012` by 3 migrations** (Phase 1 tests use ephemeral disposable DBs) |
| **Production API Routers** | 17 routers / 170 endpoints | Durable PostgreSQL persistence | **15/17 routers use `Depends(get_db)`**; **2 routers (`correlation.py`, `supplier_assurance_eval.py`) still use In-Memory repositories in production DI** |
| **Mock Enterprise Source Systems** | 4 independent FastAPI apps (`ApexERP:8101`, `ApexDMS:8102`, `ApexQMS:8103`, `ApexMail:8104`) + Read-Only Lab (`8100`) | Customer-neutral reference providers | **Fully operational & reusable** (129 deterministic files, 11 linked scenarios, API key + tenant auth, cursor sync feeds, downloadable PDFs/DOCX/EML) |
| **Automated Test Coverage** | 27 backend test files, 2 source provider test files, 1 synthetic factory test file, 12 frontend Vitest files | End-to-end verified | Phase 1 backend suite: **63/63 passed** (ephemeral PG); Frontend Vitest: **59/59 passed** + Vite build clean |

---

## 2. Verification of v4 Design Package References

All five v4 reference artefacts were extracted from the user-supplied archive (`v4-_final-20261229T184014Z-1-001.zip`) into the read-only audit scratch workspace and inspected in full:

1. `SCC_Canonical_Data_Schema_v4 (1).md` — **Verified exact count: 21 logical domains, 225 canonical entities** (matching the prompt's 21/225 figure), 12 non-negotiable modelling rules, 14 critical/high scenarios (`C01`, `G02`, `S07`, `A01`, `E03`, `E04`, `E01`, `G03`, `S03`, `Q02`, `L02`, `M01`, `A03`, `R02`), and 12 open design decisions.
2. `SCC_Global_Automotive_Reference_Architecture_v4 (2).md` — 10-layer logical architecture, source-system ownership boundaries, 11-step runtime flow, 10 stakeholder sign-off decisions, and 8 sign-off gates (A–H).
3. `SCC_v4_Scenario_Coverage_and_Decision_Register (1).md` — 14 primary scenarios + 15 cross-cutting invariants (`X01`–`X15`) + 14 open architectural decisions (`D01`–`D14`).
4. `SCC_v4_Design_Package_README.md` — Explicit caveat that v4 is a logical model (not executable DDL) requiring workshop sign-off before physical DDL generation.
5. `SCC_Canonical_Data_Schema_v4_Explorer.html` — Interactive entity/relationship explorer matching the Markdown specification.

---

## 3. Audit Suite Index

| # | Report File | Scope Covered |
|---|---|---|
| 1 | `SCC_DEVELOPMENT_BASELINE_REPORT.md` | Executive baseline, v4 verification, and Section 13–14 final recommendations |
| 2 | `SCC_REPOSITORY_AND_COMPONENT_MAP.md` | Audit A (Git/repo baseline) & Audit C (SCC modules A–F classification & production DI audit) |
| 3 | `SCC_MOCK_SOURCE_SYSTEM_AUDIT.md` | Audit B (ApexERP, ApexDMS, ApexQMS, ApexMail, Source Systems Lab) |
| 4 | `SCC_SCHEMA_V4_TO_CODE_MAPPING.csv` | Audit E (Entity-level mapping for all 225 v4 canonical entities across 21 domains) |
| 5 | `SCC_DATABASE_CAPABILITY_MATRIX.md` | Audit D (Migrations `0001`–`0012`, PostgreSQL metadata, RLS, privileges, persisted vs in-memory) |
| 6 | `SCC_SEVEN_CAPABILITY_COVERAGE.md` | Audit F (Detailed coverage matrix across all 7 core product capabilities) |
| 7 | `SCC_END_TO_END_GAP_REGISTER.md` | Audit G (10-step vertical slice trace for Scenario `C01` — Contract price amendment mismatch) |
| 8 | `SCC_RECOMMENDED_DEVELOPMENT_SEQUENCE.md` | Sequenced implementation roadmap, first 5 tasks, effort estimates, and v4 trade-offs |

---

## 4. Final Assessment & Recommendation (Section 13 & 14)

### 4.1 What Is Genuinely Complete (Production-Grade & Verified)
- **Multi-Tenant PostgreSQL Security Foundation** (`0001`–`0011`, `db_privileges.py`): 64/64 tables explicitly classified, RLS `ENABLE`+`FORCE` on all tenant-scoped tables, transaction-local `set_rls_org_context()`, zero `scc_app` ownership, least-privilege grants, append-only triggers. *(Aligns with v4 Rule 11 & Ref Arch §9.)*
- **Contract Versioning & Contract Knowledge Persistence** (`0007`, `0008`, `0010`, `PostgresContractKnowledgeRepository`): Immutable `contract_versions` protected by `SECURITY DEFINER` lifecycle procedures, `contract_amendments`, `contract_clauses`, `contract_authority_resolutions`, `contract_conflicts`, and `obligations` + `obligation_state_transitions`. *(Capability 4: Contract Knowledge Model.)*
- **Document Intelligence Foundation, Semantic Extraction & Human Review Persistence** (`0009`, Tasks 6, 7, 8B): S3/MinIO storage abstraction, fail-closed ClamAV, PDF/DOCX/XLSX/CSV/EML/OCR parsers, 14-class extractor, PostgreSQL-persisted review decisions & SoD-enforced obligation promotion. *(Capability 2: Obligation Extraction.)*
- **Goods Assurance (20 deterministic rules) & Services Assurance Engines** (`0004`, `0005`): Exact `Decimal` financial reconciliation, persisted runs/results/findings, migrated React frontend UIs. *(Capability 3: Compliance Engine.)*
- **Durable Ingestion Orchestration Engine** (`0012`, `PostgresOrchestrationStore`): `FOR UPDATE SKIP LOCKED LIMIT 1` job claiming, lease recovery, `ON CONFLICT DO NOTHING` idempotency, atomic batch rollback, `source_sync_checkpoints` reuse, verified in disposable PostgreSQL tests. *(Capability 1: Data Ingestion.)*
- **Four Synthetic Enterprise Source Systems + Lab** (`sources/`): Independent FastAPI providers + 129-file deterministic manufacturing dataset. *(Ref Arch §5.)*

### 4.2 What Is Present But Not Proven End-to-End
- **Live Connector Execution Against ApexERP/ApexDMS/ApexQMS/ApexMail**: All 4 connector adapters exist (`backend/app/modules/integrations/connectors/`) and pass mocked-transport tests, but live end-to-end ingestion from the 4 running providers into PostgreSQL canonical tables has intentionally remained disabled pending persistence completion.
- **Migration `0012_ingestion_orchestration` on Dev DB**: Code & disposable-PG tests are complete, but `supplier_contract_control` is still at `0011_scc_app_privilege_parity` (so live `/api/v1/integrations/ingestion/*` routes will fail on dev until `0012` is applied).

### 4.3 What Is NOT Durable (In-Memory in Production Paths)
1. **Cross-Source Evidence Correlation Engine (`backend/app/api/v1/correlation.py`)**: Production DI still binds `default_correlation_repo` (`InMemoryCorrelationRepository`). All Task 10 correlation decisions are lost on process restart.
2. **Unified Supplier Assurance Evaluation Engine (`backend/app/api/v1/supplier_assurance_eval.py`)**: Production DI still binds `default_evaluation_repo` (`InMemoryAssuranceEvaluationRepository`). All Task 11 evaluation results are lost on process restart.
3. **Ingestion Pipeline → Canonical Tables Persistence**: `IngestionProcessingPipeline` currently normalizes records and hands them to `InMemoryCorrelationRepository` without upserting normalized records into canonical PostgreSQL tables (`suppliers`, `contracts`, `purchase_orders`, `goods_receipts`, `supplier_invoices`, `quality_inspections`, `supplier_email_messages`).

### 4.4 Reuse Verdict for Mock Systems & Existing Modules
- **Reuse Mock Systems (`sources/`):** **YES — 100% viable.** Do NOT rebuild ApexERP, ApexDMS, ApexQMS, ApexMail, or the Source Systems Lab. Only minor additive enhancements (e.g., exposing `source_entity_type` filters or adding v4 automotive fields like `supplier_legal_entity_id` / `site_id` later) are needed.
- **Preserve Existing Modules:** Multi-tenant RLS & `db_privileges.py`, Contract Versioning (`0007`–`0008`), Contract Knowledge (`0010`), Document Intelligence & Extraction Review (`0009`), Goods & Services Assurance Engines (`0004`–`0005`), Cases API, Supplier Intelligence UI, and Ingestion Orchestration (`0012`).
- **Adapt Existing Modules:**
  - Wire `IngestionProcessingPipeline` to persist normalized records into canonical PostgreSQL tables.
  - Replace `InMemoryCorrelationRepository` (Migration `0013`) and `InMemoryAssuranceEvaluationRepository` (Migration `0014`).
  - Bridge unified assurance findings → `AssuranceCase` creation and frontend case workbench.
- **Genuinely Missing Modules (Required by the 7 Capabilities & v4):**
  - **Capability 6 (Supplier Communication):** Outbound supplier clarification workflow, email reply ingestion linked to cases, communication templates, and consent/delivery tracking.
  - **Capability 7 (Continuous Monitoring):** Event subscriptions, contract expiry/renewal notice calendars, obligation deadline clocks, certification expiry alerts, and periodic re-evaluation scheduler.
  - **Capability 5 (Reports & Analytics):** Governed `metric_snapshots`, `spend_facts`, `supplier_scorecards`, and `data_lineage_edges` (currently live dashboard aggregates queries directly from operational tables without governed snapshots/lineage).
  - **v4 Global Automotive Extensions (Deferred post-MVP):** Multi-entity supplier group/site hierarchy, unified `contract_lines`, Trade/Tariff domain (8 entities), Sanctions/Risk domain (9 entities), Warranty/Replacement (4 entities), Maintenance/EAM PM plans (8 entities), FX rate sets & calculations.

### 4.5 Largest Blockers to an End-to-End Vertical Slice (`C01` — Contract Price Amendment Mismatch)
1. **Migration `0012` not yet applied to dev DB** (`supplier_contract_control` at `0011`).
2. **No canonical DB upsert bridge** from `IngestionProcessingPipeline` (`NormalizedRecordResult`) → PostgreSQL canonical tables (`contracts`, `contract_versions`, `contract_amendments`, `purchase_orders`, `goods_receipts`, `supplier_invoices`).
3. **In-memory Task 10 Correlation (`0013` needed)** and **In-memory Task 11 Evaluation (`0014` needed)**.
4. **No automated Finding → `AssuranceCase` escalation link** connecting unified evaluation findings to the existing PostgreSQL `assurance_cases` table and frontend case workbench.

### 4.6 Shortest Implementation Path (First 5 Tasks in Dependency Order)
1. **Task 16 (Controlled Dev Migration `0012`):** Apply `0012_ingestion_orchestration` to `supplier_contract_control` with backup & verification (~0.5 day).
2. **Task 17 (Migration `0013` — Cross-Source Correlation Persistence):** Replace `InMemoryCorrelationRepository` with `PostgresCorrelationRepository` + multi-evidence & immutable decision history (~2–3 days).
3. **Task 18 (Migration `0014` — Unified Assurance Evaluation Persistence & Case Bridge):** Replace `InMemoryAssuranceEvaluationRepository` with PostgreSQL persistence + Finding → `AssuranceCase` linkage (~2–3 days).
4. **Task 19 (Canonical Upsert Writer & Controlled Synthetic Vertical Slice `C01`):** Persist normalized ApexDMS/ApexERP records into canonical PostgreSQL tables and verify end-to-end `C01` (Contract + Executed Amendment + PO + GRN + Invoice → Finding → Case → UI) (~3–4 days).
5. **Task 20 (Continuous Monitoring & Outbound Supplier Communication MVP):** Implement contract expiry/renewal monitoring (`monitoring_*`) + case-linked supplier clarification workflow (`communication_*`) (~4–5 days).

*(Full dependency graph, v4 trade-offs, and effort breakdown are detailed in `SCC_RECOMMENDED_DEVELOPMENT_SEQUENCE.md`.)*
