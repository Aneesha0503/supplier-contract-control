# Phase 1, Task 9 — Structured Source Data Normalization Engine Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Completed and verified across all 4 source providers, all 23 canonical entity families, and all 11 synthetic manufacturing scenarios. **Zero live ingestion and zero database migrations applied.**

---

## 1. Existing Canonical Model Audit

Inspected `backend/app/models/canonical.py`, `backend/app/models/entities.py`, `backend/app/modules/integrations/normalizer.py`, migrations `0001`–`0009`, and all 4 synthetic datasets under `data/manufacturing_demo/`.

- **Reused directly without duplication:**
  - `ISO_4217_CURRENCY_SET` from `backend/app/models/canonical.py` (strict ISO-4217 currency membership).
  - `UOM_SYNONYM_MAP` from `backend/app/modules/integrations/normalizer.py` (UN/ECE Rec 20 synonym mapping without invented conversion factors).
  - Existing canonical tables (`suppliers`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `payment_references`, `contracts`, `contract_amendments`, `contract_versions`, `documents`, `obligations`, `quality_inspections`, `non_conformance_reports`, `supplier_email_messages`, `email_attachments`).
- **Existing persistence normalizer (`backend/app/modules/integrations/normalizer.py`):** Preserved intact for Milestone 2C.2 database ingestion. The new `backend/app/modules/normalization/` package provides the pure, deterministic, source-provider-aware schema translation layer upstream of persistence and correlation.

---

## 2. Source-to-Canonical Mapping Matrix (23 Entity Families)

| Source Provider | Entity Family | Existing Canonical Table | Schema Gap / Proposed Extension |
|---|---|---|---|
| **ApexERP** | `SUPPLIER` | `suppliers` | None |
| **ApexERP** | `PURCHASE_ORDER` | `purchase_orders` | None |
| **ApexERP** | `PURCHASE_ORDER_LINE` | `purchase_order_lines` | None |
| **ApexERP** | `GOODS_RECEIPT` | `goods_receipts` + `goods_receipt_lines` | None |
| **ApexERP** | `INVOICE` | `supplier_invoices` (`INVOICE`) | None |
| **ApexERP** | `INVOICE_LINE` | `supplier_invoice_lines` | None |
| **ApexERP** | `CREDIT_NOTE` | `supplier_invoices` (`CREDIT_NOTE`) | None |
| **ApexERP** | `DEBIT_NOTE` | `supplier_invoices` (`DEBIT_NOTE`) | None |
| **ApexERP** | `PAYMENT` | `payment_references` | None |
| **ApexDMS** | `SUPPLIER_CONTRACT` | `contracts` | None |
| **ApexDMS** | `CONTRACT_AMENDMENT` | `contract_amendments` | None |
| **ApexDMS** | `CONTRACT_VERSION` | `contract_versions` | None |
| **ApexDMS** | `SUPPORTING_DOCUMENT` | `documents` | None |
| **ApexDMS** | `CONTRACTUAL_OBLIGATION` | `obligations` (non-authoritative draft) | None |
| **ApexQMS** | `QUALITY_INSPECTION` | `quality_inspections` | None |
| **ApexQMS** | `INSPECTION_LINE` | `quality_inspections` (header only) | Proposed: `quality_inspection_lines` |
| **ApexQMS** | `DEFECT` | `non_conformance_reports` (summary only) | Proposed: `quality_defects` |
| **ApexQMS** | `NCR` | `non_conformance_reports` | None |
| **ApexQMS** | `CAPA` | `non_conformance_reports` (ref only) | Proposed: `capa_records` |
| **ApexQMS** | `QUALITY_CERTIFICATE` | `documents` (file metadata only) | Proposed: `quality_certificates` |
| **ApexMail** | `EMAIL_THREAD` | `supplier_email_messages` (`thread_key` only) | Proposed: `supplier_email_threads` |
| **ApexMail** | `EMAIL_MESSAGE` | `supplier_email_messages` | None |
| **ApexMail** | `EMAIL_ATTACHMENT_METADATA` | `email_attachments` | None |

---

## 3. Normalization Architecture

Implemented under `backend/app/modules/normalization/`:
- [errors.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/errors.py) — `NormalizationErrorCode`, `IssueSeverity`, `NormalizationIssue`, `NormalizationError`.
- [schemas.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/schemas.py) — `SourceProviderCode`, `CanonicalEntityType`, `NormalizationOutcome`, `ValueState`, `FieldProvenance`, `CrossSourceReference`, `NormalizationProvenance`, `NormalizedRecordResult`.
- [provenance.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/provenance.py) — SHA-256 original payload hashing, deterministic UUIDv5 canonical IDs, deterministic idempotency keys, version fingerprints, and `InMemoryIdempotencyLedger`.
- [validators.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/validators.py) — Python `Decimal` monetary/quantity validators, strict ISO-4217 currency checks (no default currency assumed), UN/ECE UOM mapping, ISO-8601 date validation, and UTC timestamp normalization with source timezone preservation.
- [base.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/base.py) — `ReferenceContext` (deterministic exact-ID resolution; ambiguous references never auto-merged) and `BaseEntityNormalizer` (9-step normalization pipeline, tenant/source boundary check, schema version gate, unsupported-field detection).
- [registry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/registry.py) — `NormalizationRegistry` & `build_default_normalization_registry()`.
- [erp.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/erp.py), [dms.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/dms.py), [qms.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/qms.py), [mail.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/normalization/mail.py) — all 23 entity normalizers.

---

## 4. Entity Coverage & Contractual Authority Boundary

- All 23 entity families normalize deterministically with complete field-level provenance (`FieldProvenance`) and verbatim `original_payload` preservation.
- Every `NormalizedRecordResult` explicitly carries `contractual_authority_evaluated = False`; `CONTRACTUAL_OBLIGATION` records normalize with `activation_state = "DRAFT_SOURCE_NORMALIZED"` so normalization never makes contractual authority decisions.

---

## 5. Financial Integrity Rules

- **Decimal-Only Arithmetic:** All monetary and quantity fields parse through `Decimal` quantized to 4 decimal places (`0.0001`) and serialize as exact strings.
- **No Assumed Currency:** Missing or non-ISO-4217 currencies are rejected (`INVALID_CURRENCY`); line-vs-header currency mismatches are rejected (`CURRENCY_MISMATCH`).
- **Credit & Debit Note Semantics:** `source_total_amount` preserves the exact source-reported value while `normalized_total_amount` and `accounting_direction` (`PAYABLE_INCREASE`, `PAYABLE_REDUCTION_SUPPLIER_CREDIT`, `PAYABLE_REDUCTION_BUYER_DEBIT_CLAIM`, `PAYABLE_ADJUSTMENT_DEBIT_NOTE`) preserve financial meaning without distortion.
- **UTC Timestamps:** All timestamps normalize to UTC (`Z`) while preserving `source_timezone` (e.g., `UTC+05:30` -> `09:00:00Z` with `source_timezone = "UTC+05:30"`). Missing dates are never silently inferred.

---

## 6. Provenance & Idempotency Design

- Every output embeds `tenant_id`, `source_system`, `source_record_id`, `source_record_version`, `source_updated_at_utc`, `source_timezone`, `original_payload_sha256`, `normalizer_version`, `normalized_at_utc`, `idempotency_key`, `record_version_fingerprint`, and `field_mappings`.
- Re-normalizing an unchanged source record returns `outcome = DUPLICATE` (`change_status = "UNCHANGED_DUPLICATE"`).
- Normalizing a changed version or payload returns `change_status = "VERSION_UPDATED"` with a distinct `idempotency_key` while preserving the same deterministic `canonical_id` and prior version history.

---

## 7. Validation & Quarantine Outcomes

Every call returns one of six explicit outcomes:
- `NORMALIZED`
- `NORMALIZED_WITH_WARNINGS` (e.g., unknown UOM synonym, naive timestamp, or unsupported extra fields)
- `REJECTED` (missing mandatory identifiers, invalid dates/monetary/quantity/currency, currency mismatch, malformed nested lines, or tenant/source mismatch)
- `UNRESOLVED_REFERENCE` (when strict reference resolution is requested and a reference is `UNRESOLVED` or `AMBIGUOUS`)
- `DUPLICATE` (unchanged source record already normalized)
- `UNSUPPORTED_SCHEMA` (unsupported `schema_version`)

---

## 8. Test Results & Frontend Readiness

### Backend Pytest (Task 9 + Task 8B + Task 8 + Task 7 + Task 6 + Task 3)
```powershell
cd backend; .\.venv\Scripts\pytest.exe tests/test_structured_normalization_p1t9.py tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short
```
- **Result:** **30 passed, 0 failed, 0 skipped** (`35.21s`)
  - [test_structured_normalization_p1t9.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_structured_normalization_p1t9.py): **5/5 passed** (all 4 providers, all 23 entity families, all 11 synthetic scenarios `SCN-01`..`SCN-11`, Decimal/currency/UTC timezone integrity, validation errors & unsupported fields, idempotency/duplicates/updated versions/tenant isolation, and broken/ambiguous cross-source references).
  - Task 8B (`6/6`), Task 8 (`5/5`), Task 7 (`5/5`), Task 6 (`5/5`), Task 3 (`4/4`): **25/25 passed**.

### Frontend Readiness & Build
- Added read-only `GET /api/v1/integrations/normalization/readiness` in [integrations.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/integrations.py) and [NormalizationReadinessPanel.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/components/NormalizationReadinessPanel.tsx) inside [IntegrationCatalogTab.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/components/IntegrationCatalogTab.tsx) (displays real backend registry metadata with zero fabricated sync/ingestion status).
- **Vitest:** **11 test files, 55 passed, 0 failed** (`2.34s`).
- **TypeScript + Vite Production Build (`tsc -b && vite build`):** **Passed with 0 errors** (`8.82s`).

---

## 9. Unsupported Fields & Proposed Schema Gaps

- Any unexpected/extra source fields are surfaced explicitly in `NormalizedRecordResult.unsupported_fields` and preserved intact in `original_payload` (never silently dropped).
- Five entities require future canonical table extensions (documented above, **no migration created without approval**):
  1. `quality_inspection_lines` (`INSPECTION_LINE`)
  2. `quality_defects` (`DEFECT`)
  3. `capa_records` (`CAPA`)
  4. `quality_certificates` (`QUALITY_CERTIFICATE`)
  5. `supplier_email_threads` (`EMAIL_THREAD`)

---

## 10. Boundary Confirmation

- **Zero live ingestion:** No calls to ApexERP, ApexDMS, ApexQMS, or ApexMail APIs; no scheduled sync; no automatic processing of the 129 source artifacts.
- **Zero database migrations:** Migrations `0001`–`0009` remain completely untouched; zero schema changes or dev DB modifications.
- **Zero LLM / OCR / Assurance execution:** No external LLM calls, no OCR/semantic extraction, no assurance cases or financial recovery workflows triggered.
- **Zero Git commit/push:** No commit or push performed.
