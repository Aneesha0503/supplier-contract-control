# WP-30C Stage C6-A — Defect & Dependency Closure Assessment

**Work Package:** WP-30C — Stage C6-A: Legacy Retirement Readiness & Promotion Assessment  
**Assessment Mode:** **READ-ONLY (Zero DDL, zero code changes, zero DB writes, zero Git push)**  
**Repository Baseline:** `Aneesha0503/supplier-contract-control` (`main` @ `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`)  
**Date:** 2026-12-30  
**Overall Disposition Verdict:** **`CONDITIONAL HOLD`**

---

## 1. Stage C5 Outstanding Items — Evidence-Based Disposition Matrix

| Item ID | Category | Empirical Finding (Live Audit) | App / ORM / API / Worker / Tenant Impact | Blocks Legacy Retirement? | Blocks Additive Dev Promotion (`0002`–`0009` Coexistence)? | Disposition |
|---|---|---|---|---|---|---|
| **DEF-C5-01** | Test Harness Defect | Live scan of `backend/tests/*.py` found **6 test files** (expanded from the 4 noted in C5) hardcoding removed pre-`PO-07` revision `0012_ingestion_orchestration`: `test_correlation_persistence_pg_18b.py`, `test_persistent_correlation_atomicity_23br.py`, `test_privilege_parity_p1t13g.py`, `test_worker_correlation_handoff_boundary_23b.py`, `test_worker_fencing_and_atomic_dlq_23.py`, `test_worker_fencing_complete_persistence_23a.py`. | **App/ORM/API/Worker/Tenant runtime:** No runtime break (R-01/R-03/idempotency/privilege parity are verified live in `test_tenant_security_b1_tsec.py` + `test_stage_c5_v4_alignment.py`, `24/24` on PG `18.7` & `16.16`). **Test suite regression:** Blocks full-suite execution of legacy Task 18B/23/P1T13G test files. | **YES** (blocks full regression certification for Gate 4) | **CONDITION** (should be remediated before Dev DB promotion sign-off) | **OPEN — MUST FIX** (retarget disposable-DB fixture from `0012_ingestion_orchestration` to `0001_v4_baseline` → `head`) |
| **DEF-C5-02** *(Newly Identified in C6-A)* | Application Cutover Gap | `CanonicalV4Base` currently covers `14` core canonical tables (`v4_canonical_schemas.py`) while legacy `Base` still maps `247` `public.*` tables across `14` files; `16/23` API routers and `36` files in `app/{modules,services,core}` (including workers and correlation repo) still query `public.*`. | **App/ORM/API/Worker:** Directly prevents dropping any `public.*` table without breaking existing routes and workers. **Tenant isolation:** Intact (`app.current_tenant_id` enforced on both `public.*` and all 21 schemas). | **YES (HARD BLOCKER)** — fails Gates 2, 3, and 5 | **NO** for additive `ODD-03` coexistence promotion; **YES** for destructive cutover | **OPEN — REQUIRES WAVE 7B CUTOVER** |
| **DEP-C5-01** | Legacy Retirement (`ODD-03`) | `26` `LEGACY REVIEW` tables in `public.*` all still have `2`–`23` active code references; `16` hold live data (`178` rows); `public.organizations` is referenced by protected `public.correlation_links(organization_id)`. | Dropping any of the `26` tables now would break active ORM/API/worker code or violate FK integrity. | **YES (HARD BLOCKER)** | **NO** (under additive coexistence) | **HELD — `0/26` ELIGIBLE** |
| **DEP-C5-02** | Dev DB Promotion Governance | `supplier_contract_control` and `supplier_contract_control_test` remain untouched at `['0001_v4_baseline']` (`248` tables in `public`). | No runtime impact until promotion is authorized. | **N/A** | **YES (GOVERNANCE GATE)** — requires explicit PO authorization + fresh backup | **HELD FOR SEPARATE PO APPROVAL (`GATE-30C-06C6-PROMO`)** |
| **DEP-C5-03** | Risk Governance (`R-01`, `R-03`) | `R-01` (worker lease fencing) and `R-03` (atomic failed-job/DLQ) remain formally **`OPEN`**. Safeguards are verified intact on PG `18.7` & `16.16`. | Blocks live enterprise integration cutover and external connector activation. Does not block schema coexistence. | **NO** (for non-integration tables) / **YES** (for `ingestion_*` tables) | **NO** (provided external connectors stay disabled & `R-01`/`R-03` remain `OPEN`) | **OPEN — MAINTAIN SAFEGUARDS** |

---

## 2. Summary Conclusion (Part 1)

- **Zero defects were dismissed without evidence.** In fact, live repository inspection uncovered two critical precision findings:
  1. `DEF-C5-01` spans **`6` test files** (not 4), all referencing removed Alembic revision `0012_ingestion_orchestration`.
  2. `DEF-C5-02` (Wave 7B application cutover gap) is a **hard technical blocker** to legacy table retirement because `16/23` API routers, `36` service/module/core files, and `247` `Base` ORM models still target `public.*` under `ODD-03` coexistence.
- **No legacy table retirement may proceed** until `DEF-C5-01` and `DEF-C5-02` are closed.
