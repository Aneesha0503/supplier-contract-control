# WP-30C Stage C5B — Migration History Verification

**Work Package:** WP-30C — `GATE-30C-06C5B` (`DEF-C5-01` Remediation)  
**Date:** 2026-12-31  
**Verification Status:** **`PASS`**

---

## 1. Authoritative Incremental Alembic Revision Chain (`alembic heads` & `alembic history`)

Verified via `backend/.venv/Scripts/alembic.exe heads` (exit `0`, single head):

| Order | Revision ID | Parent (`down_revision`) | Status |
|---:|---|---|---|
| 1 | `0001_v4_baseline` | `<base>` | Deployed baseline — **UNMODIFIED** |
| 2 | `0002_wp30c_tenant_root_security` | `0001_v4_baseline` | Deployed Stage B1 — **UNMODIFIED** |
| 3 | `0002b_wp30c_resolver_path` | `0002_wp30c_tenant_root_security` | Deployed Stage C1 Step 0 — **UNMODIFIED** |
| 4 | `0003_wp30c_c1_shared_schemas` | `0002b_wp30c_resolver_path` | Deployed Stage C1 Wave 3A — **UNMODIFIED** |
| 5 | `0004_wp30c_c1_shared_fks_rls` | `0003_wp30c_c1_shared_schemas` | Deployed Stage C1 Wave 3B — **UNMODIFIED** |
| 6 | `0005_wp30c_c1_shared_backfill` | `0004_wp30c_c1_shared_fks_rls` | Deployed Stage C1 Wave 3C — **UNMODIFIED** |
| 7 | `0006_wp30c_c2_semantic_backfill` | `0005_wp30c_c1_shared_backfill` | Deployed Stage C2 Wave 4 — **UNMODIFIED** |
| 8 | `0007_wp30c_c3_scc_domains` | `0006_wp30c_c2_semantic_backfill` | Deployed Stage C3 Wave 5A — **UNMODIFIED** |
| 9 | `0008_wp30c_c3_scc_backfill` | `0007_wp30c_c3_scc_domains` | Deployed Stage C3 Wave 5B — **UNMODIFIED** |
| 10 | `0009_wp30c_c4_envelope_deepen` (**head**) | `0008_wp30c_c3_scc_backfill` | Deployed Stage C4 Wave 6 — **UNMODIFIED** |

- `git diff --stat backend/alembic/versions/0001_v4_baseline.py backend/alembic/versions/0002_wp30c_stage_b_tenant_root_security.py`: **empty (0 diffs)**.
- All 6 remediated `DEF-C5-01` test files contain **zero executable references** to removed pre-`PO-07` revisions (`0006_supplier_foundation`, `0010_contract_knowledge_model`, `0012_ingestion_orchestration`, `0013_correlation_persistence`).

---

## 2. Migration-History Observations Recorded Transparently (Not Modified Under `GATE-30C-06C5B`)

1. **Out-of-Scope Pre-`PO-07` Test Files (`DEF-C5B-01` — Low Severity, Out of `DEF-C5-01` Scope):**  
   Full scan of `backend/tests/*.py` identified `5` other legacy test files outside the authorized `6`-file `DEF-C5-01` scope that still reference pre-`PO-07` revisions `0006_supplier_foundation`, `0010_contract_knowledge_model`, or `0013_correlation_persistence`:
   - `test_contract_knowledge_pg_p1t13b.py`
   - `test_contract_versioning_0007.py`
   - `test_ingestion_orchestration_pg_p1t15.py`
   - `test_supplier_foundation_2d42.py`
   - `test_v4_wave1_foundation_27.py`  
   Per `GATE-30C-06C5B` strict scope boundaries, these were NOT modified and are logged for future test-hygiene authorization.
2. **Chained Multi-Wave Downgrade Observation (`OBS-C5B-01`):**  
   During `test_privilege_parity_p1t13g.py` testing, chaining a single `alembic downgrade base` directly from `0009` hit `DependentObjectsStillExist` in `0002`'s `DROP TABLE IF EXISTS platform.tenants` because `0003`'s downgrade retained dependent `platform.*` tables (`platform.group_memberships`, `platform.role_bindings`, `platform.service_accounts`). Individual wave downgrades (`0009 -> 0008 -> 0009`) and `0001_v4_baseline` fail-closed `downgrade base` guard both verified cleanly; full point-in-time recovery for persistent DBs remains verified `pg_dump -Fc` backup restore.
