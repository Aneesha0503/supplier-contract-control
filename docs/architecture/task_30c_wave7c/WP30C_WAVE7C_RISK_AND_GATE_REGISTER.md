# WP-30C Wave 7C — Updated Risk & Gate Register (Deliverable 10)

**Work Package:** WP-30C — Wave 7C: Legacy Dependency Migration & Safety Assessment  
**Assessment Verdict:** **`READY FOR PRODUCT OWNER AUTHORIZATION (SUB-WAVE 7C-1 FIRST)`**  
**Date:** 2026-12-31

---

## 1. Risk Register Status

| Risk / Defect ID | Current Status | Evidence & Closure Gate |
|---|---|---|
| **`R-01`** (Stale Worker Lease Fencing) | **OPEN (`READY_FOR_CLOSURE_REVIEW` on `public.*`)** | Safeguards intact (`23/23` PG `18.7` & `16.16`). Must remain **OPEN** until verified against `integration.*` in Sub-Wave 7C-4 + formal risk-governance sign-off. |
| **`R-03`** (Atomic Failed-Job & DLQ Rollback) | **OPEN (`READY_FOR_CLOSURE_REVIEW` on `public.*`)** | Safeguards intact (`100%` PG `18.7` & `16.16`). Must remain **OPEN** until verified against `integration.*` in Sub-Wave 7C-4 + formal risk-governance sign-off. |
| **`DEF-C5-02`** (Legacy `public.*` Runtime Dependencies) | **OPEN (`15` routers / `32` service-module-core files)** | Addressed incrementally via Sub-Waves `7C-1` (`7` files) → `7C-2` (`10` files) → `7C-3` (`9` files) → `7C-4` (`16` files). `3` core files (`audit.py`, `database.py`, `security.py`) + `auth.py` retained in protected coexistence. |
| **`DEF-W7B-01`** (`3` Historical Pre-`PO-07` Test Files) | **OPEN (LOW — TEST HYGIENE)** | Scheduled for closure in Sub-Wave `7C-3`. |

---

## 2. Programme Gate Register

| Gate ID | Description | Status |
|---|---|---|
| **GATE-30C-01..06C6-PROMO, Wave 7B** | Canonical 21-domain schema (`0001`–`0009`), Dev DB promotion (`PASS`), Wave 7B (`PASS WITH CONDITIONS`), published to `origin/main` (`ade1cdf2`) | **COMPLETED** |
| **WP-30C Wave 7C Assessment** | Baseline reconciliation, `DEF-C5-02` AST matrix (`15` routers / `32` modules), R-01/R-03 assessment, 4-stage migration/test/rollback plan | **COMPLETED (READ-ONLY)** |
| **GATE-30C-WAVE7C-IMPL** | **Authorize Wave 7C Implementation** (recommended incremental approval: start with **Sub-Wave 7C-1**) | **OPEN — AWAITING SEPARATE PRODUCT OWNER APPROVAL** |
| **GATE-30C-06C6-RETIRE** | 6-Gate legacy table retirement (`ODD-03`) | **BLOCKED — HELD UNTIL WAVE 7C COMPLETE & ALL 6 GATES PASS** |
| **GATE-30C-07** | Protected invariants (`public.correlation_links`, `public.audit_logs`, `248` `public.*` tables, `supplier_contract_control_test` untouched, `R-01`/`R-03` `OPEN`, zero Git push) | **VERIFIED INTACT** |
