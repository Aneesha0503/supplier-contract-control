# SCC Task 16A — No-Migration C01 Compatibility Assessment

**Status:** Read-Only Investigation Complete — Awaiting ChatGPT Review & Product Owner Approval  
**Date:** 2026-12-29  
**Baseline:** `origin/main` @ `4328c1c` (Code baseline `ad71a97`) | Dev DB `supplier_contract_control` @ `0011_scc_app_privilege_parity` (59 app tables, 57 RLS `ENABLE`+`FORCE`, owner `postgres`, 0 tables owned by `scc_app`)  
**Restrictions Honored:** Zero code edits, zero migration creation/execution, zero DB schema/data changes, zero live ingestion, zero Git commits or pushes.

---

## 1. Executive Verdict

**YES — A complete, durable, tenant-isolated, restart-surviving 10-step C01 vertical slice (*Contract Price Amendment Mismatch*) IS achievable on the existing `0011` development database WITHOUT ANY DATABASE SCHEMA MIGRATION**, using existing persisted PostgreSQL tables (`59` tables) plus strictly **application-layer adapters** — **provided** we accept three clearly bounded Release-0/Demo trade-offs:

1. **Single-worker / synchronous controlled ingestion** via existing `ingestion_batches` + `ingestion_events` (append-only, idempotent) + `source_sync_checkpoints` + `quarantined_records` + `audit_logs` instead of Migration `0012`'s multi-worker `FOR UPDATE SKIP LOCKED` job queue.
2. **Canonical-UUID correlation persistence** via existing `correlation_links` (after canonical upsert assigns UUIDs to Supplier, Contract, PO, GRN, Invoice) instead of Migration `0013`'s multi-evidence / immutable decision-version history tables.
3. **Evaluation & finding persistence** via the existing Goods Assurance tables `assurance_runs` (which *already* has `contract_version_id`, `purchase_order_id`, `invoice_id`, `evidence_fingerprint`, `recommended_payable`, `recommended_hold`, `calculated_exposure`, `result_payload` JSONB) + `assurance_checks` (`rule_code`, `decision_outcome`, `calculated_exposure`, `severity`, `explanation`, `evidence_refs` JSONB) + `assurance_cases` + `evidence_items` instead of Migration `0014`'s normalized multi-target evaluation tables.

**Important Distinction:** While a **controlled synthetic C01 demonstration** can run end-to-end on `0011` with zero schema changes, **production multi-worker ingestion orchestration (`0012`), versioned multi-evidence correlation (`0013`), and normalized multi-target evaluation persistence (`0014`) still fundamentally require their respective migrations before production/live-ingestion rollout.**

---

## 2. Complete Inspection of Migration `0012_ingestion_orchestration.py` (Not Executed)

**Revision:** `0012_ingestion_orchestration` (`down_revision = "0011_scc_app_privilege_parity"`)  
**Aligned v4 Domain:** `integration` | **Aligned Capability:** Capability 1 (Data Ingestion)

### 2.1 Tables, Constraints, Indexes & Triggers Introduced by `0012`

| # | Table | Key Columns | Constraints & Composite Tenant FKs | Indexes | Trigger / RLS | `scc_app` Grants |
|---:|---|---|---|---|---|---|
| 1 | `ingestion_jobs` | `id`, `organization_id`, `source_system_id`, `connector_code`, `entity_type`, `mode`, `state`, `claimed_by_worker_id`, `lease_expires_at`, `heartbeat_at`, `attempt_count`, `max_retries`, `next_retry_at`, `cancellation_requested`, `cursor_token`, counters, `last_error_*` | `uq_ingestion_jobs_org_id`, `fk_ing_jobs_org_src_sys -> source_systems(organization_id, id)`, `ck_ing_jobs_state` (12 FSM states), `ck_ing_jobs_mode` (4 modes), `ck_ing_jobs_retry_nonneg` | `ix_ing_jobs_org_state (organization_id, state, created_at)`; partial `ix_ing_jobs_claimable` (`WHERE state IN ('QUEUED','RETRY_PENDING','RUNNING','RETRIEVING','VALIDATING','NORMALIZING','PERSISTING')`) | RLS `ENABLE`+`FORCE` (`tenant_isolation_ingestion_jobs`) | `SELECT, INSERT, UPDATE` (no `DELETE`) |
| 2 | `ingestion_job_attempts` | `id`, `organization_id`, `job_id`, `attempt_number`, `worker_id`, `lease_acquired_at`, `lease_expires_at`, `started_at`, `finished_at`, `outcome`, `retry_classification`, `reclaimed_from_worker_id`, `cursor_before/after`, `error_*` | `uq_ing_attempts_org_id`, `uq_ing_attempts_org_job_num (organization_id, job_id, attempt_number)`, `fk_ing_attempts_org_job -> ingestion_jobs`, `ck_ing_attempts_outcome` (7 outcomes), `ck_ing_attempts_num_pos` | `ix_ing_attempts_org_job (organization_id, job_id, attempt_number)` | RLS `ENABLE`+`FORCE` (`tenant_isolation_ingestion_job_attempts`) | `SELECT, INSERT, UPDATE` (no `DELETE`) |
| 3 | `ingestion_idempotency_receipts` | `id`, `organization_id`, `source_system_id`, `source_system`, `source_event_id`, `entity_type`, `source_record_id`, `source_record_version`, `source_updated_at`, `original_payload_sha256`, `normalizer_version`, `pipeline_version`, `idempotency_key`, `canonical_id`, `status`, `first_seen_at`, `last_seen_at` | `uq_ing_idemp_org_id`, **`uq_ing_idemp_org_key (organization_id, idempotency_key)`**, `fk_ing_idemp_org_src_sys -> source_systems`, `ck_ing_idemp_status` (`APPLIED`, `SUPERSEDED_VERSION`, `OUT_OF_ORDER_IGNORED`) | `ix_ing_idemp_org_src_rec (organization_id, source_system, entity_type, source_record_id)` | RLS `ENABLE`+`FORCE` | `SELECT, INSERT, UPDATE` (no `DELETE`) |
| 4 | `ingestion_dead_letters` | `id`, `organization_id`, `job_id`, `attempt_id`, `connector_code`, `entity_type`, `source_event_id`, `source_record_id`, `failure_classification`, `error_code`, `error_message`, `attempt_count`, `original_payload_sha256`, `retry_eligible`, `resolution_state`, `replay_history_json` (JSONB), `replayed_at` | `uq_ing_dlq_org_id`, `fk_ing_dlq_org_job -> ingestion_jobs`, `fk_ing_dlq_org_attempt -> ingestion_job_attempts`, `ck_ing_dlq_state`, `ck_ing_dlq_attempts_nonneg` | `ix_ing_dlq_org_job_state (organization_id, job_id, resolution_state)` | RLS `ENABLE`+`FORCE` | `SELECT, INSERT, UPDATE` (no `DELETE`) |
| 5 | `source_retrieval_audit` | `id`, `organization_id`, `source_system_id`, `job_id`, `attempt_id`, `connector_code`, `entity_type`, `action`, `actor_name`, `cursor_or_page`, `records_retrieved`, `http_status`, `response_digest_sha256`, `outcome`, `details`, `created_at` | `uq_src_ret_audit_org_id`, `fk_src_ret_audit_org_job -> ingestion_jobs`, `fk_src_ret_audit_org_src_sys -> source_systems`, `ck_src_ret_audit_outcome` | `ix_src_ret_audit_org_job (organization_id, job_id, created_at)` | RLS `ENABLE`+`FORCE` + **`trg_source_retrieval_audit_immutable`** (`prevent_ing_append_only_mutation()`, `BEFORE UPDATE OR DELETE`) | **`SELECT, INSERT` ONLY** (strictly append-only) |

### 2.2 Privilege & Downgrade Impact
- Explicitly revokes all grants from `PUBLIC` and `scc_app` before granting least-privilege permissions (`REVOKE ALL ... FROM PUBLIC, scc_app; GRANT ... TO scc_app`).
- Reuses existing `source_systems` and `source_sync_checkpoints` without altering them.
- Clean `downgrade()` drops only the 5 new tables, trigger, and `prevent_ing_append_only_mutation()`.
- **Note on Live Dev Impact Today:** Because `backend/app/api/v1/ingestion_orchestration.py` already injects `PostgresOrchestrationStore(db)`, calling `/api/v1/integrations/ingestion/jobs` on dev (`0011`) currently fails with `UndefinedTable` until either `0012` is applied OR a controlled C01 runner uses the existing `0011` `ingestion_batches` + `ingestion_events` pipeline instead.

---

## 3. Existing `0011` Persistence Abstractions: Correlation & Unified Assurance Reuse Analysis

### 3.1 Cross-Source Correlation (`mapping` & `evidence` v4 domains | Capability 3)
- **What Exists on `0011`:** `public.correlation_links` (18 columns, RLS `ENABLE`+`FORCE`, `scc_app` has `SELECT, INSERT, UPDATE`).
  - Has `organization_id`, `anchor_po_id`, `anchor_contract_id`, `assurance_case_id`, `anchor_work_order_id`, `from_entity_type`, `from_entity_id` (`UUID NOT NULL`), `to_entity_type`, `to_entity_id` (`UUID NOT NULL`), `relationship_type`, `match_method`, `confidence_score` (`0..1`), `verification_status` (`VERIFIED`, `UNVERIFIED`, `DISPUTED`, `REJECTED`), `verified_by_id`, `verified_at`, `evidence_note`, `created_at`.
  - Has unique edge constraint `uq_corr_links_org_edge (organization_id, from_entity_type, from_entity_id, to_entity_type, to_entity_id, relationship_type)` and self-loop check `ck_corr_links_no_self_loop`.
- **What CAN Be Supported on `0011` via Application-Layer Adapter:**
  - Persisting canonical-UUID cross-source links for C01 (`CONTRACT -> PURCHASE_ORDER`, `PURCHASE_ORDER -> GOODS_RECEIPT`, `PURCHASE_ORDER -> SUPPLIER_INVOICE`, `GOODS_RECEIPT -> QUALITY_INSPECTION`, `CONTRACT -> DOCUMENT`) with confidence score, verification status, and human reviewer ID, plus writing audit events to existing `audit_logs` (append-only!).
- **What Fundamentally Requires New Schema (`0013`):**
  1. Correlating raw external string IDs before canonical UUIDs exist (`from_entity_id`/`to_entity_id` are `UUID NOT NULL`).
  2. Multi-evidence references per correlation link (`1:N` evidence citations — `correlation_links` has only a single `evidence_note` text field).
  3. Immutable correlation decision-version history (revoking and re-evaluating a link without overwriting prior `verification_status` on the same `uq_corr_links_org_edge` row).
  4. Richer Task 10 `CorrelationState` values (`AI_PROPOSED`, `PENDING_REVIEW`, `AMBIGUOUS`, `REVOKED`) vs `correlation_links`'s existing CHECK constraint (`VERIFIED`, `UNVERIFIED`, `DISPUTED`, `REJECTED`).

### 3.2 Unified Assurance Evaluation (`assurance` v4 domain | Capability 3)
- **What Exists on `0011`:**
  - `public.assurance_runs` (28 columns, RLS `ENABLE`+`FORCE`): already includes `contract_id`, **`contract_version_id`**, `purchase_order_id`, `invoice_id`, `evaluation_scope`, `rule_version`, `evidence_fingerprint`, `currency`, `recommended_payable`, `recommended_hold`, `calculated_exposure`, `evidence_completeness_pct`, `dedupe_key`, and **`result_payload` (JSONB)**!
  - `public.assurance_checks` (14 columns, RLS `ENABLE`+`FORCE`): `run_id`, `obligation_id`, `rule_code`, `rule_version`, `decision_outcome`, `severity`, `calculated_exposure`, `explanation`, `evidence_refs` (JSONB), `missing_evidence` (JSONB), `dedupe_key`.
  - `public.assurance_cases` (24 columns, RLS `ENABLE`+`FORCE`): `supplier_id`, `contract_id`, `obligation_id`, `check_id`, `case_number`, `title`, `business_module`, `lifecycle_state`, `classification`, `priority`.
  - `public.evidence_items` (35 columns, RLS `ENABLE`+`FORCE`): `case_id`, `document_id`, `field_label`, `contract_expectation`, `observed_value`, `source_system`, `source_ref`, `provenance_hash`, `verified_by_human`.
- **What CAN Be Supported on `0011` via Application-Layer Adapter:**
  - **100% of C01 evaluation, findings, evidence lineage, and case creation!** The existing Goods Assurance Engine (`backend/app/modules/assurance/engine.py` + `result_repository.py`) ALREADY persists to `assurance_runs` + `assurance_checks` on `0011`.
  - **Critical Application-Layer Gap in `price_reconciliation.py`:** Currently reads `evidence.contract.price_schedule` (a static JSON list on `contracts`), NOT the temporal `contract_versions` + executed `contract_amendments` resolved via `PostgresContractKnowledgeRepository.resolve_authority(as_of_date=...)` (which is ALREADY persisted on `0011`!). Wiring `price_reconciliation.py` / `evidence_loader.py` to resolve the effective `contract_version` and store its UUID in `assurance_runs.contract_version_id` requires **ZERO database migration**!
  - Similarly, wiring an application-layer `Finding -> AssuranceCase` service to create a row in `assurance_cases` (linked via `check_id`) and populate `evidence_items` (linked via `case_id`) requires **ZERO database migration**!
- **What Fundamentally Requires New Schema (`0014`):**
  1. Normalized `evaluation_targets` (`1:N` targets per run) and `case_findings` (`M:N` findings grouped into one case — `assurance_cases.check_id` is currently `1:1`).
  2. Cross-run `finding_key` deduplication and finding lifecycle state independent of individual runs.
  3. Dedicated normalized persistence for Task 11's `SupplierAssuranceEvaluationResult` without overloading `assurance_runs.result_payload` JSONB.

---

## 4. C01 Ten-Step Feasibility on Existing `0011` Database (No Migrations)

| Step | C01 Action | Achievable on `0011` Without Migration? | Existing `0011` Persisted Tables Used | Application-Layer Work Required |
|---:|---|:---:|---|---|
| **1** | ApexDMS supplies original contract | **YES** | `source_systems`, `ingestion_batches`, `ingestion_events`, `source_sync_checkpoints`, `documents`, `contracts`, `contract_versions`, `external_master_mappings` | Canonical upsert adapter (ApexDMS payload → existing `0011` tables) |
| **2** | ApexDMS supplies executed price amendment (+ ignores unsigned draft) | **YES** | `ingestion_events`, `documents`, `contract_amendments`, `contract_versions` (via `0008` `SECURITY DEFINER` lifecycle procs) | Canonical upsert adapter calling `ContractKnowledgeService` / versioning service |
| **3** | ApexERP supplies supplier, PO, GRN & invoice | **YES** | `ingestion_batches`, `ingestion_events`, `suppliers`, `external_entity_mappings`, `purchase_orders/lines`, `goods_receipts/lines`, `supplier_invoices/lines` | Canonical upsert adapter (ApexERP payload → existing `0011` tables) |
| **4** | SCC identifies correct supplier & contract | **YES** *(canonical UUIDs)* | `external_entity_mappings`, `external_master_mappings`, `correlation_links`, `audit_logs` | Adapter writing canonical UUID links into `correlation_links` |
| **5** | SCC determines effective contractual price (`as_of_date`) | **YES** *(already persisted!)* | `contracts`, `contract_versions`, `contract_amendments`, `contract_authority_resolutions` | Wire `evidence_loader.py` / `price_reconciliation.py` to `PostgresContractKnowledgeRepository.resolve_authority()` |
| **6** | SCC calculates expected invoice amount | **YES** *(already persisted!)* | `assurance_runs` (`contract_version_id`, `recommended_payable`), `assurance_checks` | Use resolved `contract_version` unit price in `price_reconciliation.py` (exact `Decimal`) |
| **7** | SCC compares expected amount with invoice | **YES** *(already persisted!)* | `assurance_runs` (`calculated_exposure`, `recommended_hold`), `assurance_checks` | Already implemented in `invoice_reconciliation.py` + Goods 20 rules |
| **8** | SCC generates explainable assurance finding | **YES** *(already persisted!)* | `assurance_checks` (`rule_code`, `explanation`, `evidence_refs` JSONB), `evidence_items` | Populate `contract_version_id` and amendment provenance in `evidence_refs` |
| **9** | SCC creates a case for human review | **YES** | `assurance_cases` (`check_id`), `evidence_items` (`case_id`), `correlation_links` (`assurance_case_id`), `audit_logs` | Application-layer `escalate_check_to_case()` service + endpoint |
| **10** | SCC displays evidence & calculation in frontend | **YES** | Live APIs `/api/v1/assurance/*`, `/api/v1/contract-knowledge/*`, `/api/v1/cases/*`, `/api/v1/suppliers/*` | Minor UI verification/polish to surface resolved `contract_version_id` & amendment citation on Goods Assurance / Case views |

---

## 5. Security, Tenant Isolation, Idempotency, Auditability & Restart-Survival Assessment on `0011`

| Control | Status on `0011` No-Migration C01 Path | Evidence & Caveats |
|---|---|---|
| **Tenant Isolation & RLS** | **FULL (No Degradation)** | All reused tables (`ingestion_batches`, `ingestion_events`, `suppliers`, `contracts`, `contract_versions`, `contract_amendments`, `purchase_orders`, `goods_receipts`, `supplier_invoices`, `correlation_links`, `assurance_runs`, `assurance_checks`, `assurance_cases`, `evidence_items`, `audit_logs`) have composite `(organization_id, id)` FKs and PostgreSQL RLS `ENABLE`+`FORCE`. |
| **Least-Privilege `scc_app`** | **FULL (No Degradation)** | All 59 tables on `0011` are owned by `postgres` with exact least-privilege grants for `scc_app`. Zero manual SQL grants needed. |
| **Idempotency** | **STRONG (Single-Worker)** | `ingestion_events` enforces unique `(organization_id, source_system_id, external_event_id)` + `payload_sha256`; `external_entity_mappings` & `external_master_mappings` enforce unique external keys; `assurance_runs` & `assurance_checks` have `dedupe_key`; `correlation_links` has `uq_corr_links_org_edge`. **Caveat:** No multi-worker `FOR UPDATE SKIP LOCKED` job lease table until `0012`. |
| **Auditability & Immutability** | **FULL (No Degradation)** | `ingestion_events`, `audit_logs`, `contract_versions`, `contract_authority_resolutions`, `obligation_state_transitions`, and `document_review_decisions` are all database-enforced immutable/append-only on `0011`. |
| **Restart Survival** | **FULL for C01 Flow** | Every C01 artifact (source events, checkpoints, suppliers, contracts, versions, amendments, authority resolutions, POs, GRNs, invoices, correlation links, assurance runs, checks, cases, evidence items, audit logs) is persisted in PostgreSQL and survives full backend restarts. **Caveat:** Standalone Task 10 (`/api/v1/correlation/*`) and Task 11 (`/api/v1/assurance/evaluations/*`) endpoints remain in-memory until `0013`/`0014` unless routed through `0011` adapters. |

---

## 6. Final C01 Gap Classification (Required Summary)

| Gap ID | Description | Classification | v4 Domain / Capability |
|---|---|---|---|
| **GAP-04A** | Canonical DB upsert adapter (ApexDMS/ApexERP normalized payloads → existing `0011` canonical tables + `ingestion_batches`/`ingestion_events`/`source_sync_checkpoints`) | **Solvable using existing persisted tables + application-layer changes only** | `integration`, `contract`, `procurement`, `finance` / Cap 1 |
| **GAP-05** | Wire Goods Assurance Engine (`price_reconciliation.py` / `evidence_loader.py`) to resolve effective `contract_version` + executed `contract_amendments` via `PostgresContractKnowledgeRepository.resolve_authority(as_of_date)` | **Solvable through application-layer changes only** | `contract`, `assurance` / Cap 3 & Cap 4 |
| **GAP-04B** | Wire Goods Assurance `assurance_checks` finding escalation → `assurance_cases` + `evidence_items` + `correlation_links` | **Solvable using existing persisted tables + application-layer changes only** | `assurance`, `evidence` / Cap 3 |
| **GAP-01** | Multi-worker `FOR UPDATE SKIP LOCKED` durable job queue, attempt leases, record-level `ingestion_idempotency_receipts`, DLQ replay, `source_retrieval_audit` | **Requires new database schema (`0012` — already built, awaiting PO approval to apply)** | `integration` / Cap 1 |
| **GAP-02** | Multi-evidence (`1:N`) correlation, pre-UUID external-ID correlation, and immutable decision-version history (`REVOKED` -> re-evaluated) | **Requires new database schema (`0013`)** | `mapping`, `evidence` / Cap 3 |
| **GAP-03** | Normalized multi-target `evaluation_targets`, `M:N` `case_findings`, cross-run `finding_key` deduplication, and Task 11 normalized persistence | **Requires new database schema (`0014`)** | `assurance` / Cap 3 |
| **GAP-06 / 07 / 08** | Continuous Monitoring (`0/7` entities), Outbound Supplier Communication (`5/7` missing), Governed Analytics (`0/6` entities) | **Requires new database schema (`0015+`)** | `monitoring`, `communication`, `analytics` / Cap 5, 6, 7 |
| **GAP-09 / 10** | Global Automotive multi-entity hierarchy (`D01–D06`), unified `contract_lines` (`D04`), Trade/Tariff (`E03`), FX (`E04`), Sanctions/Risk (`E01`), Warranty (`G02`) | **Requires further architectural or business approval (`D01`–`D14`) + new schema** | `organisation`, `supplier`, `contract`, `trade`, `risk`, `quality`, `maintenance`, `finance` |

---

## 7. Recommended Safest Next Implementation Task (Zero-Migration First)

### Recommended Next Task: **Task 16B — No-Migration Application-Layer C01 Temporal Price & Case-Escalation Bridge (on `0011`)**

**Why This Is the Safest Next Step:**
- Requires **ZERO database migrations** and **ZERO schema changes** on `supplier_contract_control` (`0011`).
- Directly closes `GAP-05` and `GAP-04B` inside the existing PostgreSQL-persisted Goods Assurance + Contract Knowledge + Cases stack.
- Unlocks a real, restart-surviving, RLS-enforced **C01 Contract Price Amendment Mismatch** workflow immediately, while giving ChatGPT & the Product Owner a clean gate before authorizing Migration `0012` (`GAP-01`) and Migrations `0013`/`0014`.

#### Scope of Task 16B (Application Layer Only)
1. **Temporal Contract Price Adapter (`evidence_loader.py` & `price_reconciliation.py`):**
   - When evaluating a PO/Invoice, call `PostgresContractKnowledgeRepository(db).resolve_authority(as_of_date=po_date)` to obtain the authoritative executed `contract_version` and applied executed `contract_amendments` (explicitly ignoring unsigned draft amendments per v4 Rule 6 & `C01`).
   - Persist `authoritative_version_id` into existing `assurance_runs.contract_version_id` and record amendment/document citations inside `assurance_checks.evidence_refs`.
2. **Finding → `AssuranceCase` Escalation Service (`backend/app/modules/cases/` + `api/v1/assurance.py`):**
   - Add an idempotent `escalate_check_to_case()` service & endpoint creating an `AssuranceCase` linked to `assurance_checks.id`, populating `evidence_items` with exact contract-expectation vs observed-invoice provenance, linking `correlation_links.assurance_case_id`, and logging to `audit_logs`.
3. **Controlled Synthetic C01 Vertical-Slice Test (Disposable `0011` PostgreSQL DB):**
   - Prove all 10 C01 steps (original contract v1.0 + executed price amendment v2.0 + unsigned draft ignored + PO + GRN + mismatched Invoice → exact `Decimal` variance → `assurance_runs` + `assurance_checks` → `assurance_cases` + `evidence_items` → engine dispose / restart recovery → RLS cross-tenant isolation).

#### Acceptance Criteria for Task 16B
- [ ] Zero Alembic migrations created or executed; `supplier_contract_control` remains at `0011`.
- [ ] Executed price amendment effective on transaction date overrides base contract rate; unsigned draft amendment is visibly preserved but NEVER treated as binding (`C01` / `X06`).
- [ ] `assurance_runs.contract_version_id` accurately records the resolved authoritative version UUID.
- [ ] Escalating a price-mismatch check creates a durable `AssuranceCase` + `EvidenceItem` + `AuditLog` with idempotent duplicate-case protection.
- [ ] Restart recovery test (dispose engine + fresh session) proves 100% persistence on `0011` under `scc_app` with RLS `ENABLE`+`FORCE`.
- [ ] All existing Goods Assurance (20 rules), Services Assurance, Contract Knowledge, and Frontend Vitest suites pass with zero regressions.
