# Task 2D.4.3 — Read-Only End-to-End Automation Readiness Audit

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, audited against uncommitted working tree post-Task 2D.4.2)
- **Task Type:** Strictly READ-ONLY repository readiness audit (zero source code, model, migration, database, frontend, configuration, or dependency changes)
- **Date:** 2026-12-17
- **Primary UX & Capability Benchmark:** Sirion (`https://www.sirion.ai/platform/`)

> **Capability Classification Legend**
> - `IMPLEMENTED AND VERIFIED` — Live FastAPI + PostgreSQL implementation exercised and backed by verified automated tests and/or live UI wiring.
> - `IMPLEMENTED BUT NOT INTEGRATED` — Built module or UI surface exists in code, but is disconnected from live end-to-end execution or left orphaned.
> - `SIMULATED / MOCK` — Exists solely in browser `localStorage`, hardcoded TypeScript arrays, or deterministic client-side simulation.
> - `PARTIALLY IMPLEMENTED` — Core subset works live, but critical automation, persistence, or wiring links remain incomplete.
> - `NOT IMPLEMENTED` — Absent from backend dependencies, routers, workers, and execution paths.

---

## 1. Executive Summary

**Overall Project Maturity:** SCC sits at an **asymmetric mid-foundation stage (~50–55% of full autonomous vision; ~80% of deterministic backend core engine readiness, ~15% of simulator-to-backend / document / agentic automation readiness)**.

Specifically:
1. **Deterministic Backend Core (`IMPLEMENTED AND VERIFIED`):** SCC has a hardened, 49-table multi-tenant PostgreSQL 16 + FastAPI backend (`79` registered routes across `11` routers), transaction-local RLS + composite FKs + append-only triggers, a durable Integration Gateway (`ingestion_events` → lease worker → normalizer → quarantine → replay), supplier identity/provenance foundation (`0006_supplier_foundation`), **20 Goods Assurance rules** (`2c3.v1`), and **61 Services Assurance rules** (`2d2b.v1`), all backed by **62 passing pytest suites**.
2. **Primary Critical Disconnection (`SIMULATED / MOCK` + `NOT IMPLEMENTED`):** The four interactive customer-system simulators (`/erp-simulator`, `/qms-simulator`, `/email-simulator`, `/document-simulator`) run **100% inside the browser React bundle** using browser `localStorage` (`sim_erp_state_v1`, `sim_qms_state_v1`, `sim_email_state_v1`, `sim_dms_state_v1`) and a client-side simulated event bus (`sim_n8n_event_bus_v1`). **None of the four simulators sends data into the FastAPI Integration Gateway (`POST /api/v1/integrations/events`).**
3. **Zero Unstructured / Document Intelligence (`NOT IMPLEMENTED`):** `backend/requirements.txt` contains zero PDF, DOCX, XLSX, OCR, chunking, vector, or LLM packages (`docling`, `pypdf`, `pytesseract`, `pgvector`, `langgraph`, `mcp`, `openai`/`google-genai` are all absent). `POST /api/v1/documents` stores **JSON metadata and digests only** — no binary file upload, byte storage, text extraction, or clause AI parsing exists on the backend.
4. **Zero Live Agentic AI (`NOT IMPLEMENTED` / `IMPLEMENTED BUT NOT INTEGRATED`):** In live mode, `/ai-assistant` (`ConversationalAiPage.tsx`) intentionally renders an unconnected empty state (`Agentic AI runtime not yet connected`). The 1,793-line deterministic client prototype (`aiMockEngine.ts`) and 1,288-line client correlation engine (`evidenceCorrelationEngine.ts`) are bypassed/unconnected on the live assistant page and rely on hardcoded mocks and browser simulator stores rather than FastAPI.
5. **Broken Loop After Deterministic Findings (`PARTIALLY IMPLEMENTED`):** Deterministic Goods and Services engines **do** operate on real canonical PostgreSQL data ingested via `POST /integrations/events` or `sync-fixtures`, and produce explainable findings, payable/hold breakdowns, and exposure. However:
   - Neither engine creates `AssuranceCase` drafts or triage notifications (`engine.py:15-16` explicitly forbids auto-case creation, and `POST /assurance/runs/{id}/open-case` referenced by frontend does not exist).
   - Scheduled source polling, webhooks, contract/amendment ingestion (`0007`), SLA escalation background jobs, exception triage APIs, supplier clarification email sending, and AP payment-hold write-backs are not yet implemented.

---

## 2. Current Architecture Diagram

```mermaid
flowchart TB
    subgraph Browser["Browser Client (React 19 + Vite @ :5173)"]
        direction TB
        subgraph Sims["4 Client-Side Simulators (localStorage ONLY — ZERO API Calls)"]
            ERP_UI["ErpSimulatorPage + erpStore (sim_erp_state_v1)"]
            QMS_UI["QmsSimulatorPage + qmsStore (sim_qms_state_v1)"]
            MAIL_UI["EmailSimulatorPage + emailStore (sim_email_state_v1)"]
            DMS_UI["DocumentSimulatorPage + documentStore (sim_dms_state_v1)"]
            BUS["n8nOrchestrationAdapter (sim_n8n_event_bus_v1)"]
            CSA["sccSourceAdapter + evidenceCorrelationEngine (Unwired / Prototype)"]
            AI_PROTO["aiMockEngine.ts (Orphaned from live UI)"]
            ERP_UI --> BUS
            QMS_UI --> BUS
            MAIL_UI --> BUS
            DMS_UI --> BUS
            BUS --> CSA
            CSA --> AI_PROTO
        end

        subgraph LiveUI["SCC Core SPA (API-Connected Screens)"]
            UI_GOODS["GoodsAssurancePage / ServicesAssurancePage / EvidenceCorrelationPage"]
            UI_INT["Settings (Sources / Mapping / Quarantine) & EventMonitoringPage"]
            UI_CORE["Suppliers / Contracts / Documents / Cases / Workflows / AuditTrail"]
            UI_AI["ConversationalAiPage (Empty State: Agentic runtime not connected)"]
            UI_BROKEN["Blocked Screens: ExceptionTriageTab, DocumentIngestionTab, CaseAiInvestigationTab (404s)"]
        end
    end

    subgraph Backend["FastAPI Backend (:8001, 11 Routers / 79 Routes — Pure Python + SQLAlchemy 2)"]
        GATE["Integrations API (/integrations/* — 24 routes)"]
        MFA["MockFixtureSourceAdapter (JSON Fixtures in Backend Repo)"]
        WORK["Worker + Normalizer + Identity Resolver + Quarantine"]
        GOODS_ENG["Goods Assurance Engine (20 Rules)"]
        SVC_ENG["Services Assurance Engine (61 Rules)"]
        CRUD["Suppliers, Contracts, Documents (Metadata Only), Cases (FSM), Workflows, Audit"]

        MFA --> GATE
        GATE --> WORK
        WORK --> GOODS_ENG
        WORK --> SVC_ENG
    end

    subgraph DB["PostgreSQL 16 (49 Tenant-Isolated RLS Tables)"]
        DB_MASTER["suppliers (0006), external_entity_mappings, external_master_mappings, contracts, contract_versions, obligations"]
        DB_INT["source_systems, ingestion_events (immutable), ingestion_batches, checkpoints, quarantined_records"]
        DB_OPS["purchase_orders, grns, quality_inspections, ncrs, invoices, payments, emails, documents (meta), correlation_links, service_* (9 tables)"]
        DB_GOV["assurance_runs, assurance_checks, assurance_cases, evidence_items, recovery_claims, approval_workflows, audit_logs"]
    end

    LiveUI -->|"REST / JWT (:8001/api/v1)"| Backend
    Backend -->|"Transaction-Local RLS (app.current_org_id)"| DB
```

---

## 3. Four Simulator Architecture and Data-Flow Assessments

### Critical Truth Check: Simulator Ownership & Persistence Boundary
**All four simulators live inside the same React TypeScript SPA** (`src/app/router.tsx:27-42`) as sibling routes (`/erp-simulator`, `/qms-simulator`, `/email-simulator`, `/document-simulator`) with zero backend processes, zero dedicated databases, and **zero HTTP/API calls to FastAPI** (verified: `apiRequest`, `fetch`, and `integrationsApi` appear **0 times** across all 8 simulator store and page files).

Each simulator persists exclusively to **browser `localStorage`**, seeds itself from static `src/mocks/manufacturingData.ts`, and emits simulated events only into the browser `localStorage`-backed `n8nEventBus` (`src/integrations/n8nOrchestrationAdapter.ts`). **Critically, no live SCC page reads those simulator events to populate PostgreSQL**, so data edited in any simulator never reaches PostgreSQL or the FastAPI Assurance Engines!

### Current Simulator-to-SCC Data Flow Diagram

```mermaid
flowchart LR
    MOCK["src/mocks/manufacturingData.ts (Static TS Seed)"]
    S1["ERP Store (localStorage: sim_erp_state_v1)"]
    S2["QMS Store (localStorage: sim_qms_state_v1)"]
    S3["Email Store (localStorage: sim_email_state_v1)"]
    S4["Document Store (localStorage: sim_dms_state_v1)"]
    N8N["Client n8nEventBus (localStorage: sim_n8n_event_bus_v1)"]
    ADAPT["sccSourceAdapter.ts (Client-only read consumer)"]
    DEAD_END["NO HTTP BRIDGE TO POST /api/v1/integrations/events"]

    FX["Backend JSON Fixtures (manufacturing_scenarios.json & services_scenarios.json)"]
    API["FastAPI POST /sources/{id}/sync-fixtures & POST /events"]
    PG[("Canonical PostgreSQL Tables")]

    MOCK --> S1 & S2 & S3 & S4
    S1 & S2 & S3 & S4 -->|"publishFromSource()"| N8N
    N8N --> ADAPT
    ADAPT -.->|"Missing Simulator Bridge!"| DEAD_END

    FX -->|"Explicit API Sync Trigger"| API
    API --> PG
```

### 3.1 ERP Simulator (`src/simulators/erp/erpStore.ts`, `ErpSimulatorPage.tsx`) — `SIMULATED / MOCK`
- **Coverage:** POs (`ErpPurchaseOrder`), multi-GRN goods receipts (`ErpGoodsReceipt`), ERP-mirrored quality records (`ErpQualityRecord`), invoices (`ErpInvoice`), payments (`ErpPayment`), ledger transactions (`ErpTransactionEntry`), and hardcoded `ERP_MATERIAL_MASTER`. Note: suppliers are read directly from `INITIAL_SUPPLIERS` in `manufacturingData.ts` — there is no independent ERP supplier CRUD table in `erpStore.ts`.
- **Storage & Interface:** `sim_erp_state_v1` in `localStorage`. `ErpSimulatorPage.tsx` calls only `erpSimulatorStore` methods. Emits client events `Purchase Order Created`, `Invoice Submitted`, `Payment Processed` via `n8nEventBus.publishFromSource()`.
- **Discrepancy vs Live Backend:** UI simulator POs are `['PO-2026-44120', 'PO-2026-44812', 'PO-2026-44962', 'PO-2026-45108']`, whereas FastAPI seeds **0 POs, 0 GRNs, and 0 Invoices** (`backend/app/seed.py`) until `sync-fixtures` is triggered explicitly on `manufacturing_scenarios.json` or `services_scenarios.json`.

### 3.2 QMS Simulator (`src/simulators/qms/qmsStore.ts`, `QmsSimulatorPage.tsx`) — `SIMULATED / MOCK`
- **Coverage:** Inspection lots (`QmsInspectionLot`), Non-Conformance Reports (`QmsNcrRecord`), and lab certificates (`QmsCertificate`).
- **Storage & Interface:** `sim_qms_state_v1` in `localStorage`. Emits client events `Quality Inspection Failed` and `Goods Receipt Recorded` into `n8nEventBus`.
- **Limitations:** Cannot post `QUALITY_INSPECTION` or `NCR` event envelopes to FastAPI; certificate records lack binary PDF/scan storage.

### 3.3 Email Simulator (`src/simulators/email/emailStore.ts`, `EmailSimulatorPage.tsx`) — `SIMULATED / MOCK`
- **Coverage:** Simulated supplier inboxes, threaded messages (`SimulatedEmail.thread`), flags, `evidenceRelation` (`Contradicts Contract` etc.), and mock `attachments` with hardcoded `extractedSummary`.
- **Storage & Interface:** `sim_email_state_v1` in `localStorage`. Publishes `Supplier Email Received` to `n8nEventBus`.
- **Limitations:** Zero IMAP/SMTP/Graph integration; attachments are JSON stubs (no real MIME parsing or uploaded bytes); clicking ingest-to-SCC calls in `enterpriseService.routeEmailAttachmentToIngestion` points to `POST /api/v1/integrations/emails/{emailId}/ingest` (`enterpriseService.ts:122`), which **does not exist** on FastAPI.

### 3.4 Document Simulator (`src/simulators/documents/documentStore.ts`, `DocumentSimulatorPage.tsx`) — `SIMULATED / MOCK`
- **Coverage:** Document library records (`DmsDocumentRecord`) across `contracts`, `invoices`, `quality-certs`, `shipping-grns`, `amendments`, version strings (`v1.0`, `v2.0`), status (`Published`, `Superseded`, `Draft`), and static `sha256Preview` + `summary` strings.
- **Storage & Interface:** `sim_dms_state_v1` in `localStorage`. Publishes `Document Published` / `Document Revised` to `n8nEventBus`.
- **Limitations:** No binary blob storage, no real SHA-256 hashing of file bytes, no PDF/DOCX/OCR extraction, no SharePoint/CMIS API.

### Data Origin Taxonomy Comparison

| Dimension | 1. Simulator UI Display | 2. Browser `localStorage` | 3. Backend Test / Sync Fixtures | 4. Canonical PostgreSQL |
|---|---|---|---|---|
| **Physical Location** | React components (`*SimulatorPage.tsx`) | Browser `sim_*_v1` keys | `manufacturing_scenarios.json` & `services_scenarios.json` | PostgreSQL 16 (`supplier_contract_control`) |
| **Authority** | Demo visualization only | Mutable client browser state | Deterministic test & demo sync payload | **Authoritative SCC System of Record** |
| **Tenant RLS Protected?** | No | No | N/A (flat JSON) | **Yes** (`app.current_org_id` tx-local RLS) |
| **Visible to Assurance Engines?** | **No** | **No** | After `sync-fixtures` / intake+worker | **Yes** (100% read by Goods & Services engines) |

---

## 4. Structured Ingestion Assessment

`SUPPORTED_ENTITY_TYPES` (`backend/app/modules/integrations/schemas.py:16-38`) defines **18 canonical backend entity types**, backed by `normalizer.py` (1,910 lines) and `services_normalizer.py` (1,570 lines).

| Structured Entity | Canonical Backend Status | Supporting Implementation Evidence | Gaps Preventing Full Automation |
|---|---|---|---|
| **Supplier Masters** | `PARTIALLY IMPLEMENTED` | Task 2D.4.2 added `0006_supplier_foundation` provenance columns, nullable minimal fields, `resolve_supplier_id()` `verified+ACTIVE` check, D-1 candidate discovery, D-3 stale handling, D-6 field ownership on `SUPPLIER_REF`. | **`SUPPLIER` entity type is not in `SUPPORTED_ENTITY_TYPES` yet.** `_persist_supplier_ref` requires supplier `code` to already exist; no automated creation of net-new `SUPPLIER` records or `PATCH /suppliers/{id}` yet (planned for 2D.4.3/2D.4.4). |
| **Supplier & Contract References** | `PARTIALLY IMPLEMENTED` | `SUPPLIER_REF` and `MASTER_MAPPING` (`CONTRACT`, `PLANT`, `LEGAL_ENTITY`, `MATERIAL_SKU`, `SERVICE_CODE`) ingest via `normalizer.py:355-509`. | No `PATCH`/`DELETE` mapping API; `resolve_quarantined_record` does not auto-create `ExternalMasterMapping` when resolving a contract. |
| **Purchase Orders & PO Lines** | `IMPLEMENTED AND VERIFIED` | `PURCHASE_ORDER` (`normalizer.py:511+`) normalizes currency (ISO-4217), UOM, supplier/contract/plant mappings, lines (`PurchaseOrderLine`), `source_updated_at`. | **Lacks D-3 stale-update timestamp guard** on PO/line upserts (unconditionally overwrites `source_updated_at`). |
| **Goods Receipts (Multi-GRN)** | `IMPLEMENTED AND VERIFIED` | `GOODS_RECEIPT` (`normalizer.py:700+`) enforces `purchase_order_id NOT NULL` (out-of-order quarantines `MISSING_PARENT` for replay) and supports partial/multiple GRNs. | Lacks D-3 stale-update guard; no automated ERP polling feed. |
| **Quality Inspections & NCRs** | `IMPLEMENTED AND VERIFIED` | `QUALITY_INSPECTION` & `NCR` (`normalizer.py:860-1115`) link GRNs, accepted/rejected quantities, re-inspections, defects. | Re-inspection lineage supported in engine; no live push from QMS simulator. |
| **Invoices, Credit & Debit Notes** | `IMPLEMENTED AND VERIFIED` | `SUPPLIER_INVOICE` (`normalizer.py:1120-1654`) normalizes Goods/Services/Mixed lines, preserves `source_*` & `signed_*` amounts (Decimal `NUMERIC(18,4)`), ISO-4217, UOM conversion, `duplicate_fingerprint`. | Lacks D-3 stale-update guard; AP hold/block status not pushed back to ERP. |
| **Payments** | `IMPLEMENTED AND VERIFIED` | `PAYMENT_REFERENCE` (`normalizer.py:1657-1725`) persists paid amounts, method, status, invoice linkage. | No scheduled ERP payment reconciliation feed. |
| **Services Operational Masters & Txns** | `IMPLEMENTED AND VERIFIED` | `SERVICE_RATE_CARD`, `SERVICE_SLA_DEFINITION`, `SERVICE_WORK_ORDER`, `SERVICE_ENTRY_SHEET`, `SERVICE_MILESTONE`, `SERVICE_TIMESHEET`, `SERVICE_INCIDENT`, `SERVICE_SLA_MEASUREMENT` (`services_normalizer.py`). | No CMMS/ITSM live connector; relies on fixture sync or direct `POST /events`. |
| **Contracts & Amendments** | `NOT IMPLEMENTED` | Only manual `POST /api/v1/contracts` exists (`contracts.py:167`). | `CONTRACT` and `CONTRACT_AMENDMENT` absent from `SUPPORTED_ENTITY_TYPES`; Migration `0007` not started. |

---

## 5. Unstructured Ingestion Assessment

| Document / Artifact Type | Classification | What Actually Exists | What Is Missing (Real Intelligence) |
|---|---|---|---|
| **PDF Contracts & Amendments** | `NOT IMPLEMENTED` | `POST /api/v1/documents` (`documents.py:79-178`) and `DOCUMENT` ingestion event (`normalizer.py:1834-1910`) save **metadata strings only** (`file_name`, `sha256_digest`, `storage_key`, hardcoded `verification_state="Pending Extraction"`). | No multipart binary upload, no object store (S3/MinIO/disk), no PDF parser (`pypdf`/`pdfplumber`/`Docling`), no OCR, no page/clause provenance, no chunking, no embeddings/`pgvector`, no retrieval. |
| **Contract Clause Extraction UI** | `IMPLEMENTED BUT NOT INTEGRATED` | `ContractDetailPage.tsx:84-105` calls `POST /contracts/{id}/extract-clauses`; `DocumentIngestionTab.tsx` calls `GET/POST /documents/ingestion-queue`. | **None of those endpoints exist on FastAPI** — calling them returns `404 Not Found`. |
| **DOCX Documents** | `NOT IMPLEMENTED` | Same metadata-only `Document` row; DMS simulator displays mock cards. | Zero `python-docx` parsing, clause diffing, or redline extraction. |
| **XLSX Spreadsheets & CSV Bulk** | `IMPLEMENTED BUT NOT INTEGRATED` | `ExcelImportDialog.tsx:117` calls `POST /api/v1/documents/excel-import`. | **Endpoint does not exist on FastAPI**; `openpyxl`/`pandas`/CSV ingestion runtime is absent from `backend/requirements.txt`. |
| **Supplier Email Messages** | `PARTIALLY IMPLEMENTED` | Backend normalizes `EMAIL_MESSAGE` (`normalizer.py:1727-1805`) into `supplier_email_messages` (subject, `body_preview`, `body_text`, `evidence_relation`), and Goods/Services engines inspect `evidence_relation == 'CONTRADICTS_CONTRACT'`. | `evidence_relation` must be pre-supplied in JSON payload (no NLP/LLM classification of free-form email text!); no Graph/IMAP/SMTP connector; `EmailSimulator` stores emails only in `localStorage`. |
| **Email Attachments** | `PARTIALLY IMPLEMENTED` | Normalizer inserts `EmailAttachment` metadata rows (`ingestion_status='DISCOVERED'`, `normalizer.py:1807-1830`). | Attachment binary fetching, MIME unpacking, OCR, and content indexing are not implemented; `POST /integrations/emails/{id}/ingest` in `enterpriseService.ts:122` returns `404`. |
| **Quality Certificates, Delivery Notes & Inspection Reports** | `NOT IMPLEMENTED` (Content) | Metadata link via `Document` (`document_code`, `category`) or string ref (`quality_certificate_ref` on QMS inspection). | Zero automated PDF/scan reading or extraction of heat numbers, lot specs, tolerances, or signed delivery quantities from attached PDFs. |

---

## 6. Integration Gateway Assessment

The backend Integration Gateway (`backend/app/api/v1/integrations.py`, 24 endpoints, `backend/app/modules/integrations/`) is a **solid, production-pattern foundation** for event intake and processing, with clear gaps in *live ingestion transport* and *master-data coverage*:

| Gateway Capability | Status | File-Level Evidence |
|---|---|---|
| **Event Intake & Immutability** | `IMPLEMENTED AND VERIFIED` | `POST /integrations/events` (`intake.py`), envelope schema v1.0, 2 MB cap, SHA-256 verification, `db.begin_nested()` concurrent duplicate protection (`200 DUPLICATE`), payload conflict detection (`409 SOURCE_EVENT_CONFLICT` + quarantine), PostgreSQL trigger `trg_ingestion_events_immutable`. |
| **Worker Queue, Lease & Backoff Retries** | `IMPLEMENTED AND VERIFIED` | `POST /integrations/worker/process` (`worker.py`), tenant-scoped claiming with lease timeout, bounded exponential backoff (`MAX_RETRIES=5`), dead-letter to `quarantined_records` (`MAX_RETRIES_EXCEEDED`), sync checkpoints (`SourceSyncCheckpoint`), `IngestionBatch` metrics. *(In-process synchronous HTTP trigger or callable Python worker — no Redis/Celery daemon scheduler.)* |
| **Quarantine & Bounded Replay** | `IMPLEMENTED AND VERIFIED` | `quarantine.py`, `GET /quarantine`, `POST .../resolve` (`MAP_PENDING_REPLAY` / `SUPPRESS`), `POST /quarantine/replay` (up to 100 records; auto-replays `MISSING_PARENT` & `MAX_RETRIES_EXCEEDED`). *(Gap: does not auto-create `ExternalMasterMapping` when resolving a contract.)* |
| **Supplier Identity & Mapping Lifecycle** | `IMPLEMENTED AND VERIFIED` (for existing suppliers) | Task 2D.4.2 hardened `resolve_supplier_id()` (`verified=True` & `mapping_status='ACTIVE'`), added D-1 candidate discovery, D-3 `STALE_UPDATE_IGNORED`, D-5/D-6 field ownership, mapping verification SoD (`supplier_foundation.py`). *(Gap: net-new `SUPPLIER` creation and `PATCH /mappings/{id}` REST routes still missing.)* |
| **Source Adapter Protocol & Registry** | `PARTIALLY IMPLEMENTED` | `SourceAdapter` protocol cleanly defined (`adapter.py`), but `MockFixtureSourceAdapter()` is **hardcoded directly** in `registry.py:496` and `worker.py:519`. No adapter registry and no SAP/Oracle/Workday/Graph/SharePoint adapters exist. |
| **Signed Webhooks & Automated Polling** | `NOT IMPLEMENTED` | `SourceSystem.integration_mode` allows `WEBHOOK` / `POLLING`, and `adapter.py` declares `supports_webhooks`, but **zero webhook receiver routes, zero HMAC signature verification, and zero background polling scheduler exist**. |
| **UI Integration Gateway Visibility** | `IMPLEMENTED AND VERIFIED` | Task 2D.3.7 connected `EventMonitoringPage`, `DataSourcesIntegrationsTab`, `DataMappingQualityTab` to the live 24 backend routes (sources, worker trigger, fixture sync, master mappings, quarantine resolve/replay, event retry). |

---

## 7. Supplier and Contract Intelligence Assessment

- **Supplier Registry & Provenance (`PARTIALLY IMPLEMENTED`):**
  - PostgreSQL `suppliers` table (`entities.py:196+`) now has full Task 2D.4.2 provenance (`record_origin`, `source_system_id`, `external_record_id`, `external_version`, `source_updated_at`, `last_synced_at`, `sync_status`, `identity_verification_status`, `candidate_review_status`, `normalized_name`) and relaxed nullability on 8 optional ERP columns.
  - Live API routes (`suppliers.py`): `GET /suppliers`, `POST /suppliers` (manual onboarding), `GET /suppliers/{id}`, `GET/POST /integrations/mappings`.
  - **Missing:** `SUPPLIER` ingestion event normalization (auto-create + candidate quarantine), `PATCH /suppliers/{id}`, candidate-review/mapping-verification REST endpoints (`/suppliers/{id}/candidates`, `/integrations/mappings/{id}/verify`), bulk CSV import, and integration-first UI (`SuppliersPage.tsx:157` still leads with manual `Onboard Supplier`). Note `suppliers.py` also still serializes spend/exposure via Python `float(...)` (`106-110`) and returns empty stub arrays on detail for `exceptions`/`goodsReceipts`/`workOrders`.
- **Contract Registry & Intelligence (`PARTIALLY IMPLEMENTED`):**
  - Live CRUD: `GET /contracts`, `POST /contracts` (hardcodes `currency="USD"`, creates baseline `v1.0 BASE` `ContractVersion`), `GET /contracts/{id}`, `POST /contracts/{id}/obligations/{oid}/verify` (human verification gate).
  - Contracts currently act as manually seeded containers with mutable `price_schedule` and `sla_terms` JSONB columns and `Obligation` rows (`DRAFT_AI_EXTRACTED` vs `VERIFIED_ACTIVE`).
  - **Missing:** External contract ingestion (`CONTRACT` / `CONTRACT_AMENDMENT`), AI extraction of obligations/penalties/clauses from PDFs/DOCX, `PATCH /contracts/{id}`, bulk contract import, and 4 verified DTO bugs in `ContractDetailPage.tsx:312-353` (`versionNumber` vs `version`, `changeSummary` vs `summary`, unguarded `modifiedClauses.map(...)`, negative deltas labeled `$0`).

---

## 8. Contract Versioning and Obligation Intelligence Gaps

Audited against `entities.py:301-448`, `services.py:185,356`, `contracts.py:335-384`, and `ContractDetailPage.tsx:312-353` (confirming Migration `0007` has **not** been implemented):

| Capability | Current Status | Evidence & Gap |
|---|---|---|
| **Contract Version Table Exists** | `PARTIALLY IMPLEMENTED` | `contract_versions` table exists (`entities.py`), auto-seeded with `v1.0` on manual creation (`contracts.py:241-254`) and queried in `GET /contracts/{id}`. |
| **Ordering & Current Version Pointer** | `NOT IMPLEMENTED` | No integer `sequence_number` (API sorts by `effective_from.desc()`), no `supersedes_version_id`, no `is_current` partial unique index, and no `contracts.current_version_id` FK. |
| **Historical Commercial & SLA Snapshots** | `NOT IMPLEMENTED` | `price_schedule` and `sla_terms` live as mutable JSONB on `contracts` rather than immutable JSONB snapshots on `contract_versions`; no `trg_contract_versions_immutable` trigger; future-dated amendments cannot be staged without mutating active terms. |
| **Historical Run Version Traceability** | `NOT IMPLEMENTED` | `assurance_runs` (`entities.py:657+`) has `contract_id` + `result_payload` JSONB, but **no native `contract_version_id` FK** (`ServiceRateCard` and `ServiceSlaDefinition` already have nullable `contract_version_id`, as does `Obligation`). |
| **Automated Obligation & Penalty Extraction** | `NOT IMPLEMENTED` | Only human verification endpoint (`POST .../obligations/{id}/verify`) and obligation display exist. Automated obligation extraction (`POST /contracts/{id}/extract-clauses`) returns `404`, and `financial_penalty_rule` is free text rather than structured executable formulas parsed from contracts. |
| **Frontend Version Rendering** | `PARTIALLY IMPLEMENTED` | `ContractDetailPage.tsx:315-352` expects `versionNumber`, `changeSummary`, and non-null `modifiedClauses[]`, which do not match `contracts.py:372-378` (`version`, `summary`, omitted `modifiedClauses`). |

---

## 9. Goods and Services Assurance Assessment

Both assurance engines represent the **most mature, production-grade subsystem in SCC** and **operate strictly on canonical PostgreSQL tables** (NEVER on frontend mocks or browser `localStorage`):

| Dimension | Goods Assurance (`backend/app/modules/assurance/`) | Services Assurance (`backend/app/modules/assurance/services/`) |
|---|---|---|
| **Classification** | `IMPLEMENTED AND VERIFIED` | `IMPLEMENTED AND VERIFIED` |
| **Canonical DB Tables Loaded** | `Contract`, `Obligation`, `PurchaseOrder`, `PurchaseOrderLine`, `GoodsReceipt`, `GoodsReceiptLine`, `QualityInspection`, `NonConformanceReport`, `SupplierInvoice`, `SupplierInvoiceLine`, `PaymentReference`, `CorrelationLink`, `Document`, `SupplierEmailMessage`, `QuarantinedRecord`, `ExternalEntityMapping`. (`evidence_loader.py`) | Above shared tables + all 9 Service tables (`ServiceRateCard`, `ServiceSlaDefinition`, `ServiceWorkOrder`, `ServiceMilestone`, `ServiceEntrySheet`, `ServiceEntryLine`, `ServiceTimesheet`, `ServiceIncident`, `ServiceSlaMeasurement`). (`services/evidence_loader.py`) |
| **Deterministic Rules** | **20 rules (`2c3.v1`)** in `rules.py` | **61 rules (`2d2b.v1`)** in `rule_registry.py` / `services/rules.py` |
| **Precision & Math** | Pure Python `Decimal` (`NUMERIC(18,4)`), `money.py`, disjoint qty classification (`accepted + rejected + pending + undelivered = ordered`), waterfall holds, zero double-counting. | Pure Python `Decimal`, rate card tiers/variance, mixed Goods+Services invoice waterfall allocation, SLA multi-clock/pause/reopen/timezone-aware calculations & credit eligibility (`sla_calculator.py`). |
| **Evidence Provenance & Missing Data** | Distinguishes `VERIFIED`, `UNVERIFIED`, `MISSING`, `CONTRADICTORY`, `UNRESOLVED_MAPPING`, `INVALID` (`evidence_validator.py`). Missing/quarantined evidence **never** becomes a false supplier breach. | Same 6 explicit evidence states (`services/evidence_validator.py`). Rejects `AI_PROPOSED` unverified links from authoritative math. |
| **Reproducibility & Auditability** | Persists immutable `AssuranceRun` + `AssuranceCheck` + `evidence_fingerprint` (SHA-256) + `pg_advisory_xact_lock` + step-by-step trace + `audit_logs`. | Same persistence, fingerprint, concurrency locking, SLA/acceptance/payment traces & `audit_logs`. |
| **Frontend Integration** | `IMPLEMENTED AND VERIFIED` (Task 2D.3.6 — `GoodsAssurancePage.tsx`, `GoodsReconciliationWorkspace.tsx`, decimal strings via `goodsDisplay.ts`). | `IMPLEMENTED AND VERIFIED` (Task 2D.3.1–2D.3.3 — `ServicesAssurancePage.tsx`, `ServicesReconciliationWorkspace.tsx`, decimal strings). |
| **Remaining Automation Gaps** | Evaluations are **on-demand via HTTP POST** — not automatically triggered when worker ingests a PO/GRN/Invoice/QMS event. Does not auto-open `AssuranceCase` drafts (`engine.py:15-16`). `Obligations`/`Emails`/`Documents` tables are loaded as provenance/contradictory-flag inputs (`evidence_validator.py:306-330`), not full NLP clause-to-transaction verification. | Same: no automatic post-ingestion evaluation trigger, no auto-case triage creation, and SLA/RateCard definitions rely on JSON ingestion or seed rather than PDF extraction. |

---

## 10. Evidence Correlation Assessment

SCC currently has **two separate correlation mechanisms**:

1. **Backend Canonical `CorrelationLink` + Engine Loaders (`IMPLEMENTED AND VERIFIED` for explicit/ingested links; `PARTIALLY IMPLEMENTED` for automated discovery):**
   - `correlation_links` PostgreSQL table + 5 live endpoints (`GET/POST /correlation-links`, `integrity-check`, `verify`, `dispute`) in `integrations.py:584-650`.
   - `correlation.py` validates strict 6-point cross-tenant integrity. Goods and Services engines read `CorrelationLink` records and enforce that `AI_PROPOSED` unverified links never affect financial calculations (`evidence_validator.py:255-279`).
   - Frontend `/evidence-correlation` (`EvidenceCorrelationPage.tsx`) reads live `correlationLinks` and `goodsAssuranceApi.listEvaluations()` and supports live `Verify` and `Dispute` actions.
   - **Gap:** Backend does **not yet automatically synthesize `CorrelationLink` graph edges** across Contracts → POs → GRNs → QMS → Emails → Invoices → Documents → Cases during worker normalization (links must be explicitly posted via API or seeded, and Goods/Services engines do most FK joins directly in `evidence_loader.py`).
2. **Frontend Client-Side Dynamic Engine (`IMPLEMENTED BUT NOT INTEGRATED` / `SIMULATED / MOCK`):**
   - `src/domain/evidenceCorrelationEngine.ts` (1,288 lines) dynamically stitches Contract → PO → Multiple GRNs → QMS Lots/NCRs → Certificates → Emails → Invoices → Documents across the 4 client simulator stores.
   - **Unused by live UI pages:** Only imported by `sccSourceAdapter.ts` and `workspaceDemoStore.ts` (and unit test `evidenceCorrelationEngine.test.ts`). No live route renders simulator-backed dynamic chains in Live Mode.

---

## 11. Agentic AI Capability Assessment

Assessed strictly against backend dependencies, routers, database schema, and live UI:

| Agentic Capability | Classification | Actual Codebase Evidence & Notes |
|---|---|---|
| **LLM Provider Integration (OpenAI / Anthropic / Gemini / Local)** | `NOT IMPLEMENTED` | Zero LLM SDKs in `backend/requirements.txt` and zero API/model clients anywhere in `backend/app/`. |
| **LangGraph / Agent Execution Runtime** | `NOT IMPLEMENTED` | Zero `langgraph`, `langchain`, agent graphs, state checkpoints, or memory stores in `backend/`. |
| **MCP Servers / Tool Protocol Clients** | `NOT IMPLEMENTED` | Zero `mcp` packages, servers, or tool transport manifests in repo. |
| **Controlled Tool Registry & Agent Permissions** | `NOT IMPLEMENTED` | RBAC defines `case:run_ai_investigation` (`security.py`) for human users triggering future AI runs, but no agent identity, tool allowlist, read-only SQL/API wrapper, or tenant-scoped MCP tool server exists. |
| **Conversational AI UI (`/ai-assistant`)** | `PARTIALLY IMPLEMENTED` (`Empty State`) | `ConversationalAiPage.tsx` (`20` lines) renders an explicit empty state: *"Agentic AI runtime not yet connected"*. Earlier Sirion-style specialized agent selector, tool trace viewer, and `SourceEvidenceDrawer` remain disconnected from the `/ai-assistant` route in `aiMockEngine.ts` (1,793 lines) & `SourceEvidenceDrawer.tsx` (`SIMULATED / MOCK` + `IMPLEMENTED BUT NOT INTEGRATED`). |
| **Evidence-Grounded AI Case Investigation** | `IMPLEMENTED BUT NOT INTEGRATED` (Frontend Client Call to 404) / `NOT IMPLEMENTED` (Backend) | `AssuranceCaseDetailPage.tsx` & `CaseAiInvestigationTab.tsx` call `GET /assurance/cases/{id}/ai-investigation` and `POST /assurance/cases/{id}/ai-investigate` (`assuranceEngineService.ts:157-175`), which **do not exist** in `backend/app/api/v1/cases.py`. |
| **AI Action Guardrails** | `IMPLEMENTED AND VERIFIED` (Schema/Engine Design) | Both `AssuranceCase` FSM (`cases/fsm.py`) and `evidence_validator.py` (`RULE-EVID-UNVERIFIED-AI-LINK-03`, `Obligation.activation_state = DRAFT_AI_EXTRACTED`) enforce structurally that unverified AI links/drafts cannot alter authoritative payables or activate obligations without human verification. |

---

## 12. Workflow Orchestration Assessment

| Workflow Capability | Classification | Evidence & Current Behavior |
|---|---|---|
| **10-State Case Lifecycle & SoD** | `IMPLEMENTED AND VERIFIED` | `backend/app/modules/cases/fsm.py` & `cases.py` enforce 10-state FSM (`POTENTIAL_EXCEPTION`, `EVIDENCE_INSUFFICIENT`, `UNDER_INVESTIGATION`, `CONFIRMED_NON_COMPLIANCE`, `RECOVERY_PENDING_APPROVAL`, `CLOSED`, etc.), require new verified evidence to exit `EVIDENCE_INSUFFICIENT`, enforce Segregation of Duties, and prevent `CLOSED` without verified evidence (`test_milestone_1.py`). |
| **Financial Recovery & CAPA Persistence** | `IMPLEMENTED AND VERIFIED` (Manual CRUD) | `POST /assurance/cases/{id}/settlement` and `PATCH /assurance/cases/{id}/capa` (`cases.py:562-656`) persist settlement/CAPA updates with audit logging. |
| **Human Approvals & Workflow Inbox** | `IMPLEMENTED AND VERIFIED` (`approvals`) / `NOT IMPLEMENTED` (`tasks`, `delegations`) | `GET/POST /workflows/approvals`, `PATCH /workflows/approvals/{id}`, and `GET /workflows/inbox` exist in `workflows.py`. **Gaps:** `PATCH /workflows/tasks/{id}` (`governanceService.ts:127`) and `/workflows/delegations` (`enterpriseService.ts:253`) **do not exist** on FastAPI (delegation history always returns `[]`). |
| **SLA Timers & Automated Escalations** | `NOT IMPLEMENTED` | `workflows.py:162` sets a static `sla_due_date = today + 5 days`, and `workflows.py:36` accepts manual `Escalated` status, but there is **zero background timer, SLA breach scanner, escalation job, or notification dispatch** (confirmed `cases.py` has 0 occurrences of `timer`/`escalat`). |
| **Supplier Clarification Email Loops** | `NOT IMPLEMENTED` | `CaseClarificationsTab.tsx` exists on the frontend, but calls `assuranceService` endpoints that lack backend outbound/inbound supplier email orchestration; no SMTP/Graph integration sends or threads clarification requests automatically. |
| **Auto-Trigger Assurance on Ingestion** | `NOT IMPLEMENTED` | Ingesting a PO, GRN, Inspection, or Invoice via `worker.py` does **not** automatically enqueue Goods/Services evaluations or open Exception Triage / `AssuranceCase` candidates. |
| **AP Payment Hold / ERP Write-Back** | `NOT IMPLEMENTED` | Engines compute `recommended_hold` deterministically, but SCC cannot transmit payment holds, debit notes, or block flags back to ERP. |
| **n8n External Orchestration** | `SIMULATED / MOCK` (Client) / `NOT IMPLEMENTED` (Infra) | Only simulated in `src/integrations/n8nOrchestrationAdapter.ts` (`localStorage`); real n8n is intentionally unconfigured. |

---

## 13. UI and User Journey Assessment

Inspecting all **21 explicit routes** in `src/app/router.tsx` against the 12 core user-journey steps:

| User Journey Step | Route(s) & Components | Current Reality | Classification |
|---|---|---|---|
| **1. Configure / connect source systems** | `/settings?tab=integrations` (`DataSourcesIntegrationsTab`) | Live CRUD (`GET/POST/PATCH /integrations/sources`), sync fixtures, process worker queue, legacy vendor mappings. | `IMPLEMENTED AND VERIFIED` (for mock/fixture & REST config; no live external OAuth/webhook secrets yet) |
| **2. Discover suppliers & contracts** | `/suppliers`, `/contracts` (`SuppliersPage`, `ContractsPage`) | Live DB lists & **manual creation dialogs** (`Onboard Supplier`, `Register Contract`). **Zero automated discovery / integration-first sync badges** in UI yet. | `PARTIALLY IMPLEMENTED` (manual-first; 2D.4.7 deferred) |
| **3. View synchronization status** | `/settings?tab=mapping`, `/settings?tab=integrations`, `/event-monitoring` | Live checkpoints, batch summaries, source `lastSyncAt`, quarantine queue & replay. Missing per-supplier/contract sync indicators. | `IMPLEMENTED AND VERIFIED` (Gateway level) |
| **4. Monitor incoming events** | `/event-monitoring` (`EventMonitoringPage`) | Live `GET /integrations/events`, `POST .../retry`, `POST /worker/process`, quarantine inspection. Simulator events do **not** appear here. | `IMPLEMENTED AND VERIFIED` |
| **5. View extracted contract obligations** | `/contracts/:id`, `/obligations-recovery?tab=obligations` | Live seeded/manual obligations & human `Verify & Activate` gate. Clicking `Run FastAPI Extraction` returns `404`. | `PARTIALLY IMPLEMENTED` |
| **6. View correlated supplier evidence** | `/evidence-correlation`, `/goods-assurance`, `/services-assurance` | Live correlation links (`Verify`/`Dispute`) + Goods & Services 4-stage reconciliation matrices from PostgreSQL. | `IMPLEMENTED AND VERIFIED` |
| **7. Understand detected discrepancies** | `/goods-assurance`, `/services-assurance`, `/obligations-recovery` | Discrepancies work well inside Goods & Services evaluation drawers (findings, rules, traces, exposure). **Broken:** `Findings & Triage` tab (`ExceptionTriageTab.tsx`) calls nonexistent `/assurance/exceptions/triage`. | `PARTIALLY IMPLEMENTED` |
| **8. Open an assurance investigation** | `/assurance-cases`, Goods/Services Run dialogs | Running an evaluation works (`POST /assurance/evaluate/...`, `POST /assurance/services/evaluate/...`). Creating an `AssuranceCase` manually via `POST /assurance/cases` works. Opening a case directly from an evaluation or running `OnDemandInvestigationDialog` (`/assurance/investigations/run`, `/open-case`) returns `404`. | `PARTIALLY IMPLEMENTED` |
| **9. Review AI findings & evidence** | `/ai-assistant`, `/assurance-cases/:id` (`CaseAiInvestigationTab`) | `/ai-assistant` shows `Agentic AI runtime not yet connected`; case AI tab hits `404` on `/ai-investigation` & `/ai-investigate`. | `NOT IMPLEMENTED` / `IMPLEMENTED BUT NOT INTEGRATED` |
| **10. Approve or reject proposed actions** | `/workflows` (`WorkflowsPage`) | Live approvals (`GET/PATCH /workflows/approvals`, `GET /workflows/inbox`), confirm dialogs, audit trail logging. Delegation & inbox task completion endpoints return `404`. | `PARTIALLY IMPLEMENTED` |
| **11. Track supplier corrective actions** | `/assurance-cases/:id` (`CaseCapaTab`, `CaseClarificationsTab`) | `PATCH /assurance/cases/{id}/capa` is live; clarify email dispatch & CAPA SLA reminders are missing on backend. | `PARTIALLY IMPLEMENTED` |
| **12. Track financial recovery** | `/assurance-cases/:id`, `/obligations-recovery?tab=recovery`, `/` | Recording case settlement (`POST .../settlement`) and verified closure (`POST .../transition`) work live on `AssuranceCaseDetailPage`. `/obligations-recovery` hardcodes `claims = []` (`assuranceService.ts:88`). | `PARTIALLY IMPLEMENTED` |

---

## 14. Security, Tenancy and Governance Assessment

| Control | Classification | Verified Evidence |
|---|---|---|
| **Multi-Tenant DB Isolation (RLS)** | `IMPLEMENTED AND VERIFIED` | All 49 tables enforce `organization_id`, composite `UNIQUE (organization_id, id)` + composite FKs, and PostgreSQL RLS policies. Task 2D.3.4 hardened `database.py` with transaction-local `set_config('app.current_org_id', ..., true)`, SQLAlchemy `after_begin` hook, pool `reset`, `rls_org_session`, and 9 security tests. |
| **Auth, Password Hashing & Token Revocation** | `IMPLEMENTED AND VERIFIED` | `bcrypt` password hashing, rate-limited login (`LoginAttempt`), signed PyJWT access tokens, `RevokedToken` logout revocation, audited cross-tenant `PLATFORM_ADMIN` header (`security.py`, `auth.py`). |
| **RBAC & Separation of Duties (SoD)** | `IMPLEMENTED AND VERIFIED` | Granular `ROLE_PERMISSIONS` across 6 roles (`VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `ORG_ADMIN`, `PLATFORM_ADMIN`). SoD enforced on Case approvals/closures (`fsm.py`), Goods/Services evidence verification, and Supplier mapping verification (`supplier_foundation.py`). No unrestricted override permission (`D-5`). |
| **Append-Only Forensics & Audit Trail** | `IMPLEMENTED AND VERIFIED` | PostgreSQL triggers `trg_audit_logs_immutable` and `trg_ingestion_events_immutable` block deletes and identity/payload mutations (`test_milestone_1.py`, `test_canonical_schema_2b.py`, `test_supplier_foundation_2d42.py`). |
| **Decimal Financial Integrity** | `IMPLEMENTED AND VERIFIED` | Goods & Services engines compute strictly with Python `Decimal` (`NUMERIC(18,4)`), preserve ISO-4217 currency strings, and serialize monetary fields as decimal strings (aligned with frontend Task 2D.3.7-R1/R2 string-only formatting). *(Remaining gap: legacy `suppliers.py` and `contracts.py` still serialize spend/value as Python `float(...)`.)* |
| **Future AI / Webhook Security Readiness** | `NOT IMPLEMENTED` | Need HMAC webhook signature verification, secret references (`webhook_secret_ref` env/vault — never DB plaintext), document/email prompt-injection sanitization, per-agent tool RBAC scoping, and binary file scanning/size caps once webhooks/AI/DMS are built. |

---

## 15. Sirion Benchmark Gap Analysis

Comparing SCC against **Sirion (`https://www.sirion.ai/platform/`)** across enterprise capabilities, while preserving SCC's manufacturing differentiator (**connecting contractual terms to physical goods delivery, QMS inspection/NCR quality truth, supplier email communications, and AP invoice/payment verification**):

| Benchmark Dimension (Sirion) | Sirion Reference Capability | SCC Current State & Gap | SCC Manufacturing Differentiator Opportunity |
|---|---|---|---|
| **Enterprise Integrations** | Prebuilt ERP/CRM/CLM/DMS connectors + webhook/event sync. | `PARTIALLY IMPLEMENTED`: Backend Integration Gateway + `MockFixtureSourceAdapter` exist; no live connectors, webhooks, or simulator-to-backend bridge yet. | Connect SAP/Oracle ERP (PO/GRN/AP), QMS (Inspections/NCRs), Mail, and DMS seamlessly into one evidence chain. |
| **Contract & Document Intelligence** | OCR/AI extraction of clauses, obligations, tables, redlines, and hierarchical Master→Child agreements. | `NOT IMPLEMENTED`: `Document` stores metadata only; no PDF/DOCX extraction, no contract ingestion, no version snapshots (`0007` pending). | Extract unit-price tolerances, alloy surcharge formulas, AQL/coatings specs, and SLA clocks directly from manufacturing MSAs & engineering annexes. |
| **Obligation Monitoring & Analytics** | Continuous monitoring linking master & child obligations to operational KPIs. | `PARTIALLY IMPLEMENTED`: 81 deterministic backend assurance rules (20 Goods + 61 Services) work on ingested data, but run only manually on demand. | Unmatched deterministic depth for partial multi-GRN deliveries, QMS quality-pending vs rejected value partitioning, and mixed Goods/Services invoices. |
| **Invoice Audit & Reconciliation** | Automated contract-to-invoice audit & exception routing. | `IMPLEMENTED AND VERIFIED` (Backend engine) / `PARTIALLY IMPLEMENTED` (End-to-end loop: manual trigger, no auto-triage case creation or AP hold push). | Disjoint waterfall hold (`price + rejected + quality_pending + undelivered + contract_condition`) with zero double-counting. |
| **Conversational AI & Specialized Agents** | AskSirion grounded in contract + enterprise graph with specialized agents & source links. | `NOT IMPLEMENTED` (live) / `SIMULATED / MOCK` (disconnected `aiMockEngine.ts` + `SourceEvidenceDrawer.tsx`). | Build read-only evidence-grounded agents (MCP tools over PostgreSQL + vector clauses + deterministic engine tool calls) citing exact PO/GRN/NCR/Email/Clause IDs. |
| **Agent Governance & Auditability** | Controlled tool access, RBAC, human-in-the-loop approvals, traceable provenance. | `IMPLEMENTED AND VERIFIED` (Core RBAC/SoD/Audit ready) / `NOT IMPLEMENTED` (Agent/MCP boundary). | Keep LLM strictly advisory (`explain/investigate/correlate`), while Python Decimal engines remain 100% authoritative for payables and holds. |

---

## 16. End-to-End Capability Matrix

| # | Capability Area | Classification | Primary Blocker / Gap |
|---|---|---|---|
| 1 | PostgreSQL Multi-Tenant Schema & Transaction-Local RLS (`49` tables) | `IMPLEMENTED AND VERIFIED` | Ready; requires Migration `0007` for contract versions. |
| 2 | Core Integration Gateway (`POST /events`, worker, retries, quarantine, replay) | `IMPLEMENTED AND VERIFIED` | No webhook receiver, no poll scheduler, no adapter registry. |
| 3 | External ERP / QMS / Email / DMS Source Connections | `SIMULATED / MOCK` | Simulators use browser `localStorage`; zero bridge to FastAPI. |
| 4 | Supplier Identity, Provenance & Stale Handling (`0006`) | `PARTIALLY IMPLEMENTED` | `SUPPLIER` entity type upsert, `PATCH /suppliers/{id}`, & mapping PATCH UI/APIs still needed. |
| 5 | Contract & Amendment Ingestion + Immutable Version Snapshots | `NOT IMPLEMENTED` | `CONTRACT` / `CONTRACT_AMENDMENT` types & Migration `0007` missing. |
| 6 | Structured Procurement, QMS, Invoice, Payment & Service Ingestion | `IMPLEMENTED AND VERIFIED` | Lacks D-3 stale checks (non-supplier tables) & live poll/webhook triggers. |
| 7 | Unstructured Document & Binary Ingestion (PDF/DOCX/XLSX/OCR/Embeddings) | `NOT IMPLEMENTED` | `/documents` stores metadata only; no file bytes, Docling/OCR, or `pgvector`. |
| 8 | Automated Clause & Obligation Extraction | `NOT IMPLEMENTED` | `/contracts/{id}/extract-clauses` returns `404`; no LLM/extractor pipeline. |
| 9 | Deterministic Goods Assurance Engine (20 Rules) | `IMPLEMENTED AND VERIFIED` | No auto-trigger after ingestion; no auto-triage finding queue generation. |
| 10 | Deterministic Services Assurance Engine (61 Rules + SLA/Mixed) | `IMPLEMENTED AND VERIFIED` | Same: on-demand trigger only; no auto-case opening. |
| 11 | Cross-System Evidence Correlation Graph (`correlation_links`) | `PARTIALLY IMPLEMENTED` | Verified API/UI & engine guards exist; auto-discovery across systems is missing (`evidenceCorrelationEngine.ts` is client-only). |
| 12 | Agentic AI Runtime, LLM, LangGraph & MCP Tooling | `NOT IMPLEMENTED` | Live `/ai-assistant` empty state; `CaseAiInvestigationTab` hits `404`; `aiMockEngine.ts` disconnected. |
| 13 | Case Management FSM, SoD, CAPA & Settlements | `IMPLEMENTED AND VERIFIED` | Case opening from evaluations & email clarification dispatch missing. |
| 14 | Workflows, Approvals, SLA Timers & Escalations | `PARTIALLY IMPLEMENTED` | Approvals live; delegations, task completion (`404`), and background SLA escalation timers missing. |
| 15 | Security, RBAC, SoD, Immutability Triggers & Audit Logging | `IMPLEMENTED AND VERIFIED` | Strong DB/API baseline; add HMAC & AI tool governance when channels open. |

---

## 17. Exact File-Level Evidence Index

- **Router & App Registry (`79` live endpoints / `11` routers):** [main.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/main.py#L95-L105), [router.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/app/router.tsx#L25-L68), [navigation.ts](file:///c:/Users/Uday/Desktop/POC_December/src/components/layout/navigation.ts#L41-L192).
- **Simulators (Client `localStorage` + `n8nEventBus` only):**
  - [erpStore.ts](file:///c:/Users/Uday/Desktop/POC_December/src/simulators/erp/erpStore.ts#L1-L120) (`sim_erp_state_v1`), [qmsStore.ts](file:///c:/Users/Uday/Desktop/POC_December/src/simulators/qms/qmsStore.ts#L1-L120) (`sim_qms_state_v1`), [emailStore.ts](file:///c:/Users/Uday/Desktop/POC_December/src/simulators/email/emailStore.ts#L1-L120) (`sim_email_state_v1`), [documentStore.ts](file:///c:/Users/Uday/Desktop/POC_December/src/simulators/documents/documentStore.ts#L1-L120) (`sim_dms_state_v1`), [n8nOrchestrationAdapter.ts](file:///c:/Users/Uday/Desktop/POC_December/src/integrations/n8nOrchestrationAdapter.ts#L1-L120) (`sim_n8n_event_bus_v1`).
  - Consumer adapter & orphaned client correlation/AI prototypes: [sccSourceAdapter.ts](file:///c:/Users/Uday/Desktop/POC_December/src/integrations/sccSourceAdapter.ts#L1-L160), [evidenceCorrelationEngine.ts](file:///c:/Users/Uday/Desktop/POC_December/src/domain/evidenceCorrelationEngine.ts#L1-L120), [aiMockEngine.ts](file:///c:/Users/Uday/Desktop/POC_December/src/features/ai-assistant/aiMockEngine.ts#L1-L120), [ConversationalAiPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/ai-assistant/ConversationalAiPage.tsx#L1-L20).
- **Integration Runtime, Schemas & Supplier Foundation:** [schemas.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/schemas.py#L16-L38) (`SUPPORTED_ENTITY_TYPES`), [normalizer.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/normalizer.py#L355-L509) & [normalizer.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/normalizer.py#L1727-L1910), [supplier_foundation.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/supplier_foundation.py), [identity.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/identity.py), [worker.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/worker.py), [0006_supplier_identity_provenance.py](file:///c:/Users/Uday/Desktop/POC_December/backend/alembic/versions/0006_supplier_identity_provenance.py).
- **Documents & Contracts (Metadata vs Versioning Gaps):** [documents.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/documents.py#L1-L213), [contracts.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/contracts.py#L167-L433), [ContractDetailPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/contracts/ContractDetailPage.tsx#L312-L353).
- **Assurance Engines & Evidence Validation:** [engine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/engine.py#L1-L80), [evidence_validator.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evidence_validator.py#L1-L361), [rules.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/rules.py), [services/engine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/services/engine.py#L1-L120), [rule_registry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/services/rule_registry.py#L1-L90).
- **Disconnected Frontend Service Calls (Calling Absent FastAPI Endpoints):** [contractService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/contractService.ts#L66-L70) (`/extract-clauses`), [ingestionService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/ingestionService.ts#L15-L49) (`/documents/ingestion-queue`), [enterpriseService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/enterpriseService.ts#L121-L257) (`/emails/{id}/ingest`, `/documents/excel-import`, `/workflows/delegations`), [assuranceEngineService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/assuranceEngineService.ts#L97-L175) (`/investigations/run`, `/open-case`, `/ai-investigation`, `/ai-investigate`), [governanceService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/governanceService.ts#L123-L131) (`/workflows/tasks/{id}`).
- **Dependencies Proof:** [requirements.txt](file:///c:/Users/Uday/Desktop/POC_December/backend/requirements.txt) (pure FastAPI/SQLAlchemy/Alembic/Psycopg/PyJWT/Bcrypt — zero AI/OCR/PDF/MCP/Celery libraries).

---

## 18. Prioritized Implementation Roadmap

### Target End-to-End Automation Architecture

```mermaid
flowchart LR
    SIMS["4 Simulators (Switched to Push Signed Envelopes via Backend/n8n)"]
    WH["Webhook / Poll / Bulk CSV / Document Upload Gateway"]
    PIPE["Ingestion Events + Worker + Master & Txn Normalizers"]
    UNSTR["Document Storage + Text/OCR + Chunking + pgvector + AI Clause Extraction (Human Gate)"]
    PG[("Canonical PostgreSQL + Versioning (0007) + Correlation Graph")]
    AUTO_EVAL["Event-Driven Assurance Trigger -> Goods (20) & Services (61) Engines"]
    TRIAGE["Discrepancy Finding Queue + Auto-Draft Case / Exception Triage"]
    AGENTS["Read-Only Agentic AI (MCP + LangGraph -> Evidence-Cited Synthesis)"]
    WORKFLOW["Human Approval Workflows, SLA Timers, Supplier Clarifications & ERP AP Hold Write-Back"]

    SIMS --> WH
    WH --> PIPE
    WH --> UNSTR
    PIPE --> PG
    UNSTR --> PG
    PG --> AUTO_EVAL
    AUTO_EVAL --> TRIAGE
    TRIAGE --> AGENTS
    AGENTS --> WORKFLOW
    WORKFLOW -->|"Audit Logged Human Decision"| PG
```

### Proposed Sequential Implementation Phases

```mermaid
flowchart LR
    P1["1. Supplier Upsert & Mappings (2D.4.4)"]
    P2["2. Contract Versioning 0007 & Ingestion (2D.4.5)"]
    P3["3. Webhooks, Bulk CSV & Registry UI + Sim Bridge (2D.4.6)"]
    P4["4. Unstructured Doc Storage, OCR/Docling & Clause Extraction"]
    P5["5. Event-Driven Assurance Auto-Trigger, Triage Queue & Correlation Builder"]
    P6["6. Evidence-Grounded Agentic AI (MCP Read-Only Tools + LangGraph)"]
    P7["7. n8n Orchestration, SLA Timers, Email Loops & ERP Write-Backs"]

    P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7
```

| Priority | Milestone | Core Deliverables | Why This Order |
|---|---|---|---|
| **P0 — Immediate** | **M1: Supplier & Mapping APIs (`2D.4.4`)** | `SUPPLIER` entity type upsert (`normalizer.py`), candidate review & verify/reject mapping REST APIs, `PATCH /suppliers/{id}` (D-6 locked), `resolve_quarantined_record` contract mapping auto-create. | Completes the `0006` supplier foundation while context is fresh and keeps supplier discovery integration-first. |
| **P0** | **M2: Contract Versioning `0007` & Contract/Amendment Ingestion (`2D.4.5`)** | Migration `0007` (`sequence_number`, `is_current`, snapshots, `trg_contract_versions_immutable`, `assurance_runs.contract_version_id`), `CONTRACT` & `CONTRACT_AMENDMENT` normalizers, fix 4 `ContractDetailPage.tsx` DTO bugs. | Contracts must be versioned and snapshot-safe before POs/invoices/documents automate against them. |
| **P0** | **M3: Ingestion Channels, Simulators Bridge & Registry UX (`2D.4.6`)** | HMAC webhook receiver, CSV/XLSX bulk import (dry-run + commit), `SourceAdapter` registry, **connect the 4 simulators cleanly to send real event envelopes into `POST /integrations/events` (replacing dead-end mock sync)**, integration-first `/suppliers` & `/contracts` UI. | **Turns the 4 simulators from browser islands into real live customer-system event producers without changing SCC's architecture.** |
| **P1** | **M4: Unstructured Document Binary Pipeline & Clause Extraction** | Multipart file upload + hash + storage, PDF/DOCX/Email attachment text/OCR (`Docling` / `pypdf`), chunking + `pgvector`, real `POST /contracts/{id}/extract-clauses` creating `DRAFT_AI_EXTRACTED` obligations, live `DocumentIngestionTab`. | Delivers unstructured document ingestion + real AI clause extraction with human verification. |
| **P1** | **M5: Event-Driven Auto-Assurance, Correlation Builder & Triage Queue** | Post-worker event hook triggering Goods/Services evaluations on affected PO/WO/Invoice, automated `CorrelationLink` candidate builder, live `ExceptionTriage` queue + `POST /assurance/runs/{id}/open-case` (fixes dead `404` UI flows!). | Closes the deterministic monitoring loop from event arrival to prioritized discrepancy triage without manual evaluation clicks. |
| **P2** | **M6: Evidence-Grounded Agentic AI & Case Investigation** | Controlled MCP read-only server (strict tenant RLS & tool permissions), LangGraph specialist investigator agents wired to `/ai-assistant` and `CaseAiInvestigationTab` (`/ai-investigate`), vector+SQL+engine citations verified against PostgreSQL records. | Realizes SCC's Agentic Platform vision cleanly on top of trustworthy structured, unstructured, and deterministic assurance truth. |
| **P2** | **M7: Full Workflow Orchestration, SLA Timers & ERP/n8n Loops** | Real n8n workflows bridging simulators/webhooks, SLA deadline escalation workers, outbound/inbound email clarification threads, workflow delegations/tasks completion, and controlled ERP AP payment-hold webhook dispatch. | Completes closed-loop automated remediation & recovery. |

---

## 19. Recommended Next Implementation Milestone

**Recommended Immediate Next Task (`Task 2D.4.4`): Supplier Ingestion (`SUPPLIER` Entity Type), Candidate Review & Mapping Lifecycle APIs** *(followed directly by Contract Versioning `0007` in `2D.4.5` and Webhook/Bulk/Simulator Bridge in `2D.4.6`)*.

- **Precise Scope of Task 2D.4.4:**
  1. Add `SUPPLIER` to `SUPPORTED_ENTITY_TYPES` (`schemas.py`) and implement authoritative supplier create/update/deactivate + D-1 candidate quarantine normalization in `supplier_ingestion.py` + `normalizer.py` (using transaction-scoped `pg_advisory_xact_lock`, D-3 stale handling, D-6 source ownership, no net-new `SUPPLIER` creation from non-authoritative sources).
  2. Add missing backend endpoints:
     - `PATCH /api/v1/suppliers/{supplier_id}` (D-6 field-ownership guard — updates SCC governance fields only on `INTEGRATED` suppliers; returns `409 SOURCE_OWNED_FIELD_LOCKED` for ERP-owned fields with zero `forceOverride`).
     - `PATCH /api/v1/integrations/mappings/{mapping_id}` (`verify`, `deactivate`, `setPrimary`) and `PATCH /api/v1/integrations/master-mappings/{mapping_id}` using Task 2D.4.2 SoD helpers & permissions (`supplier:verify_mapping`, `supplier:review_identity_candidates`, `mapping:edit`).
     - Unified mapping read endpoint `GET /api/v1/integrations/mappings/unified` & extended `QuarantineResolveRequest` (`CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`) + `quarantine.py` auto-creating `ExternalMasterMapping` when resolving contracts.
     - Add D-3 stale-update guards on `_persist_master_mapping` (and optionally non-supplier entities if scoped).
  3. Add deterministic supplier fixture scenarios to `manufacturing_scenarios.json` (`SUPPLIER` happy path, partial minimal ERP, D-1 collision, stale update, non-authoritative QMS block).
  4. **Out of scope for 2D.4.4:** Migration `0007`, contract versioning, webhook HMAC, CSV/XLSX bulk upload, simulator bridge, and UI changes.
- *(Alternative option if stakeholder wants visible UI progress sooner: run a tiny sub-task to connect the 4 Simulators to emit real `POST /api/v1/integrations/events` envelopes once `SUPPLIER` and `CONTRACT` are ingestible — doing `SUPPLIER` + `CONTRACT` backend first guarantees simulator pushes resolve all master data cleanly.)*

---

## 20. Risks, Dependencies and Unresolved Decisions

### Key Risks
1. **Dead-End UI Calls Eroding User Trust (`High`):** Multiple live frontend buttons (`Run FastAPI Extraction`, `AI Investigate`, `DocumentIngestionTab`, `ExceptionTriageTab`, `ExcelImportDialog`, `WorkflowsPage` delegations/task completion) actively call backend routes that return `404` today.
2. **Double-Maintained Business Logic (`High`):** `evidenceCorrelationEngine.ts` (1,288 lines) and `aiMockEngine.ts` (1,793 lines) duplicate assurance/investigation concepts on the client using mock structures. Avoid porting their logic; retire client calculations as backend equivalents ship.
3. **Currency Serialization Mismatch on Legacy CRUD (`Medium`):** `suppliers.py` and `contracts.py` still serialize money via Python `float(...)`, unlike Goods/Services engines and frontend decimal-string standards (`2D.3.7-R1/R2`).
4. **Dev vs Test Database Sync (`Low`):** Migration `0006` has been verified against `supplier_contract_control_test`; ensure local `supplier_contract_control` dev DB runs `alembic upgrade head` before testing Task 2D.4.2+ APIs interactively.

### Unresolved Decisions Requiring Product / Architecture Sign-Off
1. **`POST /api/v1/integrations/mappings` Initial Verification State:** Should manually created vendor mappings by an admin/procurement lead continue setting `verified=True` immediately (Milestone 1 behavior) or start as `verified=False` and require a second user (`supplier:verify_mapping`) to verify under SoD?
2. **Simulator-to-Backend Integration Mode (for M3):** Should the four React simulator pages (a) gain an explicit *"Push Event to SCC Backend (`POST /integrations/events`)"* action button alongside their existing `localStorage` flows, or (b) auto-mirror every simulator action directly to FastAPI when authenticated? *(Option (a) + toggle preserves fast offline demoing while proving real end-to-end PostgreSQL ingestion.)*
3. **Document Storage Backend for M4:** Confirm local filesystem storage under an isolated data volume vs MinIO/S3-compatible object storage for PoC uploaded PDF/DOCX/Email attachments.
4. **LLM Provider & Vector Extension Timing for M4/M6:** Confirm target LLM provider (Gemini / OpenAI / Anthropic / local) and approval to add `pgvector` + document extraction library (`docling` or `pypdf`) in M4 when starting unstructured/agentic work.
