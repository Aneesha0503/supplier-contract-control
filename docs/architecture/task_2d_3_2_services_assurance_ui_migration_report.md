# Task 2D.3.2 — Services Assurance UI Migration to Backend-Authoritative Data
## Implementation Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-17  
**Branch:** `main` (unchanged)  
**Status:** Implemented & locally verified — **no commits or pushes performed; stopped for review prior to Task 2D.3.3**

---

## 1. Initial Audit Findings

- `src/features/services-assurance/ServicesAssurancePage.tsx` previously called `assuranceService.getServicesAssurance()` → nonexistent `GET /api/v1/assurance/services` (404 silently swallowed to `[]` by `emptyOnNotFound`) and aggregated `MaintenanceWorkOrder` float USD values client-side via `computeServicesAssuranceSummary()`.
- `src/features/services-assurance/components/ServicesReconciliationWorkspace.tsx` previously called `reconciliationService.listServiceReconciliations()` → nonexistent `GET /api/v1/reconciliation/services` (404 silently swallowed to `[]` by `emptyOnNotFound`) and rendered legacy `ServiceReconciliationRow` records.
- Audited all `@router.(get|post)` routes across `backend/app/api/v1/*.py`: confirmed there are **no** raw canonical Work Order, Service Entry Sheet, or Service Invoice listing endpoints yet — only the 11 `/api/v1/assurance/services/*` endpoints implemented in Task 2D.2b and integrated in Task 2D.3.1.
- Existing UI primitives reused: `PageHeader`, `KpiCard`, `DataTable`, `FilterBar`, `LoadingState`, `EmptyState`, `ErrorState`, `PermissionNotice`, `Badge`, `Button`, `Card`, `Dialog`, `Input`, `Label`, `Select`, `Tabs`, `Table`, `useAsyncData`, and `useAuthRole`.

---

## 2. Files Created and Modified

### Created
1. `src/features/services-assurance/utils/decimalDisplay.ts` — string-only `DecimalString` formatters and sign/zero checks (zero `parseFloat`, zero `Number()`, zero JS financial arithmetic), UUID validator, badge/label mappers, `nextRecommendedAction`, `extractKnownRecordIds`, and `dispatchServiceEvaluation`.
2. `src/features/services-assurance/components/RunServiceEvaluationDialog.tsx` — RBAC-gated dialog to evaluate a Work Order, Service Entry Sheet, or Service/Mixed Invoice by validated UUID (or recent evaluation-history quick-pick), reusing in-flight coalescing from `servicesAssuranceApi`.
3. `src/features/services-assurance/__tests__/servicesAssuranceUi.test.ts` — focused Vitest suite covering rendered loading/empty/error/data states, confirmed vs estimated payment distinction, exact `DecimalString` preservation, UUID validation, duplicate submission coalescing, history refresh, and static source checks.
4. `docs/architecture/task_2d_3_2_services_assurance_ui_migration_report.md` — this report.

### Modified
1. `src/features/services-assurance/ServicesAssurancePage.tsx` — migrated to `servicesAssuranceApi.listEvaluations()` and `servicesAssuranceApi.getEvaluation()`, with server-side `limit`/`offset` pagination, scope filtering, `Refresh` & `Run Evaluation` actions, backend-authoritative KPI cards, and zero client-side financial aggregation.
2. `src/features/services-assurance/components/ServicesReconciliationWorkspace.tsx` — migrated to display persisted `ServiceEvaluationResponse` snapshots across 7 structured sub-tabs (Exposure & Payments, Delivery & Acceptance, Rates, Invoices, SLA, Findings, Evidence & Trace).

> **Untouched:** All backend files, migrations `0001`–`0005`, Goods Assurance (backend & frontend), `money.py`, `governance.py`, `package.json`, `apiClient.ts`, `assuranceService.ts`, and `reconciliationService.ts`.

---

## 3. Legacy Dependencies Removed from Migrated Screens

- Removed `assuranceService.getServicesAssurance()` from `ServicesAssurancePage.tsx`.
- Removed `reconciliationService.listServiceReconciliations()` from `ServicesReconciliationWorkspace.tsx`.
- Removed `computeServicesAssuranceSummary()` and `computeReconciliationSummary()` client-side float calculations from both screens.
- Removed `formatCurrency`, `formatPercent`, `formatUnitPrice` (float-based formatters) and legacy `MaintenanceWorkOrder` / `ServiceReconciliationRow` / `ReconciliationChainDialog` imports from both screens.
- Removed `usePlantScope()` from both screens because the backend Services Assurance API does not currently expose a plant filter parameter.

*(Note: `assuranceService.ts` and `reconciliationService.ts` themselves were not modified so unrelated callers/Goods Assurance remain completely untouched.)*

---

## 4. API Methods Integrated

All calls go through `src/services/servicesAssuranceApi.ts` (which reuses `apiRequest` from `src/services/apiClient.ts`):
- `servicesAssuranceApi.listEvaluations({ evaluationScope, limit, offset }, { signal })`
- `servicesAssuranceApi.getEvaluation(evaluationId)`
- `servicesAssuranceApi.evaluateWorkOrder(workOrderId, { forceNewRun })`
- `servicesAssuranceApi.evaluateEntrySheet(entrySheetId, { forceNewRun })`
- `servicesAssuranceApi.evaluateInvoice(invoiceId, { forceNewRun })`
- `normalizeServicesAssuranceError(err)`

---

## 5. Component-Level Changes

- **`ServicesAssurancePage.tsx`:**
  - Exports `ServicesEvaluationHistoryView` (pure presentational component for testability and clarity) and `ServicesAssurancePage`.
  - Two tabs preserved: `Evaluation History ({total})` and `Reconciliation Workspace`.
  - KPI cards display strictly backend-returned values: total persisted count (`total`), and the selected (or latest) evaluation's `overallOutcome`, `recommendedPayable`/`supportedInvoiceAmount`, and `recommendedHold`/`totalRecommendedHold` — never summing or averaging across rows in JavaScript.
  - Clicking a row loads the full evaluation via `getEvaluation(id)` and switches to the `Reconciliation Workspace` tab.
  - Completing an evaluation displays an inline status banner (distinguishing new run vs `reusedExistingRun`), opens the returned snapshot immediately, resets `offset` to `0`, and refreshes evaluation history.
- **`ServicesReconciliationWorkspace.tsx`:**
  - Renders an authoritative header bar with `runCode`, scope badge, outcome badge, `Reused Existing Run` badge, rule version, completeness %, UTC timestamp, fingerprint snippet, and `nextRecommendedAction`.
  - **Exposure & Payments:** displays all backend `DecimalString` exposure fields verbatim, keeping `excessQuantityHold`, `unsupportedLineHold`, `pendingAcceptanceHold`, and `rejectedServiceHold` separated; strictly distinguishes `Confirmed Verified Payments` from `Estimated Service Payment Allocation` and `Potential SLA Credit (Informational — NOT auto-deducted)`; renders the payment attribution table with `allocationBasisMeta` badges (`Confirmed — Direct Service`, `Confirmed — Explicit Line-Level`, `Estimated — Proportional`, `Unresolved Allocation`), source paid amount/currency, domain shares, and reconciliation delta.
  - **Delivery & Acceptance:** shows the 7-state `fulfillmentStatus` badge, `dueDateUsed`, `isQuantityBased` handling, disjoint submitted/accepted/pending/rejected/excess quantities, SES counts, milestones, and timesheets.
  - **Rates:** `rateResolutions` table with status, basis, authoritative vs source rate, and `blocksPayable`.
  - **Invoices:** `mixedInvoiceAllocations` table (keeping `serviceLinesSubtotal`, `goodsLinesSubtotal`, `otherLinesSubtotal`, and `reconciliationDelta` separated) plus `invoiceEvaluations` table.
  - **SLA:** `slaMeasurements` table with net/threshold, approved/unapproved pauses, `reopenPolicyApplied`, breach status, and potential credit (`(dedup)` indicator when deduplicated).
  - **Findings:** filterable `ruleResults` list (`ISSUES`, `ALL`, `FAIL`, `REVIEW_REQUIRED`, `INSUFFICIENT_EVIDENCE`, `WARNING`) with exposure, explanation, and `missingEvidence`.
  - **Evidence & Trace:** `unresolvedConditions` banner list, `evidenceItems` provenance with 6-state badges, and `calculationTrace` steps.
- **`RunServiceEvaluationDialog.tsx`:**
  - Checks `useAuthRole().can('investigation:run_on_demand')` and renders `PermissionNotice` if unauthorized.
  - Validates UUID before submission, disables controls while `isSubmitting`, surfaces normalized backend errors, and reuses `servicesAssuranceApi`'s in-flight POST coalescing.

---

## 6. Financial Precision Safeguards

- All monetary, quantity, hour, and percentage values remain `DecimalString` (`string`) end-to-end.
- `formatDecimalAmount` and `formatDecimalPlain` group integer digits via regex and preserve every fractional digit returned by FastAPI (e.g., `"12345678901234.5678"` → `"12,345,678,901,234.5678 USD"`).
- `isDecimalNonZero`, `isDecimalPositive`, and `isDecimalNegative` use regex/string inspection only.
- Static assertion test confirms zero `parseFloat(`, zero `Number(`, and zero `localStorage` usage across all 4 files in `src/features/services-assurance/`.
- No client-side recomputation of payable, holds, exposure, SLA credits, or payment totals.

---

## 7. Loading, Error, and Empty State Implementation

- **History:** `LoadingState variant="table"` on initial load, spinning `Refresh` icon on refresh, `ErrorState` with `code (status)`, backend message, endpoint, and `Retry Request` button on failure (never swallowed), `EmptyState` with `Run First Evaluation` CTA when `total === 0`, and filter-empty state with `Reset Filters`.
- **Workspace:** `LoadingState variant="detail"`, `ErrorState` with retry on `getEvaluation` failure, `EmptyState` with `View Evaluation History` / `Run Evaluation` CTAs when no evaluation is selected, and explicit `Unavailable` / empty-section copy when optional backend fields are `null` or `[]`.

---

## 8. Work Order / Entry Sheet / Invoice Selection Approach

Because FastAPI does not yet expose canonical `GET` listing endpoints for Work Orders, Entry Sheets, or Service Invoices, `RunServiceEvaluationDialog`:
1. Displays an explicit inline notice explaining the backend limitation.
2. Provides a controlled target-type selector (`Work Order`, `Service Entry Sheet`, `Service / Mixed Invoice`) and a UUID-validated input field.
3. Offers quick-pick buttons populated from previously evaluated IDs in the currently loaded evaluation history (`extractKnownRecordIds`), avoiding any fabricated endpoint or mock list.
4. Is structured so future canonical record-list APIs can replace the quick-pick list without redesigning the dialog or submission flow.

---

## 9. Tests Added & Exact Results

- Added `src/features/services-assurance/__tests__/servicesAssuranceUi.test.ts` (4 tests using Vitest + `react-dom/server` `renderToStaticMarkup` — zero new dependencies added):
  1. `renders loading, empty, error, and populated states for ServicesEvaluationHistoryView` — **PASSED**
  2. `renders ServicesReconciliationWorkspace distinguishing confirmed vs estimated payments, missing evidence, and exact decimals` — **PASSED**
  3. `validates DecimalString helpers and UUID dispatch without float conversion, and coalesces duplicates` — **PASSED**
  4. `contains zero legacy API calls, zero parseFloat/Number() calls, and zero localStorage usage in migrated screens` — **PASSED**
- `npm test -- --run` (Vitest): **`31 passed, 0 failed`** (`5` test files, `1.28s`):
  - `src/features/services-assurance/__tests__/servicesAssuranceUi.test.ts`: **4 passed** (`102ms`)
  - `src/services/__tests__/servicesAssuranceApi.test.ts`: **7 passed** (`28ms`)
  - `src/domain/__tests__/evidenceCorrelationEngine.test.ts`: **10 passed** (`122ms`)
  - `src/integrations/__tests__/sccSourceAdapter.test.ts`: **5 passed** (`185ms`)
  - `src/domain/__tests__/moneyMath.test.ts`: **5 passed** (`8ms`)

---

## 10. TypeScript and Build Results

- `npm run lint` (`tsc --noEmit`): **0 errors** (exit code `0`)
- `npm run build` (`tsc -b && vite build`): **PASSED** in `7.72s` (`2246 modules transformed`)

---

## 11. Remaining Limitations & Future Dependencies

- No backend `GET` listing endpoints for raw canonical Work Orders, Entry Sheets, or Service Invoices yet (users enter a UUID or pick from evaluation history).
- No backend plant-level filter parameter on `GET /api/v1/assurance/services/evaluations`.
- Search in `ServicesEvaluationHistoryView` filters only the currently fetched page (`limit=20`) because `GET /evaluations` supports exact UUID/scope filters rather than free-text search.
- Component tests use `react-dom/server` `renderToStaticMarkup` because `@testing-library/react` / `jsdom` are not installed (respecting the no-new-dependencies boundary); interactive DOM click flows can be added when/if a browser or DOM test harness is approved.

---

## 12. Goods Assurance & Backend Unchanged Confirmation

**Confirmed:** No backend code, database models, migrations (`0001`–`0005`), `money.py`, `governance.py`, or Goods Assurance code (backend or frontend) was modified. No `git commit`, `git push`, branch switch, reset, or discard was performed. Stopping here before Task 2D.3.3.
