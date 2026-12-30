# SCC Task 27B — Migration Testing Strategy

**Document ID:** `SCC-27B-TEST`
**Baseline Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`

---

## 1. Test Execution Record in Task 27B (Strict Read-Only Boundary)

### Executed During Task 27B (Read-Only, Non-Mutating)
1. **Alembic Single-Head Check (`alembic heads`):** **PASSED** — single head `0018_v4_global_auto_eam_trade`.
2. **Automated Read-Only ORM vs. Privilege Policy vs. Dev DB Parity Introspection (`audit_27b.py`):** **PASSED** — `117/117` ORM/privilege/Dev DB tables matched; `0` ORM-only columns; `0` DB-only columns; `0` nullability mismatches; `110/110` RLS enabled & forced (`0` unforced); `17` public functions & `16` triggers verified; `public.correlation_links` verified intact.
3. **Read-Only Shared Test DB Revision Check:** Verified `supplier_contract_control_test` at `0013_correlation_persistence`.
4. **Role Least-Privilege Check:** Confirmed `scc_app` is denied access to `public.alembic_version` (`InsufficientPrivilege`), confirming Task 13I hardening remains active.

### Intentionally NOT Executed in Task 27B
- Disposable PostgreSQL creation/application of `0001_v4_baseline.py` (baseline file is NOT created during this read-only planning task).
- Path B transition execution on `supplier_contract_control` or `supplier_contract_control_test`.

---

## 2. Automated Disposable-PostgreSQL Test Suite Plan (`MIG-WP-01` – `MIG-WP-03`)

All implementation tests MUST run exclusively against **ephemeral disposable PostgreSQL databases** (auto-created and dropped per test run; zero mutations to `supplier_contract_control`).

### Suite A — Fresh V4 Baseline Installation (Path A)
1. Create empty disposable DB owned by `postgres`.
2. Run `alembic upgrade 0001_v4_baseline` under `DATABASE_ADMIN_URL`.
3. Assert `117` application tables + `alembic_version` (`0001_v4_baseline`).
4. Assert `110` RLS-enabled & forced tables (`0` unforced) + fail-closed `SELECT` under `scc_app` with unset tenant context.
5. Assert all `17` PL/pgSQL functions and `16` triggers exist and block `UPDATE`/`DELETE` on append-only tables (`audit_logs`, `v4_fx_rate_sets`, `0009`/`0010`/`0012`/`0013` ledgers).
6. Assert `public.correlation_links` exists with exact canonical columns & constraints.
7. Assert `verify_schema_parity.py` reports `0` ORM/DB/privilege mismatches.
8. Assert `v4_ref_*` seed data is populated and idempotent.

### Suite B — Existing Database Transition & Equivalence (Path B)
1. Spin up three disposable DBs seeded with synthetic rows (including organizations, users, contracts, obligations, documents, **`correlation_links`**, and **`audit_logs`**) at:
   - State 1: `0012_ingestion_orchestration`
   - State 2: `0013_correlation_persistence`
   - State 3: `0018_v4_global_auto_eam_trade`
2. Run Path B bridge (`0012`→`0018`, `0013`→`0018`, and direct `0018` verification).
3. Assert **SHA-256 catalog fingerprint equality** between each upgraded DB and the Path A fresh `0001_v4_baseline` DB.
4. Execute transactional version-bridge to `0001_v4_baseline`.
5. Assert **100% row-count & payload preservation** across all tables, especially **`correlation_links`** and **`audit_logs`**, plus intact RLS isolation under `scc_app`.

### Suite C — Future Schema Evolution & Drift Detection (Option C)
1. Apply a temporary sample incremental migration (`0002_v4_sample_evolution`) on top of both: (a) a Path A fresh `0001_v4_baseline` DB, and (b) a Path B transitioned DB.
2. Assert both converge cleanly to `0002_v4_sample_evolution` with identical catalog fingerprints.
3. Introduce an intentional out-of-band DDL change (e.g., extra column or disabled RLS) on a disposable DB and assert `verify_schema_parity.py` **fails loudly** with the exact drift diff.

---

## 3. How This Reduces Ongoing Testing Effort

- **Before Consolidation:** Every disposable-DB test run replays `18` migrations (`10,213` LOC), repeatedly executing obsolete `ALTER TABLE` and legacy ownership transfers.
- **After Consolidation (Option C):** Disposable-DB tests execute **1** baseline (`0001_v4_baseline`) + only the `0`–`5` active incrementals in the current major release, cutting migration setup time and eliminating repeated review/regression testing of historical `0001`–`0018` scripts.
