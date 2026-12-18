# Task 2D.3.4 — Final Backend Regression Report

**Product:** SCC — Supplier Contract Control  
**Date:** 2026-12-17  
**Branch:** `main` (uncommitted local working tree)  
**Target Database:** `supplier_contract_control_test` (dedicated PostgreSQL 16 test database enforced by `backend/tests/conftest.py`; development database `supplier_contract_control` untouched)  
**Environment:** Python `3.12.9`, pytest `8.4.2`, pluggy `1.7.0` (`win32`, `C:\Users\Uday\Desktop\POC_December\backend\.venv\Scripts\python.exe`)

---

## 1. Exact Test Command

```powershell
cd backend; .\.venv\Scripts\pytest.exe -v --tb=short
```

---

## 2. Result Summary

| Metric | Count |
|---|---|
| **Exit Code** | `0` |
| **Collected** | `56` |
| **Passed** | `56` |
| **Failed** | `0` |
| **Skipped** | `0` |
| **Warnings** | `1` (`StarletteDeprecationWarning` in `.venv\Lib\site-packages\fastapi\testclient.py:1` regarding `httpx2`) |
| **Duration** | `145.50s` (`0:02:25`) |

---

## 3. Suite Breakdown

| Test Module | Passed | Failed | Skipped |
|---|---:|---:|---:|
| `tests/test_canonical_schema_2b.py` | 7 | 0 | 0 |
| `tests/test_financial_assurance_2c3.py` | 6 | 0 | 0 |
| `tests/test_integration_runtime_2c2.py` | 7 | 0 | 0 |
| `tests/test_milestone_1.py` | 6 | 0 | 0 |
| `tests/test_rls_session_hardening_2d34.py` | 9 | 0 | 0 |
| `tests/test_services_assurance_api_2d2b.py` | 3 | 0 | 0 |
| `tests/test_services_assurance_e2e_2d33.py` | 4 | 0 | 0 |
| `tests/test_services_assurance_engine_2d2b.py` | 9 | 0 | 0 |
| `tests/test_services_schema_and_ingestion_2d2a.py` | 5 | 0 | 0 |
| **Total** | **56** | **0** | **0** |

---

## 4. Task 2D.3.4 RLS Hardening Tests Confirmation (9/9 Passed)

All 9 tests in [test_rls_session_hardening_2d34.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_rls_session_hardening_2d34.py) passed within this full-suite run:

1. `test_01_and_02_context_disappears_after_commit_and_rollback` — `PASSED`
2. `test_03_subsequent_transaction_reestablishes_tenant_context_and_respects_clear` — `PASSED`
3. `test_04_pooled_connection_reused_by_another_tenant_cannot_retain_context` — `PASSED`
4. `test_05_uncaught_integrity_error_in_get_db_does_not_leak_and_preserves_exception` — `PASSED`
5. `test_06_failed_transaction_cleanup_and_healthy_tx_preservation` — `PASSED`
6. `test_07_background_worker_session_helper_and_refresh_sites` — `PASSED`
7. `test_08_nested_savepoints_preserve_transaction_local_behavior` — `PASSED`
8. `test_09_rls_bypass_is_single_transaction_and_restricted` — `PASSED`
9. `test_10_cross_tenant_isolation_and_pool_reset_defense_in_depth` — `PASSED`

---

## 5. Change & Git Safety Confirmations

- **No production files were changed** during this verification (nor were any migrations, tests, financial logic, Goods Assurance, Services Assurance rules, frontend files, or dependencies modified). The only file created is this report.
- **No `git commit` or `git push` was performed**, and no branches were switched, reset, or discarded.
