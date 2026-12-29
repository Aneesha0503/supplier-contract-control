# SCC Current Task

**Last Updated:** 2026-12-29  
**Workflow State:** `AWAITING_REVIEW_AND_APPROVAL` *(No implementation authorized until ChatGPT review + Product Owner approval)*

---

## 1. Just Completed — Coordination & Baseline Audit

- **Task 0 (Read-Only Development Baseline, Repository Audit & Schema v4 Alignment):** Completed. All 8 reports generated under `docs/architecture/task_0_v4_audit/` with zero code, migration, database, or Git modifications.
- **Shared AI Development Coordination Setup:** Completed. All 6 coordination files created under `project-control/`.

---

## 2. Recommended Next Implementation Task (Pending Approval)

### Task 16 — Controlled Application of Migration `0012_ingestion_orchestration` to Development Database

- **Status:** `PROPOSED — AWAITING CHATGPT REVIEW & PRODUCT OWNER APPROVAL`
- **Target Vertical Slice:** `C01` — Contract Price Amendment Mismatch (Step 1–3 ingestion durability prerequisite)
- **Aligned Capability:** Capability 1 — Data Ingestion
- **Aligned v4 Domain:** `integration` (`ingestion_jobs`, `ingestion_attempts`, `dead_letter_items`, `sync_cursors`)
- **Resolves Blocker:** `GAP-01`

#### Scope (Strictly Bounded)
1. Pre-flight verification: confirm target DB is strictly `supplier_contract_control` at `0011_scc_app_privilege_parity`, active migration role is `postgres` (not `scc_app`), and `supplier_contract_control_test` is untouched.
2. Create and verify a custom-format PostgreSQL backup (`pg_dump -Fc` + `pg_restore --list`).
3. Apply `alembic upgrade head` (`0011 -> 0012_ingestion_orchestration`) to `supplier_contract_control` ONLY.
4. Verify:
   - Single head `0012_ingestion_orchestration`.
   - All 5 new tables (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`) owned by `postgres`.
   - 64/64 `scc_app` least-privilege grant parity and 62/64 RLS `ENABLE`+`FORCE`.
   - `source_retrieval_audit` append-only trigger (`prevent_ing_append_only_mutation()`) active.
5. Restart local FastAPI backend as `scc_app` and smoke-test `/api/v1/integrations/ingestion/capabilities`, `/jobs`, `/checkpoints`, `/errors`, `/audit` (with zero live external source ingestion).

#### Acceptance Criteria
- [ ] Pre-migration backup created and verified restorable.
- [ ] `supplier_contract_control` upgraded cleanly to `0012_ingestion_orchestration` with zero data loss on existing 59 tables.
- [ ] `64/64` `db_privileges.py` grant parity and `0` tables owned by `scc_app` verified on dev DB.
- [ ] Live `/api/v1/integrations/ingestion/*` endpoints return `200 OK` under `scc_app` with tenant RLS active.
- [ ] `supplier_contract_control_test` remains untouched at `0009_document_extraction_history`.
- [ ] No live ingestion from ApexERP/ApexDMS/ApexQMS/ApexMail started.

---

## 3. Queued Follow-On Tasks (After Task 16 Review)

| Order | Task | Target Gap | v4 Domains | Est. Effort |
|---:|---|---|---|---:|
| 2 | **Task 17:** Migration `0013` — Cross-Source Correlation PostgreSQL Persistence | `GAP-02` | `mapping`, `evidence` | 2–3 days |
| 3 | **Task 18:** Migration `0014` — Unified Assurance Evaluation Persistence + Temporal Price + Case Bridge | `GAP-03`, `GAP-05` | `assurance`, `contract` | 3 days |
| 4 | **Task 19:** Canonical DB Upsert Writer & Controlled Synthetic `C01` End-to-End Verification | `GAP-04` | `integration`, `contract`, `procurement`, `finance`, `assurance` | 3–4 days |
| 5 | **Task 20:** Migration `0015` — Continuous Monitoring & Outbound Supplier Communication MVP | `GAP-06`, `GAP-07` | `monitoring`, `communication` | 4–5 days |
