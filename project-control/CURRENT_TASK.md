# SCC Current Task

**Last Updated:** 2026-12-30  
**Workflow State:** `V4_WAVE1_COMPLETE_READY_FOR_WAVE2_SUPPLIER_MDM` *(Migrations `0013_correlation_persistence` and `0014_v4_platform_org_config` verified on disposable PG and applied cleanly to `supplier_contract_control`; `86` public tables / `85` classified ORM tables; zero regressions across existing logic)*

---

## 1. Just Completed — V4 Wave 1 (Task 18C + Task 27 Foundation)

- **Migrations Applied to `supplier_contract_control` (with verified `pg_dump -Fc` backup):**
  - `0013_correlation_persistence` (closes `GAP-02` on Dev DB)
  - `0014_v4_platform_org_config` (18 new V4 tables across `platform`, `organisation`, and `configuration`, deterministic ISO reference seeds, backfill of `v4_tenants` & `v4_corporate_organisations`, V4 Rule 12 exclusive-arc CHECK on `v4_role_bindings`, RLS `ENABLE`+`FORCE`, `85/85` `db_privileges.py` parity)
- **Backend & Frontend Code:** `backend/app/models/v4_platform_org_config.py`, `backend/app/api/v1/v4_foundation.py` (`/api/v1/v4/foundation/*`), `src/types/v4Foundation.ts`, `src/services/v4FoundationApi.ts`, `backend/tests/test_v4_wave1_foundation_27.py` (`3/3 PASSED`).
- **Next Wave Ready:** **Wave 2 (Task 28 / Migration `0015`) — 3-Tier Supplier Identity & MDM (`v4_supplier_groups`, `v4_supplier_legal_entities`, `v4_supplier_sites`, `v4_identity_merge_candidates`) + Wave 3/4 Contract Authority & Unified Lines (`0016`) + Assurance Evaluation Persistence (`0017`).**

---

## 2. Recommended Next Product Implementation Options (Awaiting Product Owner Direction)

| Priority | Option / Task | Schema Migration? | Target Capability / Blocker | Gate Required |
|---:|---|:---:|---|---|
| 1 | **Wave 0A — No-Migration Product Delivery:** Wire C01 live UI workbench (`C01CanonicalUpsertAdapter` + temporal resolution + case escalation) & close `R-01`/`R-03` on deployed `0012` tables | **NO** | Capabilities 1, 2, 3, 4; `R-01`, `R-03` | Product Owner go-ahead |
| 2 | **Task 18C (`PO-02`):** Controlled application of Migration `0013_correlation_persistence` to `supplier_contract_control` + wire `pipeline.py` (`F-03`) | **YES (`0013` — Dev DB Apply)** | `GAP-02` closure on Dev DB | Explicit `PO-02` approval |
| 3 | **Wave 1 / Task 19:** Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (`0014`)** | `GAP-03` closure | Separate PO approval |
| 4 | **Wave 2 / Task 20:** Continuous Monitoring, Outbound Communication & `A01` Credit Entitlement Ledger | **YES (`0015`)** | `GAP-06`, `GAP-07`, `A01` | Separate PO approval |
