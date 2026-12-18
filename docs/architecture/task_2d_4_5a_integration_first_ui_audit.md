# Task 2D.4.5A — Integration-First UI Audit & Design

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Repository:** `https://github.com/Aneesha0503/supplier-contract-control` (branch `main`, audited against uncommitted working tree post-Task 2D.4.4)
- **Audit Scope:** Strictly **READ-ONLY** audit and UI design (`docs/architecture/task_2d_4_5a_integration_first_ui_audit.md` only — zero edits to frontend/backend source code, models, migrations, APIs, dependencies, configs, or git state)
- **Date:** 2026-12-17

> **Capability Classification Legend (Strict Honesty Rule)**
> - `OPERATIONAL (BACKEND LIVE)` — Wired to live FastAPI + PostgreSQL 16 (RLS) and returning persisted tenant data.
> - `PARTIAL / MISMATCHED` — Mixes live FastAPI calls with hardcoded empty stubs (`[]`), dead `404` endpoints, missing DTO fields, or misleading labels.
> - `SIMULATED (DEV TOOL)` — Operational within isolated browser `localStorage` (`ErpSimulatorPage`, `QmsSimulatorPage`, `EmailSimulatorPage`, `DocumentSimulatorPage`) or server-side `MockFixtureSourceAdapter`; **NOT** a live external ERP/QMS/CLM/Mail production connection.
> - `MOCK / PLACEHOLDER` — Intentional empty stub (`ConversationalAiPage`), dead placeholder UI, or hardcoded unbacked table section.
> - `PLANNED (FUTURE)` — Capability gated on later milestones (e.g., Migration `0007` Contract Versioning, `CONTRACT` / `CONTRACT_AMENDMENT` ingestion, n8n/live simulator bridge, OCR/AI extraction).

---

## 1. Current UI Audit

Inspection across all **131+ frontend files** (`src/`) and **11 FastAPI v1 routers** (`backend/app/api/v1/`) shows an uneven transition from an earlier UI-first prototype to an integration-first, backend-authoritative enterprise platform:

### 1.1 Shell, Navigation & Global Controls (`AppShell.tsx`, `navigation.ts`, `router.tsx`)
- **Sidebar Bloat & Duplicate Query Routes ([navigation.ts](file:///c:/Users/Uday/Desktop/POC_December/src/components/layout/navigation.ts)):** Renders `19` links across `7` groups (`Overview`, `Intelligence`, `Suppliers & Commercial`, `Operations`, `Evidence & Assurance`, `Financial & Automation`, `Integrations & Admin`). Five links (`Contract Obligations`, `Recovery & Settlements`, `Integrations & Sources`, `Data Mapping`, `Users & Roles`) are deep links (`?tab=...`) into `/obligations-recovery` or `/settings`, burying integration management under **Integrations & Admin** rather than treating Integrations, Supplier Intelligence, and Contract Intelligence as core platform pillars.
- **No Role-Tailored Navigation:** `AppShell.tsx:147-186` renders all `19` sidebar links identically for all `6` `UserRole` profiles ([permissions.ts](file:///c:/Users/Uday/Desktop/POC_December/src/domain/permissions.ts)); RBAC is enforced only inside page tabs/buttons (`can(...)`) and backend `403`.
- **Global Search Narrowly Hardcoded (`AppShell.tsx:130-145`):** Only recognizes prefixes `MSA/SLA/BPA/TOL/LOG` (`/contracts?q=`), `SUP` (`/suppliers?q=`), and `SAC` (`/assurance-cases`); ignores external vendor IDs, PO numbers, GRNs, invoices, event IDs, or trace IDs.
- **Simulator Launcher Hidden Below `2xl:` (`AppShell.tsx:349`):** The `External Simulators` `<Select>` is wrapped in `hidden 2xl:block`, making standalone simulators unreachable from the top bar on standard `1280px–1440px` laptops.
- **Broken Global `On-Demand Check` Launcher (`AppShell.tsx:375-383`, `OnDemandInvestigationDialog.tsx`):** Calls dead legacy endpoints (`/assurance/goods`, `/assurance/services`, `/assurance/investigations/run`, `/assurance/runs/{id}/open-case`) instead of `/assurance/evaluate/*` or `/assurance/services/evaluate/*`.
- **Auth Gate Coupled to Simulators (`App.tsx`, `AuthRoleProvider.tsx`, `router.tsx`):** All `21` explicit routes sit inside `<AuthRoleProvider>` + `<LiveLoginGate>`, requiring SCC JWT login even before viewing standalone external simulators, and `SettingsPage.tsx:89,111,186` still shows `http://localhost:8000/api/v1` while `apiClient.ts:6` defaults to `http://127.0.0.1:8001/api/v1`.

### 1.2 Suppliers UI (`SuppliersPage.tsx`, `SupplierDetailPage.tsx`, `CreateSupplierDialog.tsx`)
- **Manual-First Onboarding (`SuppliersPage.tsx:157-160`):** Primary PageHeader CTA is **`+ Onboard Supplier`**, opening a `14`-field manual legal-entity form (`CreateSupplierDialog.tsx`).
- **Task 2D.4.2 / 2D.4.4 Backend Fields Ignored:** `backend/app/api/v1/suppliers.py:156-167` already serializes `legalEntityId`, `normalizedName`, `recordOrigin`, `sourceSystemId`, `externalRecordId`, `externalVersion`, `sourceUpdatedAt`, `lastSyncedAt`, `syncStatus`, `identityVerificationStatus`, and `candidateReviewStatus` — yet **`Supplier` DTO (`src/types/supplier.ts:22-49`) defines none of them**, and `SuppliersPage` displays none of them.
- **Governance Edit (`PATCH /suppliers/{id}`) Unwired & Unprotected:** Users cannot edit SCC-owned fields (`tier`, `riskLevel`, `accountOwner`, `monitoringEnabled`, `notes`) from `SupplierDetailPage`, and the UI has zero indication of **D-6 ERP-vs-SCC field ownership** (`409 SOURCE_OWNED_FIELD_LOCKED`).
- **Empty Tab Projections (`suppliers.py:447-449`, `SupplierDetailPage.tsx:374-377`):** `GET /suppliers/{id}` returns hardcoded `exceptions: []`, `goodsReceipts: []`, `workOrders: []`, leaving those tabs permanently empty on live data.
- **Single-Step Unverified Mappings (`DataSourcesIntegrationsTab.tsx:202-219`, `suppliers.py:564`):** `POST /integrations/mappings` creates mappings with `verified: false` (enforcing SoD under Task 2D.4.4), yet `SupplierDetailPage.tsx:449-463` only renders `Active`/`Draft` (`monitoringEnabled`) — hiding `verified`, `mappingStatus`, `isPrimarySource`, and exposing **no Verify / Deprecate / Set Primary actions**. Clicking `Configure Scope` (`L438`) exits to `/settings?tab=integrations`.

### 1.3 Contracts UI (`ContractsPage.tsx`, `ContractDetailPage.tsx`, `CreateContractDialog.tsx`)
- **Manual-First Creation (`ContractsPage.tsx:169-172`):** Primary CTA is **`+ Register Contract`** (`CreateContractDialog.tsx`), hardcoding `currency="USD"` on the backend (`contracts.py:225`) and forcing manual entry of `expirationDate`, `contractOwner`, and `legalReviewer`.
- **Verified Runtime & Data Bugs (`ContractDetailPage.tsx:312-375` vs `contracts.py:368-381`):**
  - Backend returns `version` and `summary` and **omits** `modifiedClauses` & `legalApprover`; frontend reads `versionNumber`, `changeSummary`, `legalApprover`, and unguarded `row.original.modifiedClauses.map(...)` (**runtime `TypeError` crash risk** on live `Amendments & Versions` tab!).
  - Frontend renders `commercialDeltaUsd > 0 ? ... : 'Terms Only ($0)'` (`L349-351`), hiding negative price-reduction deltas as `$0`.
  - `src/types/contract.ts:72` restricts `currency` to `'USD' | 'EUR'` instead of backend ISO-4217 strings.
- **Dead Extraction Button (`ContractDetailPage.tsx:485-493`):** **`Run FastAPI Extraction`** calls `POST /contracts/{id}/extract-clauses`, which returns `404` (does not exist on `contracts.py`).
- **Missing Integration Context:** No `Source System`, `External Contract ID`, `ExternalMasterMapping` status (`entity_type = 'CONTRACT'`), `Current Version`, `Last Synced`, or `Parent MSA` hierarchy display.

### 1.4 Integration, Mapping & Event Monitoring UIs
- **`EventMonitoringPage.tsx` (`OPERATIONAL (BACKEND LIVE)`):** Reads `GET /integrations/events`, triggers `POST /integrations/events/{id}/retry` and `POST /integrations/worker/process`. **Missing:** source-system filter, `traceId` filter, `GET /integrations/events/{id}` raw payload inspector, `IngestionBatch` history link, and `SourceSyncCheckpoint` watermark view.
- **`DataSourcesIntegrationsTab.tsx` (`PARTIAL / MISMATCHED`):**
  - Calls live `/integrations/health`, `/integrations/sources`, `/integrations/batches`, `/integrations/worker/process`, and `sync-fixtures`.
  - **Misleading & Stale Copy:** Top banner (`L443-447`) and `EnterpriseIntegrationCatalogue.tsx:447` claim *"(Simulated Connectors)"* and *"require the planned FastAPI backend"* even though PostgreSQL `source_systems` and `sync-fixtures` are live! Conversely, `enterpriseService.listEnterpriseConnectors` (`L65`) **hardcodes `isSimulated: true` even if `s.isSimulated === false`**, sets `recordsSyncedLastRun: 0`, sets `emails: []`, and exposes a dead **`Extract Attachment`** button (`EnterpriseIntegrationCatalogue.tsx:258`) calling non-existent `POST /integrations/emails/{id}/ingest` (`404`).
- **`DataMappingQualityTab.tsx` (`PARTIAL / MISMATCHED`):**
  - Reads live `GET /integrations/quarantine` and `GET /integrations/master-mappings`, and resolves via `POST /integrations/quarantine/{id}/resolve` + `POST /integrations/quarantine/replay`.
  - **Critical Gaps:** Hardcodes `fieldMappings: []` and `versions: []` (`enterpriseService.ts:168-169`, leaving two large sections permanently empty!); shows raw `sourceSystemId` UUIDs and `amountUsd: 0`; renders `Map to Supplier` **only** when `issueType === 'Unmatched Supplier'` (`L236`), omitting **Contract / PO / Service mapping** and **D-1 `CREATE_NEW_AND_REPLAY` / `VERIFY_MAPPING_AND_REPLAY`** buttons added in Task 2D.4.4; **never calls** `GET /integrations/mappings/unified` or `PATCH /integrations/master-mappings/{id}` (`VERIFY`, `DEACTIVATE`, `DEPRECATE`, `SET_PRIMARY`).

### 1.5 Document Repository (`DocumentsPage.tsx`, `DocumentIngestionTab.tsx`, `ExcelImportDialog.tsx`)
- `Document Catalog` (`GET /documents`, `GET /documents/{id}/versions`) is **live**.
- Entire `Ingestion & Processing Queue` tab (`DocumentIngestionTab.tsx` + `ExcelImportDialog.tsx`) calls non-existent `/documents/ingestion-queue*` and `/documents/excel-import` (`404`). Note: live `POST /api/v1/documents` metadata registration exists (`documents.py:80`) and is unused by UI.

### 1.6 The Four Standalone Simulators (`ErpSimulatorPage`, `QmsSimulatorPage`, `EmailSimulatorPage`, `DocumentSimulatorPage`)
- All 4 simulators persist **exclusively** in browser `localStorage` (`sim_erp_state_v1`, `sim_qms_state_v1`, `sim_email_state_v1`, `sim_dms_state_v1`) and emit events only to in-browser `n8nEventBus` (`sim_n8n_event_bus_v1`).
- **Disconnection Trap:** Toast copy in `ErpSimulatorPage.tsx:169,188,210`, `QmsSimulatorPage.tsx:127,269`, `EmailSimulatorPage.tsx:132,155`, and `DocumentSimulatorPage.tsx:109` tells users *"emitted to SCC Event Monitoring"* / *"WF-ERP-01 / WF-MAIL-02 / WF-QMS-03 / WF-DMS-04"*, yet **`EventMonitoringPage` reads PostgreSQL `ingestion_events` and shows ZERO events created in any simulator!**

---

## 2. Manual-First Functionality Inventory

| Screen / Component | Current Manual-First Action / Artifact | Underlying Endpoint / State | Repositioning Recommendation |
|---|---|---|---|
| **Suppliers Directory** (`SuppliersPage.tsx:157`) | Primary blue `+ Onboard Supplier` CTA (`CreateSupplierDialog`) | `POST /api/v1/suppliers` (live, sets `record_origin = "MANUAL"`) | **Demote** to secondary `Admin / Fallback → + Manual Exception Supplier` drawer; replace primary CTA with `Sync ERP Sources` / `Open Identity Review Queue`. |
| **Contracts Directory** (`ContractsPage.tsx:169`) | Primary blue `+ Register Contract` CTA (`CreateContractDialog`, USD hardcoded) | `POST /api/v1/contracts` (live) | **Demote** to secondary `Fallback / Historical Contract Entry`; prioritize synced CLM/ERP contract discovery & mapping status. |
| **Contract Detail** (`ContractDetailPage.tsx:485`) | `Run FastAPI Extraction` button | `POST /contracts/{id}/extract-clauses` (**404 dead button**) | Replace with honest **Document & Extraction Status** panel (`Planned — Async OCR/AI Pipeline`) + preserve working human **`Verify & Activate`** obligation gate (`L180`). |
| **Global Header** (`AppShell.tsx:375`) & Detail pages | `On-Demand Check` (`OnDemandInvestigationDialog`) | `POST /assurance/investigations/run` (**404 dead**) | Route goods checks to `RunGoodsEvaluationDialog` (`/assurance/evaluate/*`) and services checks to `RunServiceEvaluationDialog` (`/assurance/services/evaluate/*`). |
| **Document Repository** (`DocumentsPage.tsx:155`) | Primary `Upload Document` + `Ingestion & Processing Queue` + `Excel Import` | `/documents/ingestion-queue*`, `/documents/excel-import` (**404 dead**) | Clearly separate **Live Document Metadata Registry** (`GET/POST /documents`) from **Planned OCR/Excel Ingestion Queue** (honest roadmap state). |
| **Integration Catalogue** (`DataSourcesIntegrationsTab.tsx:507`) | Manual `Register Source System` + `Map External Vendor ID` (no verify step) | `POST /integrations/sources`, `POST /integrations/mappings` (live) | Re-frame around **Connector Health & Sync Batches**; add two-step SoD **Verify Mapping** action and surface `ExternalMasterMapping`. |
| **Compliance Rules** (`ComplianceRulesTab.tsx`) | `Edit Rule` dialog on deterministic catalog | `PATCH /compliance/rules/{id}` (**404 dead**) | Make rules panel **Read-Only Deterministic Rule Catalog** (`GET /assurance/rules`, plus `GET /assurance/services/rules`), removing broken `PATCH` edit until parameterized tolerances exist. |

---

## 3. Supplier Intelligence Proposed Design

Transform `/suppliers` from a flat manual CRUD directory into SCC's **Supplier Intelligence** workspace, preserving `/suppliers` and `/suppliers/:supplierId` routes.

### 3.1 Workspace Sections / Tabs under `/suppliers`
1. **Supplier Registry (Default View):**
   - Shows every canonical supplier in `suppliers` with columns:
     - **Canonical Identity:** `legalName`, `code`, `normalizedName`, `taxId`, `dunsNumber`.
     - **Provenance & Source:** `recordOrigin` badge (`INTEGRATED`, `MANUAL`, `SEED`), primary `SourceSystem` name, `externalRecordId` + `externalVersion`.
     - **Verification & Sync Status:** `identityVerificationStatus` (`VERIFIED`, `PENDING_REVIEW`), `syncStatus` (`SYNCED`, `STALE`, `CONFLICT`), `lastSyncedAt`.
     - **Assurance Posture:** `activeContractCount`, `openExceptionCount`, `identifiedExposureUsd`, `complianceScorePct`.
   - **Header Actions:** Primary `Inspect Identity Queue ({n})` / `Sync ERP Fixture`; Secondary `Controlled Fallback` dropdown containing `+ Manual Exception Supplier` (`CreateSupplierDialog`, RBAC-gated `supplier:create`).
2. **Discovered Suppliers (Filter / Sub-Tab):**
   - Surfaces recently ingested `INTEGRATED` suppliers (`recordOrigin = 'INTEGRATED'`), first-seen timestamp (`createdAt` / `lastSyncedAt`), and newly created unverified mappings awaiting second-person SoD verification (`GET /integrations/mappings/unified?entity_type=SUPPLIER&verified=false`).
3. **Verified Suppliers (Filter / Sub-Tab):**
   - Verified, active canonical suppliers (`identityVerificationStatus = 'VERIFIED'`, `status = 'Active'`) with confirmed active primary `ExternalEntityMapping` (`isPrimarySource = true`) and active continuous monitoring scope.
4. **Identity Review Queue (Dedicated Tab on `/suppliers?tab=identity-queue`):**
   - Powered by `GET /integrations/quarantine?status=OPEN` (filtered to `SUPPLIER` / `SUPPLIER_REF` + `AMBIGUOUS_SUPPLIER_MATCH`, `CONFLICTING_TAX_ID_OR_DUNS`, `CONFLICTING_SUPPLIER_CODE`, `UNVERIFIED_SUPPLIER_MAPPING`, `EQUAL_TIMESTAMP_CONFLICT`) **plus** unverified `ExternalEntityMapping` rows (`verified = false`).
   - Displays **D-1 Non-Auto-Merge Side-by-Side Comparison**: incoming source payload (`externalVendorId`, `legalName`, `taxId`, `dunsNumber`, `sourceSystem`) vs `validation_errors.candidates[]`.
   - **Human Actions (Live Backend APIs):**
     - `Link to Existing Candidate` → `POST /integrations/quarantine/{id}/resolve` (`MAP_PENDING_REPLAY`)
     - `Authorize Distinct New Supplier` → `POST /integrations/quarantine/{id}/resolve` (`CREATE_NEW_AND_REPLAY`)
     - `Verify Existing Mapping & Replay` → `POST /integrations/quarantine/{id}/resolve` (`VERIFY_MAPPING_AND_REPLAY`, SoD-enforced!)
     - `Verify / Deactivate / Deprecate / Set Primary` on vendor mappings → `PATCH /integrations/mappings/{id}`
     - `Replay Resolved` → `POST /integrations/quarantine/replay`
5. **Synchronization Status, Source Provenance & Integration Exceptions (Sub-Tabs & `SupplierDetailPage`):**
   - **Provenance & Field Ownership Card (`SupplierDetailPage`):** Visually splits fields into **ERP-Owned (Read-Only in SCC — locked on `INTEGRATED` suppliers)** vs **SCC-Owned Governance Annotations** (`tier`, `riskLevel`, `category`, `accountOwner`, `monitoringEnabled`, `plantsServed`, `isoCertifications`, `notes`) editable via a new **`Edit Governance Profile`** drawer calling `PATCH /api/v1/suppliers/{supplierId}` (gracefully surfacing `409 SOURCE_OWNED_FIELD_LOCKED` if ever rejected).
   - **Cross-System Vendor Mappings Card (`SupplierDetailPage`):** Uses `GET /integrations/mappings/unified?supplier_id={id}` to show `sourceSystem`, `externalVendorId`, `verified`, `isPrimarySource`, `mappingStatus`, `lastMatchedAt` with SoD Verify / Set Primary / Deprecate controls.
   - **Live Contracts, Evaluations & Assurance Cases Tabs (`SupplierDetailPage`):** Replace dead `exceptions`/`goodsReceipts`/`workOrders` empty arrays with links/queries to live `GET /assurance/evaluations?supplier_id=...`, `GET /assurance/services/evaluations?...`, and `AssuranceCase` rows.

---

## 4. Contract Intelligence Proposed Design

Transform `/contracts` into **Contract Intelligence** while strictly honoring the **no contract-versioning backend implementation** rule in this audit and transparently distinguishing live vs planned capabilities.

### 4.1 Workspace Sections / Tabs under `/contracts`
1. **Contract Registry (Default View):**
   - Lists canonical PostgreSQL contracts (`GET /contracts`) with added columns for **Source Origin / Mapped External ID** (cross-referenced from `GET /integrations/master-mappings?entity_type=CONTRACT`), **Active Obligations & Verification Count**, **Currency**, **Total Value / YTD Spend**, and **Open Exposure**.
   - **Header Actions:** Primary `View Contract Mappings & Sync`; Secondary `Fallback → + Manual Contract` (`CreateContractDialog` with multi-currency awareness planned).
2. **Discovered Contracts & Contract Sources (`PLANNED (FUTURE)` + `OPERATIONAL` Mapping View):**
   - Top **Planned Capability Banner** transparently states: *Automated CLM/ERP contract discovery (`CONTRACT` & `CONTRACT_AMENDMENT` ingestion) and immutable version snapshots are designed in Task 2D.4.5A and scheduled for Migration `0007` + Task 2D.4.5b/c.*
   - Below the banner, shows live **`ExternalMasterMapping` records (`entity_type = 'CONTRACT'`)** from `GET /integrations/master-mappings?entity_type=CONTRACT`, allowing authorized users to **Create, Verify (SoD), Deprecate, or Set Primary** external contract ID mappings (`POST/PATCH /integrations/master-mappings`) right inside Contract Intelligence.
3. **Contract Version History & Amendment Timeline (`ContractDetailPage` Tab):**
   - **Immediate Safety Fixes Required (in implementation phase):** Fix the `ContractDetailPage.tsx:312-375` vs `contracts.py:368-381` DTO mismatches (`version` vs `versionNumber`, `summary` vs `changeSummary`, null-safe `modifiedClauses ?? []` preventing `TypeError`, signed negative delta formatting, ISO currency display).
   - **Timeline Staging (with Planned Placeholder Badges):** Render persisted `v1.0` baseline rows from PostgreSQL clearly, and display clearly labeled **`Planned (Migration 0007)`** placeholders for **Immutable Term Snapshots Diff** (`v1.0` vs `v2.0`), **Future-Scheduled Effective Amendments**, and **Point-in-Time `AssuranceRun.contract_version_id` Traceability** (never falsely claiming historical snapshotting is active today).
4. **Document Intake & Obligation Extraction Status (`ContractDetailPage` + `/contracts?tab=intake`):**
   - **Live Today:** Executed contract documents linked via `GET /documents` (filtered by `contractId`), manual/metadata document registration (`POST /documents`), and the **live Human Governance Gate** (`Verify & Activate` calling `POST /contracts/{id}/obligations/{oid}/verify` for `DRAFT_AI_EXTRACTED` → `VERIFIED_ACTIVE` obligations).
   - **Honest Placeholder (`NOT IMPLEMENTED / PLANNED`):** Replace the broken `Run FastAPI Extraction` (`404`) button with an explicit status badge: **`Automated Clause Extraction Pipeline — Planned (Async Worker & LLM/OCR Service Not Connected)`**. Do **not** invent extraction job percentages or mock OCR confidence scores.
5. **Contract Mapping Exceptions & Synchronization Status (`/contracts?tab=exceptions`):**
   - Live filtered view of `GET /integrations/quarantine` for records failing contract resolution (`MISSING_PARENT` / `UNMAPPED_CONTRACT` / `SERVICE_RATE_CARD` / `PURCHASE_ORDER` lacking contract mapping), allowing operators to **Map to Contract (`resolvedContractId` via `MAP_PENDING_REPLAY`)** — which now auto-creates a verified `ExternalMasterMapping` per Task 2D.4.4 — and trigger **`Replay Quarantined`**!

---

## 5. Integration Management Proposed Design

Consolidate scattered integration controls (`Settings -> Continuous Monitoring & Integrations`, `Settings -> Data Mapping & Quality`, and `Event Monitoring`) into a cohesive, transparent **Integrations** experience anchored by one strict rule: **every source card must carry an explicit runtime-classification badge and live PostgreSQL metrics**.

### 5.1 Four Explicit Source Classifications (Mandatory UI Badges)
| Badge | Meaning | Examples | Allowed User Copy |
|---|---|---|---|
| `PRODUCTION_LIVE` | Real external webhook/API/OAuth connector pushing/pulling live tenant ERP/CLM/QMS data *(future customer deployments)* | *(None active in POC today)* | "Live external connection to customer system" |
| `DEV_FIXTURE_BACKEND` | Real FastAPI + PostgreSQL `source_systems` executing server-side `MockFixtureSourceAdapter` bundles (`sync-fixtures`) | `ERP-SAP-S4`, `CLM-ARIBA`, `QMS-ETQ`, `MAIL-EXCHANGE`, `CMMS-MAXIMO` when `isSimulated = true` in PG | "PostgreSQL Integration Gateway (Server Fixture Adapter — Simulated Customer Data)" |
| `BROWSER_SIMULATOR` | Standalone interactive React + `localStorage` demo apps (`/erp-simulator`, `/qms-simulator`, `/email-simulator`, `/document-simulator`) | `ApexERP`, `ApexQMS`, `ApexMail`, `ApexDMS` | "Browser-Only External System Simulator (Does not write to FastAPI PostgreSQL yet)" |
| `PLANNED_FUTURE` | Pre-configured catalogue blueprints or webhook/SFTP channels not yet implemented on backend | Direct SAP OAuth, Outlook Graph API, n8n Orchestration (`POST /api/v1/webhooks/*`) | "Planned Integration Blueprint — Not Configured" |

### 5.2 Integration Workspace Tabs (`/integrations` or `/settings?tab=integrations` + `/event-monitoring`)
1. **Source Systems & Health Overview:**
   - Powered by `GET /integrations/health` + `GET /integrations/sources` + `GET /integrations/batches`.
   - Each card strictly honors backend `s.isSimulated` (fixing `enterpriseService.ts:65`), displays `connectionStatus`, `integrationMode`, `domainType`, `syncSchedule`, `lastSyncAt`, `lastErrorCode`, **Events Received / Processed / Quarantined / Failed** aggregated from `GET /integrations/batches` & `GET /integrations/events`, and `source_sync_checkpoints` (`GET /integrations/sources/{id}/checkpoints`).
   - Action controls: **Sync Fixture Bundle** (letting the operator choose among the actual backend scenarios such as `full_happy_path`, `supplier_onboarding_and_updates`, `supplier_identity_conflicts`, `services_happy_path`, `error_quarantine_cases`), **Process Worker Queue** (`POST /integrations/worker/process`), **Update Status / Schedule** (`PATCH /integrations/sources/{id}`), and **Register Source System** (`POST /integrations/sources`).
2. **Quarantine & Resolution Queue:**
   - Live `GET /integrations/quarantine`, resolving **all** quarantine types (`SUPPLIER`, `CONTRACT`, `PURCHASE_ORDER`, `GOODS_RECEIPT`, `SERVICE_RATE_CARD`, etc.) with `MAP_PENDING_REPLAY` (Supplier **or** Contract selector), `CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`, `SUPPRESS`, and `Replay` (`POST /integrations/quarantine/replay`). Resolve `sourceSystemId` UUIDs to `SourceSystem.name` client-side!
   - Remove the empty hardcoded `fieldMappings: []` / `versions: []` tables unless backed by a live schema/metadata endpoint, or clearly label canonical schema rules as **Documentation Reference (Static Backend Contract)** rather than fake dynamic rules.
3. **Unified Identity Mappings:**
   - Powered by live `GET /integrations/mappings/unified` supporting filters by `entity_type` (`SUPPLIER`, `CONTRACT`, `PLANT`, `LEGAL_ENTITY`, `MATERIAL_SKU`, `SERVICE_CODE`), `source_system_id`, `mapping_status`, and `verified`.
   - Full SoD actions: `Create`, `Verify` (with disabled/tooltip cue if created by `current_user.id`), `Set Primary`, `Deprecate`, `Deactivate`.
4. **Events, Batches & Checkpoints (`/event-monitoring`):**
   - Live stream of PostgreSQL `ingestion_events`, `ingestion_batches`, and `source_sync_checkpoints` with event payload drawer (`GET /integrations/events/{id}`), single-event `Retry`, and `Process Worker Queue`.
5. **External Simulators Lab Panel:**
   - Dedicated section launching the 4 simulators (`/erp-simulator`, `/qms-simulator`, `/email-simulator`, `/document-simulator`) with an honest banner explaining they are **browser-local development apps** (`localStorage`) until the **Task 2D.4.6 Simulator-to-FastAPI Bridge** wires their events directly to `POST /api/v1/integrations/events`.

---

## 6. Navigation Recommendations

Consolidate the current `19`-item sidebar into **`12` clean, non-duplicate primary navigation items across `5` logical groups**, promoting **Suppliers**, **Contracts**, and **Integrations** to first-class pillars while preserving every existing operational route (`zero broken links`).

| Group | Nav Label | Target Route | Notes |
|---|---|---|---|
| **Overview & AI** | `Executive Dashboard` | `/` | Live portfolio KPIs, integration health strip, high-risk suppliers & cases |
| | `Conversational AI` | `/ai-assistant` | Honest planned/disconnected placeholder (future agent runtime) |
| **Supplier & Contract Intelligence** | `Supplier Intelligence` | `/suppliers` | Directory + Discovered + Verified + Identity Queue + Sync Exceptions tabs |
| | `Contract Intelligence` | `/contracts` | Registry + Discovered (Planned) + Contract Mappings + Mapping Exceptions tabs |
| | `Document Repository` | `/documents` | Controlled documents catalog (`GET/POST /documents`) + planned OCR queue indicator |
| **Assurance Engines** | `Goods Assurance` | `/goods-assurance` | Live FastAPI `/api/v1/assurance/*` (20 deterministic goods rules) |
| | `Services Assurance` | `/services-assurance` | Live FastAPI `/api/v1/assurance/services/*` (61 deterministic services rules) |
| | `Evidence Correlation` | `/evidence-correlation` | Live 6-point correlation links (Verify/Dispute) + evaluations |
| **Cases & Recovery** | `Findings & Recovery` | `/obligations-recovery` | Consolidates Obligations, Triage & Recovery tabs (remove 2 duplicate sidebar entries) |
| | `Assurance Cases` | `/assurance-cases` | 10-state FSM cases, evidence verification, settlement & verified closure |
| | `Workflows & Approvals` | `/workflows` | Backend SoD approvals + inbox |
| **Integrations & Governance** | `Integrations` | `/integrations` | New first-class Integration Hub (Sources, Mappings, Quarantine, Event Monitoring) — `/event-monitoring` & `/settings?tab=integrations|mapping` redirect/alias cleanly! |
| | `Audit Trail & Settings` | `/audit-trail`, `/settings` | Immutable audit log; Platform Auth, Org/RBAC, Deterministic Rules & Simulators launcher |

*Note on Simulator Accessibility:* Move **External Simulators** launcher out of `hidden 2xl:block` in `AppShell.tsx` into a visible utility pill (or **Integrations → Simulator Lab**) accessible at all desktop/tablet widths, and fix `LiveLoginGate` notice / simulator labels so users always know whether they are viewing simulated browser state or PostgreSQL state.

---

## 7. Route and Component Impact Analysis

### Proposed Navigation Architecture

```mermaid
flowchart TD
    NAV["SCC Consolidated Navigation (5 Groups / 12 Primary Links)"]
    G1["Overview and AI"]
    G2["Supplier and Contract Intelligence"]
    G3["Assurance Engines"]
    G4["Cases and Recovery"]
    G5["Integrations and Governance"]
    SIM["Standalone External Simulators"]

    NAV --> G1
    NAV --> G2
    NAV --> G3
    NAV --> G4
    NAV --> G5
    NAV -.->|"Utility Menu"| SIM

    G1 --> D["Executive Dashboard (/)"]
    G1 --> AI["Conversational AI (/ai-assistant)"]

    G2 --> SUPN["Supplier Intelligence (/suppliers)"]
    G2 --> CTRN["Contract Intelligence (/contracts)"]
    G2 --> DOCN["Document Repository (/documents)"]

    G3 --> GDN["Goods Assurance (/goods-assurance)"]
    G3 --> SVCN["Services Assurance (/services-assurance)"]
    G3 --> EVDN["Evidence Correlation (/evidence-correlation)"]

    G4 --> REC["Findings and Recovery (/obligations-recovery)"]
    G4 --> CAS["Assurance Cases (/assurance-cases)"]
    G4 --> WKF["Workflows and Approvals (/workflows)"]

    G5 --> INT["Integrations Hub (/integrations)"]
    G5 --> GOV["Audit Trail and Settings (/audit-trail, /settings)"]

    INT -.->|"Backwards-Compatible Aliases"| EM["Event Monitoring (/event-monitoring)"]
    SIM --> ERPS["ApexERP (/erp-simulator)"]
    SIM --> QMSS["ApexQMS (/qms-simulator)"]
    SIM --> EMLS["ApexMail (/email-simulator)"]
    SIM --> DMSS["ApexDMS (/document-simulator)"]
```

### Integration-First End-to-End User Journey

```mermaid
flowchart LR
    subgraph EXT["External Systems (or Dev Simulators)"]
        ERP["ERP / AP (Suppliers, PO, GRN, Invoice)"]
        CLM["CLM / DMS (Contracts, Amendments, Docs)"]
        QMS["QMS / Email (Inspections, NCRs, Emails)"]
    end

    subgraph GW["Integrations Workspace (/integrations & /event-monitoring)"]
        INTAKE["POST /integrations/events & Sync Fixtures"]
        QUEUE["Event Stream & Worker Queue"]
        QUAR["Quarantine & Identity Review Queue"]
        MAP["Unified Mappings (SoD Verified)"]
    end

    subgraph INTEL["Core Intelligence Workspaces"]
        SUP["Supplier Intelligence (/suppliers)"]
        CTR["Contract Intelligence (/contracts)"]
    end

    subgraph ASSURE["Assurance, Cases & Recovery"]
        ENG["Goods (/goods-assurance) & Services (/services-assurance)"]
        CORR["Evidence Correlation (/evidence-correlation)"]
        CASE["Assurance Cases & Workflows (/assurance-cases, /workflows)"]
    end

    ERP --> INTAKE
    CLM -->|"Task 2D.4.5c Planned"| INTAKE
    QMS --> INTAKE
    INTAKE --> QUEUE
    QUEUE -->|"Resolved + Verified"| SUP
    QUEUE -->|"Mapped"| CTR
    QUEUE -->|"Ambiguous / Unmapped"| QUAR
    QUAR -->|"D-1 Human Decision / D-2 Mapping"| MAP
    MAP -->|"Bounded Replay"| QUEUE
    SUP --> ENG
    CTR --> ENG
    ENG --> CORR --> CASE
```

### Target Navigation Map (`router.tsx` Impact)

| Existing Route | Target Disposition | Component / Impact |
|---|---|---|
| `/suppliers` & `/suppliers/:supplierId` | **Keep & Transform** | Refactor into **Supplier Intelligence** tabs + D-1/D-3/D-6 provenance & governance edit drawer. |
| `/contracts` & `/contracts/:contractId` | **Keep & Transform** | Refactor into **Contract Intelligence** tabs + fix DTO crash (`modifiedClauses`), add `ExternalMasterMapping` & honest planned versioning/extraction notices. |
| `/integrations` *(new primary path)* | **Add Route (reusing existing tabs)** | Dedicated workspace hosting `Sources`, `Unified Mappings`, `Quarantine & Replay`, `Event Monitoring`, and `Simulator Bridge Lab`; keep `/event-monitoring` and `/settings?tab=integrations|mapping` working seamlessly (alias/deep-link) so zero bookmarks break. |
| `/goods-assurance`, `/services-assurance`, `/evidence-correlation` | **Preserve** | Zero breaking changes; route global `On-Demand Check` to these live evaluation dialogs instead of dead `/assurance/investigations/run`. |
| `/assurance-cases*`, `/workflows`, `/obligations-recovery`, `/documents`, `/audit-trail`, `/settings`, `/ai-assistant` | **Preserve & Clean Honest Labels** | Remove dead-endpoint illusions on `/documents`, `/settings?tab=rules`, `/workflows`, `/obligations-recovery`. |
| `/erp-simulator`, `/email-simulator`, `/qms-simulator`, `/document-simulator` | **Preserve & Relabel Honestly** | Keep standalone simulator UIs intact; replace *"emitted to SCC Event Monitoring"* copy with *"Stored in browser simulator (connects via future Simulator Bridge)"* until Task 2D.4.6. |

---

## 8. Existing Backend API Compatibility

| Workspace Capability | Frontend Call / Need | Actual FastAPI Backend Endpoint | Compatibility Status |
|---|---|---|---|
| **Supplier List & Detail** | `GET /api/v1/suppliers`, `GET /suppliers/{id}` | Implemented (`suppliers.py:170,404`) — already returns `recordOrigin`, `syncStatus`, `identityVerificationStatus`, `candidateReviewStatus`, `externalRecordId` | **Compatible (UI ignores fields)** — extend `src/types/supplier.ts` only. |
| **Supplier Governance Update** | Edit SCC-owned fields with D-6 ERP lock | `PATCH /api/v1/suppliers/{supplier_id}` (`suppliers.py:292`, returns `409 SOURCE_OWNED_FIELD_LOCKED`) | **Ready on Backend (Unwired in UI)**. |
| **Supplier & Master Mappings (SoD)** | Create, list unified, Verify/Deprecate/Set Primary | `GET/POST/PATCH /integrations/mappings`, `GET/POST/PATCH /integrations/master-mappings`, `GET /integrations/mappings/unified` (`suppliers.py`, `integrations.py`) | **Ready on Backend (Partially Wired)** — UI misses `PATCH` verify/lifecycle & `/mappings/unified`. |
| **Quarantine & Replay** | Resolve supplier, contract, or identity collision + replay | `GET /integrations/quarantine`, `POST /integrations/quarantine/{id}/resolve` (`MAP_PENDING_REPLAY`, `CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`, `SUPPRESS`), `POST /integrations/quarantine/replay` | **Ready on Backend (Partially Wired)** — UI omits new Task 2D.4.4 actions & `resolvedContractId`. |
| **Sources, Batches, Events, Checkpoints** | Health, Sources CRUD, Sync Fixtures, Batches, Events, Retry, Worker | `GET/POST/PATCH /integrations/sources`, `/health`, `/sources/{id}/checkpoints`, `/sources/{id}/sync-fixtures`, `/batches`, `/events*`, `/worker/process` | **Ready on Backend (Live)** — UI should fix `isSimulated` override & expose checkpoints/payload inspection. |
| **Contract Registry & Obligations** | `GET/POST /contracts`, `GET /contracts/{id}`, `POST .../obligations/{oid}/verify` | Live in `contracts.py:44-487` | **Live with DTO Mismatches** — fix `modifiedClauses`/`version`/`summary`/`float`/negative-delta bugs. |
| **Contract Ingestion & Versioning** | `CONTRACT`/`CONTRACT_AMENDMENT` events, `PATCH /contracts/{id}`, `GET /contracts/{id}/versions` | **Not Implemented Yet** (`SUPPORTED_ENTITY_TYPES` lacks `CONTRACT`/`CONTRACT_AMENDMENT`; `0007` not created) | **Planned (Task 2D.4.5b / 2D.4.5c)** — UI must render clear placeholder. |
| **Clause Extraction / Ingestion Queue / Excel Import** | `/contracts/{id}/extract-clauses`, `/documents/ingestion-queue*`, `/documents/excel-import`, `/integrations/emails/{id}/ingest` | **Do Not Exist (404)** | **Missing on Backend** — UI must stop presenting as working live endpoints. |
| **Live URL Mismatch** | `SettingsPage.tsx:89` (`8000`) vs `apiClient.ts:6` (`8001`) | Dev server runs on `127.0.0.1:8001` (`uvicorn`) | Align default placeholder/fallback to `DEFAULT_LIVE_API_BASE_URL`. |

---

## 9. Mock vs Operational Capability Distinctions

| Feature / Surface | Classification Today | Evidence | Required UI Honesty Standard |
|---|---|---|---|
| Supplier directory, contracts list, case workflow, audit trail, goods/services evaluations, evidence correlation, FastAPI `ingestion_events` & `quarantined_records` | `OPERATIONAL (BACKEND LIVE)` | `apiClient.ts` (`useMockData: false`), live PostgreSQL 16 + RLS routers | Display normal live timestamps, counts, and server error states. |
| `SourceSystem` fixture sync (`sync-fixtures`) & server `MockFixtureSourceAdapter` | `SIMULATED (DEV TOOL)` (backed by live PostgreSQL!) | `mock_fixture_adapter.py`, `registry.py` (`is_simulated=True`) | Badge as **`Simulated Source (PostgreSQL Fixture)`**, never as real SAP/Oracle production feed. |
| 4 Standalone Simulators (`/erp-simulator`, `/qms-simulator`, `/email-simulator`, `/document-simulator`) & `n8nEventBus` | `SIMULATED (DEV TOOL)` (browser-only `localStorage`) | `src/simulators/*Store.ts`, `n8nOrchestrationAdapter.ts` | Badge as **`Browser Simulator (Local Demo State)`**; remove false claim that events appear in SCC PostgreSQL Event Monitoring until Task 2D.4.6. |
| `FieldMappingRule[]` & `MappingVersionEntry[]` tables in `DataMappingQualityTab` | `MOCK / PLACEHOLDER` (hardcoded `[]` in `enterpriseService.ts:168-169`) | Never populated in live mode | Replace empty dead tables with honest **Canonical Schema Reference** or **Backend-Tracked Master Mappings** (`/integrations/mappings/unified`). |
| Email Attachment Feed (`EnterpriseIntegrationCatalogue.tsx:419`) & `routeEmailAttachmentToIngestion` | `MOCK / PLACEHOLDER` (hardcoded `[]` + `404` POST) | `enterpriseService.ts:90,122` | Show as **Planned Email Intake Pipeline** until `EMAIL_MESSAGE` / `EMAIL` simulator bridge is connected. |
| Automated Contract Discovery, Contract Version Snapshots, Clause OCR Extraction, Conversational AI (`/ai-assistant`) | `PLANNED (FUTURE)` | `ConversationalAiPage.tsx`, missing `contracts.py` endpoints | Display explicit `Planned` / `Not Connected` cards without fake metrics or clickable `404` traps. |

---

## 10. Recommended Implementation Sequence

Coordinate frontend UI transformation cleanly with backend milestones so **no UI screen promises unbuilt backend behavior**:

1. **Phase A — Integration-First Supplier & Integrations UI Modernization (Ready Now — Backend Task 2D.4.2 & 2D.4.4 Complete):**
   - Expose all `suppliers.py` provenance/sync/verification fields on `/suppliers` & `/suppliers/:supplierId`.
   - Build the **Supplier Intelligence** tabs (`Registry`, `Discovered`, `Verified`, `Identity Review Queue`, `Sync & Provenance`), wire `PATCH /suppliers/{id}` (D-6 field locking), `GET /integrations/mappings/unified`, `PATCH /integrations/mappings/{id}` (SoD verify), and full Task 2D.4.4 quarantine resolution (`CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`, `MAP_PENDING_REPLAY`).
   - Promote **Integrations** (`/integrations`) as a first-class workspace, fix `enterpriseService.listEnterpriseConnectors` (`isSimulated`), add event payload drawer + checkpoints + fixture scenario picker, fix `SettingsPage.tsx` `8000` vs `8001` fallback, remove/label dead `404` actions honestly (`Rules Edit`, `Document Queue`, `Email Ingest`, `On-Demand Check`), and collapse duplicate sidebar entries.
2. **Phase B — Backend Contract Versioning & Ingestion (`Task 2D.4.5b` & `2D.4.5c`):**
   - Implement Migration `0007_contract_versioning.py` + `CONTRACT`/`CONTRACT_AMENDMENT` ingestion + `AssuranceRun.contract_version_id` + `contracts.py` DTO fixes (`versionNumber`, `modifiedClauses`, decimal strings). *(Audited separately in [task_2d_4_5a_contract_versioning_design_audit.md](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_2d_4_5a_contract_versioning_design_audit.md).)*
3. **Phase C — Simulator-to-FastAPI Bridge (`Task 2D.4.6`):**
   - Connect `ErpSimulator`, `QmsSimulator`, `EmailSimulator`, `DocumentSimulator` action buttons to optionally push real `IngestionEventEnvelopeIn` payloads to `POST /api/v1/integrations/events` (making simulator events genuinely appear in PostgreSQL `EventMonitoringPage`, `SuppliersPage`, and `ContractsPage`).
4. **Phase D — Contract Intelligence Full Versioning & Diff UI (`Task 2D.4.7`):**
   - Activate **Discovered Contracts**, **Version Snapshot Diff Drawer**, **Scheduled Future Amendments**, **Contract Mapping Exception Replay**, and **Multi-Currency Display** once Migration `0007` APIs are live.

---

## 11. Exact Files to Create or Modify in Subsequent Implementation

### Phase A (Integration-First Supplier Intelligence, Integrations Hub & Honest UI Alignment — No New Backend Needed)
- **Modify Navigation & Shell:**
  - `src/components/layout/navigation.ts` — Consolidate 19 → 12 links across 5 groups; rename `Supplier Intelligence`, `Contract Intelligence`, `Integrations`.
  - `src/components/layout/AppShell.tsx` — Make `External Simulators` launcher visible cleanly; expand quick search prefixes; remove broken `OnDemandInvestigationDialog` reliance in favor of live Goods/Services evaluation dialogs.
  - `src/app/router.tsx` — Add `/integrations` route (keeping `/event-monitoring` and `/settings` backwards-compatible).
- **Modify Types & Services:**
  - `src/types/supplier.ts` — Add backend-returned `recordOrigin`, `sourceSystemId`, `externalRecordId`, `externalVersion`, `sourceUpdatedAt`, `lastSyncedAt`, `syncStatus`, `identityVerificationStatus`, `candidateReviewStatus`, `normalizedName`, `legalEntityId`.
  - `src/types/integrations.ts` & `src/services/integrationsApi.ts` — Add `PATCH /integrations/mappings/{id}`, `GET /integrations/mappings/unified`, `SupplierPatchPayload`, and Task 2D.4.4 `CREATE_NEW_AND_REPLAY` / `VERIFY_MAPPING_AND_REPLAY` / `resolvedContractId` request/response contracts.
  - `src/services/supplierService.ts` — Add `updateGovernance(supplierId, payload)`.
  - `src/services/enterpriseService.ts` — Fix `isSimulated` mapping (`s.isSimulated`, never force `true`), remove fake hardcoded empty `fieldMappings`/`versions`/`emails`, route unified mappings & quarantine cleanly.
  - `src/services/apiClient.ts` & `src/features/settings/SettingsPage.tsx` — Harmonize `8001` default URL.
- **Create / Modify Supplier Intelligence Components:**
  - `src/features/suppliers/SuppliersPage.tsx` — Tabbed **Supplier Intelligence** (`Registry`, `Discovered`, `Verified`, `Identity Review Queue`, `Integration Exceptions`), demote `+ Manual Fallback Supplier`.
  - *(Create)* `src/features/suppliers/components/SupplierIdentityQueueTab.tsx` — D-1 side-by-side candidate review & Task 2D.4.4 quarantine resolution (`MAP_PENDING_REPLAY`, `CREATE_NEW_AND_REPLAY`, `VERIFY_MAPPING_AND_REPLAY`) + unverified mapping SoD verification.
  - *(Create)* `src/features/suppliers/components/EditSupplierGovernanceDialog.tsx` — D-6 governance editor calling `PATCH /api/v1/suppliers/{id}` with ERP-locked field badges.
  - `src/features/suppliers/SupplierDetailPage.tsx` — Provenance card, unified external mappings with SoD controls, live evaluation/case links, remove dead empty `goodsReceipts`/`workOrders`/`exceptions` projections.
- **Create / Modify Contract Intelligence Components (Phase A Safety + Placeholder Pass):**
  - `src/features/contracts/ContractsPage.tsx` — Add Contract Intelligence tabs (`Registry`, `Discovered Contracts [Planned]`, `Contract Mappings`, `Mapping Exceptions`), demote `+ Manual Contract` fallback.
  - `src/features/contracts/ContractDetailPage.tsx` — Fix `modifiedClauses` null crash + negative delta display; replace `404` `Run FastAPI Extraction` with honest planned extraction card.
- **Create / Modify Integrations Workspace & Simulator Copy:**
  - *(Create)* `src/features/integrations/IntegrationsPage.tsx` — Unified Integration Hub with explicit badge taxonomy (`DEV_FIXTURE_BACKEND` vs `BROWSER_SIMULATOR` vs `PLANNED_FUTURE`).
  - `src/features/settings/components/DataSourcesIntegrationsTab.tsx`, `src/features/settings/components/EnterpriseIntegrationCatalogue.tsx`, `src/features/settings/components/DataMappingQualityTab.tsx`, `src/features/event-monitoring/EventMonitoringPage.tsx` — Expose batch counts, `source_sync_checkpoints`, event payload drawer, SoD verify controls, and remove `404` `email ingest` / misleading "planned backend" copy.
  - `src/features/documents/DocumentsPage.tsx`, `src/features/settings/components/ComplianceRulesTab.tsx`, `src/features/erp-simulator/ErpSimulatorPage.tsx`, `src/features/qms-simulator/QmsSimulatorPage.tsx`, `src/features/email-simulator/EmailSimulatorPage.tsx`, `src/features/document-simulator/DocumentSimulatorPage.tsx` — Honest live/simulated/planned status indicators.

*(Phase D will subsequently update `src/types/contract.ts`, `src/services/contractService.ts`, `src/features/contracts/*` once Migration `0007` APIs ship in Tasks 2D.4.5b–2D.4.5c.)*

---

## 12. Risks and Unresolved Decisions

### Key Risks
1. **Misrepresentation Risk (`Simulator` vs `Live`):** Leaving current toast notifications in ApexERP/ApexQMS/ApexMail/ApexDMS (*"emitted to SCC Event Monitoring"*) while `EventMonitoringPage` reads PostgreSQL `ingestion_events` confuses reviewers into thinking the UI is broken when simulator events do not appear in SCC.
2. **Existing UI Crash & Misleading Financials:** `ContractDetailPage.tsx:332` (`modifiedClauses.map`) can throw a runtime exception against live backend responses, and `DashboardPage` / `SuppliersPage` / `ContractsPage` still consume `float` amounts from legacy `suppliers.py` and `contracts.py` serializers rather than decimal strings.
3. **Quarantine Dead-End in Current UI:** Today `DataMappingQualityTab.tsx:236` only lets users resolve `Unmatched Supplier` rows; `CONFLICTING_TAX_ID_OR_DUNS`, `AMBIGUOUS_SUPPLIER_MATCH`, `UNVERIFIED_SUPPLIER_MAPPING`, and contract-level `MISSING_PARENT` records have no UI buttons despite backend APIs existing in Task 2D.4.4.
4. **Dead `404` Buttons Eroding Trust:** Clicking `Run FastAPI Extraction`, `Extract Attachment`, `Ingestion & Processing Queue` actions, `Edit Rule`, or header `On-Demand Check` triggers `404` responses on active screens.

### Unresolved Decisions Requiring Product / Architecture Sign-Off
1. **D-UI-1 — Primary Integration Route (`/integrations` vs `/settings?tab=integrations`):** Confirm promoting a top-level **`/integrations`** route (`IntegrationsPage`) while keeping `/settings?tab=integrations`, `/settings?tab=mapping`, and `/event-monitoring` working via redirects/shared components *(recommended: yes — decouples enterprise ingestion ops from admin platform settings)*.
2. **D-UI-2 — Phase A Before vs After Contract Versioning (`0007`):** Confirm shipping **Phase A** (Supplier Intelligence + Integrations Hub + Contract Intelligence shell with explicit planned versioning badges + immediate `ContractDetailPage` crash fix) before Migration `0007`, followed by **Phase D** after `2D.4.5b/c`, rather than blocking Supplier Intelligence UI behind Migration `0007` *(recommended: ship Phase A immediately after approval — backend `2D.4.4` APIs are already tested and waiting)*.
3. **D-UI-3 — Manual Supplier / Contract Creation Fallback Access:** Confirm which roles should retain access to the demoted `Manual Fallback` supplier/contract creation forms (`ORG_ADMIN`, `PLATFORM_ADMIN`, `VP_PROCUREMENT`, `PROCUREMENT_LEAD` vs restricting strictly to `ORG_ADMIN` / `PLATFORM_ADMIN` once ERP/CLM connectors are live).
4. **D-UI-4 — Simulator Route Auth Coupling:** Confirm whether the 4 standalone simulator routes (`/erp-simulator`, `/qms-simulator`, `/email-simulator`, `/document-simulator`) should remain behind SCC `LiveLoginGate` (needed in Phase C so simulators can push authenticated events into the active tenant!) or allow an unauthenticated preview banner *(recommended: keep inside `LiveLoginGate` so Phase C's `POST /api/v1/integrations/events` bridge immediately uses the active tenant JWT session)*.
5. **D-UI-5 — Legacy Incomplete Tabs Cleanup Strategy:** On tabs where backend returns `404` or empty stubs (`DocumentIngestionTab`, `WorkflowsPage` task/delegation tabs, `ObligationsRecoveryPage` triage/claims, `ContractDetailPage` extraction), confirm replacing broken mutation buttons with clean **`Planned / Roadmap`** notices while leaving read-only PostgreSQL data visible.
