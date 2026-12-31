# WP-30C Wave 7B — Test Execution Evidence

**Work Package:** WP-30C — Wave 7B  
**Date:** 2026-12-31

---

## 1. Executed Test Suites (Actual Counts Only)

| Suite | Environment | Passed | Failed | Skipped | Errors | Duration |
|---|---|---:|---:|---:|---:|---:|
| `test_tenant_security_b1_tsec.py` (`18`) + `test_stage_c5_v4_alignment.py` (`6`) + `test_wave7b_canonical_cutover.py` (`3`) | Disposable clone of promoted `supplier_contract_control` (PG `18.7`, `scc_app`) | **27** | 0 | 0 | 0 | `5.44s` |
| `test_v4_wave1_foundation_27.py` (`DEF-C5B-01`) | Disposable PG `18.7` (`0001` → `0009`) | **3** | 0 | 0 | 0 | `24.55s` |
| `test_contract_knowledge_pg_p1t13b.py` (`DEF-C5B-01`) | Disposable PG `18.7` (`0001` → `0009`) | **5** | 0 | 0 | 0 | `32.47s` |
| `test_ingestion_orchestration_pg_p1t15.py` (`DEF-C5B-01`) | Disposable PG `18.7` (`0001` → `0009`) | **5** | 0 | 0 | 0 | `35.10s` |
| Prior Stage C5B Dual-Engine Suite (`6` `DEF-C5-01` files + `24` B1/C5 regression) | PG `18.7` AND Disposable PG `16.16` (`postgres:16-alpine`) | **47** (PG18) / **47** (PG16) | 0 | 0 | 0 | `200.98s` / `205.07s` |

## 2. Explicit Scope Note

- `test_contract_versioning_0007.py` and `test_supplier_foundation_2d42.py` were remediated to remove stale pre-`PO-07` revision downgrades and `set_rls_bypass` imports; they were NOT executed against `supplier_contract_control_test` so that `supplier_contract_control_test` remains strictly untouched at `['0001_v4_baseline']`.
- Disposable PG `16.16` was not re-run after adding the 3 new `test_wave7b_canonical_cutover.py` tests (PG `18.7` verified `27/27` + `13/13` = `40/40`; PG `16.16` remains verified at `47/47` from Stage C5B on identical `0001`–`0009` schema).
