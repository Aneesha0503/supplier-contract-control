# WP-30C Wave 7B — Application Cutover Report

**Work Package:** WP-30C — Wave 7B: Full Application Cutover to Canonical V4  
**Date:** 2026-12-31  
**Verdict:** **`PASS WITH CONDITIONS`**

---

## 1. Completed Wave 7B Implementation

1. **Expanded `CanonicalV4Base` ORM Registry (`backend/app/models/v4_canonical_schemas.py`):** Expanded from `14` to **`21` verified SQLAlchemy 2 ORM models** mapped natively to the 21 domain-qualified PostgreSQL schemas (`supplier`, `contract`, `document`, `organisation`, `procurement`, `quality`, `maintenance`, `finance`, `risk`, `obligation`, `evidence`, `assurance`, `configuration`, `analytics`).
2. **Authoritative Canonical Repository (`backend/app/repositories/canonical_v4_repository.py`):** Implemented `CanonicalV4Repository` enforcing `app.current_tenant_id` forced RLS, Modified Option A (`403 TENANT_ROOT_ACCESS_RESTRICTED` on `platform.tenants`), live 11-workflow aggregation, and real PostgreSQL CRUD for `obligation.obligations`, `evidence.evidence_items`, and `assurance.assurance_cases`.
3. **Canonical Workflow API Surface (`backend/app/api/v1/v4_domains.py`):** Added `9` new live canonical endpoints (`/canonical/workflows/overview`, `/canonical/suppliers`, `/canonical/contracts`, `/canonical/obligations` GET/POST, `/canonical/evidence` GET/POST, `/canonical/assurance/cases` GET/POST) alongside `/canonical/summary` and `/canonical/{schema}/{table}`, with full RBAC and `public.audit_logs` audit trail.
4. **Remediated `DEF-C5B-01` (`5` legacy test files):** Updated `test_v4_wave1_foundation_27.py`, `test_contract_knowledge_pg_p1t13b.py`, `test_ingestion_orchestration_pg_p1t15.py`, `test_contract_versioning_0007.py`, and `test_supplier_foundation_2d42.py` to the actual `0001_v4_baseline` → `0009_wp30c_c4_envelope_deepen` migration history.
5. **Added Wave 7B E2E Cutover Suite (`backend/tests/test_wave7b_canonical_cutover.py`):** `3/3` tests passing on a disposable clone of promoted `supplier_contract_control`.

## 2. Explicit Condition for Full `DEF-C5-02` Closure (Wave 7C)

`16` legacy `/api/v1/*` routers and `36` legacy service/worker modules continue operating against preserved `public.*` tables under `ODD-03` coexistence so zero existing UI/API contracts break. Full migration of those remaining legacy routers/workers off `public.*` is tracked as **Wave 7C** and remains a prerequisite before `GATE-30C-06C6-RETIRE`.
