# SCC Current Task

**Last Updated:** 2026-12-29  
**Workflow State:** `AWAITING_TASK_16C_REVIEW_AND_TASK_17_APPROVAL` *(Stopped cleanly after Task 16C; zero migration or Task 17 work started)*

---

## 1. Just Completed — Task 16C (Canonical Upsert Adapter & Controlled C01 End-to-End Demonstration)

- **Status:** **IMPLEMENTED & VERIFIED (PASS)** on disposable PostgreSQL strictly at `0011_scc_app_privilege_parity` (zero migrations).
- **Blocker Closed:** `GAP-04A` (real ApexDMS + ApexERP HTTP API retrieval → idempotent canonical upsert into existing `0011` PostgreSQL tables under `scc_app` + RLS).
- **Implementation Report:** `docs/architecture/task_16c/SCC_TASK_16C_IMPLEMENTATION_REPORT.md`
- **Key Deliverables:**
  - `backend/app/modules/integrations/c01_canonical_upsert.py`
  - `backend/app/modules/assurance/temporal_authority.py` (historical superseded version window lookup)
  - `backend/tests/test_c01_canonical_upsert_e2e_16c.py` (**2 / 2 passed** on disposable `0011` DB under `scc_app` against real `ApexDMS` & `ApexERP` FastAPI apps; Backend Regression **15 / 15 passed**; Frontend Vitest **59 / 59 passed** + Vite production build clean).

---

## 2. Recommended Next Implementation Task (Pending ChatGPT Review & Product Owner Approval)

### Task 17 — Controlled Application of Migration `0012_ingestion_orchestration` to Dev DB

- **Status:** `PROPOSED — AWAITING CHATGPT REVIEW & PRODUCT OWNER MIGRATION APPROVAL (PO-01)`
- **Schema Migration Required:** **YES** (`0012_ingestion_orchestration` on `supplier_contract_control` only, with verified `pg_dump` backup)
- **Aligned Capabilities:** Capability 1 (Data Ingestion)
- **Aligned v4 Domains:** `integration`
- **Resolves Blocker:** `GAP-01` (enables multi-worker lease-based ingestion queue, durable retry/dead-letter, and `/api/v1/integrations/ingestion/*` on dev DB)

---

## 3. Queued Follow-On Tasks (Migration-Gated Roadmap)

| Order | Task | Schema Migration? | Target Gap | v4 Domains | Est. Effort |
|---:|---|:---:|---|---|---:|
| 1 | **Task 17:** Controlled Application of Migration `0012_ingestion_orchestration` to Dev DB | **YES (`0012`)** | `GAP-01` | `integration` | 0.5 day |
| 2 | **Task 18:** Migration `0013` — Cross-Source Correlation PostgreSQL Persistence | **YES (`0013`)** | `GAP-02` | `mapping`, `evidence` | 2–3 days |
| 3 | **Task 19:** Migration `0014` — Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (`0014`)** | `GAP-03` | `assurance` | 3 days |
| 4 | **Task 20:** Migration `0015` — Continuous Monitoring & Outbound Supplier Communication MVP | **YES (`0015`)** | `GAP-06`, `GAP-07` | `monitoring`, `communication` | 4–5 days |
