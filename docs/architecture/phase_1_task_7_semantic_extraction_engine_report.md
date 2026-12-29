# SCC — Phase 1, Task 7: Document Classification & AI-Powered Semantic Extraction Engine Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** 14-Category Document Classifier (+ `UNKNOWN`/`MIXED_CONTENT`), Provider-Independent LLM Abstraction with Strict Privacy Activation Gate, Typed Pydantic v2 Extraction & Contract Obligation Schemas, 5-Dimension Validation & Human-Review Routing, Non-Destructive Provenance & Isolated Fixture Verification
- **Date:** 2026-12-18
- **Status:** Completed & Verified (External LLM Disabled Pending Privacy Approval; Zero Source Ingestion; Zero Migrations Applied; No Git Commit/Push)

---

## 1. Components Reused from Task 6

Zero parsing, storage, OCR, malware scanning, or lifecycle code was duplicated:
- Consumes Task 6 [`ParsedDocumentResult`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/schemas.py) (`provenance`, `pages`, `blocks`, `tables`, `email_headers`, `ocr_pages_count`, `native_pages_count`) directly.
- Reuses `ISO_4217_CURRENCY_SET` from `backend/app/models/canonical.py` and env settings in [`backend/app/core/config.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/config.py).

---

## 2. Classification Implementation ([`classification.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/classification.py))

- Supports all **14 required categories** (`SUPPLIER_CONTRACT`, `CONTRACT_AMENDMENT`, `PURCHASE_ORDER`, `INVOICE`, `CREDIT_NOTE`, `DEBIT_NOTE`, `GOODS_RECEIPT_NOTE`, `DELIVERY_NOTE`, `QUALITY_CERTIFICATE`, `INSPECTION_REPORT`, `NON_CONFORMANCE_REPORT`, `CAPA_REPORT`, `SUPPLIER_CORRESPONDENCE`, `GENERAL_SUPPORTING_DOCUMENT`) plus `UNKNOWN` and `MIXED_CONTENT`.
- **Rule-first + AI-assisted fallback:** Strong structural/MIME/identifier signals classify deterministically (resolving cross-references such as invoices/QMS reports citing `PO-YYYY-NNN` without false `MIXED_CONTENT` flags); ambiguous documents fall back to `LlmProvider` or stay `UNKNOWN` (`confidence < 0.65`) without forcing an incorrect category.
- **Non-destructive Reclassification:** `ClassificationHistory` appends every classification/reclassification (`RULE_BASED`, `AI_ASSISTED`, `HUMAN_RECLASSIFIED`) with `model_version`, `confidence`, and `requires_human_review`.

---

## 3. LLM Abstraction & Privacy Activation Gate ([`llm_provider.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/llm_provider.py))

- **Provider-Independent Interface (`LlmProvider`):** Structured JSON output, `temperature=0.0`, versioned prompts & schemas, zero tool-calling, untrusted-content framing (`<UNTRUSTED_DOCUMENT_CONTENT>`), and prompt-injection pattern detection.
- **Privacy Activation Gate (`evaluate_llm_privacy_gate`):** `OpenAiRegionalLlmProvider` (preferred future provider: OpenAI API with India regional processing where supported) raises `ExternalLlmBlockedError` whenever **any** of the following is unverified:
  1. `LLM_EXTERNAL_ENABLED=True`
  2. `LLM_ZDR_VERIFIED=True` (organizational Zero Data Retention eligibility)
  3. `LLM_ENDPOINT_RETENTION_VERIFIED=True` (endpoint retention controls)
  4. `LLM_INDIA_REGION_VERIFIED=True` (when `LLM_INDIA_REGION_REQUIRED=True`)
  5. `LLM_ADMIN_APPROVED=True` (explicit administrator approval)
  6. `OPENAI_API_KEY` configured
- **No Silent Fallback:** Never falls back from a blocked/unavailable provider to an unapproved external provider.
- **Deterministic Mock Provider (`DeterministicMockLlmProvider`):** Powers all automated tests with zero external network transmission.

---

## 4. Extraction & Contract Obligation Schemas ([`extraction_schemas.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/extraction_schemas.py))

- **Field Envelope (`ExtractedField[T]`):** `original_value`, `normalized_value`, `data_type`, `confidence`, `evidence` (`EvidenceReference`), `extraction_status` (`EXTRACTED`, `MISSING`, `AMBIGUOUS`, `INVALID`, `NEEDS_REVIEW`), and `validation_status` (`VALID`, `INVALID_FORMAT`, `ARITHMETIC_MISMATCH`, `MISSING_EVIDENCE`, `PENDING_REVIEW`, `HUMAN_VERIFIED`, `HUMAN_CORRECTED`).
- **All 7 Domain Schemas Implemented:** `SupplierContractExtraction`, `ContractAmendmentExtraction`, `InvoiceExtraction`, `PurchaseOrderExtraction`, `GoodsReceiptExtraction`, `QualityReportExtraction`, and `SupplierEmailExtraction` (explicitly tagging supplier statements as `SUPPLIER_CLAIM_UNVERIFIED` separate from verified evidence).
- **Contract Obligations (`ExtractedObligation`):** Supports all 11 categories (`DELIVERY`, `QUANTITY`, `PRICING`, `PAYMENT`, `QUALITY`, `SERVICE_LEVEL`, `WARRANTY`, `REPORTING`, `PENALTY`, `TERMINATION`, `OTHER`) and preserves `ContractAuthorityStatus` (`EXECUTED_AGREEMENT`, `UNSIGNED_DRAFT`, `AMENDMENT`, `SUPERSEDED_VERSION`, `EXPIRED_AGREEMENT`, `CONFLICTING_UNCLEAR`). Never makes legal enforceability decisions.

---

## 5. Evidence Provenance, 5-Dimension Validation & Review Workflow ([`extraction_engine.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/doc_intel/extraction_engine.py))

- **Evidence-Required Invariant:** Any extracted field lacking `EvidenceReference` is downgraded to `MISSING_EVIDENCE` + `NEEDS_REVIEW`; cross-tenant evidence references are blocked (`INVALID`).
- **5-Dimension Validation (`ValidationSummary`):** Separates `mean_extraction_confidence`, `structural_valid`, `evidence_complete`, `cross_field_consistent` (e.g., `Decimal` invoice line-sum vs total, GRN `accepted + rejected <= received`, contract `effective_date <= expiration_date`), and `human_review_required`.
- **Mandatory Human Review Enforced For:** Executed contracts, contract amendments, unsigned/conflicting documents, low-OCR pages (`< 0.88`), contradictory amounts, missing critical fields, invalid ISO-4217 currencies, prompt-injection detections, and `UNKNOWN`/`MIXED_CONTENT` docs.
- **Non-Destructive Corrections:** `ExtractionRunRecord.apply_human_correction()` appends to `correction_history` without overwriting original extracted values.

---

## 6. Proposed Future Persistence Schema (Design Only — NOT Applied)

Per Section 9, **no database migration was applied** in Task 7. Existing `documents.raw_metadata` can hold lightweight PoC run summaries, while production-grade append-only history will require an approved future migration (`0009_document_extraction_history`) adding RLS-enforced tables:
- `document_extraction_runs` (`organization_id`, `document_id`, `classification_history`, `model_version`, `prompt_version`, `schema_version`, `validation_summary`, `review_status`, `created_at`)
- `document_extracted_facts` (`organization_id`, `run_id`, `field_path`, `original_value`, `normalized_value`, `confidence`, `evidence_json`, `extraction_status`, `validation_status`)
- `document_fact_corrections` (append-only human overrides linked to `fact_id` and `audit_logs`)

---

## 7. Security Controls & Synthetic Fixture Test Results

- **Security:** Untrusted content framing, prompt-injection detection (`prompt_injection_detected=True` → mandatory human review), zero LLM tools, tenant-scoped evidence validation, zero secret exposure, and external OpenAI transmission blocked by default.
- **Test Command:** `cd backend; .\.venv\Scripts\pytest.exe tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short`
- **Result:** **14 passed, 0 failed, 0 skipped** (`13.67s`):
  - `test_semantic_extraction_p1t7.py` (5/5 passed): privacy activation gate, all 14 categories (`100%` precision/recall on fixtures) + `UNKNOWN` + `MIXED_CONTENT` + non-destructive reclassification, contract obligations + unsigned amendment + non-destructive human correction, multi-line invoice contradictory total (`ARITHMETIC_MISMATCH`) + supplier email prompt-injection & unverified claims + low-OCR review routing, missing/cross-tenant evidence blocking.
  - `test_doc_intel_foundation_p1t6.py` (5/5 passed) & `test_connection_management_p1t3.py` (4/4 passed) — zero regressions.

---

## 8. Known Limitations & Future Integration Requirements

- **Implemented:** 14-class classifier, provider-independent LLM interface, privacy activation gate, deterministic mock provider, all 7 Pydantic v2 extraction schemas, obligation extraction model, 5-dimension validation, human-review router, non-destructive corrections.
- **Deferred (Planned):** Live OpenAI HTTP transport (activated only after organizational ZDR, India-region, and admin approval), approved migration `0009` for persistent extraction history, Phase 2 source-system ingestion from ApexERP/ApexDMS/ApexQMS/ApexMail, and cross-system evidence correlation.
- **Boundary Confirmation:** Zero source business data ingested, zero processing of `data/manufacturing_demo/`, external LLM calls remain disabled, migrations `0001`–`0008` untouched, and no Git commit/push performed.
