# WP-30C Stage A — Schema, Protected Objects & Dependency Inventory

**Evidence Tag:** Live DB metrics `Verified by live inspection`; codebase metrics `Verified from repository source`

---

## 1. Live `supplier_contract_control` Physical Catalog Inventory

| Metric | Live Count (`supplier_contract_control`) | Target Canonical V4 (`WP-30B`) | Delta / Migration Implication |
|---|---:|---:|---|
| **Non-system schemas** | `1` (`public`) | `22` (`21` domain schemas + `public`) | Create 21 domain schemas incrementally |
| **Tables** | `248` (`247` app + `alembic_version`) | `228` canonical (+ temporary `ODD-03` coexistence) | Coexist during Waves 3–6; retire only after 6 gates |
| **Columns** | `4,945` | MockEnv `1,150` + SCC `8` domains + `42` deepened | Align 149 shared tables verbatim; deepen 42 envelopes |
| **Constraints (`p` / `f` / `u` / `c` / `n`)** | `248` / `598` / `306` / `253` / `2,569` | MockEnv `150`/`345`/`206`/`103` + SCC constraints | Preserve all composite tenant FKs |
| **Indexes** | `873` | MockEnv `408` + SCC indexes | Exact predicate & index alignment |
| **RLS Enabled / Forced / Unforced** | `240` / `240` / `0` | `100%` tenant-scoped forced (`platform.tenants` Modified Option A) | Migrate RLS GUC from `app.current_org_id` → `app.current_tenant_id` |
| **Non-RLS Tables (`8`)** | `alembic_version`, `login_attempts`, `organizations`, `v4_ref_{countries,currencies,incoterms,languages,units_of_measure}` | `platform.tenants` (revoked from `scc_app`), `platform.permissions`, `public.alembic_version` | Eliminate unrestricted `organizations`/`tenants` reads |
| **Triggers / Public Functions** | `34` triggers / `17` functions | Preserve all append-only & immutability triggers | Keep `trg_audit_logs_immutable` & `public.app_*` |
| **`scc_app` Grants** | `247` `SELECT`, `247` `INSERT`, `214` `UPDATE`, `0` `DELETE` | Centralized `db_privileges.py` across 21 schemas | Revoke direct `SELECT` on `platform.tenants` |

---

## 2. Protected Public Objects Verification (`Verified by live inspection`)

| Protected Table | Exists | Owner | Live Rows | Cols | RLS Enabled / Forced | Triggers | `scc_app` Grants | Codebase Refs | Preservation Rule |
|---|---|---|---|---:|---|---|---|---|---|
| **`public.correlation_links`** | `TRUE` | `postgres` | `0` | `18` | `TRUE` / `TRUE` | `[]` | `INSERT, SELECT, UPDATE` | `12` files | **PERMANENTLY PROTECTED** — zero drop, rename, truncate, or structural alteration |
| **`public.audit_logs`** | `TRUE` | `postgres` | `69` | `16` | `TRUE` / `TRUE` | `trg_audit_logs_immutable` | `INSERT, SELECT` | `9` files | **PROTECTED** — retain append-only semantics, all 69+ historical rows, triggers, grants |
| **`public.alembic_version`** | `TRUE` | `postgres` | `1` (`0001_v4_baseline`) | `1` | `FALSE` / `FALSE` | `[]` | `[]` (none) | Alembic | **PROTECTED** — retain valid incremental migration history |

---

## 3. Seeded Data Footprint in `supplier_contract_control` (`Verified by live inspection`)

`organizations: 2`, `users: 7`, `suppliers: 4`, `contracts: 4`, `contract_versions: 4`, `contract_amendments: 0`, `obligations: 2`, `documents: 3`, `audit_logs: 69`, `ingestion_jobs: 0`, `ingestion_dead_letters: 0`, `v4_findings: 0`, `v4_evaluation_runs: 0`, `correlation_links: 0`.

---

## 4. Application, ORM, API, Worker & Integration Dependency Trace (`Verified from repository source`)

- **Total `backend/app/` Python files:** `189`
- **ORM Model Modules (`15` files under `backend/app/models/`):** `__init__.py`, `canonical.py`, `contract_knowledge.py`, `correlation.py`, `doc_intel_persistence.py`, `entities.py`, `ingestion_orchestration.py`, `services.py`, `v4_assurance_ops_analytics.py`, `v4_contracts_docs.py`, `v4_core_domains_complete.py`, `v4_enterprise_domains_complete.py`, `v4_global_automotive.py`, `v4_platform_org_config.py`, `v4_supplier_mdm.py`.
- **FastAPI Router Modules (`24` files under `backend/app/api/v1/`):** Core/legacy (`auth.py`, `contracts.py`, `contract_knowledge.py`, `contract_versioning.py`, `suppliers.py`, `documents.py`, `extraction_review.py`, `assurance.py`, `services_assurance.py`, `supplier_assurance_eval.py`, `cases.py`, `correlation.py`, `ingestion_orchestration.py`, `integrations.py`, `governance.py`, `workflows.py`, `health.py`) + V4 routers (`v4_foundation.py`, `v4_suppliers.py`, `v4_contracts.py`, `v4_operations.py`, `v4_global_automotive.py`, `v4_domains.py`).
- **Key Migration Dependency Hotspots:**
  - `organization_id` referenced in **`81` files** (requires coordinated Wave 7 ORM/repository/service alignment).
  - `app.current_org_id` referenced in **`5` files**: `backend/app/core/database.py`, `backend/app/api/v1/v4_contracts.py`, `backend/app/api/v1/v4_operations.py`, `backend/app/api/v1/v4_suppliers.py`, `backend/app/modules/integrations/orchestration/postgres_store.py`.
  - `app.current_tenant_id` referenced in **`0` files** currently.
  - `set_rls_bypass` referenced in **`9` files** (see `WP30C_STAGE_A_TENANT_SECURITY_READINESS.md`).
  - `correlation_links` referenced in **`12` files** (`db_privileges.py`, `canonical.py`, `correlation.py`, `integrations.py`, `evidence_loader.py`, `evidence_validator.py`, `escalation.py`, `validators.py`, `c01_canonical_upsert.py`, `integrations/correlation.py`, `services/evidence_loader.py`, `services/evidence_validator.py`).
- **Backend Automated Test Suite:** `42` `test_*.py` files under `backend/tests/`.
