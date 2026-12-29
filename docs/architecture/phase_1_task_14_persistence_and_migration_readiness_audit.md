# Phase 1 — Task 14: Enterprise Persistence & Migration Readiness Audit

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-24  
**Audit Type:** Strictly Read-Only Code & Database Persistence Readiness Audit (Tasks 10, 11, and 12)  
**Database Baseline:** `supplier_contract_control` at `0011_scc_app_privilege_parity` (single head, owned by `postgres`, runtime role `scc_app`)  
**Verdict:** **FAIL — NOT READY FOR LIVE INGESTION** *(All three audited modules currently execute against process-local in-memory stores in production FastAPI routes with zero PostgreSQL durability, zero cross-worker concurrency protection, and total state loss on restart.)*

---

## 1. Executive Summary & Verdict

While the PostgreSQL foundation through Migration `0011` (`0001`–`0011`) is hardened and verified (`59 / 59` tables classified in `db_privileges.py`, `57 / 57` RLS `ENABLE`+`FORCE`, `postgres` owner, `scc_app` least-privilege runtime role), **none of Tasks 10, 11, or 12 are durably persisted in PostgreSQL yet**:

- **Task 10 (Cross-Source Evidence Correlation):** Production APIs in `backend/app/api/v1/correlation.py` use `InMemoryCorrelationRepository` (`dict`-backed, no `Depends(get_db)`, no locking).
- **Task 11 (Supplier Assurance Evaluation):** Production APIs in `backend/app/api/v1/supplier_assurance_eval.py` use `InMemoryEvaluationRepository` (`dict`-backed, no `Depends(get_db)`, no locking).
- **Task 12 (Durable Data Ingestion Orchestration):** Located at `backend/app/modules/integrations/orchestration/` (`backend/app/modules/ingestion/` does **not** exist). Production APIs in `backend/app/api/v1/ingestion_orchestration.py` use `InMemoryOrchestrationStore` (`default_orchestration_store`). `PostgresDisposableQueueHelper` (`FOR UPDATE SKIP LOCKED` + atomic idempotency) exists **only for temporary `tmp_p1t12_*` test tables** and is not wired to production APIs or migrations.

**Live ingestion MUST remain disabled** until Migrations `0012`, `0013`, and `0014` and their corresponding PostgreSQL repositories are implemented, tested on disposable PostgreSQL databases, and approved.

---

## 2. Module-by-Module Persistence Inventory

### A. Task 10 — Cross-Source Evidence Correlation (`backend/app/modules/correlation/`)
- **Files Inspected:** `schemas.py`, `repository.py`, `engine.py`, `backend/app/api/v1/correlation.py`, `backend/app/models/canonical.py` (`CorrelationLink`).
- **Findings:**
  - **Multi-evidence & versioning:** `CorrelationRecord` supports `matching_evidence: list[MatchingEvidenceItem]`, `conflicting_evidence: list[ConflictingEvidenceItem]`, `rule_version`, `source_version_fingerprint`, `target_version_fingerprint`, `change_status`, and `history: list[CorrelationHistoryEntry]` — **in memory only**.
  - **Revocation & history:** `CorrelationReviewService` preserves revocation/approval history in `record.history` and `self._audits`, but both are lost on process restart.
  - **Concurrency & idempotency:** Zero DB transactions, zero `SELECT ... FOR UPDATE`, and `idempotency_key` does not survive restarts. Concurrent workers can create duplicate or conflicting links.
  - **Existing `correlation_links` (`0002`/`0003`) fit:** **Insufficient for full Task 10 lifecycle.** Its `verification_status` CHECK only allows 4 states (vs. Task 10's 6 states including `AI_PROPOSED`, `PENDING_REVIEW`, `AMBIGUOUS`, `REVOKED`), its entity allowlist omits 8 entity types (`SUPPLIER`, `CONTRACT_AMENDMENT`, `CONTRACT_VERSION`, `DEFECT`, `CAPA`, `QUALITY_CERTIFICATE`, `EMAIL_THREAD`, `EMAIL_ATTACHMENT_METADATA`), and it lacks `rule_id`, `rule_version`, `score_breakdown`, `matching_evidence`, `conflicting_evidence`, `idempotency_key`, and an append-only history table.

### B. Task 11 — Supplier Assurance Evaluation (`backend/app/modules/assurance/evaluation/`)
- **Files Inspected:** `schemas.py`, `repository.py`, `evaluation_engine.py`, `backend/app/api/v1/supplier_assurance_eval.py`, `backend/app/models/entities.py` (`AssuranceRun`, `AssuranceCheck`).
- **Findings:**
  - **Rule versions & financial separation:** `AssuranceFinding` records `rule_version`, `EvidencePointer`s, and `FinancialSummaryDTO` separates `gross_exposure`, `confirmed_variance`, and `proposed_recoverable_amount` as Decimal strings — **in memory only**.
  - **Schema gaps identified:**
    1. `SupplierAssuranceEvaluationResult` lacks an explicit top-level `rule_pack_version` column (needed to cleanly distinguish rule-pack changes from supplier performance changes during historical replay).
    2. `AssuranceFinding` lacks a typed `obligation_id` FK reference to `public.obligations` and a typed `correlation_id` reference to `cross_source_correlations`.
  - **Immutability & concurrency:** Historical evaluations are stored in an unlocked Python `dict` (`self._evaluations`), with no DB append-only trigger, no `SELECT ... FOR UPDATE`, and no restart survival.
  - **Existing `assurance_runs` / `assurance_checks` (`0001`/`0004`) fit:** Tightly coupled to Goods PO/Invoice UUIDs; should remain preserved for Task 2C.3 Goods Assurance while new cross-source evaluations use dedicated append-only tables.

### C. Task 12 — Durable Ingestion Orchestration (`backend/app/modules/integrations/orchestration/`)
- **Path Note:** `backend/app/modules/ingestion/` does **not** exist in the repository; the implementation resides under `backend/app/modules/integrations/orchestration/` (`job_fsm.py`, `pipeline.py`, `schemas.py`, `store.py`, `worker.py`) and `backend/app/api/v1/ingestion_orchestration.py`.
- **Findings:**
  - **Production store:** `get_orchestration_store()` returns `default_orchestration_store = InMemoryOrchestrationStore()`. Every job, attempt, cursor checkpoint, idempotency receipt, dead-letter record, and source retrieval audit is lost on restart.
  - **PostgreSQL `FOR UPDATE SKIP LOCKED` proof:** `PostgresDisposableQueueHelper` (`store.py:378-482`) correctly implements `FOR UPDATE SKIP LOCKED`, expired-lease reclamation (`lease_expires_at <= now()`), and atomic `ON CONFLICT (idempotency_key) DO NOTHING` + cursor advancement — **but only against temporary `tmp_p1t12_*` tables in tests**, not in production APIs or Alembic migrations.
  - **Existing `ingestion_batches` (`0003`) fit:** Constrained to 6 states (vs. 12-state `IngestionJobState`) and lacks worker lease columns (`claimed_by_worker_id`, `lease_expires_at`, `heartbeat_at`, `retry_count`, `max_retries`, `next_retry_at`, `cancellation_requested_at`).
  - **Existing `source_sync_checkpoints` (`0003`) & `source_systems` (`0001`/`0003`) fit:** Can be reused for connector metadata and cursor checkpoints (with atomic updates inside the same transaction as idempotency commits).

---

## 3. In-Memory vs. PostgreSQL Persistence Matrix

| Module | Domain Entity | Current Runtime Storage | Survives Restart? | DB RLS? | Multi-Worker Safe? |
|---|---|---|:---:|:---:|:---:|
| **Task 10** | Cross-source correlations | `InMemoryCorrelationRepository._records` | No | No | No |
| **Task 10** | Correlation decision history & audit | `InMemoryCorrelationRepository._audits` | No | No | No |
| **Task 11** | Supplier assurance evaluations | `InMemoryEvaluationRepository._evaluations` | No | No | No |
| **Task 11** | Assurance findings & audit | `InMemoryEvaluationRepository._audits` | No | No | No |
| **Task 12** | Ingestion jobs & leases | `InMemoryOrchestrationStore._jobs` | No | No | No |
| **Task 12** | Job execution attempts | `InMemoryOrchestrationStore._attempts` | No | No | No |
| **Task 12** | Cursor checkpoints | `InMemoryOrchestrationStore._checkpoints` | No | No | No |
| **Task 12** | Idempotency receipts | `InMemoryOrchestrationStore._idempotency` | No | No | No |
| **Task 12** | Dead-letter records & retrieval audit | `InMemoryOrchestrationStore._dead_letters` / `_audits` | No | No | No |
| **Tasks 1–8B, 13B–13I** | Contracts, versions, amendments, obligations, clauses, conflicts, extraction review, audit logs | **PostgreSQL (`0001`–`0011`)** | **Yes** | **Yes** | **Yes** |

---

## 4. Existing Schema Reuse Opportunities

- **Reuse `audit_logs` (`0001`):** All three modules should write security/review audit events to the existing DB-enforced append-only `public.audit_logs` via `write_audit_log()`.
- **Reuse `source_systems` & `source_sync_checkpoints` (`0001`/`0003`):** Task 12 connector registry & cursor persistence can reference `source_systems(organization_id, id)` and reuse `source_sync_checkpoints` (ensuring atomic checkpoint updates within record-commit transactions).
- **Reuse `contracts`, `contract_versions`, `obligations` (`0001`–`0010`):** Task 11 evaluation findings should link via composite tenant FKs to `contracts(organization_id, id)`, `contract_versions(organization_id, id)`, and `obligations(organization_id, id)`.
- **Preserve Untouched:** `correlation_links` (`0002`/`0003`), `ingestion_batches` (`0003`), `quarantined_records` (`0003`), and `assurance_runs`/`assurance_checks` (`0001`/`0004`) remain untouched for backward compatibility.

---

## 5. Missing Tables, Fields, Indexes & Constraints (9 New Tables Total)

### Migration `0012_ingestion_orchestration` (5 New Tables)
1. `ingestion_jobs`: 12-state CHECK, `connector_code`, `entity_type`, `mode`, `claimed_by_worker_id`, `lease_expires_at`, `heartbeat_at`, `retry_count`, `max_retries`, `next_retry_at`, `cancellation_requested_at`, counters, composite FK to `source_systems(organization_id, id)`, partial `FOR UPDATE SKIP LOCKED` index `ix_ing_jobs_claimable ON (state, lease_expires_at, created_at) WHERE state IN ('QUEUED','RETRY_SCHEDULED','RUNNING')`.
2. `ingestion_job_attempts` (**append-only**): composite FK to `ingestion_jobs(organization_id, id)`, `attempt_number`, `worker_id`, `started_at`, `finished_at`, `outcome`, `error_code`, `cursor_before`, `cursor_after`.
3. `ingestion_idempotency_receipts` (**append-only**): unique constraint `uq_ing_idemp_org_key (organization_id, idempotency_key)`, `source_system_code`, `entity_type`, `source_record_id`, `source_record_version`, `payload_sha256`, `normalizer_version`, `pipeline_version`, `canonical_entity_id`.
4. `ingestion_dead_letters`: composite FK to `ingestion_jobs(organization_id, id)`, `error_category`, `error_detail`, `payload_sha256`, `replay_status`, `replayed_at`.
5. `source_retrieval_audit` (**append-only**): composite FK to `ingestion_jobs(organization_id, id)`, `connector_code`, `endpoint_label` (never raw secrets/tokens), `http_status`, `records_fetched`, `duration_ms`, `retrieved_at`.

### Migration `0013_cross_source_correlation` (2 New Tables)
6. `cross_source_correlations`: 6-state CHECK (`VERIFIED`, `AI_PROPOSED`, `PENDING_REVIEW`, `AMBIGUOUS`, `REJECTED`, `REVOKED`), 26-type `relationship_type` CHECK, `rule_id`, `rule_version`, `source_entity_type/id/fingerprint`, `target_entity_type/id/fingerprint`, `score_breakdown_json`, `matching_evidence_json`, `conflicting_evidence_json`, tenant-scoped unique `uq_corr_org_idemp (organization_id, idempotency_key)`, optional composite FK to `ingestion_jobs(organization_id, id)`, SoD CHECK (`reviewed_by_id IS NULL OR proposed_by_id IS NULL OR reviewed_by_id <> proposed_by_id`).
7. `cross_source_correlation_history` (**append-only**): composite FK to `cross_source_correlations(organization_id, id)`, `previous_state`, `new_state`, `actor_id`, `actor_role`, `reason`, `evidence_snapshot_json`, `created_at`.

### Migration `0014_supplier_assurance_eval` (2 New Tables)
8. `supplier_assurance_evaluations` (**append-only**): `evaluation_scope`, `rule_pack_version`, `evaluation_version`, `input_fingerprint`, composite FKs to `suppliers(organization_id, id)`, `contracts(organization_id, id)`, `contract_versions(organization_id, id)`, `excluded_unsigned_drafts_json`, `quantity_summary_json`, `financial_summary_json`, `case_readiness_json`, tenant-scoped unique `(organization_id, input_fingerprint, rule_pack_version)`.
9. `supplier_assurance_findings` (**append-only**): composite FK to `supplier_assurance_evaluations(organization_id, id)`, nullable composite FKs to `obligations(organization_id, id)` and `cross_source_correlations(organization_id, id)`, `rule_id`, `rule_version`, `classification`, `severity`, `category`, `gross_exposure NUMERIC(18,4)`, `confirmed_variance NUMERIC(18,4)`, `proposed_recoverable_amount NUMERIC(18,4)`, `currency`, `supporting_evidence_json`, `missing_evidence_json`, `conflicting_evidence_json`, nullable `linked_case_id` FK to `assurance_cases(organization_id, id)`.

---

## 6. RLS & Least-Privilege Requirements (`backend/app/core/db_privileges.py`)

Every new table MUST be added to `TABLE_PRIVILEGE_POLICY` in `db_privileges.py` **and** explicitly granted in its migration (zero reliance on `conftest.py`):

| Migration | Table | Classification | `scc_app` Grants | RLS `ENABLE`+`FORCE` | Append-Only Trigger |
|---|---|---|---|:-:|:---|
| `0012` | `ingestion_jobs` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | Yes | — |
| `0012` | `ingestion_job_attempts` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | Yes | `prevent_ing_append_only_mutation()` |
| `0012` | `ingestion_idempotency_receipts` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | Yes | `prevent_ing_append_only_mutation()` |
| `0012` | `ingestion_dead_letters` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | Yes | — |
| `0012` | `source_retrieval_audit` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | Yes | `prevent_ing_append_only_mutation()` |
| `0013` | `cross_source_correlations` | `GOVERNED_BUSINESS_ENTITY` | `SELECT, INSERT, UPDATE` | Yes | — |
| `0013` | `cross_source_correlation_history` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | Yes | `prevent_corr_append_only_mutation()` |
| `0014` | `supplier_assurance_evaluations` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | Yes | `prevent_eval_append_only_mutation()` |
| `0014` | `supplier_assurance_findings` | `IMMUTABLE_APPEND_ONLY` | `SELECT, INSERT` | Yes | `prevent_eval_append_only_mutation()` |

All 9 tables must be owned by the migration administrator (never `scc_app`), revoke `PUBLIC`, and have zero `DELETE` grants for `scc_app`.

---

## 7. Transaction, Concurrency, Idempotency & Restart-Recovery Findings

- **Task 12 (Ingestion):** Production worker must replace `InMemoryOrchestrationStore` with a PostgreSQL repository using `SELECT ... FOR UPDATE SKIP LOCKED` for job claiming, atomic single-transaction `INSERT INTO ingestion_idempotency_receipts ... ON CONFLICT DO NOTHING` + canonical record write + `source_sync_checkpoints` cursor advance so checkpoints can never skip uncommitted records and retries never duplicate canonical records.
- **Task 10 (Correlation):** Production `CorrelationReviewService` must lock target rows with `SELECT ... FOR UPDATE` inside `get_db()` transactions before transitioning (`APPROVE`/`REJECT`/`REVOKE`), enforcing SoD and atomic `cross_source_correlation_history` + `audit_logs` inserts.
- **Task 11 (Evaluation):** Production `SupplierAssuranceEvaluationEngine` must serialize deduplicated writes on `(organization_id, input_fingerprint, rule_pack_version)` (`ON CONFLICT DO NOTHING` / version increment) inside a single transaction committing `supplier_assurance_evaluations` + `supplier_assurance_findings` + `audit_logs`.

---

## 8. Cross-Module Relationship Analysis

```text
source_systems (0001)
  └─► ingestion_jobs (0012) ──► ingestion_idempotency_receipts (0012)
        │                             │
        ▼                             ▼
  [Canonical ERP/DMS/QMS/Mail tables (0002/0005/0007)]
        │
        ▼
  cross_source_correlations (0013) ──► cross_source_correlation_history (0013)
        │
        ▼ (combined with authoritative contracts/versions/obligations from 0007/0010)
  supplier_assurance_evaluations (0014) ──► supplier_assurance_findings (0014)
                                                  │ (future read/write handoff)
                                                  ▼
                                            assurance_cases (0001)
```

- All modules share canonical `organization_id` (`UUID`) tenant scoping, composite `(organization_id, id)` FKs, and transaction-local `set_rls_org_context(db, org_id)`.
- Secrets/credentials in `source_systems` remain encrypted via `connection_crypto.py` and are never logged in `source_retrieval_audit` or `ingestion_dead_letters`.

---

## 9. Consolidated Linear Migration Sequence After `0011`

```text
0011_scc_app_privilege_parity [CURRENT DEV HEAD]
  └─► 0012_ingestion_orchestration    (29 chars <= 32; Task 12 durable queue, checkpoints, idempotency, DLQ, retrieval audit)
        └─► 0013_cross_source_correlation (29 chars <= 32; Task 10 correlations & immutable decision history)
              └─► 0014_supplier_assurance_eval  (28 chars <= 32; Task 11 immutable evaluations & findings with obligation/correlation FKs)
```

- Strictly linear, single head, all revision IDs ≤ 32 characters, zero table/index/trigger collisions with `0001`–`0011`.

---

## 10. Risks & Remediation Priorities

| Priority | Risk | Required Remediation |
|---|---|---|
| **P0 (Blocker)** | Live ingestion enabled before `0012` would lose jobs, leases, checkpoints, and idempotency receipts on restart and risk duplicate canonical writes across workers. | Implement Migration `0012` + `PostgresOrchestrationStore` (`FOR UPDATE SKIP LOCKED` + atomic checkpoint/idempotency) before authorizing live ingestion. |
| **P0 (Blocker)** | Correlation decisions (`Task 10`) and assurance evaluations (`Task 11`) are lost on restart and lack DB-enforced RLS/immutability. | Implement Migrations `0013` & `0014` + `PostgresCorrelationRepository` & `PostgresEvaluationRepository` wired via `Depends(get_db)`. |
| **P1 (High)** | `AssuranceFinding` lacks typed `obligation_id` and `correlation_id` FKs and `rule_pack_version` header field. | Add typed columns + composite FKs in `0014_supplier_assurance_eval`. |
| **P1 (High)** | Shared test DB (`supplier_contract_control_test`) is still at `0009`. | Advance `supplier_contract_control_test` through `0011` upon separate approval so shared test parity matches dev before `0012`–`0014`. |

---

## 11. Strict Read-Only Boundary Confirmation

- Zero migrations created or applied; `supplier_contract_control` remains untouched at `0011_scc_app_privilege_parity`, and `supplier_contract_control_test` remains untouched at `0009_document_extraction_history`.
- Zero live ingestion, zero ApexERP/ApexDMS/ApexQMS/ApexMail calls, zero synthetic dataset processing, zero external LLM/OCR calls, and zero Git commits or pushes.
