# WP-30C `GATE-30C-06C6-PROMO` — Post-Migration Verification Report (Phases 7 & 8)

**Work Package:** WP-30C — `GATE-30C-06C6-PROMO` (Stage B)  
**Target Database:** `supplier_contract_control` (PostgreSQL `18.7`)  
**Date:** 2026-12-31  
**Phases 7–8 Verdict:** **`PASS`**

---

## 1. Pre-Promotion vs. Post-Promotion Database Fingerprints (`supplier_contract_control`)

| Metric | Pre-Promotion (`0001_v4_baseline`) | Post-Promotion (`0009_wp30c_c4_envelope_deepen`) | Verification |
|---|---:|---:|---|
| Alembic Revision | `['0001_v4_baseline']` | `['0009_wp30c_c4_envelope_deepen']` | **EXACT TARGET HEAD** |
| Total Schemas | `1` (`public`) | **`22`** (`21` canonical + `public`) | **PASS** |
| Shared 13-Domain Entities | `0` | **`149`** | **PASS (`149/149`)** |
| SCC-Owned 8-Domain Entities | `0` | **`76`** | **PASS (`76/76`)** |
| Total Canonical Domain Entities | `0` | **`225`** | **PASS (`225/225`)** |
| Preserved Legacy `public.*` Tables | `248` | **`248`** (`0` dropped/renamed) | **PASS (`ODD-03` COEXISTENCE)** |
| Total Tables | `248` | **`473`** | **PASS** |
| Columns / Indexes / Foreign Keys | `4,945` / `873` / `598` | **`7,185`** / **`1,550`** / **`1,095`** | **PASS** |
| RLS Policies / Forced RLS Tables | `240` / `240` | **`464`** / **`463`** | **PASS** |
| Triggers / Functions | `34` / `17` | **`52`** / **`273`** | **PASS** |
| Preserved `public.*` Data Rows | `434` | **`434`** (`0` rows lost) | **PASS** |
| `supplier_contract_control_test` Rev | `['0001_v4_baseline']` | `['0001_v4_baseline']` | **VERIFIED UNTOUCHED** |

---

## 2. Protected Objects & Tenant Security Verification

- **`public.correlation_links`:** `0` rows, `18` columns, `RLS=True`, `FORCE RLS=True`, PK/FK/CHECK constraints 100% identical pre- vs. post-promotion.
- **`public.audit_logs`:** `69` rows preserved intact (zero test mutation), `RLS=True`, `FORCE RLS=True`, `prevent_audit_log_mutation` trigger intact.
- **`public.alembic_version`:** Updated cleanly through Alembic to `['0009_wp30c_c4_envelope_deepen']`; DBA-owned, revoked from `PUBLIC` and `scc_app`.
- **Modified Option A Tenant-Root Security:**
  - `platform.tenants` direct grants to `scc_app` and `PUBLIC`: **`[]` (ZERO)**.
  - `scc_tenant_resolver_owner`: `NOLOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT`.
  - All 3 `platform.resolve_*` `SECURITY DEFINER` functions owned by `scc_tenant_resolver_owner`, `search_path = pg_catalog, platform`, `PUBLIC EXECUTE = False`, `scc_app EXECUTE = True`.

---

## 3. Backfill Integrity Parity (`supplier_contract_control` vs. `scc_v4_wp30c_sandbox`)

**`100%` exact row parity across all 15 audited canonical tables (`sandbox_backfill_parity = True`):**
- `platform.tenants`: `2` | `organisation.legal_entities`: `3` | `organisation.sites`: `4`
- `supplier.suppliers`: `4` | `contract.contracts`: `4` | `contract.contract_versions`: `4`
- `document.document_assets`: `3` | `procurement.service_entries`: `2` | `procurement.service_entry_lines`: `2`
- `quality.inspections`: `2` | `maintenance.work_orders`: `3` | `obligation.obligations`: `2`
- `evidence.evidence_items`: `1` | `assurance.assurance_cases`: `2` | `assurance.evaluation_results`: `123`

---

## 4. Phase 8 Application & Regression Testing (PostgreSQL `18.7`)

To strictly prevent mutating tests from polluting `supplier_contract_control`, Phase 8A cloned the newly promoted `supplier_contract_control` into a disposable PostgreSQL `18.7` database (`WITH TEMPLATE supplier_contract_control`), executed all `24` security & alignment tests under `scc_app`, dropped the clone in `finally:`, and re-verified `supplier_contract_control` remained pristine (`audit_logs=69`, `correlation_links=0`).

| Suite | Target Environment | Command | Passed | Failed | Skipped | Duration |
|---|---|---|---:|---:|---:|---:|
| **Phase 8A: B1 TSEC (`18`) + C5 Alignment (`6`)** | Disposable clone of promoted `supplier_contract_control` (PG `18.7`, `scc_app`) | `pytest -v tests/test_tenant_security_b1_tsec.py tests/test_stage_c5_v4_alignment.py --tb=short` | **24** | 0 | 0 | `4.66s` |
| **Phase 8B: Privilege Parity (`2`) + R-01/R-03 Fencing & Atomic DLQ (`4`) + Correlation Atomicity (`5`)** | Disposable PG `18.7` DBs (`0001` → `0009`, `scc_app`) | `pytest -v tests/test_privilege_parity_p1t13g.py tests/test_worker_fencing_and_atomic_dlq_23.py tests/test_persistent_correlation_atomicity_23br.py --tb=short` | **11** | 0 | 0 | `80.88s` |
| **TOTAL PHASE 8** | **PostgreSQL `18.7`** | **All required security, RLS, ORM, API, worker, correlation, privilege, logout/revocation, R-01/R-03, and protected-object checks** | **35** | **0** | **0** | `85.54s` |
