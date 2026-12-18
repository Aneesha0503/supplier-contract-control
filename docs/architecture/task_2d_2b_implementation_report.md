# Task 2D.2b — Deterministic Services Assurance Engine & APIs
## Implementation Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-17  
**Branch:** `main` (unchanged)  
**Rule Engine Version:** `2d2b.v1`  
**Status:** Implemented & locally verified — **no commits or pushes performed; stopped for review prior to Task 2D.3**

---

## 1. Initial Repository State

- Active branch: `main`, with existing uncommitted Task 1, 2B, 2C.2, 2C.3, live-UI dummy-data removal, and Task 2D.2a changes preserved untouched.
- Database schema head: `0005_services_assurance` (`49` tables total / `47` RLS-enforced) applied to both `supplier_contract_control` (dev, never destructively modified) and `supplier_contract_control_test` (dedicated test DB).
- Existing Goods Assurance engine (`backend/app/modules/assurance/*.py`, 20 `RULE-*` rules) and `backend/app/core/money.py` / `backend/app/api/v1/governance.py` verified and left strictly untouched.

---

## 2. Architecture Decisions

1. **Strict Domain Separation (Option C Hybrid):** Services Assurance is implemented as an independent package under `backend/app/modules/assurance/services/` and never imports or reads Goods-only tables (`goods_receipts`, `goods_receipt_lines`, `quality_inspections`, `non_conformance_reports`). Enforced by AST assertions in `test_services_assurance_engine_2d2b.py`.
2. **Reuse of Shared Infrastructure:** Reuses `app.core.money`, `app.modules.assurance.financial_calculator` (`TraceCollector`, `multiply_qty_price`, `sum_decimals`, `clamp_nonnegative`, `compute_variance_amount`, `dec_qty`), `app.modules.assurance.models`, `find_existing_evaluation_by_fingerprint`, `app.modules.integrations.normalizer` (`UOM_SYNONYM_MAP`, `EXACT_UOM_CONVERSIONS`), `app.core.audit.write_audit_log`, `app.core.security`, and existing `assurance_runs` / `assurance_checks` tables.
3. **No New Alembic Migration Required:** Migration `0005_services_assurance` already added `work_order_id`, `service_entry_sheet_id`, and `SERVICE_*` `evaluation_scope` values (`SERVICE_WORK_ORDER`, `SERVICE_ENTRY_SHEET`, `SERVICE_INVOICE`, `SERVICE_PERIOD`) to `assurance_runs`.
4. **SLA Waiver Mutation API Deferred (Per Section 10):** Deterministic SLA credit eligibility and calculation are implemented. Waiver mutation/approval APIs are deferred because `approval_workflows` does not yet carry a dedicated `service_sla_measurement_id` FK or dual-step waiver approval model. Existing `service:manage_sla_waiver` permission remains registered in `security.py`.
5. **No Automatic Downstream Side Effects:** Evaluations never create `AssuranceCase` rows, payment blocks, invoice holds, or supplier-facing actions, and never mutate canonical source records.
6. **Post-Commit RLS Safety:** Evaluation snapshots are serialized to plain dicts before `db.commit()` so SQLAlchemy's default `expire_on_commit=True` cannot trigger post-commit `ObjectDeletedError` when connections return to the pool under non-superuser `scc_app` RLS.

---

## 3. Files Inspected

- `backend/app/models/services.py` (all 9 Services canonical models)
- `backend/app/models/canonical.py`, `backend/app/models/entities.py`
- `backend/app/modules/assurance/models.py`, `financial_calculator.py`, `result_repository.py`, `schemas.py`, `engine.py`, `evidence_loader.py`, `evidence_validator.py`, `price_reconciliation.py`, `rules.py`
- `backend/app/api/v1/assurance.py`, `backend/app/main.py`
- `backend/app/core/audit.py`, `backend/app/core/security.py`, `backend/app/seed.py`
- `backend/app/modules/integrations/normalizer.py`
- `backend/tests/conftest.py`, `backend/tests/test_financial_assurance_2c3.py`, `backend/tests/test_services_schema_and_ingestion_2d2a.py`

---

## 4. Files Created

### Services Assurance Engine (`backend/app/modules/assurance/services/`)
1. `backend/app/modules/assurance/services/__init__.py`
2. `backend/app/modules/assurance/services/schemas.py`
3. `backend/app/modules/assurance/services/service_calculator.py`
4. `backend/app/modules/assurance/services/evidence_loader.py`
5. `backend/app/modules/assurance/services/evidence_validator.py`
6. `backend/app/modules/assurance/services/acceptance_reconciliation.py`
7. `backend/app/modules/assurance/services/rate_reconciliation.py`
8. `backend/app/modules/assurance/services/sla_calculator.py`
9. `backend/app/modules/assurance/services/invoice_reconciliation.py`
10. `backend/app/modules/assurance/services/payment_reconciliation.py`
11. `backend/app/modules/assurance/services/rule_registry.py`
12. `backend/app/modules/assurance/services/rules.py`
13. `backend/app/modules/assurance/services/result_repository.py`
14. `backend/app/modules/assurance/services/engine.py`

### API Router
15. `backend/app/api/v1/services_assurance.py`

### Tests
16. `backend/tests/test_services_assurance_engine_2d2b.py`
17. `backend/tests/test_services_assurance_api_2d2b.py`

### Documentation
18. `docs/architecture/task_2d_2b_implementation_report.md`

---

## 5. Files Modified

1. `backend/app/main.py` — imported and registered `services_assurance.router` under `/api/v1` (+2 lines).
2. `backend/tests/test_services_schema_and_ingestion_2d2a.py` — stability fix in `_seed_services_graph_for_org` to call `db.flush()` and capture scalar IDs before `db.commit()` (preventing pool-order `ObjectDeletedError` under `expire_on_commit=True` + RLS when running the full 38-test suite).

> **Untouched:** Migrations `0001`–`0005`, `money.py`, `governance.py`, all Goods Assurance engine files and 20 rules, and all frontend files (`src/`, `package.json`).

---

## 6. Services Engine Design

Pipeline orchestrated by `engine.py` (`evaluate_work_order`, `evaluate_entry_sheet`, `evaluate_service_invoice`):

1. **Tenant-scoped Evidence Loading (`evidence_loader.py`):** Batch queries under `set_rls_org_context(db, organization_id)` with deterministic ordering and SHA-256 `compute_service_evidence_fingerprint`.
2. **Repeatability Check:** Reuses the persisted `assurance_runs` snapshot when `(organization_id, evidence_fingerprint, evaluation_scope, rule_version)` matches (unless `force_new_run=True`), returning `reusedExistingRun: true`.
3. **Evidence Validation (`evidence_validator.py`):** Classifies items across `VERIFIED | UNVERIFIED | MISSING | CONTRADICTORY | UNRESOLVED_MAPPING | INVALID`; excludes unverified `AI_PROPOSED` correlation links from authoritative math; surfaces `CONTRADICTS_CONTRACT` emails, open `quarantined_records` (`INTEGRATION_FAILURE`), missing contracts, currency mismatches, and missing provenance.
4. **Delivery & Acceptance (`acceptance_reconciliation.py`)**
5. **Contractual Rate Resolution (`rate_reconciliation.py`)**
6. **Invoice Reconciliation & Mixed Allocation (`invoice_reconciliation.py`)**
7. **SLA Clock & Credit Evaluation (`sla_calculator.py`)**
8. **Payment Reconciliation (`payment_reconciliation.py`)**
9. **61-Rule Deterministic Evaluation (`rules.py` / `rule_registry.py`)**
10. **5-Pillar Completeness & Outcome Classification:** 20% each for Contract, WorkOrder/PO, Active SES/Milestone, Complete Acceptance, Active Service/Mixed Invoice. Overall outcome: `COMPLIANT | POTENTIAL_DISCREPANCY | REVIEW_REQUIRED | INSUFFICIENT_EVIDENCE`.
11. **Persistence & Audit (`result_repository.py`):** Writes `assurance_runs` (`business_module="Services Assurance"`), `assurance_checks` (61 rows), and append-only `audit_logs` (`SERVICES_ASSURANCE_EVALUATED`).

---

## 7. Complete `RULE-SVC-*` Registry (`2d2b.v1` — 61 Rules)

| Rule ID | Category | Default Severity | Name | Evaluation Logic |
|---|---|---|---|---|
| `RULE-SVC-DEL-MISSING-WO-01` | DELIVERY | MEDIUM | Work Order Missing or Unresolved | `evidence.work_order is None` |
| `RULE-SVC-DEL-UNFULFILLED-02` | DELIVERY | MEDIUM | Service Commitment Not Fulfilled | `remaining_authorized_qty > 0 or (milestones_total > 0 and milestones_accepted < milestones_total)` |
| `RULE-SVC-DEL-EXCESS-SUB-03` | DELIVERY | HIGH | Submitted Service Quantity Exceeds Authorized Quantity | `excess_submitted_qty > 0` |
| `RULE-SVC-DEL-ACC-BELOW-SUB-04` | DELIVERY | LOW | Accepted Quantity Below Submitted Quantity | `submitted_qty > 0 and accepted_qty < submitted_qty` |
| `RULE-SVC-DEL-REJECTED-05` | DELIVERY | HIGH | Rejected Service Quantity | `rejected_qty > 0 or milestones_rejected > 0` |
| `RULE-SVC-DEL-PENDING-ACC-06` | DELIVERY | MEDIUM | Pending Service Acceptance | `pending_qty > 0 or milestones_pending > 0` |
| `RULE-SVC-DEL-MISSING-SES-07` | DELIVERY | MEDIUM | Missing Service Entry Sheet | `active_ses_count == 0 and milestones_total == 0` |
| `RULE-SVC-DEL-DUP-SES-08` | DELIVERY | HIGH | Duplicate Service Entry Sheet or Line | `duplicate_ses_count > 0 or duplicate_ses_line_count > 0` |
| `RULE-SVC-DEL-MISSING-CERT-09` | DELIVERY | MEDIUM | Missing Completion Evidence | `missing_completion_evidence_count > 0` |
| `RULE-SVC-DEL-MS-NOT-ACH-10` | DELIVERY | MEDIUM | Milestone Not Achieved | `milestones_pending > 0 or milestones_rejected > 0` |
| `RULE-SVC-DEL-MS-NO-EVID-11` | DELIVERY | MEDIUM | Milestone Achieved Without Supporting Evidence | `milestones_without_evidence > 0` |
| `RULE-SVC-DEL-TS-MISMATCH-12` | DELIVERY | HIGH | Timesheet Quantity Mismatch | `timesheet_mismatch_hours > 0` |
| `RULE-SVC-DEL-TS-UNAPPR-13` | DELIVERY | MEDIUM | Unapproved Timesheet | `timesheet_unapproved_count > 0` |
| `RULE-SVC-DEL-PERIOD-MISM-14` | DELIVERY | HIGH | Service Period Mismatch | `service_period_mismatch_count > 0` |
| `RULE-SVC-RATE-DIFF-01` | RATE | HIGH | Service Rate Differs From Contractual Rate | `any(abs(source_vs_contract_delta) > allowed_tol)` |
| `RULE-SVC-RATE-MISSING-RC-02` | RATE | HIGH | Missing Applicable Rate Card | `any(resolution_status == 'MISSING')` |
| `RULE-SVC-RATE-EFF-DATE-03` | RATE | HIGH | Rate Card Outside Effective Dates | `any(resolution_status in ('EXPIRED', 'FUTURE_EFFECTIVE'))` |
| `RULE-SVC-RATE-OVERLAP-04` | RATE | HIGH | Overlapping Active Rate Cards | `has_overlapping_rate_cards or any(resolution_status == 'CONFLICTING')` |
| `RULE-SVC-RATE-UOM-MISM-05` | RATE | HIGH | Incorrect Billing Unit | `any(resolution_status == 'UOM_INCOMPATIBLE')` |
| `RULE-SVC-RATE-MODEL-MISM-06` | RATE | HIGH | Incorrect Billing Model | `any(resolution_status == 'MODEL_MISMATCH')` |
| `RULE-SVC-RATE-OVERTIME-07` | RATE | HIGH | Overtime Rate Discrepancy | `has_overtime_discrepancy` |
| `RULE-SVC-RATE-TIERED-08` | RATE | MEDIUM | Tiered Pricing Discrepancy | `has_tiered_discrepancy` |
| `RULE-SVC-RATE-LOCATION-09` | RATE | MEDIUM | Location-Specific Rate Discrepancy | `has_location_discrepancy or COND-SVC-RATE-LOCATION-MISMATCH` |
| `RULE-SVC-RATE-UNRESOLVED-10` | RATE | HIGH | Contract Price Cannot Be Resolved | `any(blocks_payable)` |
| `RULE-SVC-RATE-PO-CTR-MISM-11` | RATE | MEDIUM | Purchase Order and Contract Rate Mismatch | `any(po_vs_contract_delta != 0)` |
| `RULE-SVC-INV-DUPLICATE-01` | INVOICE | CRITICAL | Duplicate Invoice | `duplicate_invoice_count > 0` |
| `RULE-SVC-INV-DUP-LINE-02` | INVOICE | HIGH | Duplicate Invoice Line | `duplicate_invoice_line_count > 0` |
| `RULE-SVC-INV-QTY-EXCEED-03` | INVOICE | HIGH | Invoice Quantity Exceeds Supported Service Quantity | `unsupported_or_excess + pending_hold + rejected_hold > 0` |
| `RULE-SVC-INV-RATE-EXCEED-04` | INVOICE | HIGH | Invoice Unit Rate Exceeds Contractual Rate | `price_discrepancy > 0` |
| `RULE-SVC-INV-AMT-EXCEED-05` | INVOICE | HIGH | Invoice Amount Exceeds Accepted Service Value | `gross_service_invoice_amount > accepted_service_value` |
| `RULE-SVC-INV-PERIOD-MISM-06` | INVOICE | MEDIUM | Invoice Period Does Not Match Service Period | `invoice_period_mismatch_count > 0` |
| `RULE-SVC-INV-UNSUPP-LINE-07` | INVOICE | HIGH | Unsupported Invoice Line | `unsupported_line_count > 0` |
| `RULE-SVC-INV-NO-SES-REF-08` | INVOICE | MEDIUM | Missing Service Entry Line Reference | `missing_ses_line_ref_count > 0` |
| `RULE-SVC-INV-NO-WO-REF-09` | INVOICE | LOW | Missing Work Order Reference | `missing_wo_ref_count > 0` |
| `RULE-SVC-INV-MIXED-ALLOC-10` | INVOICE | HIGH | Mixed Goods and Services Invoice Allocation Mismatch | `mixed_allocation_mismatch_count > 0` |
| `RULE-SVC-INV-CREDIT-MISM-11` | INVOICE | MEDIUM | Credit Note Mismatch | `credit_note_mismatch_count > 0` |
| `RULE-SVC-INV-DEBIT-EXP-12` | INVOICE | MEDIUM | Debit Note Exposure | `debit_note_adjustments > 0` |
| `RULE-SVC-INV-FX-MISMATCH-13` | INVOICE | HIGH | Currency Mismatch | `blocks_payable_currency_mismatch` |
| `RULE-SVC-INV-TAX-DISC-14` | INVOICE | MEDIUM | Tax Discrepancy | `tax_discrepancy_count > 0` |
| `RULE-SVC-SLA-RESP-BREACH-01` | SLA | HIGH | Response SLA Breach | `any(type == RESPONSE_TIME_HOURS and breach_status == BREACHED)` |
| `RULE-SVC-SLA-RES-BREACH-02` | SLA | HIGH | Resolution SLA Breach | `any(type == RESOLUTION_TIME_HOURS and breach_status == BREACHED)` |
| `RULE-SVC-SLA-RESP-MET-03` | SLA | INFO | Response Within SLA | `any(type == RESPONSE_TIME_HOURS and breach_status == MET)` |
| `RULE-SVC-SLA-RES-MET-04` | SLA | INFO | Resolution Within SLA | `any(type == RESOLUTION_TIME_HOURS and breach_status == MET)` |
| `RULE-SVC-SLA-MISSING-TS-05` | SLA | MEDIUM | Missing Incident Timestamps | `missing_timestamp_count > 0` |
| `RULE-SVC-SLA-MISSING-DEF-06` | SLA | MEDIUM | Missing SLA Definition | `missing_sla_definition_count > 0` |
| `RULE-SVC-SLA-MISSING-MEAS-07` | SLA | LOW | Missing SLA Measurement Evidence | `missing_measurement_evidence_count > 0 or COND-SVC-MISSING-BUSINESS-CALENDAR` |
| `RULE-SVC-SLA-INVALID-PAUSE-08` | SLA | HIGH | Invalid Clock Pause or Resume | `invalid_pause_count > 0` |
| `RULE-SVC-SLA-UNAPPR-EXCL-09` | SLA | MEDIUM | Unapproved SLA Exclusion | `unapproved_exclusion_count > 0` |
| `RULE-SVC-SLA-REOPENED-10` | SLA | MEDIUM | Reopened Incident | `reopened_incident_count > 0` |
| `RULE-SVC-SLA-OVERLAP-11` | SLA | MEDIUM | Overlapping Incident Measurement | `overlapping_incident_count > 0` |
| `RULE-SVC-SLA-CONFLICT-12` | SLA | MEDIUM | SLA Measurement Conflict | `measurement_conflict_count > 0` |
| `RULE-SVC-SLA-CREDIT-ELIG-13` | SLA | MEDIUM | SLA Credit Eligibility | `total_potential_sla_credit > 0` |
| `RULE-SVC-SLA-CREDIT-UNRES-14` | SLA | MEDIUM | SLA Credit Calculation Unresolved | `credit_unresolved_count > 0` |
| `RULE-SVC-EVID-NO-CONTRACT-01` | EVIDENCE | HIGH | Missing Contract | `blocks_payable_contract_missing` |
| `RULE-SVC-EVID-NO-WO-02` | EVIDENCE | MEDIUM | Missing Work Order | `has_missing_work_order` |
| `RULE-SVC-EVID-NO-ACC-03` | EVIDENCE | MEDIUM | Missing Service Acceptance Evidence | `accepted_qty == 0 and milestones_accepted == 0` |
| `RULE-SVC-EVID-UNVER-CORR-04` | EVIDENCE | LOW | Unverified Correlation | `has_unverified_ai_correlations` |
| `RULE-SVC-EVID-CONTRA-05` | EVIDENCE | MEDIUM | Contradictory Evidence | `has_contradictory_evidence` |
| `RULE-SVC-EVID-QUARANTINE-06` | EVIDENCE | MEDIUM | Quarantined Source Record | `has_open_quarantine_dependencies` |
| `RULE-SVC-EVID-IDENTITY-07` | EVIDENCE | MEDIUM | Unresolved Supplier or Service Identity | `has_unverified_supplier_mapping or blocks_payable_supplier_mismatch` |
| `RULE-SVC-EVID-PROVENANCE-08` | EVIDENCE | LOW | Missing Source Provenance | `has_missing_provenance` |

---

## 8. SLA Clock Calculation Policy

1. Source-recorded UTC-aware timestamps (`opened_at`, `responded_at`, `resolved_at`) are used verbatim; missing required timestamps yield `UNRESOLVED`.
2. Timezone resolution: `Plant.timezone` → `Organization.default_timezone` → `"UTC"` via Python stdlib `zoneinfo.ZoneInfo`.
3. `CALENDAR_HOURS`: exact `(end - start)` seconds divided by `3600` in `Decimal`, quantized to `NUMERIC(18,4)` with `ROUND_HALF_UP`.
4. `BUSINESS_HOURS`: requires an explicit `businessCalendar` dict in `sla_def.raw_metadata["businessCalendar"]` (`workDays`, `startHour`, `endHour`, optional `holidays`). If absent or invalid, returns `UNRESOLVED` (never assumes 9–5).
5. Clock pauses (`incident.raw_metadata["clockPauses"]`) and `excused_downtime_minutes`: validates `resumedAt >= pausedAt`; inverted/malformed pauses emit `RULE-SVC-SLA-INVALID-PAUSE-08`. Only `approved == True` pauses are subtracted; unapproved exclusions are emitted via `RULE-SVC-SLA-UNAPPR-EXCL-09` and never subtracted.
6. Reopened incidents (`reopen_count > 0` or `incident_status == "REOPENED"`) run cumulatively from original `opened_at` to final `resolved_at` minus approved pauses.
7. Overlapping incidents (same `asset_tag` or `work_order_id` with intersecting active windows) are flagged (`RULE-SVC-SLA-OVERLAP-11`) and deduplicated per `sla_definition_id` so overlapping incidents never create duplicate SLA credits.
8. Response and resolution SLAs are evaluated independently.
9. Missing SLA definitions return `UNRESOLVED` (`RULE-SVC-SLA-MISSING-DEF-06`); no default threshold is assumed.
10. Source `ServiceSlaMeasurement` records are preserved verbatim and compared against computed incident metrics (conflict threshold `0.01`); `WAIVED` and `EXCUSED` verification statuses suppress credit eligibility while retaining the original measurement.

---

## 9. Service Delivery and Acceptance Calculations

- Enforces `accepted_qty + rejected_qty + pending_qty = submitted_qty` on every active non-superseded SES line.
- Excludes `is_latest=False`, `SUPERSEDED`, `REVERSED`, and duplicate SES headers/lines from totals so accepted quantities are never counted twice.
- Reports `authorizedQty`, `submittedQty`, `acceptedQty`, `rejectedQty`, `pendingQty`, `remainingAuthorizedQty`, `excessSubmittedQty`, and `completionPct`.
- For `FIXED_FEE`, `MILESTONE`, and `RECURRING_AMC`, sets `isQuantityBased=False` and avoids forcing arbitrary unit-quantity calculations.
- Reconciles timesheet `approved_hours` against SES `HR` `submitted_qty`, tracks unapproved timesheets, verifies completion certificates, and validates SES periods against contract terms.

---

## 10. Rate and Invoice Reconciliation Methodology

- **Rate Resolution:** Evaluates `VERIFIED_ACTIVE` `service_rate_cards` deterministically on the service date, preferring plant-specific cards over org-wide cards, enforcing exact UOM conversions (`EXACT_UOM_CONVERSIONS`; never guesses `DAY ↔ HR`), billing model compatibility, tiered pricing (`raw_metadata["tiers"]`), and overtime/holiday multipliers. Falls back to `Contract.price_schedule` only when no matching rate cards exist. Expired, future-effective, conflicting, missing, or UOM-incompatible rates set `blocksPayable=True`.
- **Invoice Waterfall:** Consumes remaining unbilled capacity on each active SES line strictly in order `accepted → pending → rejected → excess`, isolating positive price variance into `priceDiscrepancy` so `supported + priceDiscrepancy + rejectedHold + pendingHold + excessOrUnsupported + duplicateLine == billedBase`. Supports partial invoices, multi-invoice running capacity, duplicate invoices/lines, credit notes (negative), debit notes (positive), tax discrepancy detection, and milestone-linked lines.

---

## 11. Financial Integrity Safeguards

- Strictly Python `Decimal`, `NUMERIC(18,4)`, and `ROUND_HALF_UP` (zero `float` usage, verified via AST test).
- No automatic FX conversion; currency mismatches block payable.
- All 14 separate mandatory fields populated in `ServiceExposureBreakdown` (`contractualServiceValue`, `authorizedServiceCommitment`, `submittedServiceValue`, `acceptedServiceValue`, `rejectedServiceValue`, `pendingServiceValue`, `unsupportedOrExcessServiceValue`, `invoiceAmount`, `supportedInvoiceAmount`, `priceDiscrepancy`, `potentialSlaCredit`, `confirmedPayments`, `remainingPayableExposure`, `potentialRecoveryExposure`).
- `potentialSlaCredit` is never auto-deducted as an approved credit note or auto-added to `potentialRecoveryExposure`.
- `rejectedServiceValue` is never auto-treated as a recoverable amount unless confirmed payments exceed supported payable.

---

## 12. Mixed Invoice Allocation Strategy

- Shared `MIXED` invoices retain one canonical `supplier_invoices` header.
- Services Assurance evaluates only `charge_type == 'SERVICE'` lines and outputs `MixedInvoiceAllocation` verifying `serviceLinesSubtotal + goodsLinesSubtotal + otherLinesSubtotal == headerSignedSubtotal` (`isBalanced`).
- Shared `payment_references` are allocated proportionally using `serviceShareRatio = serviceLinesSubtotal / headerSignedSubtotal` so shared payments are never double-counted across Goods and Services.

---

## 13. Evidence Provenance and Calculation Trace Design

- Every evidence record is serialized as `ServiceEvidenceItem` (`entityType`, `entityId`, `referenceCode`, `evidenceState`, `sourceSystemId`, `externalRecordId`, `evidenceTimestamp`, `correlationRef`, `note`).
- Every calculation step is appended via shared `TraceCollector` (`stepId`, `formulaId`, `ruleVersion`, `inputs`, `sourceRefs`, `decimalPrecision`, `roundingMode`, `outputAmount`, `currency`, `timestamp`, `evaluationId`).

---

## 14. API Endpoint List and RBAC (`/api/v1/assurance/services`)

| Method | Path | Auth / Permission |
|---|---|---|
| `GET` | `/rules` | Authenticated (`get_current_user`); optional `?category=` |
| `POST` | `/evaluate/work-orders/{work_order_id}` | `require_permission("investigation:run_on_demand")` |
| `POST` | `/evaluate/entry-sheets/{entry_sheet_id}` | `require_permission("investigation:run_on_demand")` |
| `POST` | `/evaluate/invoices/{invoice_id}` | `require_permission("investigation:run_on_demand")` |
| `GET` | `/evaluations` | Authenticated; paginated (`limit`, `offset`, `total`) |
| `GET` | `/evaluations/{evaluation_id}` | Authenticated (tenant-scoped; 404 cross-tenant) |
| `GET` | `/evaluations/{evaluation_id}/findings` | Authenticated; optional `?status=` |
| `GET` | `/evaluations/{evaluation_id}/exposure` | Authenticated |
| `GET` | `/evaluations/{evaluation_id}/sla` | Authenticated |
| `GET` | `/evaluations/{evaluation_id}/trace` | Authenticated |
| `GET` | `/evaluations/{evaluation_id}/evidence` | Authenticated |

---

## 15. Migration Details

No new migration was created or required for Task 2D.2b. Existing migrations `0001`–`0005` are untouched (`head = 0005_services_assurance`).

---

## 16. Test Names and Exact Results (Task 2D.2b)

- `tests/test_services_assurance_engine_2d2b.py::test_delivery_and_acceptance_scenarios` — **PASSED**
- `tests/test_services_assurance_engine_2d2b.py::test_contract_and_rate_reconciliation` — **PASSED**
- `tests/test_services_assurance_engine_2d2b.py::test_invoice_mixed_payments_and_rounding` — **PASSED**
- `tests/test_services_assurance_engine_2d2b.py::test_sla_clocks_pauses_reopen_overlap_and_credits` — **PASSED**
- `tests/test_services_assurance_engine_2d2b.py::test_evidence_states_and_static_security_invariants` — **PASSED**
- `tests/test_services_assurance_api_2d2b.py::test_services_assurance_api_endpoints_and_pagination` — **PASSED**
- `tests/test_services_assurance_api_2d2b.py::test_services_assurance_rbac_and_tenant_isolation` — **PASSED**

**Subtotal:** `7 passed, 0 failed`.

---

## 17. Full Regression Results

### Backend (`pytest` against `supplier_contract_control_test`)
- `test_canonical_schema_2b.py`: `7 passed`
- `test_financial_assurance_2c3.py`: `6 passed`
- `test_integration_runtime_2c2.py`: `7 passed`
- `test_milestone_1.py`: `6 passed`
- `test_services_assurance_api_2d2b.py`: `2 passed`
- `test_services_assurance_engine_2d2b.py`: `5 passed`
- `test_services_schema_and_ingestion_2d2a.py`: `5 passed` *(2 tests initially hit a pre-existing post-commit RLS `ObjectDeletedError` in `_seed_services_graph_for_org` on the full-suite run; fixed by flushing & capturing IDs before `db.commit()` and re-verified `5 passed` in `19.39s`)*
- **Total Backend:** **38 passed, 0 failed**

### Frontend (Read-Only Regression)
- `npm test -- --run` (Vitest): **20 passed, 0 failed** (`3` test files: `moneyMath.test.ts` 5, `sccSourceAdapter.test.ts` 5, `evidenceCorrelationEngine.test.ts` 10)
- `npx tsc --noEmit`: **0 errors** (exit code `0`)
- `npm run build` (`tsc -b && vite build`): **PASSED** in `9.10s` (`2243 modules transformed`)

---

## 18. Known Limitations

- Business-hours SLA evaluation relies on `businessCalendar` stored in `ServiceSlaDefinition.raw_metadata`; no dedicated `business_calendars` table exists yet.
- Tiered rate-card pricing relies on `tiers` stored in `ServiceRateCard.raw_metadata`.
- Mixed-invoice payment attribution uses proportional `serviceShareRatio` when `payment_references` do not specify per-line payment allocations.
- `SERVICE_PERIOD` scope evaluation (batch period-level contract roll-up) is accepted by the schema/repository filter but does not yet expose a dedicated `POST /evaluate/periods` endpoint (only `work-orders`, `entry-sheets`, and `invoices` per Section 13).

---

## 19. Deferred Work

- **Task 2D.3:** Frontend Services Assurance UI wiring (not started).
- SLA waiver mutation & dual-step approval API (requires `service_sla_measurement_id` FK / SoD waiver workflow model).
- Dedicated `business_calendars` table and `POST /evaluate/periods` batch endpoint if needed in a later milestone.
- Real ERP/CMMS/ITSM/EAM/WFM connectors, n8n, MCP, LangGraph, Redis/Celery, OCR/Docling, S3.

---

## 20. Git Commit & Push Confirmation

**Confirmed:** No `git commit`, `git push`, branch switch, reset, or discard was performed. All changes remain local in the working tree awaiting your review and explicit approval before proceeding to Task 2D.3 or committing.
