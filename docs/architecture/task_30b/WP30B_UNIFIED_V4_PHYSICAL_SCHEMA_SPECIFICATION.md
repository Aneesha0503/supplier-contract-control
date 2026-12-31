# WP-30B — Unified V4 Physical Schema Specification

**Document ID:** `WP30B-SPEC`
**Date:** 2026-12-30
**Verified Repository Baselines:**
- `MockEnv_SCC` (`main`): `06527b9925ddd23e4b7183d73ef286069778f9eb` — **VERIFIED LIVE on Disposable PostgreSQL 18.7 (`8/8` SQL files exit `0`, `150` tables, `1,150` columns, `345` FKs, `408` indexes, `148` forced RLS / `0` unforced)**
- `SCC` (`main`): `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9` (`247` app tables + `alembic_version`, `240` forced RLS)
**Governance Mode:** Design & Disposable MockEnv Verification ONLY — ZERO SCC code, ORM, migration, live DB, or Git mutations
**Final Verdict:** **`PASS WITH CONDITIONS`** *(Ready for **WP-30C** upon explicit PO authorization of `WP-30C` and execution of the live `postgres:16-alpine` CI check once Docker is running.)*

---

## 1. Unified 21-Domain Physical Architecture

Incorporating all approved Product Owner decisions (`ODD-01` through `ODD-09`), the target SCC V4 PostgreSQL database consists of **21 domain-qualified schemas + `public` (protected & legacy coexistence)**:

| Tier | PostgreSQL Schemas | Target Tables | Authority & Governance |
|---|---|---:|---|
| **13 Shared Enterprise Domains** | `platform`, `organisation`, `supplier`, `document`, `contract`, `commercial`, `procurement`, `quality`, `maintenance`, `finance`, `trade`, `risk`, `communication` | **`149`** | **`MockEnv_SCC` V4 is the exact physical authority** (`000`–`007`). Zero unapproved SCC-specific columns added to shared tables. |
| **8 SCC-Owned Application Domains (`ODD-02` Option A)** | `integration`, `mapping`, `obligation`, `evidence`, `assurance`, `monitoring`, `configuration`, `analytics` | **`76`** | **SCC-owned**: `34` bespoke preserved/re-pointed tables + `42` generic-envelope tables deepened in dedicated Wave 5 (`ODD-07`). |
| **Protected Objects in `public`** | `public` (`correlation_links`, `audit_logs`, `alembic_version`) | **`3`** | **`public.correlation_links`** NEVER dropped/renamed/truncated/altered; **`public.audit_logs`** preserved as 16-column immutable compliance ledger (`ODD-04`); **`public.alembic_version`** DBA-only. |
| **Temporary Legacy Coexistence (`ODD-03` Option A)** | `public` (`26` `LEGACY REVIEW` tables + `public.organizations` 1:1 root sync) | **`27`** *(transitional)* | Retained strictly during controlled waves; retired ONLY after passing all **6 mandatory retirement gates**. |

---

## 2. Core Physical Standards Enforced Across All 21 Schemas

1. **PostgreSQL Extensions:** `plpgsql`, `pgcrypto`, `btree_gist` (for half-open `[valid_from, valid_to)` temporal exclusion constraints).
2. **Tenant Root & GUC (`ODD-01` Option A + `ODD-06`):** `platform.tenants(id)` is the authoritative tenant root. Every tenant-scoped table carries `tenant_id UUID NOT NULL` with composite `(tenant_id, id)` foreign keys and `ENABLE` + `FORCE ROW LEVEL SECURITY` evaluating `tenant_id = public.app_current_tenant_id()` (`app.current_tenant_id`). No permanent dual-GUC architecture.
3. **Two-Pass DDL Ordering:** (1) Extensions & 21 schemas → (2) tables & PKs → (3) deferred cross-domain composite FKs & indexes → (4) functions & append-only triggers → (5) reference data seeding → (6) `ENABLE`+`FORCE` RLS → (7) centralized `db_privileges.py` `(schema, table)` least-privilege grants for `scc_app`.
4. **Financial Precision:** `NUMERIC(18, 4)` (and `NUMERIC(18, 6)` / `NUMERIC(18, 8)` for rates/FX) everywhere; zero floating-point financial types.
5. **Companion Machine-Readable Catalogs:**
   - [WP30B_COMPLETE_21_DOMAIN_TABLE_CATALOG.csv](WP30B_COMPLETE_21_DOMAIN_TABLE_CATALOG.csv) (`228` canonical + protected tables)
   - [WP30B_SHARED_DOMAIN_EXACT_PARITY_SPECIFICATION.csv](WP30B_SHARED_DOMAIN_EXACT_PARITY_SPECIFICATION.csv) (`149` shared entities)
   - [WP30B_SCC_OWNED_DOMAIN_PHYSICAL_SPECIFICATION.csv](WP30B_SCC_OWNED_DOMAIN_PHYSICAL_SPECIFICATION.csv) (`76` SCC-owned entities)
   - [WP30B_42_GENERIC_ENVELOPE_DEEPENING_SPECIFICATION.csv](WP30B_42_GENERIC_ENVELOPE_DEEPENING_SPECIFICATION.csv) (`42` deepening specs)
