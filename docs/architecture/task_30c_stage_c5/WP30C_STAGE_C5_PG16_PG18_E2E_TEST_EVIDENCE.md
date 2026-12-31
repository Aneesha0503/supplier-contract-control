# WP-30C Stage C5 — PostgreSQL 16.16 & 18.7 Test & E2E Evidence

**Work Package:** WP-30C — Stage C5 (Wave 7: Application, ORM, API, Worker & Integration Alignment)  
**Authorization:** `GATE-30C-06C5 = APPROVED WITH CONDITIONS`  
**Test Runner:** `scratch/run_stage_c5_tests.py`  
**Test Suites Executed:**
1. `backend/tests/test_tenant_security_b1_tsec.py` (`18` tests: `TSEC-01`..`TSEC-15` + `REG-01`..`REG-03`)
2. `backend/tests/test_stage_c5_v4_alignment.py` (`6` tests: `test_c5_01`..`test_c5_06`)

**Date:** 2026-12-30  
**Overall Verdict:** **`PASS` (`24/24` on PG 18.7 AND `24/24` on PG 16.16)**

---

## 1. Execution Summary

| Environment | Engine Version | Alembic Head | Execution Role | Result | Duration |
|---|---|---|---|---|---|
| `scc_v4_wp30c_sandbox` (Local Sandbox) | PostgreSQL `18.7` | `0009_wp30c_c4_envelope_deepen` | `scc_app` (least-privilege, `NOBYPASSRLS`) | **`24 passed`** (`0` failed, `0` skipped) | `4.94s` |
| Disposable Container (`postgres:16-alpine`) | PostgreSQL `16.16` | Full `0001` → `0009` upgrade | `scc_app` (least-privilege, `NOBYPASSRLS`) | **`24 passed`** (`0` failed, `0` skipped) | `5.33s` |

The disposable PostgreSQL `16.16` container was cleanly stopped and removed immediately after test completion.

---

## 2. Stage C5 E2E & Alignment Test Cases (`test_stage_c5_v4_alignment.py`)

| Test ID | Scope Verified | PG 18.7 | PG 16.16 |
|---|---|---|---|
| `test_c5_01_canonical_orm_models_query_21_domains` | `CanonicalV4Base` SQLAlchemy 2 ORM queries across shared (`supplier`, `contract`, `document`, `procurement`, `quality`, `maintenance`) and SCC-owned (`obligation`, `evidence`, `assurance`, `configuration`, `analytics`) schemas under `scc_app` + `app.current_tenant_id` | PASS | PASS |
| `test_c5_02_canonical_api_summary_and_table_listing` | `GET /api/v1/v4/domains/canonical/summary` returns all `21` canonical schemas (`13` shared + `8` SCC-owned) and `/canonical/{schema}/{table}` returns tenant-scoped rows | PASS | PASS |
| `test_c5_03_modified_option_a_api_blocks_platform_tenants` | `GET /api/v1/v4/domains/canonical/platform/tenants` returns HTTP `403` (`TENANT_ROOT_ACCESS_RESTRICTED`); cross-tenant isolation enforced across canonical tables | PASS | PASS |
| `test_c5_04_e2e_cross_domain_assurance_contract_supplier_workflow` | End-to-end persistence and cross-domain join across `supplier.suppliers` → `contract.contracts` → `contract.contract_versions` → `obligation.obligations` → `assurance.assurance_cases` → `assurance.evaluation_results` under RLS | PASS | PASS |
| `test_c5_05_deepened_c4_typed_columns_and_envelope_roundtrip` | Write and read-back of Stage C4 deepened typed columns alongside preserved `payload_json` on `configuration.configuration_sets` and `analytics.metric_snapshots` | PASS | PASS |
| `test_c5_06_worker_orchestration_idempotency_and_tenant_isolation` | `PostgresOrchestrationStore` job enqueue, idempotency receipt (`NEW` → `DUPLICATE`), and tenant-scoped isolation under `app.current_tenant_id` | PASS | PASS |

---

## 3. Stage B1 Security & Regression Suite Re-Verification (`test_tenant_security_b1_tsec.py`)

All `18/18` tests (`TSEC-01` through `TSEC-15` + `test_b1_reg_01` auth/admin, `test_b1_reg_02` R-01/R-03 fencing & atomic DLQ, `test_b1_reg_03` protected objects `public.correlation_links` & `public.audit_logs`) passed with zero regressions on both PostgreSQL `18.7` and PostgreSQL `16.16`.

---

## 4. Protected-Database Invariance Verification

Post-execution verification confirmed both protected databases remain completely untouched:
- `supplier_contract_control`: `alembic_version = ['0001_v4_baseline']` (untouched)
- `supplier_contract_control_test`: `alembic_version = ['0001_v4_baseline']` (untouched)
- `public.correlation_links`: schema, rows, triggers, and grants untouched
- Git working tree: `HEAD = d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9` (zero commits or pushes performed)
