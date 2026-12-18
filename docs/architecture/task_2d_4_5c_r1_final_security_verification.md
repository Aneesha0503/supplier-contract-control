# Task 2D.4.5C-R1-V — Migration 0007 Final Security Verification

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Mode:** Strictly Read-Only Security & Schema Verification (Zero code, migration, test, database, environment, or Git modifications)
- **Scope Verified:** `backend/alembic/versions/0007_contract_versioning.py`, `backend/app/models/entities.py`, `backend/tests/test_contract_versioning_0007.py`
- **Date:** 2026-12-17

---

## Executive Summary

A read-only security and database-invariant review of **Migration `0007_contract_versioning`** confirms that structural immutability (row deletion blocking, 36 frozen snapshot/sequence/identity/provenance columns, single-current partial uniqueness, closed-window protection, and historical `assurance_runs` preservation) is **strongly enforced at the PostgreSQL layer** via `prevent_contract_version_mutation()`, `trg_contract_versions_immutable`, composite `RESTRICT` foreign keys, and check constraints, and verified by direct-SQL tests.

However, this review identifies **four genuine database-layer authorization and document-validation gaps** that must be understood (and tracked into Step 2 / `0007`-hardening) rather than assumed away:
1. **No caller-role or stored-procedure boundary on allowed state transitions:** Any connection using the ordinary application DB role (`scc_app`) holds direct SQL `UPDATE` privileges to execute permitted transitions (`SCHEDULED -> EFFECTIVE`, `SCHEDULED -> TERMINATED`, `EFFECTIVE -> SUPERSEDED`, `EFFECTIVE -> TERMINATED`, `effective_to: NULL -> date`, `executed_document_id: NULL -> uuid`) without invoking a `SECURITY DEFINER` DB procedure or Step 2 backend service.
2. **Permits `effective_to: NULL -> closing_date` without a state transition or `effective_from <= CURRENT_DATE` check on promotion:** `prevent_contract_version_mutation()` allows an `EFFECTIVE` row's `effective_to` to be closed without transitioning to `SUPERSEDED`/`TERMINATED`, and allows `SCHEDULED -> EFFECTIVE` without verifying `effective_from <= CURRENT_DATE`.
3. **Late `executed_document_id` link cannot populate `executed_document_sha256`:** `executed_document_sha256` is strictly immutable in Block 1 (`L910`), while `executed_document_id` allows `NULL -> document_id` (`L943`), preventing atomic post-insert checksum capture when a version was initially created without a document.
4. **No document-role, SHA-256 checksum, or execution-evidence validation at DB level:** `fk_cv_org_exec_doc` validates same-tenant FK existence in `documents` only; it does not enforce `document_role IN ('EXECUTED_CONTRACT', 'EXECUTED_AMENDMENT', 'SIGNATURE_CERTIFICATE')`, checksum parity with `documents.sha256_digest`, or non-null `executed_at`.

---

## Detailed Item-by-Item Verification

### Item 1 — Complete Inspection of `prevent_contract_version_mutation()` & `trg_contract_versions_immutable`

- **References:**
  - Trigger function: `prevent_contract_version_mutation()` ([0007_contract_versioning.py:881-987](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L881-L987))
  - Trigger binding: `trg_contract_versions_immutable` (`BEFORE UPDATE OR DELETE ON contract_versions FOR EACH ROW`, [0007_contract_versioning.py:992-995](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L992-L995))
  - Table check & unique constraints: `ck_cv_*`, `uq_contract_versions_seq`, `uq_contract_versions_org_ctr_current`, `uq_contract_versions_org_ctr_id` ([0007_contract_versioning.py:617-724](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L617-L724), [entities.py:709-805](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/entities.py#L709-L805))
- **Actual Implementation Behavior:**
  - Runs on every `BEFORE UPDATE OR DELETE` against `contract_versions` (installed strictly post-backfill at Step 11).
  - Unconditionally rejects `DELETE` (`TG_OP = 'DELETE'`) with PostgreSQL `ERRCODE = '55000'`.
  - Unconditionally rejects updates (`IS DISTINCT FROM`) to **36** immutable columns (`id`, `organization_id`, `contract_id`, `sequence_number`, `version_number`, `amendment_code`, `version_kind`, `supersedes_version_id`, `originating_amendment_id`, `title`, `status`, `effective_from`, `commercial_delta`, `clause_summary`, `executed_document_sha256`, `legal_approver`, `executed_at`, `modified_clauses`, `currency`, `total_contract_value_snapshot`, `payment_terms_snapshot`, `covered_plants_snapshot`, `price_schedule_snapshot`, `sla_terms_snapshot`, `header_terms_snapshot`, `obligations_snapshot`, `snapshot_provenance`, `record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `source_payload_sha256`, `ingested_event_id`, `created_by_id`, `created_at`).
  - Evaluates four mutable lifecycle columns (`version_status`, `is_current`, `effective_to`, `executed_document_id`) against transition guards.
- **Enforcement Layer:** **PostgreSQL trigger + constraints** (`SQLSTATE 55000` / `IntegrityError`). *(Not yet surfaced cleanly as HTTP `409` domain errors because Step 2 service layer is outside R1 scope.)*
- **Existing Test Coverage:** Verified via direct SQL in [test_contract_versioning_0007.py:428-611](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_contract_versioning_0007.py#L428-L611) (`test_04_direct_sql_trigger_immutability_and_state_transitions`).
- **Gaps Found:** None on historical column protection or `DELETE` prevention; `INSERT`-time rules are handled by `CHECK`/`UNIQUE`/`FK` constraints (`ck_cv_current_must_be_effective`, `uq_contract_versions_org_ctr_current`, `uq_contract_versions_seq`), not the trigger itself (no `BEFORE INSERT` half-open overlap guard beyond service logic).

---

### Item 2 — Exact Authorization & Guard Mechanism per Controlled Transition

| Transition / Mutation | Trigger & Constraint Rules Enforced (`0007_contract_versioning.py`) | Current Authorization Mechanism | Enforcement Layer |
|---|---|---|---|
| **`SCHEDULED -> EFFECTIVE`** | Allowed in `L963` (`OLD.version_status = 'SCHEDULED' AND NEW.version_status IN ('EFFECTIVE', 'TERMINATED')`). Partial unique `uq_contract_versions_org_ctr_current` ensures at most one `is_current = TRUE` row per contract. If `is_current` flips `FALSE -> TRUE`, `L973-974` permits it strictly alongside `SCHEDULED -> EFFECTIVE`. | **None at DB privilege level** (structural FSM guard only). Step 2 FastAPI RBAC/rollforward service not yet implemented. | **PostgreSQL structural check** (`L961-983`); **Neither** for caller/date auth. |
| **`SCHEDULED -> TERMINATED`** | Allowed in `L963`. `ck_cv_current_must_be_effective` requires `is_current = FALSE`. | **None at DB privilege level**. No Step 2 withdrawal/cancellation service yet. | **PostgreSQL structural check** (`L961-969`, `L720-724`); **Neither** for caller auth. |
| **`EFFECTIVE -> SUPERSEDED`** | Allowed in `L964`. If `OLD.is_current = TRUE`, `ck_cv_current_must_be_effective` + `L976-978` force `is_current: TRUE -> FALSE`. Does not require `effective_to` to close or a successor row to exist. | **None at DB privilege level**. | **PostgreSQL structural check** (`L961-983`); **Neither** for caller/successor existence. |
| **`EFFECTIVE -> TERMINATED`** | Allowed in `L964`. Forces `is_current = FALSE` via `L976-978` & `ck_cv_current_must_be_effective`. | **None at DB privilege level** (explicitly relies on future authorized termination policy in Step 2). | **PostgreSQL structural check**; **Neither** for policy authorization. |
| **`executed_document_id: NULL -> doc_id`** | Allowed iff `OLD.executed_document_id IS NULL` (`L943-946`) and `(organization_id, doc_id)` exists in `documents` (`fk_cv_org_exec_doc`, `L651-658`). Any subsequent update (`IS DISTINCT FROM` when non-null) raises `55000`. | **None at DB privilege level** beyond tenant FK existence. | **PostgreSQL trigger (`L943`) + tenant FK**; **Neither** for document role/checksum. |
| **`is_current` changes** | `FALSE -> TRUE` allowed **strictly** when `OLD.version_status = 'SCHEDULED' AND NEW.version_status = 'EFFECTIVE'` (`L973-974`); `TRUE -> FALSE` allowed **strictly** when `OLD.version_status = 'EFFECTIVE' AND NEW.version_status IN ('SUPERSEDED', 'TERMINATED')` (`L976-977`). | **PostgreSQL invariant** blocks standalone `is_current` flips without corresponding state transition; does not authenticate which service invoked the SQL. | **PostgreSQL trigger (`L971-983`) + partial unique index (`L622-628`)**. |
| **`effective_to: NULL -> closing_date`** | Allowed iff `OLD.effective_to IS NULL` and `NEW.effective_to >= OLD.effective_from` (`L949-958`, `ck_cv_dates`). Closed `effective_to` can never be reopened or modified (`L950-953`). | **Gap:** Trigger allows `NULL -> closing_date` even when `version_status` stays `'EFFECTIVE'` (i.e. without superseding or terminating). | **PostgreSQL trigger (`L949-958`)**; **Neither** for coupling with supersession/termination or caller auth. |

- **Existing Test Coverage:** `test_04_direct_sql_trigger_immutability_and_state_transitions` ([test_contract_versioning_0007.py:488-611](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_contract_versioning_0007.py#L488-L611)) directly executes and passes valid `executed_document_id` link, `EFFECTIVE -> SUPERSEDED` (`TRUE -> FALSE`, `effective_to` closing), `SCHEDULED -> EFFECTIVE` (`FALSE -> TRUE`), `EFFECTIVE -> TERMINATED` (`TRUE -> FALSE`), duplicate-current `IntegrityError`, and invalid transitions (`SUPERSEDED -> EFFECTIVE`, `EFFECTIVE -> SCHEDULED`, `TERMINATED -> EFFECTIVE`, arbitrary `is_current` toggle).

---

### Item 3 — Direct Updates by Ordinary Application Database Role (`scc_app`)

- **References:** [0007_contract_versioning.py:881-987](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L881-L987); [database.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/database.py); [test_contract_versioning_0007.py:547-600](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_contract_versioning_0007.py#L547-L600).
- **Actual Implementation Behavior:**
  - In `test_04`, `db_session` executes as the ordinary application DB role (`scc_app` connected to `supplier_contract_control_test`). Direct SQL `UPDATE` statements performing valid state transitions (`SCHEDULED -> EFFECTIVE`, `EFFECTIVE -> SUPERSEDED`, `EFFECTIVE -> TERMINATED`, `effective_to: NULL -> date`, `executed_document_id: NULL -> doc_id`) succeed without calling an application service or stored procedure.
  - Because `scc_app` is the table owner / holds `UPDATE` privilege on `contract_versions` and no `SECURITY DEFINER` stored procedure or role-restricted GUC/procedure guard is installed, **an ordinary application DB role CAN execute permitted state transitions directly via SQL**.
  - Note: A naive `set_config('app.allow_version_transition', ...)` session-variable guard was intentionally *not* added, as ordinary roles can spoof `set_config` unless restricted by a `SECURITY DEFINER` procedure.
- **Enforcement Layer:** Structural guards enforced by **PostgreSQL** (`prevent_contract_version_mutation()`); caller-identity / procedure-level authorization currently enforced by **Neither** (Step 2 FastAPI RBAC/SoD layer pending; DB-role privilege separation not yet applied).
- **Existing Test Coverage:** Proven empirically by `test_04` lines `549-601` executing raw SQL transitions directly under `scc_app`.
- **Security & Integrity Gaps Identified:**
  1. `scc_app` could directly promote a future `SCHEDULED` version (`effective_from > CURRENT_DATE`) to `EFFECTIVE`, or terminate an `EFFECTIVE` version (`EFFECTIVE -> TERMINATED`), or close `effective_to` without changing `version_status` away from `'EFFECTIVE'`.
  2. In an environment where SQL injection or ad-hoc DB access as `scc_app` occurs, permitted lifecycle updates bypass `audit_logs` and RBAC (`contract:verify_version`).
- **Recommended Corrections:**
  1. **Tighten trigger conditions (optional hardening in follow-up migration or Step 2):**
     - Require `OLD.effective_from <= CURRENT_DATE` on `SCHEDULED -> EFFECTIVE`.
     - Reject closing `effective_to` (`NULL -> date`) unless `NEW.version_status IN ('SUPERSEDED', 'TERMINATED')` (except possibly setting `effective_to` on initial insert or explicit `TERMINATED`).
  2. **True DB-layer execution control (if defense against compromised `scc_app` session is required):** Move table ownership of `contract_versions` to a migration/admin DB role, `REVOKE UPDATE ON contract_versions FROM scc_app`, and expose transition operations exclusively through `SECURITY DEFINER` PostgreSQL functions (e.g., `scc_promote_scheduled_version(...)`, `scc_supersede_contract_version(...)`) that validate prerequisites cleanly while logging or pairing with application audit entries.

---

### Item 4 — Executed-Document Reference Validation (`role`, `checksum`, `execution evidence`)

- **References:**
  - `contract_versions.executed_document_id`, `executed_document_sha256`, `executed_at`, `legal_approver` ([0007_contract_versioning.py:293-301, 651-658, 910, 943-946](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L651-L658))
  - `documents.document_role`, `extraction_provenance`, `sha256_digest` ([entities.py:1012-1035](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/entities.py#L1012-L1035))
  - Test insert with linked `doc1` ([test_contract_versioning_0007.py:406-416](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_contract_versioning_0007.py#L406-L416))
- **Actual Implementation Behavior:**
  - `fk_cv_org_exec_doc` checks **only** that `(organization_id, executed_document_id)` exists in `documents(organization_id, id)`.
  - `documents` in the test/seed baseline default to `document_role = 'SUPPORTING_EVIDENCE'` (`extraction_provenance = 'UNEXTRACTED'`), and inserting `v1_id` in `test_04` with `doc1` (`document_role = 'SUPPORTING_EVIDENCE'`) and `executed_document_sha256 = NULL` succeeds cleanly.
  - Furthermore, when `executed_document_id` transitions `NULL -> doc_id` post-insert (permitted at `L943`), **`L910` prevents setting `executed_document_sha256` alongside it** (`NEW.executed_document_sha256 IS DISTINCT FROM OLD.executed_document_sha256` raises `55000`!).
- **Enforcement Layer:** Same-tenant existence and non-replacement enforced by **PostgreSQL** (`fk_cv_org_exec_doc` + `L943`); `document_role`, SHA-256 digest matching, and `executed_at` / execution evidence enforced by **Neither** right now (planned for Step 2 application service).
- **Existing Test Coverage:** `test_01` verifies column defaults; `test_03` covers cross-tenant FK rejection (`contract_amendments.source_document_id`); `test_04` verifies blocking `executed_document_id` replacement/clearing. **No test currently enforces `document_role` or SHA-256 parity.**
- **Security & Integrity Gaps Identified:**
  1. A `SUPPORTING_EVIDENCE` or `PROPOSED_AMENDMENT` (`AI_EXTRACTED_UNVERIFIED`) document can currently satisfy `fk_cv_org_exec_doc`.
  2. Linking `executed_document_id` after initial `INSERT` leaves `executed_document_sha256` permanently immutable (`NULL`), defeating post-insert hash pinning.
- **Recommended Corrections:**
  1. Prefer inserting executed `contract_versions` with `executed_document_id`, `executed_document_sha256`, and `executed_at` already populated (atomic creation in Step 2 `contract_versioning.py`), and enforce `documents.document_role IN ('EXECUTED_CONTRACT', 'EXECUTED_AMENDMENT', 'SIGNATURE_CERTIFICATE')` + `executed_document_sha256 == doc.sha256_digest` in Step 2 execution validation (and optionally in PostgreSQL via a `BEFORE INSERT OR UPDATE` trigger when `executed_document_id IS NOT NULL`).
  2. If `executed_document_id` late-linking (`NULL -> UUID`) remains permitted, update `prevent_contract_version_mutation()` so `executed_document_sha256` may transition `NULL -> <matching hash>` atomically ONLY in the same `UPDATE` where `executed_document_id` moves `NULL -> UUID`, and otherwise stays strictly immutable.

---

### Item 5 — Scheduled Amendment Withdrawal Without Reopening Predecessor

- **References:** `contract_amendments.amendment_state` (`ck_amd_state`, `'WITHDRAWN'`), `contract_versions.version_status` (`ck_cv_version_status`, `'TERMINATED'`), `prevent_contract_version_mutation()` ([0007_contract_versioning.py:210-214, 696-699, 949-983](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L949-L983)), [test_contract_versioning_0007.py:570-611](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_contract_versioning_0007.py#L570-L611).
- **Actual Implementation Behavior:**
  - `contract_versions` permits transitioning `SCHEDULED -> TERMINATED` (`L963`), keeping `is_current = FALSE` (`ck_cv_current_must_be_effective`), and permits closing `effective_to: NULL -> effective_from` (`ck_cv_dates` uses `effective_to >= effective_from`, representing empty `[T, T)`).
  - Predecessor `v1` (`EFFECTIVE` with `is_current = TRUE`, or already `SUPERSEDED` with closed `effective_to = T`) does **not** need to be reopened or mutated when `v2` moves `SCHEDULED -> TERMINATED`. Attempting to reopen `v1.effective_to` is blocked with `55000` (`test_04:570-579`).
  - `contract_amendments` allows `WITHDRAWN` in `ck_amd_state`.
- **Enforcement Layer:** Immutability & non-reopening of predecessor enforced by **PostgreSQL** (`L950-953`, `L963`); actual amendment-to-version withdrawal orchestration deferred to **Step 2 application code** (currently **Neither** prevents cancelling without creating restoration terms).
- **Existing Test Coverage:** Indirectly covered in `test_04`: closing `v1.effective_to` & blocking reopen (`L553-579`), while `test_04` did not separately assert a `SCHEDULED -> TERMINATED` sequence alongside `ck_cv_dates` `[T, T)` (it tested `EFFECTIVE -> TERMINATED` at `L597-600`).
- **Gap Identified (Minor):** If `v2` (`SCHEDULED`) was created with `effective_to = NULL` (`[T, NULL)`) and its predecessor `v1` already closed `effective_to = T`, cancelling `v2` leaves `contracts.current_version_id` needing a restoration `CORRECTION` version, AND any future point-in-time resolver must ignore `version_status = 'TERMINATED'` (or close `v2.effective_to = T` on cancellation) so `[T, NULL)` on the terminated row does not appear overlapping with `v3` (`CORRECTION`).
- **Recommended Correction:** In Step 2: (a) avoid closing `v1.effective_to` while `v2` is still `SCHEDULED` (only close `v1` on promotion at `effective_from`), OR when cancelling an already-windowed `SCHEDULED` version, set `v2.effective_to = v2.effective_from` (`[T, T)`) during `SCHEDULED -> TERMINATED` AND exclude `TERMINATED` cancelled scheduled rows from overlapping-window ambiguity checks when superseded by `CORRECTION`.

---

### Item 6 — `CORRECTION` Version Strategy at Cancelled Version Boundary

- **References:** `ck_cv_version_kind` (`'CORRECTION'`), `uq_contract_versions_seq`, `uq_contract_versions_org_ctr_current`, `fk_contracts_org_current_ver` ([0007_contract_versioning.py:617-628, 691-694, 825-833](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L691-L694)).
- **Actual Implementation Behavior:**
  - `version_kind` allows `'CORRECTION'`.
  - `uq_contract_versions_seq` enforces unique `(organization_id, contract_id, sequence_number)`, permitting `seq = prev_max + 1`.
  - Because `uq_contract_versions_org_ctr_current` only constrains `WHERE is_current = TRUE`, once the cancelled `v2` is `TERMINATED` (`is_current = FALSE`), a new `v3` (`version_kind = 'CORRECTION'`, `version_status = 'EFFECTIVE'`, `is_current = TRUE`, `supersedes_version_id = v2.id` or `v1.id`, `effective_from = v2.effective_from`, `effective_to = NULL`) with a full snapshot of restored terms can be inserted cleanly, and `contracts.current_version_id` updated to `v3.id`.
  - No PostgreSQL `EXCLUDE` constraint blocks `[T, NULL)` on `v3` alongside `TERMINATED` `v2`.
- **Enforcement Layer:** Structural schema & uniqueness enforced by **PostgreSQL**; workflow orchestration creating `v3` is deferred to **Step 2 application code** (currently **Neither** creates `CORRECTION` versions automatically).
- **Existing Test Coverage:** `ck_cv_version_kind`, `uq_contract_versions_seq`, and `uq_contract_versions_org_ctr_current` verified in `test_01` and `test_04`; multi-version sequential snapshot creation tested in `test_04` / `test_06`; an explicit end-to-end `CORRECTION` row insertion (`SCHEDULED -> TERMINATED -> insert v3 CORRECTION`) should be added in Step 2 tests.
- **Gap Identified:** Same as Item 5 — `CORRECTION` policy rules live cleanly in schema today, requiring Step 2 service implementation and point-in-time resolver filtering for cancelled `[T, T)` `TERMINATED` rows.

---

### Item 7 — Historical Versions, Snapshots & Assurance Runs Preservation

- **References:**
  - `fk_contract_versions_org_contract` (`ON DELETE RESTRICT`, [0007_contract_versioning.py:849-858](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L849-L858))
  - `prevent_contract_version_mutation()` ([0007_contract_versioning.py:889-935](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L889-L935))
  - `assurance_runs.contract_version_id` (`fk_assurance_runs_org_contract_version`, [0007_contract_versioning.py:775-789](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L775-L789), [entities.py:1203-1255](file:///c:/Users/Uday/Desktop/POC_December/backend/app/models/entities.py#L1203-L1255))
  - Backfill `snapshot_provenance` (`BASELINE_CAPTURED` vs `INFERRED_UNVERIFIED`, [0007_contract_versioning.py:552-586](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0007_contract_versioning.py#L552-L586))
- **Actual Implementation Behavior:**
  - Executed/historical `contract_versions` cannot be deleted directly (`55000`), cannot be cascade-deleted from `contracts` (`ON DELETE RESTRICT`), and cannot have any snapshot JSONB, `total_contract_value_snapshot`, `currency`, `commercial_delta`, `snapshot_provenance`, `sequence_number`, or `effective_from` altered.
  - Multi-version legacy history preserves `snapshot_provenance = 'INFERRED_UNVERIFIED'` without fabricating historical price schedules (`price_schedule_snapshot = []`).
  - Existing `assurance_runs` rows keep `contract_version_id = NULL`, original `result_payload`, and original `evidence_fingerprint` completely unmodified; cross-tenant `contract_version_id` binding is blocked by composite FK.
- **Enforcement Layer:** **PostgreSQL** trigger, composite `RESTRICT` FKs, and migration backfill SQL; deterministic runtime binding of future evaluations to `contract_version_id` belongs to **Step 3**.
- **Existing Test Coverage:** Verified in `test_01` (`RESTRICT` `confdeltype == 'r'`), `test_04` (direct SQL `DELETE` & snapshot/sequence/identity `UPDATE` rejections), `test_05` (historical `AssuranceRun.contract_version_id IS NULL` + cross-tenant FK rejection), and `test_06` (`INFERRED_UNVERIFIED` historical preservation).
- **Gaps Identified:** None within Migration `0007` schema scope; runtime engine version binding & fingerprinting remain intentionally deferred to Step 3 (`Task 2D.4.5C` roadmap).

---

## Summary of Recommended Hardening Before / Alongside Step 2

| Priority | Gap | Recommended Correction |
|---|---|---|
| **P1** | `scc_app` role can run valid direct SQL `UPDATE contract_versions` (`SCHEDULED -> EFFECTIVE`, `TERMINATED`, `effective_to`) bypassing services & audit logs | Route version transitions through audited `SECURITY DEFINER` PostgreSQL procedures (revoking raw `UPDATE` from `scc_app`) OR enforce strict service-tier RBAC + DB trigger date/status coupling (`OLD.effective_from <= CURRENT_DATE` on promotion; require `SUPERSEDED`/`TERMINATED` when closing `effective_to`). |
| **P1** | `executed_document_sha256` frozen at `INSERT` (`NULL`) even if `executed_document_id` links later (`NULL -> UUID`), and `document_role` not checked | Prefer mandatory `executed_document_id` + `executed_document_sha256` + `document_role IN ('EXECUTED_CONTRACT','EXECUTED_AMENDMENT','SIGNATURE_CERTIFICATE')` + hash check at `EXECUTED` creation in Step 2; if post-insert linking remains, permit `NULL -> hash` atomically with `executed_document_id: NULL -> UUID`. |
| **P2** | `SCHEDULED -> EFFECTIVE` not checked for `effective_from <= CURRENT_DATE` in trigger | Add `IF NEW.version_status = 'EFFECTIVE' AND OLD.version_status = 'SCHEDULED' AND NEW.effective_from > CURRENT_DATE THEN RAISE ...` guard if direct promotion protection is desired at DB layer. |

---

*Verified strictly read-only: no source code, migrations, tests, databases, services, or Git state modified.*
