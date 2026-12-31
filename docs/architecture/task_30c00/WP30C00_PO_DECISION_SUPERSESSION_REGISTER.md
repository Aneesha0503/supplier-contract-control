# WP-30C-00 — Product Owner Decision Supersession Register

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30C-00 — Product Owner Governance Reconciliation & Controlled Implementation Authorization  
**Status:** **`APPROVED BY PRODUCT OWNER (2026-12-30) — RECORDED IN project-control/DECISION_REGISTER.md §4`**  
**Note:** All original historical records in `project-control/DECISION_REGISTER.md` §1 (`PO-01`–`PO-07`) have been retained verbatim. `PO-03-V4`, `PO-04-V4`, `PO-05-V4`, and `PO-07-V4` are now recorded as **`APPROVED`** effective `2026-12-30`.

---

## 1. Formal Supersession Record: `PO-03` → `PO-03-V4` (Tenant Architecture)

| Field | Value |
|---|---|
| **Original Decision** | `PO-03`: Retain `organization_id` as physical `tenant_id` across existing tables/RLS for Release 1 (`DECISION_REGISTER.md` §1) |
| **Original Approval Status** | `PENDING_PO_APPROVAL` |
| **New Architectural Decision** | **SUPERSEDE `PO-03`**: Adopt `platform.tenants` (MockEnv canonical physical table, non-RLS convention preserved) as authoritative tenant root, `app.current_tenant_id` as single canonical transaction-local GUC (`ODD-01`), **Modified Option A** tenant-root security (`scc_tenant_resolver_owner` non-superuser `SECURITY DEFINER` resolvers, revoked direct `scc_app` `SELECT` on `platform.tenants`), strict 1:1 identity/lifecycle mapping with `public.organizations`, and permanent preservation of `public.correlation_links`. |
| **Supersession Rationale** | Eliminates permanent dual-GUC/dual-tenant drift between MockEnv_SCC and SCC while preventing cross-tenant enumeration (`SEC-30B-01`). |
| **Approval Authority** | Human Product Owner |
| **Effective Date** | Effective upon Product Owner confirmation of `WP-30C-00` |
| **Implementation Scope** | `WP-30C` Wave 1 / Wave 2 (Tenant-root security & auth cutover) and Wave 3–7 (`app.current_tenant_id` alignment) |
| **Remaining Restrictions** | Pre-auth `set_rls_bypass` may only be removed as part of verified auth cutover; all 15 `TSEC-01`–`TSEC-15` tests must pass on disposable PostgreSQL; `/auth/me`, `/admin/organizations`, and `PLATFORM_ADMIN` dual-org audit must remain functional. |

---

## 2. Formal Supersession Record: `PO-04` → `PO-04-V4` (Commercial / Rate Architecture)

| Field | Value |
|---|---|
| **Original Decision** | `PO-04`: Retain split Goods/Services rate tables (`contract_price_schedules` + `service_rate_cards`) for Release 1 (`DECISION_REGISTER.md` §1) |
| **Original Approval Status** | `PENDING_PO_APPROVAL` |
| **New Architectural Decision** | **SUPERSEDE `PO-04` WHERE CONFLICTING**: Adopt MockEnv canonical physical definitions for `commercial` and `contract` shared entities (including `contract.contract_lines`), while preserving all SCC-specific historical pricing, rate schedules, amendment precedence, and contractual authority semantics via approved SCC-owned extensions/mappings and `ODD-03` temporary coexistence. |
| **Supersession Rationale** | Achieves exact physical parity with MockEnv_SCC across the `commercial` and `contract` shared domains without losing existing C01 temporal price/amendment assurance capabilities. |
| **Approval Authority** | Human Product Owner |
| **Effective Date** | Effective upon Product Owner confirmation of `WP-30C-00` |
| **Implementation Scope** | `WP-30C` Wave 3 (Shared-domain adoption), Wave 4 (Semantic migrations), Wave 7 (Application alignment) |
| **Remaining Restrictions** | Zero loss of historical pricing, rate, amendment, or contractual authority data; legacy rate tables may not be retired until all 6 `ODD-03` retirement gates pass. |

---

## 3. Formal Supersession Record: `PO-05` → `PO-05-V4` (Deferred Domain Adoption)

| Field | Value |
|---|---|
| **Original Decision** | `PO-05`: Defer 39 Global Automotive entities (`trade`, `risk`, `warranty`, `FX`, regional residency) to Phase 2C (`DECISION_REGISTER.md` §1) |
| **Original Approval Status** | `PENDING_PO_APPROVAL` |
| **New Architectural Decision** | **SUPERSEDE `PO-05` (PHYSICAL SCHEMA DEFERRAL)**: Physically adopt all 13 MockEnv shared domain schemas (including `trade`, `risk`, `maintenance`, `quality`, `commercial`, `procurement`, `finance`, `communication`) and integrate all 8 SCC-owned domain schemas for one unified **21-domain / 228-table** canonical V4 physical schema. |
| **Supersession Rationale** | Avoids fragmented partial schema adoption and guarantees exact 13-domain physical parity with MockEnv_SCC from day one. |
| **Approval Authority** | Human Product Owner |
| **Effective Date** | Effective upon Product Owner confirmation of `WP-30C-00` |
| **Implementation Scope** | `WP-30C` Wave 3 (13 shared domains) and Wave 5 (8 SCC-owned domains) |
| **Remaining Restrictions** | External licensed data feeds (FX, sanctions, customs/tariffs, live enterprise connectors) remain **disabled/prohibited** until separately authorized; zero fabricated external feed data. |

---

## 4. Formal Supersession Record: `PO-07` → `PO-07-V4` (Controlled Incremental Migration Strategy)

| Field | Value |
|---|---|
| **Original Decision** | `PO-07`: Maintain a single `0001_v4_baseline.py` file and prohibit creating incremental `0019+` migrations during pre-production development (`DECISION_REGISTER.md` §1, commit `daba703`) |
| **Original Approval Status** | `APPROVED_EXECUTED` (2026-12-30) |
| **New Architectural Decision** | **SUPERSEDE `PO-07` SINGLE-FILE RESTRICTION FOR `WP-30C`**: Adopt **controlled, staged, incremental Alembic migrations** anchored on the existing deployed `0001_v4_baseline` revision (`0001_v4_baseline` → `0002_wp30c_...` → incremental wave revisions). |
| **Supersession Rationale** | Adopting 21 domain schemas, migrating existing SCC data, enforcing Modified Option A security, and preserving protected objects (`public.correlation_links`, `public.audit_logs`, `public.alembic_version`) safely requires staged, reversible, verifiable Alembic revisions rather than destructive baseline resets. |
| **Approval Authority** | Human Product Owner |
| **Effective Date** | Effective upon Product Owner confirmation of `WP-30C-00` |
| **Implementation Scope** | `WP-30C` Wave 1 through Wave 7 |
| **Remaining Restrictions** | 1. Preserve `0001_v4_baseline` unmodified (never rewrite deployed history). 2. Never run `DROP SCHEMA public CASCADE` or falsify `alembic_version`. 3. Every wave revision must include explicit upgrade/downgrade paths, circular-FK safety, and disposable PG 16/18 verification before any shared/dev DB application. |
