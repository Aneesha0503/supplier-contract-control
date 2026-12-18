# Task 2D.4.5C — Step 2: Contract Versioning Backend Services Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** Contract Versioning FastAPI Services, Amendment State Machine, Lifecycle Integration, RBAC/SoD, Audit Logging & Automated Tests
- **Date:** 2026-12-17

---

## 1. Repository Audit Findings

- **ORM & Constraints (`backend/app/models/entities.py`):**
  - `Contract` (`contracts`) carries nullable `current_version_id`, nullable `expiration_date`, `contract_owner`, `legal_reviewer` (relaxed in `0007`), and deferrable composite FK `fk_contracts_org_current_ver` ensuring `current_version_id` can only point to a version of the same tenant and contract.
  - `ContractAmendment` (`contract_amendments`, 38 columns) tracks amendment proposals (`AMENDMENT | RENEWAL | TERMINATION | CORRECTION`), 10 states (`DRAFT`, `RECEIVED`, `UNDER_REVIEW`, `APPROVED`, `EXECUTED`, `SCHEDULED`, `EFFECTIVE`, `SUPERSEDED`, `REJECTED`, `WITHDRAWN`), `origin_type`, signed `commercial_delta`, ISO-4217 `currency`, `submitted_by_id`, `reviewed_by_id`, `approved_by_id`, `executed_by_id`, and DB SoD constraint `ck_amd_sod_exec_submitter`.
  - `ContractVersion` (`contract_versions`) stores immutable sequence/term/SLA/obligation snapshots (`version_status`: `SCHEDULED | EFFECTIVE | SUPERSEDED | TERMINATED`; `snapshot_provenance`: `SOURCE_VERIFIED | BASELINE_CAPTURED | INFERRED_UNVERIFIED`).
- **PostgreSQL Lifecycle Boundary (`0008_cv_lifecycle_hardening`):**
  - `scc_app` holds strictly `SELECT, INSERT` on `contract_versions`. Direct `UPDATE` or `DELETE` raises `SQLSTATE 42501`.
  - Only 4 public `SECURITY DEFINER` lifecycle procedures owned by non-login `scc_lifecycle_owner` (`SET search_path = pg_catalog, public`) are executable by `scc_app`:
    - `public.scc_attach_contract_version_document(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_document_id uuid, p_executed_at timestamptz DEFAULT NULL) RETURNS uuid`
    - `public.scc_supersede_contract_version(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_effective_to date) RETURNS uuid`
    - `public.scc_activate_scheduled_contract_version(p_organization_id uuid, p_contract_id uuid, p_version_id uuid) RETURNS uuid`
    - `public.scc_terminate_contract_version(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_effective_to date DEFAULT NULL) RETURNS uuid`
- **Legacy `/contracts` Compatibility (`backend/app/api/v1/contracts.py`):**
  - `contracts.py` previously assumed non-null `expiration_date` on `.isoformat()` and `daysUntilExpiration`; updated safely to support `None` for evergreen contracts while preserving all existing response fields and endpoints (`/api/v1/contracts`, `/api/v1/contracts/{contract_id}`, `/api/v1/contracts/{contract_id}/obligations/{obligation_id}/verify`).

---

## 2. Implemented Architecture & Module Structure

- **`backend/app/modules/contracts/`**
  - [`__init__.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/__init__.py) — Package marker.
  - [`schemas.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/schemas.py) — Strict Pydantic `ApiModel` DTOs (`CreateAmendmentRequest`, `TransitionAmendmentRequest`, `ExecuteAmendmentRequest`, `AttachExecutedDocumentRequest`, `SupersedeVersionRequest`, `TerminateVersionRequest`, `CreateCorrectionVersionRequest`), `parse_decimal_4()` (rejecting `float` & booleans), ISO-4217 validator (`ISO_4217_CURRENCY_SET`), timezone-aware timestamp validator, and Decimal-string serializers (`serialize_contract_version`, `serialize_contract_amendment`).
  - [`amendment_fsm.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/amendment_fsm.py) — 10-state `ContractAmendmentState` enum, transition matrix `VALID_AMENDMENT_TRANSITIONS`, AI-extraction review gate (`AI_EXTRACTED` cannot jump past review into `EXECUTED`), RBAC permission checks, and SoD check (`submitted_by_id != actor.id`).
  - [`versioning_service.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/versioning_service.py) — Service layer managing version reads, half-open point-in-time resolution, amendment workflow, idempotency, atomic `execute_contract_amendment`, correction version minting, PostgreSQL lifecycle invocation, sanitized error translation, and append-only audit logging.
- **Router & Security Wiring:**
  - [`backend/app/api/v1/contract_versioning.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/contract_versioning.py) — Thin FastAPI router under `/api/v1/contracts/{contract_id}`.
  - [`backend/app/main.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/main.py) — Registered `contract_versioning.router`.
  - [`backend/app/core/security.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/security.py) — Added `contract:amend`, `contract:review_amendment`, and `contract:verify_version` permissions cleanly across existing roles.
  - [`backend/app/api/v1/contracts.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/contracts.py) — Null-safe `expiration_date` handling & `sequence_number` ordering preservation.

---

## 3. Endpoints & DTO Contracts

All endpoints require Bearer JWT (`get_current_user` / `require_permission`), derive tenant & actor strictly from JWT (`current_user.organization_id`, `current_user.id`), and use `ApiResponse` (`{data, meta}`) / `ApiException` envelopes:

| Method & Path | Permission | Purpose |
|---|---|---|
| `GET /api/v1/contracts/{contract_id}/versions/current` | Authenticated org user | Returns active `EFFECTIVE` (`is_current=True`) `ContractVersion` from `contracts.current_version_id`; `404 CURRENT_VERSION_NOT_ACTIVE` when absent (never infers from mutable contract header). |
| `GET /api/v1/contracts/{contract_id}/versions/resolve?referenceDate=YYYY-MM-DD` | Authenticated org user | Half-open `[effective_from, effective_to)` resolution over `EFFECTIVE` / `SUPERSEDED` versions (`RESOLVED`, `UNRESOLVED_GAP`, `AMBIGUOUS_OVERLAP`). |
| `GET /api/v1/contracts/{contract_id}/versions` | Authenticated org user | Chronological version history (`sequence_number ASC`) with Decimal-string commercial fields and snapshots. |
| `GET /api/v1/contracts/{contract_id}/versions/{version_id}` | Authenticated org user | Single immutable version snapshot (`404` across tenants or wrong contract). |
| `POST /api/v1/contracts/{contract_id}/versions/{version_id}/attach-document` | `contract:verify_version` | Invokes `scc_attach_contract_version_document` to link executed doc, lowercase SHA-256, and `executedAt`. |
| `POST /api/v1/contracts/{contract_id}/versions/{version_id}/supersede` | `contract:verify_version` | Invokes `scc_supersede_contract_version` to transition `EFFECTIVE -> SUPERSEDED`, set `is_current=False`, and close `effectiveTo`. |
| `POST /api/v1/contracts/{contract_id}/versions/{version_id}/activate` | `contract:verify_version` | Invokes `scc_activate_scheduled_contract_version` to promote eligible `SCHEDULED -> EFFECTIVE` (`business_date >= effective_from`). |
| `POST /api/v1/contracts/{contract_id}/versions/{version_id}/terminate` | `contract:verify_version` | Invokes `scc_terminate_contract_version` to terminate `SCHEDULED` (`[T, T)`) or close/terminate `EFFECTIVE` versions. |
| `POST /api/v1/contracts/{contract_id}/versions/correction` | `contract:verify_version` | Inserts immutable `CORRECTION` version (`seq = max + 1`) and activates via `scc_activate_scheduled_contract_version` if eligible (`201 Created`). |
| `GET /api/v1/contracts/{contract_id}/amendments` | Authenticated org user | Lists contract amendments (`created_at DESC`). |
| `POST /api/v1/contracts/{contract_id}/amendments` | `contract:amend` | Creates amendment (`DRAFT` / `RECEIVED` / `UNDER_REVIEW`) with `Idempotency-Key` support and strict `Decimal` / ISO-4217 checks (`201 Created`). |
| `GET /api/v1/contracts/{contract_id}/amendments/{amendment_id}` | Authenticated org user | Returns amendment details & workflow state. |
| `POST /api/v1/contracts/{contract_id}/amendments/{amendment_id}/transition` | FSM-gated (`contract:amend` / `contract:review_amendment` / `contract:verify_version`) | Transitions `DRAFT \| RECEIVED \| UNDER_REVIEW \| APPROVED \| SCHEDULED` through valid target states; withdrawing a `SCHEDULED` amendment terminates its scheduled `ContractVersion` atomically. |
| `POST /api/v1/contracts/{contract_id}/amendments/{amendment_id}/execute` | `contract:verify_version` + SoD | Executes an `APPROVED` amendment into an immutable `ContractVersion` (`SCHEDULED` if future-dated, or supersedes predecessor & activates to `EFFECTIVE` when `effectiveFrom <= org_business_date`). |

---

## 4. PostgreSQL Lifecycle Integration & Error Mapping

- **Zero Direct `contract_versions` Updates:** `versioning_service.py` executes parameterized `SELECT public.scc_<fn>(...)` statements (`_invoke_attach_document`, `_invoke_supersede_version`, `_invoke_activate_version`, `_invoke_terminate_version`).
- **Sanitized Error Mapping (`_map_lifecycle_db_error` + `_record_failure_and_raise`):**
  - `SQLSTATE 42501` -> `HTTP 403 LIFECYCLE_AUTHORIZATION_DENIED`
  - `SQLSTATE 55000` -> `HTTP 409` (`PREMATURE_ACTIVATION_REJECTED`, `INVALID_EXECUTED_DOCUMENT`, `EXECUTED_DOCUMENT_IMMUTABLE`, `INVALID_EFFECTIVE_INTERVAL`, `VERSION_PREDECESSOR_OR_OVERLAP_CONFLICT`, `INVALID_LIFECYCLE_TRANSITION`)
  - `IntegrityError` (`23505` / `23503` / `23514`) -> `HTTP 409`
  - Never returns raw SQL queries, PostgreSQL context lines, or driver internals to API clients.
  - On DB failure, rolls back the failed domain transaction cleanly (preventing orphaned versions or partial state), re-binds `set_rls_org_context(db, organization_id)`, persists a failure entry in `audit_logs` (using pre-captured plain string `entity_ref` to avoid `PendingRollbackError`), and raises `ApiException`.

---

## 5. RBAC, SoD, Tenant Isolation & Audit Logging

- **RBAC:**
  - `VP_PROCUREMENT`, `PLATFORM_ADMIN`: `contract:amend`, `contract:review_amendment`, `contract:verify_version`.
  - `PROCUREMENT_LEAD`: `contract:amend` only (cannot review/approve or execute/terminate contract versions).
  - `COMPLIANCE_AUDITOR`: `contract:review_amendment` only (cannot create or execute/terminate contract versions).
  - `FINANCE_CONTROLLER`: `contract:review_amendment`, `contract:verify_version`.
  - `ORG_ADMIN`: `contract:amend`, `contract:verify_version` (SoD still blocks self-execution).
- **Segregation of Duties:** `validate_amendment_transition` blocks `submitted_by_id == actor.id` on `APPROVED` and `EXECUTED` (`HTTP 403 SOD_VIOLATION`) and logs `AMENDMENT_SOD_VIOLATION_BLOCKED` / `AMENDMENT_SOD_EXECUTION_BLOCKED` into `audit_logs`.
- **Tenant Isolation:** `get_current_user` + `_require_contract` + lifecycle helpers bind `set_rls_org_context(db, organization_id)` via transaction-local PostgreSQL settings; Org B access to Org A contracts returns `404`; non-Platform-Admin tenant-switching attempts return `403 CROSS_TENANT_FORBIDDEN`.
- **Audit Logging:** Records creation, submission, approval, rejection, withdrawal, execution, document attachment, supersession, activation, termination, correction creation, SoD violations, and DB lifecycle failures inside append-only `audit_logs` (`trg_audit_logs_immutable` blocks `UPDATE`/`DELETE`). No tokens, passwords, or document binaries are logged.

---

## 6. Verification & Regression Results

- **Focused Step 2 Suite:**
  - Command: `cd backend; .\.venv\Scripts\pytest.exe tests/test_contract_versioning_step2.py -v --tb=short`
  - Result: **5 passed, 0 failed** (`20.05s`) covering all 24 Phase 9 requirements (`test_01` through `test_05`).
- **Complete Backend Regression Suite:**
  - Command: `cd backend; .\.venv\Scripts\pytest.exe -v --tb=short`
  - Result: **86 passed, 0 failed, 0 skipped** (`250.85s` / `0:04:10`). All existing suites (`test_canonical_schema_2b.py`, `test_contract_versioning_0007.py`, `test_contract_versioning_0008.py`, `test_contract_versioning_step2.py`, `test_financial_assurance_2c3.py`, `test_integration_runtime_2c2.py`, `test_milestone_1.py`, `test_rls_session_hardening_2d34.py`, `test_services_assurance_api_2d2b.py`, `test_services_assurance_e2e_2d33.py`, `test_services_assurance_engine_2d2b.py`, `test_services_schema_and_ingestion_2d2a.py`, `test_supplier_foundation_2d42.py`, `test_supplier_ingestion_2d44.py`) pass cleanly.

---

## 7. Database Status, Changed Files & Git Confirmation

- **Database Migration Status:**
  - Development DB (`supplier_contract_control`): untouched at **`0006_supplier_foundation`**, **`49`** application tables.
  - Test DB (`supplier_contract_control_test`): at **`0008_cv_lifecycle_hardening`**, **`50`** application tables.
  - Migrations `0001`–`0008` unchanged; zero schema modifications required.
- **Exact Created / Modified Files in Step 2:**
  - Created:
    - [backend/app/modules/contracts/__init__.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/__init__.py)
    - [backend/app/modules/contracts/schemas.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/schemas.py)
    - [backend/app/modules/contracts/amendment_fsm.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/amendment_fsm.py)
    - [backend/app/modules/contracts/versioning_service.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/contracts/versioning_service.py)
    - [backend/app/api/v1/contract_versioning.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/contract_versioning.py)
    - [backend/tests/test_contract_versioning_step2.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_contract_versioning_step2.py)
    - [docs/architecture/task_2d_4_5c_step_2_contract_versioning_backend_report.md](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_2d_4_5c_step_2_contract_versioning_backend_report.md)
  - Modified:
    - [backend/app/core/security.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/security.py)
    - [backend/app/api/v1/contracts.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/contracts.py)
    - [backend/app/main.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/main.py)
- **Git Status:** All changes remain uncommitted in local working tree; zero `git commit` or `git push` commands executed.

---

## 8. Known Gaps & Deferred Work

1. **Contract Ingestion Handlers (Future Milestone):** `CONTRACT` and `CONTRACT_AMENDMENT` event ingestion / normalization from simulated CLM/ERP adapters (including automatic `RECEIVED -> EXECUTED` path for verified authoritative CLM payloads) remain intentionally deferred.
2. **Assurance Engine Point-in-Time Integration (Step 3):** Binding `AssuranceRun.contract_version_id` and historical Goods/Services evaluation term loading to `resolve_effective_version_for_date` inside `assurance/` engines remain deferred to Step 3.
3. **Production/Development DB Upgrade Prerequisite:** Upgrading `supplier_contract_control` from `0006` through `0008` in future deployment requires provisioning `scc_lifecycle_owner` and running migrations via a privileged migration role rather than `scc_app`.
