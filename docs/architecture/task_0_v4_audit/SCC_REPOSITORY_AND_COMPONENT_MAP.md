# SCC Repository & Component Map (Audit A & Audit C)

**Audit Mode:** Strictly Read-Only  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch / Commit:** `main` @ `ad71a97` (clean working tree; `origin/main` synced)

---

## 1. Audit A — Repository & Git Baseline

### 1.1 Git State
- **Remotes:**
  - `origin`: `https://github.com/Aneesha0503/supplier-contract-control.git` (synced at `ad71a97`)
  - `azure`: `https://dev.azure.com/npaasandbox/Agentic%20Platform%20for%20Supplier%20Contract%20Compliance%20and%20Assurance/_git/...` (1 commit behind `origin/main`)
- **Current Branch:** `main`
- **Current Commit:** `ad71a97` (*feat: Phase 1 Tasks 1-15...*)
- **Working Tree Status:** Clean (0 uncommitted modifications to application code)

### 1.2 Top-Level Project Structure
- `backend/` — FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16 core SCC backend (`app/main.py` entrypoint; `backend/.venv` Python 3.12.9)
- `src/` — React 19 + TypeScript + Vite 6 + Tailwind CSS frontend (`src/main.tsx` -> `src/app/router.tsx`)
- `sources/` — Four independent FastAPI synthetic enterprise source providers (`apex_erp`, `apex_dms`, `apex_qms`, `apex_mail`), shared runtime (`sources/shared/`), and read-only Source Systems Lab (`sources/lab/`)
- `applications/synthetic-data-factory/` — Deterministic Synthetic Enterprise Data Factory (generates `data/manufacturing_demo/`)
- `data/manufacturing_demo/` — 129 deterministic enterprise artifacts (54 PDF, 2 DOCX, 21 EML, 21 HTML, 20 JSON, 8 CSV, 3 XLSX) + `scenario_manifest.json`
- `docs/architecture/` — 46 historical audit and implementation reports
- `docker-compose.yml` — Multi-service local PoC deployment (PostgreSQL databases, 4 source providers, Lab, MinIO, ClamAV)

### 1.3 Frontend Routes (`src/app/router.tsx` — 23 Route Entries)
- **Core SCC App:** `/`, `/ai-assistant`, `/suppliers`, `/suppliers/:supplierId`, `/contracts`, `/contracts/:contractId`, `/goods-assurance`, `/services-assurance`, `/obligations-recovery`, `/assurance-cases`, `/assurance-cases/:caseId`, `/documents`, `/evidence-correlation`, `/integrations`, `/event-monitoring`, `/workflows`, `/audit-trail`, `/settings`
- **Legacy Simulator Pages (decoupled):** `/erp-simulator`, `/email-simulator`, `/qms-simulator`, `/document-simulator`

### 1.4 Build, Local Run & Test Commands
- **Backend API:** `cd backend; $env:DATABASE_URL="postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control"; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8001`
- **Frontend Dev:** `npm run dev -- --host 127.0.0.1 --port 5173`
- **Frontend Build:** `npm run build` (`tsc -b && vite build`)
- **Frontend Tests (12 files, 59 tests):** `npm test -- --run`
- **Backend Tests (27 files):** `cd backend; .\.venv\Scripts\pytest.exe -v --tb=short` *(must target an isolated `*_test` database via `TEST_DATABASE_URL` / `TEST_ADMIN_DATABASE_URL`)*
- **Source Provider Tests (2 files):** `.\backend\.venv\Scripts\pytest.exe sources/tests/`
- **Synthetic Data Factory Tests (1 file):** `.\backend\.venv\Scripts\pytest.exe applications/synthetic-data-factory/tests/`

---

## 2. Audit C — Existing SCC Module Classification

**Classification Key:** `A` Implemented & tested | `B` Implemented, insufficiently tested | `C` Partially implemented | `D` In-memory or mock-only | `E` Placeholder | `F` Missing

| Module / Capability Area | Code Location | Class | Production Persistence | Evidence & Notes |
|---|---|---|---|---|
| **Authentication, RBAC, SoD & Tenant RLS** | `backend/app/core/{security,database,db_privileges}.py`, `api/v1/auth.py` | **A** | PostgreSQL (`users`, `revoked_tokens`, `login_attempts`) | Transaction-local `set_rls_org_context()`, RLS `ENABLE`+`FORCE` on 57/59 dev tables (62/64 at 0012), 9 RLS hardening tests + 64-table privilege parity tests |
| **Integration Hub & Connection Mgmt** | `backend/app/api/v1/integrations.py`, `modules/integrations/{connection_service,connection_crypto}.py` | **A** | PostgreSQL (`source_systems`) | Encrypted credential storage, SSRF protection, real `Test Connection` against ApexERP, 35 routes |
| **Connectors (4 Reference Adapters)** | `backend/app/modules/integrations/connectors/` | **A** | Stateless adapters + `ConnectorRegistry` | `ApexErpConnector`, `ApexDmsConnector`, `ApexQmsConnector`, `ApexMailConnector`, retry, circuit breaker, rate limiter, cursor pagination (mocked-transport tested) |
| **Durable Ingestion Orchestration** | `backend/app/modules/integrations/orchestration/`, `api/v1/ingestion_orchestration.py` | **A** | PostgreSQL (`0012` — `PostgresOrchestrationStore`) | `FOR UPDATE SKIP LOCKED LIMIT 1`, lease recovery, `ON CONFLICT DO NOTHING` idempotency, `source_sync_checkpoints` reuse. **Note:** `0012` not yet applied to dev DB |
| **Document Storage, Malware & Parsing/OCR** | `backend/app/modules/doc_intel/{storage,validation,malware,parsers,ocr,pipeline}.py` | **A** | MinIO/S3 abstraction + PostgreSQL (`documents`) | Fail-closed ClamAV, magic-byte validation, PDF/DOCX/XLSX/CSV/EML/OCR parsers, SHA-256 provenance |
| **Classification & Semantic Extraction** | `backend/app/modules/doc_intel/{classifier,extractor,extraction_schemas}.py` | **A** | PostgreSQL (`0009` via review service) | 14 document categories, evidence-span provenance, privacy gate blocking external LLM by default |
| **Extraction Review & HITL Promotion** | `backend/app/api/v1/extraction_review.py`, `modules/doc_intel/postgres_review_repository.py` | **A** | PostgreSQL (`0009` — 5 tables) | Non-destructive corrections, SoD constraint, unified promotion into Contract Knowledge `obligations` |
| **Source Normalization Engine** | `backend/app/modules/normalization/` | **A** | Stateless deterministic normalizer | 23 entity families across 4 providers, exact `Decimal`, UTC normalization, broken-ref quarantine. **Gap:** no canonical DB upsert writer yet |
| **Supplier Identity Resolution** | `backend/app/api/v1/suppliers.py`, `modules/integrations/`, `0006` | **A** | PostgreSQL (`suppliers`, `external_entity_mappings`, `supplier_identity_review_queue`) | Integration-first discovery, human review queue, unified mapping API, React Supplier Intelligence workspace |
| **Contract Versioning & Lifecycle Security** | `backend/app/api/v1/contract_versioning.py`, `0007`, `0008` | **A** | PostgreSQL (`contracts`, `contract_versions`, `contract_amendments`) | Immutable snapshot trigger + `SECURITY DEFINER` lifecycle procedures; `scc_app` has `SELECT, INSERT` only on `contract_versions` |
| **Contract Knowledge Model & Obligations** | `backend/app/api/v1/contract_knowledge.py`, `modules/contracts/knowledge/`, `0010` | **A** | PostgreSQL (`0010` — `PostgresContractKnowledgeRepository`) | Clauses, obligation lifecycle transitions, authority resolutions, conflict detection/resolution, full restart recovery |
| **Evidence Management** | `backend/app/models/entities.py` (`EvidenceItem`), `canonical.py` (`CorrelationLink`) | **C** | PostgreSQL (`evidence_items`, `correlation_links`) | Basic evidence items persisted; lacks v4 `evidence_versions`, `evidence_assessments`, `evidence_conflicts`, `evidence_provenance_events` |
| **Cross-Source Correlation (Task 10)** | `backend/app/api/v1/correlation.py`, `modules/correlation/` | **D** | **IN-MEMORY (`default_correlation_repo`)** | 26 relationship families deterministic & tested, **but production API uses `InMemoryCorrelationRepository` — NOT durable!** (Needs Migration `0013`) |
| **Goods Assurance Engine (20 Rules)** | `backend/app/api/v1/assurance.py`, `modules/assurance/`, `0004` | **A** | PostgreSQL (`financial_assurance_*`) | 20 deterministic rules, exact `Decimal`, live React UI migrated in Task 2D.3.6 |
| **Services Assurance Engine** | `backend/app/api/v1/services_assurance.py`, `modules/assurance/services/`, `0005` | **A** | PostgreSQL (`service_*` — 9 tables) | Work orders, SES, milestones, timesheets, SLA measurements, live React UI migrated in Task 2D.3.2 |
| **Unified Supplier Assurance Eval (Task 11)** | `backend/app/api/v1/supplier_assurance_eval.py`, `modules/assurance/evaluation/` | **D** | **IN-MEMORY (`default_evaluation_repo`)** | Evaluates all 11 synthetic scenarios deterministically, **but production API uses `InMemoryAssuranceEvaluationRepository` — NOT durable!** (Needs Migration `0014`) |
| **Case Management** | `backend/app/api/v1/cases.py`, `modules/cases/` | **A** | PostgreSQL (`assurance_cases`, `case_comments`, `approval_decisions`) | Full CRUD, status workflow, comments, approvals. **Gap:** not auto-wired from Task 11 unified findings yet |
| **Supplier Communication** | `canonical.py` (`supplier_email_messages`, `email_attachments`) | **C** | PostgreSQL (inbound storage only) | Inbound email schema exists; **outbound clarification, reply threading, templates, case-linked comms are MISSING** |
| **Reports & Analytics Dashboard** | `src/pages/DashboardPage.tsx`, `api/v1/assurance.py` | **C** | Live operational queries only | Live dashboard reads operational tables; **governed `metric_snapshots`, `spend_facts`, `supplier_scorecards`, `data_lineage_edges` are MISSING** |
| **Continuous Monitoring** | `src/pages/EventMonitoringPage.tsx` | **F** | None | No `monitoring_subscriptions`, `monitoring_profiles`, `renewal_notice_calendars`, `obligation_deadline_instances`, or scheduled re-evaluation engine |

---

## 3. Production Dependency Injection & In-Memory Store Audit

Inspected all **17 FastAPI routers** (`170` total endpoints) under `backend/app/api/v1/`:

| Router File | Route Count | Uses `Depends(get_db)` | Production Store / Repository | Durable? |
|---|---:|:---:|---|:---:|
| `assurance.py` | 11 | Yes | PostgreSQL (`Session`) | Yes |
| `auth.py` | 4 | Yes | PostgreSQL (`Session`) | Yes |
| `cases.py` | 8 | Yes | PostgreSQL (`Session`) | Yes |
| `contract_knowledge.py` | 22 | Yes | `PostgresContractKnowledgeRepository(db)` | Yes |
| `contract_versioning.py` | 14 | Yes | PostgreSQL (`Session` + `SECURITY DEFINER` procs) | Yes |
| `contracts.py` | 4 | Yes | PostgreSQL (`Session`) | Yes |
| **`correlation.py`** | **8** | **NO** | **`default_correlation_repo` (`InMemoryCorrelationRepository`)** | **NO (Blocker)** |
| `documents.py` | 3 | Yes | PostgreSQL (`Session`) | Yes |
| `extraction_review.py` | 13 | Yes | `PostgresExtractionReviewRepository(db)` | Yes |
| `governance.py` | 4 | Yes | PostgreSQL (`Session`) | Yes |
| `health.py` | 1 | Yes | PostgreSQL (`Session`) | Yes |
| `ingestion_orchestration.py` | 11 | Yes | `PostgresOrchestrationStore(db)` *(requires `0012` on DB)* | Yes (post-0012) |
| `integrations.py` | 35 | Yes | PostgreSQL (`Session`) | Yes |
| `services_assurance.py` | 11 | Yes | PostgreSQL (`Session`) | Yes |
| **`supplier_assurance_eval.py`** | **10** | **NO** | **`default_evaluation_repo` (`InMemoryAssuranceEvaluationRepository`)** | **NO (Blocker)** |
| `suppliers.py` | 7 | Yes | PostgreSQL (`Session`) | Yes |
| `workflows.py` | 4 | Yes | PostgreSQL (`Session`) | Yes |
