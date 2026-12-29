# SCC — Task 0: Repository Audit and Target Architecture Blueprint

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** Read-Only Repository Audit & Target Architecture Blueprint for Four Independent Dynamic Enterprise Source Systems (**ApexERP**, **ApexDMS**, **ApexQMS**, **ApexMail**) Integrated with SCC
- **Date:** 2026-12-18
- **Status:** Architecture Audit & Blueprint Only (No Code, Schema, Migration, or Infrastructure Changes Executed)

---

## 1. Current Repository Architecture

### 1.1 Monorepo Top-Level Layout
The workspace (`c:\Users\Uday\Desktop\POC_December`) is a single Git repository combining a React/TypeScript frontend at the root with a FastAPI/PostgreSQL backend under `backend/`:

| Path | Technology / Purpose | Operational Status |
|---|---|---|
| `src/` | React 19 + TypeScript 5.8 + Vite 6 + Tailwind CSS 4 + Radix UI + TanStack Table + Recharts + Zod | Operational (18 SCC routes + 4 standalone simulator routes) |
| `backend/` | Python 3.12 + FastAPI 0.115+ + SQLAlchemy 2 + Alembic + psycopg 3 + PostgreSQL 16 | Operational (12 API routers, 50 canonical tables across migrations `0001`–`0008`, 86 passing pytest tests) |
| `docs/architecture/` | 28 prior audit, design, and implementation reports | Up to date through Task 2D.4.5C Step 2 |
| `docker-compose.yml` | 2-service Compose (`postgres:16-alpine` + `scc_backend`) | Partial — single DB, no frontend container, no source-system services, `scc_app` runs `alembic upgrade head` (incompatible with `0008` privilege boundary) |
| `vitest.config.ts` / `backend/pytest.ini` | Frontend unit tests (Vitest) & Backend PostgreSQL integration tests (pytest) | Operational |

### 1.2 Frontend Architecture (`src/`)
- **Routing (`src/app/router.tsx`):**
  - **4 standalone external simulator routes (outside `AppShell`):** `/erp-simulator`, `/email-simulator`, `/qms-simulator`, `/document-simulator`.
  - **18 core SCC routes (inside `AppShell`):** `/`, `/ai-assistant`, `/suppliers`, `/suppliers/:supplierId`, `/contracts`, `/contracts/:contractId`, `/goods-assurance`, `/services-assurance`, `/obligations-recovery`, `/assurance-cases`, `/assurance-cases/:caseId`, `/documents`, `/evidence-correlation`, `/integrations`, `/event-monitoring`, `/workflows`, `/audit-trail`, `/settings`.
- **API Connectivity (`src/services/apiClient.ts`):**
  - Hardcoded `DEFAULT_LIVE_API_BASE_URL = 'http://127.0.0.1:8001/api/v1'` (persisted in `localStorage['scc_backend_connection_v2']`, `useMockData: false`).
  - Does not currently read `import.meta.env.VITE_API_BASE_URL`.
  - JWT auth session stored in `localStorage['scc_fastapi_auth_session_v1']` (`LiveLoginGate.tsx`).
- **Backend-Authoritative vs. Mock/LocalStorage Frontend Modules:**
  - **Live FastAPI-backed:** `GoodsAssurancePage` (`goodsAssuranceApi.ts`), `ServicesAssurancePage` (`servicesAssuranceApi.ts`), `SuppliersPage` (Supplier Intelligence + Identity Review Queue), `IntegrationsPage` (`integrationsApi.ts`), `AssuranceCasesPage`, `WorkflowsPage`, `AuditTrailPage`, `ContractsPage` (read/detail/obligations).
  - **Browser `localStorage` / Mock-backed:** All 4 simulator pages, `EventMonitoringPage`, `EvidenceCorrelationPage`, `ConversationalAiPage` (`sccSourceAdapter.ts` + `aiMockEngine.ts` + `evidenceCorrelationEngine.ts`), and parts of `DashboardPage`.

---

## 2. Existing Simulator Implementation and Limitations

All four simulators exist today **strictly as browser-side UI components backed by `localStorage`** and static seed arrays from `src/mocks/manufacturingData.ts`.

| Simulator | Route & UI Component | Current Store & Storage Key | Current Capabilities | Verified Limitations |
|---|---|---|---|---|
| **ApexERP** | `/erp-simulator` (`ErpSimulatorPage.tsx`) | `src/simulators/erp/erpStore.ts` (`sim_erp_state_v1`) | POs, GRNs (multi-GRN), ERP-side inspection mirror, invoices, payments, ledger log | No backend/DB; no supplier master CRUD (reads static `INITIAL_SUPPLIERS`); no credit/debit note entities; no real REST API or webhook delivery to FastAPI; browser-only state lost across devices/browsers |
| **ApexDMS** | `/document-simulator` (`DocumentSimulatorPage.tsx`) | `src/simulators/documents/documentStore.ts` (`sim_dms_state_v1`) | Document libraries (`contracts`, `invoices`, `quality-certs`, `shipping-grns`, `amendments`), metadata records, simulated SHA-256 preview | Metadata-only (no actual binary file upload/storage/download); no real SHA-256 computation over file bytes; no structured contract/amendment/version lifecycle model; no webhook delivery to FastAPI |
| **ApexQMS** | `/qms-simulator` (`QmsSimulatorPage.tsx`) | `src/simulators/qms/qmsStore.ts` (`sim_qms_state_v1`) | Inspection lots (inspected/accepted/rejected qty), NCRs, lab certificates | No backend/DB; no persisted CAPA action entity or workflow; no real REST API or webhook delivery to FastAPI |
| **ApexMail** | `/email-simulator` (`EmailSimulatorPage.tsx`) | `src/simulators/email/emailStore.ts` (`sim_email_state_v1`) | Inbox/sent threads, replies, simulated attachment metadata | No backend/DB; attachments are metadata stubs (not stored files); no real REST API or webhook delivery to FastAPI |

### Simulated Integration Bus (`src/integrations/`)
- `n8nOrchestrationAdapter.ts` (`localStorage['sim_n8n_event_bus_v1']`) records synthetic event objects targeting **non-existent planned endpoints** (`POST /api/v1/ingestion/erp-events`, etc.).
- `sccSourceAdapter.ts` reads directly from the four browser `localStorage` stores in-process — there is **zero network transport, zero authentication, zero persistence, and zero connection to FastAPI `/api/v1/integrations/events`**.

---

## 3. Existing SCC Backend Capabilities

### 3.1 Registered FastAPI Routers (`backend/app/main.py` under `/api/v1`)
12 routers are live and operational:
1. `health.py` — Health probes.
2. `auth.py` — Bcrypt password hashing, HS256 JWT issuance with `jti`, token revocation (`revoked_tokens`), login rate limiting (`login_attempts`: 5 failures / 15-min window).
3. `suppliers.py` — Supplier registry, governance edits, `external_entity_mappings` CRUD.
4. `contracts.py` — Contract listing/detail, obligation verification.
5. `contract_versioning.py` — 14 endpoints for immutable contract versions, half-open `[effective_from, effective_to)` resolution, 10-state amendment FSM, SoD-gated execution, correction versions, and PostgreSQL `0008` lifecycle wrappers.
6. `documents.py` — Metadata-only document registration (`GET/POST /documents`). **No binary file upload/download yet.**
7. `cases.py` — 10-state Assurance Case FSM (`cases/fsm.py`), evidence verification, settlement/recovery, CAPA tracking.
8. `workflows.py` — Approval inbox and dual-approval workflows (`DUAL_APPROVAL_THRESHOLD_USD = 50000.0000`).
9. `governance.py` — Organization settings, rules, audit trail queries.
10. `integrations.py` — 25+ endpoints: source system registry (`/sources`), health (`/health`), durable event intake (`/events`), fixture sync (`/sources/{id}/sync-fixtures`), PostgreSQL queue worker (`/worker/process`), batches, checkpoints, master mappings, unified mappings (`/mappings/unified`), quarantine & replay (`/quarantine`, `/quarantine/replay`), and 6-point validated correlation links (`/correlation-links`).
11. `assurance.py` — Deterministic Goods Financial Assurance Engine (20 rules, Decimal precision, PO/invoice evaluations, exposure/trace/unresolved endpoints).
12. `services_assurance.py` — Deterministic Services Assurance Engine (work order, entry sheet, invoice evaluations, SLA measurements, findings/exposure/evidence endpoints).

### 3.2 Integration Runtime & Normalizer (`backend/app/modules/integrations/`)
- **Protocol (`adapter.py`):** Uniform `SourceAdapter` protocol enforcing that adapters emit `IngestionEventEnvelopeIn` and never write directly to canonical tables.
- **Intake (`intake.py`):** Validates `envelope_schema_version` (`"1.0"`), payload cap (`2 MB`), canonical SHA-256 digest, tenant-scoped `SourceSystem`, exact-duplicate idempotency (`200 OK`), and conflicting-payload quarantine (`409 SOURCE_EVENT_CONFLICT`).
- **Durable Queue (`worker.py`):** PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` claiming, lease expiry via `next_retry_at`, bounded exponential backoff (`MAX_RETRIES = 5`), dead-lettering (`MAX_RETRIES_EXCEEDED`), and atomic checkpoint advancement (`source_sync_checkpoints`). Zero Redis/Celery dependencies.
- **Normalizer (`normalizer.py`, `services_normalizer.py`, `supplier_ingestion.py`):**
  - **Currently supported (19 entity types):** `SUPPLIER`, `SUPPLIER_REF`, `MASTER_MAPPING`, `PURCHASE_ORDER`, `GOODS_RECEIPT`, `QUALITY_INSPECTION`, `NCR`, `SUPPLIER_INVOICE` (unified invoice/credit/debit note accounting), `PAYMENT_REFERENCE`, `EMAIL_MESSAGE`, `DOCUMENT`, and 8 `SERVICE_*` types.
  - **Not yet implemented in normalizer:** `CONTRACT`, `CONTRACT_AMENDMENT`, and `CAPA` (QMS corrective-action source record).
- **Correlation (`correlation.py`):** 6-point validated `CORRELATION_ENTITY_REGISTRY` (23 entity types), tenant-RLS existence proof, anchor coherence, `AI_PROPOSED` human-verification gate, and orphan integrity check.

### 3.3 Security, Tenant Isolation & Audit
- **Transaction-local PostgreSQL RLS (`backend/app/core/database.py`):** `set_config('app.current_org_id', :org_id, true)` re-applied via SQLAlchemy `after_begin` hook, pool-return `RESET` defense-in-depth, and `rls_org_session()` context manager for workers.
- **RBAC & SoD (`backend/app/core/security.py`):** Role-permission matrix across `PLATFORM_ADMIN`, `ORG_ADMIN`, `VP_PROCUREMENT`, `PROCUREMENT_LEAD`, `FINANCE_CONTROLLER`, `COMPLIANCE_AUDITOR`, `QUALITY_MANAGER`, `PLANT_OPERATIONS`, etc., plus Segregation of Duties on cases, recoveries, and contract amendments.
- **Append-Only Audit & Immutability Triggers:** `trg_audit_logs_immutable`, `trg_ingestion_events_immutable`, and `0008` `SECURITY DEFINER` lifecycle procedures owned by `scc_lifecycle_owner` (`scc_app` has `SELECT, INSERT` only on `contract_versions`).

---

## 4. Current Database and Deployment Architecture

### 4.1 Alembic Migration Lineage (`backend/alembic/versions/`)
| Revision | Purpose | Tables Added / Affected |
|---|---|---|
| `0001_milestone_1_foundation` | Core org/tenant, RBAC, suppliers, contracts, obligations, documents, cases, workflows, audit, idempotency | 22 tables |
| `0002_canonical_enterprise_transactions` | Canonical ERP/QMS/Email/Integration tables, composite FKs, RLS, `trg_ingestion_events_immutable` | +18 tables (40 total) |
| `0003_integration_runtime` | Integration runtime indexes/constraints | Indexes & constraints |
| `0004_financial_assurance` | Financial assurance evaluation persistence | Evaluation extensions |
| `0005_services_assurance_canonical` | Services Assurance canonical tables | +9 tables (49 total) |
| `0006_supplier_identity_provenance` | Supplier provenance, freshness, identity review metadata | Extensions (49 tables) |
| `0007_contract_versioning` | `contract_amendments`, `contract_versions` snapshot immutability | +1 table (50 total) |
| `0008_contract_version_lifecycle_hardening` | `scc_lifecycle_owner` non-login role + 4 `SECURITY DEFINER` lifecycle functions + `REVOKE UPDATE/DELETE` from `scc_app` | Security hardening |

- **Current local DB states (verified prior to audit):**
  - Development DB (`supplier_contract_control`): at `0006_supplier_foundation` (49 tables). **Must not be altered during Task 0.**
  - Test DB (`supplier_contract_control_test`): at `0008_cv_lifecycle_hardening` (50 tables).

### 4.2 Current Docker Compose (`docker-compose.yml`)
- Runs 2 services only: `postgres` (`postgres:16-alpine`) and `backend` (`scc_backend` on port `8000`).
- **Critical defect found:** `command` executes `alembic upgrade head` using `DATABASE_URL` (`scc_app`). Because `0008` revokes privileges and creates `SECURITY DEFINER` functions owned by `scc_lifecycle_owner`, running migrations as `scc_app` will fail in a hardened least-privilege setup; migrations must run under a dedicated migrator/admin credential while the runtime app connects as `scc_app`.

---

## 5. Proposed Target Architecture

**Pattern:** *Separate logical systems, same monorepo, same Docker Compose deployment, independent PostgreSQL databases and credentials, authenticated REST + signed-webhook integration through SCC's existing Integration Gateway.*

```mermaid
flowchart LR
    subgraph Sources["Independent Enterprise Source Systems (Docker Compose)"]
        ERP["ApexERP\nUI :5174 | API :8101\nDB: apex_erp"]
        DMS["ApexDMS\nUI :5175 | API :8102\nDB: apex_dms + File Vol"]
        QMS["ApexQMS\nUI :5176 | API :8103\nDB: apex_qms"]
        MAIL["ApexMail\nUI :5177 | API :8104\nDB: apex_mail + Attach Vol"]
    end

    subgraph SCC["SCC — Supplier Contract Control"]
        GW["SCC Integration Gateway\nPOST /api/v1/integrations/webhooks/{source_code}\nHMAC-SHA256 + Timestamp + Replay Check"]
        INTAKE["Existing Intake & Durable Queue\ningestion_events -> worker.py (SKIP LOCKED)\n-> normalizer.py -> quarantine/replay"]
        DB[("SCC Canonical PostgreSQL\nsupplier_contract_control\n50 Tables + RLS + Audit")]
        ENG["Deterministic Assurance Engines\nGoods (20 rules) + Services + Versioning"]
        UI["SCC Enterprise UI\n:5173 -> API :8000"]
    end

    ERP -->|"Signed Webhook + REST Pull"| GW
    DMS -->|"Signed Webhook + Signed File Fetch"| GW
    QMS -->|"Signed Webhook + REST Pull"| GW
    MAIL -->|"Signed Webhook + REST Pull"| GW
    GW --> INTAKE --> DB --> ENG --> UI
```

### Key Architectural Principles
1. **Zero Cross-Database Access:** Each source system connects **only** to its own PostgreSQL database using its own restricted DB role (`apex_erp_app`, `apex_dms_app`, `apex_qms_app`, `apex_mail_app`). SCC connects **only** to `supplier_contract_control` as `scc_app`.
2. **Single Integration Pipeline:** All four source systems deliver events into SCC's **existing** `ingest_event_envelope()` → `ingestion_events` → `worker.py` → `normalizer.py` pipeline. No second ingestion pipeline is created.
3. **Standalone Deployability:** Each source service has its own FastAPI app, Alembic migrations, Pydantic models, and REST/webhook contract. Extracting any source system to a separate repository or cluster later requires changing only its `SCC_WEBHOOK_BASE_URL` and `DATABASE_URL` environment variables.
4. **Source UI Separation:** Each source system serves its own standalone React/Vite UI (or independent app entrypoint in the monorepo) calling **only** its own backend API — never SCC's API directly — while SCC's UI remains clean on `:5173`. (Existing `/erp-simulator` etc. routes can link out or proxy cleanly during transition without breaking existing workflows.)

---

## 6. Recommended Monorepo Directory Structure

Preserve existing `src/` and `backend/` untouched at their current roots; add a dedicated `sources/` workspace and shared `infra/` initialization scripts:

```text
POC_December/
├── src/                               # Existing SCC Enterprise Frontend (preserved)
├── backend/                           # Existing SCC FastAPI Backend (preserved; migrations 0001–0008 untouched)
├── sources/                           # NEW: Four independent enterprise source systems
│   ├── shared/                        # Lightweight reusable webhook signer, outbox helper, & envelope builder (no SCC DB imports!)
│   │   ├── webhook_client.py          # HMAC-SHA256 signing, X-SCC-Timestamp, idempotency, retry outbox
│   │   └── envelope.py                # Standard IngestionEventEnvelope v1.0 builder
│   ├── apex_erp/                      # Independent ERP Service (Port 8101, DB: apex_erp)
│   │   ├── app/ (main.py, models.py, schemas.py, routers/, outbox.py, seed.py)
│   │   ├── alembic/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   ├── apex_dms/                      # Independent DMS Service (Port 8102, DB: apex_dms, Volume: dms_files)
│   │   ├── app/ (main.py, models.py, schemas.py, routers/, storage.py, outbox.py, seed.py)
│   │   ├── alembic/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   ├── apex_qms/                      # Independent QMS Service (Port 8103, DB: apex_qms)
│   │   ├── app/ (main.py, models.py, schemas.py, routers/, outbox.py, seed.py)
│   │   ├── alembic/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   ├── apex_mail/                     # Independent Mail Service (Port 8104, DB: apex_mail, Volume: mail_attachments)
│   │   ├── app/ (main.py, models.py, schemas.py, routers/, storage.py, outbox.py, seed.py)
│   │   ├── alembic/
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   └── ui/                            # Option A (1-week PoC): Single Vite multi-app or 4 lightweight React portals calling :8101–:8104
│       ├── erp-portal/                # ApexERP standalone UI (:5174)
│       ├── dms-portal/                # ApexDMS standalone UI (:5175)
│       ├── qms-portal/                # ApexQMS standalone UI (:5176)
│       └── mail-portal/               # ApexMail standalone UI (:5177)
├── infra/
│   └── postgres/
│       └── init/
│           └── 01_create_databases_and_roles.sql  # Provisions 5 DBs + 5 app roles + migrator + scc_lifecycle_owner
├── docker-compose.yml                 # Extended in implementation phase (NOT modified in Task 0)
└── docs/architecture/
```

*One-week PoC pragmatic note:* For UI speed without sacrificing logical separation, `sources/ui/` can either run 4 lightweight Vite dev/build targets (`:5174–:5177`) or reuse the existing Tailwind/Radix component styling while refactoring the 4 simulator pages to talk exclusively to `http://localhost:8101–8104` instead of `localStorage`. Dedicated ports (`:5174–:5177`) are strongly preferred because they visually and architecturally prove zero shared browser storage with SCC (`:5173`).

---

## 7. Database Isolation Strategy

### 7.1 Evaluation: Separate PostgreSQL Databases vs. Separate Schemas

| Criterion | Separate PostgreSQL Databases (Recommended) | Separate Schemas in One DB |
|---|---|---|
| **Hard Access Boundary** | Strongest — PostgreSQL forbids cross-database queries natively (`CONNECT` revoked from other roles) | Weaker — requires strict `REVOKE USAGE` on every schema; accidental `search_path` leakage risk |
| **Credential Isolation** | 1 dedicated DB role per database (`apex_erp_app`, `apex_dms_app`, `apex_qms_app`, `apex_mail_app`, `scc_app`) | Shared database connection; higher blast radius |
| **Migration Ownership** | Each service owns its own `alembic_version` table and independent migration history | `alembic_version` collisions unless version_table_schema is customized everywhere |
| **Backup & Recovery** | Independent `pg_dump -d apex_erp` / point-in-time restore per system | Schema-level dumps complicate global roles/extensions |
| **Future Split-Out** | Drop-in: change `DATABASE_URL` host to a dedicated RDS/CloudSQL instance | Requires schema extraction and migration rework |
| **1-Week PoC Overhead** | Minimal — single `postgres:16-alpine` container running a 40-line init SQL script creates all 5 databases + roles automatically | Same container overhead |

**Decision:** Use **5 separate PostgreSQL databases inside one `postgres:16-alpine` Docker Compose instance**, each with its own non-superuser application role and migration role.

### 7.2 Database & Credential Matrix

| Logical System | Database Name | Runtime Role | Migration Role | Special Privileges |
|---|---|---|---|---|
| **SCC Platform** | `supplier_contract_control` | `scc_app` | `scc_migrator` | `scc_lifecycle_owner` (non-login, owns `0008` `SECURITY DEFINER` procedures); RLS enforced on `scc_app` (`NOBYPASSRLS`) |
| **SCC Test** | `supplier_contract_control_test` | `scc_app` | `scc_test_migrator` | Dedicated test DB — never touched by dev Compose |
| **ApexERP** | `apex_erp` | `apex_erp_app` | `apex_erp_migrator` | `CONNECT` revoked for all other app roles |
| **ApexDMS** | `apex_dms` | `apex_dms_app` | `apex_dms_migrator` | `CONNECT` revoked for all other app roles; binary blobs on `dms_files` volume |
| **ApexQMS** | `apex_qms` | `apex_qms_app` | `apex_qms_migrator` | `CONNECT` revoked for all other app roles |
| **ApexMail** | `apex_mail` | `apex_mail_app` | `apex_mail_migrator` | `CONNECT` revoked for all other app roles; attachments on `mail_attachments` volume |

- **Tenant Isolation:** Source systems carry `tenant_code` (mapped to SCC `SourceSystem.external_tenant_ref` and authenticated tenant scope); SCC enforces strict PostgreSQL transaction-local RLS (`app.current_org_id`) on every canonical table.

---

## 8. Source-System Ownership Matrix

| Business Domain / Record | Authoritative Owner | SCC Canonical Representation | Ownership Rule |
|---|---|---|---|
| Supplier Master (vendor code, tax ID, DUNS, payment terms, bank/remit metadata) | **ApexERP** | `suppliers` + `external_entity_mappings` | ERP owns master; SCC maintains identity resolution & human-verified mapping (never auto-merges) |
| Purchase Orders & PO Lines | **ApexERP** | `purchase_orders`, `purchase_order_lines` | ERP owns POs; SCC stores immutable synced snapshot for assurance |
| Goods Receipt Notes (GRNs & partial deliveries) | **ApexERP** | `goods_receipts`, `goods_receipt_lines` | ERP owns receiving ledger; out-of-order GRNs quarantined in SCC until parent PO arrives |
| Invoices, Credit Notes, Debit Notes | **ApexERP** | `supplier_invoices`, `supplier_invoice_lines` | ERP owns AP documents; SCC preserves verbatim `source_*` amounts + normalized sign accounting |
| Payments & Remittance References | **ApexERP** | `payment_references` | ERP owns payment execution; SCC tracks paid exposure |
| Contracts, Amendments, Versions, Signed PDFs | **ApexDMS** | `contracts`, `contract_amendments`, `contract_versions`, `documents` | DMS owns document binaries & source contract files; SCC owns immutable execution-grade version snapshots & extracted obligations |
| Delivery Notes, Quality Certs, Inspection PDFs | **ApexDMS** | `documents` | DMS owns file storage & SHA-256; SCC indexes metadata, digest, and provenance |
| Quality Inspections (accepted/rejected qty, spec results) | **ApexQMS** | `quality_inspections` | QMS owns inspection results; SCC never treats delivered qty as accepted qty without QMS evidence |
| Defects, NCRs, QMS Corrective Actions | **ApexQMS** | `non_conformance_reports` (+ CAPA reference) | QMS owns quality non-conformances; SCC correlates NCRs to financial holds/cases |
| Supplier Emails, Threads, Replies, Attachments | **ApexMail** | `supplier_email_messages`, `email_attachments` | Mail owns threads & raw attachments; SCC indexes communication evidence & links to PO/Invoice/Case |
| Assurance Findings, Cases, Approvals, Financial Recovery, Audit Logs | **SCC** | `assurance_runs`, `assurance_checks`, `assurance_cases`, `recovery_claims`, `approval_workflows`, `audit_logs` | Exclusively owned by SCC; source systems never write directly to SCC governance tables |

---

## 9. Source-to-SCC Integration Architecture

### 9.1 Hybrid Push (Signed Webhooks) + Pull (Incremental Sync / Backfill)
1. **Transactional Outbox in Each Source System:** Whenever a user creates/updates a record in ApexERP, ApexDMS, ApexQMS, or ApexMail (e.g., posts an invoice or fails a QMS inspection), the source backend commits the domain row AND an `outbox_events` row in the **same local DB transaction**.
2. **Webhook Dispatcher:** A lightweight async dispatcher inside each source service signs the `IngestionEventEnvelopeIn` payload (`v1.0`) with HMAC-SHA256 and `POST`s it to SCC's Integration Gateway, marking the outbox row `DELIVERED` (or retrying with exponential backoff on network/5xx failure).
3. **Pull / Incremental Backfill API on Each Source System:** Every source service exposes a read-only `GET /api/v1/sync/events?since=<watermark>&cursor=<token>&limit=100` endpoint (authenticated by service API key) so SCC's `SourceAdapter` (`HttpSourceAdapter` implementing existing `adapter.py` Protocol) can run scheduled polling, catch-up syncs, or historical batch imports using `source_sync_checkpoints`.
4. **Single SCC Processing Pipeline:** Both webhook push and pull adapters feed the **exact same** `ingest_event_envelope()` → `ingestion_events` → `worker.py` (`SKIP LOCKED`) → `normalizer.py` → `quarantined_records` / canonical tables flow.

### 9.2 Worker Execution for Real-Time PoC Feel
- Currently `worker.py` only runs when `POST /api/v1/integrations/worker/process` is called manually.
- In implementation, add an optional lightweight background worker loop (or in-process `asyncio` task / dedicated `scc_worker` container running `worker.py` every 2–5 seconds per active org via `rls_org_session()`, with zero Redis/Celery) while preserving manual `POST /worker/process` for deterministic tests.

---

## 10. API and Webhook Contract Recommendations

### 10.1 Standard Webhook Envelope (Reusing Existing `IngestionEventEnvelopeIn` v1.0)
Source systems emit the exact envelope already validated by `backend/app/modules/integrations/schemas.py`:

```json
{
  "envelopeSchemaVersion": "1.0",
  "traceId": "trc_erp_9f82a10c",
  "sourceSystemId": "<scc-registered-source-uuid>",
  "externalEventId": "ERP-EVT-2026-000142",
  "sourceEntityType": "SUPPLIER_INVOICE",
  "externalRecordId": "INV-RM-90441",
  "externalVersion": "1",
  "eventType": "INVOICE_POSTED",
  "payloadSha256": "<64-char-lowercase-hex-sha256-of-canonical-json>",
  "sourceOccurredAt": "2026-12-18T03:30:00Z",
  "rawPayload": { }
}
```

### 10.2 Webhook HTTP Headers & Signature Verification
- **Endpoint (Additive in SCC `integrations.py`):** `POST /api/v1/integrations/webhooks/{system_code}`
- **Headers:**
  - `X-SCC-Source-Code`: e.g. `APEX_ERP`, `APEX_DMS`, `APEX_QMS`, `APEX_MAIL`
  - `X-SCC-Timestamp`: Unix epoch seconds (rejected with `401` if skew > ±300 seconds to prevent replay)
  - `X-SCC-Signature`: `v1=<hex(HMAC-SHA256(webhook_secret, "{timestamp}.{raw_body}"))>`
  - `Idempotency-Key`: `externalEventId`
- **Responses (matching existing `intake.py` semantics):**
  - `202 Accepted` — Durably persisted to `ingestion_events` (`RECEIVED`).
  - `200 OK` — Exact duplicate (`external_event_id` + identical `payload_sha256`).
  - `409 Conflict` (`SOURCE_EVENT_CONFLICT`) — Same `external_event_id`, different `payload_sha256`; conflicting payload quarantined without mutating original event.
  - `401 Unauthorized` / `403 Forbidden` — Invalid signature, expired timestamp, disabled source, or tenant mismatch.
  - `413 Payload Too Large` — Exceeds `MAX_EVENT_PAYLOAD_BYTES` (2 MB; large binaries remain in ApexDMS/ApexMail and are referenced by `downloadUrl` + `sha256`).

### 10.3 Standard Source-System REST APIs (Each Source Exposes)
| Endpoint Pattern | Purpose | Auth |
|---|---|---|
| `GET /health` | Liveness & DB readiness probe | Public / Internal |
| `GET/POST/PATCH /api/v1/<domain-resources>` | Source system's own operational UI & CRUD | Source UI session / local dev auth |
| `POST /api/v1/documents/{id}/upload` & `GET /api/v1/documents/{id}/download` (ApexDMS / ApexMail) | Binary file upload/download with real SHA-256 calculation | Service token / signed URL |
| `GET /api/v1/sync/events?since=&cursor=&limit=` | Incremental pull & batch backfill for SCC `HttpSourceAdapter` | `X-Source-API-Key` (service-to-service) |
| `GET /api/v1/outbox` & `POST /api/v1/outbox/retry` | Visibility & manual replay of webhook delivery failures in the source UI | Source UI session |

### 10.4 Required Additive Entity Types in SCC Normalizer
To complete the full enterprise chain without altering migrations `0001`–`0008`:
- Add `CONTRACT` and `CONTRACT_AMENDMENT` to `SUPPORTED_ENTITY_TYPES` and `normalizer.py` (delegating version/amendment lifecycle strictly to `backend/app/modules/contracts/versioning_service.py` and PostgreSQL `0008` functions).
- Enhance `DOCUMENT` normalizer to store verified `sha256_digest`, `storage_key` / source fetch URI, and `document_role` from ApexDMS.

---

## 11. Authentication and Tenant-Security Design

1. **Zero Secrets in Browser Code:**
   - Webhook HMAC secrets (`SCC_WEBHOOK_SECRET_APEX_ERP`, etc.) and pull API keys live **exclusively** in backend container environment variables (`.env` / Docker secrets) — never in Vite `VITE_*` variables or `localStorage`.
2. **Server-to-Server Webhook Authentication:**
   - SCC verifies `X-SCC-Signature` using constant-time `hmac.compare_digest` against the secret configured for `(organization_id, system_code)`.
   - Tenant resolution (`organization_id`) is derived strictly from the authenticated `SourceSystem` registration in SCC — **never** trusted from unverified request body fields (`intake.py` already enforces `TENANT_MISMATCH` `403`).
   - Webhook intake binds `set_rls_org_context(db, source_system.organization_id)` via transaction-local PostgreSQL RLS before writing `ingestion_events` or `audit_logs`.
3. **Human User Auth Preserved:**
   - SCC interactive users continue using Bcrypt + HS256 JWT + `jti` revocation + RBAC + SoD.
   - Source system UIs authenticate only against their own backend; they never hold SCC JWTs or SCC DB credentials.
4. **Auditability:**
   - Every webhook acceptance, signature failure, payload conflict, quarantine, replay, and human approval writes an immutable entry to SCC's `audit_logs` (with `actor` = system service principal for automated webhooks, never logging raw secrets or binary files).

---

## 12. Data Flow and Correlation Design

### 12.1 End-to-End Manufacturing Evidence Chain

| Step | Record | Owner | Transport to SCC | Primary Correlation Keys | Processing Layer |
|---|---|---|---|---|---|
| 1 | **Contract** (`MSA-2024-0142`) & **Amendment** | ApexDMS | Signed Webhook (`DOCUMENT` + `CONTRACT` / `CONTRACT_AMENDMENT`) | `contractNumber`, `externalContractId`, `supplierCode`, `sha256` | Unstructured PDF (AI extraction candidate) + Structured commercial terms (`Decimal` rates, dates) |
| 2 | **Obligation** (Fixed price `$412.00/EA`, `1.5%` tolerance, SLA) | SCC (derived from Contract) | Created/verified in SCC `obligations` & `contract_versions` | `contractId`, `contractVersionId`, `materialSku` | AI-assisted clause extraction → Human verification → Authoritative `Decimal` terms |
| 3 | **Purchase Order** (`PO-2026-44812`, lines) | ApexERP | Signed Webhook (`PURCHASE_ORDER`) | `poNumber`, `poLineNumber`, `supplierCode`, `contractNumber`, `skuCode` | **Structured — Deterministic only (NO LLM)** |
| 4 | **Goods Receipt** (`GRN-1`, `GRN-2`) | ApexERP | Signed Webhook (`GOODS_RECEIPT`) | `grnNumber`, `poNumber`, `poLineNumber`, `receivedQty`, `uom` | **Structured — Deterministic only (NO LLM)** |
| 5 | **QMS Inspection & NCR** (`LOT-01`, `NCR-01`) | ApexQMS | Signed Webhook (`QUALITY_INSPECTION`, `NCR`) | `inspectionNumber`, `grnNumber`, `poNumber`, `acceptedQty`, `rejectedQty` | **Structured — Deterministic only (NO LLM)** |
| 6 | **Supplier Email & Attachment** (`EMAIL-2026-101`) | ApexMail | Signed Webhook (`EMAIL_MESSAGE`) | `messageId`, `threadId`, `supplierEmail`, extracted refs (`poNumber`, `invoiceNumber`, `contractNumber`) | **Unstructured text/attachment — AI summarization & intent extraction (future/mocked in PoC)** |
| 7 | **Invoice / Credit / Debit Note** (`INV-RM-90441`) | ApexERP | Signed Webhook (`SUPPLIER_INVOICE`) | `invoiceNumber`, `poNumber`, `poLineNumber`, `relatedInvoiceNumber`, `unitPrice`, `qty`, `currency` | **Structured — Deterministic only (NO LLM)** |
| 8 | **Payment Reference** (`PAY-2026-7712`) | ApexERP | Signed Webhook (`PAYMENT_REFERENCE`) | `paymentRef`, `invoiceNumber`, `paidAmount`, `currency` | **Structured — Deterministic only (NO LLM)** |
| 9 | **Assurance Finding** (e.g. `+$52,500` overbill / quality hold) | SCC | Automatic or on-demand `assurance/engine.py` | `evaluationId`, `poId`, `invoiceId`, `contractVersionId` | **100% Deterministic Python `Decimal` rules (NEVER LLM)** |
| 10–12 | **Investigation → CAPA → Financial Recovery** | SCC (+ QMS CAPA ref) | SCC `cases.py` + `workflows.py` | `caseId`, `correlation_links`, `recoveryClaimId`, `approvalId` | Human-in-the-loop FSM + RBAC + SoD + Immutable Audit |

### 12.2 Deterministic vs. AI Boundary
- **Never sent to an LLM for calculation:** PO quantities, GRN delivered quantities, QMS accepted/rejected/quality-pending quantities, invoice amounts, credit/debit notes, tax, currency rounding, price variance, payable/hold/recovery figures. All financial math remains strictly in SCC's `Decimal` engines (`assurance/engine.py`, `assurance/services/`).
- **Appropriate for AI interpretation (future milestone):** Unstructured contract PDFs (`ApexDMS`), supplier email bodies/attachments (`ApexMail`), narrative NCR defect descriptions (`ApexQMS`), and investigation summaries — always tagged `AI_PROPOSED` and requiring human verification (`case:verify_evidence` / `contract:verify_version`) before affecting authoritative state.

---

## 13. Required Infrastructure Changes (For Implementation Phase Only)

*Not executed in Task 0; planned for implementation:*
1. **PostgreSQL Bootstrap (`infra/postgres/init/01_create_databases_and_roles.sql`):** Create 5 databases (`supplier_contract_control`, `apex_erp`, `apex_dms`, `apex_qms`, `apex_mail`), 5 runtime roles, 5 migrator roles, and `scc_lifecycle_owner`; revoke cross-DB `CONNECT`.
2. **Docker Compose (`docker-compose.yml`):**
   - Fix `scc_backend` startup to run `alembic upgrade head` using `MIGRATION_DATABASE_URL` (migrator role) and `uvicorn` using `DATABASE_URL` (`scc_app`).
   - Add `scc_worker` (optional lightweight polling container or in-app background worker) and `scc_frontend` (`:5173`).
   - Add 4 source backend containers (`apex_erp_api :8101`, `apex_dms_api :8102`, `apex_qms_api :8103`, `apex_mail_api :8104`) and their UI containers/ports (`:5174–:5177`).
   - Add named volumes for `dms_files` and `mail_attachments`.
3. **Frontend API Base URL (`src/services/apiClient.ts`):** Support `import.meta.env.VITE_API_BASE_URL` with clean fallback so Docker (`:8000`) and local dev (`:8001`) stay aligned.
4. **CORS Configuration:** Allow `:5173–:5177` on respective services only (source backends allow their own UI origin; SCC backend allows SCC UI origin).

---

## 14. Existing Functionality That Must Be Preserved

- All 8 Alembic migrations (`0001`–`0008`) **verbatim and unmodified**.
- Existing development DB (`supplier_contract_control` at `0006`) untouched during audit; test DB (`supplier_contract_control_test` at `0008`) preserved with all **86 passing backend tests**.
- Transaction-local PostgreSQL RLS (`backend/app/core/database.py`), pool-reset defense-in-depth, and `rls_org_session()`.
- JWT + `jti` revocation, login rate-limiting, RBAC permission matrix, and SoD enforcement.
- Existing 20-rule Goods Assurance Engine and Services Assurance Engine (`Decimal` precision, `money.py`, `governance.py`).
- Existing `0008` `SECURITY DEFINER` contract version lifecycle procedures and Step 2 contract versioning APIs.
- Existing Integration Gateway core (`adapter.py`, `intake.py`, `worker.py`, `normalizer.py`, `quarantine.py`, `correlation.py`, `supplier_ingestion.py`).
- Existing SCC frontend pages (`GoodsAssurancePage`, `ServicesAssurancePage`, `SuppliersPage`, `IntegrationsPage`, `AssuranceCasesPage`, `WorkflowsPage`, `AuditTrailPage`).

---

## 15. Gaps and Implementation Dependencies

| ID | Gap (Verified in Repo) | Impact on Target Architecture | Dependency |
|---|---|---|---|
| **G1** | Simulators are `localStorage`-only (`sim_*_state_v1`); no source backends or DBs exist | Cannot demonstrate real cross-system persistence, webhooks, or independent DB ownership | Infra DB init + 4 FastAPI source services |
| **G2** | `POST /api/v1/integrations/events` requires interactive User JWT (`integrations:sync`); no HMAC webhook auth endpoint exists | Machine-to-machine webhooks from source systems cannot authenticate cleanly without leaking user credentials | Add `POST /api/v1/integrations/webhooks/{system_code}` feeding existing `ingest_event_envelope()` |
| **G3** | `normalizer.py` lacks `CONTRACT` and `CONTRACT_AMENDMENT` handlers | ApexDMS contracts/amendments cannot automatically materialize in SCC `contracts`/`contract_amendments` | Additive normalizer handlers invoking `versioning_service.py` |
| **G4** | No binary file storage in ApexDMS, ApexMail, or SCC `documents.py` | Signed PDFs, MTCs, and email attachments are metadata stubs only | Local Docker volumes + multipart upload/download + real SHA-256 |
| **G5** | `worker.py` requires manual `POST /worker/process` trigger | Incoming webhooks sit in `RECEIVED` until manually processed | Lightweight background worker loop (`rls_org_session()`) or optional auto-dispatch |
| **G6** | `docker-compose.yml` runs `alembic upgrade head` as `scc_app` | Fails under `0008` least-privilege hardening | Split `MIGRATION_DATABASE_URL` vs runtime `DATABASE_URL` |
| **G7** | `src/services/apiClient.ts` hardcodes `127.0.0.1:8001` (ignores `VITE_API_BASE_URL` and Compose port `8000`) | Friction between local dev and Docker Compose | Read `VITE_API_BASE_URL` with fallback |
| **G8** | `EventMonitoringPage`, `EvidenceCorrelationPage`, `ConversationalAiPage`, `DashboardPage` still read `sccSourceAdapter` (`localStorage`) | SCC views won't reflect live PostgreSQL-ingested source events until switched to live SCC APIs | Wire to `/api/v1/integrations/events`, `/correlation-links`, `/assurance/evaluations` |
| **G9** | `AssuranceRun.contract_version_id` not yet wired to `resolve_effective_version_for_date()` | Historical assurance runs don't yet pin exact contract version | Step 3 of Contract Versioning (can follow PoC or be done on Day 6) |
| **G10** | `ApexERP` lacks Credit/Debit Notes & Supplier Master CRUD; `ApexQMS` lacks CAPA persistence | Incomplete enterprise scenario coverage | Include in new `sources/apex_erp` and `sources/apex_qms` schemas |

---

## 16. Risks and Mitigation

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **One-week scope creep** (building 4 full ERPs/DMS/QMS/Mail apps from scratch) | High | Critical | Keep each source backend strictly scoped to PoC domain tables + CRUD + outbox webhook + sync endpoint; reuse shared `sources/shared/` webhook/outbox package |
| **Out-of-order event arrival** (e.g., GRN or QMS inspection arrives before PO) | Medium | Medium | Already mitigated by SCC `quarantined_records` (`MISSING_PARENT`) + `/quarantine/replay` — demonstrate this explicitly as a PoC strength |
| **Unresolved supplier identity blocking ingestion** | Medium | Medium | Seed deterministic verified `external_entity_mappings` for demo tenant, AND include 1 unmapped supplier scenario to showcase SCC's Identity Review Queue |
| **Migration `0008` privilege failure in Docker Compose** | High | High | Use dedicated `scc_migrator` role for `alembic upgrade head` in Compose while keeping `scc_app` least-privileged at runtime |
| **Browser/port confusion across 5 apps** | Medium | Low | Standardize ports (`5173/8000` SCC, `5174/8101` ERP, `5175/8102` DMS, `5176/8103` QMS, `5177/8104` Mail) and display a clean top-bar system badge on each portal |
| **Accidental modification of existing SCC dev DB or breaking 86 tests** | Low | High | Keep Docker Compose Postgres volume isolated from local host Postgres; run full `pytest` regression after every SCC backend change |

---

## 17. Day-by-Day Implementation Plan (One-Week PoC)

| Day | Focus Area | Concrete Deliverables |
|---|---|---|
| **Day 1** | **Infrastructure, DB Isolation & SCC Webhook Gateway** | `infra/postgres/init/01_create_databases_and_roles.sql`; Docker Compose DB + role setup (`scc_migrator` vs `scc_app`); `sources/shared/` HMAC webhook client + outbox helper; additive SCC `POST /api/v1/integrations/webhooks/{system_code}` endpoint (HMAC + timestamp + RLS + existing `ingest_event_envelope()`) + lightweight worker poller; pytest verification. |
| **Day 2** | **ApexERP Backend + DB + Webhook Integration** | `sources/apex_erp` FastAPI + Alembic + `apex_erp` DB: Suppliers, POs/Lines, GRNs/Lines, Invoices/Credit/Debit Notes, Payments, Outbox, Sync API (`GET /api/v1/sync/events`), deterministic manufacturing seed, live webhook delivery into SCC `ingestion_events` → canonical tables. |
| **Day 3** | **ApexDMS & ApexQMS Backends + Binary Storage** | `sources/apex_dms` (`apex_dms` DB + `dms_files` volume): Contracts, Amendments, Versions, multipart binary upload/download with real SHA-256, Outbox/Sync; additive SCC `CONTRACT` / `CONTRACT_AMENDMENT` normalizer hooks. `sources/apex_qms` (`apex_qms` DB): Inspections, NCRs, Certificates, CAPAs, Outbox/Sync. |
| **Day 4** | **ApexMail Backend + End-to-End Backend Pipeline Verification** | `sources/apex_mail` (`apex_mail` DB + `mail_attachments` volume): Threads, Messages, Replies, Attachments, Outbox/Sync. End-to-end backend test proving full chain (`Contract → PO → GRN → QMS Inspection → Email → Invoice → Payment → SCC Goods Assurance Finding → Case → Recovery`) across all 5 DBs. |
| **Day 5** | **Independent Source UIs (`ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail`)** | Wire the 4 standalone source UIs (`:5174–:5177`) to their respective FastAPI backends (`:8101–:8104`) — removing `localStorage` dependency for operational data, adding real file upload in ApexDMS/ApexMail, credit/debit notes & supplier CRUD in ApexERP, CAPA in ApexQMS, and Outbox delivery status panels. |
| **Day 6** | **SCC UI Alignment & Live Correlation** | Update `apiClient.ts` (`VITE_API_BASE_URL`); connect SCC `EventMonitoringPage`, `EvidenceCorrelationPage`, and `IntegrationsPage` to live SCC `/integrations/events`, `/correlation-links`, and `/assurance/evaluations`; verify live Goods & Services Assurance + Case/Recovery workflows end-to-end. |
| **Day 7** | **Full Docker Compose Integration, Regression & PoC Demo Rehearsal** | Single-command `docker compose up --build` bringing up all 5 DBs, 5 backends, and UIs; full backend regression (`pytest`) + frontend tests (`vitest` + `tsc` + `vite build`); scripted end-to-end manufacturing demo rehearsal + final verification report. |

---

## 18. Acceptance Criteria by Implementation Stage

- **Stage 1 (Infra & SCC Webhook Gateway):**
  - All 5 PostgreSQL databases boot with distinct credentials; cross-DB login attempts from `scc_app` or any `apex_*_app` role fail with PostgreSQL permission error.
  - Signed webhook returns `202 Accepted` (new), `200 OK` (exact duplicate), `409` (payload conflict → quarantined), `401` (bad signature or >300s timestamp skew).
  - Existing 86 SCC backend tests continue passing with zero modifications to migrations `0001`–`0008`.
- **Stage 2 (ApexERP + ApexDMS + ApexQMS + ApexMail Backends):**
  - Creating a PO, GRN, QMS inspection (e.g., 560 accepted / 40 rejected / 300 pending), email thread, PDF contract, and overbilled invoice in the 4 source APIs persists rows in each source's own DB and delivers signed webhooks into SCC automatically.
  - Out-of-order GRN/Inspection is quarantined in SCC and succeeds on replay after parent PO arrives.
  - Binary files uploaded to ApexDMS/ApexMail store real bytes on volume and emit genuine SHA-256 digests.
- **Stage 3 (Independent Source UIs & SCC Live UI):**
  - Refreshing or opening a different browser retains all records created in ApexERP, ApexDMS, ApexQMS, and ApexMail (zero `localStorage` source-of-truth).
  - SCC UI displays ingested events, unified mappings, correlation links, deterministic financial exposure (`Decimal`), and allows Case creation → Approval → Recovery → Immutable Audit Trail.
- **Stage 4 (One-Command PoC Deployment & Regression):**
  - `docker compose up --build` starts the full stack cleanly with healthy probes across all containers.
  - All backend `pytest` suites and frontend `vitest` / `npm run lint` / `npm run build` checks pass with zero regressions.
