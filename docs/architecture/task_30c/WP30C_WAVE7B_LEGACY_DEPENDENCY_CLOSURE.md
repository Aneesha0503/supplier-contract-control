# WP-30C Wave 7B — Legacy Dependency Closure Classification

**Work Package:** WP-30C — Wave 7B  
**Date:** 2026-12-31

---

| Reference Category | Scope | Classification | Disposition |
|---|---|---|---|
| **Canonical 21-Domain Workflows** (`CanonicalV4Base` 21 models, `CanonicalV4Repository`, `v4_domains.py` `/canonical/*`) | `11` canonical endpoints across 21 domain schemas | **Migrated** | Live on promoted `supplier_contract_control` |
| **`public.correlation_links`, `public.audit_logs`, `public.alembic_version`, `public.organizations`** | Protected objects + FK parent of `correlation_links` | **Protected Compatibility Dependency** | Permanently preserved; zero DDL alteration |
| **Migrations `0001`–`0009` & Historical Tests (`DEF-W7B-01`: 3 files)** | `alembic/versions/`, `test_c01_*16b/16c`, `test_v4_wave2_supplier_mdm_28.py` | **Historical Migration / Test Reference** | Migrations immutable; 3 test files logged as `DEF-W7B-01` |
| **Legacy `/api/v1/*` Routers (`16`) & Legacy Services/Workers (`36`)** | Pre-WP30C routers, assurance/contract services, `postgres_store.py` | **Unresolved Runtime Dependency (`DEF-C5-02` — Coexistence)** | Preserved under `ODD-03` coexistence; targeted for **Wave 7C** prior to `GATE-30C-06C6-RETIRE` |

All **`248` legacy `public.*` tables** and their historical data remain 100% preserved (zero drops, zero truncates, zero renames).
