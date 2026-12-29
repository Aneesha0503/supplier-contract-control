# Phase 1, Task 11 — Supplier Assurance Evaluation Engine Report

**Product:** SCC — Supplier Contract Control  
**Positioning:** Agentic Platform for Supplier Contract Compliance & Assurance  
**Status:** Completed and verified across all 11 synthetic manufacturing scenarios (`SCN-01`–`SCN-11`), exact Python Decimal financial checks, idempotency, tenant isolation, and full regressions. **Strictly read-only — zero live ingestion, zero database migrations, and zero operational actions.**

---

## 1. Existing Architecture Audit

Inspected `backend/app/modules/assurance/` (Task 2C.3 Goods Assurance engine + 20 rules, Task 2D.2b Services Assurance engine), `backend/app/api/v1/assurance.py`, `backend/app/modules/normalization/`, `backend/app/modules/correlation/`, migrations `0001`–`0009`, and `src/features/goods-assurance/GoodsAssurancePage.tsx`.

- **Preserved Intact:** All existing Goods Assurance rules (`backend/app/modules/assurance/rules.py`), Services Assurance modules (`backend/app/modules/assurance/services/`), and `/api/v1/assurance/*` routes remain untouched.
- **Additive Architecture:** Implemented the cross-source, read-only Supplier Assurance Evaluation Engine under `backend/app/modules/assurance/evaluation/` consuming Task 9 `NormalizedRecordResult` and Task 10 `CorrelationRecord` objects directly.

---

## 2. Contractual Authority Model

Implemented in [rules/contractual.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/contractual.py):
- Resolves the authoritative signed contract version (`AuthoritativeContractContext`) and executed amendments effective on or before the order date (`effective_from <= order_date`).
- Strictly **excludes unsigned or draft amendments** (`signed_by_buyer=False`, `signed_by_supplier=False`, or `DRAFT`/`UNSIGNED` status) from contractual authority (`EVAL-CTR-01`, recorded in `unsigned_drafts_excluded`).
- Flags orders placed against expired contracts (`EVAL-CTR-02`).

---

## 3. Evaluation Engine Architecture

Modular package under `backend/app/modules/assurance/evaluation/`:
- [errors.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/errors.py), [schemas.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/schemas.py), [provenance.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/provenance.py), [rule_registry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rule_registry.py), [findings.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/findings.py), [scoring.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/scoring.py), [repository.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/repository.py), [evaluation_engine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/evaluation_engine.py).
- Modular rule packs: [contractual.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/contractual.py), [delivery.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/delivery.py), [quantity.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/quantity.py), [quality.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/quality.py), [financial.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/financial.py), [evidence.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/assurance/evaluation/rules/evidence.py).

---

## 4. Rule Catalogue (18 Deterministic Rules — Version `1.0.0`)

- **Contractual:** `EVAL-CTR-01` (Unsigned Draft Excluded), `EVAL-CTR-02` (Expired Contract Coverage), `EVAL-CTR-03` (Authoritative Version Resolution).
- **Delivery:** `EVAL-DEL-01` (Missing GRN → `INSUFFICIENT_EVIDENCE`), `EVAL-DEL-02` (Delivery Delay Beyond SLA Grace Window), `EVAL-DEL-03` (Delivery Against Cancelled/Expired PO).
- **Quantity:** `EVAL-QTY-01` (Multi-GRN Ordered vs Delivered), `EVAL-QTY-02` (QMS-Verified Accepted vs Rejected vs Quality-Pending), `EVAL-QTY-03` (Invoiced Qty > QMS-Accepted Qty).
- **Quality:** `EVAL-QMS-01` (Quality Rejection & Defects), `EVAL-QMS-02` (Open/High-Severity NCR & Overdue CAPA), `EVAL-QMS-03` (Quality Certificate Verification).
- **Financial:** `EVAL-FIN-01` (Invoice Price vs Authoritative Contract Rate), `EVAL-FIN-02` (Duplicate Invoice Detection), `EVAL-FIN-03` (Currency Mismatch), `EVAL-FIN-04` (Credit & Debit Note Offset).
- **Evidence:** `EVAL-EVD-01` (Unanswered Supplier Clarification → `INSUFFICIENT_EVIDENCE`), `EVAL-EVD-02` (Unverified Supplier Email Claims & Cross-Source Conflicts → `CONFLICTING_EVIDENCE`).

---

## 5. Delivery, Quality & Financial Integrity

- **Quality-Aware Quantities:** Uninspected delivered units remain `quality_pending_qty` (never treated as QMS-accepted); rejected units remain `rejected_qty` (never payable).
- **Decimal-Only Financial Calculations:** All values use `Decimal` quantized to `0.0001` (`ROUND_HALF_UP`). Separates `ordered_value`, `accepted_payable_value`, `rejected_value`, `quality_pending_value`, `total_invoiced`, `credit_debit_offset`, `net_invoiced`, `gross_exposure`, `confirmed_variance`, and `proposed_recoverable_amount` without double-counting or assuming FX/tax rates.
- **Email Claims:** Inbound supplier emails containing dispute/closure claims are tagged `SUPPLIER_CLAIM_UNVERIFIED` and never treated as contractual authority or verified closure.

---

## 6. Finding Severity & Advisory Case-Readiness Model

- **Classifications:** `CONFIRMED_DEVIATION`, `POTENTIAL_DEVIATION`, `INSUFFICIENT_EVIDENCE`, `CONFLICTING_EVIDENCE`, `NO_DEVIATION`.
- **Severities:** `INFO`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` (rule-determined, never LLM-determined).
- **Advisory Case Readiness (`CaseReadinessRecommendation`):** Outputs `READY_FOR_INVESTIGATION`, `HUMAN_REVIEW_REQUIRED`, `MONITOR_ONLY`, or `NO_ACTION_REQUIRED` with `human_approval_required = True` and `auto_created_case = False`.

---

## 7. API & Frontend Implementation

- **Backend Router ([supplier_assurance_eval.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/api/v1/supplier_assurance_eval.py)):** 10 tenant-protected endpoints under `/api/v1/assurance/supplier-evaluations`:
  - `GET /rules`, `POST /evaluate/suppliers/{supplier_code}`, `POST /evaluate/purchase-orders/{po_number}`, `POST /evaluate/invoices/{invoice_number}`, `POST /evaluate/contracts/{contract_number}`, `GET /history`, `GET /findings`, `GET /findings/{finding_id}`, `GET /findings/{finding_id}/evidence`, `GET /{evaluation_id}`.
- **Frontend Workspace:** Extended [GoodsAssurancePage.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/GoodsAssurancePage.tsx) with a 3rd tab hosting [SupplierAssuranceWorkspace.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/goods-assurance/components/SupplierAssuranceWorkspace.tsx) backed by [supplierAssuranceEvalApi.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/supplierAssuranceEvalApi.ts), explicitly labeling proposed recoverable amounts as unconfirmed/advisory and never fabricating supplier scores.

---

## 8. Synthetic Scenario Results (`SCN-01`–`SCN-11`)

All 11 scenarios verified in [test_supplier_assurance_eval_p1t11.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_supplier_assurance_eval_p1t11.py):
- `SCN-01`: `NO_DEVIATION`, `confirmed_variance = 0.0000`, `NO_ACTION_REQUIRED`
- `SCN-02`: `CONFIRMED_DEVIATION` (`EVAL-QTY-03`, `rejected_qty = 40.0000`, `credit_debit_offset = -16480.0000`)
- `SCN-03`: `CONFIRMED_DEVIATION` (`EVAL-FIN-01` unit price overcharge)
- `SCN-04`: `CONFIRMED_DEVIATION` (`EVAL-FIN-02` duplicate invoice, `READY_FOR_INVESTIGATION`)
- `SCN-05`: `INSUFFICIENT_EVIDENCE` (`EVAL-DEL-01` missing GRN — not treated as confirmed breach)
- `SCN-06`: `CONFIRMED_DEVIATION` (`EVAL-QMS-02` NCR/CAPA, `credit_debit_offset = -26075.0000`)
- `SCN-07`: `EVAL-CTR-01` (unsigned draft excluded) + `EVAL-CTR-02` (expired contract)
- `SCN-08`: `NO_DEVIATION` (executed amendment effective pricing honored)
- `SCN-09`: `CONFIRMED_DEVIATION` (`EVAL-DEL-02` delivery delay beyond SLA grace window)
- `SCN-10`: `INSUFFICIENT_EVIDENCE` (`EVAL-EVD-01` unanswered supplier clarification)
- `SCN-11`: `CONFLICTING_EVIDENCE` (unverified supplier claims & cross-source conflicts surfaced)
- **Exact Decimal Math Test (`test_02`):** `accepted_qty = 560.0000` (`$230,720.0000`), `rejected_qty = 40.0000` (`$16,480.0000`), `quality_pending_qty = 300.0000` (`$123,600.0000`), `confirmed_variance = 140080.0000`, `currency_mismatch_detected = True`.

---

## 9. Regression Test Results

- **Backend Pytest** (`cd backend; .\.venv\Scripts\pytest.exe tests/test_supplier_assurance_eval_p1t11.py tests/test_evidence_correlation_p1t10.py tests/test_structured_normalization_p1t9.py tests/test_extraction_review_pg_p1t8b.py tests/test_extraction_review_p1t8.py tests/test_semantic_extraction_p1t7.py tests/test_doc_intel_foundation_p1t6.py tests/test_connection_management_p1t3.py -v --tb=short`):
  - **39 passed, 0 failed, 0 skipped** (`34.02s`) — Task 11 (`4/4`) + Task 10 (`5/5`) + Task 9 (`5/5`) + Task 8B (`6/6`) + Task 8 (`5/5`) + Task 7 (`5/5`) + Task 6 (`5/5`) + Task 3 (`4/4`).
- **Frontend Vitest & Production Build:** **11 test files, 55 passed, 0 failed** (`2.28s`), `tsc -b && vite build` passed with **0 errors**.

---

## 10. Persistence Gaps & Proposed Migration `0011_supplier_assurance_evaluations` (Awaiting Approval)

Existing `assurance_runs` and `assurance_checks` tables are tightly coupled to Milestone 1 / Task 2C.3 Goods PO/Invoice UUIDs. To persist Task 11 cross-source evaluations durably, a future additive migration (`0011_supplier_assurance_evaluations`) is proposed with two tenant-scoped, RLS-protected tables:
1. `supplier_assurance_evaluations` (evaluation version, input fingerprint, authoritative contract version, excluded unsigned drafts JSONB, quantity & Decimal financial summaries JSONB, advisory case readiness JSONB).
2. `supplier_assurance_findings` (append-only findings with rule ID/version, classification, severity, Decimal exposure, currency, expected/observed values, and supporting/missing/conflicting evidence JSONB).
- **Not created or applied in Task 11** — awaiting separate explicit approval.

---

## 11. Strict Boundary Confirmation

- **Zero live ingestion & zero migrations:** No source-provider API calls, no scheduled sync, migrations `0001`–`0009` untouched.
- **Zero operational actions:** No supplier assurance cases created, no payment holds, no invoice/payment edits, no financial recovery, no supplier emails, no SLA timers, no external LLM/OCR calls, and no Git commit or push performed.
