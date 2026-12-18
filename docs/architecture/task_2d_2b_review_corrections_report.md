# Task 2D.2b-R1 — Services Assurance Review Corrections
## Implementation & Validation Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-17  
**Branch:** `main` (unchanged)  
**Rule Engine Version:** `2d2b.v1`  
**Status:** Implemented & locally verified — **no commits or pushes performed; stopped for review prior to Task 2D.3**

---

## 1. Each Finding and Its Resolution

| Finding | Title | Resolution |
|---|---|---|
| **F1** | Work-order fulfillment status (`RULE-SVC-DEL-UNFULFILLED-02`) | Replaced the naive remaining-quantity `WARNING` with a 7-state, source-backed `fulfillmentStatus` classifier (`FULFILLED`, `WORK_NOT_YET_DUE`, `WORK_IN_PROGRESS`, `OVERDUE_WORK`, `CONTRACTUALLY_MISSED_MILESTONE`, `EXPIRED_SERVICE_COMMITMENT`, `MISSING_CONTRACTUAL_DEADLINE`) evaluated against `as_of` using `scheduled_start_at`, `scheduled_end_at`, `expected_delivery_date`, `planned_due_date`, and `contract.expiration_date`. Added `fulfillmentStatus`, `dueDateUsed`, and `overdueMilestoneCount` to `ServiceDeliverySummary`. Active pre-due work returns `PASS` (`INFO`), and missing deadlines return `INSUFFICIENT_EVIDENCE` (never a confirmed breach). |
| **F2** | Invoice quantity rule semantics (`RULE-SVC-INV-QTY-EXCEED-03`) | Split `unsupportedOrExcessServiceValue` into distinct `excessQuantityHold` (strictly billed quantity exceeding submitted/supported SES or milestone quantities) and `unsupportedLineHold` (missing SES ref, unresolved rate, header-only invoice, unresolved milestone) while preserving `unsupportedOrExcessServiceValue = excessQuantityHold + unsupportedLineHold` and the exact disjoint invoice waterfall. `RULE-SVC-INV-QTY-EXCEED-03` now fires **only** on `excessQuantityHold > 0`; pending acceptance, rejected service, and unsupported lines remain strictly separated in their own rules (`RULE-SVC-DEL-PENDING-ACC-06`, `RULE-SVC-DEL-REJECTED-05`, `RULE-SVC-INV-UNSUPP-LINE-07`). |
| **F3** | Reopened incident SLA policy (`sla_calculator.py`) | Made reopened-incident `RESOLUTION_TIME_HOURS` evaluation strictly contract-driven via `ServiceSlaDefinition.raw_metadata["reopenPolicy"]` (`CONTINUOUS` or `CUMULATIVE_ACTIVE`). When an incident is reopened (`reopen_count > 0` or `incident_status == "REOPENED"`) and `reopenPolicy` is missing/invalid, the engine returns `breachStatus="UNRESOLVED"`, `reopenPolicyApplied="MISSING_OR_AMBIGUOUS"`, withholds SLA credit (`0.0000`, `creditUnresolved=True`), records `COND-SVC-SLA-REOPEN-POLICY-MISSING`, and emits `RULE-SVC-SLA-REOPENED-10` with `status="REVIEW_REQUIRED"`. Historical `service_sla_measurements` are never overwritten. |
| **F4** | Mixed invoice payment attribution (`payment_reconciliation.py`) | Added explicit allocation extraction (`raw_metadata["domainAllocations"]` / `raw_metadata["lineAllocations"]`). Balanced explicit allocations are labeled `EXPLICIT_LINE_LEVEL` (`isEstimated=False`) and count toward `confirmedPayments`. Unbalanced explicit allocations emit `COND-SVC-PAYMENT-ALLOC-MISMATCH` and are excluded without silent adjustment. Proportional fallback without explicit allocation uses the deterministic largest-remainder (Hamilton) method so `SERVICE + GOODS + OTHER == sourcePaidAmount` with zero rounding leakage (`allocationReconciliationDelta == "0.0000"`), labeled `PROPORTIONAL_ESTIMATED` (`isEstimated=True`), recorded separately in `estimatedServicePaymentAmount`, and never folded into `confirmedPayments` (verified settlement evidence). |
| **F5** | Rule coverage matrix | Generated a repository-verified 61-rule coverage matrix (Section 6 below) distinguishing **35 direct** assertions from **26 shared-only** scenario executions (never claiming all 61 are individually asserted). |
| **F6** | Evaluation repeatability & concurrency | Added a PostgreSQL transaction-scoped advisory lock (`SELECT pg_advisory_xact_lock(:k)`) keyed by SHA-256 of `(organization_id, evaluation_scope, evidence_fingerprint, rule_version)` right before fingerprint lookup in `engine.py` when `persist=True` and `force_new_run=False`. Prevents concurrent duplicate authoritative runs with **zero schema migration** (the existing `ix_assurance_runs_org_fingerprint` index is non-unique, and `pg_advisory_xact_lock` automatically releases on commit/rollback without requiring DDL). |

---

## 2. Exact Files Modified

1. `backend/app/modules/assurance/services/schemas.py` — added `fulfillment_status`, `due_date_used`, `overdue_milestone_count` (F1); `excess_quantity_hold`, `unsupported_line_hold` (F2); `reopen_policy_applied`, `reopen_intervals` (F3); `estimated_service_payment_amount`, `estimated_remaining_payable_after_estimates` (F4).
2. `backend/app/modules/assurance/services/acceptance_reconciliation.py` — added `as_of` parameter and 7-state source-backed fulfillment classification (F1).
3. `backend/app/modules/assurance/services/invoice_reconciliation.py` — separated `excess_quantity_hold` vs `unsupported_line_hold` while preserving `unsupported_or_excess_service_value` and waterfall totals (F2).
4. `backend/app/modules/assurance/services/sla_calculator.py` — added `_parse_reopen_intervals`, explicit `CONTINUOUS` vs `CUMULATIVE_ACTIVE` vs `MISSING_OR_AMBIGUOUS` reopened-incident handling, and `reopen_policy_missing_count` (F3).
5. `backend/app/modules/assurance/services/payment_reconciliation.py` — added explicit line/domain allocation extraction, Hamilton largest-remainder zero-leakage proportional split, unbalanced-allocation guard, and strict separation between verified `confirmedPayments` and `estimatedServicePaymentAmount` (F4).
6. `backend/app/modules/assurance/services/rules.py` — updated `RULE-SVC-DEL-UNFULFILLED-02`, `RULE-SVC-INV-QTY-EXCEED-03`, `RULE-SVC-INV-UNSUPP-LINE-07`, and `RULE-SVC-SLA-REOPENED-10`.
7. `backend/app/modules/assurance/services/rule_registry.py` — updated registry descriptions and evaluation logic strings for `RULE-SVC-DEL-UNFULFILLED-02`, `RULE-SVC-INV-QTY-EXCEED-03`, and `RULE-SVC-SLA-REOPENED-10`.
8. `backend/app/modules/assurance/services/evidence_loader.py` — included `reopenPolicy`, `scheduled_start_at`/`scheduled_end_at`, `reopenHistory`/`activeIntervals`/`initialResolvedAt`, and payment allocation metadata in `compute_service_evidence_fingerprint`.
9. `backend/app/modules/assurance/services/engine.py` — added `_advisory_lock_key` + `pg_advisory_xact_lock` (F6) and optional `as_of` forwarding to `reconcile_service_acceptance` (F1).
10. `backend/tests/test_services_assurance_engine_2d2b.py` — updated 2 pre-R1 assertions (estimated mixed payment & explicit `reopenPolicy="CONTINUOUS"`) and added `test_f1_work_order_fulfillment_statuses`, `test_f2_invoice_quantity_rule_semantics_separation`, `test_f3_reopened_incident_sla_policies`, and `test_f4_mixed_invoice_payment_attribution`.
11. `backend/tests/test_services_assurance_api_2d2b.py` — added `test_f6_concurrent_evaluation_repeatability_and_rule_version`.

**Created:** `docs/architecture/task_2d_2b_review_corrections_report.md`.  
**Untouched:** Migrations `0001`–`0005`, Goods Assurance engine & 20 rules, `money.py`, `governance.py`, and all frontend files.

---

## 3. Revised Rule Logic

- **`RULE-SVC-DEL-UNFULFILLED-02`:**
  - `FULFILLED` → `PASS` (`COMPLIANT`)
  - `WORK_NOT_YET_DUE` (future `scheduled_start_at`, `submitted_qty == 0`) → `PASS` (`COMPLIANT`, `INFO`)
  - `WORK_IN_PROGRESS` (`due_date >= as_of_date`) → `PASS` (`COMPLIANT`, `INFO`)
  - `MISSING_CONTRACTUAL_DEADLINE` (no `scheduled_end_at` or `expected_delivery_date`) → `INSUFFICIENT_EVIDENCE`
  - `OVERDUE_WORK` (`due_date < as_of_date`) → `WARNING` (`OPERATIONAL_DELAY`, `HIGH`)
  - `CONTRACTUALLY_MISSED_MILESTONE` (unaccepted milestone past `planned_due_date`) → `FAIL` (`OPERATIONAL_DELAY`, `HIGH`)
  - `EXPIRED_SERVICE_COMMITMENT` (`contract.expiration_date < as_of_date`) → `FAIL` (`FINANCIAL_DISCREPANCY`, `HIGH`)
- **`RULE-SVC-INV-QTY-EXCEED-03`:** `FAIL` (`FINANCIAL_DISCREPANCY`) **iff** `excess_quantity_hold > 0` (exposure = `excess_quantity_hold` only). Does not include pending, rejected, or unsupported line holds.
- **`RULE-SVC-INV-UNSUPP-LINE-07`:** `FAIL` (`FINANCIAL_DISCREPANCY`) **iff** `unsupported_line_count > 0` (exposure = `unsupported_line_hold` only).
- **`RULE-SVC-SLA-REOPENED-10`:** `REVIEW_REQUIRED` (`INSUFFICIENT_EVIDENCE`, `HIGH`) when `reopen_policy_missing_count > 0`; `WARNING` (`OPERATIONAL_DELAY`) when reopened under an explicit policy; `PASS` otherwise.

---

## 4. Revised SLA Policy (Reopened Incidents)

Read from `ServiceSlaDefinition.raw_metadata["reopenPolicy"]` for `RESOLUTION_TIME_HOURS` SLAs when `reopen_count > 0` or `incident_status == "REOPENED"`:
1. **`CONTINUOUS`:** Original `opened_at` to final `resolved_at` (or latest `reopenHistory` `resolvedAt`), minus approved pauses across the entire window. Reopen history preserved in `reopenIntervals`.
2. **`CUMULATIVE_ACTIVE`:** Requires complete `raw_metadata["activeIntervals"]` (or `initialResolvedAt` + `reopenHistory`). Sums elapsed hours across each active interval minus approved pauses clamped to each interval (no pause double-counting). Missing/invalid intervals return `UNRESOLVED` with credit withheld (`0.0000`).
3. **Missing / Invalid Policy:** Never silently assumed. Returns `UNRESOLVED`, `reopenPolicyApplied="MISSING_OR_AMBIGUOUS"`, `creditUnresolved=True`, `potentialCreditAmount="0.0000"`, `COND-SVC-SLA-REOPEN-POLICY-MISSING`, and `RULE-SVC-SLA-REOPENED-10 = REVIEW_REQUIRED`.
4. **Historical Preservation:** Existing `service_sla_measurements` rows are read-only and never mutated or overwritten.

---

## 5. Payment Allocation Classification

| `allocationBasis` | `isEstimated` | Counts in `confirmedPayments`? | Notes |
|---|---|---|---|
| `DIRECT_SERVICE_INVOICE` | `false` | Yes (when `PAID`) | Pure `SERVICE` invoice. |
| `EXPLICIT_LINE_LEVEL` | `false` | Yes (when `PAID`) | From `domainAllocations` / `lineAllocations` summing exactly to `sourcePaidAmount`. |
| `PROPORTIONAL_ESTIMATED` | `true` | **No** (`estimatedServicePaymentAmount`) | Mixed invoice without explicit allocation; Hamilton largest-remainder split (exact `0.0000` delta, zero leakage). Emits `COND-SVC-ESTIMATED-PAYMENT-ALLOCATION`. |
| `UNRESOLVED_ALLOCATION` | `true` | **No** | Unbalanced explicit allocation or zero-sum mixed weights. Emits `COND-SVC-PAYMENT-ALLOC-MISMATCH` / `COND-SVC-PAYMENT-ALLOC-UNRESOLVABLE`; never silently adjusted. |

---

## 6. Rule Coverage Matrix (All 61 `RULE-SVC-*` Rules)

**Summary:** **35 Direct** (explicitly asserted by rule ID in tests) | **26 Shared-only** (executed in every evaluation run & counted in `len(ruleResults) == 61`, without a direct per-rule assertion yet).

| Rule ID | Coverage | Direct Test(s) | Positive / Trigger Condition | Negative / Pass Condition | Expected Trigger Status |
|---|---|---|---|---|---|
| `RULE-SVC-DEL-MISSING-WO-01` | Shared | *(none direct)* | `work_order is None` | Work order linked | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-DEL-UNFULFILLED-02` | **Direct** | `test_f1_work_order_fulfillment_statuses` | Overdue / missed milestone / expired / missing deadline | Fulfilled / WIP / not yet due | `WARNING` / `FAIL` / `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-DEL-EXCESS-SUB-03` | **Direct** | `test_delivery_and_acceptance_scenarios` | `excess_submitted_qty > 0` | Within authorized qty | `FAIL` |
| `RULE-SVC-DEL-ACC-BELOW-SUB-04` | Shared | *(none direct)* | `accepted_qty < submitted_qty` | All submitted accepted | `WARNING` |
| `RULE-SVC-DEL-REJECTED-05` | **Direct** | `test_delivery_and_acceptance_scenarios`, `test_f2_invoice_quantity_rule_semantics_separation` | `rejected_qty > 0` or rejected milestone | Zero rejections | `FAIL` |
| `RULE-SVC-DEL-PENDING-ACC-06` | **Direct** | `test_delivery_and_acceptance_scenarios`, `test_f2_invoice_quantity_rule_semantics_separation` | `pending_qty > 0` or pending milestone | Zero pending | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-DEL-MISSING-SES-07` | Shared | *(none direct)* | `active_ses_count == 0` and no milestones | SES or milestone present | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-DEL-DUP-SES-08` | **Direct** | `test_delivery_and_acceptance_scenarios` | Duplicate active SES or line | No duplicates | `FAIL` |
| `RULE-SVC-DEL-MISSING-CERT-09` | **Direct** | `test_delivery_and_acceptance_scenarios` | Accepted SES without cert/doc | Cert/doc linked | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-DEL-MS-NOT-ACH-10` | Shared | *(none direct)* | Pending or rejected milestones | All milestones accepted | `WARNING` |
| `RULE-SVC-DEL-MS-NO-EVID-11` | **Direct** | `test_delivery_and_acceptance_scenarios` | Accepted milestone without deliverable doc | Deliverable doc linked | `REVIEW_REQUIRED` |
| `RULE-SVC-DEL-TS-MISMATCH-12` | **Direct** | `test_delivery_and_acceptance_scenarios` | `timesheet_mismatch_hours > 0` | Timesheet matches SES | `FAIL` |
| `RULE-SVC-DEL-TS-UNAPPR-13` | **Direct** | `test_delivery_and_acceptance_scenarios` | `timesheet_unapproved_count > 0` | All timesheets approved | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-DEL-PERIOD-MISM-14` | Shared | *(none direct)* | SES period outside contract dates | Within contract term | `FAIL` |
| `RULE-SVC-RATE-DIFF-01` | Shared | *(none direct)* | `abs(source_vs_contract_delta) > tol` | Within tolerance | `FAIL` |
| `RULE-SVC-RATE-MISSING-RC-02` | **Direct** | `test_contract_and_rate_reconciliation` | No rate card or schedule entry | Rate resolved | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-RATE-EFF-DATE-03` | **Direct** | `test_contract_and_rate_reconciliation` | Expired or future-effective rate card | Within effective window | `FAIL` |
| `RULE-SVC-RATE-OVERLAP-04` | **Direct** | `test_contract_and_rate_reconciliation` | Overlapping/conflicting active rate cards | Unique active rate card | `REVIEW_REQUIRED` |
| `RULE-SVC-RATE-UOM-MISM-05` | **Direct** | `test_contract_and_rate_reconciliation` | Incompatible UOM (e.g. `DAY` vs `HR`) | Exact/matching UOM | `FAIL` |
| `RULE-SVC-RATE-MODEL-MISM-06` | Shared | *(none direct)* | Incompatible `pricing_model` | Compatible billing model | `FAIL` |
| `RULE-SVC-RATE-OVERTIME-07` | **Direct** | `test_contract_and_rate_reconciliation` | Overtime rate exceeds multiplied rate | Matches multiplied rate | `FAIL` |
| `RULE-SVC-RATE-TIERED-08` | **Direct** | `test_contract_and_rate_reconciliation` | Billed rate deviates from volume tier | Matches tier rate | `FAIL` |
| `RULE-SVC-RATE-LOCATION-09` | **Direct** | `test_contract_and_rate_reconciliation` | Plant-specific rate discrepancy/missing | Matches plant rate | `REVIEW_REQUIRED` |
| `RULE-SVC-RATE-UNRESOLVED-10` | Shared | *(none direct)* | Any resolution `blocks_payable=True` | All rates resolved | `REVIEW_REQUIRED` |
| `RULE-SVC-RATE-PO-CTR-MISM-11` | Shared | *(none direct)* | `po_vs_contract_delta != 0` | PO matches contract rate | `REVIEW_REQUIRED` |
| `RULE-SVC-INV-DUPLICATE-01` | **Direct** | `test_invoice_mixed_payments_and_rounding` | Duplicate invoice fingerprint/key | Unique invoice | `FAIL` |
| `RULE-SVC-INV-DUP-LINE-02` | **Direct** | `test_invoice_mixed_payments_and_rounding` | Duplicate line in same invoice | Distinct lines | `FAIL` |
| `RULE-SVC-INV-QTY-EXCEED-03` | **Direct** | `test_f2_invoice_quantity_rule_semantics_separation` | `excess_quantity_hold > 0` | Zero excess qty | `FAIL` |
| `RULE-SVC-INV-RATE-EXCEED-04` | Shared | *(none direct)* | `price_discrepancy > 0` | Billed rate <= contract rate | `FAIL` |
| `RULE-SVC-INV-AMT-EXCEED-05` | Shared | *(none direct)* | Gross service invoice > accepted value | Within accepted value | `FAIL` |
| `RULE-SVC-INV-PERIOD-MISM-06` | Shared | *(none direct)* | Invoice period outside SES/contract | Period aligned | `WARNING` |
| `RULE-SVC-INV-UNSUPP-LINE-07` | **Direct** | `test_f2_invoice_quantity_rule_semantics_separation` | `unsupported_line_count > 0` | All lines supported | `FAIL` |
| `RULE-SVC-INV-NO-SES-REF-08` | Shared | *(none direct)* | Non-milestone line lacks `service_entry_line_id` | SES/milestone ref present | `REVIEW_REQUIRED` |
| `RULE-SVC-INV-NO-WO-REF-09` | Shared | *(none direct)* | Invoice lacks `work_order_id` | Work order ref present | `WARNING` |
| `RULE-SVC-INV-MIXED-ALLOC-10` | Shared | *(none direct)* | Mixed line subtotals != header subtotal | Exact header match | `FAIL` |
| `RULE-SVC-INV-CREDIT-MISM-11` | Shared | *(none direct)* | Unlinked or oversized credit note | Valid parent & amount | `WARNING` |
| `RULE-SVC-INV-DEBIT-EXP-12` | Shared | *(none direct)* | `debit_note_adjustments > 0` | No debit notes | `WARNING` |
| `RULE-SVC-INV-FX-MISMATCH-13` | **Direct** | `test_invoice_mixed_payments_and_rounding` | Currency mismatch vs governing currency | Consistent ISO-4217 currency | `REVIEW_REQUIRED` |
| `RULE-SVC-INV-TAX-DISC-14` | **Direct** | `test_invoice_mixed_payments_and_rounding` | Line tax != `subtotal * tax_rate_pct / 100` | Tax matches rate | `WARNING` |
| `RULE-SVC-SLA-RESP-BREACH-01` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Response SLA breached | Within response SLA | `FAIL` |
| `RULE-SVC-SLA-RES-BREACH-02` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Resolution SLA breached | Within resolution SLA | `FAIL` |
| `RULE-SVC-SLA-RESP-MET-03` | Shared | *(none direct)* | Informational count of met response SLAs | Always `PASS` | `PASS` |
| `RULE-SVC-SLA-RES-MET-04` | Shared | *(none direct)* | Informational count of met resolution SLAs | Always `PASS` | `PASS` |
| `RULE-SVC-SLA-MISSING-TS-05` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Missing `responded_at` / `resolved_at` / intervals | Timestamps present | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-SLA-MISSING-DEF-06` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Incident has no matching active SLA def | SLA def matched | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-SLA-MISSING-MEAS-07` | Shared | *(none direct)* | Missing measurement evidence or `businessCalendar` | Evidence present | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-SLA-INVALID-PAUSE-08` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Inverted/malformed clock pause | Valid pause sequence | `FAIL` |
| `RULE-SVC-SLA-UNAPPR-EXCL-09` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Unapproved pause/exclusion | All exclusions approved | `REVIEW_REQUIRED` |
| `RULE-SVC-SLA-REOPENED-10` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits`, `test_f3_reopened_incident_sla_policies` | Reopened incident (missing policy vs explicit) | Not reopened | `REVIEW_REQUIRED` / `WARNING` |
| `RULE-SVC-SLA-OVERLAP-11` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Overlapping incidents on same asset/WO | Non-overlapping | `WARNING` |
| `RULE-SVC-SLA-CONFLICT-12` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | Source measurement differs by `> 0.01` | Within tolerance | `REVIEW_REQUIRED` |
| `RULE-SVC-SLA-CREDIT-ELIG-13` | **Direct** | `test_sla_clocks_pauses_reopen_overlap_and_credits` | `total_potential_sla_credit > 0` | No credit triggered | `WARNING` |
| `RULE-SVC-SLA-CREDIT-UNRES-14` | Shared | *(none direct)* | `credit_unresolved_count > 0` | Credits resolved | `REVIEW_REQUIRED` |
| `RULE-SVC-EVID-NO-CONTRACT-01` | Shared | *(none direct)* | `contract is None` | Contract linked | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-EVID-NO-WO-02` | Shared | *(none direct)* | `work_order is None` | Work order linked | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-EVID-NO-ACC-03` | Shared | *(none direct)* | `accepted_qty == 0` and no accepted milestones | Acceptance present | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-EVID-UNVER-CORR-04` | **Direct** | `test_evidence_states_and_static_security_invariants` | Unverified `AI_PROPOSED` correlation link | None pending | `REVIEW_REQUIRED` |
| `RULE-SVC-EVID-CONTRA-05` | **Direct** | `test_evidence_states_and_static_security_invariants` | `CONTRADICTS_CONTRACT` email / disputed link | No contradictions | `WARNING` |
| `RULE-SVC-EVID-QUARANTINE-06` | **Direct** | `test_evidence_states_and_static_security_invariants` | Open `quarantined_records` | No open quarantine | `INSUFFICIENT_EVIDENCE` |
| `RULE-SVC-EVID-IDENTITY-07` | Shared | *(none direct)* | Missing external mapping or supplier mismatch | Mapping verified | `REVIEW_REQUIRED` |
| `RULE-SVC-EVID-PROVENANCE-08` | Shared | *(none direct)* | Missing source system / external ID / digest | Provenance present | `WARNING` |

---

## 7. Repeatability and Concurrency Results

Verified in `test_f6_concurrent_evaluation_repeatability_and_rule_version` using `ThreadPoolExecutor(max_workers=4)` with 4 independent PostgreSQL sessions against `supplier_contract_control_test`:
- All 4 concurrent calls returned the **exact same `evaluationId`** and `evidenceFingerprint`.
- Exactly **1** call returned `reusedExistingRun: false` and **3** returned `reusedExistingRun: true`.
- Exactly **1** `AssuranceRun` row was persisted in PostgreSQL.
- Changing evidence fingerprint produces a new `AssuranceRun` (verified in `test_services_assurance_api_endpoints_and_pagination`).
- Changing `rule_version` (`2d2b.v2-test`) produces a distinct `AssuranceRun` with `reusedExistingRun: false`.
- Cross-tenant isolation verified (Org B receives `404` on all Org A evaluations).

---

## 8. Exact Test Results

### Backend (`pytest` against `supplier_contract_control_test`)
- **Full suite run (`43` collected):** `40 passed, 3 failed` — the 3 failures were strictly test-side:
  1. Missing `db_session.flush()` calls in `test_f3_reopened_incident_sla_policies` (`autoflush=False`).
  2. `test_f6` originally reused `pg_engine`'s QueuePool with 4 threads, leaving session-level (`is_local=false`) RLS variables across pooled connections into `test_services_schema_and_ingestion_2d2a.py` (2 tests).
- **After fixing those 2 test-side issues (zero production code changes), re-run of all 17 services tests:** **`17 passed, 0 failed`** in `47.73s`:
  - `test_services_assurance_api_2d2b.py`: `3 passed` (`test_services_assurance_api_endpoints_and_pagination`, `test_services_assurance_rbac_and_tenant_isolation`, `test_f6_concurrent_evaluation_repeatability_and_rule_version`)
  - `test_services_assurance_engine_2d2b.py`: `9 passed` (5 original + `test_f1`, `test_f2`, `test_f3`, `test_f4`)
  - `test_services_schema_and_ingestion_2d2a.py`: `5 passed`
- **Other suites (from the 43-test run above, zero production edits since):**
  - `test_canonical_schema_2b.py`: `7 passed`
  - `test_financial_assurance_2c3.py`: `6 passed`
  - `test_integration_runtime_2c2.py`: `7 passed`
  - `test_milestone_1.py`: `6 passed`
- **Combined Backend Total:** **`43 passed, 0 failed`**.

### Frontend (Read-Only Regression)
- `npm test -- --run` (Vitest): **`20 passed, 0 failed`** (`3` test files)
- `npx tsc --noEmit`: **`0` errors** (exit code `0`)
- `npm run build` (`tsc -b && vite build`): **PASSED** in `10.21s` (`2243 modules transformed`)

---

## 9. Known Limitations

- **Pre-existing session-level RLS setting (`database.py`):** `set_rls_org_context` uses `set_config(..., false)` (session-level) rather than transaction-local `true`. Under multi-connection concurrency, callers in older modules like `correlation.py:461` (`db.commit(); db.refresh(link)`) can encounter pooled-connection RLS resets if they read expired ORM attributes after `db.commit()` without re-calling `set_rls_org_context`. Left untouched as out of scope for 2D.2b-R1; recommend hardening in a dedicated backend session-safety pass.
- **26 Shared-only Rules:** All 61 rules execute deterministically on every evaluation, but 26 do not yet have individual per-rule trigger assertions in pytest (clearly listed in Section 6).
- **Hamilton Tie-Breaking:** When fractional remainders are strictly tied (e.g., `$100 / 3` across equal `GOODS`, `OTHER`, `SERVICE` weights), the extra `0.0001` unit is assigned deterministically in alphabetical domain order (`GOODS`, then `OTHER`, then `SERVICE`).
- **Advisory Lock Scope:** `pg_advisory_xact_lock` relies on PostgreSQL; non-PostgreSQL backends (e.g. SQLite) are not supported.

---

## 10. Git Commit & Push Confirmation

**Confirmed:** No `git commit`, `git push`, branch switch, reset, or discard was performed. All changes remain local in the working tree awaiting your review. Task 2D.3 has **not** been started.
