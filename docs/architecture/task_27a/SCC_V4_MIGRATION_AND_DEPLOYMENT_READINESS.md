# SCC Task 27A — Migration, Testing & Deployment Readiness Report

**Document ID:** `SCC-27A-OPS`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSVs:** [SCC_V4_SECURITY_AND_GOVERNANCE_GAP_REGISTER.csv](SCC_V4_SECURITY_AND_GOVERNANCE_GAP_REGISTER.csv), [SCC_V4_TEST_COVERAGE_MATRIX.csv](SCC_V4_TEST_COVERAGE_MATRIX.csv)

---

## 1. Verified Database & Migration Chain Posture (`0001` → `0018`)

Read-only inspection of `supplier_contract_control` and `backend/alembic/versions/` confirmed:
- **Alembic Head:** Single linear head `0018_v4_global_auto_eam_trade` (verified via `alembic heads`).
- **Physical Table Count:** `118` public tables (`67` legacy + `50` `v4_*` + `1` `alembic_version`).
- **Row-Level Security:** `110` PostgreSQL RLS policies active; **`0` unforced RLS tables**.
- **Referential & Trigger Integrity:** `468` foreign keys and `31` triggers (including append-only immutability triggers on audit/extraction/contract-knowledge/ingestion-audit/correlation/FX tables).
- **Governance Note on `0013`–`0018`:** Migrations `0013` through `0018` were applied to the local development database `supplier_contract_control` during the PO-directed V4 Waves 1–5. Formal `PO-02` register ratification is recommended to align governance records with actual Dev DB state; `PO-03`, `PO-04`, `PO-05` remain `PENDING_PO_APPROVAL` and `R-01`/`R-03` remain formally `OPEN` (`READY_FOR_CLOSURE_REVIEW`).

---

## 2. Exact Test Execution Record (Executed vs. Not Executed)

### A. Tests Actually Executed During Task 27A (Read-Only, Non-Mutating)
| Suite / Check | Command | Result | Duration |
|---|---|---|---|
| Frontend Vitest Suite | `npx vitest run` | **`12` test files / `59 / 59 PASSED`** | `2.70s` |
| Alembic Single-Head Verification | `alembic heads` | **`0018_v4_global_auto_eam_trade (head)` (PASS)** | `<1s` |
| Backend Non-DB Unit Tests (Correlation + Ingestion) | `pytest tests/test_evidence_correlation_p1t10.py tests/test_ingestion_orchestration_p1t12.py -k "not disposable_postgres" -v` | **`10 / 10 PASSED`** (`1` deselected) | `1.10s` |
| Read-Only PostgreSQL Catalog Inspection | `SELECT` against `pg_tables`, `pg_policies`, `pg_trigger`, `pg_constraint`, `alembic_version` | **`118` tables, `110` RLS (`0` unforced), `31` triggers, `468` FKs, head `0018`** | `<1s` |

### B. Previously Executed Verification (NOT Re-Run in Task 27A)
- **Wave 5 Disposable PostgreSQL Suite (Commit `4b07a08`):** `11 / 11 PASSED` across Waves 1–5 V4 migration and API tests.
- **Task 23B-R Backend Regression Suite (Commit `2e4c800`):** `52 / 52 PASSED` across 12 backend suites on disposable PG.

### C. Intentionally NOT Executed in Task 27A (Strict Read-Only Boundary)
- Full `39`-file backend pytest suite (includes disposable DB creation/teardown).
- Fresh-DB `0001` → `0018` upgrade/downgrade parity run (scheduled for `WP-27B` / `WP-29A`).
- Live browser E2E mutations or live source-system ingestion calls.

---

## 3. Critical Security & Deployment Blockers Before Production / Live Ingestion

| Blocker ID | Severity | Description | Required Before |
|---|---|---|---|
| `SEC-02` | **CRITICAL** | All `36` `/api/v1/v4/*` endpoints lack granular `require_permission()` RBAC enforcement. | Any multi-user / staging deployment (`WP-27B`) |
| `SEC-05` | **CRITICAL** | V4 identity merges, sanctions overrides, and case closures lack SoD maker-checker checks. | Any multi-user / staging deployment (`WP-27B`) |
| `SEC-10` | **HIGH** | V4 write endpoints do not emit immutable rows to `audit_logs`. | Any staging / audit-ready deployment (`WP-27B`) |
| `SCH-GAP-10` | **HIGH** | `supplier_assurance_eval.py` uses `InMemoryEvaluationRepository` (data lost on restart). | C01 / Assurance production readiness (`WP-27C`) |
| `R-01` / `R-03` | **HIGH** | Formal risk-governance closure still `OPEN` (`READY_FOR_CLOSURE_REVIEW`). | Live customer source ingestion |
| `OPS-PARITY` | **MEDIUM** | Automated CI verification of fresh `0001`→`0018` upgrade, `scc_app` privilege parity, and downgrade safety. | Release gate (`WP-29A`) |

---

## 4. Deployment Readiness Verdict

- **Local Development / Architecture Demo:** **READY** (live backend on `:8001`, Vite frontend on `:5173`, `59/59` Vitest green, `0018` single head).
- **Staging / Multi-User UAT:** **NOT READY** until **`WP-27B`** (V4 RBAC/SoD/audit) and **`WP-27C`** (PostgreSQL evaluation persistence) are completed.
- **Production / Live Customer Ingestion:** **NOT READY** until **`WP-27B`** through **`WP-29A`** complete, `R-01`/`R-03` are formally closed, and `PO-03`/`PO-04`/`D11`/`D12` gates are approved.
