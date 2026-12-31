# WP-30C Wave 7B — Application Dependency Inventory

**Work Package:** WP-30C — Wave 7B: Full Application Cutover to Canonical V4  
**Baseline:** `main` @ `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9` | `supplier_contract_control` @ `0009_wp30c_c4_envelope_deepen`  
**Date:** 2026-12-31

---

## 1. Runtime Codebase Dependency Classification

| Layer | Total | Canonical 21-Domain V4 (`CanonicalV4Base` / `CanonicalV4Repository`) | Preserved `public.*` Coexistence (`ODD-03`) | Status |
|---|---:|---:|---:|---|
| **ORM Registries** | `2` (`CanonicalV4Base`, `Base`) | `21` core canonical domain models in `v4_canonical_schemas.py` | `247` legacy `public.*` models in `Base` (retained for `ODD-03` coexistence) | **Core Canonical Complete** |
| **Canonical Repositories** | `1` new (`CanonicalV4Repository`) | Covers all 11 business workflows (A–K) + 21-schema generic reader | Existing legacy repositories remain intact during coexistence | **Live & Verified** |
| **API Routers (`backend/app/api/v1/`)** | `23` | `v4_domains.py` exposes `11` canonical 21-domain routes (`summary`, `workflows/overview`, `suppliers`, `contracts`, `obligations` GET/POST, `evidence` GET/POST, `assurance/cases` GET/POST, `{schema}/{table}`) | `16` legacy routers retain full backward-compatible `/api/v1/*` contracts; `6` auth/health/utility routers | **Coexistence Active** |
| **Workers & Correlation** | `4` persistence files | Tenant GUC `app.current_tenant_id` (`100%` aligned), R-01 fencing & R-03 atomic DLQ intact | `postgres_store.py`, `worker.py`, `correlation.py`, `postgres_repository.py` still persist to `public.ingestion_*` & protected `public.correlation_links` | **Protected / Coexistence** |
| **Auth & Tenant Resolution** | `100%` | Modified Option A (`platform.resolve_*`, `search_path = pg_catalog, platform`, `app.current_tenant_id`) | `public.organizations` (1:1 synced FK parent of `public.correlation_links`), `public.users`, `public.revoked_tokens` | **100% Cut Over** |
