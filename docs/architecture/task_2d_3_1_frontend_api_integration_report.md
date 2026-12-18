# Task 2D.3.1 — Services Assurance Frontend API Integration & TypeScript Contracts
## Implementation Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-17  
**Branch:** `main` (unchanged)  
**Status:** Implemented & locally verified — **no commits or pushes performed; stopped for review prior to Task 2D.3.2**

---

## 1. Initial Repository Audit

- **Frontend Stack (`package.json`):** React `19.1.0`, TypeScript `~5.8.3`, Vite `6.3.5` (`6.4.6` resolved), Tailwind CSS `4.1.7`, React Router `7.6.1`, TanStack Table `8.21.3`, Recharts `2.15.3`, Zod `3.25.28`, React Hook Form `7.56.4`, Vitest `5.1.2`.
- **Scripts:** `test` (`vitest run`), `lint` (`tsc --noEmit`), `build` (`tsc -b && vite build`).
- **Routing (`src/app/router.tsx`):** `services-assurance` maps to `src/features/services-assurance/ServicesAssurancePage.tsx`.
- **Test Setup (`vitest.config.ts`, `src/test/setup.ts`):** Node environment (`environment: 'node'`), `@` alias to `./src`, includes `src/**/*.test.ts`. `setup.ts` provides an in-memory `window.localStorage` (note: `window.setTimeout`, `clearTimeout`, and `dispatchEvent` are bound inside our test suite's `beforeEach` without mutating `setup.ts`).
- **Existing Services Assurance UI:**
  - `src/features/services-assurance/ServicesAssurancePage.tsx` (Work Orders Ledger tab + `ServicesReconciliationWorkspace` tab).
  - `src/features/services-assurance/components/ServicesReconciliationWorkspace.tsx`.
  - Both currently remain untouched in Task 2D.3.1; their legacy endpoint/mock dependencies are documented in Section 11.

---

## 2. Existing API Client and Authentication Architecture

- **HTTP Client (`src/services/apiClient.ts`):**
  - `DEFAULT_LIVE_API_BASE_URL = 'http://127.0.0.1:8001/api/v1'`, configurable via `localStorage` key `scc_backend_connection_v2` (`useMockData` is hardcoded to `false`).
  - `apiRequest<T>(endpoint, options)` wraps native `fetch` with a 12-second `AbortController` timeout, forwards external `AbortSignal`, builds query strings (omitting `undefined`, `''`, and `'ALL'`), attaches `Authorization: Bearer <token>`, and auto-generates an `Idempotency-Key` header on `POST`.
  - Unwraps `{ data, meta }` (`ApiResponse<T>`) matching FastAPI's `make_response(...)` in `backend/app/core/schemas.py`.
  - On HTTP `401`, clears `scc_fastapi_auth_session_v1` and dispatches `window.dispatchEvent(new Event('scc:auth-expired'))`.
  - Throws `ApiError` (`message`, `status`, `code`, `endpoint`, `details`) on non-2xx responses, `504 NETWORK_TIMEOUT` on `AbortError`, and `503 BACKEND_UNREACHABLE` on network errors.
- **Auth & Tenant Context (`src/components/shared/AuthRoleProvider.tsx`):**
  - Stores JWT session returned by `POST /api/v1/auth/login` (`accessToken`, `user.organizationId`, `user.role`, `user.permissions`).
  - Listens for `scc:auth-expired` to return the user to `LiveLoginGate`.
  - Tenant isolation (`organization_id`) is bound server-side to the JWT in FastAPI (no spoofable tenant header).
- **Reused Directly:** `servicesAssuranceApi.ts` calls `apiRequest` exclusively — no second auth mechanism and no `emptyOnNotFound` 404 swallowing.

---

## 3. Backend-to-Frontend Schema Comparison

Verified line-by-line against `backend/app/api/v1/services_assurance.py`, `backend/app/modules/assurance/services/schemas.py`, `backend/app/modules/assurance/services/rule_registry.py`, `backend/app/modules/assurance/models.py`, and `backend/app/main.py`:

| Aspect | Backend (`FastAPI`) | Frontend Contract (`src/types/servicesAssurance.ts`) | Match? |
|---|---|---|---|
| Envelope | `{ data, meta: { requestId, timestamp, source } }` | `ApiResponse<T>` (`src/types/api.ts`) | Exact |
| Field casing | `camelCase` JSON | `camelCase` TypeScript interfaces | Exact |
| Decimal fields | Fixed-precision `str` (e.g. `"33.3333"`, `"12345678901234.5678"`) | `DecimalString` (`string`) | Exact |
| Nullable UUIDs/dates/decimals | `None` → JSON `null` | Explicit `\| null` on every nullable field | Exact |
| Evaluation scopes | `SERVICE_WORK_ORDER`, `SERVICE_ENTRY_SHEET`, `SERVICE_INVOICE`, `SERVICE_PERIOD` | `ServiceEvaluationScope` | Exact |
| Overall outcomes | `COMPLIANT`, `POTENTIAL_DISCREPANCY`, `REVIEW_REQUIRED`, `INSUFFICIENT_EVIDENCE` | `ServiceOverallOutcome` | Exact |
| Evidence states | `VERIFIED`, `UNVERIFIED`, `MISSING`, `CONTRADICTORY`, `UNRESOLVED_MAPPING`, `INVALID` | `ServiceEvidenceState` | Exact |
| Finding statuses | `PASS`, `FAIL`, `WARNING`, `REVIEW_REQUIRED`, `INSUFFICIENT_EVIDENCE` | `ServiceRuleStatus` | Exact |
| F1 fulfillment statuses | 7 enum strings (`FULFILLED` .. `MISSING_CONTRACTUAL_DEADLINE`) | `ServiceFulfillmentStatus` | Exact |
| F3 reopen policy | `CONTINUOUS`, `CUMULATIVE_ACTIVE`, `MISSING_OR_AMBIGUOUS`, `null` | `SlaReopenPolicyApplied \| null` | Exact |
| F4 payment allocation basis | `DIRECT_SERVICE_INVOICE`, `EXPLICIT_LINE_LEVEL`, `PROPORTIONAL_ESTIMATED`, `UNRESOLVED_ALLOCATION` | `PaymentAllocationBasis` | Exact |
| Exposure breakdown | 28 fields (currency + 14 core + R1 split fields) | `ServiceExposureBreakdown` | Exact |
| Pagination (`GET /evaluations`) | `{ items, total, limit, offset }` inside `data` | `ServicesAssurancePaginatedResponse<T>` | Exact (see §10) |
| Error envelope | `{ error: { code, message, status, endpoint, requestId, details }, detail, code, endpoint, details }` | `ServicesAssuranceApiErrorResponse` | Exact (see §10) |

---

## 4. Files Created

1. `src/types/servicesAssurance.ts` — complete decimal-safe TypeScript contracts for all Services Assurance requests, responses, enums, pagination, error envelopes, and `AsyncRequestState<T>`.
2. `src/services/servicesAssuranceApi.ts` — typed API client wrapping `apiRequest` for all 11 endpoints, centralized `SERVICES_ASSURANCE_ENDPOINTS`, in-flight duplicate POST coalescing, and `normalizeServicesAssuranceError`.
3. `src/services/__tests__/servicesAssuranceApi.test.ts` — focused Vitest suite verifying all 11 endpoints, error handling, decimal string preservation, and duplicate submission handling.
4. `docs/architecture/task_2d_3_1_frontend_api_integration_report.md` — this report.

---

## 5. Files Modified

**None.** Zero existing frontend or backend files were modified in Task 2D.3.1.

---

## 6. API Functions Implemented (`src/services/servicesAssuranceApi.ts`)

| Function | `servicesAssuranceApi` Method | HTTP Method & Path |
|---|---|---|
| `listServiceRules` | `listRules(params?, options?)` | `GET /api/v1/assurance/services/rules` (`?category=`) |
| `evaluateWorkOrder` | `evaluateWorkOrder(workOrderId, payload?, options?)` | `POST /api/v1/assurance/services/evaluate/work-orders/{work_order_id}` |
| `evaluateEntrySheet` | `evaluateEntrySheet(entrySheetId, payload?, options?)` | `POST /api/v1/assurance/services/evaluate/entry-sheets/{entry_sheet_id}` |
| `evaluateServiceInvoice` | `evaluateInvoice(invoiceId, payload?, options?)` | `POST /api/v1/assurance/services/evaluate/invoices/{invoice_id}` |
| `listServiceEvaluations` | `listEvaluations(params?, options?)` | `GET /api/v1/assurance/services/evaluations` (`work_order_id`, `service_entry_sheet_id`, `invoice_id`, `evaluation_scope`, `limit`, `offset`) |
| `getServiceEvaluation` | `getEvaluation(evaluationId, options?)` | `GET /api/v1/assurance/services/evaluations/{evaluation_id}` |
| `getServiceEvaluationFindings` | `getEvaluationFindings(evaluationId, params?, options?)` | `GET /api/v1/assurance/services/evaluations/{evaluation_id}/findings` (`?status=`) |
| `getServiceEvaluationExposure` | `getEvaluationExposure(evaluationId, options?)` | `GET /api/v1/assurance/services/evaluations/{evaluation_id}/exposure` |
| `getServiceEvaluationSla` | `getEvaluationSla(evaluationId, options?)` | `GET /api/v1/assurance/services/evaluations/{evaluation_id}/sla` |
| `getServiceEvaluationTrace` | `getEvaluationTrace(evaluationId, options?)` | `GET /api/v1/assurance/services/evaluations/{evaluation_id}/trace` |
| `getServiceEvaluationEvidence` | `getEvaluationEvidence(evaluationId, options?)` | `GET /api/v1/assurance/services/evaluations/{evaluation_id}/evidence` |
| `normalizeServicesAssuranceError` | `normalizeError(err)` | Maps `400/401/403/404/409/422/503/504/5xx` into `NormalizedServicesAssuranceError` |

**Duplicate Submission Protection:** `evaluateWorkOrder`, `evaluateEntrySheet`, and `evaluateInvoice` coalesce identical concurrent in-flight POSTs keyed by `endpoint|ruleVersion|forceNewRun|idempotencyKey` (opt-out via `{ deduplicateInFlight: false }`). Entries are removed in `finally` so subsequent calls always hit the backend.

---

## 7. TypeScript Contracts (`src/types/servicesAssurance.ts`)

Defines: `DecimalString`, `UuidString`, `IsoDateString`, `IsoDateTimeString`, `ServiceEvaluationScope`, `ServiceOverallOutcome`, `ServiceEvidenceState`, `ServiceRuleCategory`, `ServiceRuleSeverity`, `ServiceRuleStatus`, `ServiceFindingCategory`, `ServiceFulfillmentStatus`, `ServiceRateResolutionStatus`, `ServiceRateBasis`, `SlaBreachStatus`, `SlaReopenPolicyApplied`, `PaymentAllocationBasis`, `EvaluateServiceAssuranceRequest`, `ListServiceRulesParams`, `ListServiceEvaluationsParams`, `ListServiceFindingsParams`, `ServicesAssurancePaginatedResponse<T>`, `ServicesAssuranceApiErrorResponse`, `ServicesAssuranceErrorKind`, `NormalizedServicesAssuranceError`, `AsyncRequestState<T>`, `ServiceEvidenceRef`, `ServiceEvidenceItem`, `ServiceCalculationTraceEntry`, `ServiceUnresolvedCondition`, `ServiceRuleDefinition`, `ServiceRuleEvaluationResult`, `ServiceRuleFinding`, `ServiceLineAcceptance`, `ServiceMilestoneDetail`, `ServiceDeliverySummary`, `ServiceRateResolution`, `SlaReopenInterval`, `SlaMeasurementResult`, `ServiceSlaCreditEligibility`, `MixedInvoiceAllocation`, `ServiceInvoiceLineEvaluation`, `ServiceInvoiceEvaluation`, `ServicePaymentAllocationEntry`, `ServicePaymentReconciliationSummary`, `ServiceExposureBreakdown`, `ServiceEvaluationSummary`, `ServiceEvaluationHistoryItem`, `ServiceEvaluationResponse`, `ServiceEvaluationExposureResponse`, `ServiceEvaluationSlaResponse`, `ServiceEvaluationTraceResponse`, `ServiceEvaluationEvidenceResponse`.

---

## 8. Test Coverage (`src/services/__tests__/servicesAssuranceApi.test.ts`)

1. `retrieves rules and forwards category filter while omitting ALL` — `GET /rules`, JWT `Authorization` header, `category` query, `ALL` omitted.
2. `evaluates work order, entry sheet, and invoice with POST body and Idempotency-Key` — all 3 `POST /evaluate/*` endpoints, `ruleVersion`/`forceNewRun` payload, auto & custom `Idempotency-Key`.
3. `lists evaluations with limit/offset pagination and filter query params` — `work_order_id`, `evaluation_scope`, `limit`, `offset=0` preserved, `total` returned.
4. `retrieves evaluation detail, findings, exposure, sla, trace, and evidence` — all 6 `GET /evaluations/{id}*` endpoints and `?status=FAIL`.
5. `preserves high-precision decimal strings verbatim without floating-point coercion` — verifies `"12345678901234.5678"`, `"0.1000"`, `"33.3333"`, `"250.0005"` remain `string`.
6. `handles 401, 403, 404, 409, 422, and network failures without mock fallback` — 401 session clear + `scc:auth-expired`, 403 `FORBIDDEN`, 404 `NOT_FOUND` (not swallowed), 409 `CONFLICT`, 422 `VALIDATION_ERROR` with `details`, `BACKEND_UNREACHABLE` (no token leak), `NETWORK_TIMEOUT` (`AbortError`).
7. `coalesces identical concurrent in-flight evaluation submissions and allows subsequent/distinct calls` — concurrent coalescing, distinct `forceNewRun` separation, post-settlement fresh request, `deduplicateInFlight: false`.

---

## 9. Exact Test Results

- `npm test -- --run` (Vitest): **`27 passed, 0 failed`** (`4` test files, `992ms`):
  - `src/services/__tests__/servicesAssuranceApi.test.ts`: **7 passed** (`27ms`)
  - `src/domain/__tests__/evidenceCorrelationEngine.test.ts`: **10 passed** (`99ms`)
  - `src/integrations/__tests__/sccSourceAdapter.test.ts`: **5 passed** (`195ms`)
  - `src/domain/__tests__/moneyMath.test.ts`: **5 passed** (`8ms`)
- `npm run lint` (`tsc --noEmit`): **0 errors** (exit code `0`)
- `npm run build` (`tsc -b && vite build`): **PASSED** in `7.44s` (`2243 modules transformed`)

---

## 10. Known API Mismatches (Documented Only — Backend Untouched)

1. **Pagination shape (`limit`/`offset` vs `page`/`pageSize`):** `src/types/api.ts`'s generic `PaginatedResponse<T>` expects `{ items, total, page, pageSize, meta }`, while `GET /api/v1/assurance/services/evaluations` returns `ApiResponse<{ items, total, limit, offset }>`. Modeled accurately via `ServicesAssurancePaginatedResponse<T>`.
2. **Error `requestId` not copied onto `ApiError`:** `backend/app/main.py` returns `error.requestId`, whereas `apiClient.ts` only reads top-level `detail`, `code`, and `details` into `ApiError`. (`apiClient.ts` was left untouched; `requestId` is documented in `ServicesAssuranceApiErrorResponse`.)
3. **Duplicate alias keys in `GET /rules`:** `ServiceRuleDefinition.to_dict()` emits both `name`/`ruleName`, `category`/`ruleFamily`, and `severity`/`defaultSeverity`. All are typed verbatim.
4. **Findings shape difference (`/findings` vs `ruleResults`):** `GET /evaluations/{id}/findings` reads `AssuranceCheck` rows (includes `id`, omits `ruleName`, `ruleFamily`, `findingCategory`), while `GET /evaluations/{id}` returns `result_payload.ruleResults` (includes `ruleName`, `ruleFamily`, `findingCategory`, omits `id`). Modeled distinctly as `ServiceRuleFinding` and `ServiceRuleEvaluationResult`.
5. **`Idempotency-Key` ignored by Services `POST /evaluate/*`:** `apiClient.ts` automatically sends `Idempotency-Key` on `POST`, while Services Assurance relies on `evidence_fingerprint` + `pg_advisory_xact_lock` for repeatability.
6. **Fallback summary on `GET /evaluations/{id}`:** Backend returns `run.result_payload or _ser_service_run_summary(run)`. All evaluations created by the 2D.2b engine populate `result_payload`; if a legacy run ever lacked `result_payload`, sub-fields like `delivery` would be absent.
7. **Missing list endpoints for raw canonical Work Orders / Entry Sheets / Service Invoices:** The 11 endpoints under `/api/v1/assurance/services` evaluate by ID (`work_order_id`, `entry_sheet_id`, `invoice_id`) and list `evaluations` / `rules`. In Task 2D.3.2, selecting a work order from a dropdown will require either an existing list endpoint (e.g. `GET /api/v1/services/work-orders` — not yet implemented) or manual UUID entry / linking from evaluation history.

---

## 11. Remaining Mock-Data & Legacy Dependencies (Replacement Plan for Task 2D.3.2)

- `src/features/services-assurance/ServicesAssurancePage.tsx` calls `assuranceService.getServicesAssurance()` → `GET /assurance/services` (does not exist on FastAPI; returns 404 swallowed to `[]` by `emptyOnNotFound`) and computes client-side float KPIs via `computeServicesAssuranceSummary()`.
  - **2D.3.2 Plan:** Replace with `servicesAssuranceApi.listEvaluations`, `getEvaluation`, and `evaluateWorkOrder`/`evaluateEntrySheet`/`evaluateInvoice`, rendering backend-authoritative `DecimalString` values directly without browser float math.
- `src/features/services-assurance/components/ServicesReconciliationWorkspace.tsx` calls `reconciliationService.listServiceReconciliations()` → `GET /reconciliation/services` (does not exist on FastAPI; returns 404 swallowed to `[]` by `emptyOnNotFound`).
  - **2D.3.2 Plan:** Replace with an evaluation-driven workspace consuming `delivery`, `rateResolutions`, `invoiceEvaluations`, `mixedInvoiceAllocations`, `slaMeasurements`, `paymentReconciliation`, and `exposure` from `servicesAssuranceApi`.
- `src/services/assuranceService.ts` (`getServicesAssurance`) and `src/services/reconciliationService.ts` (`listServiceReconciliations`) were intentionally left untouched in Task 2D.3.1 so nothing breaks prematurely.

---

## 12. Goods Assurance Unchanged Confirmation

**Confirmed:** Neither the Goods Assurance backend (`backend/app/modules/assurance/*.py`, `backend/app/api/v1/assurance.py`, 20 Goods rules) nor the Goods Assurance frontend (`src/features/goods-assurance/`, `assuranceService.getGoodsAssurance`, `reconciliationService.listGoodsReconciliations`) was modified.

---

## 13. Git Commit & Push Confirmation

**Confirmed:** No `git commit`, `git push`, branch switch, reset, or discard was performed. All changes remain local in the working tree awaiting your review before starting Task 2D.3.2.
