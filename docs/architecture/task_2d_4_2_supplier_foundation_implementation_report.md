# Task 2D.4.2 — Supplier Foundation & Shared Schema Implementation Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, uncommitted local working tree)
- **Date:** 2026-12-17
- **Migration Revision:** `0006_supplier_foundation` (file: `backend/alembic/versions/0006_supplier_identity_provenance.py`, revises `0005_services_assurance`)
- **Status:** Complete — All approved scope implemented and verified (`62 passed, 0 failed` backend; `49 passed, 0 failed` frontend)

---

## 1. Executive Summary

Task 2D.4.2 implemented the approved **supplier foundation and shared mapping lifecycle enhancements** for integration-first supplier discovery and synchronization, strictly bounded to Decisions **D-1 through D-6**:

- **D-1 (Strict supplier identity quarantine):** Added candidate-only normalization (`normalize_supplier_name`) and `find_supplier_identity_candidates()`. Even when `tax_id`, `duns_number`, `code`, and `normalized_name` all match, the engine returns candidate matches for human review and never auto-merges or silently selects a winner.
- **D-2 (Preserve two mapping tables):** Preserved `external_entity_mappings` (supplier-specific) and `external_master_mappings` (non-supplier master entities) with existing exclusive-arc constraints intact.
- **D-3 (Stale update handling):** Added mutable `ingestion_events.processing_outcome` and `compare_source_freshness()`. Older versions, older timestamps, and equal timestamps with identical payloads are marked `processing_status = 'PROCESSED'` with `processing_outcome = 'STALE_UPDATE_IGNORED'`, leave canonical records untouched, preserve the immutable event, do not advance the sync checkpoint watermark, and write an append-only audit record without quarantining. Equal timestamps with conflicting payloads (`EQUAL_TIMESTAMP_CONFLICT`) and missing/uncertain ordering (`UNCERTAIN_ORDERING`) route to `quarantined_records` for review.
- **D-4 (Migration separation):** Implemented **Migration 0006 only** (49 tables preserved; strictly additive to existing tables). Zero contract-versioning changes (deferred to Migration 0007).
- **D-5 (No unrestricted platform override):** No `forceOverride` parameter and no override RBAC permission were introduced.
- **D-6 (Field-level source ownership):** Authoritative ERP fields cannot be overwritten by non-authoritative sources (e.g., QMS, Email, DMS). SCC governance fields cannot be overwritten by any external source system.

---

## 2. Exact Files Created and Modified

### Created (4 files)
1. `backend/alembic/versions/0006_supplier_identity_provenance.py` — Reversible additive migration (`0006_supplier_foundation`, revises `0005_services_assurance`).
2. `backend/app/modules/integrations/supplier_foundation.py` — Name/identifier normalization, candidate discovery, field-level source ownership, deterministic stale-update comparison, stale-guarded supplier update helper, and mapping verification/deactivation helpers with Separation of Duties (SoD).
3. `backend/tests/test_supplier_foundation_2d42.py` — 6 focused test suites covering migration round-trip, identity resolution, D-1 quarantine, D-5/D-6 ownership, D-3 stale updates, mapping integrity, RBAC/SoD, pooled RLS isolation, and append-only triggers.
4. `docs/architecture/task_2d_4_2_supplier_foundation_implementation_report.md` — This completion report.

### Modified (9 backend files)
1. `backend/app/models/entities.py` — Extended `Supplier` (provenance/sync/identity columns, composite FKs, check constraints, indexes, relaxed nullability on 8 optional ERP fields) and `ExternalEntityMapping` (shared lifecycle & verification provenance columns, composite FKs, check constraint, partial unique primary-source index).
2. `backend/app/models/canonical.py` — Extended `ExternalMasterMapping` (shared lifecycle columns, composite FK, check constraint, status index; exclusive-arc untouched) and `IngestionEvent` (mutable `processing_outcome` column + check constraint).
3. `backend/app/modules/integrations/identity.py` — Hardened `resolve_supplier_id()` and `resolve_master_entity()` to enforce `verified is True` and `mapping_status == 'ACTIVE'`, with distinct reason codes (`UNVERIFIED_SUPPLIER_MAPPING`, `INACTIVE_SUPPLIER_MAPPING`, `AMBIGUOUS_IDENTITY`, `UNMAPPED_SUPPLIER`, `UNVERIFIED_MASTER_MAPPING`, `INACTIVE_MASTER_MAPPING`).
4. `backend/app/modules/integrations/normalizer.py` — Extended `NormalizedPersistenceResult` (`STALE_UPDATE_IGNORED`, `NO_OP`, `outcome_detail`) and updated `_persist_supplier_ref()` to scope by `source_system_id`, block inactive mappings and silent supplier reassignments (`CONFLICTING_SUPPLIER_MAPPING`), enforce D-3 staleness checks and D-6 supplier field updates, and store `_payloadSha256` inside `raw_metadata`.
5. `backend/app/modules/integrations/worker.py` — Added `processing_outcome` to `ProcessedEventOutcome`, persisted `event.processing_outcome` on processed/quarantined events, and skipped advancing `source_sync_checkpoints` when `result.action == 'STALE_UPDATE_IGNORED'`.
6. `backend/app/modules/integrations/quarantine.py` — Populated `mapping_status='ACTIVE'`, `verified_by_id`, and `verified_at` when auto-creating `ExternalEntityMapping` during resolution; persisted `event.processing_outcome` and skipped checkpoint advancement on `STALE_UPDATE_IGNORED` during bounded replay.
7. `backend/app/api/v1/integrations.py` — Added `processingOutcome` to `_ser_event()` and `mappingStatus`/`isPrimarySource` to `_ser_master_mapping()`.
8. `backend/app/api/v1/suppliers.py` — Added additive provenance fields to `_serialize_supplier()`, `None`-safe search interpolation in `list_suppliers()`, `normalized_name` + `record_origin='MANUAL'` in `create_supplier()`, and `sourceSystemId`/`isPrimarySource`/`mappingStatus`/`verifiedAt` + tenant-scoped `source_system_id` validation + `409 MAPPING_ALREADY_EXISTS` duplicate protection in `list_external_mappings()` / `create_external_mapping()`.
9. `backend/app/core/security.py` — Added 3 supplier-specific RBAC permissions (`supplier:review_identity_candidates`, `supplier:verify_mapping`, `supplier:manage_integration_exceptions`). No override permission added.

---

## 3. Migration 0006 Details

- **File:** `backend/alembic/versions/0006_supplier_identity_provenance.py`
- **Revision ID:** `0006_supplier_foundation` (24 chars — fits safely within `alembic_version.version_num VARCHAR(32)`)
- **Down Revision:** `0005_services_assurance`
- **Tables Added:** `0` (total remains `49`, matching `Base.metadata.tables`)
- **Existing Data Backfill (PostgreSQL):**
  - Runs under transaction-local `set_config('app.rls_bypass', 'on', true)`.
  - Backfills `suppliers.normalized_name` using `regexp_replace(lower(btrim(legal_name)), ...)` and sets `updated_at = COALESCE(created_at, now())`.
  - Backfills `external_entity_mappings.created_at`, `updated_at`, and `verified_at` (for already-verified rows).
  - Backfills `external_master_mappings.updated_at`.
- **Downgrade Safety:** Drops all new indexes, constraints, composite FKs, and columns in reverse order. Before restoring `nullable=False` on the 8 `suppliers` columns, executes `UPDATE suppliers SET <col> = '' WHERE <col> IS NULL` so downgrade succeeds cleanly even when minimal ERP rows exist.
- **Trigger Preservation:** `trg_ingestion_events_immutable` (`prevent_ingestion_event_mutation()` from `0003`) guards only the 14 immutable identity/payload columns; adding mutable `processing_outcome` requires no trigger rewrite and leaves immutability intact.

---

## 4. Schema Changes with Before/After Explanation

| Table | Before (0005) | After (0006) |
|---|---|---|
| `suppliers` | `duns_number`, `tax_id`, `category`, `tier`, `country`, `region`, `headquarters`, `account_owner` all `NOT NULL` (no defaults). No provenance, sync, `legal_entity_id`, `normalized_name`, or `updated_at`. | Those 8 columns relaxed to `NULL` for minimal legitimate ERP payloads. Added 14 columns (`legal_entity_id`, `normalized_name`, `record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `last_source_payload_sha256`, `sync_status`, `identity_verification_status`, `candidate_review_status`, `provenance_metadata`, `updated_at`), 2 composite FKs (`legal_entities`, `source_systems`), 4 check constraints, 1 partial unique index (`uq_suppliers_org_src_ext_rec`), and 4 non-unique candidate/lookup indexes (`normalized_name`, `tax_id`, `duns_number`, `legal_entity_id`). |
| `external_entity_mappings` | No lifecycle status, no `is_primary_source`, no `verified_by_id`/`verified_at`, no deactivation audit fields, no `created_at`/`updated_at`. | Added 9 columns (`mapping_status` default `'ACTIVE'`, `is_primary_source` default `false`, `verified_by_id`, `verified_at`, `deactivated_at`, `deactivated_by_id`, `deactivation_reason`, `created_at`, `updated_at`), 2 composite FKs to `users`, `ck_ext_mapping_status`, partial unique index `uq_ext_mapping_org_supplier_primary` (`is_primary_source = TRUE AND mapping_status = 'ACTIVE'`), and `ix_ext_mapping_org_status`. |
| `external_master_mappings` | Already had `verified`, `verified_by_id`, `verified_at`, `first_seen_at`, `last_matched_at`, `source_updated_at`, and exclusive-arc constraints. Lacked `mapping_status`, `is_primary_source`, deactivation fields, `updated_at`. | Added 6 columns (`mapping_status` default `'ACTIVE'`, `is_primary_source` default `false`, `deactivated_at`, `deactivated_by_id`, `deactivation_reason`, `updated_at`), composite FK `fk_ext_master_map_org_deactivator`, `ck_ext_master_map_status`, and `ix_ext_master_map_org_status`. Exclusive-arc constraints untouched. |
| `ingestion_events` | `processing_status` had 6 states (`RECEIVED`, `PROCESSING`, `PROCESSED`, `DUPLICATE_IGNORED`, `QUARANTINED`, `FAILED`); no explicit outcome column for `STALE_UPDATE_IGNORED`. | Added nullable mutable `processing_outcome` with `ck_ingestion_events_outcome` (`INSERTED`, `UPDATED`, `STALE_UPDATE_IGNORED`, `DUPLICATE_IGNORED`, `QUARANTINED`, `NO_OP`). |

---

## 5. Supplier Provenance Fields and Rationale

- `legal_entity_id`: Links supplier to `legal_entities` within the same organization via composite FK.
- `normalized_name`: Lowercased, punctuation-stripped name for **candidate discovery only** (never unique, never used for identity resolution or auto-merge).
- `record_origin` (`MANUAL | INTEGRATED | SEED`): Distinguishes manual/seeded suppliers from externally synced records.
- `source_system_id`, `external_record_id`, `external_version`: Identifies the authoritative external supplier record and its version; enforced unique per `(organization_id, source_system_id, external_record_id)` when non-null.
- `source_updated_at`, `last_synced_at`: Tracks when the source system last changed the record vs when SCC last synced it.
- `last_source_payload_sha256`: Enables deterministic D-3 comparison when incoming events share an identical timestamp.
- `sync_status` (`UNSYNCED | SYNCED | STALE_IGNORED | PENDING_REVIEW | CONFLICT | ERROR`): Current synchronization state.
- `identity_verification_status` (`UNVERIFIED | VERIFIED | CANDIDATE_REVIEW | REJECTED`): Tracks whether identity has been human-verified.
- `candidate_review_status` (`NONE | PENDING_REVIEW | RESOLVED | CONFLICT`): Tracks open candidate/conflict review state.
- `provenance_metadata` (JSONB): Stores last event ID, last source code, last check timestamp, and any blocked authoritative fields from non-authoritative sources.
- `updated_at`: Last mutation timestamp.

---

## 6. Mapping Lifecycle Changes

- Both `external_entity_mappings` and `external_master_mappings` share `mapping_status IN ('ACTIVE', 'INACTIVE', 'DEPRECATED', 'MERGED')`, `is_primary_source`, `deactivated_at`, `deactivated_by_id`, `deactivation_reason`, and `updated_at`.
- `uq_ext_mapping_org_supplier_primary` guarantees at most **one** active primary source per `(organization_id, supplier_id)`.
- `verify_supplier_mapping()` checks `mapping_status == 'ACTIVE'`, enforces SoD via `assert_mapping_verification_sod()`, sets `verified=True`, `verified_by_id`, `verified_at`, and writes `SUPPLIER_MAPPING_VERIFIED` to `audit_logs`.
- `deactivate_supplier_mapping()` requires a reason (≥ 3 chars), clears `is_primary_source`, sets `mapping_status`, deactivation metadata, and writes `SUPPLIER_MAPPING_DEACTIVATED` to `audit_logs` (no hard deletion).
- `POST /api/v1/integrations/mappings` validates `source_system_id` belongs to the tenant (`404 SOURCE_SYSTEM_NOT_FOUND`) and checks duplicates before insert (`409 MAPPING_ALREADY_EXISTS`).

---

## 7. `resolve_supplier_id()` Changes

- Extracted `_select_verified_active_supplier()` in `backend/app/modules/integrations/identity.py`.
- Applied to both (1) exact `(organization_id, source_system_id, external_vendor_id)` matches and (2) compatible legacy `(organization_id, source_system_id IS NULL, external_vendor_id)` matches.
- **Outcomes:**
  - Single distinct `supplier_id` among rows where `verified is True` and `mapping_status == 'ACTIVE'` → resolves.
  - Multiple distinct verified active suppliers → raises `QuarantineRequiredError("AMBIGUOUS_IDENTITY", ...)` with `candidateSupplierIds`.
  - Only unverified active rows → raises `QuarantineRequiredError("UNVERIFIED_SUPPLIER_MAPPING", ...)` (or `None` when `required=False`).
  - Only inactive/deprecated/merged rows → raises `QuarantineRequiredError("INACTIVE_SUPPLIER_MAPPING", ...)` (or `None` when `required=False`).
  - No match → raises `QuarantineRequiredError("UNMAPPED_SUPPLIER", ...)` (or `None` when `required=False`).
- `resolve_master_entity()` was also updated to enforce `mapping_status == 'ACTIVE'` (`INACTIVE_MASTER_MAPPING`) and `verified is True` (`UNVERIFIED_MASTER_MAPPING`).

---

## 8. Field-Level Source Ownership Enforcement

Implemented in `backend/app/modules/integrations/supplier_foundation.py`:
- `AUTHORITATIVE_SUPPLIER_FIELDS`: `legal_name`, `duns_number`, `tax_id`, `country`, `region`, `headquarters`, `status`, `primary_contact`, `legal_entity_id`.
- `SCC_GOVERNANCE_SUPPLIER_FIELDS`: `risk_level`, `compliance_score_pct`, `on_time_delivery_pct`, `quality_acceptance_pct`, `notes`, `account_owner`, `monitoring_enabled`, `tier`, `category`, `iso_certifications`, `plants_served`, `last_audit_date`, `annual_contracted_spend`.
- `is_authoritative_supplier_source()`: Returns `True` if the mapping is `is_primary_source=True` (and `ACTIVE`), or `source_system.config_metadata.authoritativeFor` includes `"SUPPLIER"`, or `source_system.domain_type == "ERP"`.
- Non-authoritative sources (e.g., `QMS`) are blocked from overwriting `AUTHORITATIVE_SUPPLIER_FIELDS`; **all** external sources are blocked from overwriting `SCC_GOVERNANCE_SUPPLIER_FIELDS`.
- Blocked fields are recorded in `supplier.provenance_metadata` and logged to `audit_logs` (`SUPPLIER_SOURCE_UPDATE_APPLIED` / `SUPPLIER_SOURCE_UPDATE_BLOCKED`).
- No `forceOverride` / `force_override` parameter exists (verified by signature test).

---

## 9. Stale Update Implementation and Behavior

Implemented in `compare_source_freshness()` and `apply_stale_guarded_supplier_update()`, wired into `_persist_supplier_ref()`, `worker.py`, and `quarantine.py`:
- **Initial baseline** (no prior timestamp or version) → `APPLY`.
- **Older source timestamp** (`incoming < existing`) → `STALE_UPDATE_IGNORED`.
- **Newer timestamp with strictly older numeric/semver version** → `REVIEW_REQUIRED` (`UNCERTAIN_ORDERING`, conflicting signals).
- **Equal timestamp, older version** → `STALE_UPDATE_IGNORED`.
- **Equal timestamp, identical payload SHA-256** → `STALE_UPDATE_IGNORED`.
- **Equal timestamp, differing/unverifiable payload** → `REVIEW_REQUIRED` (`EQUAL_TIMESTAMP_CONFLICT` → quarantine).
- **Missing timestamp, comparable versions** → older: `STALE_UPDATE_IGNORED`; newer: `APPLY`; equal + same hash: `STALE_UPDATE_IGNORED`; equal + different hash: `REVIEW_REQUIRED`.
- **Missing or non-comparable ordering metadata** when prior ordering exists → `REVIEW_REQUIRED` (`UNCERTAIN_ORDERING` → quarantine).
- On `STALE_UPDATE_IGNORED`: `event.processing_status = 'PROCESSED'`, `event.processing_outcome = 'STALE_UPDATE_IGNORED'`, canonical supplier & mapping unchanged, immutable `ingestion_events` row preserved, `source_sync_checkpoints` watermark **not** advanced, no quarantine record created, `SUPPLIER_STALE_UPDATE_IGNORED` audit log written.

---

## 10. RBAC Changes

Added to `ROLE_PERMISSIONS` in `backend/app/core/security.py`:

| Permission | Roles Granted |
|---|---|
| `supplier:review_identity_candidates` | `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `ORG_ADMIN`, `PLATFORM_ADMIN` |
| `supplier:verify_mapping` | `VP_PROCUREMENT`, `COMPLIANCE_AUDITOR`, `ORG_ADMIN`, `PLATFORM_ADMIN` *(excluded from `PROCUREMENT_LEAD` for SoD)* |
| `supplier:manage_integration_exceptions` | `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `ORG_ADMIN`, `PLATFORM_ADMIN` |

- **No unrestricted override permission** was added (verified by `assert not any("override" in p.lower() for p in all_perms)`).
- Service-level SoD (`assert_mapping_verification_sod`) additionally blocks a user from verifying a mapping whose `raw_metadata.createdById` matches their own `actor.id` (`403 SOD_SELF_VERIFICATION_PROHIBITED`).

---

## 11. RLS and Tenant Isolation Verification

- Verified in `test_06_rls_isolation_pooled_and_audit_immutability` using `rls_org_session(..., session_factory=SessionLocal)` on a pooled SQLAlchemy engine:
  - Tenant A cannot read (`scalar_one_or_none() is None`) or mutate (`rowcount == 0`) Tenant B's `suppliers`.
  - Cross-tenant composite FK inserts into `external_entity_mappings` fail with `IntegrityError` even under `set_rls_bypass(db, True)` (`test_05`).
  - `POST /api/v1/integrations/mappings` rejects a cross-tenant `sourceSystemId` with `404 SOURCE_SYSTEM_NOT_FOUND` (`test_05`).
  - `trg_ingestion_events_immutable` still rejects `UPDATE payload_sha256` and `DELETE` on `ingestion_events`.
  - `trg_audit_logs_immutable` still rejects `DELETE` on `audit_logs`.
- All 9 existing Task 2D.3.4 transaction-local RLS session hardening tests also passed in the full regression run.

---

## 12. Migration Upgrade / Downgrade / Upgrade Results

Executed against the isolated test database `supplier_contract_control_test` (`test_01_migration_0006_roundtrip_and_data_preservation`):
1. `conftest.py` reset `public` schema and ran `alembic upgrade head` (`0001 -> 0006_supplier_foundation`) — **exit code 0**.
2. Verified exact column parity between PostgreSQL catalog and `Base.metadata.tables` for `suppliers`, `external_entity_mappings`, `external_master_mappings`, and `ingestion_events`.
3. Verified `contract_versions` and `contracts` contain **no** 0007 columns (`sequence_number`, `price_schedule_snapshot`, `current_version_id`).
4. Inserted minimal ERP supplier `SUP-MIN-ERP` with `NULL` in all 8 relaxed columns.
5. Ran `alembic downgrade 0005_services_assurance` — **exit code 0**; confirmed new columns dropped and `SUP-MIN-ERP` row preserved (`count == 1`).
6. Ran `alembic upgrade head` (`0005 -> 0006`) — **exit code 0**; confirmed `SUP-MIN-ERP` `normalized_name == 'nordic bearings gmbh'`, `49` tables total, matching `Base.metadata.tables`.
7. Existing `test_alembic_0002`, `test_07_migration_0003`, `test_h_..._migration_0004`, and `test_alembic_0005_downgrade_and_reupgrade_roundtrip` all passed (walking down through `0006` and back to `head`).

---

## 13. Backend and Frontend Test Results

| Suite | Command | Passed | Failed | Skipped | Warnings | Duration |
|---|---|---|---|---|---|---|
| Focused 2D.4.2 (initial run) | `cd backend; $env:TEST_DATABASE_URL="postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control_test"; .\.venv\Scripts\pytest.exe tests/test_supplier_foundation_2d42.py -v --tb=short` | 4 | 2* | 0 | 1 | 26.39s |
| Full Backend Regression (final run) | `cd backend; $env:TEST_DATABASE_URL="postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control_test"; .\.venv\Scripts\pytest.exe -v --tb=short` | **62** | **0** | **0** | 1 | 169.40s |
| Frontend Vitest Regression | `npm test -- --run` | **49** (9 files) | **0** | **0** | 0 | 2.72s |

*\*The 2 initial failures were test-file-only typos in `test_supplier_foundation_2d42.py` (wrong hardcoded email `admin@apexmfg.com` instead of querying seeded `ORG_ADMIN` from `users`, and positional vs keyword `session_factory` on `rls_org_session`). Both were fixed with zero production code edits before the full 62-test pass.*
*The single warning is the pre-existing `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`.*

---

## 14. Existing Regression Test Results

Included in the final 62-test full backend run (`62 passed, 0 failed, 0 skipped`):
- `test_canonical_schema_2b.py`: 7/7 passed
- `test_financial_assurance_2c3.py`: 6/6 passed
- `test_integration_runtime_2c2.py`: 7/7 passed
- `test_milestone_1.py`: 6/6 passed
- `test_rls_session_hardening_2d34.py`: 9/9 passed
- `test_services_assurance_api_2d2b.py`: 3/3 passed
- `test_services_assurance_e2e_2d33.py`: 4/4 passed
- `test_services_assurance_engine_2d2b.py`: 9/9 passed
- `test_services_schema_and_ingestion_2d2a.py`: 5/5 passed
- `test_supplier_foundation_2d42.py`: 6/6 passed

---

## 15. Known Limitations & Deferred Work

- **Full `SUPPLIER` entity type upsert pipeline & `PATCH /suppliers/{id}`:** Deferred to **Task 2D.4.3** (this task implemented the foundation schema, helpers, and wired D-3/D-6 into the existing `SUPPLIER_REF` path).
- **Contract versioning & amendment snapshots (Migration `0007`):** Deferred to **Task 2D.4.4**.
- **Mapping REST endpoints (`PATCH /mappings/{id}`, `PATCH /master-mappings/{id}`, unified facade, `SourceAdapter` registry):** Deferred to **Task 2D.4.5**.
- **Signed webhooks & bulk CSV/XLSX import:** Deferred to **Task 2D.4.6**.
- **Frontend Supplier/Contract Registry UX & `ContractDetailPage.tsx` DTO fixes:** Deferred to **Task 2D.4.7**.
- **SQL vs Python `normalized_name` parity:** Migration `0006` backfills `normalized_name` using PostgreSQL regex (lowercase + strip punctuation) without stripping legal suffixes, whereas Python `normalize_supplier_name()` also strips trailing legal suffixes. `find_supplier_identity_candidates()` normalizes via Python `normalize_supplier_name()` during comparison, so candidate matching is always exact and suffix-consistent; a future Task 2D.4.3 index-backed lookup should normalize/re-backfill stored `normalized_name` using the Python suffix list or a shared SQL pattern.
- **Development database:** Migration `0006` was applied and verified against the isolated `supplier_contract_control_test` database only. The local development database `supplier_contract_control` and running dev `uvicorn` process (`task-2930`) were left untouched; apply `alembic upgrade head` against the dev DB and restart `uvicorn` when ready to exercise 2D.4.2 changes interactively.
- **Note on `POST /api/v1/integrations/mappings`:** Retains `verified=True` for direct manual creation by authorized roles (`supplier:configure_monitoring`) for Milestone 1 backwards compatibility; automated/candidate mappings should default to `verified=False` and flow through `verify_supplier_mapping()` in Task 2D.4.3/2D.4.5.

---

## 16. Confirmation That Migrations 0001–0005 Were Untouched
- Confirmed. None of `0001_milestone_1_foundation.py`, `0002_canonical_enterprise_transactions.py`, `0003_integration_runtime.py`, `0004_financial_assurance.py`, or `0005_services_assurance_canonical.py` were modified.

## 17. Confirmation That Contract Versioning Was Not Implemented
- Confirmed. No changes were made to `Contract`, `ContractVersion`, `contracts.py`, or `assurance_runs.contract_version_id`. Verified in `test_01_migration_0006_roundtrip_and_data_preservation`.

## 18. Confirmation That No Frontend Pages Were Modified
- Confirmed. Zero files under `src/` were created, modified, or deleted during Task 2D.4.2.

## 19. Confirmation That No Commit or Push Occurred
- Confirmed. No `git add`, `git commit`, `git push`, branch switch, reset, or discard was performed.

## 20. Unresolved Design Decisions Requiring Approval
- None blocking Task 2D.4.2. For **Task 2D.4.3**, confirm whether `POST /api/v1/integrations/mappings` (manual admin/lead endpoint) should continue setting `verified=True` immediately or require a second user (`supplier:verify_mapping`) to verify manually created mappings (creating them as `verified=False` first).
