# SCC Project Status

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch / Code Baseline:** `main` — Code baseline `ad71a97` | Latest docs/control commit `36747bf` (updating in this sync)  
**Last Updated:** 2026-12-29  
**Maintained By:** Antigravity (Execution & Engineering) | Reviewed By: ChatGPT (Architecture & Planning) | Governed By: Human Product Owner

---

## 1. Current Phase & Focus

- **Current Phase:** Active development planning & coordination setup following **Task 0 — Read-Only Development Baseline, Repository Audit & Schema v4 Alignment**.
- **Active Vertical-Slice Focus:** **Scenario `C01` — Contract Price Amendment Mismatch** (end-to-end from ApexDMS + ApexERP → SCC Ingestion → Canonical Persistence → Cross-Source Correlation → Contract Authority Price Resolution → Deterministic Assurance Evaluation → Assurance Case → Frontend UI).
- **Next Gate:** Human Product Owner & ChatGPT review of Task 0 audit reports and approval of the first implementation task (**Task 16: Controlled Application of Migration `0012` to `supplier_contract_control`**).

---

## 2. Environment & Database Baseline

| Component | Current State | Notes |
|---|---|---|
| **Git Repository (`origin/main`)** | `36747bf` (docs/control) / `ad71a97` (code baseline) | Synced with GitHub via `PO-06`; `azure/main` intentionally untouched |
| **Alembic Code Head** | `0012_ingestion_orchestration` (single head) | 64 ORM tables unified on `Base.metadata`; 64/64 classified in `db_privileges.py` |
| **Dev DB (`supplier_contract_control`)** | `0011_scc_app_privilege_parity` | Owner `postgres`; 59 app tables; 57 RLS `ENABLE`+`FORCE`; 0 tables owned by `scc_app`; **1 migration behind code head** |
| **Shared Test DB (`supplier_contract_control_test`)** | `0009_document_extraction_history` | Untouched; Phase 1 PG tests run on ephemeral disposable DBs |
| **Mock Source Systems (`sources/`)** | Operational & reusable | `ApexERP:8101`, `ApexDMS:8102`, `ApexQMS:8103`, `ApexMail:8104`, `Lab:8100` (129 deterministic files, 11 linked scenarios) |
| **Latest Verified Test Runs** | Green | Phase 1 Backend: **63/63 passed** (ephemeral PG); Frontend Vitest: **59/59 passed**; `tsc -b && vite build` clean |

---

## 3. Seven Core Product Capabilities Status

| # | Capability | Maturity | Durable PG? | Key Blocker / Next Milestone |
|---|---|---|:---:|---|
| 1 | **Data Ingestion** | High (80%) | Code ready (`0012`) | Apply `0012` to dev DB (`GAP-01`); add canonical DB upsert writer (`GAP-04`) |
| 2 | **Obligation Extraction** | High (85%) | Yes (`0009`, `0010`) | Connect automated ingested ApexDMS files into Document Intelligence pipeline |
| 3 | **Compliance Engine** | Medium-High (70%) | Goods/Services Yes; **Unified Eval & Correlation In-Memory** | Migrate Task 10 Correlation (`0013`, `GAP-02`) & Task 11 Eval (`0014`, `GAP-03`) to PostgreSQL |
| 4 | **Contract Knowledge Model** | High (75%) | Yes (`0007`, `0008`, `0010`) | Wire temporal `as_of_date` price resolution into Assurance Engine (`GAP-05`) |
| 5 | **Reports & Analytics Dashboard** | Medium (45%) | Live queries only | Governed `metric_snapshots`, `spend_facts`, `supplier_scorecards`, `data_lineage_edges` (`GAP-08`) |
| 6 | **Supplier Communication** | Low (25%) | Inbound email only (`0002`) | Outbound clarification workflow, threads, templates, case-linked responses (`GAP-07`) |
| 7 | **Continuous Monitoring** | Missing (5%) | None | Expiry/renewal calendars, obligation deadline clocks, certification expiry monitor (`GAP-06`) |

---

## 4. Schema v4 Alignment Summary

Verified against `SCC_Canonical_Data_Schema_v4 (1).md` (**21 domains / 225 canonical entities**):
- **EXISTING:** `30` (13.3%)
- **PARTIAL:** `28` (12.4%)
- **MISSING (Core/Near-Term):** `128` (56.9%)
- **DEFERRED (Post-MVP Global Automotive — Trade, Sanctions/Risk, Warranty, FX, Residency):** `39` (17.3%)

Full entity-level mapping: `docs/architecture/task_0_v4_audit/SCC_SCHEMA_V4_TO_CODE_MAPPING.csv`

---

## 5. Open Technical Blockers (C01 Vertical Slice)

1. **`GAP-01` (P0):** Migration `0012_ingestion_orchestration` is not yet applied to dev DB `supplier_contract_control` (currently at `0011`), blocking live `/api/v1/integrations/ingestion/*` execution.
2. **`GAP-02` (P0):** `backend/app/api/v1/correlation.py` still uses `InMemoryCorrelationRepository` (`default_correlation_repo`) in production DI — loses state on restart.
3. **`GAP-03` (P0):** `backend/app/api/v1/supplier_assurance_eval.py` still uses `InMemoryAssuranceEvaluationRepository` (`default_evaluation_repo`) in production DI — loses state on restart.
4. **`GAP-04` (P0):** `IngestionProcessingPipeline` stops at `NormalizedRecordResult` and does not upsert normalized records into canonical PostgreSQL tables (`contracts`, `contract_versions`, `contract_amendments`, `purchase_orders`, `goods_receipts`, `supplier_invoices`) or create `AssuranceCase` records from findings.
5. **`GAP-05` (P1):** Goods Assurance Engine reads `contract_price_schedules` instead of resolving point-in-time effective prices from `contract_versions` + executed `contract_amendments`.
