# SCC — Phase 1, Task 3: UI-Driven Integration Hub & Source Connection Management Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** Customer-Facing Integration Catalog, 5-Step Connection Setup Wizard, Backend Connection-Management APIs, Server-Side Encrypted Credentials, Real SSRF-Protected Test Connection, Multi-Tenant RLS/RBAC/Audit (Connection Management Only — Zero Data Ingestion)
- **Date:** 2026-12-18
- **Status:** Completed & Verified (Zero Data Ingestion, Zero Changes to Migrations `0001`–`0008` or Source Providers, No Git Commit/Push)

---

## 1. Architecture Implemented

Extended SCC's existing `SourceSystem` (`source_systems`) registry and `/api/v1/integrations` router rather than creating a second integration framework:

- **Backend Connection & Crypto Layer:**
  - [`backend/app/modules/integrations/connection_crypto.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connection_crypto.py) — Pure-Python authenticated encryption (`HMAC-SHA256-CTR-ETM-V1`) with random 16-byte nonces, HKDF-style key separation, and tenant-bound Associated Data (`organization_id` + `system_code`). Master key supplied via `SCC_CREDENTIALS_ENCRYPTION_KEY` (production startup blocked if default/short in [`backend/app/core/config.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/config.py)).
  - [`backend/app/modules/integrations/connection_service.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/connection_service.py) — Authoritative 4-provider catalog (`APEX_ERP`, `APEX_DMS`, `APEX_QMS`, `APEX_MAIL`), strict SSRF guard (`validate_connection_endpoint`), 6-state connection lifecycle (`NOT_CONFIGURED`, `CONFIGURED`, `TESTING`, `CONNECTED`, `CONNECTION_FAILED`, `DISABLED`), real backend-to-backend `Test Connection` probe, and append-only `AuditLog` persistence.
  - [`backend/app/api/v1/integrations.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/integrations.py) & [`backend/app/modules/integrations/schemas.py`](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/schemas.py) — 8 additive `/api/v1/integrations/connections*` endpoints plus `_sanitize_source_metadata` ensuring `_encryptedCredential` is never serialized even on legacy `/sources`.
- **Frontend Customer-Facing Integrations Hub:**
  - [`src/features/integrations/components/IntegrationCatalogTab.tsx`](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/components/IntegrationCatalogTab.tsx) — Enterprise connector catalog showing **ApexERP**, **ApexDMS**, **ApexQMS**, and **ApexMail** cards with category, description, capabilities, connection status, connection name, last successful test, error category, and RBAC-gated `Connect` / `Configure` / `Test Connection` / `Deactivate` actions.
  - [`src/features/integrations/components/ConnectionSetupWizardDialog.tsx`](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/components/ConnectionSetupWizardDialog.tsx) — 5-step guided setup wizard (Basic Config → Authentication `X-API-Key` → Tenant Scope `X-Tenant-ID` → Real Test Connection → Save), never storing credentials in browser storage and clearing secret state on close.
  - Wired as the default `Connector Catalog (4)` tab inside [`src/features/integrations/IntegrationsPage.tsx`](file:///c:/Users/Uday/Desktop/POC_December/src/features/integrations/IntegrationsPage.tsx), typed via [`src/types/integrations.ts`](file:///c:/Users/Uday/Desktop/POC_December/src/types/integrations.ts) and [`src/services/integrationsApi.ts`](file:///c:/Users/Uday/Desktop/POC_December/src/services/integrationsApi.ts).

---

## 2. Backend Connection-Management APIs

| Method & Path | Permission | Purpose |
|---|---|---|
| `GET /api/v1/integrations/connections/catalog` | Authenticated org user | Returns 4 Apex connector cards merged with org's live connection status (zero secrets). |
| `GET /api/v1/integrations/connections` | Authenticated org user | Lists organization-scoped connections under PostgreSQL RLS. |
| `POST /api/v1/integrations/connections` | `integrations:configure` | Validates SSRF, encrypts API key at rest, saves `CONFIGURED` connection, audits `CONNECTION_CREATED`. |
| `GET /api/v1/integrations/connections/{connection_id}` | Authenticated org user | Returns connection details, health, and last-test metadata (404 cross-tenant). |
| `PATCH /api/v1/integrations/connections/{connection_id}` | `integrations:configure` | Updates config and/or rotates encrypted credential (`CONNECTION_CREDENTIAL_ROTATED`). |
| `POST /api/v1/integrations/connections/{connection_id}/deactivate` | `integrations:configure` | Transitions connection to `DISABLED` and audits `CONNECTION_DEACTIVATED`. |
| `POST /api/v1/integrations/connections/{connection_id}/test` | `integrations:configure` | Executes real backend-to-backend probe (`/health`, `/openapi.json`, authenticated `/api/v1/metadata`) and updates lifecycle (`CONNECTED` / `CONNECTION_FAILED`). |
| `POST /api/v1/integrations/connections/test-draft` | `integrations:configure` | Tests unsaved wizard parameters server-side before saving, with audit logging. |

---

## 3. Security, SSRF Protection & Strict Non-Ingestion Boundary

- **SSRF Guard:** Trusted internal Docker Compose endpoints (`http://apex_erp_api:8101`, `http://apex_dms_api:8102`, `http://apex_qms_api:8103`, `http://apex_mail_api:8104`) are pinned per connector code (preventing cross-service bypass). Arbitrary `localhost`, `127.0.0.1`, `169.254.169.254`, private RFC1918/loopback/link-local IPs, embedded URL credentials, and DNS-rebinding targets are rejected with HTTP `422` (`SSRF_BLOCKED`). Redirects are disabled (`follow_redirects=False`) and timeouts are enforced (`connect=3s, read=5s`).
- **Real Test Connection Outcomes:** Returns structured outcomes (`SUCCESS`, `AUTHENTICATION_FAILED`, `TENANT_UNAUTHORIZED`, `SOURCE_UNAVAILABLE`, `INVALID_CONFIGURATION`, `UNSUPPORTED_API_VERSION`, `TIMEOUT`) without exposing credentials or raw internals.
- **Zero Business-Data Ingestion Verified:** Probes call ONLY `/health`, `/openapi.json`, and `/api/v1/metadata`. Automated tests assert zero rows added to `ingestion_events` or `purchase_orders`.
- **Source Providers Untouched:** Zero changes were required to `sources/apex_*`.

---

## 4. Automated Verification Results

1. **Backend Connection Management Suite (`backend/tests/test_connection_management_p1t3.py`):**
   - Command: `cd backend; .\.venv\Scripts\pytest.exe tests/test_connection_management_p1t3.py -v --tb=short`
   - Result: **4 passed, 0 failed** (`12.03s`) — verifies tenant-bound AEAD encryption/tamper rejection, SSRF blocking, RBAC (403 for non-configure roles), multi-tenant Org A vs Org B isolation, credential rotation, zero secret leakage in responses/legacy `/sources`/audit logs, real HTTP probe against live in-process `ApexERP` (`SUCCESS`, `AUTHENTICATION_FAILED`, `TENANT_UNAUTHORIZED`), and zero ingestion.
2. **Frontend Vitest, TypeScript & Production Build:**
   - `npm test` → **11 test files passed, 55 passed (55)** (`2.62s`, including [`connectionManagementApi.test.ts`](file:///c:/Users/Uday/Desktop/POC_December/src/services/__tests__/connectionManagementApi.test.ts)).
   - `npm run lint` (`tsc --noEmit`) → **0 errors**.
   - `npm run build` (`tsc -b && vite build`) → **succeeded in 10.13s**.

---

## 5. Known Limitations & Next Task

- **No Data Ingestion Yet (By Design):** Connections are verified and persisted, but pulling/normalizing business entities (`suppliers`, `purchase_orders`, `contracts`, `inspections`, `emails`) is intentionally deferred to **Phase 2, Task 1**.
- **Recommended Next Task:** **Phase 2, Task 1 — Controlled Pull-Based Source Adapters & Canonical Ingestion Pipeline** using the encrypted connections created here to pull from `/api/v1/sync/events` on connected Apex providers into SCC's existing `ingestion_events` → `worker.py` → `normalizer.py` pipeline.
