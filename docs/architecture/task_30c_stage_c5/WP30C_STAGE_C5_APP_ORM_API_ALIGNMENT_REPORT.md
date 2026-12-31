# WP-30C Stage C5 — Application, ORM & API Alignment Report

**Work Package:** WP-30C — Stage C5 (Wave 7: Application, ORM, API, Worker & Integration Alignment)  
**Authorization:** `GATE-30C-06C5 = APPROVED WITH CONDITIONS`  
**Repository Baseline:** `Aneesha0503/supplier-contract-control` (`main` @ `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`)  
**Alembic Head (Sandbox & Disposable PG 16.16):** `0009_wp30c_c4_envelope_deepen`  
**Date:** 2026-12-30  
**Status:** **`PASS`**

---

## 1. Executive Summary

Stage C5 aligns the SCC backend application, SQLAlchemy ORM layer, API router surface, and privilege registry with the unified **21-domain / 228-table canonical V4 physical schema** while strictly preserving `ODD-03` coexistence with existing `public.*` tables and contracts.

- **Zero regressions** to existing `/api/v1/*` contracts, authentication, JWT, `/auth/me`, or `/admin/organizations`.
- **Modified Option A** tenant-root security is enforced at both the database layer (`platform.tenants` direct `SELECT` revoked from `scc_app`, `platform.resolve_*` SECURITY DEFINER functions with `search_path = pg_catalog, platform`) and the API layer (`403 TENANT_ROOT_ACCESS_RESTRICTED` on `platform.tenants`).
- **All 24 automated security, ORM, API, workflow, and worker tests pass** under least-privilege `scc_app` on both **PostgreSQL 18.7 (`scc_v4_wp30c_sandbox`)** and **disposable PostgreSQL 16.16 (`postgres:16-alpine`)**.

---

## 2. ORM & Canonical Domain Model Alignment

To preserve clean `ODD-03` coexistence without disturbing legacy `Base.metadata` mappings, Stage C5 introduces an isolated declarative registry `CanonicalV4Base` in `backend/app/models/v4_canonical_schemas.py` mapped natively to the 21 domain-qualified PostgreSQL schemas.

| ORM Class | Canonical Schema.Table | Domain Group | Typed Columns & Key Semantics Verified |
|---|---|---|---|
| `CanonicalSupplier` | `supplier.suppliers` | Shared (13) | `supplier_code`, `legal_name`, `lifecycle_status`, `tenant_id` |
| `CanonicalContract` | `contract.contracts` | Shared (13) | `contract_number`, `title`, `status`, `supplier_id`, `tenant_id` |
| `CanonicalContractVersion` | `contract.contract_versions` | Shared (13) | `version_number`, `signature_status`, `effective_from`, `contract_id` |
| `CanonicalDocumentAsset` | `document.document_assets` | Shared (13) | `document_key`, `document_type`, `storage_uri`, `tenant_id` |
| `CanonicalServiceEntry` | `procurement.service_entries` | Shared (13) | `entry_number`, `service_date`, `status`, `source_record_key` |
| `CanonicalServiceEntryLine` | `procurement.service_entry_lines` | Shared (13) | `line_number`, `quantity`, `unit_price`, `service_entry_id` |
| `CanonicalQualityInspection` | `quality.inspections` | Shared (13) | `inspection_number`, `lot_number`, `result`, `tenant_id` |
| `CanonicalMaintenanceWorkOrder` | `maintenance.work_orders` | Shared (13) | `work_order_number`, `status`, `priority`, `tenant_id` |
| `CanonicalObligation` | `obligation.obligations` | SCC-Owned (8) | `obligation_code`, `obligation_type`, `status`, `contract_id`, `payload_json` |
| `CanonicalEvidenceItem` | `evidence.evidence_items` | SCC-Owned (8) | `evidence_code`, `evidence_type`, `verification_status`, `payload_json` |
| `CanonicalAssuranceCase` | `assurance.assurance_cases` | SCC-Owned (8) | `case_number`, `case_type`, `severity`, `status`, `contract_id`, `supplier_id` |
| `CanonicalEvaluationResult` | `assurance.evaluation_results` | SCC-Owned (8) | `evaluation_code`, `outcome`, `confidence_score`, `assurance_case_id` |
| `CanonicalConfigurationSet` | `configuration.configuration_sets` | SCC-Owned (8) | `config_key`, `scope_type`, `version_tag`, `payload_json` (deepened C4) |
| `CanonicalMetricSnapshot` | `analytics.metric_snapshots` | SCC-Owned (8) | `metric_code`, `period_start`, `metric_value`, `payload_json` (deepened C4) |

### Key Design Guarantees
- **Separate Metadata Registry:** `CanonicalV4Base` avoids table-name collisions with legacy `public.*` models in `Base.metadata` during `ODD-03` coexistence.
- **Typed Columns + Envelope Preservation:** Deepened Stage C4 typed columns are directly addressable via ORM attributes while retaining `payload_json` for provenance and backward compatibility.
- **Tenant Context Enforcement:** Every ORM query runs inside `app.current_tenant_id` RLS context under `scc_app` with `FORCE ROW LEVEL SECURITY`.

---

## 3. API & Privilege Registry Alignment

### A. Canonical 21-Domain API Surface (`backend/app/api/v1/v4_domains.py`)
Two new authenticated, tenant-scoped endpoints were added while preserving 100% of existing `/api/v1/v4/domains/*` and `/api/v1/*` routes:

1. **`GET /api/v1/v4/domains/canonical/summary`**
   - Introspects live PostgreSQL `information_schema.tables` across all `21` canonical schemas (`13` shared + `8` SCC-owned).
   - Returns schema counts, table inventories, and domain group classifications (`shared_13` vs. `scc_owned_8`).
2. **`GET /api/v1/v4/domains/canonical/{schema_name}/{table_name}`**
   - Validates `schema_name` against `CANONICAL_21_DOMAIN_SCHEMAS` and `table_name` against strict identifier regex + live catalog allowlist (zero SQL injection surface).
   - **Modified Option A Enforcement:** Explicitly blocks `platform.tenants` with HTTP **`403 Forbidden`** (`TENANT_ROOT_ACCESS_RESTRICTED`), matching the database-level `REVOKE SELECT` on `platform.tenants` for `scc_app`.
   - Returns tenant-isolated rows strictly scoped by `app.current_tenant_id` RLS.

### B. Privilege Policy Registry (`backend/app/core/db_privileges.py`)
Added authoritative schema-group constants:
- `SHARED_13_DOMAIN_SCHEMAS` (`platform`, `organisation`, `supplier`, `document`, `contract`, `commercial`, `procurement`, `quality`, `maintenance`, `finance`, `trade`, `risk`, `communication`)
- `SCC_8_OWNED_DOMAIN_SCHEMAS` (`integration`, `mapping`, `obligation`, `evidence`, `assurance`, `monitoring`, `configuration`, `analytics`)
- `CANONICAL_21_DOMAIN_SCHEMAS` (`SHARED_13_DOMAIN_SCHEMAS | SCC_8_OWNED_DOMAIN_SCHEMAS`)

---

## 4. Changed-File Inventory

### Stage C5 Direct Changes (Wave 7)
| Action | File Path | Delta | Purpose |
|---|---|---|---|
| **Added** | `backend/app/models/v4_canonical_schemas.py` | New file | `CanonicalV4Base` + 14 core 21-domain SQLAlchemy 2 ORM models |
| **Modified** | `backend/app/api/v1/v4_domains.py` | `+95 / -1` lines | Added `/canonical/summary` & `/canonical/{schema_name}/{table_name}` with Modified Option A `403` guard |
| **Modified** | `backend/app/core/db_privileges.py` | `+17 / -0` lines | Added `SHARED_13_DOMAIN_SCHEMAS`, `SCC_8_OWNED_DOMAIN_SCHEMAS`, `CANONICAL_21_DOMAIN_SCHEMAS` |
| **Added** | `backend/tests/test_stage_c5_v4_alignment.py` | New file | 6 E2E/ORM/API/workflow/worker-idempotency tests (`test_c5_01`..`test_c5_06`) |

### Cumulative WP-30C Application Files (Previously Aligned in Stage B1, Re-verified in Stage C5)
- `backend/app/core/database.py`, `backend/app/core/security.py`, `backend/app/api/v1/auth.py`, `backend/app/seed.py`
- `backend/app/api/v1/v4_contracts.py`, `backend/app/api/v1/v4_operations.py`, `backend/app/api/v1/v4_suppliers.py`
- `backend/app/modules/integrations/orchestration/postgres_store.py`
- `backend/tests/test_tenant_security_b1_tsec.py`

### Unmodified / Protected Artifacts
- `backend/alembic/versions/0001_v4_baseline.py` — **UNMODIFIED**
- `backend/alembic/versions/0002_wp30c_stage_b_tenant_root_security.py` — **UNMODIFIED**
- `public.correlation_links`, `public.audit_logs`, `public.alembic_version` — **UNMODIFIED**
- `supplier_contract_control` and `supplier_contract_control_test` — **UNTOUCHED** (`['0001_v4_baseline']`)
- Git `HEAD` — **UNMODIFIED** (`d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`, zero commits/pushes)
