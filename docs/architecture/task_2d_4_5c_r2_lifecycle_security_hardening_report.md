# Task 2D.4.5C-R2 — Contract Version Lifecycle Security Hardening Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Revision:** `0008_cv_lifecycle_hardening` (file: [0008_contract_version_lifecycle_hardening.py](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0008_contract_version_lifecycle_hardening.py), `down_revision = "0007_contract_versioning"`)
- **Date:** 2026-12-17

---

## 1. Root Cause & Remediation Summary

| Gap / Finding (from R1-V) | Root Cause | Remediation Implemented (`0008`) |
|---|---|---|
| **G1 (P1): Direct `UPDATE`/`DELETE` by `scc_app` on `contract_versions`** | `scc_app` owned `contract_versions` and held full `SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER` privileges; triggers allowed structurally valid SQL `UPDATE`s directly from any `scc_app` session. | Moved table/schema ownership in test/migrator workflow to `scc_test_migrator` (migration admin); created non-login role `scc_lifecycle_owner` (`NOLOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOBYPASSRLS`); revoked `UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER` from `PUBLIC` and `scc_app` on `contract_versions` (leaving `SELECT, INSERT` only); exposed transitions solely via 4 `SECURITY DEFINER` PostgreSQL functions owned by `scc_lifecycle_owner`; hardened `prevent_contract_version_mutation()` to reject any `current_user <> 'scc_lifecycle_owner'` or missing operation context (`42501`). |
| **G2 (P1): Unvalidated executed document refs & frozen post-insert `executed_document_sha256`** | `fk_cv_org_exec_doc` checked tenant-scoped FK existence in `documents` only; `prevent_contract_version_mutation()` froze `executed_document_sha256` & `executed_at` even when `executed_document_id` moved `NULL -> doc_id`. | Added shared `SECURITY DEFINER` validator `_scc_validate_executed_document()`, `BEFORE INSERT` trigger `trg_contract_versions_insert_integrity`, and atomic `scc_attach_contract_version_document(...)`: verifies org + contract/version/amendment linkage, `document_role IN ('EXECUTED_CONTRACT', 'EXECUTED_AMENDMENT', 'SIGNATURE_CERTIFICATE')`, valid 64-hex SHA-256 parity (`lower()` normalized), and `executed_at` presence; blocks post-attachment replacement/clearing. |
| **G3: Independent `effective_to` closure while `EFFECTIVE`** | `prevent_contract_version_mutation()` permitted `effective_to: NULL -> date` without transitioning away from `EFFECTIVE`. | Coupled `effective_to` closure (`NULL -> closing_date`) strictly to `EFFECTIVE -> SUPERSEDED` (`scc_supersede_contract_version`) or `SCHEDULED|EFFECTIVE -> TERMINATED` (`scc_terminate_contract_version`), preserving `[effective_from, effective_to)` semantics and blocking reopening, altering established closing dates, or overlapping intervals. |
| **G4: Early `SCHEDULED -> EFFECTIVE` activation** | No date check existed on `SCHEDULED -> EFFECTIVE`. | `scc_activate_scheduled_contract_version(...)` and `prevent_contract_version_mutation()` compute org business date via `(CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(org.default_timezone, ''), 'America/Chicago'))::date` and reject `effective_from > business_date`, while verifying predecessor closure, single-current-version, execution evidence, and half-open non-overlap. |

---

## 2. Database Privileges: Before vs. After (Observed on `supplier_contract_control_test`)

| Role | Scope | Before `0008` | After `0008` |
|---|---|---|---|
| **`scc_app`** (runtime role) | `public.contract_versions` | Owner (`scc_app`); `INSERT, SELECT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER` | Non-owner (`CV_OWNER: scc_test_migrator`); **`INSERT, SELECT` ONLY** (`UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER` revoked) |
| **`scc_app`** | Lifecycle procedures | Did not exist | `EXECUTE` granted on `_scc_validate_executed_document`, `scc_attach_contract_version_document`, `scc_supersede_contract_version`, `scc_activate_scheduled_contract_version`, `scc_terminate_contract_version` (NO `EXECUTE` on internal `_scc_assert_lifecycle_tenant_context`; cannot `SET ROLE` or `GRANT` privileges) |
| **`PUBLIC`** | `public.contract_versions` & lifecycle procedures | Default schema visibility | Zero privileges (`REVOKE ALL ON public.contract_versions FROM PUBLIC`; `REVOKE ALL ON FUNCTION ... FROM PUBLIC`) |
| **`scc_lifecycle_owner`** (`NOLOGIN NOINHERIT NOCREATEDB NOCREATEROLE NOBYPASSRLS`) | Function ownership & narrow table grants | Did not exist | Owns all 6 lifecycle & helper functions; holds `USAGE` on schema `public`, `SELECT` on `organizations, contracts, contract_amendments, documents, contract_versions`, column `UPDATE (version_status, is_current, effective_to, executed_document_id, executed_document_sha256, executed_at)` on `contract_versions`, and column `UPDATE (current_version_id, updated_at)` on `contracts` (validated against `ENABLE + FORCE ROW LEVEL SECURITY`). |
| **`scc_test_migrator`** (`NOSUPERUSER NOCREATEDB CREATEROLE NOBYPASSRLS`) | Test schema/migration admin | Did not exist | Owns database `supplier_contract_control_test`, schema `public`, and 50 tables (test migrations/truncates only; runtime tests & FastAPI `db_session` run strictly as `scc_app`). |

---

## 3. Stored Function Inventory & Security Properties

All functions are defined in `public`, zero dynamic SQL (`EXECUTE`), fixed `SET search_path = pg_catalog, public`, owned by `scc_lifecycle_owner`, with `prosecdef = TRUE` (`SECURITY DEFINER`) and `PUBLIC` execution revoked:

| Function Signature | Caller Grant (`scc_app`) | Purpose & Hard Preconditions |
|---|---|---|
| `public._scc_assert_lifecycle_tenant_context(uuid)` | Revoked (internal only) | Requires non-null UUID `app.current_org_id` matching `p_organization_id` (`42501`), confirms org exists, returns business date in `organizations.default_timezone`. |
| `public._scc_validate_executed_document(uuid, uuid, uuid, uuid, uuid, text)` | `EXECUTE` (used by `INSERT` trigger & functions) | Validates same-org doc, contract/version/amendment linkage (with SQL `COALESCE(..., FALSE)` NULL guard), `document_role IN ('EXECUTED_CONTRACT', 'EXECUTED_AMENDMENT', 'SIGNATURE_CERTIFICATE')`, valid 64-hex `sha256_digest`, and digest parity (`lower()`). |
| `public.scc_attach_contract_version_document(uuid, uuid, uuid, uuid, timestamptz)` | `EXECUTE` | Locks contract & `SCHEDULED`/`EFFECTIVE` version; requires `executed_document_id IS NULL`; calls `_scc_validate_executed_document`; requires non-null `executed_at` (existing/amendment/arg); atomically populates `executed_document_id`, `executed_document_sha256`, `executed_at`. |
| `public.scc_supersede_contract_version(uuid, uuid, uuid, date)` | `EXECUTE` | Locks contract & `EFFECTIVE` version; requires non-null `p_effective_to >= effective_from`; blocks changing established `effective_to`; checks half-open non-overlap `[from, to)`; transitions `EFFECTIVE -> SUPERSEDED`, `is_current = FALSE`, closes `effective_to`, clears `contracts.current_version_id` if pointing to superseded row. |
| `public.scc_activate_scheduled_contract_version(uuid, uuid, uuid)` | `EXECUTE` | Locks contract & non-current `SCHEDULED` version; rejects `effective_from > org_business_date`; re-validates executed doc/checksum/`executed_at`; blocks if any other `EFFECTIVE`/`is_current` version exists or `supersedes_version_id` is open; checks half-open non-overlap; transitions `SCHEDULED -> EFFECTIVE`, `is_current = TRUE`, updates `contracts.current_version_id`. |
| `public.scc_terminate_contract_version(uuid, uuid, uuid, date)` | `EXECUTE` | Locks contract & `SCHEDULED`/`EFFECTIVE` version; cancels `SCHEDULED -> TERMINATED` with empty `[T, T)` (`effective_to = effective_from`) without reopening predecessor; closes `EFFECTIVE -> TERMINATED` with explicit `effective_to >= effective_from`; sets `is_current = FALSE`; clears `contracts.current_version_id` if applicable. |

---

## 4. Document Validation & Checksum Behavior

- **Approved Roles:** `EXECUTED_CONTRACT`, `EXECUTED_AMENDMENT`, `SIGNATURE_CERTIFICATE` (`SUPPORTING_EVIDENCE`, `PROPOSED_AMENDMENT`, and `COMMERCIAL_SCHEDULE` are rejected with `SQLSTATE 55000`).
- **Context Linkage:** Document must belong to `p_organization_id`, cannot conflict with `contract_id` / `contract_version_id` / `contract_amendment_id`, and must positively link to at least one of those IDs (`orphan_doc` with NULLs is rejected).
- **Checksum Integrity:** Direct `INSERT` validates & normalizes `lower(sha256_digest)` onto `executed_document_sha256` (rejecting mismatched hashes or SHA-256 without `executed_document_id`); `scc_attach_contract_version_document` copies `lower(sha256_digest)` atomically alongside `executed_document_id` and `executed_at`; once populated, all three columns remain permanently immutable (`55000`) and direct SQL `UPDATE` is denied (`42501`).

---

## 5. Lifecycle Transition Matrix & Step 2 Invocation Contract

| From | To | Authorized Procedure (`scc.cv_op_context`) | `is_current` | `effective_to` Rule |
|---|---|---|---|---|
| `SCHEDULED` | `SCHEDULED` (doc link) | `scc_attach_contract_version_document` (`ATTACH_DOC`) | Remains `FALSE` | Unchanged |
| `EFFECTIVE` | `EFFECTIVE` (doc link) | `scc_attach_contract_version_document` (`ATTACH_DOC`) | Remains `TRUE` | Unchanged |
| `SCHEDULED` | `EFFECTIVE` | `scc_activate_scheduled_contract_version` (`ACTIVATE`) | `FALSE -> TRUE` | Preserved (`>= effective_from` or `NULL`), org `business_date >= effective_from` |
| `SCHEDULED` | `TERMINATED` | `scc_terminate_contract_version` (`TERMINATE`) | Remains `FALSE` | Closed to `effective_from` (`[T, T)`) |
| `EFFECTIVE` | `SUPERSEDED` | `scc_supersede_contract_version` (`SUPERSEDE`) | `TRUE -> FALSE` | Closed to `p_effective_to >= effective_from` |
| `EFFECTIVE` | `TERMINATED` | `scc_terminate_contract_version` (`TERMINATE`) | `TRUE -> FALSE` | Closed to `p_effective_to >= effective_from` |
| `SUPERSEDED` / `TERMINATED` | Any | *(Forbidden)* | *(Frozen)* | Permanently immutable (`55000`) |

### How Step 2 Backend Services Will Invoke the Boundary
Inside future Step 2 `app/modules/contracts/` services (which will remain FastAPI RBAC + SoD + `audit_logs` authorities):
1. Enforce FastAPI JWT authentication, RBAC permission checks, and Segregation of Duties before opening DB mutations.
2. Call `set_rls_org_context(db, current_user.organization_id)` so PostgreSQL transaction-local `app.current_org_id` matches the tenant.
3. Execute parameterized `SELECT public.scc_<operation>(:org_id, :contract_id, :version_id, ...)` within the same transaction, followed by `ContractAmendment` state updates and append-only `AuditLog` insertion (since actor authorization is enforced by FastAPI + `audit_logs`, never via untrusted SQL actor parameters).
4. Map `DBAPIError` `SQLSTATE 55000` (lifecycle invariant/precondition violation) to `HTTP 409 CONFLICT` and `SQLSTATE 42501` (privilege/tenant boundary violation) to `HTTP 403 FORBIDDEN`.

---

## 6. Migration & Test Verification Results

- **Migration:** [0008_contract_version_lifecycle_hardening.py](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0008_contract_version_lifecycle_hardening.py) (`revision = "0008_cv_lifecycle_hardening"`, `down_revision = "0007_contract_versioning"`). Additive functions, triggers, and privilege changes only (`50` tables / `48` RLS tenant tables unchanged). Migrations `0001`–`0007` untouched.
- **Focused `0008` + `0007` Suites:**
  - Command: `cd backend; .\.venv\Scripts\pytest.exe tests/test_contract_versioning_0008.py tests/test_contract_versioning_0007.py -v --tb=short`
  - Result: **13 passed, 0 failed** (`37.70s`). Covers privilege separation, `scc_app` direct `UPDATE`/`DELETE`/`TRUNCATE`/`SET ROLE`/`GRANT`/GUC-spoof denial, cross-tenant/cross-contract/missing-context blocks, document roles/SHA-256/orphan/replacement rejections, coupled `effective_to` closure, org timezone business-date gating, full 9-step Scheduled Cancellation + `CORRECTION` boundary resolution (`T-1`, `T`, `T+10`), historical `assurance_runs` preservation, and `0008 -> 0007 -> 0008` round-trip.
- **Full Backend Regression Suite:**
  - Command: `cd backend; .\.venv\Scripts\pytest.exe -v --tb=short`
  - Result: **81 passed, 0 failed, 0 skipped** (`231.80s` / `0:03:51`). All existing Milestone 1, Task 2B (`0002` roundtrip), Task 2C.2 (`0003` roundtrip), Task 2C.3 (`0004` roundtrip), Task 2D.2a (`0005` roundtrip), Task 2D.2b, Task 2D.3.3, Task 2D.3.4, Task 2D.4.2 (`0006` roundtrip), Task 2D.4.4, Task 2D.4.5C-R1 (`0007` roundtrip), and Task 2D.4.5C-R2 (`0008`) tests pass.

---

## 7. Confirmation of Development DB State & Changed Files

- **Development DB (`supplier_contract_control`):** Verified completely untouched at Alembic revision **`0006_supplier_foundation`** with **`49`** application tables (not migrated or altered).
- **Test DB (`supplier_contract_control_test`):** At head **`0008_cv_lifecycle_hardening`** (`50` tables), `scc_app` privileges restricted to `{'INSERT', 'SELECT'}` on `contract_versions`.
- **Exact Files Created/Modified in Task 2D.4.5C-R2:**
  - Created: `backend/alembic/versions/0008_contract_version_lifecycle_hardening.py`
  - Created: `backend/tests/test_contract_versioning_0008.py`
  - Created: `docs/architecture/task_2d_4_5c_r2_lifecycle_security_hardening_report.md`
  - Modified (test harness & migration-role alignment):
    - `backend/tests/conftest.py`
    - `backend/tests/test_contract_versioning_0007.py`
    - `backend/tests/test_canonical_schema_2b.py`
    - `backend/tests/test_financial_assurance_2c3.py`
    - `backend/tests/test_integration_runtime_2c2.py`
    - `backend/tests/test_services_schema_and_ingestion_2d2a.py`
    - `backend/tests/test_supplier_foundation_2d42.py`
- **Git state:** Uncommitted working tree only; zero `git commit` or `git push` commands executed.

---

## 8. Remaining Risks & Deferred Work

1. **Cluster Role Provisioning in Non-Superuser Environments:** When deploying `0008` onto the development or production database where `scc_app` is `NOSUPERUSER NOCREATEROLE` and currently owns existing `public` tables, a DBA/migration role (`postgres` or dedicated `scc_migrator`) must pre-create `scc_lifecycle_owner`, transfer table ownership away from `scc_app`, and run `alembic upgrade head` (as done for `supplier_contract_control_test`).
2. **Deferred to Step 2+ (`Task 2D.4.5C` Roadmap):** FastAPI amendment/versioning services & routers, `CONTRACT`/`CONTRACT_AMENDMENT` ingestion handlers, automatic `CORRECTION` minting policies, and runtime point-in-time contract version binding inside the Goods and Services assurance engines remain intentionally deferred per scope boundaries.
