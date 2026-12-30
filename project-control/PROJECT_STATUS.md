# SCC Project Status

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch / Baseline:** `main` — Original code baseline `ad71a97` | Task 26 `dc422e8` | Task 26A `273a65e` | V4 Waves 1–5 (`0013`–`0018`) `20e8ae6`..`4b07a08` | V4 Command Center UI `c0e1108` | Task 27A V4 Conformance Plan `f63fab9` | **Task 27B Single V4 Migration Baseline Architecture (this push)**  
**Last Updated:** 2026-12-30  
**Maintained By:** Antigravity (Execution & Engineering) | Reviewed By: ChatGPT (Architecture & Planning) | Governed By: Human Product Owner

---

## 1. Current Phase & Focus

- **Current Phase:** **Task 27A Complete (`APPROVE WITH CONDITIONS`)** — Comprehensive, strictly read-only V4 architecture conformance audit and full-application alignment plan completed across all `21` V4 domains / `225` entities, `22` backend routers / `207` endpoints, `24` frontend routes, `11` source-system families, `23` obligation lifecycle stages, and `29` business/cross-cutting scenarios (`26` deliverables under `docs/architecture/task_27a/`).
- **Current Application State:** **Hybrid Transitional Architecture** (`67` legacy tables + `50` `v4_*` tables + `alembic_version` = `118` public tables; `17` legacy routers / `171` endpoints + `5` V4 routers / `36` endpoints; `18` legacy UI pages + `/v4-command-center`).
- **Recommended Immediate Next Task (`Zero Migrations, Zero PO Gates`):** **`WP-27B`** — Enforce granular `require_permission()` RBAC, maker-checker SoD guards, and transactional `audit_logs` emission across all `36` `/api/v1/v4/*` endpoints, followed by **`WP-27C`** (retire `InMemoryEvaluationRepository` onto `0017` `v4_evaluation_runs`/`v4_findings`).

---

## 2. Environment & Database Baseline (Read-Only Verified in Task 27A)

| Component | Current State | Notes |
|---|---|---|
| **Git Repository (`origin/main`)** | Starting commit `c0e1108756bdd4a884f32ac02b56e7891fb59d21` → Task 27A docs (this push) | Synced with GitHub via `PO-06` (docs-only); `azure/main` untouched |
| **Alembic Code Head** | `0001_v4_baseline` (single file, single head) | Replaced 18 legacy files (`0001`–`0018`, preserved in Git history `22cac78`) under `PO-07` |
| **Dev DB (`supplier_contract_control`)** | `0001_v4_baseline` (100% parity verified; pre-transition `pg_dump -Fc` backup verified) | `118` public tables (`117` app + `alembic_version`), `110` forced RLS (`0` unforced), `17` functions, `16` triggers, `correlation_links` intact |
| **Shared Test DB (`supplier_contract_control_test`)** | `0001_v4_baseline` (100% parity verified) | Refreshed via `backend/scripts/reset_dev_db.py --db supplier_contract_control_test` |
| **Mock Source Systems (`sources/`)** | Operational & reused (zero modifications) | `ApexERP:8101`, `ApexDMS:8102`, `ApexQMS:8103`, `ApexMail:8104`, `Lab:8100`; MockEnv V4 (`Aneesha0503/MockEnv_SCC`) used as architecture reference only |
| **Latest Verified Test Runs (Task 27A Non-Mutating)** | Green | Frontend Vitest: **`12` files / `59/59 PASSED`** (`2.70s`); Backend non-DB unit tests (`test_evidence_correlation_p1t10.py` + `test_ingestion_orchestration_p1t12.py`): **`10/10 PASSED`** (`1` deselected, `1.10s`); `alembic heads`: single head `0018` |

---

## 3. V4 Canonical Schema Conformance Summary (Task 27A Verified)

Verified against `SCC_Canonical_Data_Schema_v4.md` (**21 domains / 225 canonical entities** — see `docs/architecture/task_27a/SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv`):
- **`COMPLETE`:** `11` (`4.9%`)
- **`PARTIAL`:** `34` (`15.1%`) — *Total V4-native (`C + P`) = `45 / 225` (`20.0%`)*
- **`LEGACY_REUSE`:** `49` (`21.8%`) — *Combined active footprint (`C + P + L`) = `94 / 225` (`41.8%`)*
- **`MISSING`:** `98` (`43.6%`) *(highest priority: `commercial` at 0%, plus `procurement`, `quality`, `evidence`)*
- **`BLOCKED`:** `4` (`1.8%`) (`platform.tenant_regions`, `platform.retention_policies`, `platform.legal_holds`, `risk.beneficial_ownership_links`)
- **`DEFERRED`:** `29` (`12.9%`) (Phase 2C Global Automotive under `PO-05`)

---

## 4. Open Governance Gates & Risks (No Fabricated Approvals)

- **Formal Risks (Remain `OPEN` — `READY_FOR_CLOSURE_REVIEW`):** `R-01` (Worker Lease Fencing) and `R-03` (Atomic Failed-Job / DLQ Persistence).
- **Product Owner Decisions (`PENDING_PO_APPROVAL`):** `PO-03` (`organization_id` vs `platform.tenants`), `PO-04` (split legacy rates vs unified `v4_contract_lines`), `PO-05` (Phase 2C deferral of `29` entities), plus `D11` (deletion tombstones) and `D12` (retention & legal holds). Formal register ratification of `PO-02` is recommended to reflect Dev DB state (`0013`–`0018`).
- **Permanent Invariant:** `public.correlation_links` MUST be preserved permanently (`PRESERVE_PERMANENTLY_DO_NOT_MODIFY`).
