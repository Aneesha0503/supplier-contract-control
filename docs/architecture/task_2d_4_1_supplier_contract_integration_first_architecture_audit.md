# Task 2D.4.1 — Supplier & Contract Integration-First Architecture Audit and Implementation Design

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, audited against uncommitted working tree post-Task 2D.3.7-R2)
- **Task Type:** Strictly READ-ONLY repository audit & architecture design (no production code, migrations, database records, configs, or dependencies modified)
- **Date:** 2026-12-17
- **Primary UX Benchmark:** Sirion (`https://www.sirion.ai/platform/`)
- **Status:** Design Review — implementation of Tasks 2D.4.2–2D.4.8 requires explicit approval

> **Finding Label Legend**
> - `[VERIFIED EXISTING]` — Confirmed present in repository source, migrations, or verified runtime artifacts.
> - `[VERIFIED GAP]` — Confirmed missing, mismatched, or defective in the current repository.
> - `[PROPOSED DESIGN]` — Target architecture recommended for Tasks 2D.4.2–2D.4.8 (not yet implemented).
> - `[REQUIRES DECISION]` — Explicit product or architectural choice requiring stakeholder sign-off before implementation.

---

## 1. Executive Summary

SCC already possesses a strong, 49-table, multi-tenant PostgreSQL 16 + FastAPI foundation (`entities.py`: 22 tables, `canonical.py`: 18 tables, `services.py`: 9 tables) protected by transaction-local Row-Level Security (RLS, Task 2D.3.4), composite foreign keys, append-only audit triggers, an immutable `ingestion_events` intake log, and a working deterministic Integration Runtime (`backend/app/modules/integrations/`, 24 endpoints) capable of ingesting 18 transactional/reference entity types across Goods and Services assurance.

However, **master-data onboarding for Suppliers and Contracts remains manual-first** `[VERIFIED GAP]`:

1. **No canonical master-data ingestion:** `SUPPORTED_ENTITY_TYPES` (`backend/app/modules/integrations/schemas.py:16-38`) contains `SUPPLIER_REF` and `MASTER_MAPPING` (link-only), plus 16 transaction/service types, and **omits `SUPPLIER`, `CONTRACT`, and `CONTRACT_AMENDMENT` / `CONTRACT_VERSION`**.
2. **Rigid NOT NULL columns & missing provenance:** `suppliers` and `contracts` (`backend/app/models/entities.py`) lack provenance/sync columns (`source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `record_origin`, `updated_at`), lack `legal_entity_id`, and require 7–8 `NOT NULL` fields without defaults (blocking minimal/partial ERP/CLM payloads).
3. **Mutable contract terms & missing version pointers:** `contracts.price_schedule` and `contracts.sla_terms` are mutable JSONB columns; `contract_versions` exists but lacks integer sequencing, `supersedes_version_id`, term snapshots, `document_id`, `is_current`, and immutability guards; `assurance_runs` lacks a native `contract_version_id` FK.
4. **Identity & quarantine defects:** `resolve_supplier_id()` (`identity.py:49-118`) omits `verified = True` despite its docstring; `resolve_quarantined_record()` (`quarantine.py:155-168`) creates `ExternalEntityMapping` for resolved suppliers but **does not** create `ExternalMasterMapping` for resolved contracts; there is **no stale-update guard** anywhere in `normalizer.py` or `services_normalizer.py`.
5. **No `PATCH`/`PUT`, webhook receiver, or bulk upload:** Neither `/suppliers` nor `/contracts` nor mapping endpoints expose `PATCH`/`PUT`. No HMAC webhook receiver, scheduled poll runner, or CSV/Excel bulk import endpoint exists (though `source_systems.integration_mode` and `ingestion_batches.ingestion_mode` already define those enum values).
6. **Frontend & serialization defects:** `SuppliersPage` and `ContractsPage` present manual `Onboard Supplier` and `Register Contract` as primary CTAs; `suppliers.py` and `contracts.py` serialize money with Python `float(...)`; `ContractDetailPage.tsx:315-352` has **4 verified contract-amendment DTO mismatches** with `contracts.py:368-381`, including an unguarded `row.original.modifiedClauses.map(...)` that can throw a runtime `TypeError`.

**Recommended Target Architecture `[PROPOSED DESIGN]`:** Preserve external systems (ERP, CLM, QMS, Email, DMS) as authoritative masters. Extend the existing Integration Gateway (`ingestion_events` → `worker` → `normalizer` → `quarantined_records`) with `SUPPLIER`, `CONTRACT`, and `CONTRACT_AMENDMENT` event types, add an additive schema migration `0006` (with optional `0007` split if desired), keep the two-table mapping architecture (`external_entity_mappings` + `external_master_mappings`) behind a unified service facade, enforce strict conservative identity resolution (never auto-merge on name alone), serialize all new/updated financial fields as decimal strings, and execute incrementally across **Tasks 2D.4.1–2D.4.8** without modifying Goods/Services Assurance engines, `money.py`, `governance.py`, or migrations `0001`–`0005`.

---

## 2. Current-State Architecture

- **Backend stack `[VERIFIED EXISTING]`:** Python FastAPI, SQLAlchemy 2, Alembic (5 migrations: `0001`–`0005`), PostgreSQL 16. Mounted routers in `backend/app/main.py:95-105`: `health`, `auth`, `suppliers`, `contracts`, `documents`, `cases`, `workflows`, `governance`, `integrations`, `assurance`, `services_assurance` (11 routers under `/api/v1`).
- **Database schema `[VERIFIED EXISTING]`:** 49 tables total:
  - `backend/app/models/entities.py` (22 tables): `organizations`, `legal_entities`, `plants`, `users`, `revoked_tokens`, `login_attempts`, `organization_settings`, `suppliers`, `external_entity_mappings`, `contracts`, `contract_versions`, `obligations`, `documents`, `transactions`, `assurance_runs`, `assurance_checks`, `assurance_cases`, `evidence_items`, `recovery_claims`, `approval_workflows`, `audit_logs`, `idempotency_keys`.
  - `backend/app/models/canonical.py` (18 tables): `source_systems`, `external_master_mappings`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events`, `quarantined_records`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `quality_inspections`, `non_conformance_reports`, `supplier_invoices`, `supplier_invoice_lines`, `payment_references`, `supplier_email_messages`, `email_attachments`, `correlation_links`.
  - `backend/app/models/services.py` (9 tables): `service_rate_cards`, `service_sla_definitions`, `service_work_orders`, `service_milestones`, `service_entry_sheets`, `service_entry_lines`, `service_timesheets`, `service_incidents`, `service_sla_measurements`.
- **Tenant isolation `[VERIFIED EXISTING]`:** Every tenant-scoped table carries `organization_id`, composite `UNIQUE (organization_id, id)`, composite foreign keys, and PostgreSQL RLS policies. Task 2D.3.4 migrated `backend/app/core/database.py` to transaction-local `set_config('app.current_org_id', ..., true)` with a SQLAlchemy `Session` `after_begin` hook, `rls_org_session`, and pool `reset` (`RESET app.current_org_id; RESET app.rls_bypass`).
- **Integration ownership boundary `[VERIFIED EXISTING]`:**
  - ERP/CLM/QMS/Email/DMS own source business records.
  - SCC owns integration metadata, `ingestion_events`, normalization, mappings, `quarantined_records`, `correlation_links`, assurance evaluations, cases, and recoveries.
  - `MockFixtureSourceAdapter` (`mock_fixture_adapter.py:41`) is instantiated directly in `registry.py:496` and `worker.py:519` — there is **no dynamic adapter registry** `[VERIFIED GAP]`.
- **Assurance engines `[VERIFIED EXISTING]`:** Goods Assurance (20 rules, Task 2C.3) and Services Assurance (Task 2D.2b/R1) are separate deterministic engines returning decimal-string monetary fields. `backend/app/modules/assurance/services/engine.py:172` establishes the `pg_advisory_xact_lock(:k)` concurrency pattern.
- **Frontend stack `[VERIFIED EXISTING]`:** React 19 + TypeScript + Vite + Tailwind CSS + shadcn/ui + TanStack Table + React Router + Zod + Vitest. Services Assurance (2D.3.1–2D.3.3), Goods Assurance (2D.3.6), and Integration Gateway (2D.3.7) are connected to live FastAPI endpoints with decimal-string preservation (2D.3.7-R1/R2).
- **Planned / Not Implemented `[VERIFIED GAP]`:** No n8n workflows, no MCP servers/clients, no LangGraph/real AI agents, no external ERP/CLM/QMS/DMS HTTP connectors, no HMAC webhook receiver, no bulk CSV/Excel import endpoint.

---

## 3. File-Level Audit Evidence

| File Path | Lines Inspected | Key Verified Finding | Status |
|---|---|---|---|
| `backend/app/models/entities.py` | 120–520, 655–765 | `Supplier` (196–242), `ExternalEntityMapping` (244–298), `Contract` (301–353), `ContractVersion` (355–390), `Obligation` (392–448), `AssuranceRun` (657–755). `AssuranceRun` has no `contract_version_id`. `Supplier`/`Contract` lack provenance & `legal_entity_id`; `uq_contracts_org_number` excludes `supplier_id`. | `VERIFIED GAP` |
| `backend/app/models/canonical.py` | 140–275, 374–415, 451–535 | `SourceSystem` (142–180) already allows `CLM`, `WEBHOOK`, `POLLING`, `MANUAL_IMPORT`. `ExternalMasterMapping` (182–271) enforces exclusive arc via `ck_ext_master_map_target_arc`. `IngestionEvent` (374–415) enforces 6 statuses (`ck_ingestion_events_status`). `QuarantinedRecord` (451–523) enforces 4 `resolution_status` values; `quarantine_reason_code` is unconstrained `String(64)`. | `VERIFIED EXISTING` |
| `backend/app/models/services.py` | 90–1330 (FK scan) | `ServiceRateCard` (184–185) and `ServiceSlaDefinition` (355–356) already include nullable `contract_version_id`. Other 7 service tables link only to `contract_id` (or line parent). | `VERIFIED EXISTING` |
| `backend/alembic/versions/` | `0001`–`0005` | 5 migrations; `ck_ingestion_events_status` defined only in `0002:344`. | `VERIFIED EXISTING` |
| `backend/app/modules/integrations/schemas.py` | 1–60, 109–131 | `SUPPORTED_ENTITY_TYPES` (16–38) has 18 types; omits `SUPPLIER`, `CONTRACT`, `CONTRACT_AMENDMENT`. `QuarantineResolveRequest.action` (110) only permits `MAP_PENDING_REPLAY` or `SUPPRESS`. | `VERIFIED GAP` |
| `backend/app/modules/integrations/identity.py` | 1–160 | `resolve_supplier_id()` (49–118) does **not** filter `verified=True` despite docstring; falls back to legacy `source_system_id IS NULL`. | `VERIFIED GAP` |
| `backend/app/modules/integrations/normalizer.py` | 230–295, 355–465, grep | `_persist_supplier_ref` and `_persist_master_mapping` only link to existing rows. Overwrites `external_version` and `source_updated_at` unconditionally (no stale-update timestamp check). | `VERIFIED GAP` |
| `backend/app/modules/integrations/services_normalizer.py` | grep | Unconditionally assigns `external_version` and `source_updated_at` (no stale-update guard). | `VERIFIED GAP` |
| `backend/app/modules/integrations/worker.py` | 360–405, 519 | On max retries, persists `event.processing_status = "QUARANTINED"` (366) while returning in-memory `DEAD_LETTERED` outcome (391) — consistent with DB check constraint. Instantiates `MockFixtureSourceAdapter()` directly (519). | `VERIFIED EXISTING` |
| `backend/app/modules/integrations/quarantine.py` | 1–240 | `resolve_quarantined_record` auto-creates verified `ExternalEntityMapping` for `resolved_supplier_id` when `raw_payload.externalVendorId` exists (130–153), but does **not** create `ExternalMasterMapping` for `resolved_contract_id` (155–168). `replay_quarantined_records` auto-selects `OPEN` only for `MISSING_PARENT` / `MAX_RETRIES_EXCEEDED` (220–224). | `VERIFIED GAP` |
| `backend/app/modules/integrations/registry.py` | 29, 328, 496 | Direct `MockFixtureSourceAdapter()` instantiation (496); no adapter registry. | `VERIFIED GAP` |
| `backend/app/modules/integrations/adapter.py` | 1–90 | Clean `SourceAdapter` protocol with `supports_webhooks`, `max_source_updated_at`, health & fetch contracts. | `VERIFIED EXISTING` |
| `backend/app/modules/integrations/fixtures/manufacturing_scenarios.json` | keys scan | 7 scenarios (`master_records`, `full_happy_path`, `duplicate_event`, `conflicting_event_hash`, `missing_parent_grn_before_po`, `late_parent_po_for_replay`, `error_quarantine_cases`). No supplier/contract upsert scenarios. | `VERIFIED GAP` |
| `backend/app/modules/integrations/services_scenarios.json` | keys scan | 12 services scenarios. | `VERIFIED EXISTING` |
| `backend/app/api/v1/suppliers.py` | 1–260, 310–412 | 5 routes (`GET/POST /suppliers`, `GET /suppliers/{id}`, `GET/POST /integrations/mappings`). No `PATCH`/`PUT`. Serializes money with `float(...)` (106, 109–110). `POST /integrations/mappings` leaves `source_system_id=None` and lacks 409 duplicate handling (372–385). | `VERIFIED GAP` |
| `backend/app/api/v1/contracts.py` | 1–290, 330–487 | 4 routes (`GET/POST /contracts`, `GET /contracts/{id}`, `POST .../obligations/{id}/verify`). No `PATCH`/`PUT`. Auto-creates `v1.0 BASE` `ContractVersion` on `POST` (241–254). Serializes money with `float(...)` (111–112, 123–124, 376, 399–400). Returns empty stub arrays for `exceptions`, `goodsReceipts`, `workOrders` (382–384). Sorts versions by `effective_from.desc()` (341). | `VERIFIED GAP` |
| `backend/app/api/v1/integrations.py` | 1–35, decorators | 24 endpoints under `/integrations`. No `PATCH`/`DELETE` on `master-mappings`, no webhook endpoint, no bulk import endpoint. | `VERIFIED GAP` |
| `backend/app/core/security.py` | regex scan | Existing relevant permissions: `supplier:create`, `supplier:configure_monitoring`, `contract:create`, `integrations:configure`, `integrations:sync`, `mapping:edit`, `mapping:resolve_quarantine`. Missing `supplier:update`, `contract:update`, `supplier:bulk_import`, `contract:bulk_import`, `mapping:verify`, `mapping:merge`. | `VERIFIED GAP` |
| `backend/app/modules/assurance/services/engine.py` | 172 | Existing `pg_advisory_xact_lock(:k)` precedent. | `VERIFIED EXISTING` |
| `src/types/supplier.ts` & `src/types/contract.ts` | full files | No provenance/sync/origin fields; numeric `number` spend/value fields; `Contract.currency` hardcoded to `'USD' \| 'EUR'` (`contract.ts:72`). | `VERIFIED GAP` |
| `src/features/suppliers/SuppliersPage.tsx` | 1–100, 155–185 | Manual `Onboard Supplier` primary button (157–160). No source-system column, sync badge, or quarantine banner. | `VERIFIED GAP` |
| `src/features/suppliers/SupplierDetailPage.tsx` | scan | Reads legacy `externalMappings` (48, 432–459); no canonical sync status or multi-source provenance header. | `VERIFIED GAP` |
| `src/features/contracts/ContractsPage.tsx` | 1–100, scan | Manual `Register Contract` primary button (171). No source-system/version/sync column. | `VERIFIED GAP` |
| `src/features/contracts/ContractDetailPage.tsx` | 310–355 | **4 DTO mismatches** vs `contracts.py:368-381`: `versionNumber` vs `version` (319), `changeSummary` vs `summary` (330), unguarded `modifiedClauses.map(...)` (332), and negative `commercialDeltaUsd` displayed as `'Terms Only ($0)'` (349–351). | `VERIFIED GAP` |

---

## 4. Backend Model and Relationship Analysis

### 4.1 `Supplier` (`entities.py:196-242`)
- `[VERIFIED EXISTING]` Composite PK/unique: `(organization_id, id)` and `uq_suppliers_org_code (organization_id, code)`. Check: `annual_contracted_spend >= 0`.
- `[VERIFIED GAP]` No `legal_entity_id` FK.
- `[VERIFIED GAP]` No `normalized_name` (needed for deterministic conservative collision/candidate detection).
- `[VERIFIED GAP]` No provenance/sync fields: `record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `sync_status`, `updated_at`.
- `[VERIFIED GAP]` Mandatory `NOT NULL` columns with no defaults: `duns_number`, `tax_id`, `category`, `tier`, `country`, `region`, `headquarters`, `account_owner`. Minimal ERP vendor payloads (e.g., vendor code + legal name + country) cannot be inserted without relaxing nullability or applying safe defaults.
- `[VERIFIED EXISTING]` No unique index on `(organization_id, tax_id)` or `(organization_id, duns_number)` — **preserve as non-unique** (subsidiaries/branches legitimately share DUNS/tax IDs in manufacturing); add non-unique indexes for fast duplicate-candidate lookup `[PROPOSED DESIGN]`.

### 4.2 `Contract` (`entities.py:301-353`)
- `[VERIFIED EXISTING]` Unique `(organization_id, id)` and `uq_contracts_org_number (organization_id, contract_number)`. Composite FK `(organization_id, supplier_id)` → `suppliers`. Checks: `total_contract_value >= 0`, `ytd_invoiced_spend >= 0`.
- `[VERIFIED GAP]` `uq_contracts_org_number` **does not include `supplier_id`**. Two suppliers sharing `"MSA-2026-01"` trigger a uniqueness conflict; integration runtime must quarantine as `CONFLICTING_CONTRACT_NUMBER` rather than failing with 500.
- `[VERIFIED GAP]` No `legal_entity_id`, no `current_version_id` FK, no `parent_contract_id` (for MSA → SOW / Child Contract hierarchy), no provenance/sync columns, no `updated_at`.
- `[VERIFIED GAP]` `price_schedule` and `sla_terms` are **mutable JSONB** directly on `contracts`. Overwriting them in place destroys point-in-time historical terms unless snapshotted on `contract_versions`.
- `[VERIFIED GAP]` `title`, `contract_type`, `total_contract_value`, `effective_date`, `expiration_date`, `contract_owner`, `legal_reviewer` are all `NOT NULL` without defaults (blocks evergreen contracts with no `expiration_date` or draft CLM shells).

### 4.3 `ContractVersion` (`entities.py:355-390`)
- `[VERIFIED EXISTING]` Unique `(organization_id, id)` and `(organization_id, contract_id, version_number)`. Columns: `version_number` (string), `amendment_code`, `title`, `status`, `effective_from`, `effective_to`, `commercial_delta` (signed `Numeric(18,4)`), `clause_summary`, `created_at`.
- `[VERIFIED GAP]` No integer `sequence_number` (string sorting breaks `"v10"` vs `"v2"`).
- `[VERIFIED GAP]` No `supersedes_version_id` self-FK, no `is_current` boolean + partial unique index `(organization_id, contract_id) WHERE is_current = TRUE`.
- `[VERIFIED GAP]` No immutable snapshot columns (`price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot` JSONB, `modified_clauses` JSONB array).
- `[VERIFIED GAP]` No `document_id` composite FK to `documents`.
- `[VERIFIED GAP]` No provenance/sync fields (`source_system_id`, `external_record_id`, `external_version`, `source_updated_at`).
- `[VERIFIED GAP]` No PostgreSQL immutability trigger preventing in-place modification of `Executed Active` or `Superseded` versions.

### 4.4 `Obligation`, `AssuranceRun`, and Services Models
- `[VERIFIED EXISTING]` `Obligation` (`entities.py:392-448`) already has nullable composite FK `(organization_id, contract_version_id)` → `contract_versions` (`ondelete="RESTRICT"`), `activation_state` (default `DRAFT_AI_EXTRACTED`), `verified_by_id`, and `verified_at`.
- `[VERIFIED EXISTING]` `ServiceRateCard` (`services.py:185`) and `ServiceSlaDefinition` (`services.py:356`) already carry nullable `contract_version_id`.
- `[VERIFIED GAP]` `AssuranceRun` (`entities.py:657-755`) has nullable `contract_id` and `result_payload` JSONB, but **no `contract_version_id` FK** — cannot natively query which exact contract version governed a historical run.

### 4.5 Mapping Tables
- `[VERIFIED EXISTING]` `ExternalEntityMapping` (`entities.py:244-298`): supplier-only (`supplier_id NOT NULL`), composite FK to `suppliers`, nullable `source_system_id` FK to `source_systems`. Unique `(organization_id, source_system, external_vendor_id)` and partial unique `(organization_id, source_system_id, external_vendor_id) WHERE source_system_id IS NOT NULL`. Already includes `external_version`, `first_seen_at`, `source_updated_at`, `raw_metadata`, `verified`.
- `[VERIFIED EXISTING]` `ExternalMasterMapping` (`canonical.py:182-271`): non-supplier master entities (`CONTRACT`, `PLANT`, `LEGAL_ENTITY`, `MATERIAL_SKU`, `SERVICE_CODE`) with exclusive-arc `CheckConstraint` (`ck_ext_master_map_target_arc`), `source_system_id NOT NULL`, `external_version`, `verified`, `verified_by_id`, `verified_at`, `first_seen_at`, `last_matched_at`, `source_updated_at`, `raw_metadata`.
- `[VERIFIED GAP]` Neither table supports `mapping_status` (`ACTIVE | DEPRECATED | MERGED`) or `is_primary_source`, and `ExternalMasterMapping` cannot map `CONTRACT_VERSION` unless extended.

---

## 5. Existing Ingestion Lifecycle

1. **Intake (`intake.py` / `POST /api/v1/integrations/events`) `[VERIFIED EXISTING]`:** Validates `IngestionEventEnvelopeIn` (`envelope_schema_version = "1.0"`, max 2 MB, `source_entity_type` in `SUPPORTED_ENTITY_TYPES`). Computes SHA-256 of canonical JSON payload. Inserts into `ingestion_events` using a `db.begin_nested()` savepoint (Task 2D.3.3 fix):
   - Same `(organization_id, source_system_id, external_event_id)` + **same hash** → idempotent `200 DUPLICATE`.
   - Same key + **different hash** → `409 SOURCE_EVENT_CONFLICT` + quarantine record + audit log.
   - `trg_ingestion_events_immutable` prevents mutating event identity/payload columns after insert.
2. **Worker (`worker.py` / `POST /api/v1/integrations/worker/process`) `[VERIFIED EXISTING]`:** Claims `RECEIVED` / due `FAILED` events with lease locking, dispatches to `normalize_and_persist_event()`, retries transient failures with exponential backoff up to `MAX_RETRIES`, then quarantines with `MAX_RETRIES_EXCEEDED` and sets `event.processing_status = "QUARANTINED"` (returning in-memory `DEAD_LETTERED`, `worker.py:366, 391`).
3. **Normalization (`normalizer.py` & `services_normalizer.py`) `[VERIFIED EXISTING / GAP]`:**
   - Handles 18 entity types. `SUPPLIER_REF` and `MASTER_MAPPING` only attach mappings to existing rows; missing targets raise `QuarantineRequiredError`.
   - `[VERIFIED GAP]` No stale-update guard: `existing.source_updated_at = event.source_occurred_at` overwrites unconditionally even if an older event arrives late.
   - `[VERIFIED GAP]` No per-entity advisory lock during upsert (relies on DB unique constraints).
4. **Quarantine & Replay (`quarantine.py`) `[VERIFIED EXISTING / GAP]`:**
   - Operators resolve `OPEN` records to `MAPPED_PENDING_REPLAY` or `SUPPRESSED`.
   - `[VERIFIED EXISTING]` Auto-creates verified `ExternalEntityMapping` for `resolved_supplier_id` when `raw_payload.externalVendorId` is present (`quarantine.py:130-153`).
   - `[VERIFIED GAP]` Does **not** auto-create `ExternalMasterMapping` for `resolved_contract_id` (`quarantine.py:155-168`).
   - `[VERIFIED EXISTING]` `replay_quarantined_records()` replays immutable `ingestion_events` payloads in bounded batches (`max_records <= 100`).
5. **Fixture Sync (`POST /api/v1/integrations/sources/{id}/sync-fixtures`) `[VERIFIED EXISTING]`:** Pulls deterministic envelopes from `MockFixtureSourceAdapter` (`manufacturing_scenarios.json` / `services_scenarios.json`).

---

## 6. Existing API Endpoint Matrix

| Method & Path | Router File | Permission | Idempotency | Key Gaps / Notes |
|---|---|---|---|---|
| `GET /api/v1/suppliers` | `suppliers.py:123` | `get_current_user` | N/A | No pagination; in-memory `search` filter (148–155); `float` money; N+1 queries per supplier (67–90). `[VERIFIED GAP]` |
| `POST /api/v1/suppliers` | `suppliers.py:160` | `supplier:create` | `Idempotency-Key` | Manual-first full payload; sets `status="Active"`, no `record_origin`. `[VERIFIED GAP]` |
| `GET /api/v1/suppliers/{supplier_id}` | `suppliers.py:243` | `get_current_user` | N/A | Empty stub arrays for `exceptions`, `goodsReceipts`, `workOrders`; no sync metadata. `[VERIFIED GAP]` |
| `GET /api/v1/integrations/mappings` | `suppliers.py:321` | `get_current_user` | N/A | Legacy supplier-only mappings; no `source_system_id` or `sourceSystemCode` in response. `[VERIFIED GAP]` |
| `POST /api/v1/integrations/mappings` | `suppliers.py:353` | `supplier:configure_monitoring` | None | Leaves `source_system_id=None`; no 409 catch on duplicate key; forces `verified=True`. `[VERIFIED GAP]` |
| `GET /api/v1/contracts` | `contracts.py:132` | `get_current_user` | N/A | No pagination; in-memory `search`; `float` money; N+1 queries. `[VERIFIED GAP]` |
| `POST /api/v1/contracts` | `contracts.py:167` | `contract:create` | `Idempotency-Key` | Hardcodes `currency="USD"` (225); auto-creates `v1.0 BASE` version (241–254); no `record_origin`. `[VERIFIED GAP]` |
| `GET /api/v1/contracts/{contract_id}` | `contracts.py:283` | `get_current_user` | N/A | Returns `version`/`summary` (mismatched with UI `versionNumber`/`changeSummary`); omits `modifiedClauses`; empty stubs (382–384); sorts by `effective_from.desc()`. `[VERIFIED GAP]` |
| `POST /api/v1/contracts/{id}/obligations/{oid}/verify` | `contracts.py:435` | `obligation:verify_activate` | None | Human activation gate. `[VERIFIED EXISTING]` |
| `GET/POST /api/v1/integrations/sources`, `PATCH .../sources/{id}` | `integrations.py:230-258` | `integrations:configure` (writes) | — | No webhook secret ref rotation or adapter validation. `[VERIFIED GAP]` |
| `POST /api/v1/integrations/events`, `GET .../events`, `GET .../events/{id}`, `POST .../events/{id}/retry` | `integrations.py:282-363` | `integrations:sync` (writes) | Envelope `external_event_id` | Rejects `SUPPLIER`, `CONTRACT`, `CONTRACT_AMENDMENT`. `[VERIFIED GAP]` |
| `POST /api/v1/integrations/sources/{id}/sync-fixtures` | `integrations.py:386` | `integrations:sync` | — | Hardcoded to `MockFixtureSourceAdapter`. `[VERIFIED EXISTING]` |
| `POST /api/v1/integrations/worker/process` | `integrations.py:405` | `integrations:sync` | — | Works for all 18 types. `[VERIFIED EXISTING]` |
| `GET /api/v1/integrations/batches`, `GET .../batches/{id}` | `integrations.py:447-463` | `get_current_user` | — | Existing batch tracking. `[VERIFIED EXISTING]` |
| `GET /api/v1/integrations/sources/{id}/checkpoints` | `integrations.py:473` | `get_current_user` | — | Existing watermark tracking. `[VERIFIED EXISTING]` |
| `GET/POST /api/v1/integrations/master-mappings` | `integrations.py:488-503` | `mapping:edit` (POST) | — | No `PATCH`/`DELETE`/verify endpoint. `[VERIFIED GAP]` |
| `GET /api/v1/integrations/quarantine`, `GET .../{id}`, `POST .../{id}/resolve`, `POST .../replay` | `integrations.py:518-568` | `mapping:resolve_quarantine` / `integrations:sync` | — | No `CREATE_NEW` or `MERGE` resolution actions; no contract mapping auto-creation. `[VERIFIED GAP]` |
| `GET/POST /api/v1/integrations/correlation-links`, `integrity-check`, `verify`, `dispute` | `integrations.py:584-646` | `case:verify_evidence` (verify) | — | Existing 5 correlation endpoints. `[VERIFIED EXISTING]` |

*Missing altogether `[VERIFIED GAP]`* : `PATCH /suppliers/{id}`, `PATCH /contracts/{id}`, `POST /contracts/{id}/versions`, `PATCH /integrations/mappings/{id}`, `PATCH /integrations/master-mappings/{id}`, `POST /integrations/webhooks/{system_code}`, `POST /integrations/bulk-import/suppliers`, `POST /integrations/bulk-import/contracts`.

---

## 7. Frontend Route and Component Analysis

- **`SuppliersPage.tsx` (`/suppliers`) `[VERIFIED GAP]`:**
  - Primary CTA is `Onboard Supplier` (`SuppliersPage.tsx:157-160`), launching `CreateSupplierDialog`.
  - No `Source System`, `Origin` (`ERP / Manual`), `Last Synced`, or `External IDs` column; no link to open supplier quarantine tickets.
  - Filters lack `sourceSystem` and `recordOrigin`.
- **`SupplierDetailPage.tsx` (`/suppliers/:id`) `[VERIFIED GAP]`:**
  - 4 tabs: `Overview & Governance`, `Contracts`, `Exceptions`, `Activity` (`372-377`).
  - Displays legacy `externalMappings` from `assuranceEngineService.listExternalMappings` (`48, 432-459`). Missing: sync provenance banner, external version/timestamp, conflict indicator, and read-only lock messaging for ERP-owned fields.
- **`ContractsPage.tsx` (`/contracts`) `[VERIFIED GAP]`:**
  - Primary CTA is `Register Contract` (`ContractsPage.tsx:171`), launching `CreateContractDialog`.
  - No `Source System`, `Current Version`, `Last Synced`, or `Origin` column; no quarantine indicator.
- **`ContractDetailPage.tsx` (`/contracts/:id`) `[VERIFIED GAP]`:**
  - 5 tabs: `Obligations`, `Pricing`, `SLAs`, `Amendments & Versions`, `Documents` (`571-583`).
  - **4 verified DTO defects in `amendmentColumns` (`312-353`) vs `contracts.py:368-381`:**
    1. `row.original.versionNumber` (`319`) vs backend `"version"` (`372`) → blank version label.
    2. `row.original.changeSummary` (`330`) vs backend `"summary"` (`378`) → blank summary.
    3. `row.original.modifiedClauses.map(...)` (`332`) → **runtime `TypeError` risk** because backend omits `modifiedClauses`.
    4. `commercialDeltaUsd > 0 ? ... : 'Terms Only ($0)'` (`349-351`) → mislabels negative amendment deltas (price/value reductions) as `$0`.
- **`src/types/supplier.ts` & `src/types/contract.ts` `[VERIFIED GAP]`:**
  - Use JS `number` for spend/value; `Contract.currency` is `'USD' | 'EUR'` (`contract.ts:72`, while backend allows `String(8)` validated by ISO-4217/governance).
  - No `recordOrigin`, `sourceSystemCode`, `externalRecordId`, `externalVersion`, `sourceUpdatedAt`, `lastSyncedAt`, or `currentVersionId`.
- **`src/services/supplierService.ts` & `contractService.ts` `[VERIFIED EXISTING]`:** Cleanly call live `/suppliers` and `/contracts` via `apiRequest` (no silent mock fallback).

---

## 8. Supplier Identity and Upsert Target Design `[PROPOSED DESIGN]`

**Core Principle:** Never auto-merge suppliers solely on legal name similarity. Identity resolution is deterministic, tenant-scoped, and strictly conservative.

### 8.1 Canonical Entity Type & Matching Precedence
Add `SUPPLIER` to `SUPPORTED_ENTITY_TYPES` (distinct from legacy link-only `SUPPLIER_REF`). Normalize incoming `legalName` into `normalized_name` (Unicode NFKC, trim, lowercase, collapse whitespace, strip punctuation & legal suffixes such as `inc`, `llc`, `ltd`, `gmbh`, `corp`, `pvt`).

Acquire transaction-scoped advisory lock `pg_advisory_xact_lock(hashtextextended(org_id || ':SUPPLIER:' || source_system_id || ':' || external_record_id, 0))` before resolution.

**Resolution order (stop at first decisive outcome):**
1. **Exact verified mapping:** `(organization_id, source_system_id, external_vendor_id)` in `external_entity_mappings` with `verified = TRUE` and `mapping_status = 'ACTIVE'` → **UPDATE** (subject to staleness guard & field-ownership policy).
2. **Exact unverified mapping:** Same key with `verified = FALSE` → quarantine as `UNVERIFIED_SUPPLIER_MAPPING` (do not silently overwrite).
3. **Strong identifier cross-check (no exact mapping yet):** Check non-null `tax_id` (normalized) and `duns_number` (digits-only) against `suppliers` in same `organization_id`:
   - 0 matches → proceed to Step 4.
   - 1+ matches → **DO NOT auto-merge**; quarantine as `AMBIGUOUS_SUPPLIER_MATCH` (or `CONFLICTING_TAX_ID_OR_DUNS` if multiple distinct suppliers match), listing candidate `supplier_id`s in `validation_errors` for human verification. *(Policy D-1 governs whether exact DUNS+TaxID+Country+Name can auto-link — default: quarantine.)*
4. **Normalized name collision check:** Query `suppliers` where `normalized_name = incoming_normalized_name` (and `code = incoming_code` if provided):
   - `code` collision on unmapped record → quarantine as `CONFLICTING_SUPPLIER_CODE`.
   - `normalized_name` match → quarantine as `AMBIGUOUS_SUPPLIER_MATCH` with candidate IDs (never auto-merge!).
5. **No match & source is authoritative supplier master (`domain_type IN ('ERP')` or `source_systems.config_metadata.authoritativeFor` includes `'SUPPLIER'`):**
   - Validate required fields (`legalName`, `externalVendorId`/`code`, `country` if configured). Missing → quarantine `MISSING_REQUIRED_FIELDS`.
   - **INSERT** new `Supplier` with `record_origin = 'INTEGRATED'`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at = now()`, `normalized_name`.
   - **INSERT** `ExternalEntityMapping` (`verified = TRUE`, `is_primary_source = TRUE`, `mapping_status = 'ACTIVE'`).
   - Emit `audit_logs` entry `SUPPLIER_INGESTED_CREATED`.
6. **No match & source is non-authoritative (e.g., QMS, Email, DMS):**
   - Do **not** create a duplicate supplier shell; quarantine as `UNMAPPED_SUPPLIER_NON_AUTHORITATIVE` so an operator maps it to the ERP-owned supplier.

### 8.2 All 8 Required Supplier Scenarios

| # | Scenario | Target Behavior |
|---|---|---|
| S1 | **Exact mapped supplier update (newer)** | Verified mapping found; `incoming.source_updated_at >= existing.source_updated_at` (or newer version). Update ERP-owned fields (`legal_name`, `normalized_name`, `tax_id`, `duns_number`, `country`, `headquarters`, `status`, `primary_contact`); preserve SCC-owned fields (`risk_level`, `compliance_score_pct`, `notes`, `account_owner`, `monitoring_enabled`). Audit `SUPPLIER_INGESTED_UPDATED`. |
| S2 | **New supplier from authoritative ERP** | No mapping, no tax/DUNS/code/name collision. Create `Supplier` (`record_origin='INTEGRATED'`) + verified `ExternalEntityMapping`. Auto-generate fallback `code` (e.g. `ERP-{system_code}-{external_id}` truncated/unique) if absent. |
| S3 | **Duplicate / same-name collision** | Same `normalized_name` (e.g., `"Apex Precision Inc."` vs `"APEX PRECISION LLC"`) with different `external_vendor_id`. **Never auto-merge.** Quarantine as `AMBIGUOUS_SUPPLIER_MATCH` with candidate IDs. |
| S4 | **Shared / colliding Tax ID or DUNS** | Two branches share `tax_id` or `duns_number`. Quarantine as `CONFLICTING_TAX_ID_OR_DUNS` with candidates; operator chooses `MAP_TO_EXISTING` (multi-ERP alias) or `CREATE_NEW_DISTINCT` (separate plant/branch entity). |
| S5 | **Multi-source linking (ERP + QMS + CLM + Email)** | Each source gets its own `ExternalEntityMapping` row pointing to the same `supplier_id` (unique per `(org, source_system_id, external_vendor_id)`). Only the ERP row has `is_primary_source = TRUE`; QMS/CLM/Email cannot overwrite ERP-owned master fields. |
| S6 | **Stale / out-of-order update** | `incoming.source_updated_at < existing.source_updated_at` (when both present). Do **not** overwrite supplier; mark event `PROCESSED` with `stale_ignored = true` (or quarantine `STALE_UPDATE_IGNORED` — see Decision D-3) and log audit entry. |
| S7 | **Supplier deactivation / suspension** | ERP sends `status = 'INACTIVE' | 'BLOCKED' | 'SUSPENDED'`. Update `supplier.status` via explicit mapping table (`BLOCKED`/`SUSPENDED` → `Suspended`, `INACTIVE` → `Inactive` or `Suspended`), **never hard-delete** (composite FKs `ondelete="RESTRICT"`), keep open cases/contracts intact, optionally flag active monitoring alert. |
| S8 | **Missing required fields / partial payload** | Non-critical fields (`duns_number`, `tax_id`, `tier`, `category`, `region`, `headquarters`, `account_owner`) made nullable/defaulted. Missing `legalName` or `externalRecordId` → quarantine `MISSING_REQUIRED_FIELDS` with field-level `validation_errors`. |

### 8.3 Also Fix `resolve_supplier_id()` (`identity.py:49-118`)
- `[PROPOSED DESIGN]` Require `ExternalEntityMapping.verified.is_(True)` and `ExternalEntityMapping.mapping_status == 'ACTIVE'` on all lookups (matching its existing docstring). If only an unverified mapping exists, raise `QuarantineRequiredError("UNVERIFIED_SUPPLIER_MAPPING", ...)`.

---

## 9. Contract Versioning and Amendment Target Design `[PROPOSED DESIGN]`

**Core Principle:** `contracts` holds the **current effective projection** (for fast directory queries and backwards compatibility with Goods/Services engines), while `contract_versions` holds the **immutable, append-only version history** with full snapshots of commercial terms, pricing schedules, and SLAs.

Add `CONTRACT` and `CONTRACT_AMENDMENT` (alias `CONTRACT_VERSION` rejected or normalized to `CONTRACT_AMENDMENT`) to `SUPPORTED_ENTITY_TYPES`.

### 9.1 Versioning Mechanics
- Each `ContractVersion` gets an integer `sequence_number` (`1, 2, 3, ...`, unique per `(organization_id, contract_id)`), `supersedes_version_id` FK, `is_current` boolean (partial unique index `WHERE is_current = TRUE`), `price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot`, `modified_clauses` (`list[str]`), `document_id` (nullable composite FK to `documents`), and provenance fields.
- PostgreSQL trigger `trg_contract_versions_immutable` blocks `UPDATE`/`DELETE` on rows whose `status IN ('Executed Active', 'Superseded', 'Terminated')`, allowing **only** `is_current` (`TRUE -> FALSE`), `status` (`Executed Active -> Superseded`), `effective_to`, and `document_id` (when previously `NULL` and attaching the executed PDF).
- Whenever a new `Executed Active` amendment supersedes the current version:
  1. Mark prior current version `is_current = FALSE`, `status = 'Superseded'`.
  2. Insert new `ContractVersion` with `sequence_number = prev + 1`, `supersedes_version_id = prev.id`, `is_current = TRUE`.
  3. Update `contracts.current_version_id = new_v.id` and project updated `total_contract_value`, `effective_date`, `expiration_date`, `price_schedule`, `sla_terms`, `status` onto `contracts`.
  4. **Never mutate existing `assurance_runs`** — historical runs retain their `result_payload` and (for new runs) their `contract_version_id` FK.

### 9.2 All 10 Required Contract Scenarios

| # | Scenario | Target Behavior |
|---|---|---|
| C1 | **New base contract (mapped supplier)** | Resolve `supplier_id` via verified mapping. Validate `contract_number` uniqueness. Insert `Contract` (`record_origin='INTEGRATED'`, currency validated against `governance.py`/`money.py` ISO-4217 policy — no silent expansion), insert `ContractVersion` (`sequence_number=1`, `version_number='v1.0'`, `amendment_code='BASE'`, `is_current=TRUE`, snapshots populated), set `contracts.current_version_id`, insert `ExternalMasterMapping` (`entity_type='CONTRACT'`, `verified=TRUE`). |
| C2 | **Contract arrives before supplier** | Supplier lookup fails → quarantine `CONTRACT` event as `UNMAPPED_PARENT_SUPPLIER` (same replay class as `MISSING_PARENT`). Once `SUPPLIER` arrives (or operator maps it), bounded replay creates the contract without duplicating the event. |
| C3 | **Non-commercial metadata update** | `CONTRACT` event with same `external_version` or metadata-only changes (e.g., `contract_owner`, `legal_reviewer`, `summary`, `renewal_notice_days`). Update `contracts` header fields without incrementing `ContractVersion`; enforce `source_updated_at` staleness guard. |
| C4 | **New amendment / version increment** | `CONTRACT_AMENDMENT` event referencing parent contract (`externalContractId` or `contractNumber`). If parent exists and `parentVersionNumber` / `supersedesExternalVersion` matches current (or is sequential), append `ContractVersion` (`sequence_number = prev + 1`), compute/store signed `commercial_delta`, flip `is_current`, project onto `contracts`, audit `CONTRACT_AMENDMENT_INGESTED`. |
| C5 | **Out-of-order amendment / version gap** | Amendment `v3.0` (declaring `supersedesVersion = 'v2.0'`) arrives while current version is `v1.0`, OR `CONTRACT_AMENDMENT` arrives before base `CONTRACT`. Quarantine as `OUT_OF_ORDER_AMENDMENT` (or `MISSING_PARENT` if base contract absent). Eligible for automatic/bounded replay once `v2.0` arrives. |
| C6 | **Duplicate / replayed amendment** | Same `(org, source_system_id, external_event_id)` → caught at intake (`200 DUPLICATE`). Different event ID but same `(org, contract_id, version_number)` with identical payload hash → idempotent no-op. Different content for same `version_number` → quarantine `AMENDMENT_VERSION_CONFLICT` (never overwrite an executed version). |
| C7 | **Conflicting contract number across two suppliers** | Incoming `CONTRACT` for Supplier B uses `contract_number` already owned by Supplier A (`uq_contracts_org_number`). Quarantine as `CONFLICTING_CONTRACT_NUMBER` with existing `contract_id` in `validation_errors`. |
| C8 | **Price schedule & SLA snapshot immutability** | Amendment changes SKU unit price from USD 412 to USD 430. `v1.0.price_schedule_snapshot` retains USD 412; `v2.0.price_schedule_snapshot` stores USD 430; `contracts.price_schedule` projects USD 430 (and `effective_from` defines when USD 430 begins). Future-dated amendments (`effective_from > today`) are stored as `Scheduled` / `Executed Pending Effective Date` (`is_current = FALSE`) until effective date! |
| C9 | **Renewal / expiration / termination** | Renewal extends `expiration_date` (via new amendment version or header update with `auto_renew`). Termination sets `status = 'Terminated'` and records `effective_to` on active version — never hard-deletes; existing open cases remain actionable. |
| C10 | **Historical assurance run preservation** | Add nullable `assurance_runs.contract_version_id` composite FK (populated going forward by Goods/Services engines when a contract is present; untouched for legacy rows). Existing runs remain immutable and traceable to their `result_payload` and exact version snapshot. |

---

## 10. External Mapping Strategy `[PROPOSED DESIGN]`

### 10.1 Keep the Two-Table Architecture (Decision D-2)
- **Preserve `external_entity_mappings` (suppliers)** and **`external_master_mappings` (non-supplier masters)** `[VERIFIED EXISTING]`. Merging them into one polymorphic table would break Milestone 1 API compatibility, violate Task 2A.1's FK-integrity decision, and weaken `supplier_id NOT NULL`.
- Add a **unified backend mapping service facade** (`backend/app/modules/integrations/mapping_service.py`) exposing common list/filter/verify/deprecate operations across both tables.

### 10.2 Targeted Additive Enhancements
1. **Backfill `source_system_id`:** For legacy `external_entity_mappings` rows where `source_system_id IS NULL`, add a deterministic migration/backfill script matching `source_system` name to `source_systems.name` (or leaving `NULL` flagged as `LEGACY_UNBOUND` for admin review).
2. **Lifecycle & authority columns:** Add `mapping_status` (`ACTIVE | DEPRECATED | MERGED`, default `ACTIVE`) and `is_primary_source` (`BOOLEAN`, default `FALSE`) to `external_entity_mappings` and `external_master_mappings`.
3. **Optional `CONTRACT_VERSION` arc:** Extend `external_master_mappings` only if external CLM systems send independent version/amendment IDs distinct from `(contract_id, version_number)` — add nullable `contract_version_id` FK and update `ck_ext_master_map_entity_type` & `ck_ext_master_map_target_arc` (or store directly on `contract_versions.external_record_id` — simpler and avoids extra arc complexity!).
4. **Fix `POST /api/v1/integrations/mappings` (`suppliers.py:353`):** Resolve/accept optional `source_system_id`, wrap duplicate inserts to return `409 MAPPING_ALREADY_EXISTS`, and preserve backwards compatibility for callers passing `sourceSystem` string.
5. **Fix `resolve_quarantined_record()` (`quarantine.py:155-168`):** When `resolved_contract_id` is supplied with `action = 'MAP_PENDING_REPLAY'` and `raw_payload` contains `externalContractId` (or `externalRecordId`), auto-create/verify the corresponding `ExternalMasterMapping` row (`entity_type='CONTRACT'`).

---

## 11. Quarantine and Exception Lifecycle `[PROPOSED DESIGN]`

`quarantined_records.quarantine_reason_code` is currently an unconstrained `String(64)` (`canonical.py:511`), so introducing standardized reason codes requires **no DB constraint change** — only a typed `QUARANTINE_REASON_CODES` constant registry in `schemas.py`.

### 11.1 Standardized Reason Code Catalog (12 Cases)

| Reason Code | Trigger | Auto-Replay Eligible? | Recommended Operator Action |
|---|---|---|---|
| `UNMAPPED_SUPPLIER` | Existing: transaction references unknown external vendor | After mapping | Map to existing supplier → replay |
| `UNMAPPED_SUPPLIER_NON_AUTHORITATIVE` | New: QMS/Email/DMS sends unknown supplier | After mapping | Map to ERP supplier (or suppress) |
| `UNVERIFIED_SUPPLIER_MAPPING` | New: mapping exists with `verified=FALSE` | After verify | Verify mapping → replay |
| `AMBIGUOUS_SUPPLIER_MATCH` | New: same `normalized_name` as existing supplier(s) | No (human decision) | `MAP_PENDING_REPLAY` or `CREATE_NEW_AND_REPLAY` |
| `CONFLICTING_TAX_ID_OR_DUNS` | New: shared `tax_id` or `duns_number` | No (human decision) | `MAP_PENDING_REPLAY` or `CREATE_NEW_AND_REPLAY` |
| `CONFLICTING_SUPPLIER_CODE` | New: `code` matches unmapped supplier | No | `MAP_PENDING_REPLAY` or suppress |
| `MISSING_REQUIRED_FIELDS` | New: missing mandatory payload field(s) | No (needs new event) | Fix in source system & resend, or suppress |
| `UNMAPPED_PARENT_SUPPLIER` | New: `CONTRACT` arrives before `SUPPLIER` | **Yes** (once supplier arrives) | Wait for supplier sync → replay |
| `CONFLICTING_CONTRACT_NUMBER` | New: `contract_number` owned by different supplier | No | Inspect in CLM/ERP; map or suppress |
| `OUT_OF_ORDER_AMENDMENT` | New: amendment `v3` arrives before `v2` (or before base) | **Yes** (once predecessor arrives) | Wait for missing version → replay |
| `AMENDMENT_VERSION_CONFLICT` | New: same `version_number` with different content | No | Legal/admin review; suppress or issue corrected version |
| `SOURCE_EVENT_CONFLICT` | Existing: same `external_event_id`, different SHA-256 | No | Forensic review; suppress |
| `STALE_UPDATE_IGNORED` | New (if quarantined per D-3): older `source_updated_at` | No | Suppress / auto-close |
| `UNSUPPORTED_CURRENCY` | Existing/New: currency not in ISO-4217/governance policy | No | Fix in source or policy |
| `MAX_RETRIES_EXCEEDED` | Existing: transient error budget exhausted | **Yes** | Fix root cause → replay |

### 11.2 Extended Resolution Actions & Statuses
Extend `QuarantineResolveRequest.action` (`schemas.py:110`) from `["MAP_PENDING_REPLAY", "SUPPRESS"]` to:
- `MAP_PENDING_REPLAY` — Link to existing `supplier_id` or `contract_id`, create/verify mapping, transition to `MAPPED_PENDING_REPLAY`.
- `CREATE_NEW_AND_REPLAY` — Explicitly authorize creating a distinct new `Supplier` (overriding `AMBIGUOUS_SUPPLIER_MATCH` / `CONFLICTING_TAX_ID_OR_DUNS` with recorded operator justification + audit log), transition to `MAPPED_PENDING_REPLAY` (with `resolution_metadata.allowCreate = true`).
- `VERIFY_MAPPING_AND_REPLAY` — Mark existing unverified mapping `verified = TRUE`, transition to `MAPPED_PENDING_REPLAY`.
- `SUPPRESS` — Close as ignored with mandatory `resolution_note` (`SUPPRESSED`).

Expand `replay_quarantined_records()` (`quarantine.py:221-224`) auto-eligible `OPEN` codes to include `UNMAPPED_PARENT_SUPPLIER` and `OUT_OF_ORDER_AMENDMENT`.

---

## 12. Target Architecture Diagrams `[PROPOSED DESIGN]`

### 12.1 End-to-End Integration-First Ingestion Flow

```mermaid
flowchart LR
    ERP["ERP System (Supplier Master, PO, GRN, Inv)"]
    CLM["CLM System (Contracts, Amendments)"]
    QMS["QMS / Email / DMS (Refs, Certs, PDFs)"]
    CSV["Controlled Bulk CSV/XLSX Fallback"]

    WH["Signed Webhook API (HMAC-SHA256)"]
    EV["Events API (/integrations/events)"]
    POLL["Adapter / Poll Runner (SourceAdapter)"]
    BULK["Bulk Import API (Dry-Run + Commit)"]

    INTAKE["Intake Service (SHA-256 + Savepoint)"]
    IE[("ingestion_events (Immutable Log)")]
    WORKER["Worker (Lease + Retry + Backoff)"]
    NORM["Normalizer + Identity Resolver (Advisory Lock)"]
    QUAR[("quarantined_records (Review & Replay)")]

    SUP[("suppliers + external_entity_mappings")]
    CON[("contracts + contract_versions + external_master_mappings")]
    AUD[("audit_logs (Append-Only)")]

    ERP --> WH
    ERP --> POLL
    CLM --> WH
    CLM --> EV
    QMS --> EV
    CSV --> BULK

    WH --> INTAKE
    EV --> INTAKE
    POLL --> INTAKE
    BULK --> INTAKE

    INTAKE --> IE
    IE --> WORKER
    WORKER --> NORM
    NORM -->|"Resolved"| SUP
    NORM -->|"Resolved"| CON
    NORM -->|"Ambiguous / Missing Parent"| QUAR
    QUAR -->|"Resolve + Bounded Replay"| WORKER
    NORM --> AUD
    QUAR --> AUD
```

### 12.2 Supplier Identity Resolution Decision Tree

```mermaid
flowchart TD
    START["Incoming SUPPLIER Event"] --> LOCK["Acquire pg_advisory_xact_lock"]
    LOCK --> M1{"Verified ACTIVE mapping for (org, source, ext_id)?"}
    M1 -->|"Yes"| STALE{"source_updated_at >= existing?"}
    STALE -->|"Yes"| UPD["Update ERP-owned fields (preserve SCC fields)"]
    STALE -->|"No"| IGN["Ignore stale update + audit"]
    M1 -->|"No"| M2{"Unverified mapping exists?"}
    M2 -->|"Yes"| Q1["Quarantine: UNVERIFIED_SUPPLIER_MAPPING"]
    M2 -->|"No"| IDCHK{"tax_id or duns_number match in org?"}
    IDCHK -->|"Yes"| Q2["Quarantine: CONFLICTING_TAX_ID_OR_DUNS"]
    IDCHK -->|"No"| NMCHK{"code or normalized_name match in org?"}
    NMCHK -->|"Yes"| Q3["Quarantine: AMBIGUOUS_SUPPLIER_MATCH / CODE"]
    NMCHK -->|"No"| AUTH{"Source authoritative for SUPPLIER?"}
    AUTH -->|"No"| Q4["Quarantine: UNMAPPED_SUPPLIER_NON_AUTHORITATIVE"]
    AUTH -->|"Yes"| REQ{"Required fields present?"}
    REQ -->|"No"| Q5["Quarantine: MISSING_REQUIRED_FIELDS"]
    REQ -->|"Yes"| INS["Insert Supplier + Verified Primary Mapping"]
```

### 12.3 Contract Versioning & Amendment Lifecycle

```mermaid
flowchart LR
    BASE["v1.0 BASE (seq=1, is_current=false, Superseded)"]
    A1["v2.0 AMD-01 (seq=2, is_current=true, Executed Active)"]
    A2["v3.0 AMD-02 (seq=3, is_current=false, Pending Effective Date)"]
    PROJ["contracts (Current Projection: current_version_id = v2.0)"]
    RUN1["AssuranceRun #101 (contract_version_id = v1.0, Immutable)"]
    RUN2["AssuranceRun #102 (contract_version_id = v2.0, Immutable)"]

    BASE -->|"supersedes_version_id"| A1
    A1 -->|"supersedes_version_id"| A2
    A1 -->|"projected to"| PROJ
    RUN1 -.->|"governed by"| BASE
    RUN2 -.->|"governed by"| A1
```

### 12.4 Additive ER Additions (Migration `0006`)

```mermaid
erDiagram
    LEGAL_ENTITIES ||--o{ SUPPLIERS : "legal_entity_id (nullable)"
    LEGAL_ENTITIES ||--o{ CONTRACTS : "legal_entity_id (nullable)"
    SOURCE_SYSTEMS ||--o{ SUPPLIERS : "source_system_id (nullable)"
    SOURCE_SYSTEMS ||--o{ CONTRACTS : "source_system_id (nullable)"
    SOURCE_SYSTEMS ||--o{ CONTRACT_VERSIONS : "source_system_id (nullable)"
    CONTRACTS ||--o{ CONTRACT_VERSIONS : "contract_id"
    CONTRACT_VERSIONS ||--o| CONTRACTS : "current_version_id"
    CONTRACT_VERSIONS ||--o| CONTRACT_VERSIONS : "supersedes_version_id"
    DOCUMENTS ||--o{ CONTRACT_VERSIONS : "document_id (nullable)"
    CONTRACT_VERSIONS ||--o{ ASSURANCE_RUNS : "contract_version_id (nullable)"
    CONTRACTS ||--o{ CONTRACTS : "parent_contract_id (nullable)"
```

---

## 13. Proposed API Contracts `[PROPOSED DESIGN]`

> **Notice:** All endpoints below are **proposed** and do **not** yet exist. All monetary values in new/updated contracts MUST be serialized as **decimal-safe strings** (e.g., `"450000.0000"`), with `null` representing unavailable values (never `0` or JS `float`). Existing response keys on `GET /suppliers` and `GET /contracts` are preserved additively for backwards compatibility (with `*Decimal` companion fields or gradual UI migration).

### 13.1 Signed Webhook Receiver
- `POST /api/v1/integrations/webhooks/{system_code}`
- **Auth:** HMAC-SHA256 header `X-SCC-Signature: t=<unix_ts>,v1=<hex_sig>` verified against secret referenced by `source_systems.webhook_secret_ref` (resolved from env/vault, **never** stored plaintext in DB). Reject timestamp skew > 300s (`401 WEBHOOK_TIMESTAMP_EXPIRED`) and invalid signature (`401 WEBHOOK_SIGNATURE_INVALID`).
- **Tenant resolution:** Lookup `source_systems` by `system_code` + header `X-SCC-Org-Code` (or signed path token) under controlled RLS bypass, then immediately scope session to `organization_id`.
- **Response:** `202 Accepted` (envelope queued into `ingestion_events`) or `200 OK` (`DUPLICATE`).

### 13.2 Controlled Bulk Import (Fallback)
- `POST /api/v1/integrations/bulk-import/{entity_type}` (`entity_type` in `suppliers | contracts`)
- **Permission:** `supplier:bulk_import` / `contract:bulk_import`. Supports `?dry_run=true` (default `true` for preview!).
- **Body:** `multipart/form-data` (CSV/XLSX, max 5 MB, max 2,000 rows) + `source_system_id` (a `MANUAL_IMPORT` source).
- **Behavior:** Translates each valid row into a standard `IngestionEventEnvelopeIn` under an `IngestionBatch` (`ingestion_mode='MANUAL_UPLOAD'`), so bulk import shares the **exact same** identity resolution, dedupe, quarantine, and audit pipeline.

### 13.3 Supplier & Contract Updates / Versions
- `PATCH /api/v1/suppliers/{supplier_id}` — Permission: `supplier:update`. Supports `Idempotency-Key`. For `record_origin='INTEGRATED'`, allows updating only SCC-owned fields (`riskLevel`, `accountOwner`, `notes`, `monitoringEnabled`, `tier`, `category`); returns `409 SOURCE_OWNED_FIELD_LOCKED` if caller attempts to overwrite ERP-owned fields (unless `forceOverride=true` with `admin` role + mandatory reason + audit log).
- `PATCH /api/v1/contracts/{contract_id}` — Permission: `contract:update`. Supports `Idempotency-Key`. Same field-ownership guard for `INTEGRATED` contracts.
- `GET /api/v1/contracts/{contract_id}/versions` — Returns ordered `ContractVersion` list (`sequence_number DESC`) including `versionNumber`, `version` (legacy alias), `sequenceNumber`, `amendmentCode`, `title`, `status`, `isCurrent`, `effectiveFrom`, `effectiveTo`, `commercialDelta` (decimal string), `currency`, `changeSummary`, `modifiedClauses`, `supersedesVersionId`, `documentId`, `sourceSystemCode`, `externalVersion`.
- `POST /api/v1/contracts/{contract_id}/versions` — Permission: `contract:update`. Controlled manual/fallback amendment creation (only for `MANUAL` or override-authorized contracts).

### 13.4 Unified Mappings & Quarantine
- `PATCH /api/v1/integrations/mappings/{mapping_id}` — Permission: `mapping:edit` / `mapping:verify`. Toggle `verified`, `monitoringEnabled`, `mappingStatus`, `isPrimarySource`, or bind `sourceSystemId`.
- `PATCH /api/v1/integrations/master-mappings/{mapping_id}` — Permission: `mapping:edit` / `mapping:verify`. Toggle `verified`, `mappingStatus`, `isPrimarySource`.
- `GET /api/v1/integrations/mappings/unified` — Read-only facade returning both supplier and non-supplier mappings with pagination (`limit`, `offset`) and filters (`entityType`, `sourceSystemId`, `verified`, `status`).
- `POST /api/v1/integrations/quarantine/{record_id}/resolve` — Extend existing endpoint with `CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`, and optional `allowCreateJustification`.

### 13.5 Query Filter Additions (Backwards-Compatible)
- `GET /api/v1/suppliers`: add optional `source_system_id`, `record_origin`, `sync_status`, `limit`, `offset` (push `search` into parameterized SQL `ILIKE` instead of Python loop).
- `GET /api/v1/contracts`: add optional `source_system_id`, `record_origin`, `sync_status`, `parent_contract_id`, `limit`, `offset` (push `search` into SQL `ILIKE`).

---

## 14. Supplier and Contract Registry UX Design `[PROPOSED DESIGN]`

Benchmarked against **Sirion (`https://www.sirion.ai/platform/`)** — specifically Sirion's integration-native contract intelligence, master-to-child obligation hierarchy, version/amendment lineage, source-linked provenance badges, and frictionless action from exception to resolution — tailored to SCC's manufacturing supplier assurance domain (no decorative bloat, no Sirion cloning).

### 14.1 Integration-First Hierarchy (Demote Manual Creation)
- **`/suppliers` (`SuppliersPage.tsx`):**
  - Replace the prominent `Onboard Supplier` primary button with a **split header**: primary `Sync from ERP` / `View Integrations` link (or `Import CSV` dropdown) + secondary subtle `+ Manual Supplier (Fallback)` action gated by `supplier:create`.
  - Add a **Quarantine Alert Strip** (shown only when `openSupplierQuarantineCount > 0`) linking directly to `/settings` → Integration Gateway / Quarantine filtered by `SUPPLIER`.
  - Add table columns: `Source` (e.g., `SAP S/4HANA` badge vs `Manual` neutral pill), `External ID`, `Last Synced` (relative timestamp + stale warning icon).
- **`/contracts` (`ContractsPage.tsx`):**
  - Same integration-first hierarchy: demote `Register Contract` to secondary fallback; show `Import CSV` and `Open Quarantine` strip.
  - Add table columns: `Source` (`CLM / ERP / Manual`), `Version` (e.g., `v2.0` + `Current` badge), `Last Synced`, plus `Parent MSA` subtle link when `parentContractId` is set.

### 14.2 Detail Page Enhancements
- **`/suppliers/:id` (`SupplierDetailPage.tsx`):**
  - **Provenance & Field-Ownership Banner:** Displays primary source system, external vendor ID, `source_updated_at`, `last_synced_at`, and clear badge: *"Master identity synced from SAP S/4HANA — edit in ERP; SCC-owned governance fields remain editable here."*
  - **Unified Source Mappings Card:** Shows all linked systems (ERP, QMS, CLM, Email) with `Verified` / `Pending Verification` pills, `Primary` badge, and inline `Verify` action.
- **`/contracts/:id` (`ContractDetailPage.tsx`):**
  - **Fix all 4 verified `amendmentColumns` bugs first** (Task 2D.4.7): read `versionNumber ?? version`, `changeSummary ?? summary`, `(modifiedClauses ?? []).map(...)`, and format negative `commercialDelta` as signed reduction (e.g., `-\$18,000`) using decimal-string formatter (zero `Number()`/`parseFloat()`).
  - **Version Lineage & Comparison Drawer:** Displays ordered `v1.0 → v2.0 → v3.0 (Pending)` timeline, `Supersedes` link, attached executed PDF link (when `documentId` is set), and read-only side-by-side snapshot view of `price_schedule_snapshot` / `sla_terms_snapshot`.
  - **Obligations Version Filter:** Filter obligations by `contractVersionId` (already supported in schema!).

---

## 15. Security, Tenant Isolation and Audit Design `[PROPOSED DESIGN]`

1. **Transaction-local RLS:** Reuse Task 2D.3.4 `set_rls_org_context()` / `rls_org_session()` and `after_begin` hook on every new endpoint, webhook handler, bulk-import worker, and replay path.
2. **Webhook tenant binding & secret hygiene:** Store only `webhook_secret_ref` (e.g., `"ENV:SCC_WEBHOOK_SECRET_SAP_01"`) on `source_systems` — never plaintext secrets in DB, API responses, `config_metadata`, or `audit_logs`. Use constant-time `hmac.compare_digest()`. Enforce timestamp replay window (≤ 300s) + payload size cap (2 MB) + rate limit.
3. **Concurrency safety:** Use `pg_advisory_xact_lock` (following `engine.py:172`) keyed on `(organization_id, entity_type, key)` before supplier/contract upsert and before incrementing `contract_versions.sequence_number` / flipping `is_current`. Combine with DB unique constraints + `db.begin_nested()` savepoints for race safety.
4. **Immutability:** Preserve `trg_ingestion_events_immutable` and append-only `audit_logs` trigger. Add `trg_contract_versions_immutable` for executed/superseded versions.
5. **RBAC:** Add granular permissions in `backend/app/core/security.py`: `supplier:update`, `contract:update`, `supplier:bulk_import`, `contract:bulk_import`, `mapping:verify`, `supplier:override_source_fields`, `contract:override_source_fields`.
6. **Audit logging:** Every automated create/update/stale-ignore, manual override, webhook signature failure, bulk-import batch, mapping verification, quarantine resolution (`CREATE_NEW_AND_REPLAY` with justification), and version supersession writes an append-only `audit_logs` record with `before_state` / `after_state`, `trace_id`, and actor (or system principal for worker/webhook).
7. **Bulk upload safety:** Neutralize CSV formula injection (`=`, `+`, `-`, `@` prefixes) on export/display; enforce strict row/byte limits (2,000 rows / 5 MB); validate UTF-8; parse monetary columns strictly with `Decimal` (reject `NaN`/`Infinity`).

---

## 16. Comprehensive Test Matrix `[PROPOSED DESIGN]`

### 16.1 Supplier Tests (`backend/tests/test_supplier_integration_2d43.py`)
- S1–S8 end-to-end (new ERP supplier, exact mapped update, same-name collision quarantine, shared Tax ID/DUNS quarantine, multi-source linking without cross-source overwrite, stale update ignored, deactivation/suspension without hard delete, minimal/partial payload with nullable fields + missing `legalName` quarantine).
- `resolve_supplier_id()` rejects unverified mapping (`UNVERIFIED_SUPPLIER_MAPPING`).
- Concurrent identical/distinct `SUPPLIER` events under `pg_advisory_xact_lock` (no duplicate suppliers, no 500).
- `PATCH /suppliers/{id}` blocks ERP-owned field edits on `INTEGRATED` suppliers (`409 SOURCE_OWNED_FIELD_LOCKED`), allows SCC-owned fields, allows authorized override with audit log.
- Cross-tenant RLS isolation: Org B cannot read, map, or collide with Org A's supplier `tax_id`, `duns_number`, `code`, or `normalized_name`.

### 16.2 Contract & Versioning Tests (`backend/tests/test_contract_integration_2d44.py`)
- C1–C10 end-to-end (base contract, contract-before-supplier quarantine + replay, metadata-only update, sequential amendment, out-of-order amendment quarantine + replay, duplicate vs conflicting amendment version, conflicting `contract_number` across suppliers, price schedule/SLA snapshot immutability, future-dated amendment not promoted to `is_current`, renewal/termination, historical `AssuranceRun.contract_version_id` preservation).
- `trg_contract_versions_immutable` blocks mutating `price_schedule_snapshot` / `commercial_delta` on `Executed Active` / `Superseded` rows, while allowing `is_current` flip and initial `document_id` attach.
- Partial unique index prevents two `is_current = TRUE` rows for the same contract.
- Negative `commercial_delta` persisted and returned accurately as signed decimal string.
- Cross-tenant RLS isolation on `contracts` and `contract_versions`.

### 16.3 Integration, Webhook, Bulk & Mapping Tests (`backend/tests/test_integration_channels_2d45.py`)
- Signed webhook: valid HMAC (`202`), duplicate (`200`), bad signature (`401`), expired timestamp (`401`), oversized payload (`413`), secret never leaked in response/logs/audit.
- Bulk CSV import: `dry_run=true` commits 0 rows and returns per-row diagnostics; `dry_run=false` creates `IngestionBatch` (`MANUAL_UPLOAD`) and routes through standard pipeline; partial-invalid CSV quarantines bad rows without aborting valid rows.
- `resolve_quarantined_record()` creates verified `ExternalMasterMapping` for resolved contract; `CREATE_NEW_AND_REPLAY` creates distinct supplier and logs justification.
- `POST /integrations/mappings` returns `409` on duplicate; unified mapping facade returns both supplier and master mappings; `PATCH` verifies/deprecates mappings.
- Migration `0006` upgrade → downgrade → upgrade round-trip on isolated test DB + metadata/DB parity check.
- Full regression of existing 56+ backend tests (Goods, Services, RLS 2D.3.4, Milestone 1).

### 16.4 Frontend Tests (`src/features/suppliers/__tests__/`, `src/features/contracts/__tests__/`)
- `SuppliersPage`: renders source/origin/sync badges, demoted manual CTA, quarantine alert banner when count > 0, `sourceSystem`/`recordOrigin` filters.
- `ContractsPage`: renders source/version/sync badges, demoted manual CTA, quarantine alert banner.
- `ContractDetailPage`: regression tests for all 4 DTO fixes (`versionNumber` & `version` fallback, `changeSummary` & `summary` fallback, omitted `modifiedClauses` does **not** throw, negative `commercialDelta` renders signed reduction — never `'Terms Only ($0)'`), decimal-string display (no `Number()`/`parseFloat()`), version lineage ordering.
- `SupplierDetailPage`: provenance banner, field-ownership notice, multi-source mapping cards.
- Static guard: zero `Number()`/`parseFloat()` on monetary display fields, zero silent mock fallback.

---

## 17. Schema Gap Matrix

*All proposed changes are additive and targeted for Migration `0006_supplier_contract_integration_first.py` (with `0001`–`0005` untouched).*

| Table | Column / Constraint / Index / Trigger | Current State | Gap / Rationale | Proposed Change (`0006`) |
|---|---|---|---|---|
| `suppliers` | `normalized_name` | Missing | Deterministic collision detection | `String(255) NULL` (backfilled on upgrade, then indexed) |
| `suppliers` | `legal_entity_id` | Missing | Enterprise org hierarchy | `Uuid NULL` + composite FK `(org_id, legal_entity_id)` → `legal_entities` |
| `suppliers` | `record_origin` | Missing | Distinguish `MANUAL \| INTEGRATED \| SEED` | `String(16) NOT NULL DEFAULT 'MANUAL'` + check constraint |
| `suppliers` | `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `sync_status`, `updated_at` | Missing | Provenance, staleness guard, UI sync status | Nullable provenance cols + composite FK to `source_systems`; `sync_status` default `'UNSYNCED'`; `updated_at` default `utcnow` |
| `suppliers` | `duns_number`, `tax_id`, `category`, `tier`, `country`, `region`, `headquarters`, `account_owner` | `NOT NULL` (no default) | Blocks partial ERP payloads | Alter to `NULL` (or keep `country` nullable + safe default) — preserve existing rows |
| `suppliers` | Lookup indexes | Missing | Fast candidate lookup | Non-unique indexes on `(org_id, normalized_name)`, `(org_id, tax_id)`, `(org_id, duns_number)`, `(org_id, source_system_id, external_record_id)` |
| `contracts` | `legal_entity_id`, `parent_contract_id`, `current_version_id` | Missing | Hierarchy & active version pointer | Nullable `Uuid` + composite FKs (`ON DELETE RESTRICT` / `DEFERRABLE` for `current_version_id`) |
| `contracts` | `record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `sync_status`, `updated_at` | Missing | Provenance & staleness guard | Same pattern as `suppliers` |
| `contracts` | `expiration_date`, `contract_owner`, `legal_reviewer` | `NOT NULL` | Blocks evergreen / draft CLM contracts | Alter to `NULL` |
| `contract_versions` | `sequence_number` | Missing | Safe numeric ordering (`v10 > v2`) | `Integer NULL` (backfilled per contract via `ROW_NUMBER()`, then `NOT NULL` + `UNIQUE (org_id, contract_id, sequence_number)`) |
| `contract_versions` | `supersedes_version_id`, `document_id` | Missing | Lineage & executed PDF link | Nullable `Uuid` + composite FKs |
| `contract_versions` | `is_current` | Missing | Single active version per contract | `Boolean NOT NULL DEFAULT FALSE` (backfill latest per contract `TRUE`) + partial unique index `(org_id, contract_id) WHERE is_current = TRUE` |
| `contract_versions` | `price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot`, `modified_clauses` | Missing | Point-in-time term preservation & UI contract | `JSONB` (default `{}` / `[]`) |
| `contract_versions` | `source_system_id`, `external_record_id`, `external_version`, `source_updated_at` | Missing | Provenance | Nullable cols + composite FK |
| `contract_versions` | `trg_contract_versions_immutable` | Missing | Protect executed/superseded versions | PostgreSQL `BEFORE UPDATE OR DELETE` trigger |
| `external_entity_mappings` | `mapping_status`, `is_primary_source` | Missing | Multi-source authority & deprecation | `String(16) NOT NULL DEFAULT 'ACTIVE'` + check; `Boolean NOT NULL DEFAULT FALSE` |
| `external_master_mappings` | `mapping_status`, `is_primary_source` | Missing | Multi-source authority & deprecation | Same as above |
| `assurance_runs` | `contract_version_id` | Missing | Historical version traceability | Nullable `Uuid` + composite FK to `contract_versions` |
| `source_systems` | `webhook_secret_ref` | Missing | Secret reference without plaintext storage | `String(200) NULL` |
| `quarantined_records` | `resolution_metadata` | Missing | Store `allowCreate` / override metadata | `JSONB NOT NULL DEFAULT '{}'` |

---

## 18. Risk and Decision Register

| ID | Risk / Topic | Severity | Mitigation / Options | Status |
|---|---|---|---|---|
| R-1 | **Circular FK between `contracts.current_version_id` and `contract_versions.contract_id`** | Medium | Declare `fk_contracts_org_current_version` as `DEFERRABLE INITIALLY DEFERRED` (and insert `Contract` with `current_version_id=NULL`, then insert `v1.0`, then update `current_version_id` in same transaction). | `PROPOSED DESIGN` |
| R-2 | **Legacy `external_entity_mappings` rows with `source_system_id IS NULL`** | Medium | Backfill via `source_systems.name` match where unambiguous; keep fallback scoped to matching `source_system` string only (not cross-system) and display `Legacy Unbound` warning in UI. | `PROPOSED DESIGN` |
| R-3 | **Breaking existing Milestone 1 `POST /suppliers` or `POST /contracts` callers / tests** | High | Keep existing endpoints, request fields, and `Idempotency-Key` intact; all new response fields are additive; preserve existing `float` fields alongside new decimal-string fields until UI migrates. | `PROPOSED DESIGN` |
| R-4 | **`ContractDetailPage.tsx:332` runtime `TypeError` on `modifiedClauses.map`** | High | Fix in Task 2D.4.6/2D.4.7 by returning `modifiedClauses: []` from backend **and** adding optional chaining on frontend. | `VERIFIED GAP` |
| R-5 | **Enforcing `verified=True` in `resolve_supplier_id()` could break existing tests/fixtures** | Medium | Audit all existing fixtures/seeds before 2D.4.2; ensure seeded `ExternalEntityMapping` rows have `verified=True` (already true in `quarantine.py:150` and `suppliers.py:381`). | `PROPOSED DESIGN` |
| R-6 | **Overwriting `contracts.price_schedule` via future-dated amendment** | High | Only project onto `contracts` when `effective_from <= current_date` and `status = 'Executed Active'`; store future-dated amendments as `Pending Effective Date` (`is_current = FALSE`). | `PROPOSED DESIGN` |
| R-7 | **Multi-currency `Contract` vs `governance.py` / `money.py`** | Medium | Validate against existing ISO-4217 / `governance.py` policy; do **not** silently expand supported currencies (preserves Task 2B decision D5). | `PROPOSED DESIGN` |

---

## 19. Sequential Implementation Roadmap (Tasks 2D.4.1–2D.4.8)

*Note on migrations:* Consolidating all additive schema changes into **one migration (`0006`)** in Task 2D.4.2 is cleaner and avoids churn across `contract_versions` and `contracts` (or it can be split into `0006` for Suppliers/Mappings in 2D.4.3 and `0007` for Contracts/Versions in 2D.4.4 — see Decision D-4). Recommended: **single consolidated additive migration `0006` in 2D.4.2**.

| Task | Scope | Key Modules | Schema / Migration | Dependencies | Acceptance Criteria | Regression Risks & Exclusions |
|---|---|---|---|---|---|---|
| **2D.4.1** | Read-only audit & architecture design (this document) | `docs/architecture/` only | None | 2D.3.7-R2 | 20-section report delivered; zero code/DB edits | Excludes all implementation |
| **2D.4.2** | Additive schema, models, RBAC permissions & `resolve_supplier_id` hardening | `entities.py`, `canonical.py`, `0006_*.py`, `security.py`, `identity.py`, `quarantine.py` (contract mapping fix) | **Migration `0006`** (additive, reversible, RLS preserved, `trg_contract_versions_immutable`) | 2D.4.1 approval + D-1..D-5 | `0006` upgrade→downgrade→upgrade passes; metadata parity passes; `resolve_supplier_id` requires `verified=True`; existing 56+ tests pass | Do not modify `0001`–`0005`, `money.py`, `governance.py`, or assurance engines |
| **2D.4.3** | Supplier identity resolution, upsert pipeline, `PATCH /suppliers/{id}` & fixtures | `schemas.py`, `normalizer.py`, `supplier_ingestion.py` (new), `suppliers.py`, `quarantine.py`, `manufacturing_scenarios.json` | None (uses `0006`) | 2D.4.2 | All 8 supplier scenarios pass; `pg_advisory_xact_lock` race test passes; `PATCH` field-ownership enforced; cross-tenant RLS tests pass | Excludes frontend & webhooks |
| **2D.4.4** | Contract & amendment ingestion, versioning, snapshots & `PATCH /contracts/{id}` | `schemas.py`, `normalizer.py`, `contract_ingestion.py` (new), `contracts.py`, `assurance_runs` version link | None (uses `0006`) | 2D.4.3 | All 10 contract scenarios pass; immutability trigger verified; `GET /contracts/{id}/versions` returns aligned DTO with `modifiedClauses` & decimal strings | Do not alter Goods/Services 20+ rule calculations; only populate nullable `contract_version_id` on new runs |
| **2D.4.5** | Mapping facade, `PATCH` mapping endpoints, `SourceAdapter` registry & quarantine actions | `mapping_service.py` (new), `registry.py`, `integrations.py`, `suppliers.py` (`409` fix), `quarantine.py` | None | 2D.4.2 | Unified mapping API works; `CREATE_NEW_AND_REPLAY` & `VERIFY_MAPPING_AND_REPLAY` work; `MockFixtureSourceAdapter` registered via registry | Excludes real ERP/CLM adapters |
| **2D.4.6** | Signed webhook receiver (HMAC-SHA256) & controlled bulk CSV/XLSX import (dry-run + commit) | `webhooks.py` (new), `bulk_import.py` (new), `integrations.py` | None | 2D.4.3, 2D.4.4 | HMAC verified with constant-time compare & 300s skew window; no secrets in DB/logs; bulk dry-run & commit route through `ingestion_events` | Excludes n8n, MCP, LangGraph, external schedulers |
| **2D.4.7** | Frontend TypeScript contracts, services & integration-first Supplier/Contract Registry UX + 4 DTO bug fixes | `src/types/`, `src/services/`, `SuppliersPage`, `SupplierDetailPage`, `ContractsPage`, `ContractDetailPage` | None | 2D.4.3–2D.4.6 | Manual CTAs demoted to fallback; source/version/sync columns & quarantine banners shown; all 4 `ContractDetailPage` amendment bugs fixed; decimal-string display only; Vitest + `tsc` + `vite build` pass | Excludes redesign of unrelated modules |
| **2D.4.8** | End-to-end verification, browser walkthrough & regression sign-off | `backend/tests/`, `src/**/__tests__/`, E2E report | None | 2D.4.7 | Full ERP/CLM → webhook/bulk → quarantine → replay → UI → assurance run verification; zero regressions; report saved in `docs/architecture/` | Excludes production deployment / commit unless requested |

---

## 20. Explicit Open Questions Requiring Product / Architecture Approval `[REQUIRES DECISION]`

1. **D-1 — Strong-identifier auto-linking vs strict quarantine:** When an unmapped `SUPPLIER` event matches an existing supplier on **all** of `(tax_id, duns_number, country, normalized_name)`, should SCC auto-link it or still quarantine as `AMBIGUOUS_SUPPLIER_MATCH` for human confirmation? *(Recommended: **strict quarantine** for Phase 2D.4 to avoid false merges across subsidiaries/M&A.)*
2. **D-2 — Preserve two-table mapping vs unify into one table:** Confirm keeping `external_entity_mappings` (suppliers) + `external_master_mappings` (non-suppliers) behind a unified read/service facade rather than replacing them with a single polymorphic table. *(Recommended: **keep two tables**, preserving Task 2A.1 FK integrity and Milestone 1 compatibility.)*
3. **D-3 — Stale/out-of-order update disposition:** When an update arrives with `source_updated_at < existing.source_updated_at`, should it be (a) marked `PROCESSED` with `stale_ignored = true` + audit log (cleaner queue), or (b) placed in `quarantined_records` as `STALE_UPDATE_IGNORED` (higher operator noise)? *(Recommended: **(a) ignore + audit log**, configurable per source later.)*
4. **D-4 — Single migration `0006` vs split `0006`/`0007`:** Confirm whether to apply all additive schema changes in a single reversible migration `0006` during Task 2D.4.2, or split supplier/mapping (`0006` in 2D.4.3) and contract/version (`0007` in 2D.4.4). *(Recommended: **single `0006` in 2D.4.2** to keep schema review atomic.)*
5. **D-5 — Authoritative source-system field-ownership override policy:** On `INTEGRATED` suppliers/contracts, should `PATCH` completely reject edits to ERP/CLM-owned fields, or allow a `Platform Administrator` override with a mandatory justification and audit log? *(Recommended: **allow Platform Admin override** with mandatory reason + `forceOverride=true` + audit log; block for all other roles with `409 SOURCE_OWNED_FIELD_LOCKED`.)*
6. **D-6 — Webhook tenant lookup & secret source:** Confirm identifying the tenant on `POST /api/v1/integrations/webhooks/{system_code}` via `X-SCC-Org-Code` header + per-source `webhook_secret_ref` resolved from environment variables (until a cloud vault is added in a later phase).
