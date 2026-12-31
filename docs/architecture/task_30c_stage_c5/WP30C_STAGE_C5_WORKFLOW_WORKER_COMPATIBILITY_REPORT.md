# WP-30C Stage C5 — Business Workflow, Worker Compatibility & Defect Register

**Work Package:** WP-30C — Stage C5 (Wave 7: Application, ORM, API, Worker & Integration Alignment)  
**Authorization:** `GATE-30C-06C5 = APPROVED WITH CONDITIONS`  
**Date:** 2026-12-30  
**Status:** **`PASS`**

---

## 1. Business Workflow Regression Matrix

Every critical SCC business workflow was verified against the unified 21-domain physical schema under `scc_app` with `app.current_tenant_id` RLS enforcement on both PostgreSQL `18.7` and PostgreSQL `16.16`:

| Business Workflow Area | Canonical Domain(s) | Verification Coverage | PG 18.7 | PG 16.16 |
|---|---|---|---|---|
| **Authentication, JWT, `/auth/me`, `/admin/organizations`** | `platform`, `public` (coexistence) | `test_b1_reg_01`, `tsec_01..15` | PASS | PASS |
| **Supplier & Contract Lifecycle** | `supplier`, `contract` | `test_c5_01`, `test_c5_04` (ORM CRUD + cross-domain FK join) | PASS | PASS |
| **Contract Amendments & Obligations** | `contract`, `obligation` | `test_c5_01`, `test_c5_04` (`contract_versions` + `obligations` typed cols) | PASS | PASS |
| **Procurement & Service Entries** | `procurement` | `test_c5_01`, `test_c5_02` (`service_entries`, `service_entry_lines`) | PASS | PASS |
| **Document Assets & Classification** | `document` | `test_c5_01`, `test_c5_02` (`document_assets`, `document_versions`) | PASS | PASS |
| **Evidence & Assurance Evaluation** | `evidence`, `assurance` | `test_c5_04` (`assurance_cases` ↔ `contract.contracts` ↔ `supplier.suppliers` + `evaluation_results`) | PASS | PASS |
| **Quality Inspections & Warranty** | `quality` | `test_c5_01`, `test_c5_02` (`inspections`, `warranty_claims`) | PASS | PASS |
| **Maintenance Work Orders** | `maintenance` | `test_c5_01`, `test_c5_02` (`work_orders`) | PASS | PASS |
| **Finance, Trade & Risk** | `finance`, `trade`, `risk` | `test_c5_02` (21-domain catalog & RLS tenant scoping) | PASS | PASS |
| **Monitoring, Configuration & Analytics** | `monitoring`, `configuration`, `analytics` | `test_c5_05` (deepened C4 typed columns + `payload_json` round-trip) | PASS | PASS |
| **Tenant Isolation & Anti-Enumeration** | `platform` + all 21 schemas | `tsec_01..15`, `test_c5_03` (`403` on `platform.tenants`, zero cross-tenant leakage) | PASS | PASS |

---

## 2. Worker, R-01 / R-03 & Integration Compatibility

### A. Verified Safeguards (`PostgresOrchestrationStore`)
- **Tenant Context (`ODD-01`):** `backend/app/modules/integrations/orchestration/postgres_store.py` uses `app.current_tenant_id` exclusively; zero remaining references to `app.current_org_id` or `set_rls_bypass`.
- **R-01 Worker Lease Fencing (`test_b1_reg_02`):** Verified on both PG `18.7` and PG `16.16` that stale workers attempting fenced transitions raise `StaleWorkerLeaseError` and cannot mutate active job state.
- **R-03 Atomic Failed-Job / DLQ Rollback (`test_b1_reg_02`):** Verified that terminal failure transitions and dead-letter queue writes execute within a single atomic transaction boundary, preventing partial commits.
- **Idempotency Receipt & Deduplication (`test_c5_06`):** Verified `record_or_check_idempotency` returns `NEW` on first receipt and `DUPLICATE` on replay under `app.current_tenant_id`, and that retry/dead-letter state transitions preserve tenant isolation.

### B. Governance & Integration Boundaries Preserved
- **`R-01` and `R-03` remain formally `OPEN`** — neither risk was closed during Stage C5.
- **Zero production integration cutover** — no external production connectors were activated.
- **Protected `public.correlation_links` untouched** — schema, constraints, grants, and data preserved intact.

---

## 3. Outstanding Defect & Dependency Register

| ID | Severity | Area | Description | Disposition / Target Stage |
|---|---|---|---|---|
| **DEF-C5-01** | Low (Test Harness) | Legacy Task 23 Tests | 4 pre-`PO-07` test files (`test_worker_fencing_*_23*.py`, `test_persistent_correlation_atomicity_23br.py`) hardcode removed pre-consolidation Alembic revision `0012_ingestion_orchestration` in their disposable-DB bootstrapper. Live R-01/R-03/idempotency behavior is fully covered and passing in `test_b1_reg_02` and `test_c5_06` on both PG `18.7` and `16.16`. | Update test fixture bootstrapper to `0001_v4_baseline` → `head` in Stage C6 or a dedicated test-hygiene cleanup after PO approval. |
| **DEP-C5-01** | Governance Gate | Legacy Table Retirement (`ODD-03`) | `26` legacy `public.*` tables remain in coexistence per `ODD-03`. Retirement requires passing all 6 retirement gates and explicit PO authorization. | Deferred to **Stage C6 (`GATE-30C-06C6`)**. |
| **DEP-C5-02** | Governance Gate | Development DB Promotion | `supplier_contract_control` and `supplier_contract_control_test` remain untouched at `0001_v4_baseline` per Stage C5 restrictions. | Requires explicit PO promotion authorization under **Stage C6 (`GATE-30C-06C6`)**. |
| **DEP-C5-03** | Risk Governance | `R-01` & `R-03` Closure | Both risks remain formally `OPEN` pending independent risk governance sign-off prior to any live enterprise integration cutover. | Tracked in `DECISION_REGISTER.md`; blocks production connector activation. |
