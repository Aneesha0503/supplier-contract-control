# SCC Task 27A — Full V4 Application Implementation Roadmap

**Document ID:** `SCC-27A-MAP-PLAN`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSVs:** [SCC_V4_IMPLEMENTATION_WORK_PACKAGE_REGISTER.csv](SCC_V4_IMPLEMENTATION_WORK_PACKAGE_REGISTER.csv), [SCC_V4_DECISION_DEPENDENCY_REGISTER.csv](SCC_V4_DECISION_DEPENDENCY_REGISTER.csv)

---

## 1. Execution Groups (A–E) & Dependency Ordering

The full transition from hybrid SCC (`45 / 225` V4-native entities) to a **single V4-native enterprise platform** is organized into **9 dependency-ordered Work Packages (`WP-27B` through `WP-29B`)** across **5 governance groups (A–E)**.

```mermaid
flowchart TD
    A1["Group A: WP-27B (IMMEDIATE — Zero Migration)<br/>V4 API RBAC + SoD + audit_logs on 36 endpoints"]
    A2["Group A: WP-27C (IMMEDIATE — Zero Migration)<br/>Retire InMemoryEvaluationRepository -> 0017 v4_evaluation_runs/v4_findings + C01 E2E"]
    G1{"PO Gate: PO-03 + PO-04"}
    B1["Group B: WP-27D (Migration 0019)<br/>Commercial Domain (6 core entities: rebates, escalations, tooling, penalties)"]
    B2["Group B: WP-28A (Migration 0020)<br/>Procurement bridge + Quality (5) + Evidence bundles (5, preserving correlation_links) + identity_merge_events"]
    G2{"PO Gate: D11 + D12"}
    C1["Group C: WP-28B (Migration 0021)<br/>Webhooks, Deletion Tombstones, Retention/Legal Holds, Obligation Extensions"]
    D1["Group D: WP-28C (Frontend & API Unification)<br/>Unified 7-Capability V4 UI, retire mock fallbacks, migrate 17 legacy screens"]
    D2["Group D: WP-28D (Migration 0022)<br/>Monitoring Runners, Obligation Clocks, Configuration & Analytics Cubes"]
    E1["Group E: WP-29A (Hardening & Controlled Retirement)<br/>Full 0001->0022 CI Parity, 6-Gate Legacy Retirement, R-01/R-03 Closure Verification"]
    G3{"PO Gate: PO-05 (Phase 2C)"}
    E2["Group E: WP-29B (Migration 0023+)<br/>29 Deferred Global Automotive Entities (Trade, Risk, Supplier, Commercial, Quality)"]

    A1 --> A2
    A1 --> G1
    A2 --> D1
    G1 --> B1
    B1 --> B2
    B2 --> D1
    B2 --> G2
    G2 --> C1
    C1 --> D2
    D1 --> E1
    D2 --> E1
    E1 --> G3
    G3 --> E2
```

---

## 2. Work Package Register Summary

| Group | Work Package | Migration? | PO Gates Required | Scope & Primary Value Delivered |
|---|---|---|---|---|
| **A — Immediate (Zero-Migration)** | **`WP-27B`** *(Recommended Next)* | **NO** | **None** | Add `require_permission()`, SoD guards, and transactional `audit_logs` to all `36` `/api/v1/v4/*` endpoints + RBAC/SoD/audit pytest suite. Closes `SEC-02`, `SEC-05`, `SEC-10`. |
| **A — Immediate (Zero-Migration)** | **`WP-27C`** | **NO** | **None** | Replace `InMemoryEvaluationRepository` in `supplier_assurance_eval.py` with PostgreSQL repository on `0017` `v4_evaluation_runs`/`v4_findings`/`v4_assurance_cases`; wire C01 E2E. Closes `SCH-GAP-10`. |
| **B — Core Domain Schema** | **`WP-27D`** | **YES (`0019`)** | `PO-03`, `PO-04` | Implement `commercial` domain (`6` core entities: escalations, volume rebates, rebate accruals, tooling amortizations, penalties, surcharges) + APIs + tests. Unblocks `C02`, `C05`, `P02`. |
| **B — Core Domain Schema** | **`WP-28A`** | **YES (`0020`)** | `PO-04` | Add `contract_line_id` bridge + `5` `procurement` entities, `5` `quality` entities, `5` `evidence` entities (reading preserved `correlation_links`), and `identity_merge_events`. Unblocks `P01`, `Q01`, `Q02`. |
| **C — Governance & Integration** | **`WP-28B`** | **YES (`0021`)** | `D11`, `D12` | Implement V4 webhooks, `v4_source_deletion_tombstones`, `v4_retention_policies`, `v4_legal_holds`, and obligation lifecycle extensions. |
| **D — Product & UI Unification** | **`WP-28C`** | **NO** | None (depends on `WP-27C`/`WP-28A`) | Unify frontend around 7 SCC Capabilities on `/api/v1/v4/*`; migrate `17` legacy pages; remove `goodsAssuranceApi.ts` mock fallback, `aiMockEngine.ts`, and static monitoring metrics. |
| **D — Product & UI Unification** | **`WP-28D`** | **YES (`0022`)** | `PO-03` | Implement continuous monitoring runners, obligation deadline clocks, tolerance matrices (`configuration`), and spend/leakage analytics cubes (`analytics`). |
| **E — Retirement & Phase 2C** | **`WP-29A`** | **Optional (Gate 6)** | `R-01`, `R-03`, Gate 6 | Fresh-DB `0001`→`0022` upgrade/downgrade parity CI, 6-gate retirement of overlapping legacy routes/tables (permanently preserving `correlation_links` & `audit_logs`), production UAT readiness. |
| **E — Retirement & Phase 2C** | **`WP-29B`** | **YES (`0023+`)** | `PO-05` | Implement the `29` deferred Global Automotive Phase 2C entities (`trade`, `risk`, `supplier`, `commercial`, `quality`). |

---

## 3. Immediate Next Action Recommendation

Authorize **`WP-27B`** immediately as the next implementation task:
- Requires **zero database migrations** and **zero pending PO schema decisions**.
- Immediately closes the three highest-severity security gaps (`SEC-02`, `SEC-05`, `SEC-10`) across all `36` live `/api/v1/v4/*` endpoints.
- In parallel, submit the decision pack (`PO-03`, `PO-04`, `PO-05`, `D11`, `D12`, `PO-02` ratification, and `R-01`/`R-03` formal closure) to the Product Owner so `WP-27D` is unblocked as soon as `WP-27B` and `WP-27C` complete.
