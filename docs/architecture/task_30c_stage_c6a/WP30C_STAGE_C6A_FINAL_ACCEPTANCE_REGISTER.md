# WP-30C Stage C6-A — Final Acceptance & Gate Register

**Work Package:** WP-30C — Stage C6-A: Legacy Retirement Readiness & Promotion Assessment  
**Date:** 2026-12-30  
**Final Verdict:** **`CONDITIONAL HOLD`**

---

## 1. Explicit Final Verdict Checklist

| Assessment Question | Evidence-Based Answer |
|---|---|
| **Overall Stage C6-A Verdict** | **`CONDITIONAL HOLD`** |
| **Do all six legacy retirement gates pass?** | **NO (`0` of `6` pass).** Gates 1 & 4 are partial/fail; Gates 2, 3, 5, and 6 fail. |
| **Which legacy tables are eligible for retirement?** | **`0` of `26` `LEGACY REVIEW` tables.** (`public.organizations` is permanently constrained by `public.correlation_links(organization_id)` FK; the remaining `25` have active code/API/worker/data dependencies; `public.correlation_links`, `public.audit_logs`, and `public.alembic_version` are permanently excluded.) |
| **Which defects or dependencies remain?** | `DEF-C5-01` (`6` legacy test files hardcoding removed revision `0012_ingestion_orchestration`), `DEF-C5-02` (Wave 7B cutover gap: `16/23` API routers, `36` service/module/core files, `247` `Base` ORM models still target `public.*`), `DEP-C5-01` (`ODD-03` coexistence), `DEP-C5-02` (Dev DB promotion gate), `DEP-C5-03` (`R-01` & `R-03` formally `OPEN`). |
| **Is sandbox legacy table retirement ready?** | **NO (`BLOCKED`).** Requires Wave 7B application cutover + passing all 6 `ODD-03` gates first. |
| **Is development database (`supplier_contract_control`) promotion ready?** | **Additive coexistence promotion (`0001` → `0009`, zero legacy drops): READY WITH CONDITIONS** (fix `DEF-C5-01`, fresh verified `pg_dump -Fc` backup, explicit PO approval). **Destructive promotion (with legacy drops): NOT READY (`BLOCKED`).** |
| **What separate Product Owner authorizations remain necessary?** | 1. **`GATE-30C-06C5B` (Optional/Recommended):** Authorize `DEF-C5-01` (`6` test files) remediation and/or **Wave 7B** full application cutover off `public.*`.<br/>2. **`GATE-30C-06C6-PROMO`:** Separate explicit PO authorization for additive coexistence promotion (`0002`–`0009`) to `supplier_contract_control`.<br/>3. **`GATE-30C-06C6-RETIRE`:** Separate explicit PO authorization for legacy table retirement (held until all 6 `ODD-03` gates pass).<br/>4. **`GATE-30C-06C6-GIT`:** Separate explicit PO authorization to commit and push WP-30C migrations, code, and reports to GitHub `origin/main`. |

---

## 2. Updated Programme Gate Register

| Gate ID | Description | Status | Evidence Reference |
|---|---|---|---|
| **GATE-30C-01..05** | PG16/PG18 parity, Modified Option A design & `15/15` TSEC suite | **CLOSED (`PASS`)** | `task_30b04/`, `task_30c_stage_b1/` |
| **GATE-30C-06A / B0 / B1 / B1-SP** | Stage A preflight, Stage B0 backup/sandbox, Stage B1 tenant-root security, `0002b` search_path | **CLOSED (`PASS`)** | `task_30c_stage_{a,b0,b1,c1}/` |
| **GATE-30C-06C1 / C2 / C3 / C4 / C5** | Stages C1–C4 (21 schemas / 228 canonical tables / 315 typed cols) & Stage C5 core alignment (`24/24` PG18 & PG16) | **CLOSED (`PASS`)** | `task_30c_stage_{c1,c2,c3,c4,c5}/` |
| **GATE-30C-06C6A** | **Stage C6-A: Legacy Retirement Readiness & Promotion Assessment** | **COMPLETED (`CONDITIONAL HOLD`)** | `docs/architecture/task_30c_stage_c6a/` |
| **GATE-30C-06C6-PROMO** | Additive coexistence promotion (`0002`–`0009`, zero legacy drops) to `supplier_contract_control` | **OPEN — REQUIRES `DEF-C5-01` FIX + FRESH BACKUP + SEPARATE PO APPROVAL** | Held |
| **GATE-30C-06C6-RETIRE** | 6-Gate legacy table retirement (`25` candidate tables; `organizations`, `correlation_links`, `audit_logs`, `alembic_version` excluded) | **BLOCKED — REQUIRES WAVE 7B + ALL 6 `ODD-03` GATES + SEPARATE PO APPROVAL** | Held |
| **GATE-30C-07** | Protected invariants (`public.correlation_links`, `public.audit_logs`, `supplier_contract_control`, `supplier_contract_control_test`, `R-01`/`R-03` `OPEN`, zero Git push) | **VERIFIED INTACT** | Continuous Invariant |
