# SCC Current Task

**Last Updated:** 2026-12-30  
**Workflow State:** `TASK_27A_COMPLETE_APPROVE_WITH_CONDITIONS_AWAITING_WP_27B_GO_AHEAD` *(Strictly read-only V4 architecture conformance audit and full-application alignment plan completed; 26 deliverables published under `docs/architecture/task_27a/`; zero application code, ORM, migration, or database changes)*

---

## 1. Just Completed — SCC Task 27A (Complete V4 Architecture Conformance & Full Application Alignment Plan)

- **Executive Assessment:** `docs/architecture/task_27a/SCC_TASK_27A_EXECUTIVE_ASSESSMENT.md` (answers all 17 executive questions; recommendation: **`APPROVE WITH CONDITIONS`**).
- **Deliverables Published (`26` files):** `15` machine-readable CSV matrices/crosswalks + `11` architecture/roadmap Markdown reports under `docs/architecture/task_27a/`.
- **Key Verified Findings:**
  - `225` canonical V4 entities: `11` `COMPLETE` (`4.9%`), `34` `PARTIAL` (`15.1%`), `49` `LEGACY_REUSE` (`21.8%`), `98` `MISSING` (`43.6%`), `4` `BLOCKED` (`1.8%`), `29` `DEFERRED` (`12.9%`).
  - Dev DB `supplier_contract_control` verified read-only at `0018_v4_global_auto_eam_trade` (`118` public tables, `110` RLS policies / `0` unforced, `31` triggers, `468` FKs).
  - Top immediate gaps: missing granular RBAC/SoD/`audit_logs` on all `36` `/api/v1/v4/*` endpoints (`SEC-02`/`SEC-05`/`SEC-10`), residual `InMemoryEvaluationRepository` in `supplier_assurance_eval.py` (`SCH-GAP-10`), `commercial` domain at `0%`, and `17` legacy UI screens still calling legacy APIs.
  - Non-negotiable invariant enforced: `public.correlation_links` locked as `PRESERVE_PERMANENTLY_DO_NOT_MODIFY`.

---

## 2. Recommended Execution Sequence (From Task 27A Roadmap)

| Priority | Work Package | Schema Migration? | Governance Gate | Scope |
|---:|---|:---:|---|---|
| **1 (Immediate)** | **`WP-27B`** | **NO** | **None (Ready Now)** | Add granular `require_permission()`, SoD guards, and `audit_logs` emission to all `36` `/api/v1/v4/*` endpoints + automated security tests. |
| **2 (Immediate)** | **`WP-27C`** | **NO** | **None (Ready Now)** | Replace `InMemoryEvaluationRepository` in `supplier_assurance_eval.py` with PostgreSQL repository on `0017` `v4_evaluation_runs`/`v4_findings`/`v4_assurance_cases`; wire C01 E2E. |
| **3** | **`WP-27D`** | **YES (`0019`)** | `PO-03`, `PO-04` | Implement `commercial` domain (`6` core entities: rebates, escalations, tooling amortization, penalties, surcharges). |
| **4** | **`WP-28A`** | **YES (`0020`)** | `PO-04` | `procurement` bridge (`contract_line_id` + 5 entities), `quality` (5), `evidence` bundles/assessments (5, preserving `correlation_links`), `identity_merge_events`. |
| **5** | **`WP-28B` / `WP-28C` / `WP-28D` / `WP-29A` / `WP-29B`** | `0021`–`0023+` | `D11`, `D12`, `PO-05`, `R-01`/`R-03` | Webhooks/tombstones/retention, unified 7-capability V4 frontend (retiring mock fallbacks), monitoring/analytics, 6-gate legacy retirement, Phase 2C Global Automotive. |
