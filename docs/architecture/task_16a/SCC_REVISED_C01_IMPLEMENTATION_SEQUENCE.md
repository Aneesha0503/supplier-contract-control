# SCC Revised C01 Implementation Sequence (No-Migration-First Strategy)

**Status:** Proposed Revised Sequence — Awaiting ChatGPT Review & Product Owner Approval  
**Date:** 2026-12-29  
**Objective:** Achieve a complete, durable, restart-surviving **C01 (Contract Price Amendment Mismatch)** vertical slice on the existing `0011` development database **first (zero schema changes)**, then apply/implement migrations (`0012`, `0013`, `0014`, `0015`) strictly in gated phases as production durability & additional capabilities require them.

---

## 1. Revised Sequence Overview: Zero-Migration C01 First, Then Gated Migrations

| Phase / Task | Schema Migration Needed? | Primary Blocker Closed | Aligned v4 Domains | Aligned Capabilities | Est. Effort |
|---|:---:|---|---|---|---:|
| **Task 16B** — Temporal Contract Price Resolution & Finding → Case Escalation Bridge | **NO (`0011`)** | `GAP-05`, `GAP-04B` | `contract`, `assurance`, `evidence` | Cap 3 (Compliance), Cap 4 (Contract Knowledge) | **1.5–2 days** |
| **Task 16C** — No-Migration Canonical Upsert Adapter (ApexDMS + ApexERP → `0011` Tables) & Controlled C01 E2E Demo | **NO (`0011`)** | `GAP-04A` (single-worker C01) | `integration`, `mapping`, `contract`, `procurement`, `finance` | Cap 1 (Ingestion), Cap 2 (Extraction), Cap 3, Cap 4 | **2–3 days** |
| **Task 17** — Controlled Application of Migration `0012_ingestion_orchestration` to Dev DB | **YES (apply existing `0012`)** | `GAP-01` (multi-worker durability) | `integration` | Cap 1 (Data Ingestion) | **0.5 day** |
| **Task 18** — Migration `0013`: Full Cross-Source Correlation Persistence (`PostgresCorrelationRepository`) | **YES (new `0013`)** | `GAP-02` (multi-evidence & immutable history) | `mapping`, `evidence` | Cap 3 (Compliance Engine) | **2–3 days** |
| **Task 19** — Migration `0014`: Unified Assurance Evaluation Persistence (`evaluation_targets`, `findings`, `case_findings`) | **YES (new `0014`)** | `GAP-03` (multi-target & cross-run findings) | `assurance` | Cap 3 (Compliance Engine) | **3 days** |
| **Task 20** — Migration `0015`: Continuous Monitoring & Outbound Supplier Communication MVP | **YES (new `0015`)** | `GAP-06`, `GAP-07` | `monitoring`, `communication` | Cap 6 (Supplier Comms), Cap 7 (Continuous Monitoring) | **4–5 days** |

---

## 2. Detailed Task Definitions (Tasks 16B & 16C — Zero Schema Changes)

### Task 16B — Temporal Contract Price Bridge & Finding-to-Case Escalation (Zero Migration)
- **v4 Domains:** `contract` (`contract_versions`, `contract_amendments`, `contract_authority_resolutions`), `assurance` (`evaluation_runs`, `findings`, `assurance_cases`), `evidence` (`evidence_items`)
- **Core Capabilities:** Capability 3 (Compliance Engine), Capability 4 (Contract Knowledge Model)
- **Exact Code Targets (Application Layer Only):**
  1. `backend/app/modules/assurance/evidence_loader.py` & `price_reconciliation.py`: query `PostgresContractKnowledgeRepository(db).resolve_authority(as_of_date=po_date)` to resolve the effective executed `contract_version` and executed `contract_amendments`, explicitly ignoring unsigned drafts (`C01` / `X06`), and extract the authoritative SKU unit price.
  2. `backend/app/modules/assurance/result_repository.py`: persist `authoritative_version_id` into existing `assurance_runs.contract_version_id` and include executed amendment & document citations in `assurance_checks.evidence_refs`.
  3. `backend/app/modules/cases/` + `backend/app/api/v1/assurance.py`: add idempotent `escalate_check_to_case()` creating an `AssuranceCase` (`assurance_cases.check_id`), populating `evidence_items` (`case_id`, `contract_expectation`, `observed_value`, `provenance_hash`), linking `correlation_links.assurance_case_id` if present, and writing to `audit_logs`.
- **Verification Tests (Disposable `0011` PG DB — zero migrations):**
  - Executed price amendment effective on PO/invoice date overrides base v1.0 price; unsigned draft amendment is preserved visibly but ignored as binding.
  - Price mismatch (`+$9,600.00` style exact `Decimal` variance) persists to `assurance_runs` (`contract_version_id` set) + `assurance_checks`, escalates idempotently to `assurance_cases` + `evidence_items`, survives full engine dispose/restart, and enforces RLS under `scc_app`.

### Task 16C — No-Migration Canonical Upsert Adapter & Controlled Synthetic C01 Vertical Slice (Zero Migration)
- **v4 Domains:** `integration` (`source_systems`, `ingestion_batches`, `ingestion_events`, `sync_cursors`), `mapping` (`source_entity_links`, `record_relationship_links`), `contract`, `procurement`, `finance`
- **Core Capabilities:** Capability 1 (Data Ingestion), Capability 2 (Obligation Extraction), Capability 3 (Compliance Engine), Capability 4 (Contract Knowledge Model)
- **Exact Code Targets (Application Layer Only):**
  1. Add a tenant-scoped, idempotent **Canonical Upsert Adapter** that takes normalized records from `ApexDMS` (`CTR-2025-1002`, `AMD-2026-001` executed, `AMD-2026-DRAFT-004` unsigned) and `ApexERP` (Supplier, PO, GRN, Invoice), logs immutable observations in existing `ingestion_batches` + `ingestion_events` + `source_sync_checkpoints`, upserts canonical rows into `suppliers`, `external_entity_mappings`, `documents`, `contracts`, `contract_versions` (via `0008` `SECURITY DEFINER` procs), `contract_amendments`, `purchase_orders/lines`, `goods_receipts/lines`, and `supplier_invoices/lines`, and writes canonical-UUID edges into `correlation_links`.
  2. Run a controlled synthetic C01 end-to-end verification (against a disposable `0011` DB, zero live external customer systems) proving all 10 C01 steps from ApexDMS/ApexERP through PostgreSQL to the existing React UI (`ContractsPage`, `GoodsAssurancePage`, `AssuranceCasesPage`).

---

## 3. When Migrations Become Mandatory (Tasks 17–20)

| Migration | Trigger Condition / Why Application-Layer Adapters Are No Longer Sufficient |
|---|---|
| **`0012` (Task 17)** | Needed as soon as asynchronous/multi-worker background ingestion, crash-safe lease recovery (`FOR UPDATE SKIP LOCKED`), per-record pipeline-version idempotency receipts, or live `/api/v1/integrations/ingestion/*` UI orchestration is enabled. |
| **`0013` (Task 18)** | Needed to replace `InMemoryCorrelationRepository` on `/api/v1/correlation/*` with durable multi-evidence (`1:N`) citations, pre-UUID external-ID correlation, and immutable revoke/re-evaluation decision history. |
| **`0014` (Task 19)** | Needed to replace `InMemoryAssuranceEvaluationRepository` on `/api/v1/assurance/evaluations/*` with normalized multi-target evaluations, cross-run `finding_key` deduplication, and `M:N` `case_findings`. |
| **`0015` (Task 20)** | Needed to unlock **Capability 6 (Outbound Supplier Communication)** and **Capability 7 (Continuous Monitoring)**, which have zero backend tables on `0011`. |
