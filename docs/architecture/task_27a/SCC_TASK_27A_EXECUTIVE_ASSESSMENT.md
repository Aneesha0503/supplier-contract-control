# SCC Task 27A — Complete V4 Architecture Conformance, Gap Assessment & Full Application Alignment Plan

**Document ID:** `SCC-27A-EXEC`
**Assessment Date:** 2026-12-30
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)
**Verified Starting Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21` (`HEAD == origin/main`)
**Database Baseline (Read-Only Verified):** `supplier_contract_control` at `0018_v4_global_auto_eam_trade` (single Alembic head; `118` public tables: `67` legacy + `50` `v4_*` + `1` `alembic_version`; `110` RLS policies / `0` unforced; `31` triggers; `468` foreign keys)
**Task Mode:** Strictly Read-Only Architecture Audit & Alignment Plan (zero code, ORM, migration, or database mutations)
**Overall Recommendation:** **`APPROVE WITH CONDITIONS`**

---

## 1. Executive Summary

Supplier Contract Control (SCC) has completed five initial V4 schema-and-API waves (`0013`–`0018`), introducing `50` new `v4_*` PostgreSQL tables, `50` V4 SQLAlchemy ORM models, `5` V4 FastAPI routers (`36` endpoints under `/api/v1/v4/*`), `5` TypeScript API clients, and a live `/v4-command-center` UI screen.

However, **SCC is NOT yet a fully V4-native application.** Today it operates as a **hybrid parallel architecture**:
- **Database:** `67` legacy tables coexist alongside `50` `v4_*` tables (`118` total public tables including `alembic_version`).
- **225-Entity Canonical Schema V4 Conformance:**
  - `COMPLETE` (end-to-end V4 DB + ORM + RLS + V4 API + live UI + PG test): **`11` / `225` (`4.9%`)**
  - `PARTIAL` (V4 table/ORM/API exists, incomplete fields/workflow/UI): **`34` / `225` (`15.1%`)**
  - `LEGACY_REUSE` (battle-tested legacy table/service active, awaiting V4 cutover): **`49` / `225` (`21.8%`)**
  - *Combined active implementation footprint:* **`94` / `225` (`41.8%`)** (*V4-native `COMPLETE + PARTIAL` = `45` / `225` = `20.0%`*)
  - `MISSING`: **`98` / `225` (`43.6%`)**
  - `BLOCKED`: **`4` / `225` (`1.8%`)** (`platform.tenant_regions`, `platform.retention_policies`, `platform.legal_holds`, `risk.beneficial_ownership_links`)
  - `DEFERRED`: **`29` / `225` (`12.9%`)** (Phase 2C Global Automotive under `PO-05`)
- **Backend:** `22` FastAPI routers / `207` endpoints (`17` legacy routers / `171` endpoints + `5` V4 routers / `36` endpoints). Critical gap: all `36` `/api/v1/v4/*` endpoints currently enforce only `get_current_user` without granular `require_permission()`, SoD guards, or `audit_logs` emission, and legacy `supplier_assurance_eval.py` still uses `InMemoryEvaluationRepository`.
- **Frontend:** `24` routes (`4` standalone simulators + `18` legacy SCC screens + `/v4-command-center` + wildcard). `17` legacy screens still call legacy endpoints; `goodsAssuranceApi.ts` retains mock fallback; `ConversationalAiPage` uses `aiMockEngine.ts`; `EventMonitoringPage` uses static metrics.
- **Non-Negotiable Preservation Invariant:** `public.correlation_links` (legacy table + data) MUST be preserved permanently and NEVER dropped, renamed, or structurally altered.

---

## 2. Direct Answers to All 17 Executive Questions (Section 19)

### Q1. Is SCC fully V4-native today?
**No.** SCC is currently a **hybrid application** where `67` legacy tables, `17` legacy routers (`171` endpoints), and `18` legacy UI pages operate in parallel with `50` `v4_*` tables, `5` V4 routers (`36` endpoints), and `1` `/v4-command-center` screen. True V4-native coverage (`COMPLETE + PARTIAL`) is `45 / 225` (`20.0%`), with another `49 / 225` (`21.8%`) actively served by legacy tables (`LEGACY_REUSE`).

### Q2. Which of the 21 V4 domains are complete, partial, legacy-reused, missing, blocked, or deferred?
Exact verified counts from [SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv](SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv):

| Domain | Total | COMPLETE | PARTIAL | LEGACY_REUSE | MISSING | BLOCKED | DEFERRED |
|---|---:|---:|---:|---:|---:|---:|---:|
| `platform` | 12 | 1 | 6 | 2 | 0 | 3 | 0 |
| `organisation` | 11 | 2 | 1 | 2 | 3 | 0 | 3 |
| `supplier` | 15 | 3 | 1 | 0 | 7 | 0 | 4 |
| `integration` *(Focus)* | 13 | 0 | 0 | 9 | 4 | 0 | 0 |
| `mapping` *(Focus)* | 6 | 1 | 2 | 2 | 1 | 0 | 0 |
| `document` | 9 | 0 | 1 | 4 | 4 | 0 | 0 |
| `contract` | 23 | 0 | 6 | 6 | 11 | 0 | 0 |
| `commercial` *(Focus)* | 10 | 0 | 0 | 0 | 6 | 0 | 4 |
| `procurement` *(Focus)* | 11 | 0 | 0 | 6 | 5 | 0 | 0 |
| `quality` *(Focus)* | 11 | 0 | 1 | 2 | 5 | 0 | 3 |
| `maintenance` | 9 | 0 | 3 | 1 | 5 | 0 | 0 |
| `finance` | 14 | 3 | 0 | 4 | 6 | 0 | 1 |
| `trade` | 8 | 0 | 1 | 0 | 0 | 0 | 7 |
| `risk` | 9 | 1 | 1 | 0 | 0 | 1 | 6 |
| `obligation` | 11 | 0 | 1 | 1 | 9 | 0 | 0 |
| `evidence` *(Focus)* | 7 | 0 | 0 | 2 | 5 | 0 | 0 |
| `assurance` | 16 | 0 | 3 | 5 | 8 | 0 | 0 |
| `communication` | 7 | 0 | 2 | 1 | 3 | 0 | 1 |
| `monitoring` | 7 | 0 | 2 | 0 | 5 | 0 | 0 |
| `configuration` | 10 | 0 | 2 | 2 | 6 | 0 | 0 |
| `analytics` | 6 | 0 | 1 | 0 | 5 | 0 | 0 |
| **TOTAL** | **225** | **11 (4.9%)** | **34 (15.1%)** | **49 (21.8%)** | **98 (43.6%)** | **4 (1.8%)** | **29 (12.9%)** |

### Q3. What is the exact state of the 6 focus domains (`integration`, `mapping`, `commercial`, `procurement`, `quality`, `evidence`)?
1. **`integration` (13 entities: 0 C, 0 P, 9 L, 4 M):** Strongest legacy foundation (`0012` durable queue, R-01 worker lease fencing, R-03 atomic DLQ, `source_systems`, `source_sync_checkpoints`), but missing V4 webhook intake, deletion tombstones (`D11`), schema drift detection, and connector health/SLAs.
2. **`mapping` (6 entities: 1 C, 2 P, 2 L, 1 M):** `v4_ref_*` (`COMPLETE`), `v4_identity_merge_candidates` (`PARTIAL`), and `0013` PostgreSQL correlation (`LEGACY_REUSE`) are live; missing immutable `identity_merge_events` ledger.
3. **`commercial` (10 entities: 0 C, 0 P, 0 L, 6 M, 4 D):** **0% implemented.** Highest net-new schema gap; blocks price escalations, volume rebates, tooling amortization, and commercial penalty calculations (`C02`, `C05`, `P02`).
4. **`procurement` (11 entities: 0 C, 0 P, 6 L, 5 M):** Legacy `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `service_entry_sheets` are active, but lack `contract_line_id` FKs and are missing delivery schedules, ASNs, supplier returns, and blanket releases (`P01`, `P02`).
5. **`quality` (11 entities: 0 C, 1 P, 2 L, 5 M, 3 D):** `v4_warranty_claims` (`PARTIAL`) plus legacy inspections/NCRs (`LEGACY_REUSE`) exist; missing quality profiles, supplier certificates, PPAP/APQP artifacts, and defective-unit replacement links (`Q01`, `Q02`).
6. **`evidence` (7 entities: 0 C, 0 P, 2 L, 5 M):** `correlation_links` (permanently preserved) and `0013` correlation tables provide cross-source linking, but V4 typed `evidence_bundles`, `evidence_assessments`, `evidence_chain_links`, and `evidence_retention_locks` are missing.

### Q4. Where do legacy and V4 models overlap or conflict?
Twelve structural schema gaps are catalogued in [SCC_V4_SCHEMA_GAP_REGISTER.csv](SCC_V4_SCHEMA_GAP_REGISTER.csv). Primary overlaps:
- **Tenancy (`PO-03`):** Legacy tables scope by `organization_id` (`organizations`), while V4 Wave 1 added `v4_tenants` / `v4_legal_entities` while still using `organization_id` for RLS (`current_setting('app.current_tenant_id')`).
- **Naming (`SCH-GAP-02`):** All `50` Wave 1–5 tables use `v4_*` prefixes in `public` to coexist with legacy tables (`contracts` vs `v4_contract_lines`, `obligations` vs `v4_obligations`, `suppliers` vs `v4_supplier_sites`, `dispute_cases` vs `v4_assurance_cases`).
- **Contract Pricing (`PO-04`):** Legacy `contract_rates` / `contract_pricing_tiers` vs V4 unified `v4_contract_lines` + `v4_price_schedules`.
- **Assurance Persistence (`SCH-GAP-10`):** Legacy `supplier_assurance_eval.py` still stores evaluation runs in `InMemoryEvaluationRepository` even though `0017` created `v4_evaluation_runs` and `v4_findings`.

### Q5. Can `correlation_links` be dropped or altered during V4 transition?
**NO. Absolutely prohibited.** `public.correlation_links` is explicitly locked as `PRESERVE_PERMANENTLY_DO_NOT_MODIFY` in [SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv](SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv) and [SCC_V4_LEGACY_RETIREMENT_AND_TRANSITION_PLAN.md](SCC_V4_LEGACY_RETIREMENT_AND_TRANSITION_PLAN.md). V4 evidence and correlation services must read from and link to `correlation_links` non-destructively via additive V4 tables (`0013` + future V4 evidence tables).

### Q6. What are the biggest backend security and architecture gaps today?
1. **Missing RBAC on V4 APIs (`SEC-02`):** All `36` `/api/v1/v4/*` endpoints check only `get_current_user` (authenticated session) without granular `require_permission(...)` dependencies.
2. **Missing SoD Guards (`SEC-05`):** V4 identity merge approvals (`v4_identity_merge_candidates`), sanctions overrides (`v4_sanctions_screenings`), and assurance case closures lack maker-checker Separation of Duties enforcement.
3. **Missing Audit Logging on V4 Mutations (`SEC-10`):** Write endpoints under `/api/v1/v4/*` do not emit immutable rows to `public.audit_logs`.
4. **In-Memory Evaluation Persistence (`SCH-GAP-10`):** `backend/app/api/v1/supplier_assurance_eval.py` still injects `InMemoryEvaluationRepository` instead of persisting into `v4_evaluation_runs` / `v4_findings`.
5. **Hybrid Service Split:** `17` legacy routers (`171` endpoints) and `5` V4 routers (`36` endpoints) have separate response contracts and inconsistent error/pagination envelopes.

### Q7. What are the biggest frontend gaps preventing a unified V4 product experience?
1. **Siloed V4 UI:** Only `/v4-command-center` (`V4CommandCenterPage.tsx`) calls `/api/v1/v4/*`; the other `17` SCC application pages still call legacy `/api/v1/*` endpoints.
2. **Residual Mock / Static Fallbacks:** `goodsAssuranceApi.ts` falls back to mock data on API error; `ConversationalAiPage.tsx` uses `aiMockEngine.ts`; `EventMonitoringPage.tsx` displays static operational metrics.
3. **Missing Domain Workbenches:** No dedicated UI screens exist yet for `commercial` terms/rebates, `evidence` bundles/assessments, `quality` profiles/certificates, or unified V4 Obligation Lifecycle tracking.

### Q8. How well do the 4 existing source systems (ApexERP, ApexDMS, ApexQMS, ApexMail) map to V4?
They map cleanly into `4` of the `11` enterprise source-system families documented in [SCC_V4_INTEGRATION_CONFORMANCE_MATRIX.csv](SCC_V4_INTEGRATION_CONFORMANCE_MATRIX.csv) (ERP, CLM/DMS, QMS, Email). Their existing connectors reuse `0012` durable orchestration and `0013` correlation. Gaps: no V4 webhook receiver, no deletion tombstone propagation (`D11`), no `contract_line_id` enrichment on ERP PO/GRN/Invoice ingestion, and `7` additional enterprise source families (EAM/CMMS, TMS/Trade, Sanctions/Risk, EDI/ASN, PLM, Spend Analytics, HR/Approvals) remain connector-less.

### Q9. How is MockEnv V4 treated in this assessment?
MockEnv V4 (`https://github.com/Aneesha0503/MockEnv_SCC`) is treated strictly as **external source-system architecture evidence and test-contract reference**, never as SCC's canonical database schema. Zero modifications were made to MockEnv.

### Q10. How well is the 23-stage V4 Obligation Lifecycle supported?
Tracked in [SCC_V4_OBLIGATION_DATA_SOURCE_MATRIX.csv](SCC_V4_OBLIGATION_DATA_SOURCE_MATRIX.csv) and [SCC_V4_OBLIGATION_LIFECYCLE_CONFORMANCE.md](SCC_V4_OBLIGATION_LIFECYCLE_CONFORMANCE.md):
- **Strong today (stages 1–8):** Unstructured document ingestion, MinIO + ClamAV, OCR/parsing, AI classification/extraction, Task 8B PostgreSQL human review & promotion (`document_obligation_candidates` → `obligations`), and Task 13B/13D temporal contract authority.
- **Partial (stages 9–15):** Structured evidence correlation (`0013`), C01 price evaluation, and `v4_obligations` storage exist, but are not yet wired end-to-end into a single obligation state machine.
- **Missing (stages 16–23):** Automated obligation breach escalation into `v4_assurance_cases`, commercial penalty/rebate calculation, supplier communication workflows, continuous SLA monitoring, and executive obligation compliance analytics.

### Q11. What is the end-to-end readiness of the 14 business scenarios (`C01`–`R02`) and 15 cross-cutting requirements (`X01`–`X15`)?
Detailed in [SCC_V4_END_TO_END_SCENARIO_CROSSWALK.csv](SCC_V4_END_TO_END_SCENARIO_CROSSWALK.csv):
- **`C01` (Contract Price Amendment Mismatch):** `PARTIAL_OPERATIONAL` — temporal authority, deterministic Decimal calculation, and case escalation work on legacy + `0011`–`0013` tables, but V4 `v4_evaluation_runs`/`v4_findings` cutover and unified V4 UI are pending (`WP-27C`, `WP-28C`).
- **`C02`–`C05`, `P01`–`P02`, `Q01`–`Q02`, `M01`, `F01`, `T01`, `R01`–`R02`:** `PARTIAL` or `GAP` — blocked primarily by missing `commercial` tables (`WP-27D`), missing `procurement`/`quality`/`evidence` tables (`WP-28A`), and un-cutover evaluation persistence (`WP-27C`).
- **`X01`–`X15`:** Strongest on RLS (`110/110` forced), least-privilege `scc_app` grants (`0011`), and R-01/R-03 worker fencing; weakest on V4 API RBAC/SoD/audit (`WP-27B`) and retention/legal-hold (`PO-03` / `D12`).

### Q12. What is the current migration chain and PostgreSQL security posture?
- **Alembic Chain:** Single linear head `0001` → `0018_v4_global_auto_eam_trade` (verified via `alembic heads`).
- **RLS & Privileges:** `110` RLS policies active with `0` unforced; `scc_app` least-privilege policy enforced via `db_privileges.py`.
- **Gap:** `0013`–`0018` were applied to Dev DB during the PO-directed V4 waves without formal `PO-02` register closure, and full `0001`→`0018` fresh-DB upgrade + downgrade parity has not yet been re-verified in CI (`WP-27B` / `WP-29A`).

### Q13. What tests were actually executed in Task 27A versus previously executed?
- **Executed in Task 27A (Non-Mutating, Read-Only Verified):**
  - `npx vitest run` (frontend): **`12` test files / `59 / 59 PASSED`** (`2.70s`).
  - `alembic heads`: **`0018_v4_global_auto_eam_trade (head)`** (single head verified).
  - `pytest tests/test_evidence_correlation_p1t10.py tests/test_ingestion_orchestration_p1t12.py -k "not disposable_postgres" -v`: **`10 / 10 PASSED`**, `1` deselected (`1.10s`).
- **Previously Executed (Wave 5 Commit `4b07a08` — NOT re-run in Task 27A):** Disposable PostgreSQL V4 Wave 1–5 verification (`11 / 11 PASSED`).
- **Not Executed in Task 27A (by strict read-only governance):** Full disposable-DB pytest suite (`39` backend test files), live browser E2E mutations, or database migration downgrade tests.

### Q14. Which governance decisions and risks remain open?
Tracked in [SCC_V4_DECISION_DEPENDENCY_REGISTER.csv](SCC_V4_DECISION_DEPENDENCY_REGISTER.csv):
- **Formal Risks (Remain `OPEN` — `READY_FOR_CLOSURE_REVIEW`):** `R-01` (Worker Lease Fencing) and `R-03` (Atomic Failed-Job / DLQ Persistence). Technical remediation completed in Tasks 23/23A/23B/23B-R; formal risk-governance sign-off still pending.
- **Product Owner Decisions (`PENDING_PO_APPROVAL`):** `PO-03` (`organization_id` vs `platform.tenants`), `PO-04` (split legacy rates vs unified `v4_contract_lines`), `PO-05` (Phase 2C deferral of `29` Global Automotive entities). `PO-02` requires formal register ratification reflecting that `0013`–`0018` are already applied to Dev DB.
- **Schema Decisions:** `D02`–`D06`, `D11` (deletion tombstones), `D12` (retention & legal holds), `D15-SCH`, `D16-REF`, and `L-01`–`L-04`.

### Q15. What work can start IMMEDIATELY with zero new migrations and zero PO gates?
**Group A — Immediate Hardening & Cutover (Zero Migrations, Zero PO Gates):**
1. **`WP-27B` (Recommended Immediate Next Task):** Add granular `require_permission()`, SoD guards, and `audit_logs` emission across all `36` `/api/v1/v4/*` endpoints + add RBAC/SoD/audit automated tests.
2. **`WP-27C`:** Replace `InMemoryEvaluationRepository` in `supplier_assurance_eval.py` with durable PostgreSQL persistence targeting existing `0017` tables (`v4_evaluation_runs`, `v4_findings`, `v4_assurance_cases`) + wire C01 end-to-end.

### Q16. How should legacy tables, routes, and UI screens be retired safely?
Via the **6-Gate Strangler-Fig Retirement Protocol** in [SCC_V4_LEGACY_RETIREMENT_AND_TRANSITION_PLAN.md](SCC_V4_LEGACY_RETIREMENT_AND_TRANSITION_PLAN.md): (1) V4 schema & backfill parity verified, (2) dual-read/cutover parity tests passing, (3) zero frontend/API consumers remaining, (4) deprecation telemetry window with 0 hits, (5) immutable backup + archive export, (6) explicit PO retirement approval. **Never blanket-delete legacy tables, and NEVER modify or drop `correlation_links` or `audit_logs`.**

### Q17. What is the overall Task 27A recommendation?
**`APPROVE WITH CONDITIONS`** — Approve the phased full-application V4 alignment roadmap (`WP-27B` through `WP-29B`), subject to:
1. Immediate execution of **`WP-27B`** (V4 API RBAC/SoD/audit hardening) before exposing `/api/v1/v4/*` to broader workflows.
2. Immediate execution of **`WP-27C`** (retiring `InMemoryEvaluationRepository` onto `0017` tables) to eliminate the last production in-memory assurance store.
3. Explicit Product Owner sign-off on **`PO-03`**, **`PO-04`**, **`PO-05`**, and **`D11`/`D12`** before authoring any new Alembic migration (`0019+`).
4. Formal risk-governance closure of **`R-01`** and **`R-03`** prior to live customer ingestion.
5. Permanent enforcement of the **`correlation_links` immutability & preservation invariant**.
