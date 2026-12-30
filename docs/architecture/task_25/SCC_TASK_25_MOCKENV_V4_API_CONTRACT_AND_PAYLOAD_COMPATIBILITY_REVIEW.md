
# Task 25 — MockEnv V4 API Contract and SCC Payload Compatibility Review

**Assessment:** STATIC CONTRACT REVIEW COMPLETE — NOT READY FOR LIVE INTEGRATION  
**Scope:** Read-only inspection of API implementation, authentication, tenant context, response shapes, pagination, document retrieval, SCC connector contracts and normalizer payload keys.  
**No runtime HTTP calls, Docker startup, database connection, code edits, schema changes or ingestion were performed.**

## 1. Executive outcome

The current MockEnv V4 source API is a useful read-only foundation, but it is not a drop-in source for SCC's existing connectors.

Key incompatibilities:

1. **Route mismatch:** SCC's existing Apex connectors call legacy /api/v1 paths; MockEnv V4 is under /api/v1/v4/source.
2. **Payload mismatch:** MockEnv returns snake_case database-column names; SCC normalizers consume camelCase business payload keys.
3. **Pagination mismatch:** MockEnv uses pagination.total/limit/offset; SCC's connector contract expects next_cursor and has_more. The base connector can parse data, but it will not advance offset and will treat the page as complete.
4. **Coverage mismatch:** several APIs expose headers only, while SCC normalizers need child lines and parent identifiers.
5. **Security issues:** the tenant header is caller-controlled and not bound to the bearer token; document path containment uses a string-prefix test.
6. **Incremental change feed defect:** timestamp-only cursor can omit records sharing the last timestamp on a page.

**Recommendation:** do not connect the repositories yet. Close API security and cursor issues first, then publish a versioned API contract and implement a dedicated MockEnv V4 connector/adapter. Keep existing Apex connectors stable for their existing test fixtures.

## 2. Route inventory and response contracts

All routes are under /api/v1/v4/source. The source router applies require_source_or_admin_read.

| Route | Response shape observed in code | SCC relevance | Contract status |
|---|---|---|---|
| GET /suppliers | {pagination:{total,limit,offset}, data:[...]} | Supplier headers | Partial |
| GET /suppliers/{id} | {supplier, legal_entities, certifications} | Supplier and supplier-side identity/certification | Partial |
| GET /contracts | Paged contract headers | Contract | Incomplete |
| GET /contracts/{id} | {contract, versions, amendments, events} | Contract/version/amendment | Incomplete |
| GET /purchase-orders | Paged PO headers | Purchase order | Partial |
| GET /purchase-orders/{id} | {purchase_order, lines} | PO and PO lines | Closest current match |
| GET /goods-receipts | Paged GRN headers only | Goods receipt | Incomplete |
| GET /service-entries | Paged service-entry headers only | Service entry sheet | Incomplete |
| GET /invoices | Paged invoice headers | Supplier invoice | Partial |
| GET /invoices/{id} | {invoice, lines, holds, payments} | Invoice, lines and payment refs | Partial |
| GET /credit-entitlements | Paged entitlement rows | Recovery/credit context | Partial |
| GET /fx-rates | Paged FX rate rows | FX reference data | No direct SCC entity |
| GET /work-orders | Paged maintenance work-order headers | Possible service work-order source | Semantically unsafe without classification |
| GET /inspections | Paged inspection headers | Quality inspection | Incomplete |
| GET /tariff-measures | Paged tariff rows | Trade extension | No direct SCC entity |
| GET /screening-matches | Paged match rows | Risk extension | No direct SCC entity |
| GET /messages | Paged communication-message rows | Email message | Partial |
| GET /documents | Paged document metadata | Document | Partial |
| GET /documents/{id}/download | Binary file with X-Content-SHA256 | Evidence retrieval | Security remediation required |
| GET /changes | {cursor,count,data} | Incremental change detection | Defective cursor semantics |

The list wrapper is pagination plus data, not the items/cursor shape used by older synthetic connectors. Detail endpoints return named aggregate objects rather than one flat record.

The route functions have no explicit Pydantic response models. The API therefore lacks a strongly versioned, machine-checked response schema at the FastAPI boundary. The serializer converts non-JSON-native values to strings; consumer handling must be explicit for UUID, date/time and decimal values.

## 3. SCC connector and normalizer compatibility

### 3.1 Existing connector expectations

SCC's BaseSourceConnector REST helper:
- requests limit and optional cursor / updated_since;
- reads items or data;
- reads record IDs from connector-specific id_field;
- expects next_cursor and/or has_more.

The four existing connectors point at these legacy paths:

| Connector | Existing paths |
|---|---|
| Apex ERP | /api/v1/suppliers, purchase-orders, goods-receipts, invoices, credit-debit-notes, payments |
| Apex DMS | /api/v1/contracts, amendments, contract-versions, documents |
| Apex QMS | /api/v1/inspections, defects, ncrs, capas, quality-certificates |
| Apex Mail | /api/v1/threads, messages, attachments |

Those routes are not the MockEnv V4 routes. Existing connectors are also registered without an HTTP client by the default registry, so they are not configured for remote calls by default.

### 3.2 Payload field-name mismatch

Current SCC normalizers consume camelCase business keys, while MockEnv V4 returns snake_case database columns.

| SCC entity | Representative normalizer keys | MockEnv V4 response fields |
|---|---|---|
| SUPPLIER | supplierCode, externalVendorId and supplier identity fields | supplier_number, legal_name, lifecycle_status, source_record_key |
| PURCHASE_ORDER | poNumber, currency, orderDate, orderCategory, lines | po_number, currency, order_date, status; detail includes lines with SQL column names |
| GOODS_RECEIPT | grnNumber, receiptDate, externalPlantId, lines | receipt_no, received_at, receiving_site_id; no line/detail endpoint |
| QUALITY_INSPECTION | inspectionLotNumber, inspectionDate, disposition, quantities and GRN references | inspection_no, inspected_at, result, receipt_line_id; no measurement child payload |
| NCR | ncrNumber, ncrStatus, severity, defectCategory and parent references | No NCR source route |
| SUPPLIER_INVOICE | invoiceNumber, invoiceDate, dueDate, sourceSubtotalAmount, sourceTaxAmount, sourceTotalAmount, lines | invoice_no, invoice_date, due_date and amount columns; detail includes lines, holds and payments |
| PAYMENT_REFERENCE | paymentRef, paidAmount, paymentDate, paymentStatus | Payment rows embedded in invoice detail; no standalone payment route |
| EMAIL_MESSAGE | sentAt, externalThreadId, senderAddress, recipientAddresses, bodyText | sent_received_at, thread_id, sender, recipients, body_ref |
| DOCUMENT | documentCode, fileName, sha256Digest, mimeType, storageKey | logical_document_key, title, sha256, media_type, storage_ref |

The adapter must transform field names and semantics, not merely rename endpoints. Source record IDs and business keys must be preserved independently. A MockEnv database UUID is a source ID, not an SCC canonical UUID.

### 3.3 Entity coverage

Current SCC normalizer dispatch includes supplier, PO, GRN, quality inspection, NCR, supplier invoice, payment reference, email, document and eight service-assurance types. The MockEnv V4 source API does not expose dedicated routes for NCR, credit/debit note detail, service rate cards, SLA definitions, service milestones, timesheets, incidents or SLA measurements. Contract ingestion types are also absent from SCC's current normalizer dispatch.

## 4. Pagination and incremental sync findings

### P25-01 — offset pagination cannot be consumed by the existing connector

**Severity: High — integration blocker.**

MockEnv list responses contain pagination.total, limit, offset and data. They do not contain next_cursor or has_more. SCC's base connector sends cursor, not offset; it will not request subsequent pages from this API contract.

**Required:** publish a stable cursor contract (preferred) or implement an adapter-owned offset iterator with stable ordering, snapshot/watermark semantics and explicit termination. Add deterministic unique tie-breakers to every list ordering. Offset-only pagination over a changing dataset is not a safe incremental-sync contract.

### P25-02 — /changes cursor can skip same-timestamp events

**Severity: Critical — lossless sync blocker.**

The query orders by occurred_at ASC, id ASC, but filters only occurred_at > cursor and returns only the last row's occurred_at. If a page ends in the middle of multiple rows with the same timestamp, the next request excludes the remaining rows at that timestamp.

**Required:** use a compound cursor (occurred_at,id) with predicate:
occurred_at > :ts OR (occurred_at = :ts AND id > :id),
ordered by the same tuple; encode it as an opaque cursor. Include deletion/tombstone semantics and source entity version. Add tests with more same-timestamp rows than the page limit, replay, empty page and late-arriving events.

### P25-03 — source audit events are not proven to be a complete domain change feed

**Severity: High.**

The endpoint reads platform.audit_events. The inspected code does not establish that every mutation across all 149 tables emits a corresponding audit row with before/after version, deletion marker and stable source entity key. Do not assume this table is complete CDC without proving coverage in the event engine and generator.

**Required:** define event coverage for every exposed entity, including update, delete, void, supersession and late-arriving child behaviour.

## 5. Security and tenant isolation findings

### P25-04 — tenant header is not bound to authenticated principal

**Severity: Critical — multi-tenant security blocker.**

The source API accepts X-Tenant-Id directly from the request and sets app.current_tenant_id to that value before querying. Authentication identifies only source or admin based on a shared bearer key; the inspected dependency does not bind that key to a specific tenant. The read-only scc_app role and RLS policy then restrict rows to the tenant value supplied by the caller — but that does not establish that the caller is entitled to that tenant.

A caller holding a valid source key can therefore request another tenant ID if it is known or discoverable. A fake/nonexistent tenant test returning zero rows does not prove cross-tenant isolation between two real tenants.

**Required:** bind API credentials to a tenant server-side (or validate the requested tenant against an authenticated tenant claim/allow-list), reject mismatches before setting RLS context, and add a two-real-tenant API integration test proving Tenant A credentials cannot read Tenant B even when the request supplies Tenant B's ID. Keep DB-level scc_app RLS as defence in depth.

### P25-05 — document path containment uses string-prefix comparison

**Severity: High — document retrieval security blocker.**

The download route resolves storage_root, allowed_base and target, then checks str(target).startswith(str(allowed_base)). A sibling path whose name begins with the allowed directory string can pass a string-prefix check even though it is not a descendant directory.

**Required:** use Path.relative_to(allowed_base) or an equivalent canonical commonpath check and reject paths outside the allowed base. Test sibling-prefix paths, .. traversal, symlinks and absolute storage references. Also compare the actual downloaded SHA-256 to the DB's expected sha256 before serving, or have the client independently verify the response hash against metadata.

### P25-06 — runtime role verification is incomplete at API boundary

**Severity: High — security verification gap.**

The code constructs the source engine from the scc_app connection URL, and the DDL configures scc_app as non-superuser, NOBYPASSRLS, SELECT-only. The existing exit test directly checks role flags and a fake tenant's zero rows through a DB connection. It does not demonstrate API-level separation across two real tenants or prove that the API request's tenant identity is credential-bound.

**Required:** add API integration assertions for current_user='scc_app', SELECT-only privilege, two-tenant isolation, source-token access, admin-token read access, no write route access and storage access isolation.

## 6. Response contract gaps and deterministic behaviour

- No explicit response-model/schema version is attached to the V4 source route responses.
- Several detail routes use SELECT *, so adding/removing columns can silently alter payloads.
- Several list routes order by non-unique columns without an ID tie-breaker (for example goods receipts by received time, work orders by scheduled date, inspections by inspected time, screening matches by score, messages by sent/received time). Offset paging can then produce unstable boundaries.
- Invoice detail embeds payments, while no independent payments endpoint exists. Payment replay/updates cannot be independently checkpointed.
- Goods receipt and service-entry endpoints have no detail route for line-level payloads.
- Inspection measurements, NCRs, supplier contacts/sites/capabilities, contract terms/lines/scopes, credit applications/recovery events and message attachments are not available from current route projections.
- The source serializer converts Decimal/date/time/UUID values to strings. This is acceptable only with explicit schema contracts and typed parsing in the adapter.

## 7. Recommended API contract v1.1

Before connector implementation, MockEnv should publish and test:

1. A versioned response envelope: schema_version, data, next_cursor, has_more, watermark_utc and documented error shape.
2. Stable keyset cursors for all list endpoints; cursor includes unique tie-breaker and a consistent snapshot/watermark.
3. Tenant-bound API credentials; no caller-selected tenant without an authorised binding.
4. Typed response models for each route, with no accidental SELECT * exposure.
5. Detail endpoints for GRN lines, service-entry lines, inspection measurements, contract terms/lines/scopes, NCRs and credit/debit notes.
6. Document download canonical-path enforcement and expected-hash verification.
7. Domain change events with source entity, source record key, source version, event type, occurred/updated timestamp and deletion/tombstone marker.
8. Explicit semantics for status transitions, supersession, duplicate/out-of-order updates and late-arriving children.

## 8. SCC integration design after API remediation

Implement a new MockEnvV4Connector rather than modifying the four Apex connectors. It should:
- use the V4 base path and source auth;
- translate MockEnv response envelopes and payload fields to SCC's SourceRecordEnvelope;
- map source tenant ID to SCC organization ID using an explicit configuration/identity registry;
- use source stable record keys and version values for idempotency;
- preserve original raw payload and source IDs;
- convert monetary/quantity values using decimal-safe parsing;
- retrieve document bytes through the secure file client and verify expected SHA-256;
- emit only entity types supported by SCC normalizers until contract/domain normalizers are separately designed;
- quarantine missing/ambiguous parent references instead of guessing.

Do not access the MockEnv database directly from SCC. Do not allow MockEnv to calculate SCC obligations, findings, financial exposure or recovery decisions.

## 9. Existing MockEnv test coverage reviewed

The MockEnv Round 2 exit test checks source API authentication, one supplier list count, service-entry and changes endpoint status, document listing/download and file hash, as well as direct SQL role flags and fake-tenant RLS behaviour. It is useful baseline coverage.

It does not currently prove:
- all 20 route response schemas and all detail child collections;
- full-page pagination and concurrent mutation behaviour;
- same-timestamp change cursor correctness;
- two-real-tenant API credential isolation;
- sibling-prefix document path traversal rejection;
- contract-to-SCC payload compatibility;
- source event completeness across all domain mutations.

This was source-code/test inspection only. The tests were not executed in this review.

## 10. Exit decision

**Task 25 static contract review: ACCEPT WITH CRITICAL REMEDIATION REQUIRED.**

The current source API should not be connected to SCC yet. P25-02 and P25-04 are critical blockers; P25-01 and P25-05 are high-priority blockers. P25-03 and P25-06 also require evidence before the source API can be approved for multi-tenant integration.

### Next gated work

**Task 25A — MockEnv V4 API security and cursor remediation design** should define the exact code changes and regression tests for:
- tenant-bound source credentials and two-tenant API isolation;
- compound change cursor and complete domain event semantics;
- canonical document path containment and expected checksum validation;
- stable list ordering and versioned typed response schemas.

No implementation is authorised by this review. Both repositories remain unchanged by Task 25.
