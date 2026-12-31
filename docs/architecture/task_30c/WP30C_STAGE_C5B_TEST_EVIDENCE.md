# WP-30C Stage C5B — Test Execution Evidence

**Work Package:** WP-30C — `GATE-30C-06C5B` (`DEF-C5-01` Remediation)  
**Date:** 2026-12-31  
**Overall Result:** **`47 / 47 PASSED` on PostgreSQL 18.7 AND `47 / 47 PASSED` on Disposable PostgreSQL 16.16**

---

## 1. Baseline (Pre-Remediation) Execution on PostgreSQL 18.7

**Command:**
```powershell
cd backend; .venv\Scripts\pytest.exe -q tests/test_correlation_persistence_pg_18b.py tests/test_persistent_correlation_atomicity_23br.py tests/test_privilege_parity_p1t13g.py tests/test_worker_correlation_handoff_boundary_23b.py tests/test_worker_fencing_and_atomic_dlq_23.py tests/test_worker_fencing_complete_persistence_23a.py --tb=line
```
**Baseline Result:** **`2 failed, 1 passed, 20 errors` in `50.21s`**  
- `20` setup errors: `Can't locate revision identified by '0012_ingestion_orchestration'`
- `2` failures in `test_privilege_parity_p1t13g.py`: `assert 247 == 64` (L107) and stale head `0012_ingestion_orchestration` (L126)

---

## 2. Post-Remediation Execution — Phase 4A (All 6 Files Individually on PG 18.7)

| # | Test File | Command | Passed | Failed | Skipped | Duration |
|---:|---|---|---:|---:|---:|---:|
| 1 | `tests/test_correlation_persistence_pg_18b.py` | `pytest -q tests/test_correlation_persistence_pg_18b.py --tb=short` | **5** | 0 | 0 | `66.32s` |
| 2 | `tests/test_persistent_correlation_atomicity_23br.py` | `pytest -q tests/test_persistent_correlation_atomicity_23br.py --tb=short` | **5** | 0 | 0 | `16.31s` |
| 3 | `tests/test_privilege_parity_p1t13g.py` | `pytest -q tests/test_privilege_parity_p1t13g.py --tb=short` | **2** | 0 | 0 | `60.43s` |
| 4 | `tests/test_worker_correlation_handoff_boundary_23b.py` | `pytest -q tests/test_worker_correlation_handoff_boundary_23b.py --tb=short` | **3** | 0 | 0 | `29.08s` |
| 5 | `tests/test_worker_fencing_and_atomic_dlq_23.py` | `pytest -q tests/test_worker_fencing_and_atomic_dlq_23.py --tb=short` | **4** | 0 | 0 | `24.96s` |
| 6 | `tests/test_worker_fencing_complete_persistence_23a.py` | `pytest -q tests/test_worker_fencing_complete_persistence_23a.py --tb=short` | **4** | 0 | 0 | `21.93s` |

---

## 3. Post-Remediation Execution — Phase 4B (All 6 Files Together) & Phase 4C (Regression Suites)

| Suite | Coverage Areas | PG 18.7 Result | Disposable PG 16.16 Result |
|---|---|---|---|
| **All 6 Remediated `DEF-C5-01` Files Together** | Alembic single-head & downgrade/re-upgrade, privilege parity (`247` tables), RLS `ENABLE+FORCE`, correlation persistence/concurrency/SoD/atomicity, worker correlation handoff, R-01 stale lease fencing, R-03 atomic DLQ rollback | **`23 passed, 0 failed, 0 skipped`** (`194.68s`) | **`23 passed, 0 failed, 0 skipped`** (`199.17s`) |
| **Stage B1 Security + Stage C5 Alignment Regression** (`test_tenant_security_b1_tsec.py` + `test_stage_c5_v4_alignment.py`) | `TSEC-01`..`TSEC-15` tenant-root resolver security & RLS isolation, `REG-01` logout & token revocation, `REG-02` R-01/R-03 fencing & atomic DLQ, `REG-03` protected `public.correlation_links` & `public.audit_logs`, `C5-01`..`C5-06` 21-domain ORM/API/E2E/worker-idempotency | **`24 passed, 0 failed, 0 skipped`** (`6.30s`) | **`24 passed, 0 failed, 0 skipped`** (`5.90s`) |
| **TOTAL VERIFIED** | **All Phase 4A/4B/4C/4D requirements** | **`47 / 47 PASSED`** | **`47 / 47 PASSED`** |
