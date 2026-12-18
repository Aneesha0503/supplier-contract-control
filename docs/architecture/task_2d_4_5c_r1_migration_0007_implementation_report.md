# Task 2D.4.5C-R1 — Controlled Migration 0007 Implementation Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `supplier-contract-control` (branch `main`)
- **Starting Approved Head:** `0006_supplier_foundation`
- **New Migration Implemented:** `0007_contract_versioning.py` (`revision = "0007_contract_versioning"`, `down_revision = "0006_supplier_foundation"`)
- **Date:** 2026-12-17

---

## 1. Executive Summary

Implemented **Step 1 only** of the approved Task 2D.4.5C Contract Versioning roadmap via additive Alembic migration `backend/alembic/versions/0007_contract_versioning.py` and matching SQLAlchemy 2.0 ORM updates in `backend/app/models/entities.py`.

The migration establishes strict separation between:
1. **`contracts`** — long-lived contract identity, parent MSA hierarchy, integration provenance, and `current_version_id` projection.
2. **`contract_amendments`** — isolated tenant-scoped amendment workflow table (`DRAFT` through `EXECUTED`/`SCHEDULED`/`EFFECTIVE`/`SUPERSEDED`/`REJECTED`/`WITHDRAWN`).
3. **`contract_versions`** — immutable, execution-grade chronological snapshot ledger (`sequence_number >= 1`, half-open effective intervals `[effective_from, effective_to)`, term/SLA/obligation snapshots, explicit `snapshot_provenance`, partial unique single-current enforcement, and PostgreSQL trigger `trg_contract_versions_immutable`).

All migration, constraint, RLS, direct-SQL immutability trigger, conservative backfill, and round-trip (`0007 -> 0006 -> 0007`) tests ran exclusively against `supplier_contract_control_test`, with **74 / 74** backend tests passing. The development database (`supplier_contract_control`) remained untouched at `0006_supplier_foundation`.

---

## 2. Initial Repository & Working-Tree State

- Confirmed existing uncommitted Task 2D.4.2, Task 2D.4.4, Task 2D.4.5B, and Task 2D.4.5C design artifacts were preserved untouched.
- Confirmed Alembic head had no branches (`0006_supplier_foundation (head)`), migrations `0001`–`0006` were clean, pre-migration app table count was `49` (plus `alembic_version`), and test DB pre-migration backup was captured at `C:\Users\Uday\.gemini\antigravity\brain\3892b3f7-dfcb-485c-8a0b-7e7355600577\scratch\scc_test_pre_0007.dump` (`466,388` bytes, exit `0`).

---

## 3. Confirmed Alembic Starting & Target Revisions

- **Starting head (before `0007`):** `0006_supplier_foundation`
- **Development DB (`supplier_contract_control`) revision throughout and after task:** `0006_supplier_foundation` (`49` app tables)
- **Test DB (`supplier_contract_control_test`) final revision:** `0007_contract_versioning (head)` (`50` app tables)

---

## 4. Exact Migration & ORM / Test Files Changed

### Created Files
- `backend/alembic/versions/0007_contract_versioning.py` — Migration `0007_contract_versioning` (`upgrade()`, `downgrade()`, RLS, `prevent_contract_version_mutation()`, baseline backfill).
- `backend/tests/test_contract_versioning_0007.py` — Comprehensive Section 10 & 11 security, direct-SQL trigger, composite-FK, backfill provenance, and round-trip suite.
- `docs/architecture/task_2d_4_5c_r1_migration_0007_implementation_report.md` — This report.

### Modified Files
- `backend/app/models/entities.py` — Added `ContractAmendment` ORM model; extended `Contract`, `ContractVersion`, `Document`, and `AssuranceRun` models, composite FKs, constraints, indexes, and explicit relationship `foreign_keys` / `overlaps` declarations (zero SQLAlchemy `SAWarning`s).
- Parity adjustments in existing schema round-trip tests (to reflect `50` app tables / `48` RLS tenant-scoped tables at `head = 0007_contract_versioning`, while explicitly checking `49` tables and absent `0007` columns at revision `0006` during `0006` round-trip):
  - `backend/tests/test_canonical_schema_2b.py` (`49 -> 50` app tables, `47 -> 48` tenant-scoped RLS tables)
  - `backend/tests/test_services_schema_and_ingestion_2d2a.py` (`49 -> 50` app tables)
  - `backend/tests/test_supplier_foundation_2d42.py` (stepped `0007 -> 0006` before asserting `0006`-specific absence of `0007` columns and `49` tables, then returning `upgrade head` to verify `50` tables).

---

## 5. New Table & Column Inventory

- **New Table (1):** `contract_amendments` (38 columns covering workflow state, amendment kind, signed `commercial_delta`, ISO-4217 `currency`, `modified_clauses`, `proposed_terms_delta`, `origin_type`, source/document provenance, actor audit IDs, and SoD enforcement).
- **`contract_versions` Extensions (29 columns):** `sequence_number`, `version_kind`, `version_status`, `is_current`, `supersedes_version_id`, `originating_amendment_id`, `executed_document_id`, `executed_document_sha256`, `legal_approver`, `executed_at`, `modified_clauses`, `currency`, `total_contract_value_snapshot`, `payment_terms_snapshot`, `covered_plants_snapshot`, `price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot`, `obligations_snapshot`, `snapshot_provenance` (`SOURCE_VERIFIED | BASELINE_CAPTURED | INFERRED_UNVERIFIED`), `record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `source_payload_sha256`, `ingested_event_id`, `created_by_id`.
- **`contracts` Extensions (13 columns + 3 nullable relaxations):** `legal_entity_id`, `parent_contract_id`, `current_version_id`, `record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `last_source_payload_sha256`, `sync_status`, `provenance_metadata`, `updated_at`; relaxed `expiration_date`, `contract_owner`, and `legal_reviewer` to nullable.
- **`assurance_runs` Extensions (1 column):** nullable `contract_version_id`.
- **`documents` Extensions (4 columns):** `contract_version_id`, `contract_amendment_id`, `document_role`, `extraction_provenance`.

---

## 6. RLS & `FORCE ROW LEVEL SECURITY` Verification

Verified directly in `pg_class` & `pg_policies` on `supplier_contract_control_test`:
- `contract_amendments`: `relrowsecurity = TRUE`, `relforcerowsecurity = TRUE`.
- Policy `tenant_isolation_contract_amendments` uses standard SCC predicate:
  `current_setting('app.rls_bypass', true) = 'on' OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`.
- Across all `50` application tables: `48` tenant-scoped tables have `ENABLE + FORCE ROW LEVEL SECURITY`, and only `2` global tables (`organizations`, `login_attempts`) remain without RLS.
- Cross-tenant direct-SQL verification (`test_02_contract_amendments_rls_and_cross_tenant_isolation`) confirmed Tenant A returns `0` rows on `SELECT`, `0` rows on `UPDATE`/`DELETE`, and fails on cross-tenant `INSERT` against Tenant B's `contract_amendments` row.

---

## 7. Foreign-Key & Index Inventory

- **Tenant-safe Composite Foreign Keys (`ON DELETE RESTRICT` unless noted):**
  - `contract_amendments`: `fk_amd_org_contract`, `fk_amd_org_base_ver`, `fk_amd_org_res_ver`, `fk_amd_org_src_sys`, `fk_amd_org_ing_evt` (`ON DELETE SET NULL (ingested_event_id)` preserving `organization_id`), `fk_amd_org_src_doc`, `fk_amd_org_exec_doc`, `fk_amd_org_submitter`, `fk_amd_org_reviewer`, `fk_amd_org_approver`, `fk_amd_org_executor`.
  - `contract_versions`: `fk_contract_versions_org_contract` hardened from `ON DELETE CASCADE` -> `ON DELETE RESTRICT`; `fk_cv_org_supersedes`, `fk_cv_org_amendment` (`DEFERRABLE INITIALLY DEFERRED`), `fk_cv_org_exec_doc`, `fk_cv_org_src_sys`, `fk_cv_org_ing_evt` (`ON DELETE SET NULL (ingested_event_id)`), `fk_cv_org_creator`.
  - `contracts`: `fk_contracts_org_legal_entity`, `fk_contracts_org_parent`, `fk_contracts_org_src_sys`, and 3-column `fk_contracts_org_current_ver (organization_id, id, current_version_id) -> contract_versions(organization_id, contract_id, id) DEFERRABLE INITIALLY DEFERRED` (verified to block pointing a contract's `current_version_id` at another contract's version even in the same tenant).
  - `assurance_runs`: `fk_assurance_runs_org_contract_version (organization_id, contract_version_id) -> contract_versions(organization_id, id) ON DELETE RESTRICT`.
  - `documents`: `fk_documents_org_contract_ver`, `fk_documents_org_contract_amd`.
- **Unique Constraints & Indexes:**
  - `uq_contract_versions_org_ctr_id`, `uq_contract_versions_seq (organization_id, contract_id, sequence_number)`, partial unique `uq_contract_versions_org_ctr_current WHERE is_current = TRUE`, partial unique `uq_contract_versions_org_src_ext`.
  - `uq_contract_amendments_org_id`, `uq_contract_amendments_org_ctr_code`, partial unique `uq_contract_amendments_org_src_ext`, `ix_contract_amendments_org_ctr_state`.
  - Partial unique `uq_contracts_org_src_ext_rec`, `ix_contracts_org_parent`, `ix_assurance_runs_org_ctr_ver`.

---

## 8. Immutable Trigger Behavior & Direct SQL Test Results

Function `prevent_contract_version_mutation()` + trigger `trg_contract_versions_immutable` (`BEFORE UPDATE OR DELETE ON contract_versions`) verified via direct SQL in `test_04_direct_sql_trigger_immutability_and_state_transitions`:
- `DELETE FROM contract_versions` -> rejected (`SQLSTATE 55000`).
- Direct updates to `price_schedule_snapshot`, `total_contract_value_snapshot`, `sla_terms_snapshot`, `currency`, `commercial_delta`, `sequence_number`, `version_number`, `amendment_code`, `effective_from` -> rejected (`SQLSTATE 55000`).
- Replacing or clearing `executed_document_id` once populated -> rejected (`SQLSTATE 55000`).
- Reopening or altering a closed `effective_to` -> rejected (`SQLSTATE 55000`).
- Invalid state transitions (`SUPERSEDED -> EFFECTIVE`, `EFFECTIVE -> SCHEDULED`, `TERMINATED -> EFFECTIVE`, arbitrary `is_current` flip without valid transition) -> rejected (`SQLSTATE 55000`).
- Controlled valid transitions succeeded: `executed_document_id: NULL -> doc_id`, `EFFECTIVE -> SUPERSEDED` (`is_current: TRUE -> FALSE`, `effective_to: NULL -> 2026-07-01`), `SCHEDULED -> EFFECTIVE` (`is_current: FALSE -> TRUE`), and `EFFECTIVE -> TERMINATED` (`is_current: TRUE -> FALSE`).

---

## 9. Backfill Strategy & Pre/Post Row Counts

- **Initial Test DB (`supplier_contract_control_test`, before first `0007` upgrade):**
  - `organizations: 2`, `contracts: 3`, `contract_versions: 1` (`MSA-2026-0041`), `contracts_without_versions: 2` (`SLA-2026-0118`, `AERO-MSA-9001`), `obligations: 2`, `documents: 2`, `assurance_runs: 1`, `service_rate_cards: 1`, `service_sla_definitions: 1`.
- **On `0006 -> 0007` upgrade (`test_contract_versioning` step 5 + `test_06` verification):**
  - `2` missing baseline `v1.0 BASE` versions synthesized cleanly (`SLA-2026-0118`, `AERO-MSA-9001`) with `sequence_number = 1`, `BASELINE_CAPTURED`, `is_current = TRUE`, and `contracts.current_version_id` populated for all `3` contracts.
  - Existing `assurance_runs.contract_version_id` remained `NULL` on every historical run (`test_05`).
- **Final Post-Test State Verified:**
  - Development DB (`supplier_contract_control`): `0006_supplier_foundation`, `49` app tables (`contracts: 4`, `contract_versions: 2`, `assurance_runs: 3`, unchanged).
  - Test DB (`supplier_contract_control_test`): `0007_contract_versioning`, `50` app tables (`contract_amendments` created).

---

## 10. Snapshot Provenance Classification

Verified in `test_06_conservative_backfill_provenance_and_roundtrip`:
- Newly synthesized or single-version legacy baseline rows (captured directly from contract header at migration time): marked `BASELINE_CAPTURED`.
- Explicitly tested multi-version legacy contract (`LEGACY-MULTI-01` seeded at `0006` with `v1.0` `Superseded` + `v2.0` `Executed Active` and header `price_schedule`):
  - Historical `seq=1` (`v1.0`) was assigned `version_status = 'SUPERSEDED'`, `is_current = FALSE`, **`snapshot_provenance = 'INFERRED_UNVERIFIED'`**, and `price_schedule_snapshot = []` (preventing false attribution of current header prices to historical `v1.0`).
  - Active `seq=2` (`v2.0`) was assigned `version_status = 'EFFECTIVE'`, `is_current = TRUE`, **`snapshot_provenance = 'BASELINE_CAPTURED'`**, and linked to `contracts.current_version_id`.

---

## 11. Assurance History Preservation

Verified in `test_05_amendment_sod_currency_and_historical_assurance_runs`:
- Seeded historical `assurance_runs` rows retained `contract_version_id IS NULL` with original `result_payload`, `evidence_fingerprint`, `recommended_payable`, and `recommended_hold` untouched.
- Cross-tenant `AssuranceRun.contract_version_id` assignment is rejected by `fk_assurance_runs_org_contract_version`.

---

## 12. Migration Upgrade & Round-Trip Results

1. **Upgrade `0006 -> 0007` on `supplier_contract_control_test`:** `EXIT 0`, ORM metadata parity across all `50` tables = exact match (`set()` drift).
2. **Downgrade `0007 -> 0006` & Re-upgrade `0006 -> 0007` (`test_06`):** `EXIT 0`. Confirmed `0006` state restores `49` tables (`contract_amendments`, triggers, and `0007` columns removed cleanly) without corrupting `0006` schema. *(Downgrade note: `0007`-only amendment workflows and version snapshots are dropped upon downgrade, requiring a pre-migration backup in operational environments.)*

---

## 13. Backend Regression & Syntax Check Results

| Check | Command | Outcome | Notes |
|---|---|---|---|
| Migration `0007` Focused Suite | `.\.venv\Scripts\pytest.exe tests/test_contract_versioning_0007.py -v --tb=short` | **6 passed, 0 failed** (`17.41s`) | Covers all 20 Section 10 checks + backfill & round-trip |
| Full Backend Regression Suite | `.\.venv\Scripts\pytest.exe -v --tb=short` | **74 passed, 0 failed** (`198.20s`) | Zero SQLAlchemy mapper warnings (1 pre-existing Starlette `httpx` deprecation warning) |
| Python Syntax Compilation | `.\.venv\Scripts\python.exe -m py_compile app/models/entities.py alembic/versions/0007_contract_versioning.py tests/test_contract_versioning_0007.py` | **PASS (exit 0)** | Clean |

---

## 14. Warnings, Deferred Scope & Confirmations

- **Deferred Scope (Non-Goals Preserved):** No contract versioning/amendment service FSM methods, ingestion handlers (`CONTRACT`, `CONTRACT_AMENDMENT`), `/versions` or `/amendments` FastAPI routes, effective-date resolvers, Goods/Services assurance engine changes, fingerprint changes, or frontend edits were implemented. Note: `contract:update`, `contract:create_amendment`, `contract:review_amendment`, and `contract:verify_version` permissions will be added in Step 2 alongside the amendment APIs.
- **Confirmed:** Development database `supplier_contract_control` was **never migrated** (`alembic current` remains `0006_supplier_foundation`).
- **Confirmed:** Migrations `0001`–`0006` were **never modified** (`git diff --name-only alembic/versions` is empty).
- **Confirmed:** Zero Git commits and zero pushes were performed. Stopped and awaiting explicit approval for Step 2 (**Contract Versioning Services, Ingestion & APIs**).
