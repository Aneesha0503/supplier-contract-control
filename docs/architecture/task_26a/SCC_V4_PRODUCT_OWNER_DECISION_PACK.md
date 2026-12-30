# SCC V4 Product Owner Decision Pack (`PO-02`, `PO-03`, `PO-04`, `PO-05`)

**Product:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `Aneesha0503/supplier-contract-control` (`main`)  
**Verified Starting Commit:** `dc422e87b095a0facb3a843ae8df983e01b20cc0` (Task 26)  
**Development Database:** `supplier_contract_control` @ `0012_ingestion_orchestration` (UNMODIFIED)  
**Date:** 2026-12-30  
**Governance Notice:** All four decisions below remain **`PENDING_PO_APPROVAL`**. No approval is assumed or recorded by this document.

---

## Decision Package 1 — `PO-02`: Controlled Application of Migration `0013_correlation_persistence` to Dev DB (Task 18C)

| Field | Detail |
|---|---|
| **Decision ID** | `PO-02` |
| **Current Status** | **`PENDING_PO_APPROVAL`** |
| **Approval Authority** | **Human Product Owner** *(with ChatGPT Architecture Review)* |

- **Current State:** Migration `0013_correlation_persistence` (`cross_source_correlations`, `cross_source_correlation_history`, `cross_source_correlation_audit`) is committed as a single-head Alembic code artifact (`49f9a9a`) and verified on ephemeral disposable PostgreSQL across Task 18B (`5/5`), Task 18B Independent Review (`ACCEPT WITH CONDITIONS`), and Task 23B-R (`5/5` real-PG same-session atomicity, `52/52` regression). However, Dev DB `supplier_contract_control` remains at `0012_ingestion_orchestration` (`0` `cross_source_correlation*` tables), so `GAP-02` remains open on Dev DB and `pipeline.py` still defaults to `InMemoryCorrelationRepository`.
- **V4 Requirement:** Durable, tenant-isolated, append-only cross-source evidence correlation (`mapping.record_relationship_links`, `evidence.evidence_links`) surviving restarts and participating atomically in worker ingestion transactions.
- **Available Options:**
  - **Option A (Recommended):** Approve controlled application of Migration `0013` to `supplier_contract_control` ONLY (Task 18C) with pre-migration `pg_dump -Fc` backup, disposable restore verification, post-migration RLS/grant verification, and same-session wiring of `PostgresCorrelationRepository(db, auto_commit=False)` into `pipeline.py`.
  - **Option B:** Defer `0013` application until bundled with Wave 1 (`Task 27`) V4 DDL.
- **Technical Implications:** Option A immediately closes `GAP-02`, unblocks Migration `0014` (Task 34 / Assurance Evaluation persistence), and aligns Dev DB (`0013`) with Alembic code head (`0013`). Option B prolongs Dev DB vs ORM metadata drift (`64` vs `67` tables).
- **Data Migration Implications:** Strictly additive (3 new tables); zero edits to existing `correlation_links` or any existing Dev DB data.
- **Security & Operational Implications:** Full RLS `ENABLE`+`FORCE`, composite tenant FKs, append-only triggers on history/audit, `postgres` owner, least-privilege `scc_app` grants (`67/67` classified in `db_privileges.py`).
- **Recommendation:** **Approve Option A (Task 18C)** immediately after `R-01`/`R-03` governance review.
- **Consequences of Delaying:** `GAP-02` stays open; `/api/v1/correlation/*` cannot persist on Dev DB; worker correlation remains in-memory; Task 34 (Migration `0014`) remains blocked.
- **Exact Approval Required:** *"Approve `PO-02` Option A: execute Task 18C controlled application of `0013_correlation_persistence` to `supplier_contract_control` ONLY (with verified `pg_dump -Fc` backup) and wire same-session `PostgresCorrelationRepository(auto_commit=False)` into `pipeline.py`."*

---

## Decision Package 2 — `PO-03`: `organization_id` Retention vs Immediate `platform.tenants` / `organisation.organisations` Split

| Field | Detail |
|---|---|
| **Decision ID** | `PO-03` *(linked to `D01`)* |
| **Current Status** | **`PENDING_PO_APPROVAL`** |
| **Approval Authority** | **Human Product Owner + Enterprise Security / Architecture** |

- **Current State:** All 64 Dev DB tables and 62 PostgreSQL RLS policies use `organization_id` referencing `public.organizations`, conflating the SaaS security tenant boundary (`platform.tenants`) with the buyer corporate hierarchy (`organisation.organisations`).
- **V4 Requirement:** V4 Rule 1 mandates strict separation between `platform.tenants` (commercial/security boundary) and `organisation.organisations` → `business_units` → `legal_entities` → `sites`.
- **Available Options:**
  - **Option A (Recommended — Phased Additive Bridge):** Keep `organization_id` as the physical RLS tenant key across existing tables `0001`–`0013` for Release 1, and introduce `corporate_organisations` + `business_units` + `site_calendars` additively in Task 27 (mapping 1:N under each tenant), avoiding a disruptive 64-table PK/FK/RLS rename.
  - **Option B (Immediate Physical Rename):** Introduce `platform.tenants` (`tenant_id`) and rewrite all 64 existing tables, 62 RLS policies, 336 FKs, and 171 API endpoints in Task 27.
- **Technical Implications:** Option A preserves 100% of verified RLS/composite-FK/trigger invariants with zero regression while achieving full logical V4 separation (`tenant` vs `corporate_organisation`). Option B carries high regression risk across all 64 tables and every test suite.
- **Data Migration Implications:** Option A is 100% additive (backfills 1 default `corporate_organisation` per existing `organization_id`). Option B requires destructive column/constraint rewrites across all 64 tables.
- **Security & Operational Implications:** Option A keeps the battle-tested `app.current_organization_id` RLS enforcement intact while still supporting future regional isolation (`tenant_regions`).
- **Recommendation:** **Approve Option A** (retain `organization_id` as physical tenant key for Release 1; add V4 buyer hierarchy additively in Task 27).
- **Consequences of Delaying:** Task 27 physical DDL design (`platform` & `organisation` domains) cannot start because every new V4 table's tenant FK column (`organization_id` vs `tenant_id`) depends on this choice.
- **Exact Approval Required:** *"Approve `PO-03` Option A (retain `organization_id` as physical tenant key for existing & R1 tables; add `corporate_organisations` & `business_units` additively in Task 27) OR Option B (immediate full `tenant_id` rewrite)."*

---

## Decision Package 3 — `PO-04`: Split Goods/Services Rate Tables vs Unified `contract.contract_lines`

| Field | Detail |
|---|---|
| **Decision ID** | `PO-04` *(linked to `D04`)* |
| **Current Status** | **`PENDING_PO_APPROVAL`** |
| **Approval Authority** | **Human Product Owner + Procurement & Operations Leads** |

- **Current State:** Goods pricing is stored in `contracts.price_schedule` (JSONB) + `contract_versions` snapshots, while Services pricing is stored in `service_rate_cards` + `service_sla_definitions`. Goods Assurance (`20` rules) and Services Assurance run as separate engines/routers/screens.
- **V4 Requirement:** Unified `contract.contract_lines` + `contract.contract_pricing_terms` supporting goods, recurring services, milestone services, subscriptions, and hybrid agreements (`X03`) under one contract.
- **Available Options:**
  - **Option A (Recommended — Additive Coexistence in Task 30):** Retain existing Goods/Services rate tables operational for Release 1 zero-regression continuity, while introducing unified `contract_lines` + `contract_pricing_terms` additively in Task 30 with deterministic backfill and dual-read compatibility before deprecating legacy JSONB schedules.
  - **Option B (Immediate Cutover Replacement):** Replace `contracts.price_schedule` and `service_rate_cards` immediately with `contract_lines`, rewriting Goods Assurance, Services Assurance, and frontend screens simultaneously.
- **Technical Implications:** Option A protects working C01 temporal price resolution and Goods/Services UIs while providing a clean additive runway to `X03` hybrid contracts. Option B halts C01/Services stability until a large multi-module rewrite completes.
- **Data Migration Implications:** Option A is additive with deterministic backfill from existing `price_schedule` and `service_rate_cards`; Option B risks breaking historical `contract_versions` JSONB snapshot replay.
- **Security & Operational Implications:** Option A preserves immutable `0007`/`0008` `contract_versions` snapshots untouched.
- **Recommendation:** **Approve Option A** (retain split tables for R1; introduce unified `contract_lines` additively in Task 30 after `D04` sign-off).
- **Consequences of Delaying:** Blocks Task 30 contract schema design and defers hybrid agreement (`X03`) and unified procurement line linking (`purchase_order_lines.contract_line_id`).
- **Exact Approval Required:** *"Approve `PO-04` Option A (additive coexistence: preserve R1 split Goods/Services tables, introduce unified `contract_lines` additively in Task 30) OR Option B (immediate cutover)."*

---

## Decision Package 4 — `PO-05`: Phase 2C Deferral of 39 Global Automotive Entities

| Field | Detail |
|---|---|
| **Decision ID** | `PO-05` *(linked to `D07`, `D08`, `D13`)* |
| **Current Status** | **`PENDING_PO_APPROVAL`** |
| **Approval Authority** | **Human Product Owner + Finance, Trade Compliance & Legal/Privacy Leads** |

- **Current State:** `39` specialized Global Automotive V4 entities (`trade`: 8, `risk`: 9, `quality` warranty: 4, `commercial` warranty/indexation: 4, `supplier` beneficial ownership/contacts: 4, `organisation` global/residency: 4, `platform` residency/retention/holds: 3, `finance` FX: 2, `communication` regional: 1) have `0` implemented tables/services and no licensed external data feeds.
- **V4 Requirement:** Scenarios `E01` (sanctions), `E03` (tariffs), `E04` (FX), `G02` (warranty replacement), and `R02` (related-party risk) require licensed external providers (`D07`), GDPR/regional privacy lawful basis (`D08`), and record-class retention policies (`D13`).
- **Available Options:**
  - **Option A (Recommended):** Formally confirm deferral of these 39 entities to **Phase 2C (Task 37)** until licensed FX/tariff/sanctions feeds (`D07`) and legal/privacy/retention policies (`D08`, `D13`) are signed off.
  - **Option B:** Build physical tables for all 39 entities immediately using synthetic placeholder data before provider/privacy contracts exist.
- **Technical Implications:** Option A prevents building speculative schemas that must be refactored once real provider payload/licensing terms are known; Option B adds 39 unused tables and maintenance burden across ORM/RLS/grants.
- **Data Migration Implications:** Option A keeps Waves 1–10 focused on core 186 entities (`Tasks 27–36`) with clean FK hooks for Phase 2C (`Task 37`).
- **Security & Operational Implications:** Option A avoids storing unapproved beneficial-ownership PII or unverified sanctions matches without lawful basis (`D08`, `X10`).
- **Recommendation:** **Approve Option A** (defer 39 specialized entities to Phase 2C / Task 37 pending `D07`, `D08`, `D13`).
- **Consequences of Delaying:** Scope ambiguity for Tasks 27–36 (whether to reserve empty tables or exclude Phase 2C domains from Wave 1–10 DDL).
- **Exact Approval Required:** *"Approve `PO-05` Option A: formally defer the 39 specialized Global Automotive entities (listed in `SCC_V4_DOMAIN_ENTITY_CONFORMANCE_MATRIX.csv` as `DEFERRED`) to Phase 2C (Task 37) pending `D07`/`D08`/`D13`."*
