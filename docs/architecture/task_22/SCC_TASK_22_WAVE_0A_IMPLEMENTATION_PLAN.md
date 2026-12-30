# SCC Task 22 — Wave 0A Implementation Plan

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Baseline:** `main` @ `46e5cef18bfd6cfc2d5ae35378d42e0f3b824ad2` | Dev DB `0012_ingestion_orchestration`  
**Schema Migrations Required:** **0** (Strictly No-Migration Delivery)  
**Authorization Gate:** Requires explicit Product Owner go-ahead before implementation begins.  
**Date:** 2026-12-30

---

## 1. Recommended Implementation Sequence

Execute in two parallelizable tracks (Backend Hardening + C01 Workbench Vertical Slice), converging on a unified E2E & regression verification gate:

1. **WP-07A & WP-07B (`R-01` + `R-03` Backend Hardening)** — Independent of UI; closes the two open `0012` operational risks immediately.
2. **WP-02 (Backend + Frontend Controlled C01 Sync)** — Exposes `C01CanonicalUpsertAdapter` safely via FastAPI and wires the sync trigger.
3. **WP-01 (C01 Workbench Entry Point)** — Adds clean C01 scenario framing and permission-aware state to `GoodsAssurancePage`.
4. **WP-03 & WP-04 (Contract/Amendment Evidence + Price Discrepancy Investigation)** — Surfaces temporal version/amendment authority and deterministic expected vs observed `Decimal` pricing.
5. **WP-05 (Assurance Case Escalation)** — Wires existing `POST .../escalate` into `goodsAssuranceApi.ts` and `GoodsReconciliationWorkspace`.
6. **WP-06 (Assurance Case Detail & Review Verification)** — Verifies end-to-end navigation, evidence links, audit history, and RBAC actions in `AssuranceCaseDetailPage`.

---

## 2. Work Package Breakdown

### WP-01 — C01 Workbench Entry Point (`Complexity: LOW`)
- **Existing Evidence:** `src/features/goods-assurance/GoodsAssurancePage.tsx` (474 lines), `src/components/shared/AuthRoleProvider.tsx`, existing `/goods-assurance` route.
- **Required Changes:** Add a compact C01 Contract Price Amendment Assurance context bar inside `GoodsAssurancePage.tsx` showing scenario scope (`C01 — ApexDMS + ApexERP`), active permission badges (`investigation:run_on_demand`, `case:create`), and clear loading/empty/error states (reusing `AsyncStates.tsx`).
- **Files:** `src/features/goods-assurance/GoodsAssurancePage.tsx`.
- **Dependencies:** None.
- **Security:** Respect `useAuthRole().can(...)`; no client-side bypass of backend RBAC.
- **Tests & Acceptance:** Vitest UI test verifying workbench renders for authorised users, hides/disables restricted actions for read-only roles, and handles backend errors cleanly.

### WP-02 — Controlled C01 Synchronisation (`Complexity: MEDIUM`)
- **Existing Evidence:** `backend/app/modules/integrations/c01_canonical_upsert.py` (`C01CanonicalUpsertAdapter`), `backend/app/api/v1/integrations.py`, `backend/tests/test_c01_canonical_upsert_e2e_16c.py`.
- **Required Changes:**
  - **Backend:** Add `POST /api/v1/integrations/c01/sync` in `backend/app/api/v1/integrations.py` (or dedicated router mounted under `/api/v1/integrations`) invoking `C01CanonicalUpsertAdapter` against configured simulated ApexDMS/ApexERP sources (`is_simulated=True` allowlist only), binding `current_user.organization_id` via `set_rls_org_context`, supporting `Idempotency-Key`, writing an append-only `audit_logs` record, and returning structured counts (`suppliers`, `contracts`, `versions`, `amendments`, `purchaseOrders`, `goodsReceipts`, `invoices`, `quarantined`, `idempotentReplay`).
  - **Frontend:** Add `triggerC01Sync()` in `src/services/goodsAssuranceApi.ts` (or `integrationsApi.ts`) and a "Sync C01 Synthetic Evidence" action + status summary banner in `GoodsAssurancePage.tsx` with in-flight deduplication and actionable error display (e.g., if ApexERP/ApexDMS local provider is offline -> clear `503` recovery guidance).
- **Files:** `backend/app/api/v1/integrations.py`, `backend/app/modules/integrations/c01_canonical_upsert.py` (read/invoke only), `src/services/goodsAssuranceApi.ts`, `src/features/goods-assurance/GoodsAssurancePage.tsx`.
- **Dependencies:** WP-01.
- **Security:** Strict RBAC (`require_permission("investigation:run_on_demand")` or `"integration:sync"`), SSRF/live-ingestion prevention (simulated local sources only), secret redaction on error paths, tenant-scoped RLS.
- **Tests & Acceptance:** Backend API test proving idempotent re-sync produces zero duplicate canonical rows, 403 for unauthorised roles, 503 graceful handling when source unreachable, and zero credential leakage.

### WP-03 — Contract and Amendment Evidence (`Complexity: LOW`)
- **Existing Evidence:** `backend/app/modules/assurance/temporal_authority.py`, `backend/app/api/v1/contract_knowledge.py`, `src/services/contractKnowledgeApi.ts`, `src/features/contracts/ContractDetailPage.tsx`.
- **Required Changes:** Surface `temporalAuthority` details from the Goods Assurance evaluation response (`resolvedVersionNumber`, `effectiveFrom`/`effectiveTo`, `appliedAmendmentCodes`, `ignoredDraftAmendmentCodes`, `authorityStatus`) in `GoodsReconciliationWorkspace.tsx`, with a direct link to `/contracts/:contractId` (`ContractDetailPage`) for full version/amendment/document inspection.
- **Files:** `src/features/goods-assurance/components/GoodsReconciliationWorkspace.tsx`, `src/types/goodsAssurance.ts`.
- **Dependencies:** WP-02.
- **Security:** Tenant-scoped contract reads; no exposure of internal storage paths.
- **Tests & Acceptance:** Vitest test confirming `SCN-03` displays `v1.0` effective window, `SCN-08` displays `v2.0` + `AMD-2026-001`, and `SCN-07` explicitly flags unsigned draft as non-binding.

### WP-04 — Price Discrepancy Investigation (`Complexity: LOW`)
- **Existing Evidence:** `backend/app/modules/assurance/price_reconciliation.py`, `backend/app/api/v1/assurance.py` (`/lines`, `/exposure`, `/rules`, `/trace`), `src/features/goods-assurance/utils/goodsDisplay.ts` (string-only Decimal formatting).
- **Required Changes:** Ensure the C01 discrepancy panel in `GoodsReconciliationWorkspace.tsx` clearly shows expected contractual unit price, observed ERP invoice unit price, billed vs accepted quantity, exact `Decimal` price variance (`+$9,600.0000` for `SCN-03`), deterministic rule ID/version, and source PO/GRN/Invoice references — using string-only Decimal formatting (never JS `Number()` math).
- **Files:** `src/features/goods-assurance/components/GoodsReconciliationWorkspace.tsx`, `src/features/goods-assurance/utils/goodsDisplay.ts`.
- **Dependencies:** WP-03.
- **Security:** Deterministic calculations only; zero LLM involvement in financial figures.
- **Tests & Acceptance:** Unit tests verifying exact string-formatted Decimal display and zero floating-point drift.

### WP-05 — Assurance Case Escalation (`Complexity: LOW-MEDIUM`)
- **Existing Evidence:** `POST /api/v1/assurance/evaluations/{evaluation_id}/checks/{check_id}/escalate` already implemented in `backend/app/api/v1/assurance.py:267` with `require_permission("case:create")` and idempotent `escalate_check_to_case()` (`backend/app/modules/cases/escalation.py`).
- **Required Changes:**
  - Add `escalateGoodsCheck(evaluationId, checkId, options)` to `src/services/goodsAssuranceApi.ts` (completing 12/12 endpoints) with `Idempotency-Key` and in-flight coalescing.
  - Add permission-gated (`can('case:create')`) "Escalate to Assurance Case" button on non-compliant checks in `GoodsReconciliationWorkspace.tsx`, handling both newly created (`200/201`) and already-escalated idempotent responses gracefully, with a direct link to `/assurance-cases/:caseId`.
- **Files:** `src/services/goodsAssuranceApi.ts`, `src/types/goodsAssurance.ts`, `src/features/goods-assurance/components/GoodsReconciliationWorkspace.tsx`.
- **Dependencies:** WP-04.
- **Security:** Enforces backend `case:create` RBAC (`403` surfaced cleanly), tenant isolation, and append-only `audit_logs`.
- **Tests & Acceptance:** Backend & frontend Vitest tests verifying first escalation creates durable case, repeated click returns existing case without duplication, and unauthorised user receives `403`.

### WP-06 — Assurance Case Detail & Review (`Complexity: LOW`)
- **Existing Evidence:** `backend/app/api/v1/cases.py` (`GET /assurance/cases/{case_id}`, transitions, evidence), `src/features/assurance-cases/AssuranceCaseDetailPage.tsx` (694 lines).
- **Required Changes:** Verify and (if needed) add deep-link navigation from escalated C01 case detail back to the source contract (`/contracts/:contractId`) and evaluation run, confirming `evidence_items`, `correlation_links`, `audit_logs`, and RBAC-gated case lifecycle transitions render without errors.
- **Files:** `src/features/assurance-cases/AssuranceCaseDetailPage.tsx`.
- **Dependencies:** WP-05.
- **Security:** Cross-tenant `404` isolation; RBAC on case transitions and evidence verification.
- **Tests & Acceptance:** E2E test confirming escalated case persists across engine restart and displays evidence, provenance hash, and audit history.

### WP-07 — R-01 & R-03 Backend Hardening (`Complexity: MEDIUM`)
- Detailed separately in [SCC_TASK_22_R01_R03_HARDENING_PLAN.md](./SCC_TASK_22_R01_R03_HARDENING_PLAN.md) (`WP-07A` Lease Fencing Token + `WP-07B` Atomic Failed-Job/DLQ Commit Boundary). Zero schema migrations required.

---

## 3. Product Acceptance Criteria vs Release-Readiness Criteria

### Product Acceptance Criteria (C01 User Journey)
1. Authorised user opens `/goods-assurance` and accesses the C01 workbench.
2. Authorised user triggers controlled synthetic C01 sync (`ApexDMS` + `ApexERP`) and sees sync counts/status.
3. Repeated sync is idempotent (`0` duplicate suppliers, contracts, versions, POs, GRNs, or invoices).
4. Temporal contract resolution selects `v1.0` for pre-amendment `SCN-03` (`2026-01-23`), `v2.0` + `AMD-2026-001` for `SCN-08` (`2026-03-10`), and ignores unsigned draft `SCN-07`.
5. Expected contractual price, observed ERP invoice price, and exact deterministic `Decimal` variance (`+$9,600.0000`) display accurately.
6. Underlying contract, amendment, PO, GRN, and invoice evidence are inspectable via deep links.
7. Authorised user (`case:create`) escalates discrepancy to a durable `assurance_cases` record; duplicate escalation returns the existing case idempotently.
8. Escalated case detail displays status, `evidence_items`, `correlation_links`, and append-only `audit_logs` surviving server restart.
9. Unauthorised users receive `403` and cannot invoke sync or escalation; errors/partial failures display recoverable guidance.

### Release-Readiness Criteria (Engineering & Governance Gate)
1. Zero schema changes (`supplier_contract_control` remains at `0012_ingestion_orchestration`).
2. `WP-07A` (`R-01`) and `WP-07B` (`R-03`) concurrency, stale-worker, and crash-atomicity tests pass on disposable PostgreSQL.
3. Full backend regression suite (`>= 36/36` + new Wave 0A & R-01/R-03 tests) passes.
4. Full frontend Vitest suite (`>= 59/59` + new UI/API tests) and `tsc -b && vite build` pass with `0` errors.
5. Zero live external customer connections; zero changes to `PO-02`–`PO-05` or `correlation_links`.
