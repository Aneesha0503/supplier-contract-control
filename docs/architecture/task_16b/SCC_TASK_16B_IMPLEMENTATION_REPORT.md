# SCC Task 16B — No-Migration C01 Temporal Contract Price & Case Escalation Bridge Implementation Report

**Outcome:** **PASS**  
**Date:** 2026-12-29  
**Starting Commit:** `d6fa8e9dcccbc280a8a907aa4d39f9c3927d2065` (`main`)  
**Database Schema Level Verified:** `0011_scc_app_privilege_parity` (ZERO new migrations created or executed)  
**Aligned Capabilities:** Capability 3 (Compliance Engine), Capability 4 (Contract Knowledge Model)  
**Aligned v4 Domains:** `contract` (`contract_versions`, `contract_amendments`, `contract_authority_resolutions`), `assurance` (`evaluation_runs`, `findings`, `assurance_cases`), `evidence` (`evidence_items`, `correlation_links`), `platform` (`audit_events`)

---

## 1. Files Created & Modified

| File | Action | Purpose |
|---|---|---|
| `backend/app/modules/assurance/temporal_authority.py` | Created | Application-layer bridge reusing `PostgresContractKnowledgeRepository` + `ContractAuthorityEngine` to determine `transaction_date` (`PO.order_date -> Invoice.invoice_date -> fallback`), resolve the authoritative executed `contract_version` and effective executed `contract_amendments`, preserve unsigned drafts/future amendments as visible non-binding evidence, and surface overlapping executed amendments as `CONFLICTED`. |
| `backend/app/modules/assurance/models.py` | Modified | Added `contract_version_id` and `temporal_authority` snapshot fields to `AssuranceEvaluationResult` and `to_snapshot_dict()`. |
| `backend/app/modules/assurance/evidence_loader.py` | Modified | Loaded `TemporalContractAuthorityContext` in `_load_bundle()` under tenant RLS and included temporal authority metadata (`status`, `versionId`, `appliedAmendments`, `txDate`, `conflicts`) in `compute_evidence_fingerprint()`. |
| `backend/app/modules/assurance/price_reconciliation.py` | Modified | Layered base executed `contract_version` prices + executed effective `contract_amendments` overrides using exact Python `Decimal`; never guesses when `overall_authority_status == "CONFLICTED"` (emits `COND-CONFLICTING-CONTRACT-AMENDMENT`, `blocks_payable=True`); preserves non-binding draft/future amendment `EvidenceRef`s; falls back cleanly to static `Contract.price_schedule` when a legacy contract has no version/amendment rows. |
| `backend/app/modules/assurance/engine.py` | Modified | Passed `contract_version_id`, `temporal_authority`, and temporal `evidence_refs` into `AssuranceEvaluationResult` and aggregated provenance. |
| `backend/app/modules/assurance/result_repository.py` | Modified | Persisted `result.contract_version_id` into existing `assurance_runs.contract_version_id` column (`0011`). |
| `backend/app/modules/cases/escalation.py` | Created | Idempotent, transactionally atomic (`db.begin_nested()`) `escalate_check_to_case()` service reusing existing `assurance_cases`, `evidence_items`, `correlation_links`, and `audit_logs` under `scc_app` RLS and `case:create` RBAC. |
| `backend/app/api/v1/assurance.py` | Modified | Exposed `contractVersionId` in `_ser_run_summary()` and added thin route `POST /api/v1/assurance/evaluations/{evaluation_id}/checks/{check_id}/escalate` guarded by `require_permission("case:create")`. |
| `backend/tests/test_c01_temporal_price_and_case_escalation_16b.py` | Created | Disposable `0011` PostgreSQL proof suite verifying all 12 domain, persistence, rollback, restart-survival, and cross-tenant RLS criteria under `scc_app`. |

---

## 2. Discrepancies Noted vs Task 16A Assumptions (Section 5)

1. `resolve_authority(...)` lives on `ContractKnowledgeService` (delegating to `ContractAuthorityEngine.resolve(...)` over `PostgresContractKnowledgeRepository`), rather than directly on `PostgresContractKnowledgeRepository`. `temporal_authority.py` reuses `PostgresContractKnowledgeRepository(db)` + `ContractAuthorityEngine()` directly so both user-initiated and system evaluations work without duplicating authority logic.
2. `backend/app/modules/cases/` previously contained only `fsm.py` and `__init__.py` (case CRUD lives in `backend/app/api/v1/cases.py`). The new escalation service was cleanly placed in `backend/app/modules/cases/escalation.py` and wired through a thin route in `backend/app/api/v1/assurance.py`.

---

## 3. Temporal Authority & Deterministic Financial Reconciliation Details

- **Authoritative Transaction Date Precedence:**
  1. `PurchaseOrder.order_date` (`PURCHASE_ORDER.order_date`)
  2. `target_invoice.invoice_date` (`SUPPLIER_INVOICE.invoice_date`)
  3. Earliest active `SupplierInvoice.invoice_date` (`SUPPLIER_INVOICE.invoice_date`)
  4. `date.today()` (`EVALUATION_DATE_FALLBACK`)
- **Sample Verified C01 Calculation (`test_01`, disposable `0011` PG DB):**
  - Contract `CTR-16B-001` base executed `v1.0` (effective `2026-01-01`): `SKU-ALLOY-01 = $2,950.0000/MT`.
  - Executed `AMD-2026-001` (effective `2026-03-01`): reduces `SKU-ALLOY-01` to `$2,810.0000/MT`.
  - Unsigned draft `AMD-DRAFT-002` (effective `2026-02-01`, `$3,300.0000/MT`) & Future executed `AMD-FUTURE-003` (effective `2026-09-01`, `$2,700.0000/MT`): preserved visibly in `temporalAuthority.nonBindingAmendments` (`evidenceState="UNVERIFIED"`), NEVER alter binding price.
  - **Feb PO (`2026-02-15`, 10 MT @ `$2,950.0000`):** resolves `$2,950.0000` (`priceBasis="CONTRACT_VERSION"`), `overallOutcome="COMPLIANT"`.
  - **Mar PO (`2026-03-10`, 20 MT @ `$2,810.0000`; Invoice bills old `$2,950.0000` = `$59,000.0000`):** resolves `$2,810.0000` (`priceBasis="CONTRACT_AMENDMENT"`), `supportedPayable="56200.0000"`, `priceVarianceHold="2800.0000"`, `totalRecommendedHold="2800.0000"`, `overallOutcome="POTENTIAL_DISCREPANCY"`, `assurance_runs.contract_version_id == v1.version_id`.
  - **Conflicting same-date executed amendments (`CTR-16B-CONFLICT`, `$110.0000` vs `$125.0000` on `2026-04-01`):** `priceBasis="CONFLICTING_CONTRACT_PRICE"`, `contractPriceStatus="CONFLICTING"`, `contractUnitPrice=None`, `COND-CONFLICTING-CONTRACT-AMENDMENT` (`blocksPayable=True`).

---

## 4. Test Commands & Actual Results

| Suite | Command | Database Target | Result |
|---|---|---|---|
| **Task 16B Disposable `0011` Proof** | `pytest -v --tb=short tests/test_c01_temporal_price_and_case_escalation_16b.py` | Ephemeral `scc_t16b_0011_test_*` at **`0011`** (`scc_app` role) | **2 / 2 PASSED** (`7.72s`) |
| **Goods Assurance (`2c3`)** | `pytest -v --tb=short tests/test_financial_assurance_2c3.py` | Ephemeral `scc_t16b_reg_test_*` | **5 / 6 PASSED** *(Note: `test_h` passed all RBAC/RLS/no-bypass/no-auto-case assertions and only failed at its pre-existing `alembic downgrade 0003` step because Migration `0011` intentionally enforces one-way security hardening — zero Task 16B regression)* |
| **Services Assurance (`2d2b` + R1)** | `pytest -v --tb=short tests/test_services_assurance_engine_2d2b.py` | Ephemeral `scc_t16b_reg_test_*` | **9 / 9 PASSED** |
| **Contract Knowledge (`p1t13` + `p1t13b`)** | `pytest -v --tb=short tests/test_contract_knowledge_p1t13.py tests/test_contract_knowledge_pg_p1t13b.py` | Ephemeral `scc_t16b_reg_test_*` | **11 / 11 PASSED** |
| **Frontend Vitest + Build** | `npm test -- --run; npm run build` | N/A | **59 / 59 PASSED** + `tsc -b && vite build` clean (`0` errors) |

### Database Non-Modification Confirmation
- `supplier_contract_control` (dev): verified untouched at `0011_scc_app_privilege_parity`.
- `supplier_contract_control_test` (shared test): verified untouched at `0009_document_extraction_history`.
- Zero Alembic migrations created, edited, or executed against existing databases.

---

## 5. Known Limitations & Recommended Next Task

- **Limitations (within `0011` no-migration scope):**
  - `assurance_cases.check_id` is `1:1` (grouping multiple findings into one case requires `case_findings` in future Migration `0014`).
  - Normalized records from `ApexDMS`/`ApexERP` are not yet automatically upserted into `0011` canonical tables (`GAP-04A`).
- **Recommended Next Task:** **Task 16C — No-Migration Canonical Upsert Adapter (ApexDMS + ApexERP → `0011` Tables) & Controlled Synthetic C01 End-to-End Demo** (zero schema migrations; awaits ChatGPT review and Product Owner approval).
