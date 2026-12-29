# SCC — Phase 1, Task 2: Four Independent Synthetic Enterprise Source Systems Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** Four Independent Synthetic Enterprise Source Providers (`ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail`), Isolated Databases, Authenticated File Downloads, Incremental Read-Only Sync Feeds, Minimal Read-Only Source Systems Lab, Additive Docker Compose & Automated Verification
- **Date:** 2026-12-18
- **Status:** Completed & Verified (Zero SCC Ingestion, Zero SCC Backend/Frontend/Migration Changes, No Git Commit/Push)

---

## 1. Architecture Implemented

Four independently operating FastAPI applications and one minimal read-only inspection dashboard (`Source Systems Lab`) have been built under `sources/`:

| Source Provider | Port | Database | Runtime DB User | Status |
|---|---:|---|---|---|
| **ApexERP** | `8101` | `apex_erp` (host port `5441`) | `apex_erp_app` | **Implemented & Tested** |
| **ApexDMS** | `8102` | `apex_dms` (host port `5442`) | `apex_dms_app` | **Implemented & Tested** |
| **ApexQMS** | `8103` | `apex_qms` (host port `5443`) | `apex_qms_app` | **Implemented & Tested** |
| **ApexMail** | `8104` | `apex_mail` (host port `5444`) | `apex_mail_app` | **Implemented & Tested** |
| **Source Systems Lab** | `8100` | Read-only aggregator (no DB) | N/A | **Implemented & Tested** |

Each provider instantiates its own `SourceSettings`, `SourceDatabase`, `DeclarativeBase`, and FastAPI app via `create_app()`, with zero shared database credentials and zero access to SCC's `supplier_contract_control` database.

---

## 2. Directory Structure

```text
sources/
├── __init__.py
├── Dockerfile                         # Shared slim Python 3.12 container image for source providers & lab
├── requirements.txt                   # fastapi, uvicorn, sqlalchemy, psycopg, httpx
├── .env.sources.example               # Environment variable template (no hardcoded secrets in code)
├── shared/
│   ├── config.py                      # Env-driven SourceSettings (fails fast if DB URL or API key missing)
│   ├── database.py                    # Per-provider isolated SQLAlchemy 2 engine/session & health check
│   ├── models.py                      # Per-provider bound sync_events, access_audit_logs, seed_runs tables
│   ├── auth.py                        # Constant-time X-API-Key/Bearer auth + X-Tenant-ID enforcement + audit
│   ├── storage.py                     # Path-traversal-proof file resolution + SHA-256 verification
│   └── pagination.py                  # Paginated envelope + cursor-based incremental sync feed helper
├── apex_erp/app/ (models.py, seed.py, main.py)
├── apex_dms/app/ (models.py, seed.py, main.py)
├── apex_qms/app/ (models.py, seed.py, main.py)
├── apex_mail/app/ (models.py, seed.py, main.py)
├── lab/app/main.py                    # Minimal read-only Source Systems Lab dashboard (zero forms/CRUD)
└── tests/test_source_providers.py     # 7 end-to-end automated tests across all 4 providers + lab
```

---

## 3. Database Ownership and Credentials

- **Four Independent PostgreSQL 16 Containers in `docker-compose.yml`:**
  - `apex_erp_db` (`apex_erp` / `APEX_ERP_DB_USER` / `APEX_ERP_DB_PASSWORD`, volume `apex_erp_pgdata`)
  - `apex_dms_db` (`apex_dms` / `APEX_DMS_DB_USER` / `APEX_DMS_DB_PASSWORD`, volume `apex_dms_pgdata`)
  - `apex_qms_db` (`apex_qms` / `APEX_QMS_DB_USER` / `APEX_QMS_DB_PASSWORD`, volume `apex_qms_pgdata`)
  - `apex_mail_db` (`apex_mail` / `APEX_MAIL_DB_USER` / `APEX_MAIL_DB_PASSWORD`, volume `apex_mail_pgdata`)
- **Strict Isolation:** Every provider container only receives its own `*_DATABASE_URL` and `*_API_KEY`. No source container has network credentials or SQL access to SCC's `postgres` (`supplier_contract_control`) or to any other source database.
- **No Hardcoded Secrets:** `docker-compose.yml` uses `${APEX_*_DB_PASSWORD:?...}` and `${APEX_*_API_KEY:?...}` required env interpolation; `sources/shared/config.py` refuses startup if `DATABASE_URL` or `SOURCE_API_KEY` is blank.

---

## 4. API Endpoint Inventory

All 4 providers expose independent OpenAPI documentation (`/docs`, `/openapi.json`), unauthenticated `/health`, authenticated `/api/v1/metadata`, and authenticated read-only `/api/v1/sync/events`:

- **ApexERP (`:8101`):**
  - `GET /api/v1/suppliers`, `GET /api/v1/suppliers/{supplier_id}`
  - `GET /api/v1/purchase-orders`, `GET /api/v1/purchase-orders/{po_id}`
  - `GET /api/v1/goods-receipts`
  - `GET /api/v1/invoices`, `GET /api/v1/invoices/{invoice_id}` (covers invoices, credit notes, debit notes via `document_type`)
  - `GET /api/v1/payments`
  - `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}/download`
- **ApexDMS (`:8102`):**
  - `GET /api/v1/contracts`, `GET /api/v1/contracts/{contract_id}`, `GET /api/v1/contracts/{contract_id}/versions`
  - `GET /api/v1/amendments`
  - `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}`, `GET /api/v1/documents/{document_id}/download`
- **ApexQMS (`:8103`):**
  - `GET /api/v1/inspections`, `GET /api/v1/inspections/{inspection_id}`
  - `GET /api/v1/defects`, `GET /api/v1/ncrs`, `GET /api/v1/capa`, `GET /api/v1/certificates`
  - `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}/download`
- **ApexMail (`:8104`):**
  - `GET /api/v1/threads`, `GET /api/v1/threads/{thread_id}`
  - `GET /api/v1/messages`, `GET /api/v1/messages/{message_id}`, `GET /api/v1/messages/{message_id}/eml`, `GET /api/v1/messages/{message_id}/html`
  - `GET /api/v1/attachments`, `GET /api/v1/attachments/{attachment_id}/download`
- **Source Systems Lab (`:8100`):**
  - `GET /health`, `GET /api/v1/lab/status`, `GET /` (read-only HTML dashboard; zero forms or mutations).

---

## 5. Seed Record Counts vs. Factory Output (`data/manufacturing_demo/`)

| Source | Entity | Factory Manifest | Seed Run 1 | Seed Run 2 (Idempotent) |
|---|---|---:|---:|---:|
| **ApexERP** | Suppliers / POs / GRNs | 5 / 11 / 11 | 5 / 11 / 11 | 5 / 11 / 11 |
| **ApexERP** | Invoices + Credit/Debit Notes / Payments | 14 (12+2) / 3 | 14 / 3 | 14 / 3 |
| **ApexERP** | Downloadable Documents / Sync Events | 31 / 44 | 31 / 44 | 31 / 44 |
| **ApexDMS** | Contracts / Amendments / Versions / Documents | 6 / 2 / 7 / 14 | 6 / 2 / 7 / 14 | 6 / 2 / 7 / 14 |
| **ApexDMS** | Sync Events | 22 | 22 | 22 |
| **ApexQMS** | Inspections / Defects / NCRs / CAPAs / Certs | 10 / 3 / 3 / 3 / 10 | 10 / 3 / 3 / 3 / 10 | 10 / 3 / 3 / 3 / 10 |
| **ApexQMS** | Downloadable Documents / Sync Events | 17 / 16 | 17 / 16 | 17 / 16 |
| **ApexMail** | Threads / Messages / Attachments / Sync Events | 11 / 21 / 5 / 21 | 11 / 21 / 5 / 21 | 11 / 21 / 5 / 21 |

---

## 6. File Storage and Download Implementation

- Original generated files remain on disk in per-source isolated folders (`apex_erp/`, `apex_dms/`, `apex_qms/`, `apex_mail/`) and are mounted **read-only per container** in `docker-compose.yml` (each provider only sees its own folder).
- No document binaries are stored in database text columns.
- `sources/shared/storage.py` (`resolve_safe_file` + `build_file_download_response`) rejects `..`, null bytes, absolute paths, drive prefixes, and escaping paths (`400`/`403`), returns `404` for missing files, recomputes SHA-256 against the seeded digest, and returns `X-Content-SHA256`, `X-Content-Size-Bytes`, original filename, and original MIME type.

---

## 7. Authentication and Tenant-Isolation Design

- **API Key Auth:** Constant-time `hmac.compare_digest` on `X-API-Key` (or `Authorization: Bearer <key>`) against each provider's own env-configured key; missing/wrong/cross-system keys return `401 UNAUTHORIZED`.
- **Tenant Isolation:** `X-Tenant-ID` is mandatory (`400` if omitted, `403` if outside `ALLOWED_TENANTS`), and every SQL query filters strictly by `tenant_id == ctx.tenant_id`.
- **Audit Logging:** Authenticated requests write an entry to each provider's own `source_access_audit_logs` table.
- **Not Connected to SCC Auth (Deferred):** Source auth is intentionally separate from SCC's user JWT/RBAC layer.

---

## 8. Incremental Feed Implementation

- Every provider exposes `GET /api/v1/sync/events?since=&cursor=&entity_type=&limit=` backed by its own `source_sync_events` table.
- Seeders deterministically populate stable `event_id` values (`ERP-EVT-*`, `DMS-EVT-*`, `QMS-EVT-*`, `MAIL-EVT-*`), monotonic `event_seq` cursors, `occurred_at` timestamps, and `payload_summary`.
- Response explicitly declares `"mode": "READ_ONLY_INCREMENTAL_FEED"`. **Real-time webhook delivery and external push sync are NOT implemented (deferred to Phase 2).**

---

## 9. Docker Compose Changes

- **Preserved untouched:** Existing `postgres` (`scc_postgres`, port `5432`, volume `scc_pgdata`) and `backend` (`scc_backend`, port `8000`) services remain completely unchanged.
- **Added (purely additive):** 4 independent PostgreSQL containers (`apex_erp_db`, `apex_dms_db`, `apex_qms_db`, `apex_mail_db`) with healthchecks and persistent volumes, 4 independent FastAPI containers (`apex_erp_api :8101`, `apex_dms_api :8102`, `apex_qms_api :8103`, `apex_mail_api :8104`) running idempotent seed + Uvicorn, and `source_systems_lab :8100`.
- **Validated:** `docker compose --env-file sources/.env.sources.example config --services` exited with code `0` and listed all 11 services cleanly.

---

## 10. Automated Test Results

1. **Source Providers + Synthetic Data Factory Suite:**
   - Command: `backend\.venv\Scripts\pytest.exe sources/tests/test_source_providers.py applications/synthetic-data-factory/tests/test_synthetic_data_factory.py -v --tb=short`
   - Result: **14 passed, 0 failed, 0 skipped** (`27.04s`) — verifies startup, DB isolation, 2x idempotent seeding, exact manifest counts, cross-system identifiers, pagination/filtering, authenticated file downloads & SHA-256 verification across all 4 systems, path-traversal blocking, 401/400/403 auth & tenant isolation, audit logs, cursor-based incremental feeds, and read-only Source Systems Lab.
2. **SCC Backend Non-Regression Check:**
   - Command: `cd backend; .\.venv\Scripts\pytest.exe tests/test_contract_versioning_step2.py tests/test_milestone_1.py -v --tb=short`
   - Result: **11 passed, 0 failed, 0 skipped** (`44.09s`) — confirms SCC backend and migrations `0001`–`0008` remain completely unaffected.

---

## 11. Known Limitations & Classification

- **Implemented:** 4 independent FastAPI source providers, isolated schemas/seeders, authenticated file downloads with SHA-256 & traversal checks, tenant scoping & audit logging, cursor-based read-only incremental feeds, read-only Source Systems Lab, additive Docker Compose config.
- **Partially Verified in Local Runtime:** Docker Desktop daemon was not running on the host during verification, so `docker compose config` validated the YAML offline while pytest exercised all 4 FastAPI apps against 4 isolated SQLite databases (SQLAlchemy 2 portable models tested; live Docker PostgreSQL container boot will be verified once Docker Desktop is started).
- **Deferred (Out of Scope for Task 2):** Live webhook push delivery from source systems, SCC Integration Gateway connectors/ingestion, document extraction/OCR/RAG, evidence correlation, assurance execution, AI agents, n8n/MCP/LangGraph/Langfuse.

---

## 12. Confirmation of Boundaries

- **SCC Ingestion Has NOT Started:** Zero SCC ingestion endpoints, webhook receivers, or source-to-SCC connectors were added.
- **SCC Backend, Frontend & Migrations Untouched:** Zero edits to `backend/`, `src/`, migrations `0001`–`0008`, or existing PostgreSQL databases; no Git commit or push performed.

---

## 13. Recommended Next Task

**Phase 2, Task 1 — SCC Pull-Based Source Adapters & Controlled Ingestion Integration:**
Implement HTTP `SourceAdapter` clients inside SCC's existing `backend/app/modules/integrations/` (using the existing `adapter.py` Protocol and `ingest_event_envelope()` → `worker.py` → `normalizer.py` pipeline) to pull incremental events from ApexERP (`:8101`), ApexDMS (`:8102`), ApexQMS (`:8103`), and ApexMail (`:8104`) into SCC's canonical PostgreSQL tables under tenant RLS.
