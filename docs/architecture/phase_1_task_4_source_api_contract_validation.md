# SCC — Phase 1, Task 4: Source API Contract Validation & Data Retrieval Readiness

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** API Contract Audit, Retrieval-Readiness Validation, Incremental Sync Assessment, SCC Connector Compatibility, Common Evidence Envelope Specification & Automated Contract Tests across `ApexERP`, `ApexDMS`, `ApexQMS`, and `ApexMail`
- **Date:** 2026-12-18
- **Status:** Completed & Verified (Zero Business-Data Ingestion into SCC; Zero Provider Data/Schema Mutations; Zero SCC Migrations Changed; No Git Commit/Push)

---

## 1. API Inventory for All Four Providers (Verified in Source Code)

All four providers run FastAPI `1.0.0`, expose strictly read-only `GET` endpoints (mutations return `405 Method Not Allowed`), serve independent OpenAPI documentation at `/docs` and `/openapi.json`, require `X-API-Key` (or `Authorization: Bearer <key>`) + `X-Tenant-ID` on all `/api/v1/*` routes, and leave `/health` unauthenticated. **Rate limiting and dynamic sorting are NOT implemented** on any provider.

| Provider | Port | API Version | Health & Discovery | Registered `GET` Endpoints (Total: 45) |
|---|---:|---|---|---|
| **ApexERP** | `8101` | `1.0.0` | `/health`, `/api/v1/metadata`, `/openapi.json` | `/suppliers`, `/suppliers/{id}`, `/purchase-orders`, `/purchase-orders/{id}`, `/goods-receipts`, `/invoices`, `/invoices/{id}`, `/payments`, `/documents`, `/documents/{id}/download`, `/sync/events` (13 routes) |
| **ApexDMS** | `8102` | `1.0.0` | `/health`, `/api/v1/metadata`, `/openapi.json` | `/contracts`, `/contracts/{id}`, `/contracts/{id}/versions`, `/amendments`, `/documents`, `/documents/{id}`, `/documents/{id}/download`, `/sync/events` (10 routes) |
| **ApexQMS** | `8103` | `1.0.0` | `/health`, `/api/v1/metadata`, `/openapi.json` | `/inspections`, `/inspections/{id}`, `/defects`, `/ncrs`, `/capa`, `/certificates`, `/documents`, `/documents/{id}/download`, `/sync/events` (11 routes) |
| **ApexMail** | `8104` | `1.0.0` | `/health`, `/api/v1/metadata`, `/openapi.json` | `/threads`, `/threads/{id}`, `/messages`, `/messages/{id}`, `/messages/{id}/eml`, `/messages/{id}/html`, `/attachments`, `/attachments/{id}/download`, `/sync/events` (11 routes) |

**Error Envelope & Retryable Categories (Verified):**
- `401 UNAUTHORIZED` (non-retryable — credential error)
- `400 TENANT_HEADER_REQUIRED` / `403 TENANT_FORBIDDEN` (non-retryable — tenant config error)
- `404 *_NOT_FOUND` / `FILE_NOT_FOUND` (non-retryable)
- `422` FastAPI validation error on invalid pagination (`limit < 1`, `limit > 200`, `offset < 0`, `cursor < 0`) (non-retryable)
- `405 Method Not Allowed` on `POST`/`PUT`/`PATCH`/`DELETE` (read-only providers)
- `500 CHECKSUM_MISMATCH` or network/timeout errors (retryable with bounded backoff; no `429` rate-limit responses exist yet).

---

## 2. Entity-by-Entity Retrieval Contracts (Verified)

All list endpoints return `{data, pagination: {total, limit, offset, hasMore}, meta: {sourceSystem, tenantId, timestamp}}` with fixed deterministic ascending sort (`limit` 1–200, `offset >= 0`).

| Provider & Entity | Endpoint(s) | Unique IDs | Tenant & Supplier Refs | Related Business Refs | Timestamps | Filters | Incremental Sync (`entity_type`) |
|---|---|---|---|---|---|---|---|
| **ApexERP — Suppliers** | `GET /api/v1/suppliers`, `/{supplier_id}` | `sourceRecordId`, `supplierCode` | `tenantId`, `supplierCode` | `relatedRefs.primary_contract_number` | `createdAt`, `updatedAt` | `supplier_code` | Yes (`SUPPLIER`, 5) |
| **ApexERP — POs & PO Lines** | `GET /api/v1/purchase-orders`, `/{po_id}` | `sourceRecordId`, `poNumber`, `lines[].line_id` | `tenantId`, `supplierCode` | `contractNumber`, `contractVersionRef`, `plantCode` | `orderDate`, `createdAt`, `updatedAt` | `supplier_code`, `contract_number`, `scenario_id`, `date_from`, `date_to` | Yes (`PURCHASE_ORDER`, 11) |
| **ApexERP — GRNs** | `GET /api/v1/goods-receipts` *(no detail route)* | `sourceRecordId`, `grnNumber`, `lines[].grn_line_id` | `tenantId`, `supplierCode` | `poNumber`, `deliveryNoteRef`, `plantCode` | `receiptDate`, `createdAt`, `updatedAt` | `supplier_code`, `po_number`, `date_from`, `date_to` | Yes (`GOODS_RECEIPT`, 11) |
| **ApexERP — Invoices & Credit/Debit Notes** | `GET /api/v1/invoices`, `/{invoice_id}` | `sourceRecordId`, `invoiceNumber`, `lines[].invoice_line_id` | `tenantId`, `supplierCode` | `poNumber`, `contractNumber`, `grnNumbers`, `relatedInvoiceNumber`, `documentType` | `invoiceDate`, `dueDate`, `createdAt`, `updatedAt` | `supplier_code`, `po_number`, `document_type`, `date_from`, `date_to` | Yes (`SUPPLIER_INVOICE`, 14) |
| **ApexERP — Payments** | `GET /api/v1/payments` *(no detail route)* | `sourceRecordId`, `paymentReference` | `tenantId`, `supplierCode` | `invoiceNumber`, `bankTraceId` | `paymentDate`, `createdAt`, `updatedAt` | `supplier_code`, `invoice_number`, `date_from`, `date_to` | Yes (`PAYMENT_REFERENCE`, 3) |
| **ApexDMS — Contracts** | `GET /api/v1/contracts`, `/{contract_id}` | `sourceRecordId`, `contractNumber` | `tenantId`, `supplierCode` | `plantCode`, `currentVersion`, `commercialSchedule` | `effectiveFrom`, `effectiveTo`, `createdAt`, `updatedAt` | `supplier_code`, `status`, `date_from`, `date_to` | Yes (`CONTRACT`, 6) |
| **ApexDMS — Amendments** | `GET /api/v1/amendments` *(no detail route)* | `sourceRecordId`, `amendmentNumber` | `tenantId`, `supplierCode` | `contractNumber`, `priorVersion`, `resultingVersion`, `skuCode` | `effectiveFrom`, `createdAt`, `updatedAt` | `supplier_code`, `contract_number` | Yes (`CONTRACT_AMENDMENT`, 2) |
| **ApexDMS — Contract Versions** | `GET /api/v1/contracts/{id}/versions` *(unpaginated)* | `sourceRecordId`, `versionId` | `tenantId`, `supplierCode` | `contractNumber`, `sequenceNumber`, `executedDocumentId` | `effectiveFrom`, `effectiveTo`, `createdAt`, `updatedAt` | By path `{contract_id}` only | **No** (derived from contract/amendment) |
| **ApexDMS — Documents (Contracts/DNs/Certs)** | `GET /api/v1/documents`, `/{id}`, `/{id}/download` | `sourceRecordId`, `documentId` | `tenantId`, `supplierCode` | `contractNumber`, `poNumber`, `grnNumber`, `documentCategory` | `effectiveDate`, `createdAt`, `updatedAt` | `supplier_code`, `contract_number`, `category`, `file_format`, `date_from`, `date_to` | Yes (`DOCUMENT`, 14) |
| **ApexQMS — Inspections** | `GET /api/v1/inspections`, `/{inspection_id}` | `sourceRecordId`, `inspectionNumber` | `tenantId`, `supplierCode` | `contractNumber`, `poNumber`, `grnNumber`, `acceptedQty`, `rejectedQty`, `certificateNumber` | `inspectionDate`, `createdAt`, `updatedAt` | `supplier_code`, `po_number`, `grn_number`, `date_from`, `date_to` | Yes (`QUALITY_INSPECTION`, 10) |
| **ApexQMS — Defects** | `GET /api/v1/defects` *(no detail route)* | `sourceRecordId`, `defectId` | `tenantId`, `supplierCode` | `inspectionNumber`, `ncrNumber`, `poNumber`, `grnNumber` | `createdAt`, `updatedAt` | `supplier_code`, `ncr_number` | **No** |
| **ApexQMS — NCRs** | `GET /api/v1/ncrs` *(no detail route)* | `sourceRecordId`, `ncrNumber` | `tenantId`, `supplierCode` | `inspectionNumber`, `contractNumber`, `poNumber`, `grnNumber`, `capaNumber` | `openedDate`, `createdAt`, `updatedAt` | `supplier_code`, `po_number` | Yes (`NCR`, 3) |
| **ApexQMS — CAPA** | `GET /api/v1/capa` *(no detail route)* | `sourceRecordId`, `capaNumber` | `tenantId`, `supplierCode` | `ncrNumber`, `poNumber` | `dueDate`, `createdAt`, `updatedAt` | `supplier_code`, `ncr_number` | Yes (`CAPA`, 3) |
| **ApexQMS — Quality Certificates** | `GET /api/v1/certificates` *(no detail route)* | `sourceRecordId`, `certificateNumber` | `tenantId`, `supplierCode` | `inspectionNumber`, `poNumber`, `grnNumber` | `issuedDate`, `createdAt`, `updatedAt` | `supplier_code`, `po_number` | **No** |
| **ApexMail — Threads** | `GET /api/v1/threads`, `/{thread_id}` | `sourceRecordId`, `threadId` | `tenantId`, `supplierCode` | `contractNumber`, `poNumber`, `invoiceNumber`, `messageIds`, `supplierResponded` | `lastMessageAt`, `createdAt`, `updatedAt` | `supplier_code`, `po_number`, `date_from`, `date_to` | **No** (via `EMAIL_MESSAGE`) |
| **ApexMail — Messages** | `GET /api/v1/messages`, `/{id}`, `/{id}/eml`, `/{id}/html` | `sourceRecordId`, `messageId`, `rfcMessageId` | `tenantId`, `supplierCode` | `threadId`, `inReplyTo`, `contractNumber`, `poNumber`, `grnNumber`, `invoiceNumber` | `sentAt`, `createdAt`, `updatedAt` | `supplier_code`, `thread_id`, `direction`, `date_from`, `date_to` | Yes (`EMAIL_MESSAGE`, 21) |
| **ApexMail — Attachments** | `GET /api/v1/attachments`, `/{id}/download` | `attachmentId` | `tenantId`, `supplierCode` | `messageId`, `threadId` | *(none — inherits message `sentAt`)* | `supplier_code`, `message_id` | **No** (nested on message) |

---

## 3. Unstructured Document Retrieval Contracts (Verified)

| Format | Provider(s) | Download Endpoint | Metadata & Integrity Verified |
|---|---|---|---|
| **PDF** | ApexERP, ApexDMS, ApexQMS, ApexMail | `/documents/{id}/download`, `/attachments/{id}/download` | Original filename, `application/pdf`, `sizeBytes`, `X-Content-SHA256` matches manifest 100% |
| **DOCX** | ApexDMS | `/api/v1/documents/{id}/download` | Original filename, OOXML MIME type, `recordVersion`, `X-Content-SHA256` verified |
| **XLSX** | ApexERP, ApexDMS, ApexQMS | `/api/v1/documents/{id}/download` | Original filename, spreadsheet MIME type, `X-Content-SHA256` verified |
| **CSV** | ApexERP, ApexQMS | `/api/v1/documents/{id}/download` | Original filename, `text/csv`, `X-Content-SHA256` verified |
| **EML** | ApexMail | `/api/v1/messages/{id}/eml` | `message/rfc822`, original RFC 5322 bytes + embedded PDF attachments, `X-Content-SHA256` verified |
| **HTML** | ApexMail | `/api/v1/messages/{id}/html` | `text/html`, `X-Content-SHA256` verified |
| **JSON** | All 4 providers | **Structured API responses** *(not listed under `/documents`)* | Structured JSON endpoints serve all records; raw `records/*.json` files are not exposed via `/documents` (documented gap — non-blocking for API retrieval) |

- **Independent Email Attachments:** Verified — `GET /api/v1/attachments` + `GET /api/v1/attachments/{attachment_id}/download` allow independent authenticated download of every PDF attachment with exact SHA-256 verification.
- **Security:** Path traversal (`..`, absolute paths, null bytes) rejected (`400`/`403`); missing IDs return `404`; all downloads require valid `X-API-Key` + authorized `X-Tenant-ID`.

---

## 4. Incremental Synchronization Behavior (`/api/v1/sync/events`)

- **Delivery Semantics (Verified):** Provides **best-effort, replayable, at-least-once incremental retrieval** — **NOT** exactly-once delivery. SCC's existing `ingestion_events` unique `(organization_id, source_system_id, external_event_id)` + `payload_sha256` idempotency layer is required to achieve end-to-end idempotent processing.
- **Initial & Subsequent Cursor Behavior:** Omitting `cursor` starts from `eventSeq = 1`; passing `cursor=<nextCursor>` returns strictly `event_seq > cursor` in ascending `eventSeq` order until `hasMore == false`.
- **Full Drain Counts Verified:** ApexERP `44`, ApexDMS `22`, ApexQMS `16`, ApexMail `21` (total `103` initial sync events).
- **Interrupted Retrieval & Retry Recovery:** Re-passing the last committed `nextCursor` deterministically replays the exact next page (`replay_a == replay_b`), enabling safe crash recovery.
- **Edge Cases Verified:**
  - `cursor=-1` → `422` validation error.
  - Out-of-range high cursor (`cursor=999999`) → `200 OK` with `data: []`, `hasMore: false`, `nextCursor: 999999` (no cursor expiry/TTL).
  - `since` filters `occurred_at >= since` (lexicographic ISO-8601 UTC string comparison).
  - Updated records / multiple events for the same entity: **Deferred** (providers are currently read-only seeded snapshots with 1 initial event per primary entity).

---

## 5. Security and Tenant Isolation Findings

1. **Authentication:** Both `X-API-Key` and `Authorization: Bearer <key>` work with constant-time `hmac.compare_digest`. Missing, invalid, or cross-provider keys consistently return `401 UNAUTHORIZED`.
2. **Tenant Isolation:** Missing `X-Tenant-ID` returns `400 TENANT_HEADER_REQUIRED`; unauthorized tenants return `403 TENANT_FORBIDDEN`; all SQL queries filter by `tenant_id == ctx.tenant_id`.
3. **Minor Audit Telemetry Defect Identified (Documented, Not Altered):** In `sources/shared/auth.py`, `source_access_audit_logs` records `status_code=200` inside the auth dependency *before* the route executes — meaning authorized requests that later return `404` are still logged as `200`. **Recommended fix (Phase 2):** move audit logging into FastAPI middleware capturing `response.status_code`.

---

## 6. SCC Connector Compatibility Assessment

| Capability | SCC Existing Infrastructure | Compatibility Verdict |
|---|---|---|
| **Structured API Retrieval** | `backend/app/modules/integrations/adapter.py` (`SourceAdapter` Protocol) + `connection_service.py` (encrypted API key + SSRF guard) | **Ready** — implement concrete `HttpApexSourceAdapter` implementing `SourceAdapter.fetch_events()` using decrypted credentials from `connection_service.py`. |
| **Original Document Downloads** | `SourceAdapter` currently returns JSON envelopes only; no binary download method yet | **Minor Additive Extension Needed** — add optional `download_artifact(download_path, expected_sha256)` method to `HttpApexSourceAdapter` (keeping `SourceAdapter` backward-compatible). |
| **Incremental Event Retrieval** | `source_sync_checkpoints` (`last_cursor_token`, `last_watermark_ts`) already persists cursors atomically in `worker.py` | **Ready** — map `sync.nextCursor` directly to `SourceSyncCheckpoint.last_cursor_token`. |
| **Provider Auth & Tenant Isolation** | `connection_crypto.py` (tenant-bound encryption) + `SourceSystem.external_tenant_ref` + transaction-local RLS | **Ready** — no redesign needed. |
| **Normalizer Entity Coverage** | `normalizer.py` supports 19 entity types (`SUPPLIER`, `PURCHASE_ORDER`, `GOODS_RECEIPT`, `QUALITY_INSPECTION`, `NCR`, `SUPPLIER_INVOICE`, `PAYMENT_REFERENCE`, `EMAIL_MESSAGE`, `DOCUMENT`, + 8 `SERVICE_*`) | **Partial Gap (Phase 2)** — `CONTRACT`, `CONTRACT_AMENDMENT`, and `CAPA` normalizer handlers are not yet implemented in `normalizer.py`. |

---

## 7. Proposed Common Evidence Envelope (Design Specification Only)

*Design specification only — no database tables, migrations, or ingestion services created in Task 4.*

```json
{
  "envelope_version": "1.0",
  "tenant_id": "uuid-of-scc-organization",
  "external_tenant_ref": "org-helios-mfg-001",
  "source_system": "APEX_ERP | APEX_DMS | APEX_QMS | APEX_MAIL",
  "source_connection_id": "uuid-of-source-system-connection",
  "evidence_kind": "STRUCTURED_RECORD | UNSTRUCTURED_DOCUMENT | EMAIL_MESSAGE | EMAIL_ATTACHMENT",
  "source_entity_type": "PURCHASE_ORDER | CONTRACT | QUALITY_INSPECTION | DOCUMENT | EMAIL_MESSAGE | ...",
  "source_record_id": "provider-uuid-or-stable-id",
  "business_key": "PO-2026-1002",
  "supplier_reference": "SUP-1001",
  "document_id": "DMS-CTR-2025-1001 (nullable)",
  "source_version": "v1.0",
  "source_created_at": "2026-01-20T09:00:00Z",
  "source_updated_at": "2026-01-21T09:00:00Z",
  "retrieved_at": "2026-12-18T12:20:00Z",
  "content_type": "application/json | application/pdf | message/rfc822 | ...",
  "original_filename": "CTR-2025-1001_v1.0_Executed.pdf (nullable)",
  "size_bytes": 2624,
  "checksum": "64-char-lowercase-sha256 (for files & canonical JSON payload)",
  "source_reference": {
    "endpoint": "/api/v1/documents/DMS-CTR-2025-1001/download",
    "sync_event_id": "DMS-EVT-DOC-DMS-CTR-2025-1001",
    "sync_cursor": 12
  },
  "related_business_refs": {
    "contract_number": "CTR-2025-1001",
    "po_number": "PO-2026-1002",
    "grn_number": "GRN-2026-1002A",
    "invoice_number": "INV-2026-1002"
  },
  "retrieval_provenance": {
    "adapter_class": "HttpApexSourceAdapter",
    "retrieval_mode": "INCREMENTAL_SYNC | POINT_FETCH | DOCUMENT_DOWNLOAD",
    "trace_id": "trc_abc123456789"
  },
  "structured_payload": {},
  "storage_pointer": "org/<org_id>/raw/<source>/<sha256> (nullable, populated only when persisted in Phase 2)"
}
```

---

## 8. Missing Capabilities & Recommended Fixes (Prioritized for Phase 2)

| Priority | Gap / Finding | Impact | Recommended Fix |
|---|---|---|---|
| **P1** | `normalizer.py` lacks `CONTRACT`, `CONTRACT_AMENDMENT`, and `CAPA` handlers | Blocks automated ingestion of ApexDMS contracts/amendments & ApexQMS CAPAs | Add handlers in Phase 2 delegating contracts/amendments to `versioning_service.py` |
| **P2** | Missing detail endpoints (`GET /goods-receipts/{id}`, `/payments/{id}`, `/amendments/{id}`, `/ncrs/{id}`, `/capa/{id}`, `/defects/{id}`, `/certificates/{id}`, `/documents/{id}` on ERP/QMS, `/attachments/{id}` on Mail) | Incremental sync events referencing these entities must fetch via filtered list instead of point-GET | Add point-lookup GET routes in Phase 2 |
| **P2** | `sources/shared/auth.py` audits `status_code=200` before route execution | `404` responses logged as `200` in source audit table | Move audit write into HTTP middleware capturing actual `response.status_code` |
| **P3** | `MailAttachment` lacks `createdAt`/`updatedAt`; `ErpDocument`/`QmsDocument` lack `updatedAt` | Minor provenance omission on attachments/documents | Inherit message `sentAt` / add `updatedAt` when extending schemas |
| **P3** | No rate limiting (`429`) or dynamic sorting query params | Non-blocking for PoC; needed for production hardening | Add optional middleware rate limiter & sort params |

---

## 9. Automated Test Results

- **Test File:** [`sources/tests/test_api_contract_validation_p1t4.py`](file:///c:/Users/Uday/Desktop/POC_December/sources/tests/test_api_contract_validation_p1t4.py)
- **Command:** `backend\.venv\Scripts\pytest.exe sources/tests/test_api_contract_validation_p1t4.py -v --tb=short`
- **Result:** **6 passed, 0 failed, 0 skipped** (`7.98s`)
  - `test_01_authentication_and_tenant_isolation_across_all_four_providers` — **PASSED**
  - `test_02_structured_entity_contracts_and_required_fields` — **PASSED**
  - `test_03_pagination_and_filtering_contracts` — **PASSED**
  - `test_04_unstructured_document_downloads_and_checksum_integrity` — **PASSED**
  - `test_05_incremental_sync_cursor_ordering_replay_and_edge_cases` — **PASSED**
  - `test_06_error_handling_invalid_ids_read_only_and_path_traversal` — **PASSED**

---

## 10. Verified vs. Proposed Capabilities & Readiness Verdict

- **Verified (Implemented & Tested):** All 45 read-only GET endpoints across ApexERP/ApexDMS/ApexQMS/ApexMail, `X-API-Key`/Bearer auth, `X-Tenant-ID` isolation, structured pagination/filtering, authenticated downloads & SHA-256 integrity across PDF/DOCX/XLSX/CSV/EML/HTML, independent email attachment downloads, cursor-based replayable `/api/v1/sync/events` (103 total initial events), and error/path-traversal protection.
- **Proposed / Future (NOT Implemented):** Common Evidence Envelope persistence, `HttpApexSourceAdapter`, SCC ingestion of source records/files, `CONTRACT`/`CONTRACT_AMENDMENT`/`CAPA` normalizers, OCR/extraction/RAG/LLM processing, rate limiting, and live source mutation events.
- **Readiness Verdict:** **All four source providers are READY for Phase 2 structured and unstructured retrieval** through SCC's Integration Gateway (noting the P1 `normalizer.py` additions for `CONTRACT`/`CONTRACT_AMENDMENT`/`CAPA` during Phase 2).
- **Strict Boundary Confirmation:** **Zero business records were ingested into SCC**, zero source documents were persisted into SCC, zero source business data was modified, zero migrations (`0001`–`0008`) or dev databases were altered, and no Git commit or push was executed.
