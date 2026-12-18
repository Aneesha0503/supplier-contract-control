# SCC — Task 2C.1: Enterprise Integration Architecture & Source Adapter Contracts
## Read-Only Repository Audit, Integration Architecture & Compatibility Review

| Metadata | Value |
| :--- | :--- |
| **Product** | **SCC — Supplier Contract Control** (*Agentic Platform for Supplier Contract Compliance & Assurance*) |
| **Task** | **Task 2C.1** — Enterprise Integration Architecture & Source Adapter Contracts |
| **Document Status** | Architecture Design Review — Pending Explicit Approval Before Task 2C.2 Implementation |
| **Baseline Verified** | Task 1 (Frontend financial hardening + 20 Vitest tests), Task 2A / 2A.1 (Approved schema design), Task 2B (Migration `0002_canonical_enterprise_transactions.py`, 40 PostgreSQL tables, 38 RLS policies, 2 immutability triggers, 13/13 pytest passing) |
| **Primary UX Benchmark** | [Sirion.ai Platform](https://www.sirion.ai/platform/) (product maturity benchmark; manufacturing-differentiated) |
| **Scope Boundary** | Strictly read-only audit & architecture design. Zero source code, migration, DB, dependency, Docker, n8n, or MCP modifications performed. |

---

## 1. Executive Summary

Supplier Contract Control (**SCC**) answers one core manufacturing assurance question: *"Did our suppliers deliver what was contractually agreed, can we prove it using operational evidence across independent enterprise systems, and are we paying only for what was promised, delivered, and accepted?"*

Customers cannot be expected to manually re-enter suppliers, contracts, purchase orders, goods receipts, quality inspections, invoices, or supplier emails into SCC. **Task 2B** established the 40-table PostgreSQL canonical foundation (`0002_canonical_transactions`) with strict multi-tenant Row-Level Security (38 RLS policies), composite foreign keys, ISO-4217 currency validation, signed invoice/credit-note accounting, and forensic `ingestion_events` immutability (`trg_ingestion_events_immutable`).

**Task 2C.1** defines the **integration, ingestion, normalization, identity-resolution, security, and operational architecture** that connects external ERP, QMS, Email, and CLM/DMS source systems into that canonical PostgreSQL foundation—while preserving a lean **modular FastAPI monolith**, strict **source-system ownership**, **deterministic financial controls**, and clean future boundaries for **n8n** (workflow orchestration) and **MCP** (controlled agent tool access).

Key architectural conclusions:
1. **Modular Monolith First:** Implement all integration layers (`source_adapters`, `integration_gateway`, `ingestion_pipeline`, `identity_resolver`, `correlation_service`) as cleanly bounded Python packages inside the existing FastAPI backend, sharing a single authoritative write boundary and PostgreSQL transaction model, while keeping adapter interfaces decoupled enough for future service extraction if enterprise throughput demands it.
2. **Hybrid Default Ingestion Strategy:** Combine **Webhooks/Events** (where supported), **Incremental Watermark Polling** (via `source_sync_checkpoints`), **Controlled Historical Batch Imports** (via `ingestion_batches`), and **Periodic Reconciliation Sweeps** so SCC works reliably across both modern cloud ERPs and legacy on-premise manufacturing systems.
3. **Zero-Mutation Forensic Intake:** Every incoming external payload lands in immutable `ingestion_events` before normalization. Duplicate deliveries replay idempotently; payload-hash conflicts (`EVENT_PAYLOAD_CONFLICT`), unmapped vendors/contracts, out-of-order GRNs (`MISSING_PARENT_PO`), and UOM mismatches route cleanly to `quarantined_records` without ever falsely classifying integration errors as supplier non-compliance.
4. **Replaceable Simulator Testing Strategy:** Current ERP, QMS, Email, and DMS simulators are browser `localStorage` prototypes (`sim_*_state_v1`) and must **never** be read by FastAPI. For Task 2C.2+ backend integration testing, introduce a lightweight **FastAPI Fixture/Simulator Adapter** implementing the exact `SourceAdapter` protocol against deterministic JSON fixtures and HTTP push endpoints—completely replaceable by real SAP, Oracle, ETQ, Exchange, and SharePoint adapters later.

---

## 2. Repository Inspection Findings

All claims below were verified directly against the workspace repository on `2026-12-16`:

| Capability / Component | Exact Repository Path(s) | Status Classification | Verified Implementation Details |
|---|---|---|---|
| **Milestone 1 Foundation Schema (22 Tables)** | `backend/alembic/versions/0001_milestone_1_foundation.py`, `backend/app/models/entities.py` | **Implemented & Verified** | 2 global tables (`organizations`, `login_attempts`), 20 tenant-scoped tables with `ENABLE` + `FORCE ROW LEVEL SECURITY`, composite FKs, `trg_audit_logs_immutable`, SoD check, `idempotency_keys`. |
| **Task 2B Canonical Transaction Schema (18 New + 3 Extended Tables)** | `backend/alembic/versions/0002_canonical_enterprise_transactions.py`, `backend/app/models/canonical.py`, `backend/app/models/entities.py` | **Implemented & Verified** | Revision `0002_canonical_transactions` applied on dev (`supplier_contract_control`) and test (`supplier_contract_control_test`) DBs. 40 total tables, 38 RLS policies, 156-code ISO-4217 checks, `trg_ingestion_events_immutable`, native composite FKs on `documents`/`evidence_items`, `external_master_mappings` exclusive arc. |
| **Backend Auth, RBAC, RLS Context, Money & Audit** | `backend/app/core/security.py`, `database.py`, `audit.py`, `money.py`, `schemas.py`, `config.py` | **Implemented & Verified** | bcrypt + JWT (`jti` revocation), login rate limiting, 6 RBAC roles (`integrations:configure`, `integrations:sync`, `mapping:edit`, `mapping:resolve_quarantine` already defined in `security.py:76–103`!), `set_rls_org_context`, `Decimal` `ROUND_HALF_UP`, `lookup/store_idempotent_response`. |
| **Existing 29 Live FastAPI Endpoints (8 Routers)** | `backend/app/api/v1/{health,auth,suppliers,contracts,documents,cases,workflows,governance}.py` | **Implemented & Verified** | Includes `GET/POST /api/v1/integrations/mappings` (`suppliers.py:321–412`) and `GET/POST /api/v1/documents` (`documents.py:58–178`). Zero canonical ingestion/sync/webhook/quarantine endpoints exist yet. |
| **Backend Automated Test Suite** | `backend/tests/conftest.py`, `test_milestone_1.py`, `test_canonical_schema_2b.py` | **Implemented & Verified** | 13/13 pytest passing on isolated PostgreSQL 16 `supplier_contract_control_test` (7 Task 2B suites + 6 Milestone 1 tests; metadata-only safe truncation with `*_test` guard). |
| **Task 1 Frontend Financial Hardening & Vitest** | `src/domain/moneyMath.ts`, `src/domain/evidenceCorrelationEngine.ts`, `src/domain/__tests__/*.test.ts`, `src/integrations/__tests__/sccSourceAdapter.test.ts` | **Implemented & Verified** | Cent-safe `ROUND_HALF_UP`, quality-aware payable/hold waterfall, partial-qty price overcharge (F2), over-delivery (F3), post-CAPA QMS re-inspection (F7), duplicate/FX checks; 20/20 Vitest passing. |
| **4 Frontend Source Simulators** | `src/simulators/erp/erpStore.ts` (`sim_erp_state_v1`), `src/simulators/email/emailStore.ts` (`sim_email_state_v1`), `src/simulators/qms/qmsStore.ts` (`sim_qms_state_v1`), `src/simulators/documents/documentStore.ts` (`sim_dms_state_v1`) | **Mock / Prototype** | Independent client-side TypeScript stores persisted solely in browser `window.localStorage`. Legacy `src/mocks/workspaceDemoStore.ts` is now a 16-line re-export shim. |
| **Simulated n8n Event Bus & Read-Only Source Adapter** | `src/integrations/n8nOrchestrationAdapter.ts` (`sim_n8n_event_bus_v1`), `src/integrations/sccSourceAdapter.ts` | **Mock / Prototype** | In-browser event bus simulating 4 n8n routes (`WF-ERP-01`, `WF-MAIL-02`, `WF-QMS-03`, `WF-DMS-04`) pointing to planned `/api/v1/ingestion/*` endpoints. `sccSourceAdapter` reads all 4 stores read-only. |
| **Frontend Service Layer & Mock Repository** | `src/services/{apiClient,enterpriseService,rulesAndIntegrationsService,ingestionService,reconciliationService,assuranceEngineService}.ts`, `src/mocks/mockRepository.ts` | **Mock / Prototype** | `apiClient.ts` supports Live Mode (no silent fallback) vs. Mock Mode. `enterpriseService.ts` and `rulesAndIntegrationsService.ts` declare planned `/integrations/*`, `/data-mapping/*`, `/documents/ingestion-queue/*` endpoints backed by in-memory `mockRepository.ts`. |
| **Backend Integration Gateway, Source Adapters, Ingestion Pipeline & Deterministic Reconciliation Engine** | *(None in `backend/app/`)* | **Designed / Proposed** | Schema tables exist in PostgreSQL (Task 2B); Python adapter contracts, gateway endpoints, workers, and deterministic Python reconciliation engine do not yet exist. |
| **Real n8n, MCP Servers/Clients, S3 Object Storage, Docling/OCR, LangGraph, pgvector** | *(None in repo)* | **Proposed for Future** | Not installed, configured, or implemented. Explicitly deferred to later phases. |

---

## 3. Current Architecture and Implementation Status

```
[CURRENT STATE — VERIFIED]

Frontend (React + TypeScript + Vite)                     Backend (FastAPI + SQLAlchemy 2 + PostgreSQL 16)
├── Live Mode (via apiClient.ts, JWT Bearer) ──────────► 29 REST endpoints (Auth, Suppliers, Contracts,
│   └── Strictly calls FastAPI; no silent mock fallback   Obligations, Docs metadata, Cases FSM, Workflows, Audit)
│                                                         └── PostgreSQL 16 (40 tables, 38 RLS, 2 triggers)
└── Mock / Simulator Mode (client-side only)                  ├── 22 Milestone 1 tables (actively used by APIs)
    ├── mockRepository.ts (in-memory stateful demo)           └── 18 Task 2B canonical tables (schema verified;
    ├── 4 independent browser localStorage stores                 0 ingestion/sync/reconciliation endpoints yet)
    │   (sim_erp, sim_qms, sim_email, sim_dms)
    ├── n8nOrchestrationAdapter.ts (sim_n8n_event_bus_v1)
    └── sccSourceAdapter.ts -> evidenceCorrelationEngine.ts (client-side deterministic evaluation)
```

**Critical Boundary Finding:** Today there is a clean separation inside the frontend between the 4 simulated source systems and SCC (`sccSourceAdapter.ts`), AND a verified 40-table multi-tenant PostgreSQL schema on the backend—**but no backend ingestion bridge exists yet**. The backend must NEVER read browser `localStorage`; instead, Task 2C.2+ introduces backend `SourceAdapter` implementations and FastAPI ingestion APIs that populate the 18 Task 2B canonical tables under strict RLS and idempotency controls.

---

## 4. Source-System Ownership Matrix

SCC enforces strict integration-first data ownership. External enterprise systems remain authoritative for their operational records; SCC stores normalized projections, immutable ingestion provenance, cross-system links, and its own assurance lifecycle records:

| Source System | Authoritative Business Records Owned Externally | SCC Normalized Projection Tables (Read-Only From Source Perspective) | SCC-Owned Assurance & Governance Data (SCC Authoritative) | Write-Back Policy |
|---|---|---|---|---|
| **ERP** *(SAP S/4HANA, SAP ECC, Oracle Fusion, Dynamics; dev sim: ApexERP)* | Vendor master, Purchase Orders, PO lines, Goods Receipts, GRN lines, AP Invoices, Credit/Debit Notes, Payments | `external_entity_mappings`, `external_master_mappings`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `payment_references` | `suppliers` (SCC monitoring profile & risk score), `assurance_runs`, `assurance_checks`, `assurance_cases`, `recovery_claims` | **Read-only ingestion** in 2C. Any future AP hold/credit memo posting requires explicit human approval + separate outbound action adapter. |
| **QMS** *(ETQ Reliance, TrackWise, SAP QM; dev sim: ApexQMS)* | Incoming inspection lots, accepted/rejected quantities, lab test specs, Non-Conformance Reports (NCRs), CoA/MTC lab certificates | `quality_inspections`, `non_conformance_reports`, `documents` (certificates linked via `certificate_document_id`) | Quality-pending financial hold classification, `evidence_items`, `assurance_cases` (`capa_completed` gate) | **Read-only ingestion.** SCC never alters QMS lot dispositions or NCR records. |
| **Email** *(Microsoft Exchange/Graph, Gmail; dev sim: ApexMail)* | Supplier communication threads, messages, headers, timestamps, attachments | `supplier_email_messages`, `email_attachments` | `evidence_relation` classification (`SUPPORTS_CONTRACT`, `CONTRADICTS_CONTRACT`, `CLARIFICATION`), `correlation_links`, `evidence_items` | **Read-only ingestion.** Future supplier clarification emails sent via controlled workflow/n8n outbound connector. |
| **DMS / CLM** *(SharePoint, OneDrive, Icertis, Sirion CLM, Ariba; dev sim: ApexDMS)* | Executed contracts, amendments, rate schedules, PDF invoices, delivery notes, certificates, document versions | `documents`, `external_master_mappings` (`CONTRACT`), `contract_versions` (synced snapshots) | `obligations` (AI-extracted drafts requiring **human verification** before `VERIFIED_ACTIVE`), `evidence_items` | **Read-only ingestion.** Original files & versions remain owned by DMS/CLM; SCC stores immutable checksums & S3/source references. |
| **SCC Core Platform** | *(Authoritative owner)* | *(Consumes all projections above)* | `source_systems`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events`, `quarantined_records`, `correlation_links`, `assurance_runs`, `assurance_checks`, `assurance_cases`, `evidence_items`, `recovery_claims`, `approval_workflows`, `audit_logs` | Single write authority via FastAPI + PostgreSQL 16 + RBAC + SoD + RLS. |

---

## 5. Target Integration Architecture

SCC adopts a **10-layer modular monolith architecture** inside FastAPI (`backend/app/modules/integrations/`, `backend/app/modules/ingestion/`, `backend/app/modules/correlation/`, `backend/app/modules/assurance/`), with strict interface boundaries enabling future microservice extraction without rewriting domain logic.

| Layer | Responsibility | Primary Inputs → Outputs | Ownership & Failure Handling | Security & Adjacent Interface |
|---|---|---|---|---|
| **1. Source Systems** | Authoritative ERP, QMS, Email, DMS/CLM systems (or future mock simulator HTTP endpoints). | Operational business mutations → Webhooks, REST/OData responses, SFTP/bulk files. | External authority. Outages must degrade connector health (`DEGRADED`), **never** flag supplier non-compliance. | TLS 1.2+, OAuth2/mTLS/HMAC credentials held outside SCC DB. |
| **2. Connector / Adapter Layer** | Vendor-specific transport, auth, pagination, rate-limit backoff, and payload extraction implementing `SourceAdapter` protocol. | Source configs + watermarks → Standardized `RawSourceEventEnvelope[]`. | Translates vendor schemas (e.g., SAP `EKKO`/`EKPO`, Oracle AP) without leaking vendor field names upward. Transient HTTP 429/5xx → exponential backoff + retry; 401/403 → `CREDENTIAL_EXPIRED`. | Per-connector least-privilege read scopes; SSRF URL allowlist; KMS secret fetch at runtime. |
| **3. Integration Gateway** | Unified FastAPI ingress for webhooks, scheduled poll triggers, manual sync triggers, and controlled bulk imports. | Signed webhooks / authenticated API calls → Authenticated, rate-limited intake requests + `ingestion_batches` record. | Validates HMAC webhook signatures / JWT RBAC (`integrations:sync`), enforces payload size & content-type caps, checks HTTP `idempotency_keys`. | Tenant-scoped routing; strict `set_rls_org_context(db, org_id)` before any DB write; emits `audit_logs`. |
| **4. Ingestion & Normalization Layer** | Forensic intake, deduplication, schema validation, UOM/ISO-4217 normalization, sign normalization, and quarantine routing. | `RawSourceEventEnvelope` → Immutable `ingestion_events` row + normalized canonical DTOs OR `quarantined_records`. | Enforces `uq_ingestion_events_org_src_evt` + `payload_sha256` conflict detection (`HTTP 409 EVENT_PAYLOAD_CONFLICT`). Invalid/out-of-order records route to `quarantined_records` without crashing batches. | Preserves `trg_ingestion_events_immutable`; never mutates `raw_payload` or deletes events. |
| **5. Canonical Enterprise Data Layer** | Transactional PostgreSQL upsert of normalized snapshots into the 18 Task 2B tables + 3 extended tables. | Normalized canonical DTOs → Committed PostgreSQL rows in `purchase_orders`, `goods_receipts`, `quality_inspections`, `supplier_invoices`, `supplier_email_messages`, etc. | Enforces composite FKs, ISO-4217 checks, invoice header/line balance checks, QMS re-inspection superseding (`is_latest`), and `source_sync_checkpoints` advancement only after commit. | PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` (`app.current_org_id`) + composite `(organization_id, id)` FKs. |
| **6. Evidence & Provenance Layer** | Links documents, email attachments, SHA-256 checksums, object-storage keys, and immutable source snapshots. | Synced documents / attachments / canonical snapshots → `documents`, `email_attachments`, `evidence_items` (native composite FKs). | Separates metadata (PostgreSQL) from binary blobs (future S3-compatible object storage). Versioned documents preserve `superseded_by_id` lineage. | Checksum verification (`sha256_digest`); file MIME allowlist; tenant-prefixed object keys (`org/{org_id}/...`). |
| **7. Cross-System Identity Resolution & Correlation** | Resolves external vendor/contract/plant/SKU IDs and builds explicit cross-system `correlation_links` edges. | Canonical rows + `external_entity_mappings` + `external_master_mappings` → Linked parent FKs + `correlation_links`. | Ambiguous/unmapped identities quarantine for human mapping (`mapping:resolve_quarantine`). Enforces 6-point polymorphic validation protocol on `correlation_links`. | Same-transaction RLS existence checks on both `from_entity` and `to_entity`; `AI_PROPOSED` defaults `UNVERIFIED`. |
| **8. Deterministic Assurance Evaluation** *(Task 2C.3+)* | Authoritative Python `Decimal` rules comparing Contract → Obligation → PO → GRN → QMS → Invoice → Credit Note → Payment. | Correlated canonical graph + `VERIFIED_ACTIVE` obligations → `assurance_runs`, `assurance_checks` (`PASS` / `INCOMPLETE_PENDING` / `POTENTIAL_EXCEPTION`). | Zero LLM financial math. Missing/pending QMS or delayed GRNs produce `INCOMPLETE_PENDING` / `quality_pending_qty`, never confirmed breach. | Deduplicated via `assurance_runs.dedupe_key` and `assurance_checks.dedupe_key`; replay-safe. |
| **9. SCC Case & Investigation Layer** *(Milestone 1 Implemented)* | 10-state `CaseLifecycleState` FSM, human evidence verification, supplier clarification, CAPA, SoD recovery approvals, Verified Closure. | `POTENTIAL_EXCEPTION` checks → `assurance_cases`, `evidence_items`, `approval_workflows`, `recovery_claims`, `audit_logs`. | Existing FSM guards (`fsm.py`) block `EVIDENCE_INSUFFICIENT → CONFIRMED_NON_COMPLIANCE` and enforce 4 closure gates. | RBAC + DB-enforced SoD (`ck_approvals_segregation_of_duties`) + append-only `audit_logs`. |
| **10. Agent Access & Workflow Orchestration** *(Future)* | Controlled AI investigation/explanation via **MCP** tools; scheduled notifications/escalations/external handoffs via **n8n**. | Read-only MCP tool queries & SCC domain events → Explained investigation drafts, workflow notifications, human-approved external actions. | Neither n8n nor MCP bypasses FastAPI write authority, RLS, RBAC, or deterministic financial rules. | Scoped tenant tokens, tool allowlists, human-in-the-loop approval gates, full audit trail. |

---

## 6. Mermaid Architecture & Lifecycle Diagrams

### 6.1 Target 10-Layer Enterprise Integration Architecture

```mermaid
flowchart TB
    subgraph L1["1. Independent Enterprise Source Systems (Authoritative Owners)"]
        ERP["ERP / AP / WMS\n(SAP S/4HANA, Oracle, Dynamics\nor Mock ERP Adapter)"]
        QMS["QMS\n(ETQ Reliance, SAP QM\nor Mock QMS Adapter)"]
        MAIL["Enterprise Email\n(Exchange / Graph, Gmail\nor Mock Mail Adapter)"]
        DMS["DMS / CLM\n(SharePoint, Icertis, Sirion\nor Mock DMS Adapter)"]
    end

    subgraph L2["2. Connector / Adapter Layer (SourceAdapter Protocol)"]
        AD_ERP["ERP Adapter"]
        AD_QMS["QMS Adapter"]
        AD_MAIL["Email Adapter"]
        AD_DMS["DMS / CLM Adapter"]
        KMS["Future KMS / Secrets Manager\n(Runtime Credential Fetch)"]
    end

    subgraph L3["3. FastAPI Integration Gateway (Tenant Context + Auth + HMAC + Rate Limit)"]
        WH["Webhook Ingress\nPOST /api/v1/integrations/webhooks/{source}"]
        SYNC["Sync & Batch Control\nPOST /api/v1/integrations/sources/{id}/sync"]
        IMP["Controlled Bulk Import\nPOST /api/v1/integrations/imports"]
    end

    subgraph L4["4. Ingestion & Normalization Pipeline (Idempotent & Forensic)"]
        EVT["Immutable Event Intake\ningestion_events (trg_ingestion_events_immutable)"]
        NORM["Validation, ISO-4217, UOM & Sign Normalization"]
        IDRES["7. Identity Resolver\nexternal_entity_mappings + external_master_mappings"]
        QUAR["Quarantine Queue\nquarantined_records (Replayable)"]
    end

    subgraph L5["5 & 6. Canonical PostgreSQL 16 + RLS (40 Tables / 38 RLS Policies)"]
        CAN_PROC["Procurement\npurchase_orders / lines\ngoods_receipts / lines"]
        CAN_QMS["Quality\nquality_inspections\nnon_conformance_reports"]
        CAN_FIN["Finance\nsupplier_invoices / lines\npayment_references"]
        CAN_COM["Docs & Comms\ndocuments, supplier_email_messages\nemail_attachments"]
        CORR["correlation_links\n(6-Point Validated Edges)"]
        OBJ["Future S3-Compatible\nObject Storage (Binaries)"]
    end

    subgraph L8["8 & 9. SCC Authoritative Assurance & Governance Engine"]
        DET["Deterministic Decimal Assurance Engine\nassurance_runs -> assurance_checks"]
        CASE["10-State Case FSM, Evidence Verification,\nSoD Approvals & Verified Closure\nassurance_cases, evidence_items, audit_logs"]
    end

    subgraph L10["10. Future Orchestration & Agent Layer (Boundaries Only)"]
        N8N["Future n8n\n(Triggers, Schedules, Notifications)"]
        MCP["Future MCP Tools\n(Scoped Read/Investigate Access)"]
    end

    ERP --> AD_ERP
    QMS --> AD_QMS
    MAIL --> AD_MAIL
    DMS --> AD_DMS
    KMS -.-> L2

    AD_ERP --> WH & SYNC
    AD_QMS --> WH & SYNC
    AD_MAIL --> WH & SYNC
    AD_DMS --> WH & SYNC & IMP

    WH & SYNC & IMP --> EVT
    EVT --> NORM
    NORM --> IDRES
    NORM -- "Invalid / Conflict / UOM" --> QUAR
    IDRES -- "Unmapped Vendor/Contract\nor Missing Parent PO" --> QUAR
    QUAR -. "Human Map + Replay" .-> NORM

    IDRES --> CAN_PROC & CAN_QMS & CAN_FIN & CAN_COM
    CAN_COM -. "Binary Pointer" .-> OBJ
    CAN_PROC & CAN_QMS & CAN_FIN & CAN_COM --> CORR
    CORR --> DET
    DET --> CASE

    N8N -. "Orchestrates Sync / Escalations" .-> SYNC
    CASE -. "Domain Events" .-> N8N
    MCP -. "Scoped Queries via FastAPI" .-> CORR & CASE
```

### 6.2 Event Ingestion, Idempotency, Conflict & Quarantine Sequence

```mermaid
sequenceDiagram
    autonumber
    participant SRC as Source System / Adapter
    participant GW as FastAPI Integration Gateway
    participant DB as PostgreSQL 16 (RLS Active)
    participant NORM as Normalization & Identity Resolver
    participant QUAR as quarantined_records
    participant DET as Assurance Trigger (Task 2C.3+)

    SRC->>GW: Deliver Event Envelope (HMAC sig + X-Event-Id + Payload)
    GW->>GW: Verify HMAC/Auth, Size Limit, Tenant Context (set_rls_org_context)
    GW->>DB: SELECT ingestion_events WHERE (org_id, source_system_id, external_event_id)

    alt Event ID exists AND payload_sha256 MATCHES
        GW-->>SRC: 200 OK (Idempotent Duplicate Ignored — Zero Mutation)
    else Event ID exists AND payload_sha256 DIFFERS
        GW->>QUAR: INSERT quarantined_records (EVENT_PAYLOAD_CONFLICT)
        GW->>DB: INSERT audit_logs (outcome='Flagged')
        GW-->>SRC: 409 Conflict (EVENT_PAYLOAD_CONFLICT — Original Event Preserved)
    else New Event ID
        GW->>DB: INSERT ingestion_events (status='RECEIVED', immutable payload)
        GW->>NORM: Validate Schema, ISO-4217, UOM, Sign & Resolve Master IDs
        alt Unmapped Supplier/Contract OR Missing Parent PO OR Invalid UOM
            NORM->>QUAR: INSERT quarantined_records (status='OPEN')
            NORM->>DB: UPDATE ingestion_events SET processing_status='QUARANTINED'
            GW-->>SRC: 202 Accepted (Quarantined for Review / Replay)
        else Validation & Identity Resolution Succeeded
            NORM->>DB: Upsert Canonical Row(s) + correlation_links (Composite FKs + RLS)
            NORM->>DB: UPDATE ingestion_events SET processing_status='PROCESSED', processed_at=now()
            NORM->>DB: Advance source_sync_checkpoints (within same DB transaction)
            NORM-->>DET: Enqueue Deterministic Assurance Check (PO / Contract Scope)
            GW-->>SRC: 202 Accepted (Processed)
        end
    end
```

---

## 7. Integration Pattern Decision Matrix

Because manufacturing enterprises run mixed landscapes (cloud ERP + legacy on-premise SAP ECC + Exchange + SharePoint + local lab QMS), SCC must never assume real-time webhooks exist everywhere.

| Pattern | When to Use | Advantages | Limitations & Mitigations | SCC Schema Support (Task 2B) |
|---|---|---|---|---|
| **Webhooks / Event-Driven Push** | Modern SaaS ERP/CLM/QMS/Email supporting signed outbound webhooks (e.g., Coupa, Microsoft Graph subscriptions, SharePoint webhooks, SAP Event Mesh). | Near-real-time discrepancy detection; low polling overhead; natural event IDs. | Out-of-order delivery, duplicate bursts, dropped deliveries during outages. Mitigate via `ingestion_events` deduplication + `quarantined_records` replay + daily reconciliation poll. | `ingestion_events` (`external_event_id`), `source_systems` (`integration_mode='WEBHOOK'`) |
| **Incremental Watermark Polling** | Legacy/on-premise ERP, WMS, QMS lacking webhooks (SAP ECC RFC/OData, Oracle Fusion REST, ETQ API). | Works with almost every enterprise API; predictable load; self-healing on restart. | Polling lag (5 min–4 hr); clock skew on `updated_at` filters. Mitigate via **overlap lookback window** (e.g. `last_watermark_ts - 5 min`) relying on idempotent upserts. | `source_sync_checkpoints` (`last_watermark_ts`, `last_cursor_token`), `ingestion_batches` (`SCHEDULED_POLL`) |
| **REST API Point-Fetch** | On-demand investigation enrichment, missing parent PO/GRN hydration, connection validation, attachment download. | Exact targeted retrieval; avoids pulling full tables during single-case investigations. | Rate-limited by source API; must respect `Retry-After` headers and circuit breakers. | `source_systems` (`REST_API`) |
| **Historical Batch Ingestion** | Initial tenant onboarding (e.g., 12–24 months historical POs/GRNs/Invoices/Contracts) and post-outage catch-up. | High-throughput controlled backfill with explicit date window (`watermark_from`..`watermark_to`) and progress counters. | Can overwhelm source ERP if unthrottled; run off-peak in chunked date windows. | `ingestion_batches` (`HISTORICAL_BACKFILL`) |
| **Controlled File-Based / SFTP Import** | Exception-only fallback for suppliers/plants without APIs (CSV/XLSX/PDF bundles via SFTP or controlled UI upload). | Covers 100% of long-tail manufacturing sites without forcing ERP replacement. | Manual/scheduled latency; higher schema error rate. **Never** the default onboarding model; validates strictly through the same normalization & quarantine pipeline. | `ingestion_batches` (`MANUAL_UPLOAD`), `source_systems` (`SFTP` / `MANUAL_IMPORT`) |
| **Reconciliation Sweep Jobs** | Nightly/weekly lightweight ID/count/watermark sweep across active connectors. | Detects silently dropped webhooks, missed deletes/cancellations, or drifted counts. | Read-only overhead on source system; restrict to rolling 7–30 day windows. | `ingestion_batches` (`SCHEDULED_POLL`) + `source_sync_checkpoints` |

**Recommended Default Strategy:**
1. **Primary:** Signed **Webhooks/Events** wherever the source natively supports reliable push delivery.
2. **Secondary / Fallback:** **Incremental Watermark Polling** (with overlap window + cursor pagination) wherever webhooks are unavailable.
3. **Onboarding & Recovery:** **Historical Batch Ingestion** for initial lookback and controlled file/SFTP import strictly as an exception path.
4. **Safety Net:** **Nightly Reconciliation Sweeps** comparing source record counts/timestamps against canonical tables to catch missed events.

---

## 8. Source Adapter Contract

Every enterprise connector—and every future mock/simulator backend adapter—implements one uniform internal contract so vendor-specific schemas (SAP `EKKO`/`EKPO`/`MSEG`/`RBKP`, Oracle Fusion AP, Microsoft Graph JSON, SharePoint DriveItems) **never leak** into SCC's core ingestion, correlation, or assurance modules.

### Conceptual Python Protocol *(Design Proposal Only — Not Implemented)*

```python
from datetime import datetime
from typing import Any, AsyncIterator, Literal, Optional, Protocol
from uuid import UUID

SourceEntityType = Literal[
    "SUPPLIER", "CONTRACT", "PLANT", "LEGAL_ENTITY", "MATERIAL_SKU",
    "PURCHASE_ORDER", "GOODS_RECEIPT", "QUALITY_INSPECTION", "NCR",
    "SUPPLIER_INVOICE", "PAYMENT_REFERENCE", "EMAIL_MESSAGE", "DOCUMENT",
]

class SourceCapabilities(Protocol):
    supported_entities: frozenset[SourceEntityType]
    supports_webhooks: bool
    supports_incremental_watermark: bool
    supports_cursor_pagination: bool
    supports_point_fetch: bool
    max_page_size: int
    rate_limit_rpm: int

class SyncPageResult(Protocol):
    events: list[dict[str, Any]]          # Standardized IngestionEventEnvelope payloads
    next_cursor: Optional[str]
    max_source_updated_at: Optional[datetime]
    has_more: bool

class SourceAdapter(Protocol):
    """Uniform contract implemented by SAP, Oracle, ETQ, Exchange, SharePoint, and Mock adapters."""

    adapter_vendor_type: str              # Matches source_systems.vendor_type

    async def validate_connection(self, ctx: "ConnectorContext") -> "ConnectionHealthResult":
        """Verify reachability, runtime KMS credentials, and least-privilege read scopes."""

    async def get_capabilities(self, ctx: "ConnectorContext") -> SourceCapabilities:
        """Declare supported entities, pagination mode, webhook support, and rate limits."""

    async def discover_entities(self, ctx: "ConnectorContext") -> list["DiscoveredEntitySummary"]:
        """List accessible company codes, plants, document libraries, or mailboxes for scoping."""

    async def fetch_incremental(
        self,
        ctx: "ConnectorContext",
        entity_type: SourceEntityType,
        *,
        since_watermark: Optional[datetime],
        cursor: Optional[str] = None,
        page_size: int = 200,
    ) -> SyncPageResult:
        """Fetch one paginated slice of created/updated source records since checkpoint."""

    async def fetch_by_external_id(
        self,
        ctx: "ConnectorContext",
        entity_type: SourceEntityType,
        external_record_id: str,
    ) -> Optional[dict[str, Any]]:
        """Point-fetch a single authoritative record for on-demand hydration or quarantine replay."""

    def verify_and_parse_webhook(
        self,
        ctx: "ConnectorContext",
        headers: dict[str, str],
        raw_body: bytes,
    ) -> list[dict[str, Any]]:
        """Validate HMAC/JWT webhook signature and parse vendor payload into IngestionEventEnvelopes."""

    def normalize_record(
        self,
        entity_type: SourceEntityType,
        raw_payload: dict[str, Any],
    ) -> "NormalizedCanonicalBundle":
        """Pure, side-effect-free translation from vendor JSON -> SCC canonical DTOs (no DB writes)."""
```

### Cross-Cutting Adapter Guarantees
- **Pagination:** Adapters yield bounded pages (`max_page_size`), returning `next_cursor` so checkpoint updates and partial commits stay resumable.
- **Rate Limits:** Adapters inspect HTTP `429` / `Retry-After` headers and raise typed `TransientSourceError(retry_after_seconds=...)` rather than blocking FastAPI worker threads.
- **Transient vs. Permanent Failures:**
  - *Transient* (`Timeout`, `429`, `502/503/504`) → schedules backoff retry (`next_retry_at`), increments `source_sync_checkpoints.consecutive_failures`, degrades health to `DEGRADED` after threshold.
  - *Permanent Auth* (`401`, `403`, revoked OAuth refresh token) → immediately transitions `source_systems.connection_status = 'CREDENTIAL_EXPIRED'`, stops retry storm, emits `Flagged` `audit_logs` alert.
  - *Permanent Data/Schema* (`400`, missing mandatory field, invalid ISO-4217 currency) → routes individual record to `quarantined_records` without failing the entire batch.

---

## 9. Canonical Schema Mapping

Every mapping below uses **only verified Task 2B tables and columns** (`backend/app/models/canonical.py` & `entities.py`). Zero columns are invented; missing columns are explicitly flagged in Section 20.

### 9.1 Integration Control Plane (`source_systems`, `external_master_mappings`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events`, `quarantined_records`)
- **`source_systems`:** Tenant-scoped connector definition keyed by `(organization_id, system_code)`. Owns `domain_type`, `vendor_type`, `integration_mode`, `external_tenant_ref`, `is_simulated`, `connection_status`, `sync_schedule`, `last_sync_at`, non-secret `config_metadata`.
- **`external_entity_mappings` (Extended — Supplier-Only):** Maps `(organization_id, source_system_id, external_vendor_id)` → `suppliers(organization_id, id)` (`supplier_id NOT NULL` preserved). Stores `external_contract_ref`, `business_unit`, `sync_cadence`, `verified`, `external_version`, `first_seen_at`, `source_updated_at`, `raw_metadata`.
- **`external_master_mappings` (New — Non-Supplier Masters):** Maps `(organization_id, source_system_id, entity_type, external_entity_id)` → mutually exclusive native composite FK (`contract_id`, `plant_id`, `legal_entity_id`, or `internal_sku_code`) enforced by `ck_ext_master_map_target_arc`.
- **`ingestion_batches` / `source_sync_checkpoints` / `ingestion_events` / `quarantined_records`:** Track every sync job, per-entity watermark/cursor, immutable raw event (`payload_sha256`, `raw_payload`, `processing_status`, `retry_count`, `next_retry_at`), and quarantined exception ticket.

### 9.2 Source-to-Canonical Entity Mapping Matrix

| Source Domain & Record | Canonical Table(s) | External Identity & Uniqueness | Required Parent Relationships (Composite FKs) | Provenance & Precision Fields | Validation & Quarantine Conditions |
|---|---|---|---|---|---|
| **ERP: Purchase Order & Lines** | `purchase_orders`, `purchase_order_lines` | `uq_purchase_orders_org_src_ext (organization_id, source_system_id, external_record_id)` + `uq_purchase_orders_org_po_number`; lines by `(organization_id, purchase_order_id, line_number)` | `supplier_id` *(req)*, `contract_id` *(opt)*, `plant_id` *(opt)*, `source_system_id`, `ingested_event_id` | `source_currency`, `currency` (ISO-4217), `source_total_amount`, `ordered_qty NUMERIC(18,4)`, `po_unit_price`, `source_uom`, `uom`, `uom_conversion_factor NUMERIC(18,6)`, `inspection_required`, `external_version`, `first_seen_at`, `last_synced_at` | `UNMAPPED_SUPPLIER`, `UNMAPPED_CONTRACT` (when contract ref provided but unmapped), `INVALID_CURRENCY`, `ordered_qty <= 0`, `SCHEMA_VALIDATION_ERROR`. |
| **ERP / WMS: Goods Receipt & Lines** | `goods_receipts`, `goods_receipt_lines` | `uq_goods_receipts_org_src_ext` + `uq_goods_receipts_org_grn_number`; lines by `(organization_id, goods_receipt_id, line_number)` | `supplier_id` *(req)*, **`purchase_order_id` *(req — D2)***, `purchase_order_line_id` *(req on line)*, `plant_id` *(opt)*, `document_id` *(opt)* | `received_qty NUMERIC(18,4)`, `source_reported_accepted_qty` *(never trusted as QMS-accepted when `inspection_required=true`)*, `source_reported_rejected_qty`, `source_uom`, `uom`, `uom_conversion_factor`, `receipt_status`, `source_inspection_status` | **`MISSING_PARENT_PO`** (out-of-order GRN → quarantined for automatic replay once PO lands), `MISSING_PARENT_PO_LINE`, `UOM_MISMATCH`, `received_qty <= 0`. |
| **QMS: Inspection Lot / Re-Inspection** | `quality_inspections` | `uq_quality_inspections_org_src_ext` + `uq_quality_inspections_org_lot` | `supplier_id`, `purchase_order_id`, `goods_receipt_id` *(req)*, `goods_receipt_line_id` *(opt)*, `certificate_document_id` *(opt)*, `supersedes_inspection_id` *(opt self-FK)* | `inspected_qty`, `accepted_qty`, `rejected_qty` (`accepted + rejected <= inspected`), `disposition`, `is_latest`, `measured_spec`, `required_spec`, `certificate_ref`, `source_uom`, `uom` | `MISSING_PARENT_GRN`, `MISSING_PARENT_PO`, `accepted + rejected > inspected`, `UOM_MISMATCH`, unknown superseded lot ID. |
| **QMS: Non-Conformance Report** | `non_conformance_reports` | `uq_ncrs_org_src_ext` + `uq_ncrs_org_number` | `supplier_id` *(req)*, `contract_id`, `purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `linked_case_id` *(all opt)* | `severity`, `defect_category`, `defect_details`, `rejected_qty`, `source_currency`, `currency` (ISO-4217), `source_estimated_scrap_amount`, `ncr_status`, `opened_date`, `closed_date` | `UNMAPPED_SUPPLIER`, `INVALID_CURRENCY`, negative scrap/qty. |
| **ERP AP: Invoice, Credit Note, Debit Note & Lines** | `supplier_invoices`, `supplier_invoice_lines` | `uq_supplier_invoices_org_src_ext` *(non-unique `invoice_number` & `duplicate_fingerprint` by design!)*; lines by `(organization_id, invoice_id, line_number)` | `supplier_id` *(req)*, `contract_id` *(opt)*, `purchase_order_id` *(opt for non-PO/service invoices)*, `related_invoice_id` *(opt self-FK, memo-only)*, `document_id` *(opt)*; lines → `purchase_order_line_id`, `goods_receipt_line_id` *(opt)* | Verbatim `source_currency`, `source_subtotal_amount`, `source_tax_amount`, `source_total_amount` + normalized `currency` (ISO-4217), `signed_subtotal_amount`, `signed_tax_amount`, `rounding_adjustment_amount`, `signed_total_amount`, `duplicate_fingerprint`; lines add `charge_type`, `billed_qty`, `billed_unit_price`, `tax_code`, `tax_rate_pct` | `UNMAPPED_SUPPLIER`, `INVALID_CURRENCY`, header/line balance violation, sign violation (`CREDIT_NOTE` positive), `INVOICE` with `related_invoice_id`, `related_invoice_id` pointing to non-`INVOICE` or different supplier/currency, `UOM_MISMATCH`. |
| **ERP AP: Payment Reference** | `payment_references` | `uq_payment_refs_org_src_ext` | `supplier_id` *(req)*, `invoice_id` *(opt)* | `payment_ref`, `payment_date`, `source_currency`, `currency` (ISO-4217), `paid_amount >= 0`, `payment_method`, `payment_status`, `bank_reference` | `UNMAPPED_SUPPLIER`, `INVALID_CURRENCY`, negative `paid_amount`. |
| **Email: Messages & Attachments** | `supplier_email_messages`, `email_attachments` | `uq_email_messages_org_src_ext` (RFC 5322 `Message-ID` / Graph ID) + `uq_email_messages_org_code`; attachments by `(organization_id, email_message_id, external_attachment_id)` | `supplier_id`, `contract_id`, `purchase_order_id`, `linked_case_id` *(all opt)*; attachments → `email_message_id` *(req)*, `document_id` *(opt)* | `external_thread_id`, `in_reply_to_ref`, `folder`, `sender_address`, `recipient_addresses`, `cc_addresses`, `subject`, `body_preview`, `body_text`, `sent_at`, `evidence_relation`; attachments store `sha256_digest`, `storage_provider`, `storage_bucket`, `storage_key`, `ingestion_status` | Unparseable RFC headers, disallowed attachment MIME/size, unrecognized sender domain (ingested with `supplier_id=NULL` OR quarantined per tenant policy). |
| **DMS / CLM: Documents** | `documents` *(Extended)* | `uq_documents_org_src_ext` (partial unique) + `uq_documents_org_code` | `supplier_id` *(req — preserved)*, `contract_id` *(opt)*, `superseded_by_id` *(opt)*, plus 5 native canonical FKs (`purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `invoice_id`, `email_message_id`) | `file_name`, `mime_type`, `file_size_kb`, `version`, `sha256_digest`, `storage_provider`, `storage_bucket`, `storage_key`, `source_uri`, `verification_state`, `external_version`, `last_synced_at` | `UNMAPPED_SUPPLIER` (because `documents.supplier_id` stays `NOT NULL` for existing `GET /documents` compatibility → unmapped DMS files quarantine cleanly!), invalid checksum, disallowed MIME type. |
| **SCC Correlation & Case Evidence** | `correlation_links`, `evidence_items` *(Extended)* | `uq_corr_links_org_edge` | `correlation_links`: optional `anchor_po_id`, `anchor_contract_id`, `assurance_case_id`, `verified_by_id`; `evidence_items`: `case_id` *(req)*, `document_id`, `transaction_id`, + 9 native canonical target FKs (`num_nonnulls <= 1`) | `match_method`, `confidence_score`, `verification_status`, `evidence_role`, `provenance_hash`, `source_snapshot`, `verified_by_human`, `verified_at` | Reject invalid entity type, self-loop, cross-tenant target (6-point protocol), or >1 canonical target FK on `evidence_items`. |

---

## 10. Event Envelope and Ingestion Lifecycle

### 10.1 Standard Ingestion Event Envelope *(Design Proposal)*
Every adapter (webhook, incremental poll, batch import, or mock simulator) emits a uniform JSON envelope:

```json
{
  "envelopeSchemaVersion": "1.0",
  "traceId": "trc_01JFK8P3M7N2Q9X4",
  "organizationId": "10000000-0000-4000-8000-000000000001",
  "sourceSystemId": "30000000-0000-4000-8000-000000000001",
  "externalEventId": "SAP-CDHDR-2026-00984122",
  "sourceEntityType": "GOODS_RECEIPT",
  "externalRecordId": "MATDOC-5000481920",
  "externalVersion": "v1",
  "eventType": "GRN_POSTED",
  "sourceOccurredAt": "2026-12-16T14:22:10Z",
  "receivedAt": "2026-12-16T14:22:12Z",
  "payloadSha256": "8b7df143d91c716ecfa5fc1730022f6b421b05cedee8fd52b1fc65a96030ad52",
  "rawPayload": {
    "grnNumber": "GRN-STR-88210",
    "poNumber": "PO-2026-44812",
    "lines": [{ "lineNumber": 1, "sku": "HM-4420-X", "receivedQty": "600.0000", "uom": "PCE" }]
  }
}
```
- **Immutable Event Identity & Payload** *(frozen by `trg_ingestion_events_immutable`)*: `id`, `organization_id`, `source_system_id`, `external_event_id`, `source_entity_type`, `external_record_id`, `external_version`, `event_type`, `payload_sha256`, `raw_payload`, `source_occurred_at`, `received_at`.
- **Mutable Processing & Retry State** *(updatable by ingestion worker)*: `batch_id`, `processing_status`, `retry_count`, `next_retry_at`, `error_code`, `error_message`, `processed_at`.
- *(Schema Note — Gap G1)*: `envelopeSchemaVersion` and `traceId` are not yet dedicated columns on `ingestion_events`; in Task 2C.2 they can be carried inside `raw_payload._envelope` or added via a small Migration `0003` before production rollout.

### 10.2 Seven-Stage Ingestion Lifecycle & All 10 Failure Branches

```
Received ──► Validated ──► Normalized ──► Mapped ──► Persisted ──► Correlated ──► Evaluated
```

| Stage | Action Performed | Failure Branch(es) & Exact System Response |
|---|---|---|
| **1. Received** | Authenticate caller, resolve tenant (`set_rls_org_context`), compute canonical `payload_sha256`, insert `ingestion_events(RECEIVED)`. | **Duplicate event** (same `external_event_id` + same hash) → `200 OK`, no-op, `records_skipped_duplicate++`.<br>**Conflicting event identity** (same `external_event_id` + different hash) → `HTTP 409 EVENT_PAYLOAD_CONFLICT`, insert `quarantined_records`, `Flagged` `audit_logs`, original event untouched! |
| **2. Validated** | Validate envelope schema, mandatory fields, numeric/date parsing, payload size/MIME limits. | **Invalid payload / Schema incompatibility** → `ingestion_events.processing_status = 'QUARANTINED'`, insert `quarantined_records(SCHEMA_VALIDATION_ERROR)` with structured `validation_errors`. |
| **3. Normalized** | Normalize ISO-4217 currency membership, UN/ECE Rec 20 UOM + conversion factor, and invoice/credit-note `signed_*` amounts while preserving verbatim `source_*` values. | **Invalid ISO-4217 currency** → quarantine `INVALID_CURRENCY`.<br>**Invalid / unconvertible UOM** → quarantine `UOM_MISMATCH`.<br>**Currency mismatch** (valid ISO-4217 currency differs from governing contract) → **DO NOT quarantine**; persist faithfully so deterministic engine flags `RULE-FX-MISMATCH-04D`! |
| **4. Mapped** | Resolve `supplier_id`, `contract_id`, `plant_id`, and required parent FKs (`purchase_order_id`, `goods_receipt_id`, `purchase_order_line_id`) via `external_entity_mappings` / `external_master_mappings`. | **Unknown supplier or contract** → quarantine `UNMAPPED_SUPPLIER` / `UNMAPPED_CONTRACT`.<br>**Missing parent record** (e.g., GRN arrives before PO; QMS arrives before GRN) → quarantine `MISSING_PARENT_PO` / `MISSING_PARENT_GRN` (eligible for auto-replay when parent arrives!). |
| **5. Persisted** | Transactional PostgreSQL upsert into canonical table(s), update `ingestion_events(PROCESSED, processed_at)`, increment `ingestion_batches.records_applied`, advance `source_sync_checkpoints`. | **Temporary DB / lock / outage** → rollback transaction, update `ingestion_events(FAILED, retry_count+1, next_retry_at)` with jittered exponential backoff.<br>**Permanent source rejection (401/403 during fetch)** → mark `source_systems.connection_status = 'CREDENTIAL_EXPIRED'`, alert admins, pause polling. |
| **6. Correlated** | Create/refresh explicit `correlation_links` edges (applying 6-point validation protocol) and check whether newly persisted PO/GRN unblocks `MISSING_PARENT_*` rows in `quarantined_records`. | Unresolved cross-system references (e.g., email mentioning unknown PO) are logged as unresolved correlation hints without rolling back the persisted canonical record. |
| **7. Evaluated** *(Task 2C.3+)* | Trigger deterministic Python assurance engine (`assurance_runs` → `assurance_checks`) for affected `(supplier_id, contract_id, purchase_order_id)`. | Technical ingestion remains `PROCESSED` even if assurance evaluation finds `INCOMPLETE_PENDING` or `POTENTIAL_EXCEPTION` (strict separation of ingestion health vs. supplier compliance!). |

---

## 11. Idempotency, Retry, Quarantine and Replay

1. **Duplicate Delivery & External IDs:**
   - Synchronous API calls reuse existing `idempotency_keys` (`backend/app/core/audit.py:56–112`, unique on `(organization_id, idempotency_key, endpoint)`).
   - Asynchronous webhooks/events deduplicate on `uq_ingestion_events_org_src_evt (organization_id, source_system_id, external_event_id)` + `payload_sha256`.
   - Canonical tables deduplicate on `uq_<entity>_org_src_ext (organization_id, source_system_id, external_record_id)`.
2. **Conflicting Event ID With Different Payload Hash:** Never overwrites `ingestion_events.raw_payload` (physically enforced by `trg_ingestion_events_immutable`), never deletes the event, returns `HTTP 409 EVENT_PAYLOAD_CONFLICT`, creates a `quarantined_records` entry for forensic inspection, and appends a `Flagged` row to `audit_logs`.
3. **Source Record Updates & Version Precedence:**
   - For mutable ERP projections (`purchase_orders`, `goods_receipts`, `supplier_invoices`, `payment_references`): update only when incoming `source_updated_at >= existing.source_updated_at` (or `external_version` differs and `source_updated_at` is not older), always keeping `first_seen_at` immutable and advancing `last_synced_at` and `ingested_event_id`.
   - For **QMS re-inspections (`quality_inspections`)**: **never overwrite** prior inspection lots; append a new lot referencing `supersedes_inspection_id` and mark the prior lot `is_latest = false, disposition = 'SUPERSEDED'` inside the same transaction.
4. **Out-of-Order Events:** Early GRNs (`MISSING_PARENT_PO`), early QMS inspections (`MISSING_PARENT_GRN`), or early credit notes referencing an uningested invoice route to `quarantined_records(OPEN)`. When the parent PO/GRN/Invoice is subsequently persisted, an automatic dependency-replay sweep picks up matching `OPEN` quarantine rows for that `(organization_id, source_system_id, external_record_id)` and replays them in a `QUARANTINE_REPLAY` batch!
5. **Retry Scheduling & Backoff:** Transient failures update only mutable `ingestion_events` fields (`processing_status = 'FAILED'`, `retry_count += 1`, `next_retry_at = now() + min(base * 2^retry_count, max_backoff) + jitter`). After `MAX_RETRIES` (e.g., 5), the event transitions to `QUARANTINED` (dead-letter state in `quarantined_records`) so operators can inspect, fix root cause, and trigger controlled replay—**never deleting the original immutable `ingestion_events` row**.
6. **Partial Batch Failure & Checkpoint Advancement:**
   - Each record/page commits independently within an `ingestion_batches` run so one malformed invoice never blocks 199 valid invoices (`status = 'PARTIAL_SUCCESS'`).
   - **High-Watermark Safety Rule:** `source_sync_checkpoints.last_watermark_ts` advances **only up to the highest timestamp strictly preceding any `FAILED` (transient) event in the batch** (quarantined permanent/unmapped records are already captured durably in `quarantined_records`, so they do NOT stall the watermark forever!).
   - On service restart, workers resume cleanly from `source_sync_checkpoints` (`last_watermark_ts - overlap_window` + `last_cursor_token`) and re-scan `ingestion_events WHERE processing_status IN ('RECEIVED', 'FAILED') AND (next_retry_at IS NULL OR next_retry_at <= now())`.
7. **Preventing Duplicate Assurance Findings on Replay:** Downstream `assurance_runs` and `assurance_checks` already enforce `uq_assurance_runs_org_dedupe` and `uq_assurance_checks_org_dedupe` (Milestone 1). Deterministic evaluation keys its dedupe hash on `(contract_id, po_id, rule_code, canonical_state_fingerprint)`, so replaying unchanged events produces zero duplicate checks or duplicate `assurance_cases`.

---

## 12. Identity Resolution and Correlation

### 12.1 Multi-System Resolution Hierarchy
1. **Supplier Identity:** Exact lookup in `external_entity_mappings` by `(organization_id, source_system_id, external_vendor_id)` → fallback to legacy `(organization_id, source_system, external_vendor_id)` → candidate match by normalized `(duns_number, tax_id)` (**never auto-activated if ambiguous**; creates unverified candidate or `UNMAPPED_SUPPLIER` quarantine ticket requiring human verification via `mapping:resolve_quarantine`).
2. **Contract, Plant, Legal Entity & Material SKU Identity:** Exact lookup in `external_master_mappings` by `(organization_id, source_system_id, entity_type, external_entity_id)`. Native composite FKs (`contract_id`, `plant_id`, `legal_entity_id`) guarantee same-tenant integrity.
3. **Transactional Parent-Child & Cross-System Resolution:**
   - **Tier 1 (Deterministic Exact ID — Confidence `1.0000`):** Exact external parent IDs (`po_number`, `grn_number`, `external_line_id`, `related_invoice_id`) within `(organization_id, source_system_id)` or `(organization_id, supplier_id)`.
   - **Tier 2 (Cross-Domain Reference Match — Confidence `0.8500–0.9900`):** e.g., QMS lot referencing `po_number` + `grn_number` across ERP and QMS domains, or Supplier Email referencing `PO-2026-44812` / `INV-RM-90441`.
   - **Tier 3 (AI-Proposed Candidate Match — Confidence `< 0.8500`):** Unstructured PDF/email reference inferred by future Document Intelligence/AI agents; persisted with `match_method = 'AI_PROPOSED'`, `verification_status = 'UNVERIFIED'`, requiring explicit human sign-off before influencing confirmed breach decisions.
4. **Duplicate Detection:**
   - *Technical duplicates* are blocked at `ingestion_events` (`uq_ingestion_events_org_src_evt`) and canonical natural keys (`uq_*_org_src_ext`).
   - *Commercial duplicate invoices* (distinct ERP document IDs billing the same goods twice) are intentionally preserved in `supplier_invoices` and indexed via `ix_invoices_org_dup_fp` (`duplicate_fingerprint`) + `ix_invoices_org_supplier_num` for deterministic detection (`RULE-INV-DUPLICATE-04C`).

### 12.2 Mandatory 6-Point Application Validation Protocol for `correlation_links`
Because `correlation_links` connects arbitrary pairs across 14 entity types via polymorphic `(from_entity_type, from_entity_id)` and `(to_entity_type, to_entity_id)` columns, Task 2C.2+ services MUST enforce all six controls established in Task 2A.1 / 2B:
1. **Closed Registry Dispatch:** Resolve `from_entity_type` and `to_entity_type` strictly through a static `CORRELATION_ENTITY_REGISTRY` dict matching `CORRELATION_ENTITY_TYPES` (`canonical.py:88–103`, also DB-enforced by `ck_corr_links_entity_types`). Reject unknown types with `HTTP 422`.
2. **Same-Transaction RLS Existence Proof:** Under active `set_rls_org_context(db, current_org_id)` (NEVER under `rls_bypass`), execute `SELECT 1 FROM <model> WHERE id = :target_id AND organization_id = :org_id` for BOTH `from_entity_id` and `to_entity_id` inside the same write transaction. Reject missing or cross-tenant IDs with `HTTP 404 CORRELATION_TARGET_NOT_FOUND`.
3. **Anchor Coherence Check:** Validate that optional composite-FK anchors (`anchor_po_id`, `anchor_contract_id`, `assurance_case_id`) match the supplier/contract context of the linked endpoints (unless explicitly flagged `verification_status = 'DISPUTED'` to record a cross-contract misbilling discrepancy).
4. **Human Verification Gate on AI Proposals:** Any row with `match_method = 'AI_PROPOSED'` MUST be inserted with `verification_status = 'UNVERIFIED'`, `verified_by_id = NULL`, `verified_at = NULL`, and may only transition to `VERIFIED` by an actor holding `case:verify_evidence`.
5. **Append-Only Audit Logging:** Every manual creation, human verification, or dispute of a `correlation_links` edge appends an immutable row to `audit_logs`.
6. **Periodic Orphan Integrity Check:** Because canonical records are retained (never hard-deleted), run a scheduled/CI SQL verification per tenant confirming zero dangling `from_entity_id` / `to_entity_id` pointers.

---

## 13. Security and Tenant Isolation

| Security Control | Architectural Requirement | Current Repo Baseline & Future Implementation |
|---|---|---|
| **Tenant-Scoped Source Config & RLS** | Every connector, batch, checkpoint, event, quarantine ticket, and canonical row is bound to `organization_id` and guarded by PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` (`app.current_org_id`) + composite FKs. | **Implemented in Task 2B** across all 38 tenant-scoped tables. Background poll/replay workers MUST call `set_rls_org_context(db, org_id)` per job and `clear_rls_context(db)` in `finally` (never leave `app.rls_bypass = 'on'` during normalization). |
| **RBAC & Least Privilege** | Existing roles in `backend/app/core/security.py:28–106` already define `integrations:configure`, `integrations:sync`, `mapping:edit`, `mapping:resolve_quarantine`. | Enforce `require_permission(...)` on every new integration router endpoint; external ERP/QMS service accounts must request **read-only** scopes (`API_PURCHASEORDER_PROCESS_SRV` read, Graph `Mail.Read`, SharePoint `Sites.Selected`). |
| **Secret Storage & Rotation** | **NEVER store plaintext API keys, passwords, OAuth refresh tokens, or webhook signing secrets in PostgreSQL columns (`source_systems.config_metadata`) or browser `localStorage`.** | Future production design: store only a KMS/Vault pointer (`credential_secret_ref`, e.g., AWS Secrets Manager / Azure Key Vault / HashiCorp Vault ARN) in `source_systems` and resolve short-lived tokens in memory with automatic rotation & zero logging. |
| **Webhook Signature Validation** | Verify HMAC-SHA256 / Ed25519 signature over raw request bytes using constant-time comparison + replay timestamp window (e.g., `±5 min`) BEFORE JSON parsing or DB writes. | Reject unsigned/invalid signatures with `HTTP 401 INVALID_WEBHOOK_SIGNATURE` and log rate-limited security audit event. |
| **Encryption in Transit & at Rest** | Enforce TLS 1.2+/1.3 for all outbound connector calls and inbound webhooks; PostgreSQL disk encryption + KMS-encrypted S3 buckets at rest. | Reject plaintext `http://` external endpoints in production (`ENVIRONMENT == 'production'`). |
| **SSRF & Untrusted Endpoint Protection** | Prevent tenant admins from configuring connectors targeting private RFC 1918, loopback (`127.0.0.1`), link-local (`169.254.169.254` cloud metadata), or internal cluster IPs. | Strict egress URL validator resolving DNS + blocking private/reserved CIDR ranges + explicit tenant domain allowlist (localhost allowed ONLY in `ENVIRONMENT == 'development'` for mock simulator testing). |
| **Rate Limiting & Payload/File Caps** | Per-tenant + per-source webhook rate limits; strict JSON body cap (e.g., `2 MB` per event, `10 MB` per micro-batch) and binary upload cap (e.g., `25 MB`, MIME allowlist: PDF, DOCX, XLSX, CSV, PNG, JPEG, TIFF). | Reject oversized payloads with `HTTP 413` and disallowed MIME types with `HTTP 415` before storage or parsing. |
| **Auditability** | Every connector creation, config update, disconnect, manual sync trigger, quarantine resolution/suppression, replay, and `EVENT_PAYLOAD_CONFLICT` writes an immutable record to `audit_logs` (`trg_audit_logs_immutable`). | Reuses `write_audit_log()` (`backend/app/core/audit.py:14–48`). |

---

## 14. Document and Email Ingestion

### 14.1 Separation of Metadata vs. Binary Object Storage
- **PostgreSQL (`documents`, `email_attachments`):** Stores authoritative metadata, version lineage (`version`, `superseded_by_id`), cryptographic digest (`sha256_digest`), provenance (`source_system_id`, `external_record_id`, `external_version`, `source_uri`), object-storage coordinates (`storage_provider = 's3_compatible'`, `storage_bucket`, `storage_key`), and native composite FKs (`supplier_id`, `contract_id`, `purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, `invoice_id`, `email_message_id`).
- **Binary Object Storage *(Proposed for Future — Not Implemented)*:** Store actual PDFs, DOCX, XLSX, scanned delivery notes, lab certificates, and email attachments in S3-compatible storage (MinIO for local dev, AWS S3 / GCS / Azure Blob in production) under tenant-isolated immutable keys: `org/{organization_id}/{domain}/{year}/{month}/{sha256}_{sanitized_filename}`. Deduplicate identical binaries via `sha256_digest` within tenant scope.

### 14.2 Document & Email Processing Pipeline *(Docling / OCR Proposed for Future)*
1. **Contracts & Amendments (CLM/DMS):** Sync metadata → store versioned PDF in S3 → link `documents.contract_id` + `superseded_by_id` on new revision → future **Docling + OCR** pipeline extracts text/tables and drafts candidate obligations (`activation_state = 'DRAFT_AI_EXTRACTED'`), which **require authorized human verification** (`POST /contracts/{id}/obligations/{id}/verify`) before becoming `VERIFIED_ACTIVE`.
2. **Operational Documents (PO PDFs, Delivery Notes, MTC/CoA Quality Certificates, Invoice/Credit Note PDFs):** Synced from DMS, ERP attachments, or promoted from `email_attachments` (`ingestion_status = 'PROMOTED_TO_DMS'` → `email_attachments.document_id`) and linked natively via `documents.purchase_order_id`, `goods_receipt_id`, `quality_inspection_id`, or `invoice_id` (and `quality_inspections.certificate_document_id` / `supplier_invoices.document_id`).
3. **Supplier Emails & Attachments:** Synced via Graph/Exchange/Gmail incremental delta queries (`external_record_id` = RFC 5322 `Message-ID` / Graph ID; threads reconstructed via `ix_email_org_thread_sent`). Attachments are recorded in `email_attachments` (`DISCOVERED`), virus-scanned, stored in S3, and selectively promoted into `documents` when classified as commercial/quality evidence.
4. **Unmapped Document Guard:** Because `documents.supplier_id` is `NOT NULL` (preserving Milestone 1 `GET /documents`), any DMS file or email attachment whose supplier cannot be resolved routes cleanly to `quarantined_records(UNMAPPED_SUPPLIER)` until mapped, without breaking existing document queries.

---

## 15. n8n and MCP Future Boundaries

Neither **n8n** nor **MCP** is installed, configured, or implemented in this phase. Keeping their boundaries crisp prevents architectural entanglement:

| Dimension | Future **n8n** Role (Workflow Orchestration) | Future **MCP** Role (Controlled Agent Tool Access) | **SCC FastAPI Core** (Always Authoritative) |
|---|---|---|---|
| **Primary Purpose** | External workflow coordination: scheduled sync triggers, multi-channel notifications (Slack/Teams/Email), SLA escalation reminders, supplier clarification dispatch, approved ERP action handoffs. | Standardized, auditable tool interface letting specialized AI agents query permitted SCC/source context and propose investigations or draft summaries. | Canonical enterprise data ingestion, identity resolution, correlation, deterministic `Decimal` financial verification, 10-state Case FSM, SoD approvals, immutable audit trail. |
| **Must NEVER Be** | NOT the canonical database, NOT the authoritative normalization/deduplication engine, NOT the financial calculation authority, NOT a bypass around RLS/RBAC. | NOT the enterprise ingestion pipeline (never replaces REST adapters, webhooks, bulk imports, or polling), NOT authorized to mutate financial ledgers or auto-activate obligations. | NOT the authoritative owner of customer ERP/QMS/Email/DMS master records. |
| **Integration Interface** | Calls SCC FastAPI endpoints using scoped service credentials + `Idempotency-Key`; subscribes to SCC outbound webhook events (e.g., `CASE_ESCALATED`, `CLARIFICATION_REQUESTED`). | Calls SCC read-only / controlled action endpoints (or wraps `SourceAdapter.fetch_by_external_id` read-only) propagating the human user's tenant `organization_id` and RBAC scope. | Enforces JWT/service auth, RLS, RBAC, SoD, and `audit_logs` on every call from both n8n and MCP. |

---

## 16. Simulator Integration Strategy

### Real Architecture of Existing Simulators (Verified)
- `src/simulators/erp/erpStore.ts` (`sim_erp_state_v1`), `src/simulators/qms/qmsStore.ts` (`sim_qms_state_v1`), `src/simulators/email/emailStore.ts` (`sim_email_state_v1`), `src/simulators/documents/documentStore.ts` (`sim_dms_state_v1`), and `src/integrations/n8nOrchestrationAdapter.ts` (`sim_n8n_event_bus_v1`) are **browser-resident TypeScript prototypes** persisted in `window.localStorage`.
- They are **not** separate backend databases or production enterprise systems, and **FastAPI must NEVER attempt to read browser `localStorage`**.

### Recommended Smallest Practical Strategy for Task 2C.2+ Integration Testing
Avoid prematurely spinning up 4 separate Docker microservices just to test ingestion. Instead:
1. **Keep the 4 Frontend Simulators Intact** for standalone UI-first demonstrations and Vitest regression testing (`src/integrations/__tests__/sccSourceAdapter.test.ts`).
2. **Implement a `MockFixtureSourceAdapter` (in `backend/app/modules/integrations/adapters/mock_fixture.py`):** Implements the exact `SourceAdapter` Python protocol (Section 8) against versioned JSON fixture bundles (mirroring the exact manufacturing scenarios—e.g. `PO-2026-45209` Variations A/B/C, partial-qty price overcharge F2, over-delivery F3, post-CAPA QMS re-inspection F7, duplicate invoices, FX mismatch, out-of-order GRN).
3. **Optional Bridge in Dev Mode Only:** Add a `"Push Simulated Event to FastAPI"` developer action in the frontend simulator UIs (visible only when Live API Mode is enabled) that posts a signed/authenticated standard `IngestionEventEnvelope` to `POST /api/v1/integrations/webhooks/{source_system_code}`—testing the **exact real FastAPI ingestion pipeline** end-to-end without coupling FastAPI to `localStorage`!
4. **Clean Replaceability:** When real SAP S/4HANA, Oracle Fusion, ETQ Reliance, Exchange/Graph, or SharePoint adapters are added later, they simply register new `SourceAdapter` implementations under `source_systems.vendor_type` with **zero changes** to the gateway, normalization pipeline, canonical schema, or deterministic assurance engine.

---

## 17. API Contract Proposals *(Design Only — Not Implemented)*

All proposed endpoints follow Milestone 1 conventions: `/api/v1/...` prefix, `ApiModel` camelCase JSON serialization, `make_response()` `{ data, meta }` envelope, standardized `ApiException` error envelope, Bearer JWT + RBAC (`require_permission`), active RLS (`set_rls_org_context`), and `Idempotency-Key` support on mutating POSTs.

### Compatibility Harmonization With Existing Frontend Services
- `GET/POST /api/v1/integrations/mappings` is **already implemented** in `backend/app/api/v1/suppliers.py:321–412` and must remain 100% backward-compatible.
- Existing frontend mock services reference two overlapping prefixes: `/integrations/connectors` (`rulesAndIntegrationsService.ts:58`) and `/integrations/catalogue` (`enterpriseService.ts:25`), plus `/data-mapping/quarantine/{id}/resolve` (`enterpriseService.ts:89`). We recommend standardizing new authoritative backend endpoints under **`/api/v1/integrations/...`** and adding clean frontend service wiring in Task 2D so no existing routes break.

### Proposed Endpoint Groups

| Group | Method & Path | Required RBAC / Auth | Purpose |
|---|---|---|---|
| **Source Registry** | `GET /api/v1/integrations/sources`<br>`POST /api/v1/integrations/sources`<br>`PATCH /api/v1/integrations/sources/{source_id}`<br>`POST /api/v1/integrations/sources/{source_id}/disconnect` | `get_current_user` (GET)<br>`integrations:configure` (writes) | Register, list, update non-secret config, and revoke/disconnect tenant source systems (`source_systems`). |
| **Connection Health** | `POST /api/v1/integrations/sources/{source_id}/validate`<br>`GET /api/v1/integrations/health` | `integrations:configure` / `get_current_user` | Test adapter reachability/capabilities; return org-wide connector health, sync lag, checkpoint status, and quarantine backlog. |
| **Sync & Batches** | `POST /api/v1/integrations/sources/{source_id}/sync`<br>`GET /api/v1/integrations/batches`<br>`GET /api/v1/integrations/batches/{batch_id}`<br>`GET /api/v1/integrations/sources/{source_id}/checkpoints` | `integrations:sync` (POST)<br>`get_current_user` (GET) | Trigger incremental poll or historical backfill (`ingestion_batches`); inspect batch counts, errors, and per-entity `source_sync_checkpoints`. |
| **Webhook Ingress** | `POST /api/v1/integrations/webhooks/{source_code}` | Signed HMAC / Source Token + Tenant Resolution | Receive standardized or vendor webhooks → validate signature → persist immutable `ingestion_events` → process or quarantine (`200` dup / `202` accepted / `409 EVENT_PAYLOAD_CONFLICT`). |
| **Ingestion Events** | `GET /api/v1/integrations/events`<br>`GET /api/v1/integrations/events/{event_id}`<br>`POST /api/v1/integrations/events/{event_id}/retry` | `get_current_user` (GET)<br>`integrations:sync` (retry) | Inspect immutable event audit log and schedule controlled retry on `FAILED` events (never deletes/mutates raw payload). |
| **Quarantine & Replay** | `GET /api/v1/integrations/quarantine`<br>`POST /api/v1/integrations/quarantine/{record_id}/resolve`<br>`POST /api/v1/integrations/quarantine/replay` | `get_current_user` (GET)<br>`mapping:resolve_quarantine` (writes) | List `OPEN` quarantined records; map supplier/contract or suppress; replay mapped/unblocked records in a `QUARANTINE_REPLAY` batch. |
| **External Identity Mappings** | `GET/POST /api/v1/integrations/mappings` *(Existing — Supplier)*<br>`GET/POST /api/v1/integrations/master-mappings` *(New — Contract/Plant/LegalEntity/SKU)* | `supplier:configure_monitoring` / `mapping:edit` | Preserve existing supplier mapping endpoints untouched; add dedicated endpoints for `external_master_mappings`. |

### Illustrative Request / Response Examples *(Proposed)*

**1. Trigger Incremental Sync — `POST /api/v1/integrations/sources/{source_id}/sync`** *(Header: `Idempotency-Key: <uuid>`)*
```json
// Request
{
  "ingestionMode": "SCHEDULED_POLL",
  "entityScope": "PURCHASE_ORDER",
  "watermarkFrom": "2026-12-15T00:00:00Z"
}

// Response (202 Accepted)
{
  "data": {
    "batchId": "7a8b9c0d-...",
    "batchCode": "BATCH-2026-0042",
    "sourceSystemId": "30000000-...",
    "status": "RUNNING",
    "recordsReceived": 0,
    "recordsApplied": 0,
    "recordsSkippedDuplicate": 0,
    "recordsQuarantined": 0,
    "recordsFailed": 0
  },
  "meta": { "requestId": "req_9f2a1c4b", "timestamp": "2026-12-16T18:10:00Z", "source": "fastapi" }
}
```

**2. Resolve Quarantined Record — `POST /api/v1/integrations/quarantine/{record_id}/resolve`**
```json
// Request
{
  "action": "MAP_AND_REPLAY",
  "resolvedSupplierId": "44000000-...",
  "createExternalMapping": true,
  "resolutionNote": "Verified SAP LIFNR-000104829 matches Midwest Precision Alloys Corp."
}

// Response (200 OK)
{
  "data": {
    "id": "88000000-...",
    "resolutionStatus": "MAPPED_PENDING_REPLAY",
    "resolvedSupplierId": "44000000-...",
    "reprocessedBatchId": "99000000-..."
  },
  "meta": { "requestId": "req_3c7e1a09", "timestamp": "2026-12-16T18:12:00Z", "source": "fastapi" }
}
```

---

## 18. Observability and Operations

SCC strictly separates **Technical Integration Health** from **Supplier Business Compliance**: a broken SAP connector or quarantined unmapped vendor triggers an **Integration Ops Alert**, never a supplier breach.

| Metric / Signal | Storage / Telemetry Source | Operational Threshold & Alert |
|---|---|---|
| **Connector Health & Auth State** | `source_systems.connection_status`, `last_sync_at` | Immediate P1 alert on `CREDENTIAL_EXPIRED` or `DISCONNECTED`; P2 on `DEGRADED`. |
| **Sync Lag** | `now() - source_sync_checkpoints.last_successful_sync_at` per `(source_system_id, source_entity_type)` | Alert when lag exceeds `2× sync_schedule` (e.g., > 8 hr for 4-hour cadence). |
| **Batch Throughput & Outcomes** | `ingestion_batches.records_{received,applied,skipped_duplicate,quarantined,failed}` | Alert on `status = 'FAILED'` or `records_quarantined / records_received > 10%`. |
| **Retry & Backoff Pressure** | `ingestion_events` grouped by `processing_status`, `retry_count`, `error_code` | Alert when `consecutive_failures >= 3` or retry backlog grows across 2 intervals. |
| **Event Payload Conflicts** | `quarantined_records WHERE quarantine_reason_code = 'EVENT_PAYLOAD_CONFLICT'` + `audit_logs` | Immediate Security/Data-Integrity alert (possible upstream bug or tampering). |
| **Quarantine Backlog Aging** | `quarantined_records WHERE resolution_status = 'OPEN'` ordered by `created_at` | Escalate tickets open > 24h (`MISSING_PARENT_PO`) or > 48h (`UNMAPPED_SUPPLIER`). |
| **Processing Latency & API Errors** | Structured JSON logs (`request_id`, `trace_id`, `organization_id`, `source_system_id`, `duration_ms`) + future OpenTelemetry metrics | Alert on p95 normalization latency > 2s or source HTTP 429/5xx spike. |
| **Correlation Completeness** | Count of POs with unresolved GRN/QMS/Invoice links vs. `correlation_links` verified count | Surfaced in SCC Command Center & Event Monitoring UI as *Evidence Completeness*, distinct from compliance failure. |

---

## 19. Failure Modes and Recovery Matrix

| Failure Mode | Root Cause Example | Immediate System Behavior | Recovery & Replay Path | Data / Assurance Safety Guarantee |
|---|---|---|---|---|
| **Duplicate Webhook Burst** | ERP retries same webhook 3× due to network timeout | 1st processed; 2nd & 3rd hit `uq_ingestion_events_org_src_evt` + matching `payload_sha256` → `200 OK` no-op. | None required (self-healing). | Zero duplicate canonical rows, zero duplicate checks. |
| **Conflicting Event Payload** | Upstream reuses `external_event_id` with mutated amount | `HTTP 409 EVENT_PAYLOAD_CONFLICT`; original `ingestion_events` frozen; conflicting payload saved to `quarantined_records` + `Flagged` audit log. | Operator audits both payloads; if valid amendment, upstream re-emits with new event ID/version. | Forensic evidence preserved by `trg_ingestion_events_immutable`. |
| **Out-of-Order GRN / QMS** | WMS GRN arrives before ERP PO webhook | Fails PO lookup → `quarantined_records(MISSING_PARENT_PO)` + `ingestion_events(QUARANTINED)`. | Auto-replay triggered when parent PO lands in `purchase_orders`, or manual replay via `/quarantine/replay`. | `goods_receipts.purchase_order_id NOT NULL` (D2) preserved; zero false shortfall. |
| **Unmapped Vendor / Contract** | New ERP `LIFNR` not yet in `external_entity_mappings` | Routes to `quarantined_records(UNMAPPED_SUPPLIER)`. | Admin maps vendor (`mapping:resolve_quarantine`) → `MAPPED_PENDING_REPLAY` → replay batch persists canonical record. | Never fabricates suppliers or drops transactions. |
| **Invalid ISO-4217 / Bad UOM** | Legacy ERP sends `'ZZZ'` currency or unmapped `'PLT-X'` UOM | Rejected before DB upsert → `quarantined_records(INVALID_CURRENCY / UOM_MISMATCH)`. | Admin configures UOM conversion or corrects upstream source, then replays. | Protects `ck_*_currency_iso4217` and prevents invalid cross-UOM math. |
| **Expired OAuth / API Key** | Source returns `401`/`403` | Marks `source_systems.connection_status = 'CREDENTIAL_EXPIRED'`, halts scheduled polling, logs audit alert. | Admin rotates secret in KMS/Vault → runs `/validate` → resumes from `source_sync_checkpoints` with zero missed window. | No retry storm; no false supplier non-compliance. |
| **Partial Batch Failure** | 1 malformed invoice out of 500 in historical backfill | 499 committed; 1 quarantined; batch completes `PARTIAL_SUCCESS`; watermark advances cleanly. | Operator resolves 1 quarantined row and runs targeted replay. | 99.8% of batch immediately available for assurance. |
| **Worker Crash Mid-Batch** | Container OOM or restart mid-sync | Uncommitted DB txn rolls back; `source_sync_checkpoints` remains at last committed slice. | Restarted worker resumes from checkpoint (`last_watermark_ts - overlap`) + retries `FAILED` events idempotently. | Exactly-once canonical projection semantics. |

---

## 20. Gap Analysis and Risks

### 20.1 Verified Task 2B Schema Gaps (No Columns Invented — Proposed for Future Migration `0003` Only If Approved)
1. **Gap G1 (`ingestion_events` Envelope Metadata):** `ingestion_events` lacks dedicated `envelope_schema_version VARCHAR(16)` and `trace_id VARCHAR(64)` columns. *(Workaround in 2C.2: store inside `raw_payload` metadata or add nullable immutable columns in Migration `0003`.)*
2. **Gap G2 (`source_systems` Secret Pointers & Health Diagnostics):** `source_systems` lacks `credential_secret_ref VARCHAR(255)`, `webhook_secret_ref VARCHAR(255)`, `last_health_check_at TIMESTAMPTZ`, and `last_error_code VARCHAR(64)` for production KMS/HMAC integration.
3. **Gap G3 (`quarantined_records` Generic Resolution Context):** `quarantined_records` has `resolved_supplier_id` and `resolved_contract_id` FKs, but lacks a free-text `resolution_note TEXT` column and optional `resolved_purchase_order_id` for tracking `MISSING_PARENT_PO` / `EVENT_PAYLOAD_CONFLICT` resolutions cleanly.
4. **Gap G4 (Configurable Field-Mapping Rules):** Frontend `enterpriseService.ts:66–82` expects `GET /data-mapping/overview` (`fieldMappings`, `versions`, `quarantined`), whereas PostgreSQL currently stores entity mappings (`external_entity_mappings`, `external_master_mappings`) and `quarantined_records`, not dynamic field-transformation rules (`field_mapping_rules`).
5. **Gap G5 (Document Extraction / OCR Queue):** Frontend `ingestionService.ts` expects `/documents/ingestion-queue` job tracking and field-level extraction verification; PostgreSQL `documents` stores metadata & provenance only (no `document_extraction_jobs` table yet—properly deferred to the Document Intelligence milestone).
6. **Gap G6 (Pre-Existing Frontend/Backend Route Alignment):** `rulesAndIntegrationsService.ts` uses `/integrations/connectors`, `enterpriseService.ts` uses `/integrations/catalogue`, and `n8nOrchestrationAdapter.ts` references `/ingestion/*`. Standardizing new backend routes under `/api/v1/integrations/*` (Section 17) requires aligning frontend service paths in Task 2D.

### 20.2 Architectural & Compatibility Risks
- **Risk R1 — Background Worker RLS Leak:** If an async ingestion worker runs with `app.rls_bypass = 'on'` across multiple tenants, a bug could mix tenant data. *Mitigation:* Strictly set `set_rls_org_context(db, org_id)` per tenant job (composite FKs provide a second hard database wall).
- **Risk R2 — Currency Policy Drift:** Canonical tables accept all 156 active ISO-4217 codes while `governance.py` (`USD|EUR`) and `money.py` (`USD|EUR|GBP`) remain unchanged (D5). *Mitigation:* Task 2C.3 deterministic reconciliation must compare contract vs. invoice currencies natively and flag `RULE-FX-MISMATCH-04D` whenever they differ, without invoking unconfigured FX conversions.
- **Risk R3 — Frontend Simulator Misconception:** Stakeholders might assume browser simulators already persist to PostgreSQL. *Mitigation:* Keep all simulator UI banners labeled `"Simulated Source System"` and bridge to FastAPI strictly via explicit HTTP envelopes in Live Mode.

---

## 21. Sirion Benchmark Alignment

Using [Sirion.ai](https://www.sirion.ai/platform/) as the primary enterprise product-maturity benchmark (without cloning its generic CLM UI), SCC maps each benchmark pillar to its manufacturing-specialized evidence chain:

| Sirion Enterprise Benchmark Pillar | Benchmark UX / Capability Pattern | SCC Status Today | How Task 2C Integration Architecture Enables Manufacturing Differentiation |
|---|---|---|---|
| **Enterprise Integrations** | Seamless ERP/CLM/AP connectivity with live sync health and exception quarantine. | Frontend mock UI + Task 2B schema (`source_systems`, `ingestion_*`, `quarantined_records`). | Delivers vendor-agnostic `SourceAdapter` contracts connecting **ERP + WMS + QMS + Email + DMS** simultaneously—not just CLM + AP. |
| **Contract Intelligence & Obligation Monitoring** | Automated extraction of clauses, pricing schedules, SLAs, and renewal triggers with human governance. | `contracts`, `contract_versions`, `obligations` + human verification gate live in FastAPI. | Connects verified contractual obligations directly to **physical manufacturing fulfillment** (multi-GRN receipts, micron/metallurgical QMS inspections, NCR scrap holds). |
| **Invoice Auditing & Financial Assurance** | Automated contract-to-invoice variance detection and proforma payable/hold calculation. | Hardened deterministic frontend engine (Task 1); PostgreSQL canonical invoice/line schema (Task 2B). | Feeds line-level `supplier_invoice_lines`, `goods_receipt_lines`, `quality_inspections`, and `CREDIT_NOTE` adjustments into Task 2C.3's authoritative Python `Decimal` engine (zero LLM math). |
| **Conversational AI & Specialized Agents** | Role-aware agents grounded in verifiable contract & transaction citations. | Simulated 4-agent UI + collapsible tool-access trace + Side-by-Side Source Evidence Drawer (100% verified citations in mock mode). | Populates real PostgreSQL canonical records & `correlation_links` that future **MCP** tools will query read-only with cryptographic `sha256` provenance. |
| **Evidence-Linked Governance & Action** | Moving seamlessly from identified issue → evidence dossier → approval → recovery closure. | 10-state Case FSM, SoD approval workflows, 4 Verified Closure Gates, immutable `audit_logs` live in FastAPI. | Completes the end-to-end manufacturing chain: `Contract → Obligation → PO → GRN → Quality Inspection → Supplier Email → Invoice → Payment → Assurance Finding → Investigation → Corrective Action → Financial Recovery`. |

---

## 22. Phased Implementation Plan & Acceptance Criteria

| Phase / Task | Scope | Concrete Acceptance Criteria |
|---|---|---|
| **Task 2C.2 — Core Integration Runtime, Mock Fixture Adapter & Ingestion APIs** *(Recommended Next)* | Implement modular `backend/app/modules/integrations/` (`SourceAdapter` protocol, `MockFixtureSourceAdapter`, normalization + ISO-4217/UOM/sign validator, identity resolver, 6-point `correlation_links` service, quarantine & replay service) + `/api/v1/integrations/*` FastAPI router + small optional Migration `0003` (G1/G2/G3 columns if approved). | 1) All `/api/v1/integrations/*` endpoints pass RBAC, RLS, and `Idempotency-Key` tests.<br>2) Duplicate webhook returns `200` no-op; payload conflict returns `409 EVENT_PAYLOAD_CONFLICT` + quarantine + `Flagged` audit log.<br>3) Out-of-order GRN quarantines (`MISSING_PARENT_PO`) and auto-replays cleanly once parent PO ingests.<br>4) 6-point `correlation_links` cross-tenant & AI-unverified tests pass.<br>5) Existing 13 backend tests + 20 frontend Vitest tests pass with zero regression. |
| **Task 2C.3 — Authoritative Python Deterministic Reconciliation & Assurance Engine** | Port Task 1's quality-aware financial evaluation (`PO → multi-GRN → QMS accepted/rejected/pending/re-inspection → line-level invoice/credit-note → payable & disjoint hold waterfall`) into `backend/app/modules/assurance/reconciliation_engine.py` using Python `Decimal` (`money.py`), writing idempotent `assurance_runs` / `assurance_checks` and auto-opening `POTENTIAL_EXCEPTION` `assurance_cases`. | 1) Exact parity on Variations A, B, C, F2 (partial-qty price overcharge), F3 (over-delivery), F7 (post-CAPA re-inspection), duplicate invoice, currency mismatch, and open-PO `INCOMPLETE_PENDING`.<br>2) Zero float arithmetic; zero double-counting (`Payable + Hold == Net Invoiced`).<br>3) Replay produces zero duplicate `assurance_runs`/`assurance_checks`/`assurance_cases`. |
| **Task 2D — Services Assurance Schema, Live Frontend Integration Wiring & Optional Simulator Push Bridge** | Add Services Assurance canonical tables (`service_work_orders`, `service_timesheets`, `service_acceptances`), harmonize frontend `enterpriseService.ts` / `rulesAndIntegrationsService.ts` / Evidence Correlation UI with live FastAPI endpoints, and add dev-only simulator push bridge. | 1) Live Mode frontend displays real PostgreSQL PO/GRN/QMS/Invoice/Correlation/Quarantine state with zero silent mock fallback.<br>2) Services Assurance reconciliation matches Goods Assurance audit rigor. |
| **Task 3 — Document Intelligence (S3-Compatible Storage, Docling, OCR & pgvector)** | Add S3-compatible binary storage adapter, async Docling/OCR extraction jobs, clause/field human-verification endpoints, and `pgvector` hybrid retrieval for contract clauses & evidence. | 1) Uploaded/synced PDFs persist to S3 with SHA-256 verification.<br>2) Extracted obligations stay `DRAFT_AI_EXTRACTED` until human verification.<br>3) Citations resolve to exact page/clause offsets. |
| **Task 4 — Enterprise Connectors, n8n Orchestration & MCP Agent Layer** | Implement first production external adapters (e.g., SAP S/4HANA / Oracle AP / Microsoft Graph / SharePoint) backed by KMS/Vault secrets, connect n8n for notifications/schedules, and expose read-only/controlled MCP tools for specialized SCC agents. | 1) Live connector passes SSRF, KMS rotation, HMAC verification, and incremental sync recovery tests.<br>2) Agents operate exclusively through tenant-scoped MCP tools with full `audit_logs` provenance. |

---

## 23. Architecture Decisions and Open Questions

Please confirm the following decisions before authorizing **Task 2C.2**:

1. **AD-1 (Optional Small Migration `0003` for Gaps G1–G3):** Should Task 2C.2 include a lean additive Migration `0003` adding `envelope_schema_version` & `trace_id` on `ingestion_events`, `credential_secret_ref` / `webhook_secret_ref` / `last_health_check_at` / `last_error_code` on `source_systems`, and `resolution_note` on `quarantined_records`—or keep `0002` frozen during Task 2C.2 and carry `trace_id`/`envelope_schema_version` inside `raw_payload` until Task 3?
   - *Recommendation:* Include a small, strictly additive Migration `0003` alongside Task 2C.2 so `trace_id`, `envelope_schema_version`, `resolution_note`, and `last_error_code` are first-class indexed columns from day one.
2. **AD-2 (Synchronous vs. In-Process Background Task Processing in Task 2C.2):** For the modular monolith in Task 2C.2, should webhook/sync ingestion run synchronously inside the FastAPI request/BackgroundTasks (no Redis/Celery dependency yet) with DB-backed retry polling, keeping infrastructure lean?
   - *Recommendation:* Yes—use FastAPI + PostgreSQL DB-backed event/retry queues in Task 2C.2 (zero Redis/broker overhead during PoC), with the worker interface ready for Redis/Arq/Celery later.
3. **AD-3 (Frontend Service Route Harmonization Timing):** Standardize new backend integration endpoints under `/api/v1/integrations/*` (Section 17) while preserving `GET/POST /api/v1/integrations/mappings` unchanged, and defer updating frontend `enterpriseService.ts` / `rulesAndIntegrationsService.ts` live URLs to Task 2D?
   - *Recommendation:* Yes—keeps Task 2C.2 100% backend-focused with zero risk to approved Task 1 frontend behavior.
4. **AD-4 (Dev-Only Simulator-to-FastAPI Push Bridge):** Include a dev-only `MockFixtureSourceAdapter` in Task 2C.2 for automated backend integration tests, and defer the optional UI `"Push to FastAPI"` button to Task 2D?
   - *Recommendation:* Yes—keeps Task 2C.2 strictly server-side and testable via `pytest` against real PostgreSQL 16.

---

## 24. Final Recommendation

**Approve Task 2C.1 and authorize Task 2C.2** (Core Integration Runtime, `SourceAdapter` Protocol, `MockFixtureSourceAdapter`, Normalization/Identity/Quarantine/Replay Services, 6-Point `correlation_links` Service, and `/api/v1/integrations/*` FastAPI Router) upon sign-off of Decisions **AD-1 through AD-4**.

This sequence builds directly on the verified 40-table Task 2B PostgreSQL foundation without introducing premature microservices, n8n, MCP, or real ERP credentials, and sets up **Task 2C.3** (the authoritative Python `Decimal` deterministic reconciliation engine) cleanly.
