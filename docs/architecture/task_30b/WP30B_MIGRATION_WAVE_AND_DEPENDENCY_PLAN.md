# WP-30B — Migration Wave & Dependency Plan (`WP-30C` Roadmap)

**Document ID:** `WP30B-WAVES`
**Execution Status:** **SPECIFICATION ONLY — ZERO DDL OR CODE EXECUTED IN WP-30B.** Every wave below requires separate explicit Product Owner authorization before execution.

---

## 1. Dependency-Ordered Implementation Waves

```mermaid
flowchart TD
    W0["Pre-Wave Gate<br/>Live PG16 CI Verification of MockEnv 000-007 + Verified pg_dump -Fc Backup"]
    W1["Wave 1: Foundation & Tenant Root<br/>pgcrypto/btree_gist + 21 schemas + platform.tenants + 1:1 public.organizations sync + app.current_tenant_id"]
    W2["Wave 2: Shared 13 Domains Physical Adoption<br/>Adopt MockEnv 001-006 DDL verbatim (149 tables, 345 FKs, 148 forced RLS) + 7 semantic mismatch resolutions"]
    W3["Wave 3: Protected Objects & Audit Binding<br/>Verify public.correlation_links untouched + public.audit_logs preserved + RLS bound to app.current_tenant_id"]
    W4["Wave 4: 8 SCC-Owned Domain Schemas (76 Entities)<br/>Move/align 34 bespoke SCC-owned tables into integration..analytics schemas + re-point FKs to 13 shared schemas"]
    W5["Wave 5: Dedicated Deepening Wave (ODD-07)<br/>Replace all 42 SCC-owned generic-envelope tables with bespoke typed columns + backfill from attributes_json"]
    W6["Wave 6: Application, Worker, API & UI Alignment<br/>Update 31 Python GUC call sites, ORM __table_args__, db_privileges (schema,table), workers, routers & frontend"]
    W7["Wave 7: Legacy Coexistence & 6-Gate Retirement (ODD-03)<br/>Retire 26 LEGACY REVIEW tables ONLY after all 6 gates pass (NEVER touch correlation_links or audit_logs)"]

    W0 --> W1 --> W2 --> W3 --> W4 --> W5 --> W6 --> W7
```

---

## 2. Wave-by-Wave Preconditions, Verification & Rollback Strategy

| Wave | Scope | Hard Dependencies | Verification Gate (Disposable PG First) | Rollback & Recovery Strategy |
|---|---|---|---|---|
| **Pre-Wave** | Live `postgres:16-alpine` verification of MockEnv `000`–`007` + verified `pg_dump -Fc` backup of Dev DB | Docker/CI PG16 runner | `8/8` MockEnv SQL exit `0` on PG16 AND PG18; `pg_restore --list` verified | N/A (read-only) |
| **Wave 1** | Extensions (`pgcrypto`, `btree_gist`), `21` schemas, `platform.tenants`, 1:1 `public.organizations` trigger, `public.app_current_tenant_id()` | Pre-Wave + PO auth for `WP-30C` | 1:1 tenant/org sync test + fail-closed RLS check | Restore `pg_dump -Fc` backup |
| **Wave 2** | Adopt all `149` shared tables across `13` schemas (`001`–`006` two-pass DDL: tables first, deferred FKs second) + `7` semantic resolutions | Wave 1 | Live catalog matches MockEnv `149` tables, `345` FKs, `148` forced RLS | Restore `pg_dump -Fc` backup |
| **Wave 3** | Bind `public.correlation_links` & `public.audit_logs` RLS to `app.current_tenant_id` without altering columns | Wave 2 | Assert `0` column/constraint diffs on `correlation_links` & `audit_logs`; SoD & append-only triggers pass | Restore `pg_dump -Fc` backup |
| **Wave 4** | Place `34` bespoke SCC-owned tables into `integration..analytics` schemas; re-point FKs to `13` shared schemas | Wave 3 | `0009` extraction, `0010` contract knowledge, `0012` R-01/R-03 queue, `0013` correlation PG tests pass | Restore `pg_dump -Fc` backup |
| **Wave 5** | Deepen all `42` SCC-owned generic-envelope tables per [WP30B_42_GENERIC_ENVELOPE_DEEPENING_SPECIFICATION.csv](WP30B_42_GENERIC_ENVELOPE_DEEPENING_SPECIFICATION.csv) (`ODD-07`) | Wave 4 | `0` row loss on `attributes_json` backfill; `C02`/`C05`/`P02`/`Q02` rules & `WP-27B` RBAC/SoD tests pass | Restore `pg_dump -Fc` backup |
| **Wave 6** | Update `31` Python GUC call sites (`app.current_tenant_id`), ORM `schema=` args, `db_privileges.py` `(schema, table)` parity, frontend clients | Wave 5 | Full backend pytest regression + `59/59` Vitest + `tsc -b && vite build` green | Git revert + restore backup |
| **Wave 7** | Controlled 6-gate retirement of `26` `LEGACY REVIEW` tables (`ODD-03` Option A) | Wave 6 + all 6 gates + separate PO retirement sign-off | Zero consumers, deprecation window `0` hits, parity tests `100%`, verified cold archive | Restore verified cold archive |
