# Task 2D.3.7 — Frontend API Endpoint Harmonization & Integration Gateway Foundation Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Milestone:** Task 2D.3.7 — Phase 2 Frontend Modernization (Frontend-Only)  
**Date:** 2026-12-17  
**Branch:** `main` (uncommitted local working tree; **no commit or push performed**)  
**Scope:** Strictly frontend-only (zero backend Python, migration, model, RLS, or dependency changes)

---

## 1. Initial Frontend / Backend Connectivity Audit

Cross-referencing `src/services/` and `src/features/` against the **79** registered endpoints in `backend/app/api/v1/` confirmed:
- **6 mismatched / unwired endpoint groups** where a working FastAPI endpoint already existed under a different path or contract (`/integrations/connectors/{code}/sync` vs `/integrations/sources/{id}/sync-fixtures`, `/assurance/runs` vs `/assurance/evaluations`, `/assurance/cases/{id}/close` vs `/assurance/cases/{id}/transition`, `/assurance/cases/{id}/capas` vs `PATCH /assurance/cases/{id}/capa`, `/documents/ingestion-queue` vs `POST /documents`, and `getTasksInbox` duplicating `/workflows/approvals` instead of calling `/workflows/inbox`).
- **14 `emptyOnNotFound` call sites** across `src/services/` (11) and `DashboardPage.tsx` (3) silently converting HTTP `404` responses into empty arrays/objects.
- **Unwired Integration Gateway UI controls** for `POST /integrations/sources`, `POST /integrations/worker/process`, `POST /integrations/events/{id}/retry`, `GET /integrations/master-mappings`, and `POST /integrations/correlation-links/{id}/{verify,dispute}`.
- **Hardcoded fake supplier ID `'sup-002'`** in `DataMappingQualityTab.tsx` quarantine mapping, and `Reprocess` gated by `mapping:resolve_quarantine` instead of the backend's `integrations:sync`.

---

## 2. Authoritative API Connectivity Matrix

| Frontend Feature | Previous Frontend Endpoint | Actual Backend Endpoint | Status | Action Taken |
|---|---|---|---|---|
| Integrations — Sync | `POST /integrations/connectors/{code}/sync` | `POST /api/v1/integrations/sources/{source_id}/sync-fixtures` | Mismatched → **Fixed** | Re-wired in `rulesAndIntegrationsService.ts` + `EnterpriseIntegrationCatalogue.tsx` (passes UUID `conn.id`, labeled `Sync Fixture`) |
| Integrations — Sources / Batches / Health | `GET /integrations/sources`, `/batches`; raw `apiRequest` for `/health` | Same (`integrations.py`) | Working | Consolidated into typed `integrationsApi.ts`; populated `recordsSyncedLastRun` from latest batch; preserved real `s.isSimulated` |
| Integrations — Register Source | *(None)* | `POST /api/v1/integrations/sources` | Unwired → **Wired** | Added RBAC-gated (`integrations:configure`) dialog in `DataSourcesIntegrationsTab.tsx` |
| Integrations — Worker Queue | *(None)* | `POST /api/v1/integrations/worker/process` | Unwired → **Wired** | Added RBAC-gated (`integrations:sync`) `Process Worker Queue` button in `DataSourcesIntegrationsTab.tsx` & `EventMonitoringPage.tsx` |
| Integrations — Checkpoints | *(None)* | `GET /api/v1/integrations/sources/{id}/checkpoints` | Unwired → **Client wired** | Added `integrationsApi.listCheckpoints` |
| Data Mapping — Master Mappings | *(None)* | `GET/POST /api/v1/integrations/master-mappings` | Unwired → **Wired** | Added `listMasterMappings`/`createMasterMapping`; rendered live table in `DataMappingQualityTab.tsx` |
| Data Mapping — Quarantine | `GET /integrations/quarantine`, `POST .../resolve`, `POST .../replay` | Same | Working (had hardcoded `'sup-002'`) | Replaced `'sup-002'` with live supplier picker dialog (`supplierService.list()`); gated `Reprocess` with `integrations:sync`; preserved `sourceEntityType` |
| Data Mapping — Field Mappings / Versions | Hardcoded `[]` | *(None)* | Missing backend | Documented honestly in Section 11 |
| Event Monitoring | `GET /integrations/events` (read-only) | `GET /events`, `GET /events/{id}`, `POST /events/{id}/retry` | Partially wired → **Wired** | Migrated to `integrationsApi`; added `Retry` button (`integrations:sync`) on non-`PROCESSED` events + `Process Queue` button |
| Evidence Correlation | `GET /integrations/correlation-links` (read-only) | `GET/POST /correlation-links`, `.../verify`, `.../dispute`, `.../integrity-check` | Partially wired → **Wired** | Migrated to `integrationsApi` + `goodsAssuranceApi`; added `Verify` (`case:verify_evidence`) & `Dispute` buttons + links to `/goods-assurance` |
| Goods Assurance | Migrated in 2D.3.6 (`/assurance/*`) | 11 endpoints in `assurance.py` | Working | Verified intact; `assuranceEngineService.listRuns` re-wired from `GET /assurance/runs` to `GET /assurance/evaluations` |
| Services Assurance | Migrated in 2D.3.1–3.2 (`/assurance/services/*`) | 11 endpoints in `services_assurance.py` | Working | Verified intact |
| Cases — Verified Closure | `POST /assurance/cases/{id}/close` | `POST /api/v1/assurance/cases/{case_id}/transition` | Mismatched → **Fixed** | Re-wired `executeVerifiedClosure` to send `{ targetState: 'CLOSED', reason }` |
| Cases — CAPA | `POST/PATCH /assurance/cases/{id}/capas*` | `PATCH /api/v1/assurance/cases/{case_id}/capa` (`{ capaCompleted: bool }`) | Different contract | Added `assuranceService.setCaseCapaCompleted` for the real boolean endpoint; multi-item CAPA checklist remains a documented backend gap |
| Cases — AI / Timeline / Clarifications | `.../ai-investigation(e)`, `.../timeline/{id}`, `.../clarifications` | *(None)* | Missing backend | Removed `emptyOnNotFound` on `getAiInvestigation`; handled `404` explicitly in `AssuranceCaseDetailPage.tsx` (re-throws non-404 errors) |
| Documents — Metadata & Versions | `GET /documents`, `GET /documents/{id}/versions` | Same + `POST /api/v1/documents` | Working + unwired POST | Removed `emptyOnNotFound` from `getDocumentVersions`; added `governanceService.registerDocument` (`POST /documents`) |
| Documents — Ingestion Queue & Excel | `/documents/ingestion-queue*`, `/documents/excel-import` | *(None)* | Missing backend | Removed `emptyOnNotFound` so `404` surfaces honestly instead of pretending queue is empty |
| Workflows — Inbox | Duplicated `GET /workflows/approvals` + `tasks: []` | `GET /api/v1/workflows/inbox` | Mismatched → **Fixed** | `governanceService.getTasksInbox` now calls `GET /workflows/inbox` directly |
| Workflows — Tasks / Delegations | `PATCH /workflows/tasks/{id}`, `POST /workflows/delegations` | *(None)* | Missing backend | Documented in Section 11 |
| Audit Trail | `GET /audit-trail` | Same | Working | No change needed |

---

## 3. Incorrect Endpoint Corrections Summary

1. `rulesAndIntegrationsService.triggerLiveConnectorSync(sourceId, scenario)` → `POST /api/v1/integrations/sources/{sourceId}/sync-fixtures` (via `integrationsApi.syncFixtures`).
2. `assuranceEngineService.listRuns()` → `GET /api/v1/assurance/evaluations` (via `goodsAssuranceApi.listEvaluations`, keeping `calculatedExposureUsd: 0` with comment instead of parsing `DecimalString` via float).
3. `assuranceEngineService.executeVerifiedClosure(caseId, actorName)` → `POST /api/v1/assurance/cases/{caseId}/transition` with `{ targetState: 'CLOSED', reason }`.
4. `governanceService.getTasksInbox()` → `GET /api/v1/workflows/inbox`.
5. `assuranceService.setCaseCapaCompleted(caseId, capaCompleted)` → `PATCH /api/v1/assurance/cases/{caseId}/capa`.
6. `governanceService.registerDocument(payload)` → `POST /api/v1/documents`.

---

## 4. `emptyOnNotFound` Audit & Replacements (`14` Call Sites → `0` Remaining)

Kept `emptyOnNotFound` exported in [apiClient.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/apiClient.ts#L346-L365) with `@deprecated` JSDoc so external callers do not break, and removed **all 14** call sites (enforced by static test in `integrationsApi.test.ts`):

- `DashboardPage.tsx` (3): `/integrations/health`, `/integrations/events`, `/assurance/evaluations` — all exist; now called directly.
- `governanceService.ts` (1): `/documents/{id}/versions` — exists; now called directly.
- `enterpriseService.ts` (1): `/admin/organizations` — exists; now called directly.
- `assuranceEngineService.ts` (2): `listRuns` (re-wired to `/assurance/evaluations`), `getAiInvestigation` (throws `404`; `AssuranceCaseDetailPage.tsx` catches specifically `status === 404` into `aiReport: null` while re-throwing `401/403/5xx/network`).
- `assuranceService.ts` (4): `getGoodsAssurance`, `getServicesAssurance`, `listExceptions`, `getExceptionTriageQueue` — now throw real `ApiError` (`OnDemandInvestigationDialog.tsx` isolates the two legacy GETs so live suppliers/contracts still load).
- `ingestionService.ts` (1): `listQueue` — now surfaces `404` honestly.
- `reconciliationService.ts` (2): `listGoodsReconciliations`, `listServiceReconciliations` — now surface `404` honestly.

---

## 5. Integration Gateway UI Changes

- **Gateway Actions Bar & Source Registration** ([DataSourcesIntegrationsTab.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/settings/components/DataSourcesIntegrationsTab.tsx)): Displays live `runtimeMode`, `sourceCount`, and `openQuarantineCount` from `GET /integrations/health`; adds `Process Worker Queue` (`integrations:sync`) and `Register Source System` dialog (`integrations:configure` → `POST /integrations/sources`).
- **Sync Fixture Button** ([EnterpriseIntegrationCatalogue.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/settings/components/EnterpriseIntegrationCatalogue.tsx)): Renamed `Test Live Sync` → `Sync Fixture`, passes UUID `conn.id`, displays batch counters on success, and calls `onUpdated()`.
- **Master Mappings & Quarantine Supplier Picker** ([DataMappingQualityTab.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/settings/components/DataMappingQualityTab.tsx)): Renders live `Canonical External Master Mappings` table, replaces hardcoded `'sup-002'` with a supplier picker dialog populated from `supplierService.list()`, and gates `Reprocess` with `integrations:sync`.
- **Event Retry & Queue Processing** ([EventMonitoringPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/event-monitoring/EventMonitoringPage.tsx)): Migrated to `integrationsApi`; adds `Process Queue` header button and `Retry` action on non-`PROCESSED` events (`integrations:sync`).
- **Correlation Verify / Dispute** ([EvidenceCorrelationPage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/evidence-correlation/EvidenceCorrelationPage.tsx)): Migrated to `integrationsApi` + `goodsAssuranceApi`; adds `Verify` (`case:verify_evidence`) and `Dispute` (min 5-char reason) actions on `UNVERIFIED` links, and links evaluation run codes to `/goods-assurance`.

---

## 6. TypeScript Contracts & API Client

- Created [src/types/integrations.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/integrations.ts) (mirrors all serializers & request schemas in `integrations.py` and `schemas.py`, including all 18 `SUPPORTED_INGESTION_ENTITY_TYPES` and `DecimalString` for `confidenceScore`).
- Created [src/services/integrationsApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/integrationsApi.ts) (all 24 endpoints via `apiRequest`, in-flight `POST` coalescing for `createSource`, `ingestEvent`, `retryEvent`, `syncFixtures`, `processWorkerQueue`, `replayQuarantine`, `normalizeIntegrationsError`, zero `emptyOnNotFound`, zero `localStorage`).
- Updated `DataSourceConnector.isSimulated` from literal `true` to `boolean` in [src/types/extensions.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/extensions.ts).

---

## 7. RBAC & Tenant-Scope Behavior

- All actions reuse existing permissions: `integrations:configure` (Register Source), `integrations:sync` (Sync Fixture, Process Worker Queue, Retry Event, Replay Quarantine), `mapping:resolve_quarantine` (Map/Suppress Quarantine), `case:verify_evidence` (Verify Correlation Link).
- Tenant scope remains strictly bound to the authenticated JWT on FastAPI with PostgreSQL transaction-local RLS (Task 2D.3.4).

---

## 8. Automated Test Results (`task-3201`)

Command: `npm test -- --run` (Vitest `5.1.2`):
- **8 test files passed (8), 46 tests passed (46), 0 failed** in `1.98s`.
- Added [src/services/__tests__/integrationsApi.test.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/__tests__/integrationsApi.test.ts) (**5 tests**): endpoint constants, in-flight `syncFixtures` coalescing, harmonized service routing (`sync-fixtures`, `transition`, `workflows/inbox`, `capa`, `POST /documents`), 404 non-swallowing + `401/403/404/409/422/503/504` error normalization, and static guards (`0` `emptyOnNotFound(` calls in `services/`/`features/`, `0` `sup-002`, `0` `localStorage` in migrated files).

---

## 9. TypeScript & Production Build Results (`task-3201`)

- `npm run lint` (`tsc --noEmit`): **0 errors**.
- `npm run build` (`tsc -b && vite build`): **PASSED in `7.97s`** (`2248 modules transformed`, `dist/assets/index-CBmgRM5H.js 1,658.65 kB`).

---

## 10. Browser Verification Results

Executed via built-in browser subagent (`092495be-f4c6-44b4-b2ec-f75e092ceb94`) against `http://127.0.0.1:5173` backed by `http://127.0.0.1:8001` (host-verified via `BROWSER_HOST_FACTS`: `visited_origins: http://127.0.0.1:5173`, `blocked_origins: none`). **Zero fake records created in dev DB.**

- **Host-verified screenshot:** [final_step_24.png](file:///C:/Users/Uday/.gemini/antigravity/brain/3892b3f7-dfcb-485c-8a0b-7e7355600577/browser_evidence/092495be-f4c6-44b4-b2ec-f75e092ceb94/final_step_24.png) (Compliance Auditor unauthorized state on `/settings?tab=integrations`).
- **Verified:**
  1. Dashboard (`/`) loaded with `200 OK` on `/integrations/health`, `/integrations/events?limit=6`, `/assurance/evaluations?limit=50`.
  2. Integrations & Sources (`/settings?tab=integrations`): Gateway Actions Bar showed `Runtime: POSTGRESQL_DURABLE_WORKER • Sources: 1 • Open Quarantine: 0`; `MAXIMO-CMMS-LIVE` displayed `Sync Fixture`; zero calls to `/assurance/runs` or `/integrations/connectors/.../sync`; `Register Source System` dialog opened with all 5 fields and closed via `Cancel`.
  3. Data Mapping (`/settings?tab=mapping`): Quarantine (`200 OK`, `0` records) and `Canonical External Master Mappings (2)` (`CONTRACT` `SLA-CNC-2026`, `SERVICE_CODE` `MX-ACT-CNC-PM`, both Verified).
  4. Event Monitoring (`/event-monitoring`): Rendered `14` events (`14` Processed); clicking `Process Queue` sent `POST /api/v1/integrations/worker/process` (`200 OK`, `claimedCount: 0`) and displayed the toast.
  5. Evidence Correlation (`/evidence-correlation`): `200 OK` on `/integrations/correlation-links` and `/assurance/evaluations?limit=50` (0 rows rendered empty-state cards).
  6. Goods Assurance (`0` evaluations) & Services Assurance (`2` evaluations) loaded cleanly with `200 OK`.
  7. Compliance Auditor (`m.klein@apex-manufacturing.com`) on `/settings?tab=integrations`: `Permission Restricted` banner visible; `Register Source System`, `Process Worker Queue`, and `Sync Fixture` buttons all `disabled`.
  8. **Console errors:** `0`. **HTTP 4xx/5xx:** `0`. (Transient StrictMode `net::ERR_ABORTED` on initial double-mount paired with `200 OK`.)
- **Not visually observed (0 rows in dev DB):** `Actions` column on populated correlation links table and `Retry` button on a non-`PROCESSED` event (covered by TypeScript and `integrationsApi.test.ts`). Also did not submit `Register Source System` or `Sync Fixture` to avoid mutating the dev DB.

---

## 11. Remaining Backend Capability Gaps

- No `POST /contracts/{id}/extract-clauses`, `/documents/ingestion-queue*`, or `/documents/excel-import`.
- No `GET/PATCH /assurance/exceptions*`, `POST /assurance/investigations/run`, or `POST /assurance/runs/{id}/open-case`.
- No multi-item CAPA checklist (`POST/PATCH /assurance/cases/{id}/capas*`), timeline stage updates, AI investigation, or supplier clarification endpoints.
- No `PATCH /workflows/tasks/{id}`, `POST /workflows/delegations`, `PATCH /compliance/rules/{id}`, `PATCH /integrations/mappings/{id}`, or `POST /integrations/emails/{id}/ingest`.
- No `fieldMappings` or `versions` backend endpoints (only `ExternalMasterMapping` exists).
- No `SUPPLIER` or `CONTRACT` upsert types in `SUPPORTED_ENTITY_TYPES` (scheduled for Phase 3).

---

## 12. Protected-Scope & Git Safety Confirmations

- **Protected scope untouched:** Zero backend Python files, Alembic migrations, PostgreSQL models, RLS policies, Goods/Services engines, `money.py`, `governance.py`, simulator business logic, or `package.json` dependencies were modified. No n8n, MCP, LangGraph, Redis, or Celery were introduced.
- **Git safety:** **No `git commit`, `git push`, branch switch, reset, or discard was performed.**
