# Task 2D.3.6 — Goods Assurance Frontend API Integration & UI Migration Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Milestone:** Task 2D.3.6 — Goods Assurance Frontend API Integration & TypeScript Contracts (Phase 1)  
**Date:** 2026-12-17  
**Branch:** `main` (uncommitted local working tree; **no commit or push performed**)  
**Scope:** Strictly frontend-only (zero backend, schema, migration, dependency, or unrelated page changes)

---

## 1. Initial UI / Backend Audit

- **Frontend (before migration):**
  - [GoodsAssurancePage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/GoodsAssurancePage.tsx) called `assuranceService.getGoodsAssurance()` → `GET /assurance/goods` (**404**, silently masked to `[]` via `emptyOnNotFound`) and aggregated JS `number` totals via `computeGoodsAssuranceSummary()`.
  - [GoodsReconciliationWorkspace.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/components/GoodsReconciliationWorkspace.tsx) called `reconciliationService.listGoodsReconciliations()` → `GET /reconciliation/goods` (**404**, masked to `[]`) and called `computeReconciliationSummary()`.
- **Backend (verified):**
  - [assurance.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/assurance.py) already exposes **11 live endpoints** under `/api/v1/assurance`, backed by the deterministic Task 2C.3 engine (`RULE_ENGINE_VERSION = "2c3.v1"`, 20 `RULE-*` rules in [rules.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/rules.py), typed Python `Decimal` dataclasses in [models.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/models.py)).
  - `GET /api/v1/assurance/evaluations` returns a **flat array** capped by `limit` (1–200, default 50) with **no `offset` or `total`** field.
  - `POST /api/v1/assurance/evaluate/purchase-orders/{po_id}/invoices` returns a **compound object** (`{ purchaseOrderEvaluation, invoiceEvaluations, evaluatedInvoiceCount }`), unlike the single-snapshot endpoints.
  - No canonical Purchase Order or Supplier Invoice listing endpoints exist yet on the backend.

---

## 2. Exact Backend API Endpoint Mapping (`11` Endpoints)

Router: `backend/app/api/v1/assurance.py` (prefix `/api/v1/assurance`).

| # | Method | Exact URL | Query / Body | Response Shape | Permission | Router Function |
|---|---|---|---|---|---|---|
| 1 | `GET` | `/api/v1/assurance/rules` | None | `GoodsRuleDefinition[]` (20 rules) | `get_current_user` | `api_list_assurance_rules` |
| 2 | `POST` | `/api/v1/assurance/evaluate/purchase-orders/{po_id}` | `po_id` (UUID); optional `{ ruleVersion?, forceNewRun? }` | `GoodsEvaluationResponse` | `investigation:run_on_demand` | `api_evaluate_purchase_order` |
| 3 | `POST` | `/api/v1/assurance/evaluate/invoices/{invoice_id}` | `invoice_id` (UUID); optional `{ ruleVersion?, forceNewRun? }` | `GoodsEvaluationResponse` | `investigation:run_on_demand` | `api_evaluate_invoice` |
| 4 | `POST` | `/api/v1/assurance/evaluate/purchase-orders/{po_id}/invoices` | `po_id` (UUID); optional `{ ruleVersion?, forceNewRun? }` | `GoodsPoInvoicesEvaluationResponse` | `investigation:run_on_demand` | `api_evaluate_po_invoices` |
| 5 | `GET` | `/api/v1/assurance/evaluations` | `purchase_order_id?`, `invoice_id?`, `evaluation_scope?`, `limit` (1–200, def 50) | `GoodsEvaluationHistoryItem[]` (flat array) | `get_current_user` | `api_list_evaluations` |
| 6 | `GET` | `/api/v1/assurance/evaluations/{evaluation_id}` | `evaluation_id` (UUID) | `GoodsEvaluationResponse` (`result_payload` or summary fallback) | `get_current_user` | `api_get_evaluation` |
| 7 | `GET` | `/api/v1/assurance/evaluations/{evaluation_id}/lines` | `evaluation_id` (UUID) | `GoodsEvaluationLinesResponse` | `get_current_user` | `api_get_evaluation_lines` |
| 8 | `GET` | `/api/v1/assurance/evaluations/{evaluation_id}/exposure` | `evaluation_id` (UUID) | `GoodsEvaluationExposureResponse` | `get_current_user` | `api_get_evaluation_exposure` |
| 9 | `GET` | `/api/v1/assurance/evaluations/{evaluation_id}/trace` | `evaluation_id` (UUID) | `GoodsEvaluationTraceResponse` | `get_current_user` | `api_get_evaluation_trace` |
| 10 | `GET` | `/api/v1/assurance/evaluations/{evaluation_id}/rules` | `evaluation_id` (UUID) | `GoodsPersistedRuleCheck[]` | `get_current_user` | `api_get_evaluation_rules` |
| 11 | `GET` | `/api/v1/assurance/evaluations/{evaluation_id}/unresolved` | `evaluation_id` (UUID) | `GoodsEvaluationUnresolvedResponse` | `get_current_user` | `api_get_evaluation_unresolved` |

- **Primary DB entities:** `assurance_runs`, `assurance_checks`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `quality_inspections`, `supplier_invoices`, `supplier_invoice_lines`, `payment_references`, `contracts`, `contract_price_schedules`, `correlation_links`, `quarantined_records`.
- **Standard error codes preserved:** `401` (unauthenticated), `403` (`FORBIDDEN_RBAC`), `404` (`ASSURANCE_EVALUATION_NOT_FOUND` / `PURCHASE_ORDER_NOT_FOUND` / `INVOICE_NOT_FOUND`), `409` (conflict), `422` (validation), `503` (`BACKEND_UNREACHABLE`), `504` (`NETWORK_TIMEOUT`).

---

## 3. TypeScript Contract Design

Created [src/types/goodsAssurance.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/goodsAssurance.ts):
- Dedicated `DecimalString = string` type for every monetary, quantity, and percentage field.
- Exact mirrors of `models.py` dataclasses (`GoodsLineQuantityReconciliation`, `GoodsLinePriceReconciliation`, `GoodsInvoiceEvaluation`, `GoodsInvoiceLineEvaluation`, `GoodsPaymentReconciliationSummary`, `GoodsPaymentEntry`, `GoodsFinancialExposureBreakdown`, `GoodsRuleEvaluationResult`, `GoodsUnresolvedCondition`, `GoodsCalculationTraceEntry`, `GoodsEvidenceRef`).
- Exact union types for scopes (`PURCHASE_ORDER | INVOICE | PO_INVOICES`), outcomes (`COMPLIANT | POTENTIAL_DISCREPANCY | REVIEW_REQUIRED | INSUFFICIENT_EVIDENCE`), evidence states, price statuses/bases, allocation statuses, document types, payment classifications (`CONFIRMED_PAID | PENDING_SETTLEMENT | REVERSED_OR_CANCELLED | DUPLICATE_PAYMENT_REF | CURRENCY_MISMATCH | UNALLOCATED`), and normalized error kinds.
- No invented fields; optional snapshot arrays reflect backend's `run.result_payload or _ser_run_summary(run)` behavior.

---

## 4. Files Created and Modified

### Created
- [src/types/goodsAssurance.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/goodsAssurance.ts)
- [src/services/goodsAssuranceApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/goodsAssuranceApi.ts)
- [src/features/goods-assurance/utils/goodsDisplay.ts](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/utils/goodsDisplay.ts)
- [src/features/goods-assurance/components/RunGoodsEvaluationDialog.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/components/RunGoodsEvaluationDialog.tsx)
- [src/services/__tests__/goodsAssuranceApi.test.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/__tests__/goodsAssuranceApi.test.ts)
- [src/features/goods-assurance/__tests__/goodsAssuranceUi.test.ts](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/__tests__/goodsAssuranceUi.test.ts)
- [docs/architecture/task_2d_3_6_goods_assurance_frontend_migration_report.md](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_2d_3_6_goods_assurance_frontend_migration_report.md)

### Modified
- [src/features/goods-assurance/GoodsAssurancePage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/GoodsAssurancePage.tsx)
- [src/features/goods-assurance/components/GoodsReconciliationWorkspace.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/components/GoodsReconciliationWorkspace.tsx)

---

## 5. API Client Implementation

[src/services/goodsAssuranceApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/goodsAssuranceApi.ts):
- Centralized `GOODS_ASSURANCE_ENDPOINTS` constants for all 11 endpoints with `encodeURIComponent` on path params.
- Reuses `apiRequest` from `src/services/apiClient.ts` exclusively (JWT Bearer, `Idempotency-Key`, tenant scope).
- Coalesces identical concurrent in-flight `POST` evaluations via `inFlightEvaluations` keyed by `endpoint|ruleVersion|forceNewRun|idempotencyKey` (`_clearInFlightGoodsEvaluations` exported for tests).
- `normalizeGoodsAssuranceError` preserves `401`, `403`, `404`, `409`, `422`, `503`, `504`, and `5xx` semantics without swallowing errors or converting `404` to `[]`.
- Zero references to `mockRepository.ts` or `emptyOnNotFound`.

---

## 6. UI Migration Details

- **`GoodsAssurancePage.tsx`:** Loads persisted evaluations via `goodsAssuranceApi.listEvaluations({ evaluationScope, limit })`. Displays 4 KPI cards (`Persisted Evaluations`, `Selected Outcome`, `Selected Payable`, `Selected Hold`) using the selected evaluation's backend-authoritative `DecimalString` values (zero client-side cross-run summing). Includes `FilterBar` with search, scope filter, outcome filter, limit selector (`25/50/100/200`), honest `LoadingState`/`ErrorState`/`EmptyState`, inline note on flat-list `limit` (no `offset`), `Evaluation History` + `Reconciliation Workspace` tabs, and `RunGoodsEvaluationDialog` with post-run refresh and success banner.
- **`GoodsReconciliationWorkspace.tsx`:** Displays the persisted snapshot header (run code, scope, outcome, rule version, completeness %, executed timestamp, truncated fingerprint, `Reused Existing Run` badge, honest recommended next step, and fallback notice if `exposure` is null) plus **7 sub-tabs** preserving the **4-stage Goods Assurance matrix**:
  1. `1. Contract vs PO` (contract/PO/authoritative unit price, delta, variance %, tolerance, basis, status)
  2. `2. PO / GRN / Quality` (disjoint ordered, received, accepted, rejected, quality-pending, undelivered, over-delivered quantities; posted/inspected/superseded GRN counts; `Ambiguous Lineage` & `UOM Mismatch` badges)
  3. `3. Invoices` (invoice/credit/debit note cards, duplicate & FX mismatch badges, line-level evaluations, allocation status)
  4. `4. Exposure & Payments` (ordered vs invoiced breakdown, credit/debit adjustments, disjoint supported payable & hold categories, previously paid, remaining payable, potential recovery, payment references table with classifications)
  5. `Rules` (rule ID, family, status, severity, exposure, explanation)
  6. `Unresolved` (blocking-payable indicator, category, severity, classification, message)
  7. `Evidence & Trace` (evidence provenance table + calculation trace steps with precision & rounding mode)
- **`RunGoodsEvaluationDialog.tsx`:** Supports `PURCHASE_ORDER`, `INVOICE`, and `PO_INVOICES`, discloses the missing raw PO/Invoice listing APIs inline, offers history quick-pick, validates UUIDs client-side, supports `forceNewRun`, prevents duplicate submissions while in flight, and displays backend errors honestly.

---

## 7. Financial Integrity Safeguards

- All monetary, quantity, and percentage formatting lives in [goodsDisplay.ts](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/utils/goodsDisplay.ts) using pure string regex grouping (verbatim digit preservation, zero rounding, zero floating-point math).
- Automated static source guard in `goodsAssuranceUi.test.ts` verifies that all 4 files under `src/features/goods-assurance/` contain **zero** occurrences of: `assuranceService`, `reconciliationService`, `mockRepository`, `assuranceMetrics`, `emptyOnNotFound`, `localStorage`, `parseFloat(`, and `Number(`.
- Quality-pending, rejected, undelivered, and over-delivered quantities are rendered in separate disjoint columns and never inferred as accepted or payable.

---

## 8. RBAC Behavior

- Uses existing `investigation:run_on_demand` permission via `useAuthRole().can(...)` (no new roles or permissions invented).
- Backend enforces `require_permission("investigation:run_on_demand")` on all 3 `POST /evaluate/*` endpoints.
- Unauthorized users (e.g. `ORG_ADMIN`) see `PermissionNotice` inside `RunGoodsEvaluationDialog` instead of the evaluation form (verified live in browser and in Vitest).

---

## 9. Unit Test Results (`task-3058`)

Command: `npm test -- --run` (Vitest `5.1.2`):
- **7 test files passed (7), 41 tests passed (41), 0 failed** in `1.54s`.
- Includes 10 new tests:
  - `src/services/__tests__/goodsAssuranceApi.test.ts`: **5 passed** (all 11 endpoint paths, all 8 GET endpoints + query params + `DecimalString` preservation, in-flight POST coalescing & `forceNewRun` separation, `evaluatePoInvoices` compound response & `evaluateInvoice`, no 404 swallowing + 401/403/404/409/422/503/504/500 normalization).
  - `src/features/goods-assurance/__tests__/goodsAssuranceUi.test.ts`: **5 passed** (verbatim `DecimalString` formatting, UUID validation with 0 HTTP calls on invalid ID, dispatch for all 3 targets + unique history IDs, RBAC permission alignment + honest next-step guidance, static source guard).

---

## 10. TypeScript & Production Build Results (`task-3058`)

- `npm run lint` (`tsc --noEmit`): **0 errors**.
- `npm run build` (`tsc -b && vite build`): **PASSED** in `10.03s` (`2247 modules transformed`, `dist/assets/index-yM4hdL2s.js 1,644.19 kB`).

---

## 11. Browser Verification Results

Executed via built-in browser subagent (`ad4b2bcd-f07b-4901-aad3-e5b476711568`) against `http://127.0.0.1:5173/goods-assurance` backed by `http://127.0.0.1:8001` (host-verified via `BROWSER_HOST_FACTS`: `visited_origins: http://127.0.0.1:5173`, `blocked_origins: none`). **Zero records were created in the development database.**

- **Host-verified screenshot:** [final_step_20.png](file:///C:/Users/Uday/.gemini/antigravity/brain/3892b3f7-dfcb-485c-8a0b-7e7355600577/browser_evidence/ad4b2bcd-f07b-4901-aad3-e5b476711568/final_step_20.png) (`ORG_ADMIN` `PermissionNotice` on `/goods-assurance`).
- **Verified flows:**
  1. Authenticated load of `/goods-assurance` as `c.alvarez@apex-manufacturing.com` (`VP_PROCUREMENT`): KPI cards showed `0`, `—`, `—`, `—`; honest empty state `"No Goods Assurance evaluations found"`.
  2. Zero calls to legacy `/assurance/goods` or `/reconciliation/goods`; `GET /api/v1/assurance/evaluations?limit=50` returned HTTP `200`.
  3. Switched to `Reconciliation Workspace` (`"No evaluation selected"`) and back to `Evaluation History (0)`.
  4. `Run Evaluation` dialog: inline notice visible; `not-a-uuid` rejected client-side with `0` POSTs; `00000000-0000-4000-8000-000000000099` sent `POST /api/v1/assurance/evaluate/purchase-orders/...`, returned HTTP `404`, and displayed `"Purchase order '00000000-0000-4000-8000-000000000099' was not found in your organization. (PURCHASE_ORDER_NOT_FOUND)"`.
  5. Page refresh reloaded cleanly with `0` console errors.
  6. Signed out and signed in as `s.lindholm@apex-manufacturing.com` (`ORG_ADMIN`): `Run Evaluation` displayed `PermissionNotice` with no form inputs.
  7. Console errors: `0`. Unexpected 4xx/5xx: `0` (the single HTTP `404` was the intentional non-existent UUID probe; initial StrictMode mount cleanup aborted duplicates before each paired `200 OK`).
- **Not tested in browser (dev DB has 0 Goods evaluations; rule forbids creating fake records in dev DB):** Populated 4-stage table rendering and post-run persistence of a valid PO/Invoice evaluation in the live dev DB. (Covered by `goodsAssuranceApi.test.ts` / `goodsAssuranceUi.test.ts` and backend `test_financial_assurance_2c3.py`.)

---

## 12. Known Backend Limitations

1. **No raw canonical PO or Supplier Invoice listing APIs** — users must supply a UUID or pick from evaluation history.
2. **Flat-list history endpoint (`GET /api/v1/assurance/evaluations`)** — supports `limit` (1–200) only; no `offset` or `total` count for multi-page pagination.
3. **No `Goods` fixture sync triggered in dev DB** during this task (per non-mutation constraint).

---

## 13. Remaining Risks

1. Legacy `assuranceService.getGoodsAssurance()` and `reconciliationService.listGoodsReconciliations()` are still referenced by `OnDemandInvestigationDialog.tsx` (in `AppShell`) — left untouched as outside Task 2D.3.6 scope (scheduled for Phase 2/4).
2. Populated multi-line 4-stage workspace layout has been type-checked and unit-tested, but not visually inspected in the browser against a real Goods evaluation snapshot until Goods records are ingested into a live environment.

---

## 14. Protected-Scope & Git Safety Confirmations

- **Protected scope untouched:** Zero backend Python files, database models, Alembic migrations, Goods/Services engines, `money.py`, `governance.py`, RLS policies, auth/RBAC backend code, `docker-compose.yml`, `package.json`, or unrelated frontend pages were modified.
- **Git safety:** **No `git commit`, `git push`, branch switch, reset, or discard was performed.**
