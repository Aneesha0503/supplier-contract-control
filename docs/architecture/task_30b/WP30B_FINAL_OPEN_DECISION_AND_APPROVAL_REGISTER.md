# WP-30B — Final Open Decision & Approval Register

**Document ID:** `WP30B-APPROVALS`
**Date:** 2026-12-30
**WP-30B Verdict:** **`PASS WITH CONDITIONS`**

---

## 1. Decisions Resolved in WP-30B (Approved by Product Owner)

| ID | Decision | Approved Resolution |
|---|---|---|
| `ODD-01` | Tenant GUC | **APPROVED OPTION A:** Clean single cutover to `app.current_tenant_id` (no permanent dual-GUC) |
| `ODD-02` | SCC-Owned Schemas | **APPROVED OPTION A:** `8` separate domain-qualified schemas (`integration`..`analytics`) -> `21` domain schemas total |
| `ODD-03` | Legacy Table Coexistence | **APPROVED OPTION A:** Temporary coexistence during waves; retirement requires all `6` gates |
| `ODD-04` | Audit Boundary | **APPROVED OPTION A:** Keep BOTH `platform.audit_events` AND protected 16-column `public.audit_logs` |
| `ODD-05` | Seven Semantic Mismatches | **APPROVED:** Explicit resolutions documented in `WP30B_SEVEN_SEMANTIC_MISMATCH_RESOLUTION.md` (extraction runs kept separate from classifications) |
| `ODD-06` | Tenant Root | **APPROVED:** `platform.tenants(id)` authoritative root + strict 1:1 `public.organizations(id)` sync preserving `public.correlation_links` |
| `ODD-07` | 42 Generic-Envelope Tables | **APPROVED:** Full target design specified now (`WP30B_42_GENERIC_ENVELOPE_DEEPENING_SPECIFICATION.csv`); physical deepening executed in dedicated Wave 5 |
| `ODD-08` | Disposable PG Verification | **APPROVED & EXECUTED:** PG 18.7 **`PASS (8/8 files)`**; PG 16 **`NOT VERIFIED`** locally (Docker daemon offline) |
| `ODD-09` | Git Commit/Push of WP-30A/30B Reports | **NOT APPROVED:** Zero commits or pushes performed |

---

## 2. Remaining Open Gates Before Starting `WP-30C`

| Gate ID | Item | Status | Required Action / Owner |
|---|---|---|---|
| **`GATE-30C-01`** | **Live PostgreSQL 16 (`postgres:16-alpine`) Execution of MockEnv `000`–`007`** | `OPEN (Docker offline locally)` | Start Docker Desktop (or run in GitHub Actions CI) and execute `verify_mockenv_pg.py` against `postgres:16-alpine` to lift PG16 `NOT VERIFIED` status before Wave 1. |
| **`GATE-30C-02`** | **Explicit Product Owner Authorization to Start `WP-30C` (Waves 1–6)** | `PENDING_PO_APPROVAL` | Explicit written approval authorizing SCC schema/ORM/code/baseline cutover onto the unified 21-domain V4 physical schema. |
| **`GATE-30C-03`** | **Explicit Authorization to Commit & Push `docs/architecture/task_30a/` and `docs/architecture/task_30b/`** | `PENDING_PO_APPROVAL` | Separate approval required if reports should be synced to `origin/main` for ChatGPT review. |
| **`GATE-30C-04`** | **Formal Risk Closure of `R-01` & `R-03`** | `OPEN (READY_FOR_CLOSURE_REVIEW)` | Required prior to enabling live customer source ingestion (not a blocker for `WP-30C` schema adoption). |
| **`GATE-30C-05`** | **Wave 7 Legacy Retirement Sign-Off (6-Gate Protocol)** | `DEFERRED TO POST-WAVE-6` | Separate approval required only after all `6` retirement gates pass for the `26` `LEGACY REVIEW` tables. |
