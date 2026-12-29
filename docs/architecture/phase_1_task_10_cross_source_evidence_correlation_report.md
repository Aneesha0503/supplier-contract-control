# Phase 1, Task 10 — Cross-Source Evidence Correlation Engine Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Completed and verified across all 4 source providers, all 26 relationship families, and all 11 synthetic manufacturing scenarios (`SCN-01`–`SCN-11`). **Zero live source ingestion and zero database migrations applied.**

---

## 1. Existing Architecture Audit

Inspected `backend/app/models/canonical.py` (`CorrelationLink`), `backend/app/modules/integrations/correlation.py` (6-point validator & orphan check), `backend/app/modules/normalization/`, migrations `0001`–`0009`, and `src/features/evidence-correlation/EvidenceCorrelationPage.tsx`.

- **Reused & Preserved Intact:**
  - Existing `correlation_links` table, 6-point validator (`backend/app/modules/integrations/correlation.py`), and `/api/v1/integrations/correlation-links*` endpoints remain untouched.
  - Task 9 `NormalizedRecordResult` and `CanonicalEntityType` serve directly as the typed input to the correlation engine.
  - Existing RBAC (`case:verify_evidence`), `CurrentUser`, `ApiException`, and `make_response` conventions are reused directly.
- **Identified Gaps in `correlation_links` (No Migration Applied):**
  - `verification_status` CHECK constraint currently permits only `('VERIFIED', 'UNVERIFIED', 'DISPUTED', 'SUPERSEDED')` rather than Task 10's 6 explicit states (`VERIFIED`, `AI_PROPOSED`, `PENDING_REVIEW`, `AMBIGUOUS`, `REJECTED`, `REVOKED`).
  - `_CORR_ENTITY_SQL` allowlist omits `SUPPLIER`, `CONTRACT_AMENDMENT`, `CONTRACT_VERSION`, `DEFECT`, `CAPA`, `QUALITY_CERTIFICATE`, `EMAIL_THREAD`, `EMAIL_ATTACHMENT_METADATA`.
  - Lacks `rule_id`, `rule_version`, `score_breakdown` (JSONB), `matching_evidence` (JSONB), `conflicting_evidence` (JSONB), `idempotency_key`, and an append-only `correlation_review_history` table.

---

## 2. Relationship Coverage Matrix (All 26 Families Implemented)

| Domain | Relationship Type | Rule ID | Default Tier | Initial State (Clean Match) |
|---|---|---|---|---|
| **A. Contract & Procurement** | `SUPPLIER_CONTRACT` | `RULE-CORR-01` | Tier 1 Exact Source ID | `VERIFIED` |
| **A. Contract & Procurement** | `CONTRACT_AMENDMENT` | `RULE-CORR-02` | Tier 1 Exact Source ID | `VERIFIED` (or `PENDING_REVIEW` if unsigned draft) |
| **A. Contract & Procurement** | `CONTRACT_VERSION` | `RULE-CORR-03` | Tier 1 Exact Source ID | `VERIFIED` (or `AMBIGUOUS` if conflicting active versions) |
| **A. Contract & Procurement** | `CONTRACT_PURCHASE_ORDER` | `RULE-CORR-04` | Tier 1 Exact Source ID | `VERIFIED` |
| **A. Contract & Procurement** | `OBLIGATION_PO_LINE` | `RULE-CORR-05` | Tier 4 Document/Contract Ref | `AI_PROPOSED` |
| **A. Contract & Procurement** | `PURCHASE_ORDER_GOODS_RECEIPT` | `RULE-CORR-06` | Tier 1 Exact Source ID | `VERIFIED` |
| **B. Procurement & Finance** | `PURCHASE_ORDER_INVOICE` | `RULE-CORR-07` | Tier 1 Exact Source ID | `VERIFIED` |
| **B. Procurement & Finance** | `PO_LINE_INVOICE_LINE` | `RULE-CORR-08` | Tier 1 Exact Source ID | `VERIFIED` |
| **B. Procurement & Finance** | `GOODS_RECEIPT_INVOICE` | `RULE-CORR-09` | Tier 1 Exact Source ID | `VERIFIED` |
| **B. Procurement & Finance** | `GRN_LINE_INVOICE_LINE` | `RULE-CORR-10` | Tier 3 Verified Business Ref | `VERIFIED` |
| **B. Procurement & Finance** | `INVOICE_CREDIT_NOTE` | `RULE-CORR-11` | Tier 1 Exact Source ID | `VERIFIED` |
| **B. Procurement & Finance** | `INVOICE_DEBIT_NOTE` | `RULE-CORR-12` | Tier 1 Exact Source ID | `VERIFIED` |
| **B. Procurement & Finance** | `INVOICE_PAYMENT` | `RULE-CORR-13` | Tier 1 Exact Source ID | `VERIFIED` |
| **C. Quality Assurance** | `GOODS_RECEIPT_QUALITY_INSPECTION` | `RULE-CORR-14` | Tier 1 Exact Source ID | `VERIFIED` |
| **C. Quality Assurance** | `QUALITY_INSPECTION_DEFECT` | `RULE-CORR-15` | Tier 1 Exact Source ID | `VERIFIED` |
| **C. Quality Assurance** | `DEFECT_NCR` | `RULE-CORR-16` | Tier 1 Exact Source ID | `VERIFIED` |
| **C. Quality Assurance** | `NCR_CAPA` | `RULE-CORR-17` | Tier 1 Exact Source ID | `VERIFIED` |
| **C. Quality Assurance** | `QUALITY_CERTIFICATE_SUPPLIER` | `RULE-CORR-18` | Tier 3 Verified Business Ref | `VERIFIED` |
| **C. Quality Assurance** | `QUALITY_CERTIFICATE_CONTRACT_OR_PO` | `RULE-CORR-19` | Tier 3 Verified Business Ref | `VERIFIED` |
| **D. Email & Supporting** | `SUPPLIER_EMAIL_THREAD` | `RULE-CORR-20` | Tier 3 Verified Business Ref | `VERIFIED` |
| **D. Email & Supporting** | `EMAIL_THREAD_MESSAGE` | `RULE-CORR-21` | Tier 1 Exact Source ID | `VERIFIED` |
| **D. Email & Supporting** | `EMAIL_MESSAGE_CONTRACT` | `RULE-CORR-22` | Tier 4 Document/Contract Ref | `AI_PROPOSED` |
| **D. Email & Supporting** | `EMAIL_MESSAGE_PO` | `RULE-CORR-23` | Tier 4 Document/Contract Ref | `AI_PROPOSED` |
| **D. Email & Supporting** | `EMAIL_MESSAGE_INVOICE` | `RULE-CORR-24` | Tier 4 Document/Contract Ref | `AI_PROPOSED` |
| **D. Email & Supporting** | `EMAIL_ATTACHMENT_SUPPORTING_DOC` | `RULE-CORR-25` | Tier 1 (SHA-256) / Tier 5 (filename) | `VERIFIED` (SHA-256) / `AI_PROPOSED` (filename) |
| **D. Email & Supporting** | `EMAIL_ATTACHMENT_BUSINESS_RECORD` | `RULE-CORR-26` | Tier 5 Contextual Metadata | `AI_PROPOSED` |

---

## 3. Correlation Architecture, Rules & Explainable Scoring

Implemented under `backend/app/modules/correlation/`:
- [errors.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/errors.py), [schemas.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/schemas.py), [provenance.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/provenance.py), [scoring.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/scoring.py), [validators.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/validators.py), [candidates.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/candidates.py), [rules.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/rules.py), [engine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/engine.py), [repository.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/repository.py).
- **Deterministic Configurable Scoring (`CorrelationScoringConfig`):**
  - Priority tier weights (`TIER_1 = 0.92`, `TIER_2 = 0.90`, `TIER_3 = 0.85`, `TIER_4 = 0.75`, `TIER_5 = 0.55`), corroborating evidence bonus (`+0.04/item`, max `+0.08`), conflict penalties (`-0.15` warning, `-0.35` error), ambiguity penalty (`-0.30`).
  - A high score is **never** sufficient to auto-verify; `validate_correlation_candidate()` enforces ambiguity, conflict, and tier gates independently.

---

## 4. Relationship State Transition Model

Implemented in `ALLOWED_CORRELATION_TRANSITIONS` ([repository.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/correlation/repository.py)):
- `AI_PROPOSED → VERIFIED | PENDING_REVIEW | REJECTED`
- `PENDING_REVIEW → VERIFIED | REJECTED`
- `AMBIGUOUS → VERIFIED | PENDING_REVIEW | REJECTED`
- `VERIFIED → REVOKED`
- `REJECTED` and `REVOKED` are terminal (`409 INVALID_STATE_TRANSITION`).
- **SoD & RBAC:** All state changes require `case:verify_evidence` (`ORG_ADMIN` blocked with `403`); an actor who proposed a correlation cannot self-approve it (`403 SOD_VIOLATION`).

---

## 5. Conflict & Ambiguity Handling

- **Duplicate PO / Multiple Matches:** Marked `AMBIGUOUS` with `AMBIGUOUS_MULTIPLE_TARGETS` (never guessed or auto-verified).
- **Unsigned Draft Amendments (`SCN-07`):** Flagged with `UNSIGNED_DRAFT_AMENDMENT` conflict and forced to `PENDING_REVIEW`.
- **Conflicting Active Contract Versions:** Flagged with `CONFLICTING_ACTIVE_VERSIONS` and marked `AMBIGUOUS`.
- **Supplier / Currency / SKU Contradictions:** Preserved as `ConflictingEvidenceItem` (`SUPPLIER_MISMATCH`, `CURRENCY_MISMATCH`, `SKU_MISMATCH`), blocking auto-verification.
- **Cross-Tenant Collisions:** `NormalizedRecordIndex.build()` strips foreign-tenant records and `validate_correlation_candidate()` enforces `source_tenant_id == target_tenant_id`.
- **Split Deliveries, Partial Receipts & Multiple Invoices per PO:** Supported cleanly via exact `po_number` and `grn_numbers[]` matching.

---

## 6. Provenance, Audit & Idempotency

- Deterministic UUIDv5 `correlation_id` scoped to `(tenant_id, relationship_type, source_entity, target_entity)`.
- Deterministic SHA-256 `idempotency_key` incorporating both source and target `record_version_fingerprint` plus `rule_id@rule_version`.
- Re-correlating unchanged inputs returns `UNCHANGED_DUPLICATE` without creating duplicates; changed source/target versions produce `VERSION_UPDATED` with a new appended `CorrelationHistoryEntry` and `CorrelationAuditEvent`.
- Original source records are never mutated; zero `storage_key` or credential exposure.

---

## 7. API Implementation

Mounted at `/api/v1/correlation` in [correlation.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/correlation.py) and registered in [main.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/main.py):
- `POST /api/v1/correlation/correlate` — correlate normalized records (`case:verify_evidence`)
- `GET /api/v1/correlation/relationships` — list relationships filterable by `state`, `entity_type`, `entity_id`
- `GET /api/v1/correlation/relationships/pending` — list `AI_PROPOSED`, `PENDING_REVIEW`, and `AMBIGUOUS` relationships
- `GET /api/v1/correlation/relationships/{correlation_id}` — full detail, score breakdown, matching/conflicting evidence
- `GET /api/v1/correlation/relationships/{correlation_id}/history` — immutable state transition history
- `POST /api/v1/correlation/relationships/{correlation_id}/approve` — approve & verify (`case:verify_evidence` + SoD)
- `POST /api/v1/correlation/relationships/{correlation_id}/reject` — reject (`case:verify_evidence`)
- `POST /api/v1/correlation/relationships/{correlation_id}/revoke` — revoke verified link (`case:verify_evidence`)

---

## 8. Frontend Implementation

Extended existing [EvidenceCorrelationPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/evidence-correlation/EvidenceCorrelationPage.tsx) with a second tab hosting [CrossSourceCorrelationWorkspace.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/evidence-correlation/components/CrossSourceCorrelationWorkspace.tsx) backed by [correlationEngineApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/correlationEngineApi.ts):
- Displays state filter pills clearly distinguishing `VERIFIED`, `AI_PROPOSED`, `PENDING_REVIEW`, `AMBIGUOUS`, `REJECTED`, and `REVOKED`.
- Shows deterministic score explanations, matching & conflicting evidence, authorized Approve/Reject/Revoke actions, and immutable history — with zero fabricated correlation or synchronization results.

---

## 9. Verification & Test Results

### Backend Suite (Task 10 + Task 9 + Task 8B + Task 8 + Task 7 + Task 6 + Task 3)
```powershell
cd backend; .\.venv\Scripts\pytest.exe tests/test_evidence_correlation_p1t10.py tests/test_structured_normalization_p1t9.py tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short
```
- **Result:** **35 passed, 0 failed, 0 skipped** (`35.79s`)
  - [test_evidence_correlation_p1t10.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_evidence_correlation_p1t10.py): **5/5 passed** (all 26 relationship families across all 4 providers & 11 scenarios, unsigned draft handling, split deliveries & multiple invoices, idempotency & version updates, ambiguity & cross-tenant isolation, FSM/RBAC/SoD/history, FastAPI E2E).
  - Task 9 (`5/5`), Task 8B (`6/6`), Task 8 (`5/5`), Task 7 (`5/5`), Task 6 (`5/5`), Task 3 (`4/4`): **30/30 passed**.

### Frontend Suite
- **Vitest (`npm test -- --run`):** **11 test files, 55 passed, 0 failed** (`2.52s`).
- **TypeScript + Vite Production Build (`tsc -b && vite build`):** **Passed with 0 errors** (`9.18s`).

---

## 10. Proposed Future Migration `0010_cross_source_evidence_correlation` (Awaiting Approval)

To persist Task 10 correlations durably in PostgreSQL without altering `0001`–`0009`:
- Add `cross_source_correlations` (tenant-scoped, composite PK/FK, 6-state CHECK constraint, `rule_id`, `rule_version`, `score_breakdown` JSONB, `matching_evidence` JSONB, `conflicting_evidence` JSONB, `idempotency_key`, RLS `ENABLE` + `FORCE`) and append-only `cross_source_correlation_history` (immutable `BEFORE UPDATE OR DELETE` trigger).
- **Not created or applied in Task 10** — awaiting separate explicit approval.

---

## 11. Strict Boundary Confirmation

- **Zero live ingestion:** No API calls to ApexERP, ApexDMS, ApexQMS, or ApexMail; no scheduled sync; no automatic processing of all 129 artifacts.
- **Zero database migrations:** Migrations `0001`–`0009` and the development database remain completely untouched.
- **Zero LLM / OCR / Assurance execution:** No external LLM calls, no OCR/semantic extraction, no assurance evaluations, no supplier assurance cases, no payment/recovery workflows.
- **Zero Git commit/push:** No commit or push performed.
