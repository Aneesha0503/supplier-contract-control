# WP-30B-03 — Final WP-30C Precondition Register

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30B-03 — Final Security Design Approval & PostgreSQL 16 Verification Readiness  
**Overall Verdict:** **`CONDITIONAL HOLD`** (Security Design Finalized; PG16 Live Execution Pending)  
**Date:** 2026-12-30

---

## 1. Precondition Gate Register for `WP-30C` Authorization

| Gate ID | Precondition Description | Current Status | Blocking `WP-30C`? | Closure Owner | Exact Evidence Required to Close |
|---|---|---|---|---|---|
| **GATE-30C-01** | Live verbatim execution of MockEnv SQL `000`–`007` (`06527b99`) on genuine disposable **PostgreSQL 16** (`ON_ERROR_STOP=1`) | **OPEN (`NOT VERIFIED`)** | **YES — HARD BLOCKER** | Antigravity / Operator (start Docker Desktop or authorize CI runner) | Live PG `16.x` `server_version`, 8/8 exit code `0`, SHA-256 hash match, container cleanup proof (`WP30B03_POSTGRESQL_16_EXECUTION_READINESS.md`) |
| **GATE-30C-02** | Zero-diff reconciliation of WP-30B 228-table specification against live PostgreSQL 18.7 catalog | **CLOSED (`VERIFIED`)** | No | Closed in `WP-30B-01` | `WP30B01_RECONCILIATION_REPORT.md` (`0` column diffs across 150 tables / 1,150 columns) |
| **GATE-30C-03** | PostgreSQL 16 vs. PostgreSQL 18.7 physical catalog parity verification | **OPEN (`NOT VERIFIED`)** | **YES — HARD BLOCKER** | Antigravity / Operator (immediately upon closing `GATE-30C-01`) | Parity diff showing `0` schema/table/column/FK/index/RLS/trigger discrepancies between PG16 and PG18.7 |
| **GATE-30C-04** | Final security design approval for `SEC-30B-01` (`platform.tenants` **Modified Option A** with dedicated non-superuser owner `scc_tenant_resolver_owner`) | **DESIGN APPROVED (READY FOR IMPLEMENTATION)** | No (Design Gate Closed; Implementation Awaits PO Go-Ahead) | Product Owner / ChatGPT Architecture Review | `WP30B03_TENANT_BOOTSTRAP_FINAL_SECURITY_DESIGN.md` & `WP30B03_AUTHENTICATION_COMPATIBILITY_REVIEW.md` |
| **GATE-30C-05** | Tenant security test specification (`TSEC-01`–`TSEC-15`) defined with explicit pass criteria and `DESIGNED_NOT_EXECUTED` tracking | **DESIGN APPROVED (EXECUTION REQUIRED IN WP-30C)** | No (Design Gate Closed; Must Pass 15/15 in `WP-30C` Disposable DB) | Antigravity (during `WP-30C` disposable DB phase) | `WP30B03_TENANT_SECURITY_TEST_READINESS.csv` (`15/15` tests defined; `0/15` executed yet) |
| **GATE-30C-06** | Explicit Product Owner implementation authorization for `WP-30C` (separate from design approval) | **OPEN (AWAITING PO SIGN-OFF)** | **YES — GOVERNANCE BLOCKER** | Product Owner | Written `WP-30C` go-ahead after `GATE-30C-01` & `GATE-30C-03` close |
| **GATE-30C-07** | Preservation of protected invariants (`public.correlation_links`, `public.audit_logs`, `public.alembic_version`, `R-01`, `R-03`, zero live dev DB mutation during design) | **VERIFIED INTACT** | Continuous Invariant | Antigravity | Clean `git diff --name-only`, `HEAD == d72ac22d`, zero live DB changes |

---

## 2. Exact Next Steps to Unlock `WP-30C`

1. **Start Docker Desktop** on the local workstation (or grant explicit approval to run a read-only GitHub Actions PG16 verification workflow).
2. **Execute `verify_mockenv_pg.py`** against `postgres:16-alpine` (takes ~15 seconds once Docker Desktop is running) to produce genuine live PostgreSQL 16 execution and PG16-vs-PG18 catalog parity evidence, closing **`GATE-30C-01`** and **`GATE-30C-03`**.
3. **Submit the closed gate evidence + WP-30B-03 security design package** to ChatGPT Architecture Review and the Product Owner for formal **`GATE-30C-06`** (`WP-30C` implementation authorization).
4. **Only after `WP-30C` authorization is granted:** Implement the unified 21-domain / 228-table physical baseline, `app.current_tenant_id` cutover (`ODD-01`), `scc_tenant_resolver_owner` + `platform.resolve_*` functions (Modified Option A), `auth.py` / `security.py` / `database.py` updates, and pass all `15/15` `TSEC-01`–`TSEC-15` tests on disposable PostgreSQL.
