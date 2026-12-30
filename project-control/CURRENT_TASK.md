# SCC Current Task

**Last Updated:** 2026-12-30  
**Workflow State:** `V4_WAVE3_COMPLETE_READY_FOR_WAVE4_ASSURANCE_FINANCE_MONITORING` *(Migrations `0013`, `0014`, `0015`, and `0016_v4_contracts_docs` verified on disposable PG and applied cleanly to `supplier_contract_control`; `99` public tables / `98` classified ORM tables; zero regressions across existing logic)*

---

## 1. Just Completed — V4 Wave 3 (Task 30 / Migration `0016` Contracts, Docs & Obligations)

- **Migration Applied to `supplier_contract_control`:** `0016_v4_contracts_docs` (`7` new V4 tables: `v4_document_versions`, `v4_contract_parties`, `v4_contract_lines`, `v4_contract_pricing_terms`, `v4_amendment_changes`, `v4_amendment_signatories`, `v4_obligation_versions`), append-only triggers, V4 Rule 12 exclusive-arc CHECK, half-open `[valid_from, valid_to)` CHECK, RLS `ENABLE`+`FORCE`, `98/98` `db_privileges.py` parity.
- **Backend & Frontend Code:** `backend/app/models/v4_contracts_docs.py`, `backend/app/api/v1/v4_contracts.py` (`/api/v1/v4/contracts/*`), `src/types/v4Contracts.ts`, `src/services/v4ContractsApi.ts`, `backend/tests/test_v4_wave3_contracts_docs_30.py` (`2/2 PASSED`).
- **Next Wave Ready:** **Wave 4 (`0017`) — Durable V4 Assurance Evaluation (`GAP-03` closure + M:N `v4_case_findings`), `A01` Credit Entitlement Ledger (`v4_credit_entitlements`), Outbound Communication (`GAP-07`), Continuous Monitoring (`GAP-06`), and Governed Analytics (`GAP-08`).**

---

## 2. Recommended Next Product Implementation Options (Awaiting Product Owner Direction)

| Priority | Option / Task | Schema Migration? | Target Capability / Blocker | Gate Required |
|---:|---|:---:|---|---|
| 1 | **Wave 0A — No-Migration Product Delivery:** Wire C01 live UI workbench (`C01CanonicalUpsertAdapter` + temporal resolution + case escalation) & close `R-01`/`R-03` on deployed `0012` tables | **NO** | Capabilities 1, 2, 3, 4; `R-01`, `R-03` | Product Owner go-ahead |
| 2 | **Task 18C (`PO-02`):** Controlled application of Migration `0013_correlation_persistence` to `supplier_contract_control` + wire `pipeline.py` (`F-03`) | **YES (`0013` — Dev DB Apply)** | `GAP-02` closure on Dev DB | Explicit `PO-02` approval |
| 3 | **Wave 1 / Task 19:** Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (`0014`)** | `GAP-03` closure | Separate PO approval |
| 4 | **Wave 2 / Task 20:** Continuous Monitoring, Outbound Communication & `A01` Credit Entitlement Ledger | **YES (`0015`)** | `GAP-06`, `GAP-07`, `A01` | Separate PO approval |
