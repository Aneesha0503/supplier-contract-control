# WP-30C Stage C6-A — Application Completeness & Hidden Dependency Assessment

**Work Package:** WP-30C — Stage C6-A: Legacy Retirement Readiness & Promotion Assessment  
**Date:** 2026-12-30  
**Completeness Verdict:** **`PARTIAL — COEXISTENCE COMPLETE, FULL CANONICAL CUTOVER PENDING WAVE 7B`**

---

## 1. Empirical Codebase Coverage Breakdown

| Layer | Total Assets | Aligned to Canonical 21-Domain Schemas | Still Dependent on `public.*` (`ODD-03` Coexistence) | Assessment |
|---|---:|---:|---:|---|
| **SQLAlchemy ORM Models** | `261` model classes (`15` files) | `14` core models (`v4_canonical_schemas.py`) | `247` models (`14` files on `Base`) | Core canonical ORM layer established in C5; remaining models still target `public.*`. |
| **API Routers (`backend/app/api/v1/`)** | `23` routers | `1` (`v4_domains.py` canonical endpoints) | `16` routers import legacy `Base` ORM models (`6` utility/auth/health routers) | Existing API behaviour 100% preserved, but legacy routers have not yet switched their queries to the 21 domain schemas. |
| **Services, Modules & Core (`app/{modules,services,core}`)** | `36` ORM-dependent files | `0` import `CanonicalV4Base` | `36` import legacy `Base` (`public.*`) ORM models | Hidden `public.*` dependencies remain across assurance, contracts, extraction, correlation, and orchestration services. |
| **Background Workers & Correlation** | `4` persistence files | `0` canonical-only (`app.current_tenant_id` GUC aligned) | `4` (`postgres_store.py`, `worker.py`, `correlation.py`, `postgres_repository.py`) | Tenant GUC (`app.current_tenant_id`), R-01 lease fencing, R-03 atomic DLQ, and idempotency are verified intact, but physical reads/writes still target `public.*` tables. |
| **Tenant Security & Privilege Policy** | `100%` runtime paths | `100%` (`app.current_tenant_id`, Modified Option A, `CANONICAL_21_DOMAIN_SCHEMAS`) | `0` remaining `app.current_org_id` or `set_rls_bypass` runtime call sites | **COMPLETE & VERIFIED** (`24/24` on PG `18.7` & `16.16`). |

---

## 2. Verification Against Stage C6-A Part 3 Criteria

1. **Do all critical business workflows use canonical V4 structures?**  
   **PARTIAL.** New canonical endpoints (`/api/v1/v4/domains/canonical/*`) and E2E canonical workflow tests (`test_c5_01`..`05`) execute natively against the 21 domain schemas. Legacy `/api/v1/*` UI/business workflows still execute against `public.*` under `ODD-03` coexistence.
2. **Is ORM and repository access complete for required entities?**  
   **PARTIAL.** `14` core entities are mapped in `CanonicalV4Base`; full replacement of legacy `public.*` repositories requires Wave 7B.
3. **Do APIs preserve existing behaviour?**  
   **YES.** Zero breaking changes; authentication, JWT, `/auth/me`, `/admin/organizations`, and Modified Option A `403` guard all pass on PG `18.7` and `16.16`.
4. **Do hidden dependencies remain on legacy `public.*` tables?**  
   **YES.** `248/248` `public.*` tables still have live references across `backend/app/`, including `16` API routers and `36` service/module/core files.
5. **Do background workers retain lease fencing, idempotency, and atomic DLQ behaviour?**  
   **YES.** Verified in `test_b1_reg_02` and `test_c5_06` under `scc_app` on both PG `18.7` and PG `16.16`.
6. **Are `R-01` and `R-03` safeguards intact?**  
   **YES.** Both safeguards remain active and both risks remain formally **`OPEN`**.
