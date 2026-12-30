# SCC Task 27B — Database Schema Drift Detection Design

**Document ID:** `SCC-27B-DRIFT`
**Baseline Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`

---

## 1. Objective

Eliminate silent schema drift between:
1. **SQLAlchemy ORM Models** (`Base.metadata`)
2. **Centralized Privilege Policy** (`backend/app/core/db_privileges.py`)
3. **Alembic Baseline + Incrementals** (`backend/alembic/versions/`)
4. **Live PostgreSQL Catalogs** (`pg_tables`, `information_schema.columns`, `pg_constraint`, `pg_indexes`, `pg_policies`, `pg_proc`, `information_schema.triggers`, `alembic_version`)

---

## 2. Deterministic Canonical Schema Fingerprint (SHA-256)

To prove mathematically that a **Path A (Fresh `0001_v4_baseline`)** database and a **Path B (Upgraded `0001`→`0018`)** database are structurally identical, `backend/scripts/verify_schema_parity.py` (`MIG-WP-01`) computes a deterministic normalized JSON catalog snapshot and its **SHA-256 fingerprint** over:
- Sorted application table names (`public` schema, excluding `alembic_version`)
- Sorted `(table_name, column_name, normalized_data_type, is_nullable, column_default_normalized)`
- Sorted primary keys, unique constraints, check constraints, and foreign key definitions
- Sorted index definitions (normalized)
- Sorted RLS status `(relname, relrowsecurity, relforcerowsecurity)` and policy definitions (`pg_policies`)
- Sorted public PL/pgSQL function names + argument signatures (`pg_proc`)
- Sorted trigger definitions `(event_object_table, trigger_name, event_manipulation, action_timing)`
- Sorted `scc_app` table privileges (`information_schema.role_table_grants`)

If `sha256(fresh_baseline_db) != sha256(upgraded_0018_db)`, the drift detector prints an exact section-by-section diff and exits non-zero, **blocking consolidation or Path B transition**.

---

## 3. Six Automated Drift Checks (CI & Pre-Deploy Gate)

| Check # | Name | What It Catches | Execution Role |
|---:|---|---|---|
| **1** | `check_alembic_single_head` | Multiple Alembic heads or broken `down_revision` chain | Offline / CLI |
| **2** | `check_orm_vs_db_metadata` | Missing/extra tables, columns, nullability mismatches, type mismatches via `alembic.autogenerate.compare_metadata` | DBA (`DATABASE_ADMIN_URL`) |
| **3** | `check_privilege_policy_parity` | Unclassified ORM table missing from `TABLE_PRIVILEGE_POLICY`, or live `scc_app` grants diverging from policy | DBA |
| **4** | `check_rls_force_coverage` | Any tenant-scoped table missing `ENABLE ROW LEVEL SECURITY` or `FORCE ROW LEVEL SECURITY` | DBA |
| **5** | `check_functions_triggers_and_invariants` | Missing immutability/lifecycle function or trigger; any alteration to **`public.correlation_links`** or **`public.audit_logs`** | DBA |
| **6** | `check_baseline_equivalence` | Any structural divergence between fresh `0001_v4_baseline` disposable DB and archived `0001`→`0018` disposable DB | CI Disposable PG |

---

## 4. Runtime Separation Safeguard

- Because `scc_app` intentionally receives `InsufficientPrivilege` on `public.alembic_version` (verified during Task 27B audit), drift detection scripts MUST run under `DATABASE_ADMIN_URL` (`postgres`) in CI and pre-deployment pipelines — never by elevating `scc_app` privileges.
