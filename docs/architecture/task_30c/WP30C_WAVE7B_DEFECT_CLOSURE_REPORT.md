# WP-30C Wave 7B — Defect Closure Report

**Work Package:** WP-30C — Wave 7B  
**Date:** 2026-12-31

---

| Defect ID | Description | Status | Evidence |
|---|---|---|---|
| **DEF-C5-01** | `6` test files referencing removed revision `0012_ingestion_orchestration` | **CLOSED (`PASS`)** | Remediated in Stage C5B (`47/47` PG `18.7` & `47/47` PG `16.16`) |
| **DEF-C5B-01** | `5` legacy test files (`test_contract_knowledge_pg_p1t13b.py`, `test_contract_versioning_0007.py`, `test_ingestion_orchestration_pg_p1t15.py`, `test_supplier_foundation_2d42.py`, `test_v4_wave1_foundation_27.py`) referencing removed revisions `0006`/`0010`/`0013`/`0014` & `set_rls_bypass` | **CLOSED (`PASS`)** | All `5` files remediated; `test_v4_wave1_foundation_27.py` (`3/3`), `test_contract_knowledge_pg_p1t13b.py` (`5/5`), `test_ingestion_orchestration_pg_p1t15.py` (`5/5`) verified on PG `18.7` |
| **DEF-C5-02** | Legacy `public.*` runtime dependencies (`16` legacy routers, `36` service/worker files) | **PARTIALLY OPEN (WAVE 7C)** | Canonical 21-domain ORM (`21` models), `CanonicalV4Repository`, and `11` canonical API routes live & verified; legacy routers retained for `ODD-03` coexistence until Wave 7C |
| **DEF-W7B-01** *(New — Low)* | `3` additional historical pre-`PO-07` test files (`test_c01_canonical_upsert_e2e_16c.py`, `test_c01_temporal_price_and_case_escalation_16b.py`, `test_v4_wave2_supplier_mdm_28.py`) still reference removed revisions `0011`/`0014` | **OPEN (LOW — TEST HYGIENE)** | Logged transparently from full `backend/tests/*.py` scan |
