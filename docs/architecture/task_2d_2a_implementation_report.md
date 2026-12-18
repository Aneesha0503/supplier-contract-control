# SCC — Task 2D.2a Implementation Report: Services Canonical Schema, Migration & Integration Foundation

| Field | Value |
|---|---|
| **Product** | **SCC — Supplier Contract Control** (*Agentic Platform for Supplier Contract Compliance & Assurance*) |
| **Task Identifier** | Task 2D.2a — Services Canonical Schema, Migration & Integration Foundation |
| **Status** | **COMPLETED & VERIFIED — Awaiting Review Before Task 2D.2b** |
| **Architecture Reference** | `docs/architecture/task_2d_1_services_assurance_architecture_review.md` (Option C — Hybrid Architecture) |
| **Migration Created** | `backend/alembic/versions/0005_services_assurance_canonical.py` (`revision = "0005_services_assurance"`, `down_revision = "0004_financial_assurance"`) |
| **Git State** | No commits, pushes, branch switches, or resets performed. All prior uncommitted user changes preserved. |

---

## 1. Initial Repository State & Working-Tree Status

Prior to Task 2D.2a, the repository contained the locally verified uncommitted work from Milestone 1, Task 1 (frontend financial hardening), Task 2A/2A.1/2B (canonical 40-table schema, `0002`), Task 2C.1/2C.2 (integration runtime, `0003`), Task 2C.3 (deterministic Goods assurance engine, `0004`), Live FastAPI UI migration, and Task 2D.1 (`docs/architecture/task_2d_1_services_assurance_architecture_review.md`). All existing changes were preserved untouched.

---

## 2. Files Inspected

- **Models & Alembic:** `backend/app/models/__init__.py`, `backend/app/models/entities.py`, `backend/app/models/canonical.py`, `backend/alembic/env.py`, `backend/alembic/versions/0001_milestone_1_foundation.py`, `0002_canonical_enterprise_transactions.py`, `0003_integration_runtime.py`, `0004_financial_assurance.py`
- **Integration Runtime:** `backend/app/modules/integrations/adapter.py`, `schemas.py`, `intake.py`, `identity.py`, `normalizer.py`, `worker.py`, `quarantine.py`, `correlation.py`, `registry.py`, `mock_fixture_adapter.py`, `fixtures/manufacturing_scenarios.json`
- **Core, Security, Seed & Routers:** `backend/app/core/money.py`, `backend/app/core/security.py`, `backend/app/core/database.py`, `backend/app/modules/cases/fsm.py`, `backend/app/seed.py`, `backend/app/main.py`, `backend/app/api/v1/integrations.py`, `backend/app/api/v1/assurance.py`
- **Tests:** `backend/tests/conftest.py`, `backend/tests/test_canonical_schema_2b.py`

---

## 3. Files Created & Modified

### Created (6 files)
1. `backend/app/models/services.py` — 9 new SQLAlchemy 2.0 Services canonical ORM models + `SERVICES_TENANT_SCOPED_TABLES`.
2. `backend/alembic/versions/0005_services_assurance_canonical.py` — Additive, reversible migration (`0004_financial_assurance` → `0005_services_assurance`).
3. `backend/app/modules/integrations/services_normalizer.py` — Deterministic `Decimal` normalization, parent resolution, quarantine routing, and rate-card overlap guard for all 8 new Services entity types.
4. `backend/app/modules/integrations/services_scenarios.json` — Versioned deterministic fixture bundle containing all 12 required Services scenarios.
5. `backend/tests/test_services_schema_and_ingestion_2d2a.py` — 5-suite verification file (schema/RLS/RBAC/seed, cross-tenant RLS/FKs/CHECKs, all 12 ingestion scenarios + overlap guard, 6-point correlation protocol, isolated test-DB `0005 → 0004 → 0005` migration round-trip).
6. `docs/architecture/task_2d_2a_implementation_report.md` — This implementation report.

### Modified (14 backend files — ZERO frontend files modified)
1. `backend/app/models/__init__.py` — Registered `services` module.
2. `backend/alembic/env.py` — Registered `services` module on `Base.metadata`.
3. `backend/app/models/canonical.py` — Additive shared extensions on `CORRELATION_ENTITY_TYPES` (14 → 23), `SourceSystem`, `ExternalMasterMapping`, `PurchaseOrder`, `PurchaseOrderLine`, `SupplierInvoice`, `SupplierInvoiceLine`, `SupplierEmailMessage`, `CorrelationLink`.
4. `backend/app/models/entities.py` — Additive native composite FKs on `Document`, `AssuranceRun`, `EvidenceItem` (plus updated `ck_evidence_single_canonical_target` and `ck_assurance_runs_scope`).
5. `backend/app/core/security.py` — Added `service:manage_sla_waiver` permission definition to `VP_PROCUREMENT` and `PLATFORM_ADMIN` (definition only; no API/workflow).
6. `backend/app/seed.py` — Added idempotent `_seed_services_contract_terms_idempotent(db)` seeding verified `RC-CNC-TECH-STD` and `SLA-CNC-P1-RESP` for existing `SLA-2026-0118`.
7. `backend/app/modules/integrations/schemas.py` — Added 8 Services `SUPPORTED_ENTITY_TYPES` (10 → 18), widened `domain_type`, added `SERVICE_CODE` + `internal_service_code`, added `anchor_work_order_id` & service relationship/match types.
8. `backend/app/modules/integrations/identity.py` — Added `internal_service_code` to `ResolvedMasterTarget` and `resolve_master_entity`.
9. `backend/app/modules/integrations/registry.py` — Added `SERVICE_CODE` exclusive target arc handling in `create_master_mapping`.
10. `backend/app/modules/integrations/correlation.py` — Registered all 9 Services models in `CORRELATION_ENTITY_REGISTRY` (23 total), added `anchor_work_order_id` coherence validation and filter.
11. `backend/app/modules/integrations/normalizer.py` — Added Services UN/ECE Rec 20 UOM synonyms (`DAY`, `MON`, `WK`, `VISIT`, `JOB`, `MILESTONE`, `LOAD`, `SQM`, `MIN`) + exact `HR -> MIN` conversion, `SERVICE_CODE` master mapping, `orderCategory`/`lineType`/`billingModel`/`serviceCode` on POs, `invoiceDomain`/`workOrderNumber`/`sesNumber`/`servicePeriodStart`/`servicePeriodEnd` & line-level SES/milestone/rate-card FKs on Invoices, and dispatch for all 8 Services entity types.
12. `backend/app/modules/integrations/mock_fixture_adapter.py` — Automatically loads `services_scenarios.json` alongside `fixtures/manufacturing_scenarios.json` and exposes all 18 `SUPPORTED_ENTITY_TYPES`.
13. `backend/app/api/v1/integrations.py` — Added `internalServiceCode` and `anchorWorkOrderId` to existing serializers.
14. `backend/tests/test_canonical_schema_2b.py` — Updated exact metadata/DB parity assertions from `40`/`38` to `49`/`47` (exact parity preserved; zero assertions weakened).

---

## 4. New Services Models & Relationships (9 Tables)

All 9 tables reside in `backend/app/models/services.py` and use UUID PKs, `organization_id` tenant scoping, `UNIQUE (organization_id, id)`, composite tenant-safe FKs, `NUMERIC(18,4)` monetary/quantity precision, and actual active ISO-4217 CHECK constraints:

- **Group A — Contractual Service Terms (2):**
  1. `service_rate_cards` — Structured rate cards supporting `FIXED_PRICE`, `HOURLY`, `DAILY`, `PER_VISIT`, `PER_UNIT`, `MILESTONE`, `RECURRING_RETAINER`, location-specific `plant_id`, overtime/weekend multipliers, NTE caps, and effective dates. *(Note on `Contract.price_schedule`: legacy JSONB only holds flat SKU pricing; `service_rate_cards` stores structured effective-dated, multi-unit, location-scoped service pricing without duplicating goods SKUs.)* Overlapping active rate cards are prevented via partial unique index `uq_svc_rc_active_eff_start` on `(org, contract, service_code, billing_unit, COALESCE(plant_id, zero_uuid), effective_from) WHERE activation_state = 'VERIFIED_ACTIVE'` **plus** transactional inclusive date-range overlap verification (`_check_rate_card_overlap` -> quarantines `OVERLAPPING_RATE_CARD`), avoiding superuser-only `btree_gist` dependencies.
  2. `service_sla_definitions` — Typed SLA specifications with `metric_type`, `comparison_operator`, `target_value`, `measurement_window`, `time_basis` (`CALENDAR_HOURS` | `BUSINESS_HOURS`), response/resolution thresholds, exclusion policy refs, and penalty policy refs.
- **Group B — Operational Execution & Acceptance (5):**
  3. `service_work_orders` — PO-optional (`purchase_order_id` nullable for recurring AMC/retainers), repeat-visit self-FK `parent_work_order_id`, `is_rework`, asset/location/scope, scheduled vs actual timestamps.
  4. `service_entry_sheets` — Supplier service delivery submission & acceptance workflow with partial acceptance amounts, supersession self-FK `supersedes_ses_id`, and `CHECK (acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL)`.
  5. `service_entry_lines` — Line-level breakdown enforcing `CHECK ((accepted_qty + rejected_qty + pending_qty) = submitted_qty)` and FKs to `purchase_order_lines`, `service_rate_cards`, and `service_milestones`.
  6. `service_milestones` — Contractual deliverable milestones with `deliverable_doc_id` and `CHECK (acceptance_status <> 'ACCEPTED' OR accepted_at IS NOT NULL)`.
  7. `service_timesheets` — Privacy-minimized time records (`worker_external_id` opaque ref only, no personal PII), enforcing `submitted_hours = regular + overtime + holiday`, `approved_hours <= submitted_hours`, and `submitted_hours <= 24.0000`.
- **Group C — SLA Performance & Incidents (2):**
  8. `service_incidents` — Operational incidents with `opened_at`, `acknowledged_at`, `responded_at`, `resolved_at`, `closed_at`, `downtime_minutes`, `excused_downtime_minutes <= downtime_minutes`, `fault_attribution`, `reopen_count`, and repeat-incident self-FK. Normalizer preserves original `opened_at`/`acknowledged_at`/`responded_at` timestamps on update for SLA traceability.
  9. `service_sla_measurements` — Source-reported/normalized SLA evidence with `measurement_basis`, `source_reported_result`, `verification_status` (`UNVERIFIED` default; AI-derived records cannot self-verify), and supersession self-FK.

---

## 5. Shared Table Extensions

All extensions are strictly additive and backward compatible:
- `source_systems`: widened `ck_source_systems_domain_type` (`+ITSM, EAM, WFM, TMS`).
- `external_master_mappings`: added `internal_service_code` and widened `entity_type` + exclusive target arc CHECK (`+SERVICE_CODE`).
- `purchase_orders`: added `order_category` (`DEFAULT 'GOODS'`, `GOODS | SERVICE | MIXED`).
- `purchase_order_lines`: added `line_type` (`DEFAULT 'GOODS'`), `billing_model`, `service_code`.
- `supplier_invoices`: added `invoice_domain` (`DEFAULT 'GOODS'`), `work_order_id`, `service_entry_sheet_id`, `service_period_start`, `service_period_end` + composite FKs.
- `supplier_invoice_lines`: added `service_entry_line_id`, `milestone_id`, `rate_card_id` + composite FKs (`charge_type = 'SERVICE'` already existed).
- `supplier_email_messages`: added `work_order_id` composite FK.
- `documents`: added native composite FKs `work_order_id`, `service_entry_sheet_id`, `milestone_id`, `sla_measurement_id`.
- `evidence_items`: added 7 native composite FKs (`work_order_id`, `service_entry_sheet_id`, `service_entry_line_id`, `milestone_id`, `timesheet_id`, `incident_id`, `sla_measurement_id`) and updated `ck_evidence_single_canonical_target` `num_nonnulls(...) <= 1`.
- `correlation_links`: added `anchor_work_order_id` composite FK + index; widened entity allowlist (14 → 23), `relationship_type` (+7 service verbs), and `match_method` (`+WO_NUMBER_MATCH, SES_NUMBER_MATCH`).
- `assurance_runs`: added `work_order_id`, `service_entry_sheet_id` composite FKs + widened `ck_assurance_runs_scope` (`+SERVICE_WORK_ORDER, SERVICE_ENTRY_SHEET, SERVICE_PERIOD, SERVICE_INVOICE`).
- **Goods tables untouched:** `goods_receipts`, `goods_receipt_lines`, `quality_inspections`, `non_conformance_reports` have zero structural changes.

---

## 6. Migration 0005 Details & Revision ID Note

- File: `backend/alembic/versions/0005_services_assurance_canonical.py`
- `revision = "0005_services_assurance"` (23 chars — chosen to fit safely inside Alembic's default `alembic_version.version_num VARCHAR(32)` column, since `"0005_services_assurance_canonical"` is 33 chars, matching `0004_financial_assurance` and `0003_integration_runtime`).
- `down_revision = "0004_financial_assurance"`.
- Migrations `0001`–`0004` were **not modified**.
- Existing `trg_audit_logs_immutable` and `trg_ingestion_events_immutable` triggers remain intact.

---

## 7. RLS & Composite FK Verification

- Catalog verified: **49 tables** total, **47 tables** with `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` and `tenant_isolation_<table_name>` policies (only global `organizations` and `login_attempts` excluded by design).
- Cross-tenant read isolation verified across all 9 Services tables under `ORG_B_ID` context (zero `ORG_A_ID` rows visible).
- Cross-tenant composite FK blocking verified under `app.rls_bypass = 'on'` (`IntegrityError` raised when inserting `ORG_B_ID` work order referencing `ORG_A_ID` supplier).

---

## 8. Integration, Normalization & Correlation Extensions

- Extended the existing integration runtime (`SUPPORTED_ENTITY_TYPES`: 10 → 18) with zero parallel queues or external brokers.
- Preserved idempotent intake, payload SHA-256 conflict detection (`409`), immutable `ingestion_events`, bounded retries, `FOR UPDATE SKIP LOCKED` tenant worker claiming, quarantine & replay, and checkpoint advancement strictly on committed canonical writes.
- Extended `CORRELATION_ENTITY_REGISTRY` from 14 to **23** closed static ORM models, preserving all 6 points of the correlation security protocol (closed allowlist, RLS existence proof without bypass, `anchor_work_order_id` coherence with `DISPUTED` exception, `AI_PROPOSED` verification gate, append-only audit trail, and tenant-scoped orphan integrity scan).

---

## 9. Fixture Scenarios (`services_scenarios.json`)

All 12 deterministic scenarios implemented and executed through the real `MockFixtureSourceAdapter` → `ingest_event_envelope` → `process_tenant_queue` → `replay_quarantined_records` pipeline:
1. `services_happy_path` (9 events: supplier ref, contract map, service-code map, rate card, SLA def, WO, accepted SES, service invoice, payment ref)
2. `services_partial_delivery_acceptance` (`submitted=20, accepted=12, rejected=2, pending=6`)
3. `services_rejected_delivery`
4. `services_missing_or_late_contract` (`UNMAPPED_CONTRACT` quarantine)
5. `services_unmapped_supplier_or_service_code` (`UNMAPPED_SUPPLIER` & `UNMAPPED_SERVICE_CODE` quarantine)
6. `services_sla_incident` (P1 breakdown timestamps + `service_sla_measurements`)
7. `services_timesheet_submission_approval` (submitted → approved)
8. `services_milestone_submission_acceptance` (submitted → accepted)
9. `services_duplicate_replay` (`DUPLICATE` outcome, 0 reprocessed)
10. `services_conflicting_payload_hash` (`409` `ApiException`)
11. `services_out_of_order_records` (early SES quarantined as `MISSING_PARENT` → late WO arrives → replay succeeds)
12. `services_mixed_goods_services_po_invoice` (single `MIXED` PO + single `MIXED` invoice with `GOODS` & `SERVICE` lines)

---

## 10. Seed-Data Changes

- Reused existing `SUP-1002` and `SLA-2026-0118` in `backend/app/seed.py`.
- Added idempotent `_seed_services_contract_terms_idempotent(db)` inserting (only if absent):
  - `ServiceRateCard`: `RC-CNC-TECH-STD` (`SVC-CNC-MAINT`, `$165.0000/HR`, OT `1.5x`, `VERIFIED_ACTIVE`, marked `isDemoFixture: true`).
  - `ServiceSlaDefinition`: `SLA-CNC-P1-RESP` (`RESPONSE_TIME_HOURS <= 4.0000`, `CALENDAR_HOURS`, `10%` period fee credit, `25%` cap, `VERIFIED_ACTIVE`, marked `isDemoFixture: true`).
- Verified repeated execution creates zero duplicates.

---

## 11. Test & Verification Results

### Backend Test Suites (Dedicated Test DB: `supplier_contract_control_test`)
- `tests/test_milestone_1.py`: **6 / 6 PASSED**
- `tests/test_canonical_schema_2b.py`: **7 / 7 PASSED** (including `0005 → 0001 → head` round-trip)
- `tests/test_integration_runtime_2c2.py`: **7 / 7 PASSED** (including `0003` round-trip & immutability trigger)
- `tests/test_financial_assurance_2c3.py`: **6 / 6 PASSED** (Goods assurance engine & 20 rules untouched)
- `tests/test_services_schema_and_ingestion_2d2a.py`: **5 / 5 PASSED** (after fixing `billingModel` `"PER_VISIT"` → `"UNIT_RATE"` in Scenario 3 and test-helper post-commit RLS refresh)
- **Total Backend:** **31 / 31 PASSED** (0 failed, 0 skipped)

### Frontend Regression (Zero Frontend Files Modified)
- `npm test -- --run`: **20 / 20 Vitest tests PASSED** (3/3 test files)
- `npm run lint` (`tsc --noEmit`): **PASSED** (0 errors)
- `npm run build` (`tsc -b && vite build`): **PASSED** (built in 21.08s)

### Migration Round-Trip & Database Targets
- **Isolated Test DB (`localhost:5432/supplier_contract_control_test`):**
  - `upgrade head` (`0001 → 0005`): **SUCCEEDED** (49 tables / 47 RLS policies)
  - `downgrade 0004_financial_assurance` (`0005 → 0004`): **SUCCEEDED** (40 tables; all 9 Services tables dropped)
  - `upgrade head` (`0004 → 0005`): **SUCCEEDED** (49 tables)
  - Full `0005 → 0001_milestone_1_foundation → head` via Suite 7 of `test_canonical_schema_2b.py`: **SUCCEEDED**
- **Local Development DB (`localhost:5432/supplier_contract_control`):**
  - Forward-only `alembic upgrade head` (`0004_financial_assurance → 0005_services_assurance`) + idempotent `python -m app.seed` executed cleanly to keep the local FastAPI dev runtime aligned with ORM metadata. *(Downgrade was NOT executed against the development database.)*

---

## 12. Known Limitations & Unresolved Risks

1. **Full Date-Range Overlap on `service_rate_cards`:** The PostgreSQL index `uq_svc_rc_active_eff_start` guards exact duplicate `effective_from` dates; arbitrary intersecting date ranges (e.g., `Jan–Jun` vs `Mar–Dec`) are enforced transactionally in `services_normalizer._check_rate_card_overlap`. If future manual rate-card CRUD APIs are added in Task 2D.2b, they must invoke the same helper (or introduce a superuser-installed `btree_gist` `EXCLUDE` constraint).
2. **RBAC `service:manage_sla_waiver`:** Permission definition is registered in `backend/app/core/security.py`, but no SLA waiver API, workflow, or frontend UI exists yet (deferred to Task 2D.2b/2D.3).
3. **Invalid Enum Validation in Normalizer:** Unknown enum values on optional Services fields (e.g., invalid `workOrderType`) currently rely on PostgreSQL CHECK constraints rather than explicit `QuarantineRequiredError` pre-checks; adding explicit allowlist pre-checks in `services_normalizer.py` can be done incrementally in Task 2D.2b.
4. **Live Enum Sync / FastAPI Routers:** No Services read or evaluation endpoints (`/api/v1/services/*`, `/api/v1/assurance/evaluate/work-orders/*`, `/api/v1/reconciliation/services`) were implemented in this task.

---

## 13. Explicit Confirmations

- **Commits / Pushes:** **NO commits, NO pushes, NO branch switches, and NO resets** were performed.
- **Task 2D.2b Status:** **Task 2D.2b has NOT been started.** No Services deterministic assurance engine, `RULE-SVC-*` rules, payable/hold/SLA-credit calculations, or Services APIs were implemented.
- **Unmodified Safeguards:** Migrations `0001`–`0004`, `backend/app/core/money.py`, `backend/app/api/v1/governance.py`, `backend/app/modules/assurance/*`, and all frontend source files remain untouched.
