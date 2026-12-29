# SCC Current Task

**Last Updated:** 2026-12-29  
**Workflow State:** `AWAITING_TASK_16B_REVIEW_AND_APPROVAL` *(No application code or database modifications authorized until ChatGPT review + Product Owner approval)*

---

## 1. Just Completed — Task 16A (No-Migration C01 Compatibility Assessment)

- **Task 16A:** Completed strictly read-only assessment of the maximum achievable C01 vertical slice on the existing `0011` development database with zero schema migrations.
- **Key Finding:** All 10 steps of a controlled synthetic C01 demonstration can run end-to-end on `0011` using existing persisted PostgreSQL tables (`assurance_runs`, `assurance_checks`, `assurance_cases`, `evidence_items`, `correlation_links`, `contract_versions`, `contract_amendments`, `contract_authority_resolutions`, `ingestion_batches`, `ingestion_events`, `source_sync_checkpoints`) plus application-layer adapters.
- **Published Reports:**
  - `docs/architecture/task_16a/SCC_TASK_16A_NO_MIGRATION_ASSESSMENT.md`
  - `docs/architecture/task_16a/SCC_EXISTING_TABLE_REUSE_MATRIX.csv`
  - `docs/architecture/task_16a/SCC_REVISED_C01_IMPLEMENTATION_SEQUENCE.md`

---

## 2. Recommended Next Implementation Task (Pending Review & Approval)

### Task 16B — No-Migration Application-Layer C01 Temporal Price & Case-Escalation Bridge (on `0011`)

- **Status:** `PROPOSED — AWAITING CHATGPT REVIEW & PRODUCT OWNER APPROVAL`
- **Schema Migration Required:** **NO** (`supplier_contract_control` remains at `0011_scc_app_privilege_parity`)
- **Target Vertical Slice:** `C01` — Contract Price Amendment Mismatch (Steps 5–9 durable persistence on `0011`)
- **Aligned Capabilities:** Capability 3 (Compliance Engine), Capability 4 (Contract Knowledge Model)
- **Aligned v4 Domains:** `contract` (`contract_versions`, `contract_amendments`, `contract_authority_resolutions`), `assurance` (`evaluation_runs`, `findings`, `assurance_cases`), `evidence` (`evidence_items`)
- **Resolves Blockers:** `GAP-05`, `GAP-04B`

#### Scope (Application Layer Only — Zero Migrations)
1. **Temporal Contract Price Adapter (`evidence_loader.py` & `price_reconciliation.py`):**
   - Resolve the effective executed `contract_version` and applied executed `contract_amendments` as of transaction date via `PostgresContractKnowledgeRepository(db).resolve_authority(as_of_date=...)`, explicitly ignoring unsigned draft amendments (`C01` / `X06`).
   - Persist `authoritative_version_id` into existing `assurance_runs.contract_version_id` and record amendment/document citations in `assurance_checks.evidence_refs`.
2. **Finding → `AssuranceCase` Escalation Service (`backend/app/modules/cases/` + `api/v1/assurance.py`):**
   - Add an idempotent `escalate_check_to_case()` service & endpoint creating an `AssuranceCase` (`assurance_cases.check_id`), populating `evidence_items` (`case_id`, `contract_expectation`, `observed_value`, `provenance_hash`), linking `correlation_links.assurance_case_id` if present, and logging to `audit_logs`.
3. **Controlled Synthetic C01 Vertical-Slice Test (Disposable `0011` PostgreSQL DB):**
   - Prove executed amendment override, unsigned draft rejection, exact `Decimal` variance calculation, idempotent case escalation, engine restart survival, and `scc_app` RLS isolation with zero migrations.

#### Acceptance Criteria
- [ ] Zero Alembic migrations created, edited, or executed; `supplier_contract_control` remains at `0011`.
- [ ] Executed price amendment effective on transaction date overrides base rate; unsigned draft amendment remains visible but NEVER alters binding terms.
- [ ] `assurance_runs.contract_version_id` records the authoritative resolved version UUID.
- [ ] Price-mismatch check escalates idempotently to `assurance_cases` + `evidence_items` + `audit_logs`.
- [ ] Disposable `0011` PostgreSQL restart-recovery and cross-tenant RLS tests pass under `scc_app`.
- [ ] Zero regressions across existing Goods/Services Assurance, Contract Knowledge, and Frontend Vitest suites.

---

## 3. Revised Queued Follow-On Tasks (After Task 16B Review)

| Order | Task | Schema Migration? | Target Gap | v4 Domains | Est. Effort |
|---:|---|:---:|---|---|---:|
| 2 | **Task 16C:** No-Migration Canonical Upsert Adapter (ApexDMS + ApexERP → `0011`) & Controlled C01 E2E Demo | **NO (`0011`)** | `GAP-04A` | `integration`, `mapping`, `contract`, `procurement`, `finance` | 2–3 days |
| 3 | **Task 17:** Controlled Application of Migration `0012_ingestion_orchestration` to Dev DB | **YES (`0012`)** | `GAP-01` | `integration` | 0.5 day |
| 4 | **Task 18:** Migration `0013` — Cross-Source Correlation PostgreSQL Persistence | **YES (`0013`)** | `GAP-02` | `mapping`, `evidence` | 2–3 days |
| 5 | **Task 19:** Migration `0014` — Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (`0014`)** | `GAP-03` | `assurance` | 3 days |
| 6 | **Task 20:** Migration `0015` — Continuous Monitoring & Outbound Supplier Communication MVP | **YES (`0015`)** | `GAP-06`, `GAP-07` | `monitoring`, `communication` | 4–5 days |
