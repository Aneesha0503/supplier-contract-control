# Phase 1, Task 8 — Extraction Persistence & Human Review Foundation Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Service-level review workflow, FastAPI review APIs, frontend review workspace, and exact Migration `0009_document_extraction_history` proposal completed. **Migration 0009 is NOT applied and awaits explicit approval.**

---

## 1. Existing Architecture Audit

A full inspection of the existing backend and frontend repositories identified the exact reusable foundations:

| Existing Component | Location | Reuse Decision |
|---|---|---|
| `Document` ORM model | `backend/app/models/entities.py` (`documents`) | Reused directly as the parent document identity (`uq_documents_org_id`, `version`, `sha256_digest`). Extraction tables reference `(organization_id, document_id)` via composite FK. |
| `Obligation` ORM model | `backend/app/models/entities.py` (`obligations`) | Preserved as the authoritative obligation table (`activation_state`, `verified_by_id`, `verified_at`, composite FKs to `contracts` and `contract_versions`). AI-proposed obligations stay isolated in `document_obligation_candidates` until human approval & independent promotion. |
| `EvidenceItem` ORM model | `backend/app/models/entities.py` (`evidence_items`) | Remains case-scoped (`assurance_cases`). Document-level field provenance lives in `document_extracted_facts.evidence_reference` (JSONB) without polluting case evidence before an assurance case exists. |
| `AuditLog` & `write_audit_log()` | `backend/app/models/entities.py`, `backend/app/core/audit.py` | Reused for append-only auditability; pre-migration review service records structured `ExtractionAuditEventDTO` entries matching `AuditLog` semantics (zero raw document text or credentials). |
| RBAC & `CurrentUser` | `backend/app/core/security.py` | Extended additively with 6 `doc_intel:*` permissions across existing roles (`VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `ORG_ADMIN`, `PLATFORM_ADMIN`) without altering any existing permission. |
| Alembic Lineage (`0001`–`0008`) | `backend/alembic/versions/` | Current head is `0008_cv_lifecycle_hardening` (`0008_contract_version_lifecycle_hardening.py`). Proposed Migration `0009_document_extraction_history` chains cleanly from `down_revision = "0008_cv_lifecycle_hardening"`. |
| Task 6 & Task 7 Doc Intel | `backend/app/modules/doc_intel/` | Directly reused `ParsedDocumentResult`, `ExtractionRunRecord`, `ValidationSummary`, `EvidenceReference`, `FieldExtractionStatus`, `FieldValidationStatus`, `ContractAuthorityStatus`, and `ExtractedObligation`. |
| Frontend Document Repository & Evidence Drawer | `src/features/documents/DocumentsPage.tsx`, `src/features/ai-assistant/components/SourceEvidenceDrawer.tsx` | Integrated `ExtractionReviewWorkspace` directly as a tab inside `DocumentsPage.tsx` following `SourceEvidenceDrawer` visual conventions and `apiClient.ts` JWT/idempotency patterns. |

---

## 2. Proposed Persistence Schema

Five tenant-scoped tables under Migration `0009_document_extraction_history`:

1. **`document_extraction_runs`** — Immutable extraction execution header (`id`, `organization_id`, `document_id`, `document_version`, `document_checksum`, `classification_category`, `classification_confidence`, `classification_method`, `extraction_status`, `parser_name`, `parser_version`, `ocr_engine`, `ocr_version`, `model_name`, `model_version`, `prompt_version`, `schema_version`, `extracted_at`, `validation_summary` JSONB, `processing_errors` JSONB, `prompt_injection_detected`, `review_status`).
2. **`document_extracted_facts`** — Field-level extracted facts (`id`, `organization_id`, `extraction_run_id`, `document_id`, `field_name`, `original_extracted_value`, `original_normalized_value` JSONB, `effective_value` JSONB, `active_correction_id`, `data_type`, `confidence`, `extraction_status`, `validation_status`, `evidence_reference` JSONB, `reviewer_status`, `last_reviewed_by_id`, `last_reviewed_at`, `last_submitted_correction_by_id`). Original AI fields (`original_extracted_value`, `original_normalized_value`, `evidence_reference`, `confidence`) are **database-immutable** via trigger.
3. **`document_obligation_candidates`** — Staging table for AI-proposed contract obligations (`id`, `organization_id`, `extraction_run_id`, `document_id`, `contract_id`, `contract_version_id`, `authority_status`, `category`, `clause_reference`, `summary`, `responsible_party`, `threshold_or_target`, `penalty_or_remedy`, `confidence`, `evidence_reference` JSONB, `review_status`, `reviewed_by_id`, `reviewed_at`, `promoted_obligation_id`, `escalation_reason`). Composite FK `(organization_id, promoted_obligation_id)` → `obligations(organization_id, id)` is nullable and only populated after independent human approval & promotion.
4. **`document_fact_corrections`** — Append-only human correction records (`id`, `organization_id`, `extraction_run_id`, `fact_id`, `document_id`, `field_name`, `original_value` JSONB, `corrected_value` JSONB, `reviewer_id`, `reason`, `submitted_at`, `approval_status`, `approved_by_id`, `approved_at`, `approval_note`, `audit_reference`). Database CHECK constraint enforces `approved_by_id IS NULL OR approved_by_id <> reviewer_id` (database-level SoD).
5. **`document_review_decisions`** — Append-only immutable review decision history (`id`, `organization_id`, `target_type`, `target_id`, `previous_status`, `new_status`, `actor_id`, `actor_role`, `reason`, `decided_at`, `audit_reference`). Protected by `BEFORE UPDATE OR DELETE` immutability trigger.

---

## 3. Proposed Migration `0009_document_extraction_history` (Awaiting Approval)

> **APPROVAL GATE:** This migration has **NOT** been placed in `backend/alembic/versions/` and has **NOT** been applied to any database. Existing migrations `0001`–`0008` and the local development database remain completely untouched.

### Revision Metadata
- **Revision ID:** `0009_document_extraction_history`
- **Down Revision:** `0008_cv_lifecycle_hardening`
- **Compatibility:** Strictly additive. Zero modifications to existing Milestone 1, Canonical, Integration, Financial Assurance, Services Assurance, Supplier Foundation, or Contract Versioning tables/triggers/functions.

### Proposed Alembic Upgrade / Downgrade Specification

```python
revision = "0009_document_extraction_history"
down_revision = "0008_cv_lifecycle_hardening"

# 1. Tables created (all with organization_id NOT NULL + composite UniqueConstraint(organization_id, id)):
#    - document_extraction_runs
#        * Composite FK (organization_id, document_id) -> documents(organization_id, id) ON DELETE RESTRICT
#        * CHECK extraction_status IN ('SUCCEEDED', 'PARTIAL', 'FAILED')
#        * CHECK review_status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'ESCALATED')
#        * CHECK document_checksum ~ '^[0-9a-f]{64}$'
#        * Indexes: (organization_id, review_status, extracted_at DESC), (organization_id, document_id, extracted_at DESC)
#
#    - document_extracted_facts
#        * Composite FK (organization_id, extraction_run_id) -> document_extraction_runs(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, document_id) -> documents(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, last_reviewed_by_id) -> users(organization_id, id) ON DELETE RESTRICT
#        * CHECK confidence >= 0.0 AND confidence <= 1.0
#        * CHECK reviewer_status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'NEEDS_CORRECTION', 'ESCALATED')
#        * Indexes: (organization_id, extraction_run_id), (organization_id, reviewer_status)
#
#    - document_obligation_candidates
#        * Composite FK (organization_id, extraction_run_id) -> document_extraction_runs(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, document_id) -> documents(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, contract_id) -> contracts(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, contract_version_id) -> contract_versions(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, promoted_obligation_id) -> obligations(organization_id, id) ON DELETE RESTRICT
#        * CHECK review_status IN ('PENDING_REVIEW', 'APPROVED_CANDIDATE', 'PROMOTED_TO_OBLIGATION', 'REJECTED', 'ESCALATED')
#        * CHECK (promoted_obligation_id IS NULL OR review_status = 'PROMOTED_TO_OBLIGATION')
#
#    - document_fact_corrections
#        * Composite FK (organization_id, extraction_run_id) -> document_extraction_runs(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, fact_id) -> document_extracted_facts(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, reviewer_id) -> users(organization_id, id) ON DELETE RESTRICT
#        * Composite FK (organization_id, approved_by_id) -> users(organization_id, id) ON DELETE RESTRICT
#        * CHECK approval_status IN ('PENDING_APPROVAL', 'APPROVED', 'REJECTED')
#        * CHECK (approved_by_id IS NULL OR approved_by_id <> reviewer_id)  -- DB-enforced SoD
#
#    - document_review_decisions
#        * Composite FK (organization_id, actor_id) -> users(organization_id, id) ON DELETE RESTRICT
#        * CHECK target_type IN ('EXTRACTION_RUN', 'EXTRACTED_FACT', 'OBLIGATION_CANDIDATE', 'CORRECTION')
#        * Indexes: (organization_id, target_type, target_id, decided_at)
#
# 2. PostgreSQL Immutability Triggers:
#    - trg_doc_extracted_facts_immutable_orig (BEFORE UPDATE OR DELETE):
#        * Blocks DELETE unconditionally.
#        * Blocks UPDATE of original_extracted_value, original_normalized_value, evidence_reference,
#          confidence, extraction_status, document_id, extraction_run_id, field_name.
#    - trg_doc_fact_corrections_immutable (BEFORE UPDATE OR DELETE):
#        * Blocks DELETE unconditionally.
#        * Permits UPDATE ONLY on (approval_status, approved_by_id, approved_at, approval_note)
#          when OLD.approval_status = 'PENDING_APPROVAL'. Blocks all mutation once finalized.
#    - trg_doc_review_decisions_append_only (BEFORE UPDATE OR DELETE):
#        * Blocks all UPDATE and DELETE unconditionally (mirrors audit_logs).
#
# 3. PostgreSQL Row-Level Security (RLS):
#    - ENABLE + FORCE ROW LEVEL SECURITY on all 5 tables.
#    - Policy `tenant_isolation_policy` on each table:
#        USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
#        WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
#      (compatible with Task 2D.3.4 transaction-local `set_config(..., true)` hardening).
#
# 4. Rollback Strategy (downgrade()):
#    - Drop triggers & trigger functions, disable RLS policies, drop tables in reverse FK dependency order:
#      document_review_decisions -> document_fact_corrections -> document_obligation_candidates
#      -> document_extracted_facts -> document_extraction_runs.
```

---

## 4. RLS & Security Design

- **Tenant Isolation:** Every service lookup and repository query filters by `tenant_id == str(actor.organization_id)`. Cross-tenant requests return HTTP `404` without confirming record existence. Evidence references are validated on ingestion against `(tenant_id, document_id, sha256)` — cross-tenant evidence raises `403 CROSS_TENANT_EVIDENCE_REJECTED`.
- **RBAC Enforcement (`backend/app/core/security.py`):**
  - `doc_intel:view_extractions`: All 6 roles (including `ORG_ADMIN`).
  - `doc_intel:review_facts`: `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `PLATFORM_ADMIN` (`ORG_ADMIN` blocked with `403`).
  - `doc_intel:submit_correction`: `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `PLATFORM_ADMIN`.
  - `doc_intel:approve_correction`: `VP_PROCUREMENT`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `PLATFORM_ADMIN`.
  - `doc_intel:approve_obligation`: `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `PLATFORM_ADMIN`.
  - `doc_intel:escalate_review`: `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `PLATFORM_ADMIN`.
- **Separation of Duties (SoD):**
  - A reviewer cannot approve or reject their own submitted correction (`403 SOD_VIOLATION`).
  - A reviewer who submitted a correction on a fact cannot self-approve that fact (`403 SOD_VIOLATION`).
  - Promoting an approved obligation candidate into an authoritative obligation requires an independent second authorized reviewer (`403 SOD_VIOLATION`).
- **Zero Secret / Storage-Key / Content Leakage:** `PersistedExtractionRunDTO` explicitly omits `storage_key` and credentials. Audit events record metadata/field names and state transitions only — never raw document text or secrets.

---

## 5. Human-Review Backend API Design (Implemented)

Mounted at `/api/v1/doc-intel/review` in `backend/app/api/v1/extraction_review.py` and registered in `backend/app/main.py`:

| Method | Endpoint | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/doc-intel/review/pending` | `doc_intel:view_extractions` | List tenant documents pending human review |
| `GET` | `/api/v1/doc-intel/review/runs` | `doc_intel:view_extractions` | List extraction runs (filterable by `document_id`, `review_status`) |
| `GET` | `/api/v1/doc-intel/review/runs/{run_id}` | `doc_intel:view_extractions` | Full run detail: run metadata, facts, obligation candidates, corrections, history |
| `GET` | `/api/v1/doc-intel/review/runs/{run_id}/facts` | `doc_intel:view_extractions` | List extracted facts for an extraction run |
| `GET` | `/api/v1/doc-intel/review/facts/{fact_id}/evidence` | `doc_intel:view_extractions` | Retrieve verified `EvidenceReference` (no storage key) |
| `POST` | `/api/v1/doc-intel/review/facts/{fact_id}/approve` | `doc_intel:review_facts` | Approve extracted fact (SoD + evidence required) |
| `POST` | `/api/v1/doc-intel/review/facts/{fact_id}/reject` | `doc_intel:review_facts` | Reject extracted fact |
| `POST` | `/api/v1/doc-intel/review/facts/{fact_id}/request-correction` | `doc_intel:review_facts` | Transition fact to `NEEDS_CORRECTION` |
| `POST` | `/api/v1/doc-intel/review/facts/{fact_id}/corrections` | `doc_intel:submit_correction` | Submit non-destructive correction (original AI value untouched) |
| `GET` | `/api/v1/doc-intel/review/facts/{fact_id}/corrections` | `doc_intel:view_extractions` | View immutable correction history for a fact |
| `POST` | `/api/v1/doc-intel/review/corrections/{correction_id}/decision` | `doc_intel:approve_correction` | Independently approve/reject correction (SoD enforced) |
| `POST` | `/api/v1/doc-intel/review/obligations/{obligation_id}/decision` | `doc_intel:approve_obligation` / `escalate_review` | Approve candidate, reject, escalate, or independently promote obligation |
| `POST` | `/api/v1/doc-intel/review/runs/{run_id}/escalate` | `doc_intel:escalate_review` | Escalate ambiguous contractual interpretation |

---

## 6. Frontend Review Experience (Implemented)

- [src/types/extractionReview.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/extractionReview.ts): Strict TypeScript contracts mirroring `review_schemas.py` with zero storage keys or credentials.
- [src/services/extractionReviewApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/extractionReviewApi.ts): Typed API client over `apiRequest` (JWT Bearer + `Idempotency-Key`, zero mock fallbacks).
- [src/features/documents/components/ExtractionReviewWorkspace.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/documents/components/ExtractionReviewWorkspace.tsx): Integrated into [src/features/documents/DocumentsPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/documents/DocumentsPage.tsx) as the **Extraction Review (Human-in-the-Loop)** tab, providing:
  - Pending review queue with confidence & pending fact counts.
  - Document preview pane with inline `<mark>` highlighting of the selected fact's verbatim evidence excerpt.
  - Extracted field list displaying original AI value, normalized value, effective corrected value, confidence %, validation & reviewer badges, and source page/section/table/cell location.
  - Approve / Request Correction / Reject / Non-Destructive Correction submission controls & Run Escalation.
  - Contract Obligation Candidate review panel with authority-status indicator and Approve / Promote / Escalate / Reject actions.
  - Immutable correction & review decision history timeline.

---

## 7. Workflow State Machine (Implemented)

Implemented in [backend/app/modules/doc_intel/review_workflow.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/review_workflow.py):

- **Fact / Run Review FSM (`ALLOWED_REVIEW_TRANSITIONS`):**
  - `PENDING_REVIEW → APPROVED | REJECTED | NEEDS_CORRECTION | ESCALATED`
  - `NEEDS_CORRECTION → PENDING_REVIEW | ESCALATED`
  - `ESCALATED → APPROVED | REJECTED | NEEDS_CORRECTION`
  - `APPROVED` and `REJECTED` are terminal; invalid transitions return HTTP `409 INVALID_REVIEW_TRANSITION`.
- **Obligation Candidate Approval Gate (`ALLOWED_OBLIGATION_TRANSITIONS`):**
  - `PENDING_REVIEW → APPROVED_CANDIDATE | REJECTED | ESCALATED`
  - `ESCALATED → APPROVED_CANDIDATE | REJECTED`
  - `APPROVED_CANDIDATE → PROMOTED_TO_OBLIGATION | REJECTED`
  - Unreviewed, rejected, escalated, or `UNSIGNED_DRAFT` obligations are strictly blocked from becoming authoritative (`409 OBLIGATION_APPROVAL_GATE_BLOCKED` / `409 UNSIGNED_CONTRACT_OBLIGATION_BLOCKED`).

---

## 8. Audit & Correction History

- Original AI-extracted values (`original_extracted_value`, `original_normalized_value`) are never overwritten.
- Approved corrections update `effective_value` and `active_correction_id` while preserving the full `HumanCorrectionDTO` chain and `ReviewDecisionRecordDTO` log.
- Every state change, SoD block, correction submission, and obligation decision records an append-only `ExtractionAuditEventDTO` with actor identity, role, entity ID, outcome, and sanitized details.

---

## 9. Verification & Test Results

### Backend Suite (Task 8 + Task 7 + Task 6 + Task 3 Regressions)
```powershell
cd backend; .\.venv\Scripts\pytest.exe tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short
```
- **Result:** **19 passed, 0 failed, 0 skipped** (`13.42s`)
  - `tests/test_extraction_review_p1t8.py`: **5/5 passed** (serialization & zero storage-key leak, cross-tenant evidence rejection, multi-tenant isolation & unauthorized `ORG_ADMIN` RBAC, review FSM + immutable original values + corrections + SoD blocks, obligation approval & `UNSIGNED_DRAFT` gates + escalation, FastAPI `TestClient` E2E).
  - `tests/test_semantic_extraction_p1t7.py`: **5/5 passed** (Task 7 regression).
  - `tests/test_doc_intel_foundation_p1t6.py`: **5/5 passed** (Task 6 regression).
  - `tests/test_connection_management_p1t3.py`: **4/4 passed** (Task 3 regression).

### Frontend Suite
```powershell
npm test -- --run
npm run build
```
- **Vitest:** **11 test files, 55 passed, 0 failed** (`2.27s`).
- **TypeScript & Vite Production Build (`tsc -b && vite build`):** **Passed with 0 errors** (`8.63s`).

---

## 10. Implemented vs. Proposed & Outstanding Approval Requirements

| Capability | Status | Notes |
|---|---|---|
| Service-level Review FSM, SoD guards, Obligation Promotion Gate, Audit & Correction History | **Implemented** | `backend/app/modules/doc_intel/review_workflow.py` + `review_schemas.py` |
| 13 FastAPI Human-Review Endpoints (`/api/v1/doc-intel/review/*`) + RBAC | **Implemented** | `backend/app/api/v1/extraction_review.py` + `backend/app/core/security.py` |
| Frontend Human-Review Workspace & Typed API Client | **Implemented** | `ExtractionReviewWorkspace.tsx`, `extractionReviewApi.ts`, `extractionReview.ts` |
| PostgreSQL Migration `0009_document_extraction_history` & SQLAlchemy DB Repository | **Proposed — Awaiting Approval** | Exact schema, composite FKs, RLS policies, and immutability triggers designed above; **NOT applied**. |
| Source-System Ingestion (ApexERP/DMS/QMS/Mail) & Manufacturing Demo Processing | **Not Started (Out of Scope)** | Zero source-system calls, zero external LLM calls, zero DB upgrades, zero Git commit/push. |

**Required Next Approval:** Explicit sign-off to create and apply Alembic Migration `0009_document_extraction_history` and swap `InMemoryExtractionReviewStore` with the PostgreSQL SQLAlchemy `ExtractionReviewRepository`.
