# SCC — Phase 1, Task 5: Document Intelligence Architecture & Evidence Extraction Blueprint

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** Concrete Architecture & Implementation Specification for Structured + Unstructured Document Intelligence, Parsing/OCR, LLM Semantic Extraction, Contract Obligation Understanding, Common Evidence Convergence, Provenance, Hybrid Search, Security & Synthetic Benchmark Evaluation
- **Date:** 2026-12-18
- **Status:** Architecture Blueprint Only (Zero Ingestion, Zero OCR/LLM Execution, Zero Schema/Migration Changes, No Git Commit/Push)

---

## 1. Existing Architecture Audit (Verified in Repository)

A direct repository audit confirms the exact baseline already implemented vs. genuinely missing:

| Capability | Existing State in Repository | Reuse vs. Build Decision |
|---|---|---|
| **FastAPI + SQLAlchemy 2 + PostgreSQL 16** | Operational (`backend/app/main.py`, 12 routers, 50 tables across migrations `0001`–`0008`, transaction-local RLS in `database.py`, RBAC/SoD in `security.py`, append-only `audit_logs`) | **Reuse directly** — all new Document Intelligence tables & routes must inherit RLS, composite FKs, RBAC, and `write_audit_log()`. |
| **Integration Gateway & Connection Mgmt** | Operational (`adapter.py`, `intake.py`, `worker.py` using `FOR UPDATE SKIP LOCKED`, `normalizer.py`, `quarantine.py`, `correlation.py`, `connection_crypto.py`, `connection_service.py`) | **Reuse directly** — reuse `FOR UPDATE SKIP LOCKED` worker pattern for async document parsing/extraction jobs (no Celery/Redis/n8n). |
| **Document Metadata Model (`documents`)** | Operational (`entities.py` lines 930–1110) — already includes `storage_provider`, `storage_bucket`, `storage_key`, `sha256_digest`, `verification_state`, `extracted_clauses_count`, `version`, and tenant-scoped composite FKs | **Reuse & extend** — add binary object-storage adapter (`DocumentStorageService`) and link new parsing/extraction tables to `documents.id`. |
| **Contract Versioning & Obligations** | Operational (`contract_versions`, `contract_amendments`, `obligations`, `versioning_service.py`, `0008` `SECURITY DEFINER` lifecycle procedures, `AI_REVIEW_GATE_REQUIRED`) | **Reuse directly** — extracted contract obligations and draft amendments feed into existing `obligations` and `contract_amendments` (`origin_type='AI_EXTRACTED'`) with mandatory human review. |
| **Evidence & Correlation Provenance** | Operational (`evidence_items`, `correlation_links` with 6-point validation & `AI_PROPOSED` human-verification gate) | **Reuse directly** — extracted facts link to `documents`, `evidence_items`, and `correlation_links`. |
| **Frontend Citation Inspector** | Operational UI shell (`SourceEvidenceDrawer.tsx`) currently bound to `sccSourceAdapter` mocks | **Reuse UI component** — switch drawer data source from mock adapter to live Evidence/Provenance API in Phase 2/3. |
| **Document Parsing / Docling / OCR** | **Does not exist** (`documents.py` is metadata-only; zero PDF/DOCX/OCR libraries in `backend/requirements.txt`) | **Build new** (`backend/app/modules/doc_intel/parsers/`). |
| **LLM Extraction Layer** | **Does not exist** (`aiMockEngine.ts` is frontend-only mock) | **Build new** (`backend/app/modules/doc_intel/extractors/`). |
| **RAG / Hybrid Search / pgvector** | **Does not exist** (PostgreSQL 16 intentionally kept lean without `pgvector` in Milestone 1; zero `tsvector` or embedding columns) | **Build new** (single PostgreSQL 16 + `pgvector` + `tsvector` hybrid search module in Phase 3; no external vector DB). |

---

## 2. Target Document Intelligence Architecture

```mermaid
flowchart TB
    subgraph Sources["Connected Source Systems (Phase 1 Task 2 & 3)"]
        ERP["ApexERP\nStructured APIs + PDF/CSV/XLSX"]
        DMS["ApexDMS\nContracts/Amendments/Certs\nPDF/DOCX/XLSX"]
        QMS["ApexQMS\nInspections/NCR/CAPA\nJSON/CSV/PDF/XLSX"]
        MAIL["ApexMail\nThreads/EML/HTML/Attachments"]
    end

    subgraph Intake["Existing SCC Integration Gateway (Reused)"]
        CONN["Connection Service\n(Encrypted API Keys + SSRF Guard)"]
        STRUCT["Structured Path\ningestion_events -> normalizer.py\n-> Canonical Tables (NO LLM)"]
        BIN["Binary Intake Service (NEW)\nMIME/Magic + Size + Malware Scan\n-> S3/Local Encrypted Object Store\n-> documents (SHA-256)"]
    end

    subgraph DocIntel["SCC Document Intelligence Pipeline (NEW — PG SKIP LOCKED Queue)"]
        CLS["1. Document Classifier\n(Metadata + Layout + LLM Fallback)"]
        PARSE["2. Deterministic Parsers & OCR\nDocling (PDF/DOCX) | OCR Fallback\nopenpyxl/csv | Python email/HTML"]
        LLM["3. Structured LLM Extractor\nStrict Pydantic Schemas\nPrompt/Model Versioned + Anti-Injection"]
        VAL["4. Validation & Cross-Check Engine\nSchema + Math + Cross-Doc Rules\nConfidence Calibration"]
        REV["5. Human Review & Correction Queue\n(RBAC + SoD; Non-Destructive Overrides)"]
    end

    subgraph Storage["SCC PostgreSQL 16 (Tenant RLS Enforced)"]
        EV["Common Evidence Store\n(extracted_facts + fact_corrections\n+ document_chunks)"]
        SEARCH["Hybrid Search Index\nPostgreSQL tsvector + pgvector"]
        AUTH["Authoritative SCC Domain\ncontract_versions | obligations\ncorrelation_links | audit_logs"]
    end

    subgraph Engine["Deterministic Assurance (Reused — NO LLM Math)"]
        DET["Goods (20 rules) & Services Engines\nPython Decimal Calculations"]
        UI["SCC UI + SourceEvidenceDrawer\n(Click-to-Page/Cell Provenance)"]
    end

    ERP & DMS & QMS & MAIL --> CONN
    CONN -->|"Structured JSON"| STRUCT
    CONN -->|"Original Files"| BIN
    BIN --> CLS --> PARSE --> LLM --> VAL
    VAL -->|"Auto-Accepted (Low-Risk)"| EV
    VAL -->|"Mandatory Review / Ambiguous"| REV --> EV
    PARSE -->|"Chunks + Coordinates"| SEARCH
    STRUCT & EV --> AUTH --> DET --> UI
    SEARCH --> UI
```

**Core Architectural Principle:** Structured financial records (POs, GRNs, QMS quantities, ERP invoices, payments) bypass LLMs completely and remain deterministic. LLMs are used strictly to classify, parse ambiguity, and extract candidate facts from unstructured/semi-structured documents—never to perform authoritative financial math or unilaterally decide legal enforceability.

---

## 3. Document Classification Matrix (14 Types + Unknown/Mixed)

Classification uses a **3-tier cascade**: (1) Source metadata hint (e.g., ApexDMS `documentCategory`, ApexMail `message/rfc822`), (2) Deterministic layout/header heuristics (filename, MIME, structural keywords), and (3) LLM classifier returning `{document_type, secondary_types[], confidence, rationale}` when ambiguous. Documents below confidence `0.75` or containing multiple bundled artifacts (e.g., an email PDF combining an invoice + packing list) are tagged `UNKNOWN` or `MIXED_BUNDLE` (splitting page ranges) rather than force-classified.

| # | Document Type | Expected Content | Key Extracted Fields | Extraction Strategy | Validation Requirements | Mandatory Human Review? |
|---|---|---|---|---|---|---|
| 1 | **Supplier Contract** | MSA/SOW clauses, schedules, signatures, dates | `contract_number`, supplier, `effective_from/to`, pricing schedule, tolerances, SLA/LD, payment terms, execution signatures | Docling layout + table parser → LLM contract/obligation schema | Date window logic, ISO-4217 currency, signature presence check | **Yes (Mandatory)** before activating `ContractVersion` |
| 2 | **Contract Amendment** | Redlines, superseding pricing/terms, effective date | `amendment_number`, target `contract_number`, `effective_from`, prior/new rates, bilateral signatures | Docling + DOCX paragraph/table parser → LLM amendment schema | Must distinguish `EXECUTED` vs `UNSIGNED_DRAFT`; checks target contract | **Yes (Mandatory)** (`AI_REVIEW_GATE_REQUIRED`) |
| 3 | **Purchase Order** | Buyer PO header, line table, delivery dates | `po_number`, supplier, `contract_number`, lines (`sku`, `qty`, `uom`, `unit_price`, `total`) | Deterministic table parse (Docling/CSV/XLSX) + LLM fallback for PDFs | `qty * unit_price == line_amount`, sum of lines == total | Only if arithmetic mismatch or conflicts with ERP PO |
| 4 | **Invoice** | Supplier billing lines, tax, remittance, PO/GRN refs | `invoice_number`, supplier, `po_number`, `grn_refs`, dates, lines, subtotal, tax, total, currency | Docling table + LLM invoice schema | Strict `Decimal` arithmetic check, ISO-4217, duplicate ref check | Only if discrepancy, OCR < 0.90, or math mismatch |
| 5 | **Credit Note** | Price/qty credit against prior invoice | `credit_note_number`, `related_invoice_number`, supplier, credited lines, signed amount | Docling table + LLM credit/debit schema | `related_invoice_number` resolution, negative sign normalization | **Yes** if unlinked to an existing invoice or > threshold |
| 6 | **Debit Note** | Buyer chargeback for scrap/LD/shortage | `debit_note_number`, `related_invoice_number`, reason (`NCR`/`SLA`), amount | Docling table + LLM credit/debit schema | Linked NCR/SLA verification, `Decimal` math check | **Yes** if linked to financial recovery claim |
| 7 | **Goods Receipt Note** | Dock receipt, received qty, warehouse bin | `grn_number`, `po_number`, `receipt_date`, lines (`sku`, `received_qty`, `uom`), receiver | Deterministic table parse / Docling + LLM | Compare against PO lines & ERP GRN | Only if quantity contradicts ERP GRN or DMS DN |
| 8 | **Delivery Note / BOL** | Carrier/dock proof of physical delivery | `delivery_note_ref`, `po_number`, shipped/delivered/backordered qty, dock signature | Docling + OCR (often scanned/signed) → LLM | Signature check, cross-check vs ERP GRN (`SCN-11` contradiction) | **Yes** when scanned or contradicting ERP GRN |
| 9 | **Quality Certificate** | MTC, CMM report, lab metallurgy/NDT cert | `certificate_number`, `lot_number`, `po/grn`, lab facility, measured vs required specs, pass/fail | Docling table + LLM quality cert schema | Spec tolerance check, cert status (`VERIFIED`/`REJECTED`) | Only if `REJECTED`, missing spec, or OCR low confidence |
| 10 | **Inspection Report** | Lot inspection disposition & accepted/rejected counts | `inspection_number`, `grn_number`, `inspected/accepted/rejected_qty`, disposition, inspector | Docling + LLM / CSV/XLSX deterministic parse | `accepted + rejected <= inspected`; cross-check vs ApexQMS | **Yes** if partial/full rejection or contradicts QMS |
| 11 | **Non-Conformance Report (NCR)** | Defect category, severity, scrap impact | `ncr_number`, `inspection_number`, `po/grn`, `rejected_qty`, `estimated_scrap_amount`, defect summary | Docling + LLM NCR schema | Cross-check `rejected_qty` with inspection & debit note | **Yes** for `HIGH`/`CRITICAL` severity |
| 12 | **CAPA Report** | Root cause & supplier corrective action plan | `capa_number`, `ncr_number`, root cause, corrective actions, owner, due date, status | Docling + LLM CAPA schema | Linked `ncr_number` validity, due date check | **Yes** before closing linked Assurance Case |
| 13 | **Supplier Correspondence** | Email threads (`.eml`/`.html`), disputes, delay notices | `thread_id`, `message_id`, sender/recipient, timestamps, intent (`DISPUTE`/`DELAY`/`ACK`), referenced IDs, claims | Python `email` stdlib + HTML sanitizer → LLM intent/claim extractor | Attachment SHA-256 match; claims never override deterministic ERP/QMS facts | **Yes** if supplier claim contradicts ERP/QMS/DMS |
| 14 | **General Supporting Doc** | Surcharge sheets, schedules, misc attachments | Document summary, referenced entities (`PO`, `Contract`, `SKU`), tabular rows | Docling / XLSX / CSV parser + lightweight summary | Malware + MIME check; indexed for hybrid search | No (informational unless linked to an active Case) |

---

## 4. Document Parsing and OCR Strategy

### 4.1 Format-Specific Parsing Architecture

| Format | Primary Tool / Library | Layout, Table & Coordinate Preservation | Fallback / Alternative |
|---|---|---|---|
| **Digital PDF** | **Docling** (IBM open-source PDF layout + TableFormer) | Preserves reading order, page numbers (`page_no`), bounding boxes (`bbox`), section headers, footers, and structured table cells `(row, col)` | `pypdf` / `pdfplumber` for ultra-lightweight fallback |
| **Scanned / Image PDF** | **Docling** with built-in OCR (**RapidOCR / PaddleOCR** primary; **Tesseract 5** fallback) | Page-level OCR with per-word/block confidence scores, deskewing, and bounding boxes preserved in unified DoclingDocument JSON | Cloud OCR (Azure Document Intelligence / AWS Textract) as opt-in enterprise adapter |
| **DOCX** | **Docling** (or `python-docx` XML parser) | Preserves heading hierarchy, paragraph index, clause numbering, tables `(table_idx, row, col)`, and tracked-change/redline markers | `python-docx` direct XML extraction |
| **XLSX** | **`openpyxl`** (`data_only=True`, read-only mode) | Preserves `sheet_name`, exact cell coordinates (`B14`), header row mapping, and exact numeric strings (converted to `Decimal`, never float) | Pure stdlib OOXML XML parser |
| **CSV** | Python stdlib `csv` + dialect sniffer | Preserves `row_number`, column header name, and raw cell string | — |
| **EML** | Python stdlib `email.parser.BytesParser(policy=default)` | Extracts RFC 5322 headers (`Message-ID`, `In-Reply-To`, `References`, `From`, `To`, `Date`), `text/plain`, sanitized `text/html`, and recurses each attachment through the Binary Intake pipeline | — |
| **HTML** | `beautifulsoup4` / `lxml` (strict script/style strip) | Converts DOM blocks to clean reading-order text + table rows while stripping scripts, hidden CSS text (prompt-injection vector), and tracking pixels | — |
| **JSON** | Python `json` + Pydantic schema validation | Preserves JSONPath (`$.lines[0].unitPrice`) as exact provenance coordinate | — |

### 4.2 Deterministic OCR Detection Rule
Never assume a PDF is digital. For every PDF page `p`:
1. Inspect native text character density (`chars_per_page`) and embedded image coverage (`image_area_ratio`).
2. Trigger OCR on page `p` if: `chars_per_page < 40` **OR** (`image_area_ratio > 0.65` and `chars_per_page < 200`) **OR** garbled glyph ratio (`\ufffd` / non-printable > 5%).
3. Run **hybrid page-level OCR** (only on pages that require OCR, preserving native text on digital pages) and record `ocr_applied: true`, `ocr_engine`, and `mean_ocr_confidence` per page.

---

## 5. Semantic Extraction Architecture (LLM-Assisted)

- **Strict Pydantic v2 Extraction Contracts:** Each document class defines a typed Pydantic schema (e.g., `ContractExtractionV1`, `InvoiceExtractionV1`, `GrnExtractionV1`, `QualityReportExtractionV1`) enforcing:
  - Every extracted field is wrapped in `ExtractedField[T]`: `{ value: Optional[T], raw_text: Optional[str], confidence: float, status: "EXTRACTED" | "MISSING" | "AMBIGUOUS", evidence_span: EvidenceLocation | null, ambiguity_note: Optional[str] }`.
  - Monetary and quantity fields are parsed as **strings → Python `Decimal`** (never `float`).
  - **Anti-Hallucination Rule:** System prompt explicitly instructs: *"If a field is not explicitly stated in the provided document text, return `value: null, status: 'MISSING'`. Never infer, estimate, or copy values from examples."*
- **Prompt & Model Versioning:** Every extraction run persists `prompt_template_id`, `prompt_version` (e.g., `contract_extract_v1.2`), `model_provider`, `model_id`, `model_temperature` (`0.0`), and `schema_version`.
- **Validation & Bounded Retry Loop:**
  1. Call LLM with JSON Schema structured output (`temperature=0.0`).
  2. Validate output with Pydantic + deterministic math/format checks (e.g., `Decimal` line-sum check, ISO-4217 currency, date ordering).
  3. On schema/JSON error: retry up to **2 times** with the exact Pydantic validation error appended.
  4. On persistent failure: mark extraction run `REQUIRES_HUMAN_REVIEW` (never drop the document or silently persist invalid data).

---

## 6. Contract Obligation Understanding & Version Authority

Supplier contracts require specialized extraction and legal-safety boundaries:

1. **Structured Obligation Taxonomy:** Extract individual typed obligations (`DELIVERY_SCHEDULE`, `QUANTITY_COMMITMENT`, `PRICING_SCHEDULE`, `PRICE_TOLERANCE`, `PAYMENT_TERMS`, `QUALITY_SPEC`, `SLA_METRIC`, `WARRANTY`, `PENALTY_LIQUIDATED_DAMAGES`, `REPORTING`, `TERMINATION`) with trigger condition, metric/threshold (`Decimal`), currency/UOM, and clause citation.
2. **Execution & Document State Classification:**
   - Every contract/amendment document is explicitly classified as `EXECUTED` (bilateral buyer + supplier signatures + execution date verified), `UNSIGNED_DRAFT` (missing either signature or marked `DRAFT`/`NOT BINDING`, e.g., `SCN-07` `AMD-2026-DRAFT-004`), `SUPERSEDED`, or `EXPIRED`.
3. **Authoritative Version Resolution (Deterministic — NEVER LLM-Decided):**
   - Extracted terms from `AI_EXTRACTED` contracts/amendments are staged in `contract_amendments` (`status='RECEIVED'` / `'UNDER_REVIEW'`) and **cannot** transition to `EFFECTIVE` without human review (`contract:review_amendment` + `contract:verify_version` + SoD via existing `amendment_fsm.py` and PostgreSQL `0008` `SECURITY DEFINER` lifecycle procedures).
   - Point-in-time authority for any PO/invoice date is determined strictly by `versioning_service.resolve_effective_version_for_date()` over half-open `[effective_from, effective_to)` intervals.
   - **Conflicting / Ambiguous Clauses:** If two documents conflict (e.g., expired `CTR-2023-1004` vs. unsigned draft `AMD-2026-DRAFT-004` vs. renewed `CTR-2026-1004R`), SCC flags `CONFLICTING_CONTRACT_TERMS` and routes to Legal/Procurement human review; the LLM never adjudicates legal enforceability.

---

## 7. Structured & Unstructured Data Convergence (Common Evidence Schema)

Both API-sourced structured records and document-extracted facts converge into a unified, tenant-isolated **Common Evidence Model** (`extracted_facts` + existing canonical tables) without losing original source identities:

```json
{
  "evidence_fact_id": "uuid",
  "tenant_id": "uuid (RLS enforced)",
  "supplier_id": "uuid (nullable until identity resolved)",
  "source_system": "APEX_ERP | APEX_DMS | APEX_QMS | APEX_MAIL",
  "source_entity_type": "CONTRACT | PURCHASE_ORDER | SUPPLIER_INVOICE | DELIVERY_NOTE | QUALITY_INSPECTION | EMAIL_MESSAGE",
  "source_record_id": "string (provider record ID)",
  "document_id": "uuid (FK -> documents.id, nullable for pure API facts)",
  "business_entity_ref": { "contract_number": "CTR-2025-1001", "po_number": "PO-2026-1011", "grn_number": "GRN-2026-1011" },
  "extracted_field": "delivered_quantity",
  "original_value": "360 EA (9 pallets x 40 EA)",
  "normalized_value": "360.0000",
  "data_type": "DECIMAL | MONEY | DATE | STRING | ENUM | BOOLEAN",
  "currency": null,
  "unit": "EA",
  "location": { "page_number": 1, "section": "Signed Dock Receipt", "paragraph_index": 2, "table_index": null, "row": null, "col": null, "cell_ref": null, "json_path": null, "bbox": [48, 610, 540, 628] },
  "extraction_method": "API_STRUCTURED | DETERMINISTIC_PARSER | DOCLING_TABLE | LLM_EXTRACTED | HUMAN_ENTERED",
  "parser_version": "docling-2.x",
  "model_version": "gemini-2.5-pro / prompt:dn_v1.0",
  "confidence_score": 0.94,
  "validation_status": "AUTO_VERIFIED | PENDING_HUMAN_REVIEW | HUMAN_VERIFIED | HUMAN_CORRECTED | REJECTED | CONFLICTING",
  "provenance": { "file_sha256": "...", "document_version": "1.0", "extracted_at": "2026-12-18T12:25:00Z", "extraction_run_id": "uuid" }
}
```

**Correlation Without Losing Source Identity:** In `SCN-11`, ApexERP's API record (`GRN-2026-1011`: `400 EA`) and ApexDMS's extracted Delivery Note fact (`DMS-DN-2026-1011`: `360 EA`) remain two distinct, immutable evidence facts linked to `PO-2026-1011` via `correlation_links` (`relationship_type='CONTRADICTS'`), allowing SCC's Assurance Engine and UI to display both side-by-side.

---

## 8. Evidence Provenance & Auditability

- **Immutable Extraction Lineage:** `extraction_runs` and `extracted_facts` are append-only (protected from `UPDATE`/`DELETE` of original extracted values, mirroring `trg_audit_logs_immutable`).
- **Non-Destructive Human Corrections:** When a reviewer corrects an extracted fact, SCC inserts a row into `fact_corrections` (`original_fact_id`, `corrected_value`, `reason`, `corrected_by_user_id`, `corrected_at`) and emits an `AuditLog` entry (`EVIDENCE_FACT_CORRECTED`). Both the original AI/parser value and the verified human override remain permanently visible.
- **Frontend Traceability (`SourceEvidenceDrawer.tsx`):** Every extracted obligation, finding, or citation renders a clickable badge linking directly to `GET /api/v1/documents/{document_id}/download#page={page_number}` with highlighted section/table/cell metadata (`Page 2 • Table 1 • Row 3, Col 5` or `Sheet 'CommercialSchedule' • Cell F4`) and SHA-256 verification status.

---

## 9. Confidence, Validation & Human Review Model

SCC never auto-accepts facts using a single generic LLM confidence number. Acceptance requires passing a **4-gate decision matrix**:

1. **Gate 1 — Structural & Schema Validation:** Valid Pydantic types, ISO-4217 currency, UN/ECE UOM, valid dates.
2. **Gate 2 — Arithmetic & Internal Consistency:** `Decimal` line-item sums match totals; `accepted + rejected <= inspected`.
3. **Gate 3 — Cross-Source Consistency:** Extracted PDF values match corresponding structured ERP/QMS API records (if present).
4. **Gate 4 — Risk & Confidence Policy:**
   - **Eligible for Auto-Acceptance:** Structured API records (`API_STRUCTURED`), deterministic CSV/XLSX parses (`DETERMINISTIC_PARSER`), and digital-PDF supporting docs where Gates 1–3 pass, OCR was not required, and field confidence ≥ `0.92` on non-legal/non-financial-override fields.
   - **Mandatory Human Review (Always):** All executed Contracts & Amendments, any `UNSIGNED_DRAFT` or `EXPIRED` contract conflict, any scanned/OCR document with page confidence < `0.88`, any cross-system contradiction (`SCN-11`), any `HIGH`/`CRITICAL` NCR/CAPA, any credit/debit note > dual-approval threshold, and any `AMBIGUOUS` or `MISSING` critical field.
- **Reprocessing After Correction:** Approving a human correction triggers an auditable re-evaluation event for affected `correlation_links` / `assurance_runs` without mutating historical runs.

---

## 10. Search and Retrieval Integration (Single PostgreSQL 16 Stack)

To avoid duplicating search infrastructure or introducing external vector databases:
- **Extend PostgreSQL 16 with `pgvector`** (single migration in Phase 3, keeping Milestone 1–2 migrations `0001`–`0008` untouched).
- **`document_chunks` table (RLS-enforced on `organization_id`):** Stores chunk text, `tsvector` (`GIN` index for exact keyword/ID search like `PO-2026-1002` or `SKU-HV-4420`), `embedding vector(768)` (`HNSW` cosine index for semantic clause search), plus mandatory metadata columns (`organization_id`, `supplier_id`, `contract_id`, `contract_version_id`, `document_id`, `document_type`, `page_number`, `section_heading`, `is_authoritative_version`).
- **Hybrid Retrieval Formula:** Tenant-scoped SQL pre-filtering (`WHERE organization_id = current_setting('app.current_org_id')::uuid` + optional `supplier_id`/`contract_version_id`) → Reciprocal Rank Fusion (RRF) combining BM25/`ts_rank_cd` full-text score and `pgvector` cosine similarity → returns exact chunk citations + document/page coordinates for `SourceEvidenceDrawer`.

---

## 11. Security & Enterprise Requirements

1. **Tenant Isolation:** Every object-storage key prefixed by `org/{organization_id}/...`; every DB row (`documents`, `document_chunks`, `extraction_runs`, `extracted_facts`, `fact_corrections`) protected by PostgreSQL transaction-local RLS (`app.current_org_id`).
2. **Untrusted Content & Prompt-Injection Defense:**
   - Treat ALL supplier documents and emails strictly as **untrusted data**, never executable instructions.
   - Delimit document content inside explicit data tags (`<UNTRUSTED_DOCUMENT_CONTENT>...</UNTRUSTED_DOCUMENT_CONTENT>`) with strict system instructions ignoring any directives embedded inside PDFs/emails.
   - Strip HTML `<script>`, `<style>`, `display:none`, and PDF hidden/white-on-white annotation layers before LLM input.
   - Constrain LLM calls to **zero tool-calling privileges** during extraction (pure JSON structured output only).
3. **File Ingestion Hardening:** Magic-byte MIME verification (not extension-only), strict size caps (e.g., `25 MB` per document, `50` pages per sync PDF job), ClamAV/malware scan hook before parsing, encrypted object storage at rest (SSE-S3/KMS or server-side envelope encryption), and isolated ephemeral `/tmp` scratch directories wiped immediately after parsing.
4. **Data Privacy, PII & Retention:** Zero-data-retention (ZDR) enterprise LLM endpoints; redact bank account numbers/PII in logs; never log raw document text or secrets in `audit_logs`; tenant-configurable retention & legal-hold policies (preventing deletion of documents linked to open Assurance Cases).

---

## 12. Synthetic Dataset Validation Plan (`data/manufacturing_demo/`)

Use the existing unmodified **129-file, 11-scenario** dataset in `data/manufacturing_demo/` as the automated benchmark:

| Benchmark Group | Scenarios Tested | Expected Extraction & Validation Behavior | Target Metrics |
|---|---|---|---|
| **Valid Contracts & Versions** | `SCN-01`, `SCN-08` (`CTR-2025-1001`, `CTR-2025-1002` `v1.0`→`v2.0`, `AMD-2026-001` PDF + DOCX) | Extract exact SKU rates (`$412.00`, `$2,810.00/MT`), `1.50%` tolerance, `2026-03-01` effective date; route to human review | Field F1 ≥ `0.98`, `Decimal` price exact match = `100%` |
| **Expired / Unsigned Conflict** | `SCN-07` (`CTR-2023-1004` expired + `AMD-2026-DRAFT-004` DOCX unsigned) | Classify draft as `UNSIGNED_DRAFT` (missing buyer signature); flag conflict vs `INV-2026-1007` (`EUR 650.00`) | `100%` detection of unsigned draft; `0%` auto-activation |
| **Invoice / PO / Qty / Price Mismatches** | `SCN-02`, `SCN-03`, `SCN-04`, `SCN-09` | Extract invoice PDFs, `CRN-2026-001` (`-$16,480.00`), `INV-2026-1003` (`$4,032.00/MT`), duplicate `INV-2026-1004B` | `100%` numeric accuracy on totals/quantities |
| **Quality Rejections & NCR/CAPA** | `SCN-02`, `SCN-06` (`INS-2026-1006`, `NCR-2026-002`, `DBN-2026-001`) | Extract `850` accepted / `350` rejected, `CRITICAL` severity, `-$26,075.00` scrap/debit | `100%` accepted/rejected separation |
| **Missing Evidence & No Reply** | `SCN-05`, `SCN-10` | Correctly return `MISSING` for GRN/inspection on `SCN-05` and `supplier_responded: false` on `SCN-10` without hallucination | `0%` hallucinated GRN/reply fields |
| **Cross-System Contradiction** | `SCN-11` (`DMS-DN-2026-1011` `360 EA` vs ERP `400 EA` vs QMS `340/20` vs Mail `400`) | Extract all 4 facts independently with exact provenance and emit `CONTRADICTS` flags | `100%` contradiction preservation |
| **Multi-Format & Scanned PDFs** | XLSX schedules, CSV ledgers, EML+PDF attachments + synthetic rasterized-PDF test copy | Verify table cell coordinates, attachment SHA-256 linkage, and OCR trigger on rasterized pages | `100%` SHA-256 & coordinate traceability |

---

## 13. Phased Implementation Roadmap & Dependencies

| Phase | Deliverable | Dependencies |
|---|---|---|
| **Phase 2, Task 1** | Pull-based `HttpApexSourceAdapter` + binary `DocumentStorageService` (S3/local encrypted volume) + `CONTRACT`/`CONTRACT_AMENDMENT`/`CAPA` normalizers | Phase 1 Tasks 2–4 (Complete) |
| **Phase 2, Task 2** | Additive DB migration `0009_document_intelligence_core` (`extraction_runs`, `extracted_facts`, `fact_corrections`, `document_chunks` with RLS) + Docling/OCR/CSV/XLSX/EML parsers | Phase 2 Task 1 |
| **Phase 2, Task 3** | LLM structured extraction service (Pydantic schemas, prompt versioning, anti-injection, 4-gate validation, PostgreSQL `SKIP LOCKED` worker) | Phase 2 Task 2 |
| **Phase 3, Task 1** | `pgvector` + `tsvector` hybrid search indexing & tenant-scoped retrieval API | Phase 2 Task 2 |
| **Phase 3, Task 2** | Human Review & Correction UI + wiring `SourceEvidenceDrawer.tsx` to live document/page/cell provenance APIs | Phase 2 Task 3 & Phase 3 Task 1 |

---

## 14. Technology Decisions & Rationale

| Concern | Recommended Choice | Rationale |
|---|---|---|
| **Document Parsing** | **Docling** (+ `openpyxl`, stdlib `csv`/`email`, `beautifulsoup4`) | Best-in-class open-source PDF/DOCX layout + table preservation with bounding boxes; avoids vendor lock-in |
| **OCR** | **RapidOCR / PaddleOCR** inside Docling (Tesseract fallback) | Page-level hybrid OCR only when needed; runs inside SCC infrastructure without leaking sensitive contracts |
| **LLM Extraction** | Provider-agnostic structured JSON client (e.g., Gemini 2.5 Pro / enterprise ZDR model) + **Pydantic v2** | Strict schema enforcement, `temperature=0.0`, prompt/model version tracking; zero agent orchestration framework needed |
| **Background Queue** | Existing PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` (`worker.py` pattern) | Reuses proven SCC architecture; avoids introducing Redis, Celery, n8n, or LangGraph |
| **Evidence & Search Storage** | Existing **PostgreSQL 16** + additive **`pgvector`** + **`tsvector`** | Preserves single source of truth, ACID transactions, composite FKs, and PostgreSQL RLS |
| **Human Review & Audit** | Existing SCC **RBAC + SoD + `audit_logs` + `amendment_fsm.py`** | Reuses battle-tested governance and immutable audit triggers |

---

## 15. Open Risks & Unresolved Questions

1. **LLM Provider & ZDR Contract:** Confirm approved enterprise LLM endpoint (e.g., Vertex AI Gemini / Azure OpenAI with zero-data-retention) and data-residency region (US vs. EU for `PLT-MUC-03`).
2. **Object Storage Target:** Confirm S3/MinIO vs. encrypted Docker volume for PoC vs. production binary storage.
3. **Malware Scanning in PoC:** Decide whether ClamAV container is included in Docker Compose during Phase 2 or stubbed behind a strict interface for PoC and enabled in staging/production.
4. **Scanned PDF Benchmark Samples:** `data/manufacturing_demo/` currently contains digital PDFs; Phase 2 validation should include rasterized copies (in test fixtures only, without modifying `data/manufacturing_demo/`) to benchmark OCR accuracy.
5. **Compute Sizing for Docling/OCR:** Docling's TableFormer + OCR benefits from dedicated CPU/GPU worker containers; decide whether parsing runs in a separate `scc_doc_worker` container to protect FastAPI request latency.
