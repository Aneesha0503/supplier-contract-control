# WP-30A — Migration & Compatibility Risk Register

**Document ID:** `WP30A-RISKS`
**Assessment Date:** 2026-12-30

---

## 1. PostgreSQL 16 vs. PostgreSQL 18 Compatibility Risks

| Risk ID | Severity | Area | Evidence & Impact | Required Mitigation |
|---|---|---|---|---|
| `R30-01` | **HIGH** | **PostgreSQL Extensions (`pgcrypto`, `btree_gist`)** | MockEnv `000_bootstrap.sql:L6-L7` requires `pgcrypto` and `btree_gist` (for half-open `[valid_from, valid_to)` temporal exclusion constraints). SCC's Dev DB currently installs only `plpgsql`. | Verify both extensions are available in Docker `postgres:16-alpine` AND local PostgreSQL 18.7; install explicitly in `0001_v4_baseline.py` before DDL. |
| `R30-02` | **HIGH** | **PG16 vs PG18 `pg_dump` Directives** | Local Dev runs PG `18.7` while `docker-compose.yml` runs `postgres:16-alpine`. PG18 `pg_dump` emits `SET transaction_timeout = 0;` and `\restrict`/`\unrestrict` which fail on PG16. | Enforce automated CI test running unified baseline against a real `postgres:16-alpine` container (not only local PG18). |
| `R30-03` | **CRITICAL** | **MockEnv Live DB Execution `NOT VERIFIED`** | MockEnv's `8` SQL files (`000`–`007`) were parsed statically; no live MockEnv PostgreSQL database was available locally to verify runtime execution order, circular FKs, or trigger behavior. | Mandatory gate in `WP-30B`: execute MockEnv `000`–`007` verbatim on a fresh disposable PostgreSQL database and capture exact live catalog before authoring SCC's unified schema. |

---

## 2. Schema Adoption, Ordering & Referential Integrity Risks

| Risk ID | Severity | Area | Evidence & Impact | Required Mitigation |
|---|---|---|---|---|
| `R30-04` | **CRITICAL** | **Circular & Cross-Schema Foreign Keys (`345` MockEnv FKs)** | MockEnv separates table creation (`001`–`005`) from deferred cross-domain FKs (`006_fks_and_indexes.sql`) specifically to avoid circular FK deadlocks (e.g., `contract` ↔ `document`, `procurement` ↔ `finance`, `supplier` ↔ `organisation`). | Unified SCC baseline MUST preserve this two-pass DDL ordering: (1) create schemas & tables, (2) apply deferred FKs & indexes, (3) install functions & triggers, (4) enable/force RLS, (5) apply `scc_app` least-privilege grants. |
| `R30-05` | **CRITICAL** | **Tenant GUC Cutover Across `31` Files & `17` PL/pgSQL Functions** | Switching `app.current_org_id` → `app.current_tenant_id` inconsistently would cause RLS policies to fail closed (`0` rows returned) or reject valid inserts (`42501`). | Atomic coordinated update of `database.py`, `security.py`, all `31` Python call sites, `_scc_assert_lifecycle_tenant_context()`, and all `240+` RLS policies, verified by full backend regression suite on disposable PG. |
| `R30-06` | **CRITICAL** | **Accidental Mutation of `public.correlation_links` or `public.audit_logs`** | Bulk schema consolidation could accidentally drop, rename, or alter `public.correlation_links` (`22` files / `156` refs) or replace `public.audit_logs` (`35` files / `176` refs) with `platform.audit_events`. | Hard CI invariant assertion verifying exact physical table, columns, constraints, triggers, and row counts of both protected tables. |
| `R30-07` | **HIGH** | **RLS Activation Order vs. Seeding & Backfill** | Enabling `FORCE ROW LEVEL SECURITY` before running reference/seed inserts or data backfills causes inserts to fail unless tenant context is set or DBA `postgres` role handles migration with explicit context. | Execute reference seeding and data backfill BEFORE `FORCE ROW LEVEL SECURITY` (or inside tenant-scoped migration blocks) and verify fail-closed under `scc_app` afterward. |
| `R30-08` | **HIGH** | **Breaking Legacy Application Queries During Shared-Table Adoption (`51` `ADOPT` Tables)** | `51` shared tables have active API/service/worker dependencies (`contracts`, `suppliers`, `purchase_orders`, `goods_receipts`, `invoices`, `quality_inspections`, etc.). Changing physical schema/columns without updating repositories breaks existing C01/Goods/Services workflows. | Adopt in controlled domain waves (`WP-30C`), keeping `59/59` Vitest and full backend pytest green at every wave. |
| `R30-09` | **MEDIUM** | **`scc_app` Privilege Model Divergence** | MockEnv grants `scc_app` read-only `SELECT`; SCC requires least-privilege `SELECT`/`INSERT`/`UPDATE` per `db_privileges.py` (zero `DELETE`, append-only ledgers `SELECT, INSERT`). | Extend `backend/app/core/db_privileges.py` to classify `(schema, table_name)` pairs across all `21` schemas and assert `0` grant mismatches on every disposable PG test. |
| `R30-10` | **MEDIUM** | **Deployment & Rollback Limitations** | Because unified physical adoption restructures `13` shared schemas and tenant keys, in-place SQL `downgrade()` on persistent DBs is unsafe. | Mandatory verified `pg_dump -Fc` + `pg_restore --list` backup before touching any persistent database; dry-run entire transition on disposable PG clone first. |
