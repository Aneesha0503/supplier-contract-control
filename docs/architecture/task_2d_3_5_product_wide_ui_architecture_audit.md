# Task 2D.3.5 — SCC Product-Wide UI Architecture & Integration Alignment Audit

**Product:** SCC — Supplier Contract Control  
**Official Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Product Category:** Manufacturing-focused Supplier Assurance Platform  
**Audit Type:** Strictly Read-Only Architecture & Documentation Audit (zero code, schema, config, or git modifications)  
**Date:** 2026-12-17  
**Branch:** `main` (uncommitted local working tree)  
**Scope:** `src/` (**131 files**) cross-referenced against `backend/app/api/v1/` (**79 endpoints** across **11 routers**) and `backend/app/modules/integrations/`

> **Labeling Convention** used throughout this document:  
> **Implemented** · **Partially implemented** · **Mock/simulated** · **Proposed** · **Not implemented**

---

## 1. Executive Summary

Following completion of Tasks 2A–2D.3.4, SCC has a strong, PostgreSQL-backed, RLS-hardened FastAPI foundation (**79 live endpoints**, canonical Goods & Services schemas, 20 Goods rules, 61 Services rules, an integration runtime with quarantine/replay/correlation, and a 10-state case FSM). On the frontend, `apiClient.ts` enforces strict Live Mode (`useMockData: false`, JWT Bearer auth, `Idempotency-Key` headers, zero silent mock fallback).

However, **the frontend is unevenly aligned with the backend and not yet aligned with integration-first onboarding**:

1. **Services Assurance is the only end-to-end migrated assurance workbench.** Of **21 explicit frontend routes**:
   - **8** are **A — Backend-authoritative** (`/`, `/suppliers`, `/contracts`, `/services-assurance`, `/assurance-cases`, `/evidence-correlation`, `/event-monitoring`, `/audit-trail`), though `/evidence-correlation` and `/event-monitoring` are read-only and omit available backend mutation endpoints.
   - **7** are **B — Partially backend-connected** (`/suppliers/:supplierId`, `/contracts/:contractId`, `/obligations-recovery`, `/assurance-cases/:caseId`, `/documents`, `/workflows`, `/settings`), containing **20+ calls to non-existent or mismatched backend endpoints** (returning HTTP `404` or silently masked to `[]` via `emptyOnNotFound`) and hardcoded empty arrays (`claims = []`, `tasks = []`, `delegations = []`).
   - **0** are **C — Frontend-only** (Live Mode disabled all mock repository fallbacks).
   - **4** are **D — Simulator** (`/erp-simulator`, `/email-simulator`, `/qms-simulator`, `/document-simulator`), completely isolated in `localStorage` with **zero HTTP calls to FastAPI**.
   - **2** are **E — Placeholder** (`/goods-assurance`, wired to two dead legacy endpoints despite 11 live backend endpoints at `/api/v1/assurance/*`; and `/ai-assistant`, intentionally replaced by a 20-line `EmptyState` stub).
2. **Integration-first supplier and contract onboarding is blocked at both layers.** `backend/app/modules/integrations/schemas.py` (`SUPPORTED_ENTITY_TYPES`, 18 types) contains `SUPPLIER_REF` and `MASTER_MAPPING`, **not** `SUPPLIER` or `CONTRACT`. Both `_persist_supplier_ref` and `_persist_master_mapping` only link to *pre-existing* rows and quarantine anything missing. Today, suppliers and contracts can only be created via `seed.py` or manual dialogs (`CreateSupplierDialog`, `CreateContractDialog`).
3. **The 4 simulators and the live SCC UI live in disconnected worlds.** Creating records in ApexERP, ApexMail, ApexQMS, or ApexDMS writes to `localStorage` and publishes to `n8nEventBus` (`sim_n8n_event_bus_v1`), which is never read by core SCC screens in Live Mode.
4. **Significant unwired backend surface area & orphaned frontend code.** Over **25 live backend endpoints** (Goods Assurance evaluation APIs, `integrations/master-mappings`, `sync-fixtures`, `worker/process`, `events/{id}/retry`, `correlation-links/{verify,dispute}`, `workflows/inbox`, `cases/{id}/transition`, `POST /documents`) have no frontend caller, while substantial Phase 1–3 frontend modules (`mockRepository.ts`, `aiMockEngine.ts`, `SourceEvidenceDrawer.tsx`, `StructuredAiResponseCard.tsx`, `workspaceDemoStore.ts`, `evidenceCorrelationEngine.ts`, `sccSourceAdapter.ts`) are orphaned outside tests/simulators.

### Current vs. Target Architecture

```mermaid
flowchart LR
  subgraph Current["Current State (Disconnected Worlds)"]
    SIM["4 Browser Simulators<br/>(ERP/Email/QMS/DMS)"] -->|localStorage| N8N["sim_n8n_event_bus_v1<br/>(Mock/simulated)"]
    UI_OK["Services Assurance &<br/>Core Read Pages (8 A)"] -->|HTTP + JWT| API["FastAPI (79 endpoints)"]
    UI_PART["Partial Pages (7 B) &<br/>Goods Assurance (E)"] -->|Some live, 20+ 404s| API
    UI_AI["Conversational AI (E)"] -.->|EmptyState stub| API
    API --> PG["PostgreSQL 16 (RLS)"]
  end
```

```mermaid
flowchart LR
  subgraph Target["Target State (Integration-First, Backend-Authoritative)"]
    EXT["External Enterprise Systems<br/>(ERP / CLM / QMS / DMS / Email)<br/>+ Optional Sim Bridge"] -->|Signed Webhook / Sync| GW["FastAPI Integration Gateway<br/>(/api/v1/integrations/*)"]
    GW --> NORM["Normalizer & Identity Resolution<br/>(incl. SUPPLIER & CONTRACT upsert)"]
    NORM --> PG2["PostgreSQL 16 (Canonical + RLS)"]
    PG2 --> ENG["Deterministic Engines<br/>(Goods + Services)"]
    PG2 --> UI["Unified React 19 UI<br/>(Zero localStorage business data)"]
    ENG --> UI
  end
```

---

## 2. Complete Route and Navigation Inventory

### 2.1 Sidebar Navigation & Global Shell
- **File:** [navigation.ts](file:///c:/Users/Uday/Desktop/POC_December/src/components/layout/navigation.ts) (`19` items across `7` groups: `Overview`, `Intelligence`, `Suppliers & Commercial`, `Operations`, `Evidence & Assurance`, `Financial & Automation`, `Integrations & Admin`).
- **Query-parameter duplicates:** 5 of the 19 items are tab deep-links into existing routes (`/obligations-recovery?tab=obligations`, `/obligations-recovery?tab=recovery`, `/settings?tab=integrations`, `/settings?tab=mapping`, `/settings?tab=org`).
- **Role-specific navigation differences:** **None — Not implemented.** `AppShell.tsx:149–184` renders all 19 items identically for all 6 `UserRole` values (`VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `COMPLIANCE_AUDITOR`, `FINANCE_CONTROLLER`, `ORG_ADMIN`, `PLATFORM_ADMIN`). RBAC (`src/domain/permissions.ts`, 20 `PermissionAction`s) is enforced only at action/tab level via `can(...)` and backend `403`.
- **Auth gate:** [App.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/App.tsx) wraps `<RouterProvider>` inside `<AuthRoleProvider>` ([AuthRoleProvider.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/components/shared/AuthRoleProvider.tsx#L121-L125)), which renders `<LiveLoginGate>` whenever `!session`. **Consequence:** even the 4 standalone simulator routes currently require a live FastAPI JWT login.
- **Global header ([AppShell.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/components/layout/AppShell.tsx)):**
  - Prefix-based Quick Search (`MSA/SLA/BPA/TOL/LOG` → `/contracts?q=`, `SUP` → `/suppliers?q=`, `SAC` → `/assurance-cases`).
  - Plant Scope Selector (derived from `supplierService.list()`).
  - External Simulators dropdown (**hidden below `2xl:`** breakpoint!).
  - `On-Demand Check` button → opens `OnDemandInvestigationDialog` (**Partially implemented / broken mutations:** loads suppliers/contracts live, goods/services from dead 404 endpoints, and submits to non-existent `POST /assurance/investigations/run` and `POST /assurance/runs/{id}/open-case`).
  - User profile badge + `Sign Out` (`POST /auth/logout`).

### 2.2 Explicit Route Inventory (`21` explicit routes + `1` wildcard `*` → `/`)
Source: [router.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/app/router.tsx).

| # | Route | Component | Purpose | Main Actions / Dialogs | Current Data Source | Backend API Calls | Persisted? |
|---|---|---|---|---|---|---|---|
| 1 | `/` | `DashboardPage` | Executive KPIs, trends, recent exceptions, integration health | Plant filter, Exception Evidence Inspector dialog, Refresh | FastAPI (all 8 GETs live) | `GET /dashboard/overview`, `/suppliers`, `/contracts`, `/assurance/cases`, `/workflows/approvals`, `/integrations/health`, `/integrations/events`, `/assurance/evaluations` | Yes (read-only) |
| 2 | `/ai-assistant` | `ConversationalAiPage` | Agentic AI investigator | None (`EmptyState` only) | None (static) | None | No |
| 3 | `/suppliers` | `SuppliersPage` | Supplier directory & summary KPIs | Search/filter, `CreateSupplierDialog` | FastAPI + static `MANUFACTURING_PLANTS` | `GET/POST /suppliers` | Yes (PG) |
| 4 | `/suppliers/:supplierId` | `SupplierDetailPage` | Supplier 360° profile (4 tabs: Overview, Contracts, Exceptions, Activity) | Manage external mappings, launch On-Demand Check | FastAPI (mixed) | `GET /suppliers/{id}`, `GET/POST /integrations/mappings` (**live**); `PATCH /integrations/mappings/{id}` (**404**) | Partial |
| 5 | `/contracts` | `ContractsPage` | Contract directory & summary KPIs | Search/filter, `CreateContractDialog` | FastAPI + static `MANUFACTURING_PLANTS` | `GET/POST /contracts`, `GET /suppliers` | Yes (PG) |
| 6 | `/contracts/:contractId` | `ContractDetailPage` | Contract control record, obligations, SLAs, price schedule, docs | Verify obligation (`ConfirmActionDialog`), `Run FastAPI Extraction` | FastAPI (mixed) | `GET /contracts/{id}`, `POST .../obligations/{oid}/verify` (**live**); `POST /contracts/{id}/extract-clauses` (**404**) | Partial |
| 7 | `/goods-assurance` | `GoodsAssurancePage` + `GoodsReconciliationWorkspace` | 4-stage PO→GRN→QMS→Invoice reconciliation & ledger (2 tabs) | Filter/search, inspect chain | Dead legacy endpoints → `emptyOnNotFound` (`[]`) | `GET /assurance/goods` (**404**), `GET /reconciliation/goods` (**404**) | No (always empty) |
| 8 | `/services-assurance` | `ServicesAssurancePage` + `ServicesReconciliationWorkspace` | Persisted Services evaluations & 7-tab workspace | Filter/search, paginate, `RunServiceEvaluationDialog` | FastAPI (`servicesAssuranceApi`) | All 11 `GET/POST /assurance/services/*` endpoints (**live**) | Yes (PG) |
| 9 | `/obligations-recovery` | `ObligationsRecoveryPage` + `ExceptionTriageTab` | 3 tabs: Exception Triage, Recovery, Obligations | Triage, convert exception to case | Composed live contracts + hardcoded `claims = []` + dead triage APIs | `GET /contracts`, `GET /assurance/cases` (**live**); `GET/PATCH /assurance/exceptions/triage*`, `POST .../convert-to-case` (**404**) | Partial |
| 10 | `/assurance-cases` | `AssuranceCasesPage` | Assurance case directory | Filter, create case dialog | FastAPI | `GET/POST /assurance/cases`, `GET /suppliers`, `GET /contracts` (**live**) | Yes (PG) |
| 11 | `/assurance-cases/:caseId` | `AssuranceCaseDetailPage` + 5 sub-tabs | 6-tab case workbench (Timeline, AI, Evidence, Recovery, Clarifications, CAPA) | Verify evidence, settlement, close, AI run, clarifications, CAPA | FastAPI (mixed) | `GET /assurance/cases/{id}`, `PATCH .../evidence/{eid}`, `POST .../settlement` (**live**); `timeline`, `ai-investigation(e)`, `clarifications`, `capas`, `close` (**404**) | Partial |
| 12 | `/documents` | `DocumentsPage` + `DocumentIngestionTab` + `ExcelImportDialog` | 2 tabs: Document Catalog, Ingestion & Processing Queue | Inspect versions, stage upload, retry, verify field, Excel import | FastAPI (mixed) | `GET /documents`, `GET /documents/{id}/versions` (**live**); `/documents/ingestion-queue*`, `/documents/excel-import` (**404**) | Partial |
| 13 | `/evidence-correlation` | `EvidenceCorrelationPage` | Cross-system correlation links & financial evaluations | Refresh (read-only) | FastAPI | `GET /integrations/correlation-links`, `GET /assurance/evaluations` (**live**) | Yes (read-only) |
| 14 | `/event-monitoring` | `EventMonitoringPage` | Live `ingestion_events` stream | Search, status filter, Refresh (read-only) | FastAPI | `GET /integrations/events` (**live**) | Yes (read-only) |
| 15 | `/workflows` | `WorkflowsPage` | 6 tabs: Approvals, Investigations, Clarifications, Escalated, Delegation, History | Approve/reject, delegate, update task | FastAPI + hardcoded `tasks=[]`, `delegations=[]`, `approvalHistory=[]` | `GET/PATCH /workflows/approvals*` (**live**); `PATCH /workflows/tasks/{id}`, `POST /workflows/delegations` (**404**) | Partial |
| 16 | `/audit-trail` | `AuditTrailPage` | Immutable compliance audit log | Search, module filter | FastAPI | `GET /audit-trail` (**live**) | Yes (read-only) |
| 17 | `/settings` | `SettingsPage` + 5 sub-tabs | Platform & FastAPI, Org & Access, Integrations, Data Mapping, Compliance Rules | Save settings, test health, edit/reconnect/disconnect connector, sync, resolve/replay quarantine, edit rule | FastAPI (mixed) | `GET/PUT /settings`, `GET /admin/organizations`, `GET/PATCH /integrations/sources`, `GET /integrations/batches`, `GET/POST /integrations/quarantine*`, `GET /assurance/rules` (**live**); `PATCH /compliance/rules/{id}`, `POST /integrations/connectors/{code}/sync`, `POST /integrations/emails/{id}/ingest`, `GET /assurance/runs`, `PATCH /integrations/mappings/{id}` (**404**) | Partial |
| 18 | `/erp-simulator` | `ErpSimulatorPage` | Standalone ApexERP demo (PO, GRN, Invoice, Payment) | Create PO/GRN/Invoice/Payment | `erpStore.ts` (`localStorage: sim_erp_state_v1`) | **None** | Browser only |
| 19 | `/email-simulator` | `EmailSimulatorPage` | Standalone ApexMail demo | Compose/reply supplier emails | `emailStore.ts` (`localStorage: sim_email_state_v1`) | **None** | Browser only |
| 20 | `/qms-simulator` | `QmsSimulatorPage` | Standalone ApexQMS demo | Record inspection lot, open NCR | `qmsStore.ts` (`localStorage: sim_qms_state_v1`) | **None** | Browser only |
| 21 | `/document-simulator` | `DocumentSimulatorPage` | Standalone ApexDMS demo | Publish controlled doc / revision | `documentStore.ts` (`localStorage: sim_dms_state_v1`) | **None** | Browser only |

---

## 3. Page-by-Page Backend Connectivity Matrix

| Category | Count | Routes |
|---|---:|---|
| **A. Backend-authoritative** | **8** | `/`, `/suppliers`, `/contracts`, `/services-assurance`, `/assurance-cases`, `/evidence-correlation`, `/event-monitoring`, `/audit-trail` |
| **B. Partially backend-connected** | **7** | `/suppliers/:supplierId`, `/contracts/:contractId`, `/obligations-recovery`, `/assurance-cases/:caseId`, `/documents`, `/workflows`, `/settings` |
| **C. Frontend-only** | **0** | *(None — `apiClient.ts` forces `useMockData: false`)* |
| **D. Simulator** | **4** | `/erp-simulator`, `/email-simulator`, `/qms-simulator`, `/document-simulator` |
| **E. Placeholder** | **2** | `/goods-assurance` *(wired to dead 404 endpoints)*, `/ai-assistant` *(20-line `EmptyState` stub)* |
| **Total** | **21** | *(+1 wildcard redirect `*` → `/`)* |

### 3.1 Disconnected / Mismatched Frontend → Backend Paths (Verified)
- **Mismatched to existing backend endpoints (quick wins — frontend route fix only):**
  - `POST /integrations/connectors/{code}/sync` (`rulesAndIntegrationsService.ts:202`) → backend has `POST /api/v1/integrations/sources/{source_id}/sync-fixtures`.
  - `GET /assurance/runs` (`assuranceEngineService.ts:25`) → backend has `GET /api/v1/assurance/evaluations`.
  - `POST /assurance/cases/{id}/close` (`assuranceEngineService.ts:134`) → backend has `POST /api/v1/assurance/cases/{case_id}/transition`.
  - `POST/PATCH /assurance/cases/{id}/capas*` (`assuranceService.ts:230,241`) → backend has `PATCH /api/v1/assurance/cases/{case_id}/capa`.
  - `GET/POST /assurance/goods` & `/reconciliation/goods` → backend has 11 endpoints under `/api/v1/assurance/*` (needs typed API client + UI migration mirroring Task 2D.3.1–2D.3.2).
  - `GET /workflows/inbox` exists on backend (`workflows.py:76`) but `governanceService.getTasksInbox` ignores it and hardcodes `tasks = []`.
  - `POST /documents` exists on backend (`documents.py:79`) but `DocumentIngestionTab` calls non-existent `POST /documents/ingestion-queue`.
- **Genuinely missing backend endpoints (require backend work if kept):**
  - `PATCH /integrations/mappings/{id}`, `POST /contracts/{id}/extract-clauses`, `GET/PATCH /assurance/exceptions*`, `POST /assurance/investigations/run`, `POST /assurance/runs/{id}/open-case`, `PATCH /assurance/cases/{id}/timeline/{sid}`, `GET/POST /assurance/cases/{id}/ai-investigation(e)`, `POST /assurance/cases/{id}/clarifications`, `GET/POST /documents/ingestion-queue*`, `POST /documents/excel-import`, `PATCH /workflows/tasks/{id}`, `POST /workflows/delegations`, `PATCH /compliance/rules/{id}`, `POST /integrations/emails/{id}/ingest`.
- **Silent 404 masking (`emptyOnNotFound` in `apiClient.ts:350`):** Used in **11 call sites** across `assuranceEngineService.ts`, `assuranceService.ts`, `enterpriseService.ts`, `governanceService.ts`, `ingestionService.ts`, and `reconciliationService.ts` (plus 3 defensive calls in `DashboardPage.tsx`), causing missing endpoints to appear as legitimate empty data.

### 3.2 Unwired Live Backend Endpoints (79 total across 11 routers)
| Router | Count | Unwired Endpoints (Selected) |
|---|---:|---|
| `integrations.py` | 24 | `POST /sources`, `POST /events`, `GET /events/{id}`, `POST /events/{id}/retry`, `POST /sources/{id}/sync-fixtures`, `POST /worker/process`, `GET /batches/{id}`, `GET /sources/{id}/checkpoints`, `GET/POST /master-mappings`, `GET /quarantine/{id}`, `GET /correlation-links/integrity-check`, `POST /correlation-links`, `POST /correlation-links/{id}/verify`, `POST /correlation-links/{id}/dispute` |
| `assurance.py` | 11 | `POST /evaluate/purchase-orders/{id}`, `POST /evaluate/invoices/{id}`, `POST /evaluate/purchase-orders/{id}/invoices`, `GET /evaluations/{id}` + all 5 sub-resources (`lines`, `exposure`, `trace`, `rules`, `unresolved`) |
| `cases.py` | 8 | `POST /assurance/cases/{id}/transition`, `POST /assurance/cases/{id}/evidence`, `PATCH /assurance/cases/{id}/capa` |
| `documents.py` | 3 | `POST /documents` |
| `workflows.py` | 4 | `GET /workflows/inbox`, `POST /workflows/approvals` |
| `services_assurance.py` | 11 | **0 unwired** (100% wired via `servicesAssuranceApi.ts`) |
| `auth.py` (4), `contracts.py` (4), `governance.py` (4), `health.py` (1), `suppliers.py` (5) | 18 | Fully or mostly wired (`GET /auth/me` & `POST /integrations/mappings` wired) |

---

## 4. Supplier Onboarding Architecture Audit

1. **What currently creates supplier records?** Only `backend/app/seed.py` and the manual `CreateSupplierDialog` ([CreateSupplierDialog.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/suppliers/components/CreateSupplierDialog.tsx)) calling `POST /api/v1/suppliers`.
2. **What is persisted in PostgreSQL?** `Supplier` rows created via `POST /api/v1/suppliers` or `seed.py`, plus `ExternalEntityMapping` rows via `POST /api/v1/integrations/mappings` and `SUPPLIER_REF` ingestion events.
3. **What remains only in `localStorage` / mocks?** The 4 simulators import static `INITIAL_SUPPLIERS` from `src/mocks/manufacturingData.ts` (never synced to PostgreSQL); `CreateSupplierDialog` imports static `MANUFACTURING_PLANTS` from `manufacturingData.ts`. No supplier edit/delete/CSV-import workflow exists.
4. **Which backend integration APIs can supply supplier records?** `POST /api/v1/integrations/events` accepts `SUPPLIER_REF` (`schemas.py:18`), and `POST /api/v1/integrations/mappings` creates `ExternalEntityMapping`. **Crucial gap:** `_persist_supplier_ref` ([normalizer.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/normalizer.py#L355-L410)) looks up an *existing* `Supplier` by `supplierCode` and raises `QuarantineRequiredError("UNMAPPED_SUPPLIER")` if missing — it **cannot** upsert new `Supplier` master records.
5. **What is missing for automatic supplier synchronization?**
   - `SUPPLIER` canonical upsert entity type in `SUPPORTED_ENTITY_TYPES` + normalizer (with source-system provenance columns or `ExternalEntityMapping` linkage and conflict/deduplication rules).
   - UI to register ERP source systems (`POST /integrations/sources`), trigger sync (`sync-fixtures` / webhook), and inspect/resolve `UNMAPPED_SUPPLIER` quarantine tickets from the Supplier Registry.
   - Consolidation of legacy `ExternalEntityMapping` (`/integrations/mappings`) and canonical `ExternalMasterMapping` (`/integrations/master-mappings`).
6. **Screens conflicting with integration-first onboarding:** `SuppliersPage` prominently exposes a primary manual `Create Supplier` button (without an admin-only / exception-only framing), lacks source-system reference badges, lacks last-sync status, and has no "Unmapped / Quarantined Suppliers" review tab.

---

## 5. Contract Onboarding Architecture Audit

1. **Implemented:** Contract listing (`GET /contracts`), manual creation (`CreateContractDialog` → `POST /contracts`), detail view (`GET /contracts/{id}` including obligations, price schedule, SLAs, documents), and human obligation verification (`POST /contracts/{id}/obligations/{oid}/verify`).
2. **Mock/simulated:** `DocumentSimulatorPage` (`ApexDMS`, `sim_dms_state_v1`) simulates publishing/revising controlled documents with SHA-256 checksums, never reaching FastAPI.
3. **Not implemented / broken:**
   - No contract edit/amendment creation workflow.
   - `Run FastAPI Extraction` (`ContractDetailPage.tsx:488`) calls non-existent `POST /contracts/{id}/extract-clauses` (`404`).
   - `DocumentIngestionTab` upload/OCR queue and `ExcelImportDialog` call non-existent `/documents/ingestion-queue*` and `/documents/excel-import` (`404`).
   - **Backend normalizer gap:** `SUPPORTED_ENTITY_TYPES` has **no `CONTRACT`**, no `CONTRACT_OBLIGATION`, and no `PRICE_SCHEDULE` entity type. `_persist_master_mapping` ([normalizer.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/normalizer.py#L413-L433)) requires an *existing* `Contract` by `contractNumber` and quarantines (`MISSING_PARENT`) if absent.
   - **Gap vs. target:** Contracts cannot currently arrive from CLM/DMS integrations; controlled historical import is blocked because `ExcelImportDialog` and `POST /documents` upload are unwired. Target UI should shift from "Create Contract" to **Contract Registry & Intelligence** (with source-system sync badges, `ExternalMasterMapping` (`entity_type="CONTRACT"`), document provenance linking, and exception-based mapping review).

---

## 6. Source Simulator Architecture Audit

All 4 simulators are **Mock/simulated**, isolated as standalone routes without `AppShell`, and store state exclusively in browser `localStorage`. **None** make HTTP requests (`fetch`/`apiRequest`) to FastAPI or emit real backend ingestion events.

| Simulator | Route | Store & `localStorage` Key | Owned Entities | Event Bus | Talks to FastAPI? | Deployment-Ready as Independent Service? |
|---|---|---|---|---|---|---|
| **ApexERP** | `/erp-simulator` | `src/simulators/erp/erpStore.ts` (`sim_erp_state_v1`) | Material master, POs, PO lines, GRNs, Invoices, Payments | `n8nEventBus` (`WF-ERP-01`, `sim_n8n_event_bus_v1`) | **No** | Conceptually clean domain boundary, **but** coupled to React bundle, `localStorage`, `INITIAL_SUPPLIERS`/`INITIAL_CONTRACTS`, and `AuthRoleProvider` login gate |
| **ApexMail** | `/email-simulator` | `src/simulators/email/emailStore.ts` (`sim_email_state_v1`) | Emails, threads, replies, attachments | `n8nEventBus` (`WF-MAIL-02`) | **No** | Same — clean store boundary, needs own API/DB and decoupled auth to deploy independently |
| **ApexQMS** | `/qms-simulator` | `src/simulators/qms/qmsStore.ts` (`sim_qms_state_v1`) | Inspection lots, accepted/rejected qty, defects, NCRs, CAPA | `n8nEventBus` (`WF-QMS-03`) | **No** | Same |
| **ApexDMS** | `/document-simulator` | `src/simulators/documents/documentStore.ts` (`sim_dms_state_v1`) | Controlled docs, versions, superseded lineage, SHA-256 | `n8nEventBus` (`WF-DMS-04`) | **No** | Same |

- **Adapters:** `src/integrations/n8nOrchestrationAdapter.ts` (`sim_n8n_event_bus_v1`) and `src/integrations/sccSourceAdapter.ts` are **100% browser-local** (zero network calls). `sccSourceAdapter` is currently **orphaned** (referenced only by `aiMockEngine.ts`, `SourceEvidenceDrawer.tsx`, and Vitest tests).
- **Clear distinction:** These are **development/demonstration browser simulators**, not real ERP/Email/QMS/DMS integrations. A future optional "Simulator Bridge" could forward `n8nEventBus` envelopes to `POST /api/v1/integrations/events` (explicitly tagged `is_simulated=true`), or the simulators can remain separate dev-only sandboxes.

---

## 7. Goods & Services Assurance UI Audit

| Dimension | Goods Assurance (`/goods-assurance`) | Services Assurance (`/services-assurance`) |
|---|---|---|
| **Status** | **Placeholder / Not wired** (Category E) | **Implemented / Backend-authoritative** (Category A) |
| **Data path** | `assuranceService.getGoodsAssurance()` → `GET /assurance/goods` (**404**) + `reconciliationService.listGoodsReconciliations()` → `GET /reconciliation/goods` (**404**), masked by `emptyOnNotFound` | `servicesAssuranceApi` → all 11 `/api/v1/assurance/services/*` endpoints (**live**) |
| **Backend readiness** | **Implemented** (11 endpoints in `assurance.py`, 20 deterministic rules) | **Implemented** (11 endpoints in `services_assurance.py`, 61 rules v`2d2b.v1`) |
| **Decimal safety** | Uses `formatCurrency` on JS `number` + client-side `computeGoodsAssuranceSummary` / `computeReconciliationSummary` | String-only decimal formatting (`decimalDisplay.ts`, zero `parseFloat`/`Number()`, verified by static Vitest guard) |
| **Evidence provenance** | Not displayed (empty) | Preserved & displayed (7 workspace sub-tabs incl. `Evidence & Trace`, calculation traces, unresolved conditions) |
| **Human approval / RBAC** | N/A (read-only dead screen) | RBAC-gated `RunServiceEvaluationDialog`; potential SLA credits not auto-deducted |

- **Client-side financial math:** [assuranceMetrics.ts](file:///c:/Users/Uday/Desktop/POC_December/src/domain/assuranceMetrics.ts) exports **21 calculation functions** using JS `number` (including `calculateVariancePct`, `calculatePriceScheduleVariance`, `calculateContractUtilizationPct`, `computeRecoverySummary`, `computeRecoveryCalculationBreakdown`, `computeDashboardSummary`, and a **hardcoded `referenceDate = '2026-12-09'`** at line 70). These must be retired or restricted strictly to display-only counts as pages migrate to backend-authoritative DTOs.

---

## 8. Investigation, Case & Governance Workflow Audit

- **Findings & Triage (`/obligations-recovery`):** **Partially implemented.** Obligations are live (composed from `GET /contracts`), while `claims` is hardcoded `[]` and the entire Exception Triage Queue (list, update triage, convert to case) hits dead `404` endpoints.
- **Evidence Correlation (`/evidence-correlation`):** **Partially implemented (read-only).** Displays live correlation links and Goods financial evaluations from PostgreSQL, but omits row click-through to evaluation detail/sub-resources and omits human `Verify` / `Dispute` buttons (`POST /integrations/correlation-links/{id}/verify` & `/dispute` already exist on backend).
- **Assurance Cases (`/assurance-cases`, `/assurance-cases/:caseId`):** **Partially implemented.** List, create, detail, evidence verification toggle, and settlement recording are live. Timeline stage completion, AI investigation, supplier clarifications, CAPA creation/updates, and verified closure hit mismatched/missing `404` endpoints (notably `/close` instead of `/transition`, and `/capas` instead of `/capa`).
- **Workflows & Approvals (`/workflows`):** **Partially implemented.** Approval list and `PATCH /workflows/approvals/{id}` (with backend SoD enforcement) are live; My Tasks (`tasks=[]`), Delegations (`delegations=[]`), and Approval History (`approvalHistory=[]`) are hardcoded empty, ignoring live `GET /workflows/inbox`.
- **Audit Trail (`/audit-trail`):** **Implemented.** Read-only `GET /audit-trail` backed by append-only PostgreSQL trigger-protected audit logs.
- **Human approval boundaries:** Enforced on the backend for obligation verification, evidence verification, approval SoD, and case FSM transitions (`EVIDENCE_INSUFFICIENT` cannot skip directly to `CONFIRMED_NON_COMPLIANCE`). Must be kept intact when wiring the missing UI buttons.

---

## 9. Sirion Benchmark Gap Assessment

Benchmark reference: **Sirion** (`https://www.sirion.ai/platform/`, AI-native CLM powered by *agentOS*).

| Capability | Sirion Benchmark | SCC Current State | Gap & Manufacturing Differentiation |
|---|---|---|---|
| **Conversational AI (`AskSirion`)** | Plain-language portfolio queries with source-linked citations & multi-step task orchestration | **Not implemented** in Live Mode (`ConversationalAiPage` is a 20-line stub; `aiMockEngine.ts` & `SourceEvidenceDrawer.tsx` are orphaned) | Re-introduce backed by real PostgreSQL + deterministic engine tool calls (no LLM-invented math). Differentiate by spanning **PO/GRN/QMS/Email**, not just contract PDFs. |
| **Specialized Agents** | Extraction, Draft, Redline, Invoice, Custom AgentOS | **Not implemented** (planned future LangGraph/agentic milestone) | Prioritize **Extraction**, **Goods/Services Reconciliation Investigator**, and **Clarification Drafter** — skip pre-signature Draft/Redline (SCC is post-signature assurance, not a CLM replacement). |
| **Contract Intelligence & Extraction** | Automated mining of legacy/3P PDFs into clauses, obligations, SLAs, rate cards | **Not implemented** (`POST /contracts/{id}/extract-clauses` is `404`) | Add async extraction pipeline (future Docling/OCR milestone) feeding `ContractObligation`, `ServiceRateCard`, and `ServiceSlaDefinition` with human verification gates. |
| **Obligation Monitoring** | Master-to-child obligation hierarchy, proactive pre-breach risk alerts, owner assignment | **Partially implemented** (flat obligations with human verification; no hierarchy or proactive alerts) | Add master/child hierarchy and tie directly to plant-level operational SLA/delivery timers (e.g. overdue work orders, missing completion certs). |
| **Evidence-Linked Answers** | Inline side-by-side clause citations | **Partially implemented** (Services `Evidence & Trace` tab is live; `SourceEvidenceDrawer` is orphaned) | Reuse/adapt `SourceEvidenceDrawer` against real backend `/evidence` and `/documents` endpoints. |
| **Invoice Reconciliation** | Contract-to-invoice matching, discrepancy detection, performance-linked credits | **Partially implemented** (Services live & strong; Goods backend live but UI unwired) | **SCC's strongest differentiator:** 4-stage manufacturing goods matching (partial deliveries, multi-GRN, QMS acceptance/rejection/pending) + exact `Decimal` waterfall + non-auto-deducted SLA credits. |
| **Enterprise Integrations** | Prebuilt ERP/CRM connectors, API extensibility | **Partially implemented** (strong backend runtime; UI missing source registration, fixture sync, retry, checkpoint views) | Expose full Integration Gateway UX (sources, batches, events, quarantine, master mappings, checkpoints) first; add real ERP/CLM/QMS adapters later. |
| **Workflow & Investigation** | Task assignment, escalation, audit-ready history | **Partially implemented** (FSM & SoD exist in backend; case sub-tabs & inbox/delegation partially wired) | Wire `/transition`, `/capa`, `/evidence`, `/workflows/inbox`, and add supplier clarification threads & recovery claim tracking. |
| **Enterprise Admin & Permissions** | RBAC, multi-entity, SOC 2 / GDPR / ISO 27001 posture | **Implemented (backend)** (RLS tx-local, RBAC, SoD, append-only audit, JWT revocation); **Partially implemented (UI)** (no role-filtered nav, JWT in `localStorage`) | Add role-aware nav visibility, keep RBAC backend-authoritative, and evaluate `HttpOnly` cookie session hardening post-PoC. |

---

## 10. Recommended Target Navigation

*Proposal only — do not remove existing routes during migration; use redirects or aliases where consolidated.*

| Conceptual Module | Proposed Sidebar Items | Mapped Existing Route(s) | Action |
|---|---|---|---|
| **Overview** | Executive Dashboard | `/` | Retain |
| **Intelligence** | Ask SCC *(flagged "Preview / Coming Soon" until backend agent ships)* | `/ai-assistant` | Retain (move from dead stub to roadmap-gated view) |
| **Supplier Intelligence** | Supplier Registry *(with Unmapped Quarantine & ERP Refs tabs)* | `/suppliers`, `/suppliers/:supplierId` | Rename / evolve (demote manual Create to Admin exception) |
| **Contract Intelligence** | Contract Registry, Obligation Monitoring | `/contracts`, `/contracts/:contractId`, `/obligations-recovery?tab=obligations` | Retain / consolidate obligations tab |
| **Assurance** | Goods Assurance, Services Assurance | `/goods-assurance`, `/services-assurance` | Retain (migrate Goods to `/api/v1/assurance/*`) |
| **Investigations** | Findings & Triage, Assurance Cases, Evidence Correlation, Recovery & Settlements | `/obligations-recovery`, `/assurance-cases`, `/assurance-cases/:caseId`, `/evidence-correlation`, `/obligations-recovery?tab=recovery` | Consolidate & wire mutations |
| **Evidence & Documents** | Document Repository & Ingestion | `/documents` | Retain (wire `POST /documents` & ingestion status) |
| **Integrations** | Source Systems & Sync, Event Monitoring, Master Mapping & Quarantine | `/settings?tab=integrations`, `/event-monitoring`, `/settings?tab=mapping` | **Promote** out of Settings into first-class top-level group |
| **Administration** | Workflows & Approvals, Compliance Rules, Users & Roles, Audit Trail, Platform Settings | `/workflows`, `/settings?tab=rules`, `/settings?tab=org`, `/audit-trail`, `/settings` | Keep Workflows/Audit/Settings; move Rules & Org under Admin |
| **Dev / Sandbox Only** | ApexERP, ApexMail, ApexQMS, ApexDMS | `/erp-simulator`, `/email-simulator`, `/qms-simulator`, `/document-simulator` | **Keep simulator-only / dev-only** (gate behind env flag or Admin Sandbox drawer instead of `2xl:`-only header dropdown) |

---

## 11. Prioritized Page-by-Page Migration Roadmap

| Phase | Priority / Scope | Pages / Files | Key Backend / DB / Integration Dependencies | RBAC & Risks | Acceptance Criteria |
|---|---|---|---|---|---|
| **Phase 1** | **Goods Assurance UI Migration** *(mirror 2D.3.1–2D.3.2)* | `/goods-assurance`, new `goodsAssuranceApi.ts` + `types/goodsAssurance.ts` | Uses **existing** 11 `/api/v1/assurance/*` endpoints (zero backend changes) | Same RBAC as Services; risk: JS `number` math → reuse `decimalDisplay.ts` | Zero 404s; displays persisted PO/Invoice evaluations, lines, exposure, traces, rules, unresolved conditions |
| **Phase 2** | **Fix Existing Mismatched Endpoints & Remove Silent 404s** | `/settings`, `/assurance-cases/:caseId`, `/workflows`, `/evidence-correlation`, `/event-monitoring`, `apiClient.ts` | Uses **existing** `sync-fixtures`, `POST /sources`, `events/{id}/retry`, `worker/process`, `correlation-links/{verify,dispute}`, `cases/{id}/transition`, `cases/{id}/capa`, `workflows/inbox`, `POST /documents`, `master-mappings` | Enforce `can(...)` on every newly exposed button; risk: removing `emptyOnNotFound` exposes honest errors → show clear `ErrorState` / "Not yet available" badges | All 25+ unwired existing endpoints accessible where appropriate; zero `emptyOnNotFound` hiding real failures; `sync-fixtures` & retry work from UI |
| **Phase 3** | **Integration-First Supplier & Contract Onboarding** | `/suppliers`, `/suppliers/:supplierId`, `/contracts`, `/contracts/:contractId`, `normalizer.py`, `schemas.py` | **Backend:** add `SUPPLIER` & `CONTRACT` upsert types (plus optional migration for source-provenance metadata), `PATCH /integrations/mappings/{id}`, unify `ExternalMasterMapping` vs `ExternalEntityMapping` | Restrict manual Create Supplier/Contract to `ORG_ADMIN` / `PLATFORM_ADMIN` exception; risk: duplicate vendor creation → deterministic dedup + quarantine on conflict | New suppliers & contracts ingested from `POST /integrations/events` without pre-seeding; source-system badges & last-sync timestamps visible; quarantine resolution works from Registry |
| **Phase 4** | **Complete Case & Recovery Workflows** | `/obligations-recovery`, `/assurance-cases/:caseId`, `OnDemandInvestigationDialog`, `WorkflowsPage` | **Backend:** add endpoints for recovery claims list, exception triage, case clarifications, delegations, `On-Demand` unified runner, and `GET /assurance/services/*` raw entity browse picker | Preserve SoD & FSM guards; never auto-convert exceptions to confirmed breaches | Full exception → case → clarification → CAPA → approval → settlement → verified closure flow persists in PostgreSQL |
| **Phase 5** | **Dead Code Cleanup & Simulator Bridge (Optional)** | Remove/archive orphaned `mockRepository.ts`, `workspaceDemoStore.ts`, `aiMockEngine.ts` (keep `SourceEvidenceDrawer` & `moneyMath`); fix `referenceDate` in `assuranceMetrics.ts` | Optional: dev-only bridge posting simulator events to `POST /api/v1/integrations/events` with `is_simulated=true`; optionally exempt simulators from `LiveLoginGate` | Risk: breaking Vitest unit tests referencing `aiMockEngine`/`sccSourceAdapter` → migrate tests or archive cleanly | Zero orphaned mock files; zero client-side financial recalculation; simulator changes optionally visible in live SCC |
| **Phase 6** | **Document Extraction & Agentic AI Runtime** *(future)* | `/documents`, `/contracts/:contractId`, `/ai-assistant`, `CaseAiInvestigationTab` | Future Docling/OCR + `pgvector` + LangGraph/MCP milestone (out of scope until approved) | Strict tool-access RBAC & tenant RLS; AI explains/investigates only, never overrides deterministic engine | `/ai-assistant` answers queries against live PostgreSQL with real clickable `SourceEvidenceDrawer` citations |

---

## 12. Architecture Risks and Dependencies

1. **Silent 404 masking (`emptyOnNotFound`):** Users cannot distinguish "no discrepancies" from "endpoint not implemented" in 11+ service calls.
2. **Dual external mapping tables (`ExternalEntityMapping` vs `ExternalMasterMapping`):** UI writes to legacy `/integrations/mappings`, while the integration normalizer writes to `ExternalMasterMapping` for contracts/plants/SKUs/services.
3. **Dual disconnected event stores:** Simulators write to `localStorage` (`sim_*_v1`), creating confusion during demos when live SCC screens show empty tables.
4. **Hardcoded date & JS float math in `assuranceMetrics.ts`:** Line 70 defaults `referenceDate = '2026-12-09'`; 21 helper functions use IEEE-754 `number` rather than `Decimal` strings.
5. **JWT in `localStorage` (`scc_fastapi_auth_session_v1`):** Standard PoC trade-off; vulnerable to XSS compared to `HttpOnly; Secure; SameSite` cookies.
6. **External Simulators dropdown hidden below `2xl:` (`AppShell.tsx:349`):** Inaccessible on standard laptop viewports (`1280px`–`1440px`) without typing the URL directly.
7. **Orphaned code maintenance burden:** ~2,500+ lines of unreachable mock/AI code (`mockRepository.ts` alone is 1,610 lines) remain in `src/`.

---

## 13. Protected Architecture Invariants

All future migration phases **must** preserve:
- FastAPI + PostgreSQL 16 remain the single authoritative write/persistence layer.
- Supplier and contract master data remain source-system-owned (SCC stores synchronized copies + external mappings + provenance).
- SCC owns assurance findings, evaluations, cases, investigations, approvals, and recovery orchestration.
- Zero `localStorage` as an authoritative enterprise business database (restricted to UI preferences and PoC auth token).
- Deterministic backend-authoritative financial calculations using Python `Decimal` / `NUMERIC(18,4)` and string-only frontend formatting (`decimalDisplay.ts`).
- Full source-record provenance on every finding, citation, and document.
- Potential discrepancies / `EVIDENCE_INSUFFICIENT` never automatically become confirmed breaches.
- Mandatory human approval & SoD for consequential actions.
- Transaction-local PostgreSQL RLS (`set_config(..., true)` + `after_begin` + pool `reset`), composite FKs, append-only audit logs, and RBAC (Task 2D.3.4 invariants).

---

## 14. Final Recommendations

1. **Approve Phase 1 (Goods Assurance UI Migration) next** — highest user-visible value with **zero backend risk**, reusing the proven Task 2D.3.1–2D.3.2 blueprint and eliminating the largest empty/dead page (`/goods-assurance`).
2. **Follow immediately with Phase 2 (Endpoint Re-wiring & Integration Gateway UI)** — unlocks ~25 already-built backend endpoints (`sync-fixtures`, `POST /sources`, `events/{id}/retry`, `correlation-links/{verify,dispute}`, `cases/{id}/transition`, `workflows/inbox`, `POST /documents`) with minimal frontend-only effort, and removes `emptyOnNotFound` masking.
3. **Execute Phase 3 (Integration-First Supplier & Contract Onboarding)** once the backend normalizer is extended with `SUPPLIER` and `CONTRACT` upsert contracts and unified master-mapping semantics.
4. **Defer Phase 6 (Agentic AI / Extraction / n8n / MCP)** until Phases 1–4 ensure every underlying operational table and workflow is live and authoritative.

**Stopping here — awaiting review and approval before starting any implementation phase.**
