# SCC Current Task

**Last Updated:** 2026-12-29  
**Workflow State:** `AWAITING_CHATGPT_REVIEW_AND_PO_01_APPROVAL_FOR_MIGRATION_0012` *(Stopped cleanly after Task 17A; Migration 0012 has NOT been applied to `supplier_contract_control`)*

---

## 1. Just Completed — Task 17A (Migration `0012_ingestion_orchestration` Safety Assessment)

- **Status:** **COMPLETED & VERIFIED (RECOMMENDATION: `APPROVE`)** — strictly read-only for all persistent databases.
- **Development Database (`supplier_contract_control`):** **Migration `0012` HAS NOT BEEN APPLIED.** Remains untouched at `0011_scc_app_privilege_parity`.
- **Assessment Report:** `docs/architecture/task_17/SCC_TASK_17_MIGRATION_0012_SAFETY_ASSESSMENT.md`
- **Key Evidence:**
  - Disposable PostgreSQL `0011 -> 0012` upgrade, catalog/RLS/`scc_app` grants, missing-tenant fail-closed, audit immutability, invalid state & cross-tenant FK rejection, 2-worker `FOR UPDATE SKIP LOCKED` claim race, lease expiry recovery, and downgrade/re-upgrade: **ALL PASS** (`0` leftover disposable DBs).
  - Real `pg_dump -Fc` (`681,227 bytes`) + `pg_restore --list` (`986` entries) + full restore drill into separate disposable DB: **PASS** (`rc=0`, `60/60` tables, `100%` row parity).
  - Existing Task 12 & Task 15 ingestion orchestration test suites: **11 / 11 PASSED** (`21.90s`).

---

## 2. Recommended Next Execution Task (Pending ChatGPT Review & Product Owner `PO-01` Approval)

### Task 17B — Controlled Application of Migration `0012_ingestion_orchestration` to Dev DB

- **Status:** `READY FOR APPROVAL — AWAITING CHATGPT REVIEW & PRODUCT OWNER PO-01 APPROVAL`
- **Schema Migration Required:** **YES** (`0012_ingestion_orchestration` on `supplier_contract_control` ONLY, with verified `pg_dump` backup)
- **Aligned Capabilities:** Capability 1 (Data Ingestion)
- **Aligned v4 Domains:** `integration`
- **Resolves Blocker:** `GAP-01` (enables durable PostgreSQL ingestion queue, retries, dead letters, and `/api/v1/integrations/ingestion/*` on dev DB)

---

## 3. Queued Follow-On Tasks (Migration-Gated Roadmap)

| Order | Task | Schema Migration? | Target Gap | v4 Domains | Est. Effort |
|---:|---|:---:|---|---|---:|
| 1 | **Task 17B:** Controlled Application of Migration `0012_ingestion_orchestration` to Dev DB | **YES (`0012`)** | `GAP-01` | `integration` | 0.5 day |
| 2 | **Task 18:** Migration `0013` — Cross-Source Correlation PostgreSQL Persistence | **YES (`0013`)** | `GAP-02` | `mapping`, `evidence` | 2–3 days |
| 3 | **Task 19:** Migration `0014` — Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (`0014`)** | `GAP-03` | `assurance` | 3 days |
| 4 | **Task 20:** Migration `0015` — Continuous Monitoring & Outbound Supplier Communication MVP | **YES (`0015`)** | `GAP-06`, `GAP-07` | `monitoring`, `communication` | 4–5 days |
