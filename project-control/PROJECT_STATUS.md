# SCC Project Status

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch / Baseline:** `main` — Original code baseline `ad71a97` | V4 Waves 1–5 `20e8ae6`..`c0e1108` | Task 27A Conformance Plan `f63fab9` | Task 27B Design `22cac78` | **Single V4 Baseline (`PO-07`) & Hardening (this push)**  
**Last Updated:** 2026-12-30  
**Maintained By:** Antigravity (Execution & Engineering) | Reviewed By: ChatGPT (Architecture & Planning) | Governed By: Human Product Owner

---

## 1. Current Phase & Focus

- **Current Phase:** **`WP-29A` Read-Only Physical Schema Parity Assessment (`MockEnv_SCC` vs. `SCC`) Complete (`CONDITIONAL HOLD`)** — 10 deliverables published under `docs/architecture/task_29a/`. Awaiting explicit Product Owner approval on `PO-03`, `PO-04`, and `PO-08` before starting `WP-29B` (dual-GUC tenant bridge + bespoke column alignment replacing SCC's `88` generic-envelope shared tables).
- **Current Application State:** **V4-Complete Canonical Schema & Backend Foundation** (`247` application tables + `alembic_version` = `248` public tables covering **100% of all 21 V4 domains / 225 canonical entities**; `240` forced RLS tables / `0` unforced; `6` RBAC-hardened, audit-logged V4 FastAPI routers under `/api/v1/v4/*`; `PostgresV4EvaluationRepository` replacing `InMemoryEvaluationRepository`; `public.correlation_links` & `public.audit_logs` permanently preserved).
- **Next Recommended Polish:** Frontend screen-by-screen unification onto `/api/v1/v4/*` and live domain explorer workbenches (`WP-28C`).

---

## 2. Environment & Database Baseline (Reconciled)

| Component | Current State | Notes |
|---|---|---|
| **Git Repository (`origin/main`)** | Synced via `PO-06`; `azure/main` untouched | Historical migrations `0001`–`0018` preserved in Git history at `22cac78` |
| **Alembic Code Head** | `0001_v4_baseline` (**1 single file**, single head) | PG16 + PG18 compatible (`SET transaction_timeout` removed); guarded `downgrade()` |
| **Primary SCC App DB (`supplier_contract_control`)** | **`0001_v4_baseline`** (comprehensive catalog parity verified) | `117` app tables + `alembic_version`, `110` forced RLS (`0` unforced), `17` functions, `16` triggers, `0` `scc_app` grant mismatches, `correlation_links` intact |
| **Automated Test DB (`supplier_contract_control_test`)** | **`0001_v4_baseline`** (comprehensive catalog parity verified) | Isolated test DB used by pytest |
| **Synthetic Source DBs (`docker-compose.yml`)** | `apex_erp`, `apex_dms`, `apex_qms`, `apex_mail` | Separate mock source-system databases (distinct from SCC's single primary application DB) |
| **Latest Verified Test Runs** | Green | WP-27B V4 security suite (`test_v4_rbac_sod_audit_wp27b.py`): **`2/2 PASSED`**; Disposable PG baseline parity test (`test_single_v4_baseline_parity.py`): **`1/1 PASSED`**; Frontend Vitest: **`12` files / `59/59 PASSED`** |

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
- **Product Owner Decisions (`PENDING_PO_APPROVAL`):** `PO-03` (`organization_id` vs `platform.tenants`), `PO-04` (split legacy rates vs unified `v4_contract_lines`), `PO-05` (Phase 2C deferral of `29` entities), plus `D11` (deletion tombstones) and `D12` (retention & legal holds). `PO-02` is superseded by `PO-07` (`0001_v4_baseline` includes `0013` correlation persistence).
- **Permanent Invariant:** `public.correlation_links` MUST be preserved permanently (`PRESERVE_PERMANENTLY_DO_NOT_MODIFY`).
