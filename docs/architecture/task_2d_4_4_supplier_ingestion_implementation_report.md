# Task 2D.4.4 — Supplier Ingestion, Identity Lifecycle & Mapping APIs Implementation Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, uncommitted local working tree)
- **Date:** 2026-12-17
- **Database Schema Revision:** `0006_supplier_foundation` (no new migration required; 49 tables preserved)
- **Status:** Complete — All requirements implemented and verified (`68 passed, 0 failed` backend; `49 passed, 0 failed` frontend)

---

## 1. Executive Summary

Task 2D.4.4 completed the end-to-end **supplier ingestion, identity lifecycle, quarantine resolution, and mapping lifecycle APIs** without requiring a new migration (`0006_supplier_foundation` already held the required schema):

1. Registered `SUPPLIER` in `SUPPORTED_ENTITY_TYPES` and implemented authoritative ERP supplier creation, update, non-destructive deactivation, stale-update protection (`STALE_UPDATE_IGNORED`), D-1 candidate collision quarantine (`AMBIGUOUS_SUPPLIER_MATCH` / `CONFLICTING_TAX_ID_OR_DUNS` / `CONFLICTING_SUPPLIER_CODE`), and D-6 non-authoritative source protection in `supplier_ingestion.py` + `normalizer.py`.
2. Protected concurrent supplier creation with transaction-scoped `pg_advisory_xact_lock` (`acquire_advisory_lock`).
3. Implemented `PATCH /api/v1/suppliers/{supplier_id}` allowing SCC governance annotations while rejecting changes to ERP-owned master fields on integrated suppliers with `409 SOURCE_OWNED_FIELD_LOCKED` (zero unrestricted override).
4. Enforced strict Separation of Duties (SoD) across both `ExternalEntityMapping` (`POST /integrations/mappings`, `PATCH /integrations/mappings/{id}`) and `ExternalMasterMapping` (`POST /integrations/master-mappings`, `PATCH /integrations/master-mappings/{id}`), separating mapping creation (`verified=False`) from verification (`VERIFY`) and supporting `DEACTIVATE`, `DEPRECATE`, and `SET_PRIMARY`.
5. Exposed `GET /api/v1/integrations/mappings/unified` as a unified read facade over both mapping tables while keeping the two underlying database tables and exclusive-arc constraints strictly separate (Decision D-2).
6. Extended `resolve_quarantined_record()` with `CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`, and closed the contract mapping gap (`ExternalMasterMapping` auto-registration on `MAP_PENDING_REPLAY` with `resolvedContractId`).
7. Added realistic manufacturing supplier onboarding, update, stale, deactivation, and identity-conflict scenarios to `manufacturing_scenarios.json` and documented the stable event contract for the upcoming simulator-to-FastAPI bridge.

---

## 2. Files Created and Modified

### Created (4 files)
1. `backend/app/modules/integrations/supplier_ingestion.py` — Authoritative `SUPPLIER` event normalizer (`persist_supplier_event`) with advisory locks, D-1 candidate quarantine, `CREATE_NEW_AND_REPLAY` recognition, D-3 freshness checks, D-6 source ownership, non-destructive deactivation, and audit logging.
2. `backend/app/modules/integrations/mapping_service.py` — Unified read facade (`list_unified_mappings`), `patch_supplier_mapping`, `patch_master_mapping`, and shared mapping serializers preserving the two-table model.
3. `backend/tests/test_supplier_ingestion_2d44.py` — 6 end-to-end test suites covering all supplier ingestion, concurrency, field ownership, SoD, unified mapping, quarantine replay, and cross-tenant RLS behaviors.
4. `docs/architecture/task_2d_4_4_supplier_ingestion_implementation_report.md` — This completion report.

### Modified (9 backend files)
1. `backend/app/core/security.py` — Added `supplier:update` permission to `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `ORG_ADMIN`, and `PLATFORM_ADMIN`.
2. `backend/app/modules/integrations/schemas.py` — Registered `"SUPPLIER"` in `SUPPORTED_ENTITY_TYPES`; extended `QuarantineResolveRequest` (`CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`, `mapping_id`); added `ExternalEntityMappingPatchRequest` and `ExternalMasterMappingPatchRequest`; changed `ExternalMasterMappingCreateRequest.verified` default to `False` so creation and verification remain separate.
3. `backend/app/modules/integrations/supplier_foundation.py` — Added `normalize_supplier_status()`, `acquire_advisory_lock()`, `set_primary_supplier_mapping()`, `apply_master_mapping_lifecycle_action()`, extended `assert_mapping_verification_sod()` to support `ExternalMasterMapping`, and applied canonical status normalization in `extract_supplier_fields_from_payload()`.
4. `backend/app/modules/integrations/normalizer.py` — Wired `etype == "SUPPLIER"` dispatch to `persist_supplier_event`.
5. `backend/app/modules/integrations/registry.py` — Created `ExternalMasterMapping` records as `verified=False` with `createdById` provenance in `raw_metadata` and `mapping_status="ACTIVE"` so verification requires explicit separate SoD approval.
6. `backend/app/modules/integrations/quarantine.py` — Added `CREATE_NEW_AND_REPLAY` (with RBAC, authoritative source guard, code collision check, no merge), `VERIFY_MAPPING_AND_REPLAY` (supporting both supplier and master mappings under SoD without silent reassignment), silent-reassignment guards on `MAP_PENDING_REPLAY`, and automatic verified `ExternalMasterMapping` creation when `resolved_contract_id` is supplied.
7. `backend/app/api/v1/suppliers.py` — Added `PATCH /api/v1/suppliers/{supplier_id}` (D-5/D-6 source-owned field lock `409 SOURCE_OWNED_FIELD_LOCKED`), `PATCH /api/v1/integrations/mappings/{mapping_id}`, and separated creation from verification (`verified=False`) on `POST /api/v1/integrations/mappings`.
8. `backend/app/api/v1/integrations.py` — Added `PATCH /api/v1/integrations/master-mappings/{mapping_id}` and `GET /api/v1/integrations/mappings/unified`; unified `_ser_master_mapping` serialization onto `serialize_master_mapping`.
9. `backend/app/modules/integrations/fixtures/manufacturing_scenarios.json` — Added `supplier_onboarding_and_updates` (4 events) and `supplier_identity_conflicts` (2 events).

---

## 3. `SUPPLIER` Entity Registration

- Registered `"SUPPLIER"` in `SUPPORTED_ENTITY_TYPES` (`backend/app/modules/integrations/schemas.py:18`) while keeping legacy `"SUPPLIER_REF"` intact for link-only flows and existing Milestone 1/2C.2 tests.
- Dispatched `"SUPPLIER"` in `normalize_and_persist_event()` (`backend/app/modules/integrations/normalizer.py:254-260`) to `persist_supplier_event()` (`backend/app/modules/integrations/supplier_ingestion.py`).
- Accepted via the standard `POST /api/v1/integrations/events` envelope (`envelopeSchemaVersion = "1.0"`) and pull/fixture sync (`sync-fixtures` + `worker/process`).

---

## 4. Supplier Ingestion Lifecycle

1. **Envelope & Intake (`intake.py`):** Validates `SUPPLIER` in `SUPPORTED_ENTITY_TYPES`, verifies tenant `source_system_id` ownership, computes SHA-256 over canonical JSON `raw_payload`, returns `200 DUPLICATE` on identical `(org_id, source_system_id, external_event_id, payload_sha256)`, quarantines + returns `409 SOURCE_EVENT_CONFLICT` on hash mismatch, and writes an immutable `ingestion_events` record.
2. **Concurrency Lock (`supplier_ingestion.py:143`):** Acquires `pg_advisory_xact_lock` scoped per organization before resolving mappings, checking candidates, or inserting a supplier.
3. **Existing Mapping Path:**
   - Resolves strictly via active verified `external_entity_mappings` for `(organization_id, source_system_id, external_vendor_id)` (or single unambiguous legacy `source_system_id IS NULL`).
   - Quarantines inactive (`INACTIVE_SUPPLIER_MAPPING`), unverified (`UNVERIFIED_SUPPLIER_MAPPING`), ambiguous (`AMBIGUOUS_IDENTITY`), or conflicting supplier-code reassignment (`CONFLICTING_SUPPLIER_MAPPING`) attempts.
   - Enforces D-3 freshness via `compare_source_freshness()` (`STALE_UPDATE_IGNORED` marks event `PROCESSED`, preserves immutable event, writes audit log, leaves checkpoint watermark untouched; `EQUAL_TIMESTAMP_CONFLICT` / `UNCERTAIN_ORDERING` route to quarantine).
   - Enforces D-6 field ownership via `apply_stale_guarded_supplier_update()`.
   - Handles supplier deactivation (`eventType` in `SUPPLIER_DEACTIVATED | SUPPLIER_SUSPENDED | SUPPLIER_BLOCKED`, or `status` in `INACTIVE | SUSPENDED | BLOCKED | DEACTIVATED | TERMINATED`) non-destructively by updating `status = "Suspended"` and logging `SUPPLIER_DEACTIVATED_BY_SOURCE`.
4. **Unmapped Supplier Path:**
   - Non-authoritative sources (e.g., QMS, Email, DMS) are blocked from creating net-new canonical suppliers (`UNMAPPED_SUPPLIER_NON_AUTHORITATIVE`).
   - Authoritative sources (ERP / configured primary supplier source) require `legalName` (min 2 chars), validate optional `legalEntityId`/`legalEntityCode` (`MISSING_PARENT` if missing) and `annualContractedSpendUsd`, run `find_supplier_identity_candidates()`, and quarantine any `CODE` (`CONFLICTING_SUPPLIER_CODE`), `TAX_ID`/`DUNS` (`CONFLICTING_TAX_ID_OR_DUNS`), or `normalized_name` (`AMBIGUOUS_SUPPLIER_MATCH`) collision without merging.
   - Only when unambiguous (or explicitly authorized for distinct creation via `CREATE_NEW_AND_REPLAY`) does SCC create `Supplier` (`record_origin = "INTEGRATED"`, `identity_verification_status = "VERIFIED"`, `sync_status = "SYNCED"`) + verified primary `ExternalEntityMapping` + `SUPPLIER_INGESTED_CREATED` audit log.

---

## 5. Identity and Concurrency Safeguards

- **Never Auto-Merges:** Candidate discovery checks `code`, `tax_id`, `duns_number`, and `normalized_name` (stripping trailing legal suffixes like `Inc`, `LLC`, `Ltd`, `GmbH`). Any match returns structured candidate references in `validation_errors` and quarantines for human decision.
- **No Silent Reassignment:** If an incoming event attempts to bind an existing verified `externalVendorId` to a different `supplierCode`, or quarantine resolution picks a conflicting supplier, SCC raises `CONFLICTING_SUPPLIER_MAPPING` (`409` or quarantine).
- **Concurrency Safety:** Verified under `ThreadPoolExecutor(max_workers=2)` in `test_02`: two concurrent workers processing `SUPPLIER_CREATED` + `SUPPLIER_UPDATED` for the same external vendor wait cleanly on `pg_advisory_xact_lock`, execute in sequence without `UniqueViolation` or duplicates, and produce **1** canonical `Supplier` row (`SUP-RACE-99`).

---

## 6. Source Ownership Enforcement

- **Ingestion (`supplier_foundation.py`):** Non-authoritative systems cannot create suppliers and cannot overwrite ERP-owned fields (`legal_name`, `duns_number`, `tax_id`, `country`, `region`, `headquarters`, `status`, `primary_contact`, `legal_entity_id`); no external system can overwrite SCC governance fields (`risk_level`, `tier`, `category`, `notes`, `account_owner`, `monitoring_enabled`, `plants_served`, `iso_certifications`, scores, spend). Blocked attempts are logged (`SUPPLIER_SOURCE_UPDATE_BLOCKED`) and captured in `provenance_metadata`.
- **REST Update (`PATCH /api/v1/suppliers/{supplier_id}`):**
  - Requires `supplier:update` (`403 FORBIDDEN_RBAC` otherwise).
  - Supports `Idempotency-Key`.
  - On `INTEGRATED` suppliers (`record_origin == 'INTEGRATED'` or `source_system_id IS NOT NULL`), allows updates only to SCC governance annotations (`riskLevel`, `tier`, `category`, `accountOwner`, `notes`, `monitoringEnabled`, `plantsServed`, `isoCertifications`).
  - Attempting to modify any ERP-owned field returns HTTP `409` with `code: "SOURCE_OWNED_FIELD_LOCKED"` and `lockedFields` details. No `forceOverride` parameter exists (Decision D-5).

---

## 7. API Details and Response Examples

| Endpoint | Permission | Purpose & Behavior |
|---|---|---|
| `PATCH /api/v1/suppliers/{supplier_id}` | `supplier:update` | Update SCC governance fields; `409 SOURCE_OWNED_FIELD_LOCKED` if ERP-owned field changed on integrated supplier; audited & idempotent. |
| `POST /api/v1/integrations/mappings` | `supplier:configure_monitoring` | Registers `ExternalEntityMapping` in `ACTIVE`, **`verified=false`** state with `createdById` provenance (`409 MAPPING_ALREADY_EXISTS` on duplicate). |
| `PATCH /api/v1/integrations/mappings/{mapping_id}` | `VERIFY`: `supplier:verify_mapping`; `DEACTIVATE`/`DEPRECATE`: `supplier:manage_integration_exceptions` or `mapping:edit` or `supplier:verify_mapping`; `SET_PRIMARY`: `supplier:verify_mapping` or `mapping:edit`; monitoring fields: `supplier:configure_monitoring` | Lifecycle & monitoring updates with SoD (`403 SOD_SELF_VERIFICATION_PROHIBITED`), atomic primary-source handoff (`409` if unverified/inactive). |
| `POST /api/v1/integrations/master-mappings` | `mapping:edit` | Registers non-supplier mapping preserving exclusive-arc with `verified=false` & `createdById` provenance. |
| `PATCH /api/v1/integrations/master-mappings/{mapping_id}` | `VERIFY`: `mapping:edit` or `supplier:verify_mapping` | Applies `VERIFY` (with SoD), `DEACTIVATE`, `DEPRECATE`, or `SET_PRIMARY` without altering exclusive-arc target. |
| `GET /api/v1/integrations/mappings/unified` | `get_current_user` | Unified paginated facade querying `external_entity_mappings` and `external_master_mappings` with `entity_type`, `source_system_id`, `mapping_status`, `verified`, `supplier_id`, `limit`, `offset`. |
| `POST /api/v1/integrations/quarantine/{record_id}/resolve` | `mapping:resolve_quarantine` (+ `supplier:create` & `supplier:review_identity_candidates` for `CREATE_NEW_AND_REPLAY`; `supplier:verify_mapping` for `VERIFY_MAPPING_AND_REPLAY`) | Resolves quarantine ticket and prepares bounded replay with SoD & audit history. |

Example `409 SOURCE_OWNED_FIELD_LOCKED` response:
```json
{
  "error": {
    "code": "SOURCE_OWNED_FIELD_LOCKED",
    "message": "Cannot modify ERP-owned master fields on an integrated supplier inside SCC; update the authoritative source system and resynchronize.",
    "status": 409,
    "details": [
      {
        "code": "SOURCE_OWNED_FIELD_LOCKED",
        "supplierId": "...",
        "recordOrigin": "INTEGRATED",
        "lockedFields": ["legal_name"]
      }
    ]
  }
}
```

Example item in `GET /api/v1/integrations/mappings/unified`:
```json
{
  "id": "...",
  "mappingTable": "external_entity_mappings",
  "entityType": "SUPPLIER",
  "sourceSystemId": "...",
  "sourceSystemCode": "SAP-MAP-L1",
  "sourceSystemName": "SAP L1",
  "sourceDomainType": "ERP",
  "externalEntityId": "V-LIFE-1",
  "canonicalEntityType": "SUPPLIER",
  "canonicalEntityId": "...",
  "canonicalCode": "SUP-1001",
  "canonicalName": "Midwest Precision Alloys Corp.",
  "mappingStatus": "ACTIVE",
  "verified": true,
  "isPrimarySource": true,
  "provenance": { "recordOrigin": "MANUAL", "businessUnit": "NA" }
}
```

---

## 8. Mapping Lifecycle and SoD

- **Two-Step Separation:** Both `POST /api/v1/integrations/mappings` and `POST /api/v1/integrations/master-mappings` now persist `verified = False` and record `raw_metadata.createdById = str(current_user.id)`.
- **Self-Verification Blocked:** Calling `PATCH .../verify` (or quarantine `VERIFY_MAPPING_AND_REPLAY`) as the same `actor.id` who created the mapping raises `403 SOD_SELF_VERIFICATION_PROHIBITED`, even if the user holds `supplier:verify_mapping` (`ORG_ADMIN`, `PLATFORM_ADMIN`, `VP_PROCUREMENT`).
- **Role Separation:** `PROCUREMENT_LEAD` has `supplier:configure_monitoring` / `supplier:review_identity_candidates` but lacks `supplier:verify_mapping`. `COMPLIANCE_AUDITOR` / `VP_PROCUREMENT` / second admin completes verification.
- **Primary Source Guarantees:** Promoting a mapping via `SET_PRIMARY` requires `verified == True` and `mapping_status == 'ACTIVE'`, locks under `pg_advisory_xact_lock`, demotes any prior active primary sibling in the same transaction, and preserves `uq_ext_mapping_org_supplier_primary`.
- **Two-Table Separation Preserved (D-2):** `external_entity_mappings` and `external_master_mappings` remain completely separate in PostgreSQL; exclusive-arc constraints on `external_master_mappings` remain intact.

---

## 9. Quarantine and Replay

- **`CREATE_NEW_AND_REPLAY`:** Requires `mapping:resolve_quarantine`, `supplier:create`, and `supplier:review_identity_candidates`; applies only to authoritative `SUPPLIER` quarantine records (blocked for non-authoritative sources or duplicate `supplierCode`). Records `CREATE_NEW_AUTHORIZED` attribution in `validation_errors` and sets `MAPPED_PENDING_REPLAY`. Subsequent bounded replay creates a **distinct** `Supplier` without merging into existing candidates, marks `candidate_review_status = 'RESOLVED'`, and writes `QUARANTINE_CREATE_NEW_AUTHORIZED` + `QUARANTINE_REPLAYED` + `SUPPLIER_INGESTED_CREATED` audit records.
- **`VERIFY_MAPPING_AND_REPLAY`:** Supports both supplier and master mappings, enforces SoD (`assert_mapping_verification_sod`), blocks silent supplier reassignment, marks mapping verified, sets `MAPPED_PENDING_REPLAY`, and unblocks bounded replay.
- **Fixed `ExternalMasterMapping` Resolution Gap:** `resolve_quarantined_record(..., action="MAP_PENDING_REPLAY", resolvedContractId=...)` previously recorded `resolved_contract_id` on the quarantine row without creating an `ExternalMasterMapping`, causing subsequent replay of unmapped `externalContractId` records to quarantine again. It now validates the tenant contract, blocks silent contract reassignment or inactive mappings (`409`), and registers a verified `ACTIVE` `ExternalMasterMapping` (`entity_type='CONTRACT'`), allowing immediate idempotent replay (verified in `test_05` with `SERVICE_RATE_CARD`).

---

## 10. Event Envelope Contract for the Future Simulator Bridge

Future simulator adapters (ERP Simulator, QMS Simulator, Email Simulator, DMS Simulator) must push `SUPPLIER` events to `POST /api/v1/integrations/events` (authenticated with tenant JWT or future HMAC channel) using this exact envelope:

```json
{
  "envelopeSchemaVersion": "1.0",
  "traceId": "trc_erp_sim_001",
  "sourceSystemId": "<UUID of tenant ERP SourceSystem>",
  "externalEventId": "ERP-SIM-SUP-LIFNR001-v1",
  "sourceEntityType": "SUPPLIER",
  "externalRecordId": "LIFNR-000990101",
  "externalVersion": "v1",
  "eventType": "SUPPLIER_CREATED",
  "payloadSha256": "<optional 64-char hex sha256 of canonical rawPayload>",
  "sourceOccurredAt": "2026-12-10T07:00:00Z",
  "rawPayload": {
    "externalVendorId": "LIFNR-000990101",
    "supplierCode": "SUP-BAV-901",
    "legalName": "Bavaria Precision Stampings GmbH",
    "taxId": "DE-819204551",
    "dunsNumber": "31-842-9901",
    "country": "Germany",
    "region": "Europe (DACH)",
    "headquarters": "Munich, Bavaria",
    "category": "Precision Machining & Components",
    "tier": "Preferred",
    "status": "ACTIVE",
    "businessUnit": "EU Powertrain",
    "annualContractedSpendUsd": "1850000.0000",
    "primaryContact": {
      "name": "Stefan Huber",
      "role": "Key Account Manager",
      "email": "s.huber@bavaria-stampings.de",
      "phone": "+49-89-5550-1200"
    }
  }
}
```

### Contract Guarantees
- **Required fields:** `sourceSystemId` (must belong to authenticated tenant's `source_systems` with `domainType="ERP"` or `authoritativeFor` containing `"SUPPLIER"` for creation), `externalEventId`, `sourceEntityType="SUPPLIER"`, `externalRecordId`, `eventType` (`SUPPLIER_CREATED | SUPPLIER_UPDATED | SUPPLIER_DEACTIVATED | SUPPLIER_SUSPENDED`), `rawPayload.externalVendorId` (falls back to `externalRecordId`), and `rawPayload.legalName` (min 2 chars on initial creation).
- **Idempotency key:** Uniquely keyed by `(organization_id, source_system_id, external_event_id)` + payload SHA-256. Identical retries return `200 {"outcome": "DUPLICATE"}`; differing payload with reused `externalEventId` returns `409 SOURCE_EVENT_CONFLICT`.
- **Responses & errors:**
  - `202 Accepted` on intake → event queued (`RECEIVED`). Process via `POST /api/v1/integrations/worker/process` (or future background runner).
  - Worker outcomes: `PROCESSED` with `processingOutcome` in `INSERTED | UPDATED | STALE_UPDATE_IGNORED | NO_OP`, or `QUARANTINED` with reason codes `AMBIGUOUS_SUPPLIER_MATCH`, `CONFLICTING_TAX_ID_OR_DUNS`, `CONFLICTING_SUPPLIER_CODE`, `UNMAPPED_SUPPLIER_NON_AUTHORITATIVE`, `UNVERIFIED_SUPPLIER_MAPPING`, `INACTIVE_SUPPLIER_MAPPING`, `CONFLICTING_SUPPLIER_MAPPING`, `EQUAL_TIMESTAMP_CONFLICT`, `UNCERTAIN_ORDERING`, `MISSING_REQUIRED_FIELDS`.
  - Transient DB/worker exceptions enter exponential backoff retry (`FAILED` → `next_retry_at`, up to `MAX_RETRIES=5` → `MAX_RETRIES_EXCEEDED` quarantine).

---

## 11. Test Results and Actual Commands

| Suite | Command | Passed | Failed | Skipped | Duration |
|---|---|---|---|---|---|
| Focused 2D.4.4 (final pass) | `cd backend; $env:TEST_DATABASE_URL="postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control_test"; .\.venv\Scripts\pytest.exe tests/test_supplier_ingestion_2d44.py -v --tb=short` | **6** | **0** | **0** | 22.87s |
| Full Backend Regression (all 11 suites) | `cd backend; $env:TEST_DATABASE_URL="postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control_test"; .\.venv\Scripts\pytest.exe -v --tb=short` | **68** | **0** | **0** | 180.36s |
| Frontend Vitest Regression | `npm test -- --run` | **49** (9 files) | **0** | **0** | *(recorded in run output)* |

*(All 62 pre-existing tests across `test_canonical_schema_2b`, `test_financial_assurance_2c3`, `test_integration_runtime_2c2`, `test_milestone_1`, `test_rls_session_hardening_2d34`, `test_services_assurance_*`, and `test_supplier_foundation_2d42`, plus all 6 new `test_supplier_ingestion_2d44` tests passed with 0 failures and 0 skipped tests.)*

---

## 12. RLS and Security Verification

- `test_06_cross_tenant_rls_isolation_suppliers_and_mappings` verified:
  - Tenant B ingesting a `SUPPLIER` sharing Tenant A's `taxId` and similar name does **not** collide (`processedCount == 1`, zero cross-tenant candidate leak).
  - Tenant B attempting `PATCH /api/v1/suppliers/{org_a_id}` or `PATCH /api/v1/integrations/mappings/{org_a_map}` receives `404`.
  - `GET /api/v1/integrations/mappings/unified` strictly returns only rows belonging to the caller's tenant.
- Concurrent creation safety (`ThreadPoolExecutor` in `test_02`) verified zero duplicates under `pg_advisory_xact_lock` + transaction-local `rls_org_session`.
- RBAC & SoD verified in `test_03`, `test_04`, and `test_05` (`403 FORBIDDEN_RBAC`, `403 SOD_SELF_VERIFICATION_PROHIBITED`, `409 SOURCE_OWNED_FIELD_LOCKED`).

---

## 13. Frontend Regression Results

- Ran `npm test -- --run` after final backend edits — **49/49 tests passed across 9 test files, 0 failures**.
- **Important backwards-compatibility check for frontend callers:** Note that `POST /api/v1/integrations/mappings` and `POST /api/v1/integrations/master-mappings` now intentionally default `verified=False` and require separate `PATCH` verification under SoD (Section 4/8). When Task 2D.4.7 updates the frontend UI, add a two-step Verify button for newly created mappings in `DataSourcesIntegrationsTab.tsx` / `DataMappingQualityTab.tsx`.

---

## 14. Known Limitations

- **Asynchronous Triggering:** `POST /api/v1/integrations/events` queues events (`RECEIVED`); processing is triggered via `POST /api/v1/integrations/worker/process` or `sync-fixtures` (no background daemon poller/Celery introduced in 2D.4.4).
- **Contract Ingestion & Versioning (Migration `0007`):** Deferred to **Task 2D.4.5** (`CONTRACT` / `CONTRACT_AMENDMENT` types and `contract_versions` snapshots remain out of scope here).
- **Webhooks & Bulk CSV/XLSX:** Deferred to **Task 2D.4.6**.
- **Frontend UI & Legacy Float Serialization:** Frontend screens and `suppliers.py` float-vs-Decimal-string cleanup remain unchanged per scope boundaries.
- **SQL vs Python `normalized_name` Index Parity:** `find_supplier_identity_candidates()` reads tenant suppliers and normalizes via Python `normalize_supplier_name()` (accurate suffix stripping), which scales well up to several thousand suppliers per tenant; for 100k+ suppliers later, store suffix-stripped `normalized_name` directly on write and pre-filter in SQL.

---

## 15. Confirmation That Migrations 0001–0006 Were Untouched
- Confirmed. Zero migration files (`0001`–`0006`) were created or modified, and no schema changes were required.

## 16. Confirmation That Simulator Transport Was Not Implemented
- Confirmed. Zero changes were made under `src/`, zero browser-to-FastAPI transport hooks were added to the 4 simulators, and `localStorage` is untouched.

## 17. Confirmation That No Commit or Push Occurred
- Confirmed. No `git add`, `git commit`, `git push`, branch switch, reset, or discard was performed.
