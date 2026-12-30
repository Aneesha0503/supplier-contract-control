# SCC Task 27B — Existing Database Transition Strategy (Path B)

**Document ID:** `SCC-27B-PATHB`
**Baseline Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`
**Core Rule:** **NEVER blindly run `alembic stamp 0001_v4_baseline` on an existing database without first verifying 100% physical schema equivalence.**

---

## 1. Discovered Real-World Database States

Read-only inspection confirmed that even in the local development environment, two persistent databases sit at **different** historical revisions:
- `supplier_contract_control` (Dev DB): **`0018_v4_global_auto_eam_trade`**
- `supplier_contract_control_test` (Shared Test DB): **`0013_correlation_persistence`**

Therefore, **Path B** must handle **six distinct database states** deterministically and safely.

---

## 2. State-by-State Transition Matrix

| # | Database State | Preconditions | Required Schema Inspection | Upgrade / Transition Operations | Validation Checks | Rollback & Recovery Strategy | Final Revision |
|---|---|---|---|---|---|---|---|
| **1** | **Fresh Database (No `alembic_version`)** | Empty DB owned by `postgres`; `scc_app` role exists | Verify `0` user tables in `public` | Execute **Path A**: `alembic upgrade 0001_v4_baseline` (via `DATABASE_ADMIN_URL`) | Run `verify_schema_parity.py`: `117` app tables, `110` forced RLS, `17` funcs, `16` trgs, `correlation_links` present, ref seeds populated | Drop and recreate empty DB | `0001_v4_baseline` |
| **2** | **Existing DB at `0012_ingestion_orchestration`** | Verified `pg_dump -Fc` backup + `pg_restore --list` | Verify `alembic_version == 0012` and `64` app tables intact | Step 1: Run archived bridge chain `0013` → `0018` (`alembic -c alembic_legacy.ini upgrade 0018_v4_global_auto_eam_trade`). Step 2: Run full schema equivalence fingerprint check against canonical `0018`/`0001_v4_baseline`. Step 3: Execute transactional version-bridge updating `alembic_version` to `0001_v4_baseline` + recording audit entry. | Row-count preservation across all `64` pre-existing tables, `correlation_links` intact, `117` app tables, `110` forced RLS, `0` drift | Do NOT auto-downgrade; restore from verified `pg_dump -Fc` backup | `0001_v4_baseline` |
| **3** | **Existing DB at `0013_correlation_persistence`** *(e.g. `supplier_contract_control_test`)* | Verified `pg_dump -Fc` backup | Verify `alembic_version == 0013` and `67` app tables intact | Step 1: Run archived bridge `0014` → `0018`. Step 2: Verify exact schema fingerprint equality with `0001_v4_baseline`. Step 3: Transactional version-bridge to `0001_v4_baseline`. | Row counts preserved (`correlation_records`, `correlation_links`, all `67` tables), `117` app tables, `110` forced RLS | Restore from verified `pg_dump -Fc` backup | `0001_v4_baseline` |
| **4** | **Existing DB at `0018_v4_global_auto_eam_trade`** *(e.g. `supplier_contract_control`)* | Verified `pg_dump -Fc` backup + PO approval (`MIG-WP-04`) | Run `verify_schema_parity.py` + SHA-256 catalog fingerprint check against fresh `0001_v4_baseline` disposable DB | **Zero DDL changes required** once 100% fingerprint equality is proven. Execute single transactional version-bridge script: verify `version_num = '0018_v4_global_auto_eam_trade'`, update `alembic_version` to `'0001_v4_baseline'`, log transition event in `audit_logs`. | `100%` row-count equality pre/post, `correlation_links` untouched, `alembic current == 0001_v4_baseline`, backend + frontend regression pass | Restore from verified `pg_dump -Fc` backup (or revert `alembic_version` only if zero post-baseline migrations applied) | `0001_v4_baseline` |
| **5** | **Existing DB at Later Revision (`> 0018`, if ever discovered)** | None discovered today (`0018` is verified head) | Inspect `alembic_version` and compare catalog | **HARD STOP.** Do not transition; inspect unrecognized revision and reconcile before any baseline cutover. | Manual DBA + Architecture sign-off required | No changes applied | Blocked until reconciled |
| **6** | **Drifted DB (Schema ≠ `alembic_version`)** | Catalog fingerprint fails parity check | Generate full diff report (`tables`, `columns`, `RLS`, `triggers`, `grants`, `functions`) | **HARD STOP.** Refuse version-bridge. Author explicit targeted remediation SQL tested on a cloned disposable DB first; re-run parity check until `0` drift before proceeding. | `0` drift verified on disposable clone first | Preserve original backup; never force-stamp drifted DB | Blocked until remediated |

---

## 3. Mandatory Data Preservation Checklist (All Path B Transitions)

Every Path B transition script MUST assert pre-transition vs. post-transition equality for:
- `organizations`, `v4_tenants`, `users`, `roles` (tenant & auth integrity)
- `suppliers`, `v4_suppliers`, `contracts`, `contract_versions`, `contract_amendments`, `obligations`, `v4_obligations`
- `documents`, `document_extraction_runs`, `document_extracted_facts`, `document_review_decisions`
- **`public.correlation_links`** (exact schema, constraints, and `COUNT(*)`)
- **`public.audit_logs`** (append-only count >= pre-transition count)
- All `0012` ingestion queue tables and `0013` correlation persistence tables

**Execution Boundary:** Zero Path B transitions were executed on `supplier_contract_control` or `supplier_contract_control_test` during Task 27B.
