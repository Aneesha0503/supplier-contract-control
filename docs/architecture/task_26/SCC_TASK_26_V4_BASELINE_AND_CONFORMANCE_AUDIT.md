# SCC Task 26 — V4 Baseline, Repository Audit & Conformance Gap Assessment

**Product:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch:** `main`  
**Verified Starting Commit:** `ec51250309ea75aebd86213427815b8007615649`  
**Mode:** Strictly Read-Only Audit & V4 Conformance Assessment (Zero code, migration, or database mutations)  
**Date:** 2026-12-30  
**Final Recommendation:** **`READY WITH CONDITIONS`**

---

## 1. Executive Summary

This report establishes the exact baseline of the Supplier Contract Control (SCC) application and evaluates all **21 V4 domains** and **225 V4 logical entities** against the four authoritative SCC V4 design artefacts:
1. `SCC_Global_Automotive_Reference_Architecture_v4.md`
2. `SCC_Canonical_Data_Schema_v4.md`
3. `SCC_Canonical_Data_Schema_v4_Explorer.html`
4. `SCC_v4_Scenario_Coverage_and_Decision_Register.md`

### Key Findings

- **Strong Security & Engineering Foundation:** The existing PostgreSQL 18.7 development database (`supplier_contract_control` at `0012_ingestion_orchestration`) enforces enterprise-grade security invariants: `65` public tables (`64` application + `alembic_version`), `62` PostgreSQL RLS policies (`ENABLE` + `FORCE` with `0` unforced RLS tables), `336` foreign keys, `348` indexes, `19` triggers, `100` `NUMERIC` columns (`0` floating-point financial columns), `postgres` table ownership across all 65 tables, and least-privilege `scc_app` grants managed centrally in `backend/app/core/db_privileges.py` (`67/67` ORM tables classified).
- **Strict V4 Conformance Reality:** When evaluated strictly on V4 semantics, lifecycle, ownership, and relationships (rather than table-name similarity):
  - **`EXISTING` (materially V4-conformant): `15` (6.7%)**
  - **`PARTIAL` (exists with structural/behavioural gaps): `39` (17.3%)**
  - **`BLOCKED` (direct conflict or deployment gate requiring formal approval/decision): `11` (4.9%)**
  - **`MISSING` (no meaningful implementation yet): `121` (53.8%)**
  - **`DEFERRED` (intentionally postponed to Phase 2C under `PO-05`): `39` (17.3%)**
- **Five Critical Architectural Conflicts Identified:**
  1. `platform.tenants` vs `organisation.organisations` conflated in `public.organizations` (`ARCH-GAP-01`, `PO-03`/`D01`).
  2. Single-tier `suppliers` vs V4 3-tier `supplier_groups` / `supplier_legal_entities` / `supplier_sites` (`ARCH-GAP-03`, `D02`).
  3. Split Goods (`contracts.price_schedule`) vs Services (`service_rate_cards`) rate models vs unified polymorphic `contract_lines` (`ARCH-GAP-05`/`06`, `PO-04`/`D04`).
  4. `InMemoryEvaluationRepository` in `supplier_assurance_eval.py` (`GAP-03`) and `InMemoryCorrelationRepository` default in `pipeline.py` while Migration `0013` remains unapplied on Dev DB (`GAP-02`, `PO-02`).
  5. Unconstrained polymorphic references vs V4 Rule 12 typed integrity (`ARCH-GAP-22`, `L-01`).
- **Final Verdict — `READY WITH CONDITIONS`:** SCC has a verified, secure, zero-regression starting baseline for the V4 migration programme, **conditioned on** formal sign-off of open Product Owner gates (`PO-02`–`PO-05`), stakeholder architecture decisions (`D01`–`D16` and `L-01`–`L-04`), and formal risk governance closure of `R-01` / `R-03` before Task 27 physical DDL generation begins.

---

## 2. Exact Repository Baseline

| Dimension | Verified State |
|---|---|
| **GitHub `origin/main` & local `main`** | `ec51250309ea75aebd86213427815b8007615649` (fast-forwarded cleanly; 1 preserved untracked file `docs/architecture/task_18/SCC_TASK_18B_INDEPENDENT_REVIEW.md`) |
| **Alembic Code Head** | `0013_correlation_persistence` (single head verified via `alembic heads`) |
| **Migrations Present (`backend/alembic/versions/`)** | 13 migrations (`0001` through `0013`) |
| **Dev DB (`supplier_contract_control`)** | **`0012_ingestion_orchestration`** (UNMODIFIED); PostgreSQL `18.7`; `65` public tables (`64` app + `alembic_version`); `0` `cross_source_correlation*` tables |
| **SQLAlchemy ORM (`Base.metadata`)** | `67` tables across 7 model modules (`canonical.py`, `contract_knowledge.py`, `correlation.py`, `doc_intel_persistence.py`, `entities.py`, `ingestion_orchestration.py`, `services.py`); `67/67` classified in `db_privileges.py` |
| **FastAPI Backend** | `17` routers (`backend/app/api/v1/*.py`), **`171`** endpoints, `7` domain module packages (`assurance`, `cases`, `contracts`, `correlation`, `doc_intel`, `integrations`, `normalization`) |
| **React/TypeScript Frontend** | `23` routes (`src/app/router.tsx`), `19` service files (`src/services/*.ts`), `15` type modules (`src/types/*.ts`), `12` Vitest test files |
| **Synthetic Source Systems (`sources/`)** | Operational & untouched (`ApexERP:8101`, `ApexDMS:8102`, `ApexQMS:8103`, `ApexMail:8104`, `Lab:8100`); MockEnv V4 repository untouched and not connected |

---

## 3. Current Architecture vs V4 Target Architecture

| Architectural Layer | Current SCC Implementation (`0012` Dev DB) | SCC V4 Target Architecture |
|---|---|---|
| **Tenancy & Buyer Org** | Single `organizations` table serves as both tenant security boundary and buyer org (`organization_id` across 64 tables). | Strict split: `platform.tenants` (+ `tenant_regions`, `legal_holds`, `retention_policies`) vs `organisation.organisations` → `business_units` → `legal_entities` → `sites` + site calendars. |
| **Supplier Identity** | Flat `suppliers` + `external_entity_mappings` / `supplier_source_mappings`. | 3-tier `supplier_groups` → `supplier_legal_entities` → `supplier_sites` with jurisdictional IDs, site approvals, and human merge queue (`D02`). |
| **Documents & Contracts** | `documents` merges asset + version; immutable `contract_versions` (`0007`/`0008` `SECURITY DEFINER`); split goods JSONB `price_schedule` vs `service_rate_cards`; JSONB amendment diffs. | `document_assets` + immutable `document_versions` (`X12`); multi-party `contract_parties`; scoped `contract_scopes`; unified `contract_lines`; typed `amendment_changes` (`D05`) + `amendment_signatories` (`A03`). |
| **Procurement, Quality & Maintenance** | Canonical PO/GRN/SES/NCR/Inspections/Service Work Orders (`0002`, `0005`). | Adds delivery schedules, ASNs, returns, warranty terms/claims/replacements (`G02`), site quality approvals (`Q02`), EAM assets, PM plans, and task results (`S07`, `M01`). |
| **Finance, Trade & Risk** | Invoices, invoice lines, basic `payment_references`, `recovery_claims` (`0004`). | Adds `credit_debit_notes`, `credit_entitlements` (`A01`), `payment_allocations`, licensed FX/tariff/sanctions (`E01`, `E03`, `E04`, `R02` — deferred Phase 2C under `PO-05`). |
| **Assurance & Evidence** | Durable Goods/Services checks + C01 temporal escalation (`16B`/`16C`); `SupplierAssuranceEvaluationEngine` in-memory (`GAP-03`); `0013` correlation PG unapplied on Dev DB (`GAP-02`). | Durable `evaluation_runs`, `evaluation_targets`, `evaluation_results`, decoupled `findings`, `assurance_cases`, M:N `case_findings`, and durable `evidence_links`. |
| **Comm, Monitoring & Analytics** | Inbound email only (`0002`); zero monitoring tables (`GAP-06`); live ad-hoc dashboard aggregates (`GAP-08`). | Outbound threaded supplier communication (`GAP-07`), event/expiry monitoring (`L02`), governed `spend_facts` & `metric_snapshots` (`D12`). |

---

## 4. Domain-by-Domain Conformance Findings (All 21 V4 Domains / 225 Entities)

Complete entity-level matrix: [`SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv`](./SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv).

| Domain | Total | EXISTING | PARTIAL | BLOCKED | MISSING | DEFERRED | Key Finding |
|---|---:|---:|---:|---:|---:|---:|---|
| `platform` | 12 | 1 | 1 | 1 | 6 | 3 | `audit_events` (`audit_logs`) conforms; `tenants` BLOCKED on `PO-03`/`D01`; missing `groups`, `roles`, `permissions`, `role_bindings`, `service_accounts`; residency/retention deferred (`PO-05`). |
| `organisation` | 11 | 0 | 2 | 1 | 4 | 4 | `organisations` BLOCKED on `PO-03`; `legal_entities` & `sites` (`plants`) partial; missing `business_units`, `site_calendars`, buyer-supplier scoping. |
| `supplier` | 15 | 0 | 1 | 2 | 8 | 4 | Flat `suppliers` conflicts with V4 3-tier hierarchy; `supplier_legal_entities` & `supplier_sites` BLOCKED on `D02`; beneficial ownership/privacy deferred (`PO-05`/`D08`). |
| `integration` | 13 | 5 | 4 | 0 | 4 | 0 | Strongest V4 domain (`0012` deployed + R-01/R-03 fencing engineered); missing webhook/tombstone event contract (`D11`) & externalized secret vault credentials. |
| `mapping` | 6 | 0 | 1 | 1 | 4 | 0 | `record_relationship_links` (`0013`) code-complete on disposable PG but BLOCKED on `PO-02`; missing merge-candidate queue & survivorship rules (`D02`). |
| `document` | 9 | 3 | 2 | 0 | 4 | 0 | Extraction runs/facts/clauses conform (`0009`/`0010`); `documents` must split `document_assets` vs immutable `document_versions` (`L-02`/`X12`). |
| `contract` | 23 | 1 | 5 | 4 | 13 | 0 | `contract_versions` (`0007`/`0008`) conforms; `contract_parties`, `contract_lines`, `contract_pricing_terms`, `amendment_changes` BLOCKED on `PO-04`/`D03`/`D04`/`D05`. |
| `commercial` | 10 | 0 | 0 | 0 | 6 | 4 | Zero dedicated commercial domain tables (rebates, volume tiers, indexation, freight/surcharges, warranty commercial terms). |
| `procurement` | 11 | 3 | 3 | 0 | 5 | 0 | GRN & SES header/lines conform; PO/PO-lines partial (missing `contract_line_id` & 3-tier supplier/site FKs); missing delivery schedules, ASNs, returns. |
| `quality` | 11 | 1 | 1 | 0 | 5 | 4 | NCR conforms; `quality_inspections` partial; missing site approvals/certifications (`Q02`); warranty tables deferred (`PO-05`). |
| `maintenance` | 9 | 0 | 1 | 0 | 8 | 0 | Only `service_work_orders` partial; missing assets, PM plans/schedules, operations, task results, technical acceptance (`S07`/`M01`, `L-03`). |
| `finance` | 14 | 1 | 3 | 0 | 8 | 2 | `supplier_invoice_lines` conforms; invoices/payments partial; missing `credit_entitlements`, `credit_debit_notes`, `payment_allocations` (`A01`); FX deferred (`PO-05`). |
| `trade` | 8 | 0 | 0 | 0 | 0 | 8 | All 8 entities intentionally deferred to Phase 2C under `PO-05` / `D07` (`E03`). |
| `risk` | 9 | 0 | 0 | 0 | 0 | 9 | All 9 entities intentionally deferred to Phase 2C under `PO-05` / `D07` / `D08` (`E01`, `R02`). |
| `obligation` | 11 | 0 | 2 | 0 | 9 | 0 | `obligations` & transitions partial (`0010`); missing `obligation_versions`, `obligation_scopes`, applicability calendars. |
| `evidence` | 7 | 0 | 1 | 1 | 5 | 0 | `evidence_items` partial; `evidence_links` (`0013`) BLOCKED on `PO-02`; missing `evidence_assessments` & immutable version links. |
| `assurance` | 16 | 0 | 7 | 0 | 9 | 0 | `SupplierAssuranceEvaluationEngine` is in-memory (`GAP-03`); `assurance_checks` & `assurance_cases` coupled 1:1 instead of M:N `case_findings` (Migration `0014`). |
| `communication` | 7 | 0 | 2 | 0 | 4 | 1 | Inbound email only (`0002`); missing outbound threads, templates, case-linked supplier replies (`GAP-07`). |
| `monitoring` | 7 | 0 | 0 | 0 | 7 | 0 | Zero durable monitoring tables, subscriptions, or deadline/expiry clocks (`GAP-06`, `L02`). |
| `configuration` | 10 | 0 | 3 | 0 | 7 | 0 | Rules/tolerances embedded in `organization_settings` JSON; missing governed global reference data tables (`D06`) & approval matrices (`D16-REF`). |
| `analytics` | 6 | 0 | 0 | 1 | 5 | 0 | Zero persisted analytics tables (`GAP-08`); `spend_facts` BLOCKED on `D12`. |
| **TOTAL** | **225** | **15** | **39** | **11** | **121** | **39** | **6.7% EXISTING · 17.3% PARTIAL · 4.9% BLOCKED · 53.8% MISSING · 17.3% DEFERRED** |

---

## 5. Layer-by-Layer Audit Findings

### 5.1 Database & ORM Gaps (Verified Against Live PostgreSQL 18.7)
- **Verified Strengths:** `100` `NUMERIC` columns (`0` float financial columns; only 3 AI extraction confidence columns are `double precision`), `62` RLS policies all `ENABLE`+`FORCE` (`0` unforced), `19` triggers (immutability & append-only), `0` non-`postgres` table owners, `67/67` ORM tables classified in `db_privileges.py`.
- **Verified Gaps:**
  1. `3` ORM tables (`cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`) exist in `Base.metadata` / Migration `0013` but are **not deployed** on Dev DB `supplier_contract_control` (pending `PO-02`).
  2. `organizations` conflates `platform.tenants` and `organisation.organisations` (`ARCH-GAP-01`).
  3. `documents` merges asset identity and file version (`L-02`).
  4. `correlation_links` and `evidence_items` lack DB-level typed exclusive-arc polymorphic FKs (`L-01` / V4 Rule 12).
  5. `0007` contract versions use inclusive date columns rather than standardized half-open `[valid_from, valid_to)` `daterange` exclusion constraints (`L-04`).

### 5.2 Backend Gaps (Static + Runtime DI Audit)
- **17 routers / 171 endpoints** audited:
  - **`supplier_assurance_eval.py` (`10` endpoints):** Uses `InMemoryEvaluationRepository` (`get_db=False`, `GAP-03`) — state is lost on process restart.
  - **`pipeline.py` (`IngestionProcessingPipeline`):** Still defaults to `InMemoryCorrelationRepository` when no persistent engine is injected (`GAP-02`, pending `PO-02` + Task 18C wiring; same-session atomicity with `PostgresCorrelationRepository(auto_commit=False)` was proven in Task 23B-R).
  - **`normalization/provenance.py`:** `InMemoryIdempotencyLedger` still exists alongside PostgreSQL `ingestion_idempotency_receipts`.
  - **Siloed Goods vs Services Engines:** `assurance.py` (12 endpoints) and `services_assurance.py` (11 endpoints) remain separate non-hybrid engines (`ARCH-GAP-06`).
  - **Missing Backend Domains:** Trade, Risk/Sanctions, Warranty, EAM Maintenance, Credit Entitlements (`A01`), Outbound Communication (`GAP-07`), Continuous Monitoring (`GAP-06`), Governed Analytics (`GAP-08`).

### 5.3 Frontend Gaps (Static + Vitest Audit)
- **23 routes, 19 service files** audited:
  - **18/19 services** target live FastAPI endpoints (`apiClient.ts`), but **`goodsAssuranceApi.ts`** still contains mock/simulator fallback imports.
  - **9 feature files** directly import `mocks/` or `simulators/`: `aiMockEngine.ts`, `DocumentSimulatorPage.tsx`, `EmailSimulatorPage.tsx`, `ErpSimulatorPage.tsx`, `QmsSimulatorPage.tsx`, `CreateContractDialog.tsx`, `CreateSupplierDialog.tsx`, `DocumentIngestionTab.tsx`, `DataSourcesIntegrationsTab.tsx`.
  - **Domain Model Mismatch:** Current UI types (`src/types/*.ts`) model flat suppliers, single-tier organizations, binary contracts, and 1:1 checks-to-cases; every V4 wave (Tasks 27–37) will require additive TypeScript contract alignment while preserving exact string-Decimal formatting (`moneyMath.ts`).

### 5.4 Integration, Identity, Security & Governance Gaps
- **Integration & Identity:** Pull-based durable ingestion (`0012`) + R-01/R-03 fencing & atomic DLQ are engineered and tested (`52/52` backend regression in Task 23B-R), but push webhooks, tombstones (`D11`), and 3-tier supplier MDM merge review (`D02`) are missing.
- **Security & Governance:** Core PostgreSQL multi-tenant isolation is production-grade, but `tenant_regions`, IdP federation (`users.external_subject`), scoped `role_bindings`, `service_accounts`, `retention_policies`, and `legal_holds` (`D01`, `D08`, `D09`, `D10`, `D13`) remain unimplemented. Formal governance closure of `R-01` and `R-03` remains `OPEN` (`READY_FOR_CLOSURE_REVIEW`).

---

## 6. Consolidated Gap, Decision & Dependency Artefacts

- **225-Entity Conformance Matrix:** [`SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv`](./SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv)
- **22-Item Architecture Gap Register:** [`SCC_V4_ARCHITECTURE_GAP_REGISTER.csv`](./SCC_V4_ARCHITECTURE_GAP_REGISTER.csv)
- **24-Item Consolidated Open Decision Register (`D01`–`D16`, `PO-02`–`PO-05`, `L-01`–`L-04`):** [`SCC_V4_OPEN_DECISION_CONSOLIDATED_REGISTER.csv`](./SCC_V4_OPEN_DECISION_CONSOLIDATED_REGISTER.csv)
- **Dependency-Based Migration Plan:** [`SCC_V4_MIGRATION_DEPENDENCY_MAP.md`](./SCC_V4_MIGRATION_DEPENDENCY_MAP.md)

---

## 7. Testing & Evidence Boundary (Non-Mutating Only)

| Category | Exact Details |
|---|---|
| **Executed Tests (Non-Mutating)** | 1. Frontend Vitest (`npx vitest run`): **12 files / 59 passed, 0 failed (`2.69s`)**.<br>2. Backend non-DB unit tests (`pytest tests/test_evidence_correlation_p1t10.py tests/test_ingestion_orchestration_p1t12.py -k "not disposable_postgres"`): **10 passed, 1 deselected, 0 failed (`1.30s`)**.<br>3. `alembic heads`: verified single head `0013_correlation_persistence`. |
| **Tests NOT Executed in Task 26** | Disposable PostgreSQL integration suites (`test_persistent_correlation_atomicity_23br.py`, `test_correlation_persistence_pg_18b.py`, etc.) were intentionally not re-run to keep Task 26 strictly read-only; their last verified execution was Task 23B-R (`52/52 passed`, commit `2e4c800`). |
| **Verified Live DB Findings** | Direct read-only SQL inspection against `supplier_contract_control` (PostgreSQL `18.7`, `0012_ingestion_orchestration`, `65` public tables, `62` RLS policies, `336` FKs, `348` indexes, `19` triggers, `100` NUMERIC cols, `0` financial floats). |
| **Static Findings** | AST/regex inspection of `17` FastAPI routers (`171` endpoints), `67` ORM tables, `19` frontend services, `23` frontend routes, and all 4 authoritative V4 artefacts. |
| **Assumptions & Unknowns** | Production customer deployment topology (`D01`), licensed trade/FX/sanctions providers (`D07`), legal precedence/DoA thresholds (`D03`), and EAM/CMMS provider contract (`L-03`) are unknown until stakeholder sign-off. |

---

## 8. Final Recommendation & Explicit Blockers

### Recommendation: **`READY WITH CONDITIONS`**

SCC is **ready to enter V4 Logical/Physical Design Sign-Off (Task 27 planning)** once the following explicit blockers are resolved:

1. **Governance Risk Closure:** Formal risk governance closure of `R-01` and `R-03` (engineering complete in Tasks 23/23A/23B/23B-R; formally `OPEN`).
2. **Product Owner Approvals (`PO-02`–`PO-05`):**
   - `PO-02`: Controlled Dev DB application of `0013_correlation_persistence` (Task 18C) — unblocks `GAP-02` and Migration `0014`.
   - `PO-03`: Confirm Release 1 `organization_id` retention vs immediate `platform.tenants` / `organisation.organisations` split in Task 27.
   - `PO-04`: Confirm Release 1 split Goods/Services retention vs immediate unified `contract_lines` in Task 30.
   - `PO-05`: Confirm Phase 2C deferral of the 39 Global Automotive entities (`trade`, `risk`, `warranty`, `FX`, `residency`).
3. **Stakeholder Design Sign-Off Before Physical V4 DDL:** `D02`, `D03`, `D04`, `D05`, `D06`, `D11`, `D12`, `D15-SCH`, `D16-REF`, and logical standards `L-01`–`L-04`.

**Task 27 implementation has NOT been started.** All restricted boundaries (zero code edits, zero migration/DB changes, `supplier_contract_control` untouched at `0012`, MockEnv untouched) have been strictly preserved.
