# WP-30C Stage C4 — PG 16/18 Verification, Security & Rollback Report

**Work Package:** WP-30C — Stage C4 (Wave 6: Deepening of the 42 Generic-Envelope Tables)  
**Final Verdict:** **`PASS`**  
**Date:** 2026-12-30

---

## 1. Dual-Engine Verification Matrix (PG `18.7` Sandbox + Disposable PG `16.16`)

| Verification Check | PG `18.7` (`scc_v4_wp30c_sandbox`) | PG `16.16` (Disposable `postgres:16-alpine`) | Status |
|---|---|---|---|
| `alembic upgrade head` (`0008` → `0009_wp30c_c4_envelope_deepen`) | Exit `0` | Exit `0` (full `0001` → `0009`) | **PASS** |
| All `42` tables & `315` typed columns verified against WP-30B spec | `42/42` tables, `315/315` cols (`0` missing) | `42/42` tables, `315/315` cols (`0` missing) | **PASS** |
| `payload_json` preserved & `ix_*_typed` indexes created | `42/42` & `42/42` | `42/42` & `42/42` | **PASS** |
| Live typed round-trip insert/select under `scc_app` (`configuration.configuration_sets`) | Passed | Passed | **PASS** |
| Live CHECK constraint enforcement (`evidence.evidence_assessments.confidence_score = 1.5`) | Blocked (`chk_evidence_assessments_confidence_range`) | Blocked | **PASS** |
| Fail-closed RLS (`unset app.current_tenant_id`) on deepened tables | `0` rows | `0` rows | **PASS** |
| Stage C1 (`149` shared) & Stage C3 (`76` SCC) regression integrity | `149` & `76` intact | `149` & `76` intact | **PASS** |
| Rollback (`alembic downgrade 0008_wp30c_c3_scc_backfill` → `upgrade head`) | Exit `0` | Exit `0` | **PASS** |
| `test_tenant_security_b1_tsec.py` (`TSEC-01`–`TSEC-15` + 3 regressions) | **`18 passed in 2.84s`** | **`18 passed in 3.56s`** | **PASS** |
| Protected DBs (`supplier_contract_control`, `supplier_contract_control_test`) | Both untouched at `['0001_v4_baseline']` | Container destroyed cleanly | **PASS** |
