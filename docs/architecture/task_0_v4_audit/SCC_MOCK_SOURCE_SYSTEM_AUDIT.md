# SCC Mock Source System Audit (Audit B)

**Audit Mode:** Strictly Read-Only  
**Scope:** `ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail`, and `Source Systems Lab` under `sources/` + `applications/synthetic-data-factory/` + `data/manufacturing_demo/`  
**Reuse Verdict:** **REUSE AS-IS — DO NOT REBUILD.** All 4 source providers and the Lab are independently implemented, tested, seeded, and verified operational.

---

## 1. Shared Runtime & Architecture (`sources/shared/`)

All four synthetic source systems share a clean, isolated runtime package (`sources/shared/`):
- **Framework:** FastAPI + SQLAlchemy 2 (`SourceDatabase`) supporting **both** PostgreSQL 16 (via `docker-compose.yml`, 4 separate DB containers `apex_erp`, `apex_dms`, `apex_qms`, `apex_mail`) and lightweight local SQLite (for zero-overhead local demos).
- **Authentication & Tenant Isolation (`sources/shared/auth.py`):** Mandatory `X-API-Key` header (unique per source system, constant-time comparison) + mandatory `X-Tenant-ID` header validated against `ALLOWED_TENANTS` (`org-helios-mfg-001`). Zero unauthenticated business endpoints.
- **Pagination (`sources/shared/pagination.py`):** Standardized `page` / `page_size` and cursor-based incremental sync (`GET /api/v1/sync/events?cursor=...&limit=...`).
- **Document Serving (`sources/shared/storage.py`):** Path-traversal-protected file downloads with SHA-256 checksums and original MIME types directly from `data/manufacturing_demo/<source>/`.
- **Dataset Provenance:** Generated deterministically (seed `20260101`) by `applications/synthetic-data-factory/` covering 1 buyer (**Helios Precision Manufacturing Corp.**), 5 suppliers, 11 linked scenarios (`SCN-01` through `SCN-11`), and **129 original files** (54 PDF, 2 DOCX, 21 EML, 21 HTML, 20 JSON, 8 CSV, 3 XLSX).

---

## 2. System-by-System Audit

### 2.1 ApexERP (`sources/apex_erp/app/`, Port `8101`, DB `apex_erp`)
- **Purpose:** Authoritative mock ERP owning suppliers, POs, PO lines, GRNs, invoices, credit/debit notes, payments, and ERP documents.
- **Endpoints (13 routes):**
  - `GET /health`, `GET /api/v1/metadata`
  - `GET /api/v1/suppliers`, `GET /api/v1/suppliers/{supplier_id}`
  - `GET /api/v1/purchase-orders`, `GET /api/v1/purchase-orders/{po_id}`
  - `GET /api/v1/goods-receipts`
  - `GET /api/v1/invoices`, `GET /api/v1/invoices/{invoice_id}` *(includes credit & debit notes)*
  - `GET /api/v1/payments`
  - `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}/download`
  - `GET /api/v1/sync/events` *(cursor-based incremental feed)*
- **Seeded Data:** 5 suppliers, 11 POs, 11 GRNs, 14 invoices/credit/debit notes, 3 payments, 31 documents, 44 sync events.
- **Webhooks:** Not implemented (pull-based cursor sync only).
- **Status:** Implemented, tested, and verified operational.
- **Known Gaps vs v4:** Single-tier `supplier` (no `supplier_legal_entity` / `supplier_site` split yet); no `service_entries` or `purchase_requisitions` endpoint; no outbound webhook push.

### 2.2 ApexDMS (`sources/apex_dms/app/`, Port `8102`, DB `apex_dms`)
- **Purpose:** Authoritative mock DMS/CLM owning supplier contracts, amendments, contract versions, signed PDFs/DOCX, delivery notes, and supporting documents.
- **Endpoints (10 routes):**
  - `GET /health`, `GET /api/v1/metadata`
  - `GET /api/v1/contracts`, `GET /api/v1/contracts/{contract_id}`, `GET /api/v1/contracts/{contract_id}/versions`
  - `GET /api/v1/amendments`
  - `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}`, `GET /api/v1/documents/{document_id}/download`
  - `GET /api/v1/sync/events`
- **Seeded Data:** 6 contracts, 2 amendments (`AMD-2026-001` executed + `AMD-2026-DRAFT-004` unsigned draft), 7 contract versions, 14 documents, 22 sync events.
- **Status:** Implemented, tested, and verified operational.
- **Known Gaps vs v4:** No `contract_parties` / `contract_scopes` / structured `amendment_changes` sub-endpoints; no outbound webhook push.

### 2.3 ApexQMS (`sources/apex_qms/app/`, Port `8103`, DB `apex_qms`)
- **Purpose:** Authoritative mock QMS owning quality inspections, defects, NCRs, CAPAs, quality certificates, and inspection reports.
- **Endpoints (11 routes):**
  - `GET /health`, `GET /api/v1/metadata`
  - `GET /api/v1/inspections`, `GET /api/v1/inspections/{inspection_id}`
  - `GET /api/v1/defects`, `GET /api/v1/ncrs`, `GET /api/v1/capa`, `GET /api/v1/certificates`
  - `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}/download`
  - `GET /api/v1/sync/events`
- **Seeded Data:** 10 inspections, 3 defects, 3 NCRs, 3 CAPAs, 10 certificates, 17 documents, 16 sync events.
- **Status:** Implemented, tested, and verified operational.
- **Known Gaps vs v4:** No `inspection_measurements` (characteristic tolerances), no `warranty_claims` / `replacement_requests` endpoints (Scenario `G02`).

### 2.4 ApexMail (`sources/apex_mail/app/`, Port `8104`, DB `apex_mail`)
- **Purpose:** Authoritative mock Email system owning supplier threads, messages, EML/HTML bodies, and attachments.
- **Endpoints (11 routes):**
  - `GET /health`, `GET /api/v1/metadata`
  - `GET /api/v1/threads`, `GET /api/v1/threads/{thread_id}`
  - `GET /api/v1/messages`, `GET /api/v1/messages/{message_id}`, `GET /api/v1/messages/{message_id}/eml`, `GET /api/v1/messages/{message_id}/html`
  - `GET /api/v1/attachments`, `GET /api/v1/attachments/{attachment_id}/download`
  - `GET /api/v1/sync/events`
- **Seeded Data:** 11 threads, 21 messages, 5 attachments, 21 sync events.
- **Status:** Implemented, tested, and verified operational.
- **Known Gaps vs v4:** Read-only (no `POST /api/v1/messages` outbound send endpoint for Capability 6 supplier clarification testing).

### 2.5 Source Systems Lab (`sources/lab/app/main.py`, Port `8100`)
- **Endpoints (3 routes):** `GET /health`, `GET /api/v1/lab/status`, `GET /` (read-only HTML dashboard).
- **Status:** Operational; live-probes all 4 providers, displays DB health, seed status, record counts, and 11-scenario manifest.

---

## 3. Existing Tests & Local Execution

- **Tests:** `sources/tests/test_source_providers.py` (provider CRUD, auth, downloads, sync cursors) + `sources/tests/test_api_contract_validation_p1t4.py` (Phase 1 Task 4 full contract validation) + `applications/synthetic-data-factory/tests/test_synthetic_data_factory.py`.
- **Docker Execution:** `docker compose up -d apex_erp_api apex_dms_api apex_qms_api apex_mail_api source_systems_lab` (requires `.env` populated from `sources/.env.sources.example`).
- **Local Python Execution:** Seed each provider via `python -m sources.<provider>.app.seed` and run `uvicorn sources.<provider>.app.main:get_app --factory --host 127.0.0.1 --port <8101..8104>`.

### Alignment with Reference Architecture v4 §5
Reference Architecture v4 explicitly affirms: *"ApexERP, ApexDMS, ApexQMS and ApexMail are fictional PoC source providers. Optional source adapters should cover EAM/CMMS, trade, sanctions and FX providers rather than pretending those records originate in the four synthetic systems."* Reusing all 4 providers without rebuilding them is 100% aligned with v4.
