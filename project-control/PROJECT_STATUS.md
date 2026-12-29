# SCC Project Status

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch / Baseline:** `main` — Original code baseline `ad71a97` | Task 16A `d6fa8e9` | Task 16B `491a5f2` | Task 16C `bd6dadb` | Task 17A `e06fce5` | Task 17B `4ca86dc` | Task 18A Safety Assessment (this push)  
**Last Updated:** 2026-12-29  
**Maintained By:** Antigravity (Execution & Engineering) | Reviewed By: ChatGPT (Architecture & Planning) | Governed By: Human Product Owner

---

## 1. Current Phase & Focus

- **Current Phase:** **Task 18A (Migration `0013` Cross-Source Correlation Persistence Safety Assessment) Completed — Recommendation: `APPROVE WITH CONDITIONS`** — awaiting ChatGPT independent review & Product Owner authorization for **Task 18B**.
- **Migration `0012` Status on Dev DB:** **APPLIED & VERIFIED (`0012_ingestion_orchestration (head)`, Task 17B, commit `4ca86dc`).** `GAP-01` is **CLOSED**.
- **Migration `0013` Status:** **NOT CREATED / NOT APPROVED / NOT APPLIED.** `supplier_contract_control` remains at `0012_ingestion_orchestration`.
- **Safety Assessment Report:** `docs/architecture/task_18/SCC_TASK_18A_MIGRATION_0013_SAFETY_ASSESSMENT.md` (proposes minimal 3-table additive schema preserving `correlation_links` intact; carries forward `R-01` and `R-03` as open hardening items).
- **Next Gate:** ChatGPT review of Task 18A & Product Owner authorization for **Task 18B (Implement Migration `0013` + `PostgresCorrelationRepository` & Disposable-DB Verification)**.

---

## 2. Environment & Database Baseline

| Component | Current State | Notes |
|---|---|---|
| **Git Repository (`origin/main`)** | Starting baseline `4ca86dc` → Task 18A (this push) | Synced with GitHub via `PO-06`; `azure/main` intentionally untouched |
| **Alembic Code Head** | `0012_ingestion_orchestration` (single head) | 64 ORM tables unified on `Base.metadata`; 64/64 classified in `db_privileges.py` |
| **Dev DB (`supplier_contract_control`)** | `0012_ingestion_orchestration` (head) | Owner `postgres`; 64 app tables (64/64 classified); RLS `ENABLE`+`FORCE`; 0 tables owned by `scc_app`; **`GAP-01` CLOSED** |
| **Shared Test DB (`supplier_contract_control_test`)** | `0012_ingestion_orchestration` | Auto-managed by pytest `conftest.py`; all 16B/16C PG tests run on ephemeral disposable `0011` DBs |
| **Mock Source Systems (`sources/`)** | Operational & reused (zero modifications) | `ApexERP:8101`, `ApexDMS:8102`, `ApexQMS:8103`, `ApexMail:8104`, `Lab:8100` (129 deterministic files, 11 linked scenarios) |
| **Latest Verified Test Runs** | Green | Task 16C E2E: **2/2 passed**; Backend Regression (16C + 16B + Contract Knowledge): **15/15 passed**; Frontend Vitest: **59/59 passed**; `tsc -b && vite build` clean |

---

## 3. Seven Core Product Capabilities Status

| # | Capability | Maturity | Durable PG? | Key Blocker / Next Milestone |
|---|---|---|:---:|---|
| 1 | **Data Ingestion** | High (90%) | Yes (`0011` C01 Upsert + `0012` Applied on Dev DB) | **`GAP-01` CLOSED (Task 17B)**; carried-forward worker hardening `R-01` (lease fencing) & `R-03` (atomic DLQ commit) remain open |
| 2 | **Obligation Extraction** | High (85%) | Yes (`0009`, `0010`) | Connect automated ingested ApexDMS files into Document Intelligence pipeline |
| 3 | **Compliance Engine** | High (80%) | Goods/Services + C01 Temporal & Escalation Yes (`0011`); Unified Eval & Correlation In-Memory | Migrate Task 10 Correlation (`0013`, `GAP-02`) & Task 11 Eval (`0014`, `GAP-03`) to PostgreSQL |
| 4 | **Contract Knowledge Model** | High (85%) | Yes (`0007`, `0008`, `0010`) | **`GAP-05` CLOSED** (Task 16B + 16C historical-window temporal resolution wired end-to-end) |
| 5 | **Reports & Analytics Dashboard** | Medium (45%) | Live queries only | Governed `metric_snapshots`, `spend_facts`, `supplier_scorecards`, `data_lineage_edges` (`GAP-08`) |
| 6 | **Supplier Communication** | Low (25%) | Inbound email only (`0002`) | Outbound clarification workflow, threads, templates, case-linked responses (`GAP-07`, `0015`) |
| 7 | **Continuous Monitoring** | Missing (5%) | None | Expiry/renewal calendars, obligation deadline clocks, certification expiry monitor (`GAP-06`, `0015`) |

---

## 4. Schema v4 Alignment Summary

Verified against `SCC_Canonical_Data_Schema_v4 (1).md` (**21 domains / 225 canonical entities**):
- **EXISTING:** `30` (13.3%)
- **PARTIAL:** `28` (12.4%)
- **MISSING (Core/Near-Term):** `128` (56.9%)
- **DEFERRED (Post-MVP Global Automotive — Trade, Sanctions/Risk, Warranty, FX, Residency):** `39` (17.3%)

Full entity-level mapping: `docs/architecture/task_0_v4_audit/SCC_SCHEMA_V4_TO_CODE_MAPPING.csv`

---

## 5. Technical Blocker Register (C01 Vertical Slice)

### Closed Blockers
- **`GAP-01` — CLOSED (Task 17B):** Migration `0012_ingestion_orchestration` safely applied & verified on `supplier_contract_control` (dev DB aligned with Alembic head `0012_ingestion_orchestration`).
- **`GAP-05` — CLOSED (Task 16B & 16C):** Goods Assurance Engine resolves point-in-time enforceable `contract_versions` + executed `contract_amendments` (including historical superseded versions prior to newer effective dates) via `PostgresContractKnowledgeRepository` + `ContractAuthorityEngine`.
- **`GAP-04B` — CLOSED (Task 16B):** Idempotent, savepoint-atomic `escalate_check_to_case()` persists `assurance_cases`, `evidence_items`, `correlation_links`, and `audit_logs`.
- **`GAP-04A` — CLOSED (Task 16C):** `C01CanonicalUpsertAdapter` reads real ApexDMS & ApexERP HTTP APIs and idempotently upserts suppliers, contracts, immutable versions, amendments, documents, POs, GRNs, invoices, correlation links, ingestion events, quarantine records, and sync checkpoints into `0011` PostgreSQL tables.

### Remaining Migration-Dependent Blockers (Awaiting Product Owner Migration Approval)
1. **`GAP-02` (P0 — Requires Migration `0013`):** `backend/app/api/v1/correlation.py` still uses `InMemoryCorrelationRepository` in production DI.
2. **`GAP-03` (P0 — Requires Migration `0014`):** `backend/app/api/v1/supplier_assurance_eval.py` still uses `InMemoryAssuranceEvaluationRepository` in production DI.
3. **`GAP-06` & `GAP-07` (P1 — Requires Migration `0015`):** Continuous Monitoring & Outbound Supplier Communication MVP.
