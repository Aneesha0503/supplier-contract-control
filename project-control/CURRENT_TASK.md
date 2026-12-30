# SCC Current Task

**Last Updated:** 2026-12-30  
**Workflow State:** `V4_WAVE2_COMPLETE_READY_FOR_WAVE3_CONTRACTS_AND_LINES` *(Migrations `0013`, `0014`, and `0015_v4_supplier_mdm` verified on disposable PG and applied cleanly to `supplier_contract_control`; `92` public tables / `91` classified ORM tables; zero regressions across existing logic)*

---

## 1. Just Completed — V4 Wave 2 (Task 28 / Migration `0015` 3-Tier Supplier Identity & MDM)

- **Migration Applied to `supplier_contract_control`:** `0015_v4_supplier_mdm` (`6` new V4 tables: `v4_supplier_groups`, `v4_supplier_legal_entities`, `v4_supplier_sites`, `v4_supplier_site_approvals`, `v4_supplier_identifiers`, `v4_identity_merge_candidates`), 1:1 deterministic backfill from existing `suppliers`, RLS `ENABLE`+`FORCE`, `91/91` `db_privileges.py` parity.
- **Backend & Frontend Code:** `backend/app/models/v4_supplier_mdm.py`, `backend/app/api/v1/v4_suppliers.py` (`/api/v1/v4/suppliers/*`), `src/types/v4SupplierMdm.ts`, `src/services/v4SupplierMdmApi.ts`, `backend/tests/test_v4_wave2_supplier_mdm_28.py` (`2/2 PASSED`).
- **Next Wave Ready:** **Wave 3 (`0016`) — V4 Document Versions (`X12`), Contract Parties (`D15-SCH`), Unified `contract_lines` (`D04`/`X03`), Typed `amendment_changes` (`D05`), and Obligation Versions.**

---

## 2. Recommended Next Product Implementation Options (Awaiting Product Owner Direction)

| Priority | Option / Task | Schema Migration? | Target Capability / Blocker | Gate Required |
|---:|---|:---:|---|---|
| 1 | **Wave 0A — No-Migration Product Delivery:** Wire C01 live UI workbench (`C01CanonicalUpsertAdapter` + temporal resolution + case escalation) & close `R-01`/`R-03` on deployed `0012` tables | **NO** | Capabilities 1, 2, 3, 4; `R-01`, `R-03` | Product Owner go-ahead |
| 2 | **Task 18C (`PO-02`):** Controlled application of Migration `0013_correlation_persistence` to `supplier_contract_control` + wire `pipeline.py` (`F-03`) | **YES (`0013` — Dev DB Apply)** | `GAP-02` closure on Dev DB | Explicit `PO-02` approval |
| 3 | **Wave 1 / Task 19:** Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (`0014`)** | `GAP-03` closure | Separate PO approval |
| 4 | **Wave 2 / Task 20:** Continuous Monitoring, Outbound Communication & `A01` Credit Entitlement Ledger | **YES (`0015`)** | `GAP-06`, `GAP-07`, `A01` | Separate PO approval |
