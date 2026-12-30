# SCC Task 27B — V4 Baseline ORM & Schema Parity Report

**Document ID:** `SCC-27B-PAR`
**Baseline Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`
**Verification Method:** Automated read-only Python/SQLAlchemy introspection comparing `Base.metadata`, `backend/app/core/db_privileges.py`, and live `supplier_contract_control` (`0018_v4_global_auto_eam_trade`)

---

## 1. Live Read-Only Parity Audit Results (100% Structural Match)

| Parity Dimension | ORM (`Base.metadata`) | Privilege Policy (`db_privileges.py`) | Live Dev DB (`0018`) | Drift / Mismatch |
|---|---:|---:|---:|---|
| **Application Tables** | `117` | `117` | `117` (`+1` `alembic_version`) | **`0` missing, `0` extra** |
| **Columns Across All 117 Tables** | All mapped | N/A | All present | **`0` ORM-only cols, `0` DB-only cols** |
| **Column Nullability** | All mapped | N/A | All present | **`0` nullability mismatches** |
| **RLS Enabled & Forced** | Not in ORM | Classified (`110` tenant-scoped) | `110` enabled / `110` forced (`0` unforced) | **`0` unforced RLS tables** |
| **Non-RLS Tables (Intentional)** | `7` app tables | `7` classified non-RLS | `8` (`7` app + `alembic_version`) | Exact match (`login_attempts`, `organizations`, `5` `v4_ref_*`) |
| **Custom PL/pgSQL Functions** | Not in ORM | N/A | `17` public functions | Must be explicitly included in `0001_v4_baseline` |
| **Database Triggers** | Not in ORM | N/A | `16` triggers across `15` tables | Must be explicitly included in `0001_v4_baseline` |
| **Database Extensions** | Not in ORM | N/A | `plpgsql` | Must be explicitly ensured in `0001_v4_baseline` |
| **`public.correlation_links`** | Present | Classified | Present (`0` rows in local Dev DB) | **Protected invariant intact** |

---

## 2. Why `Base.metadata.create_all()` Is Strictly Prohibited as a Baseline Shortcut

Even though ORM table/column/nullability parity is currently `100%` (`0` mismatches), running `Base.metadata.create_all()` on an empty PostgreSQL database would silently fail to create **five mission-critical security and integrity layers**:
1. **`110` PostgreSQL RLS Policies (`ENABLE` + `FORCE`):** Tenant isolation would be completely absent.
2. **`17` PL/pgSQL Functions & `16` Triggers:** Immutability on `audit_logs`, `0009` extraction history, `0010` contract knowledge, `0012` retrieval audit, `0013` correlation decisions, `0018` FX rates, and contract version lifecycle guards would vanish.
3. **Least-Privilege `scc_app` Grants & `postgres` Ownership:** Tables would default to the creating role without `TABLE_PRIVILEGE_POLICY` enforcement.
4. **Idempotent Reference Seeds (`v4_ref_*`):** Lookup tables would initialize empty.
5. **Alembic Revision Tracking (`alembic_version`):** The database would have no authoritative schema version record.

---

## 3. Automated Schema Parity Check Design (`MIG-WP-01`)

To guarantee permanent parity between SQLAlchemy ORM models, `db_privileges.py`, Alembic migrations, and PostgreSQL catalogs, `MIG-WP-01` will implement `backend/scripts/verify_schema_parity.py` (invoked in pytest and CI):

1. **Table Parity:** `set(Base.metadata.tables) == set(db_app_tables) == set(TABLE_PRIVILEGE_POLICY)`.
2. **Column & Nullability Parity:** Zero ORM-only columns, zero DB-only columns, zero nullability discrepancies, and type-family equivalence (`numeric`, `uuid`, `timestamptz`, `jsonb`).
3. **Constraint & Index Parity:** Every ORM PK, composite tenant FK, unique constraint, and named index exists in `pg_constraint` / `pg_indexes`.
4. **PostgreSQL Security Parity:** Every tenant-scoped table has `relrowsecurity = true` AND `relforcerowsecurity = true`; `scc_app` grants exactly match `TABLE_PRIVILEGE_POLICY`; `alembic_version` is owned by `postgres` with zero `scc_app` privileges.
5. **Protected Invariant Assertion:** `public.correlation_links` exists with its exact expected columns, PK, and constraints.
6. **Alembic Autogenerate Dry-Check:** Run `alembic.autogenerate.compare_metadata()` against a freshly upgraded disposable DB and assert **zero unexpected DDL diffs**.
