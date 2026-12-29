# SCC Task 18A — Migration 0013 Cross-Source Correlation Persistence Safety Assessment

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Task:** Task 18A — Migration `0013` Cross-Source Correlation PostgreSQL Persistence Safety Assessment (**Assessment Only — Zero Code / Zero Migration / Zero DB Changes**)  
**Repository:** `Aneesha0503/supplier-contract-control` (`origin/main`)  
**Verified Starting Commit:** `4ca86dc29d9c00ac4aab2823f37d79e4fb0784fe`  
**Current Alembic Code Head:** `0012_ingestion_orchestration` (single linear head)  
**Current Development Database (`supplier_contract_control`) Revision:** `0012_ingestion_orchestration` (**UNMODIFIED**)  
**Target Blocker:** `GAP-02` — `backend/app/api/v1/correlation.py` currently uses process-local `InMemoryCorrelationRepository` in production dependency injection  
**Assessment Date:** 2026-12-29

---

## 1. Executive Recommendation

**Recommendation: `APPROVE WITH CONDITIONS`** *(for proceeding to Task 18B implementation and disposable-PostgreSQL verification of Migration `0013_cross_source_correlation_persistence`; **DO NOT** apply Migration `0013` to `supplier_contract_control` until Task 18B disposable-DB proof, ChatGPT review, and separate Product Owner migration approval are completed).*

**Why `APPROVE WITH CONDITIONS`:**
1. Closing `GAP-02` is required so `/api/v1/correlation/*` survives backend restarts, enforces database-level PostgreSQL RLS & SoD, and preserves immutable review/revocation history.
2. Existing `correlation_links` (`0002_canonical_enterprise_data`) is actively used by Goods Assurance, Services Assurance, Task 16B case escalation, and Task 16C canonical upsert (`C01CanonicalUpsertAdapter`) and **must NOT be destructively altered**; a minimal **3-table additive design** cleanly bridges Task 10 correlation into PostgreSQL with zero regression risk to existing workflows.
3. Approval is conditioned on satisfying all **7 Mandatory Pre-Task-18B Conditions** (Section 11), including classifying all 3 new tables in `backend/app/core/db_privileges.py` (`64 -> 67`), enforcing database-level SoD and append-only triggers, using `SELECT ... FOR UPDATE` / `ON CONFLICT` for concurrent correlation writes, and passing full disposable-DB upgrade/downgrade/RLS/concurrency verification.

---

## 2. Current Architecture & Implementation Findings

### Inspected Source Paths
- `backend/app/api/v1/correlation.py` (135 lines — 8 FastAPI endpoints mounted at `/api/v1/correlation`)
- `backend/app/modules/correlation/repository.py` (297 lines — `CorrelationRepository` protocol, `InMemoryCorrelationRepository`, `CorrelationReviewService`, `ALLOWED_CORRELATION_TRANSITIONS`)
- `backend/app/modules/correlation/engine.py` (243 lines — `CrossSourceCorrelationEngine`)
- `backend/app/modules/correlation/provenance.py` (46 lines — deterministic `uuid5` `compute_correlation_id()` and SHA-256 `compute_correlation_idempotency_key()`)
- `backend/app/modules/correlation/schemas.py` (247 lines — 26 `RelationshipType` values, 6 `CorrelationState` values, `CorrelationRecord`, `CorrelationHistoryEntry`, `CorrelationAuditEvent`)
- `backend/app/models/canonical.py` (lines 1606–1709 — existing `CorrelationLink` table from Migration `0002`)
- `backend/tests/test_evidence_correlation_p1t10.py` (5 existing tests — **5 / 5 PASSED in 0.65s** on baseline `4ca86dc`)

### Key Architecture Findings
1. **In-Memory Production DI (`GAP-02`):**
   - `backend/app/api/v1/correlation.py:31-36` binds module-level singletons `default_correlation_repository = InMemoryCorrelationRepository()` and `default_correlation_review_service = CorrelationReviewService(default_correlation_repository)`.
   - All correlated relationships, review approvals/rejections/revocations, and audit events are lost on process restart and are not shared across multiple API workers.
2. **Deterministic Identity & Idempotency Already Designed:**
   - `compute_correlation_id()` generates a deterministic `uuid5` from `(tenant_id, relationship_type, source_entity_type, source_canonical_id, target_entity_type, target_canonical_id)` — ideal as the PostgreSQL `UUID` primary key!
   - `compute_correlation_idempotency_key()` generates a 64-char SHA-256 digest incorporating `(source_version_fingerprint, target_version_fingerprint, rule_id, rule_version)`.
3. **Why Existing `correlation_links` (`0002`) Cannot Be Repurposed Directly:**
   - `correlation_links` requires strict `UUID` `from_entity_id`/`to_entity_id`, constrains `relationship_type` to 17 short verbs (`GOVERNS`, `FULFILLS`, `BILLS`, etc.), allows only 23 entity types, stores a single `evidence_note` text field, and has no state-transition history or SoD review trail.
   - Task 10 `CrossSourceCorrelationEngine` operates on `NormalizedRecordResult` records (which may carry string canonical/external keys across **26 relationship families** including `QUALITY_INSPECTION_DEFECT`, `NCR_CAPA`, `EMAIL_THREAD_MESSAGE`), requires **6 lifecycle states** (`VERIFIED`, `AI_PROPOSED`, `PENDING_REVIEW`, `AMBIGUOUS`, `REJECTED`, `REVOKED`), multi-item matching/conflicting evidence arrays, transparent `ScoreBreakdown`, and immutable review/revocation history.
   - Preserving `correlation_links` intact avoids any breaking schema change to Goods Assurance, Services Assurance, or C01 (`Task 16B/16C`).

---

## 3. Canonical Schema v4 Alignment

Verified against `docs/architecture/task_0_v4_audit/SCC_SCHEMA_V4_TO_CODE_MAPPING.csv`:

| Schema v4 Domain | Schema v4 Entity | Existing DB Table | Gap / Ownership Boundary | Migration `0013` Alignment |
|---|---|---|---|---|
| `mapping` | `record_relationship_links` | `correlation_links` (`0002`, partial) + `InMemory` (Task 10) | Task 10 engine lacks durable PG persistence, 26-family support, and multi-evidence scoring | **`cross_source_correlations`** persists all 26 families with optional FK bridge `canonical_correlation_link_id -> correlation_links` |
| `evidence` | `evidence_links` | `correlation_links` (`0002`, partial) | No version-fingerprinted link provenance or `REVOKED` lifecycle history | **`cross_source_correlations`** + **`cross_source_correlation_history`** preserve source/target version fingerprints & immutable state history |
| `evidence` | `evidence_provenance_events` / `evidence_assessments` | Missing | Review decisions, SoD blocks, and re-evaluation lineage lost on restart | **`cross_source_correlation_history`** & **`cross_source_correlation_audit`** (append-only, trigger-protected) |
| `mapping` | `source_entity_links` | `external_entity_mappings` / `external_master_mappings` | Already persisted (`0001`/`0002`/`0006`); **NOT duplicated** | Preserved untouched; source-system ownership boundaries respected |
| `evidence` | `evidence_items` | `evidence_items` (`0001`) | Already persisted for Assurance Cases (`Task 16B`) | Preserved untouched; no ownership overlap |

---

## 4. Proposed Migration `0013` Design (Minimum Additive Schema)

- **Revision ID:** `0013_cross_source_correlation_persistence`
- **Down Revision:** `0012_ingestion_orchestration` (preserves strictly linear, single-head Alembic chain: `0001 -> ... -> 0012 -> 0013`)
- **Dependencies:** `organizations` (`0001`), `users` (`0001`), `source_systems` (`0002`), `correlation_links` (`0002`). Compatible with `0011` privilege parity and `0012` ingestion orchestration.

### Table 1: `cross_source_correlations` (`GOVERNED_BUSINESS_ENTITY` — `scc_app`: `SELECT, INSERT, UPDATE`)
- **Identity & Tenant Scope:**
  - `id UUID PRIMARY KEY` (stores deterministic `uuid5` `correlation_id`)
  - `organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT`
  - `UNIQUE (organization_id, id)` (`uq_cs_corr_org_id`)
- **Relationship & State:**
  - `relationship_type VARCHAR(64) NOT NULL` (`CHECK` against all 26 `RelationshipType` values)
  - `state VARCHAR(24) NOT NULL` (`CHECK IN ('VERIFIED','AI_PROPOSED','PENDING_REVIEW','AMBIGUOUS','REJECTED','REVOKED')`)
  - `change_status VARCHAR(24) NOT NULL DEFAULT 'NEW'` (`CHECK IN ('NEW','UNCHANGED_DUPLICATE','VERSION_UPDATED')`)
- **Source & Target Provenance:**
  - `source_system VARCHAR(64) NOT NULL`, `source_system_id UUID NULL` (composite FK to `source_systems(organization_id, id) RESTRICT`)
  - `source_entity_type VARCHAR(64) NOT NULL`, `source_canonical_id VARCHAR(160) NOT NULL`, `source_record_id VARCHAR(160) NOT NULL`, `source_version_fingerprint VARCHAR(128) NOT NULL`
  - `target_system VARCHAR(64) NOT NULL`, `target_system_id UUID NULL` (composite FK to `source_systems(organization_id, id) RESTRICT`)
  - `target_entity_type VARCHAR(64) NOT NULL`, `target_canonical_id VARCHAR(160) NOT NULL`, `target_record_id VARCHAR(160) NOT NULL`, `target_version_fingerprint VARCHAR(128) NOT NULL`
  - `canonical_correlation_link_id UUID NULL` (composite FK to `correlation_links(organization_id, id) RESTRICT`)
- **Deterministic Rule, Scoring & Multi-Evidence Payloads:**
  - `rule_id VARCHAR(80) NOT NULL`, `rule_version VARCHAR(32) NOT NULL`, `idempotency_key VARCHAR(64) NOT NULL`
  - `confidence_score NUMERIC(5,4) NOT NULL` (`CHECK (confidence_score >= 0 AND confidence_score <= 1)`)
  - `score_breakdown_json JSONB NOT NULL`, `matching_evidence_json JSONB NOT NULL DEFAULT '[]'::jsonb`, `conflicting_evidence_json JSONB NOT NULL DEFAULT '[]'::jsonb`, `validation_result_json JSONB NOT NULL`
- **Governance, SoD & Concurrency:**
  - `proposed_by_actor_id UUID NULL` (composite FK to `users(organization_id, id) RESTRICT`)
  - `reviewed_by_id UUID NULL` (composite FK to `users(organization_id, id) RESTRICT`), `reviewed_by_name VARCHAR(200) NULL`, `reviewed_at TIMESTAMPTZ NULL`, `resolution_reason TEXT NULL`
  - `version_stamp INTEGER NOT NULL DEFAULT 1` (`CHECK (version_stamp >= 1)`)
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
- **Integrity, SoD & Uniqueness Constraints:**
  - `uq_cs_corr_org_edge`: `UNIQUE (organization_id, relationship_type, source_entity_type, source_canonical_id, target_entity_type, target_canonical_id)`
  - `uq_cs_corr_org_idemp`: `UNIQUE (organization_id, idempotency_key)`
  - `ck_cs_corr_no_self_edge`: `CHECK (NOT (source_entity_type = target_entity_type AND source_canonical_id = target_canonical_id))`
  - `ck_cs_corr_sod_no_self_verify`: `CHECK (state <> 'VERIFIED' OR proposed_by_actor_id IS NULL OR reviewed_by_id IS NULL OR proposed_by_actor_id <> reviewed_by_id)`
- **Indexes:** `ix_cs_corr_org_state (organization_id, state, updated_at)`, `ix_cs_corr_org_src (organization_id, source_entity_type, source_canonical_id)`, `ix_cs_corr_org_tgt (organization_id, target_entity_type, target_canonical_id)`, partial index `ix_cs_corr_org_pending` (`WHERE state IN ('AI_PROPOSED','PENDING_REVIEW','AMBIGUOUS')`).

### Table 2: `cross_source_correlation_history` (`IMMUTABLE_APPEND_ONLY` — `scc_app`: `SELECT, INSERT` ONLY)
- `id UUID PRIMARY KEY`, `organization_id UUID NOT NULL REFERENCES organizations(id) RESTRICT`, `correlation_id UUID NOT NULL` (composite FK to `cross_source_correlations(organization_id, id) RESTRICT`), `sequence_no INTEGER NOT NULL CHECK (sequence_no >= 1)`.
- `previous_state VARCHAR(24) NULL`, `new_state VARCHAR(24) NOT NULL` (both `CHECK`-constrained to the 6 `CorrelationState` values).
- `actor_id UUID NULL` (composite FK to `users(organization_id, id) RESTRICT`), `actor_name VARCHAR(200) NOT NULL`, `actor_role VARCHAR(64) NOT NULL`, `reason TEXT NOT NULL`, `audit_reference VARCHAR(64) NOT NULL`, `idempotency_key_snapshot VARCHAR(64) NULL`, `decided_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- `UNIQUE (organization_id, id)`, `UNIQUE (organization_id, correlation_id, sequence_no)`, index `ix_cs_corr_hist_org_corr (organization_id, correlation_id, sequence_no)`.
- Protected by scoped `BEFORE UPDATE OR DELETE` trigger `trg_cs_corr_history_immutable` calling `public.prevent_corr_append_only_mutation()`.

### Table 3: `cross_source_correlation_audit` (`IMMUTABLE_APPEND_ONLY` — `scc_app`: `SELECT, INSERT` ONLY)
- `id UUID PRIMARY KEY`, `organization_id UUID NOT NULL REFERENCES organizations(id) RESTRICT`, `correlation_id UUID NOT NULL` (composite FK to `cross_source_correlations(organization_id, id) RESTRICT`).
- `actor_id UUID NULL`, `actor_name VARCHAR(200) NOT NULL`, `actor_role VARCHAR(64) NOT NULL`, `action VARCHAR(64) NOT NULL`, `outcome VARCHAR(16) NOT NULL CHECK (outcome IN ('SUCCESS','DENIED','CONFLICT'))`, `details TEXT NOT NULL DEFAULT ''`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- `UNIQUE (organization_id, id)`, index `ix_cs_corr_audit_org_corr (organization_id, correlation_id, created_at)`.
- Protected by scoped `BEFORE UPDATE OR DELETE` trigger `trg_cs_corr_audit_immutable` calling `public.prevent_corr_append_only_mutation()`.

### RLS, Grants & Downgrade
- All 3 tables: `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` + standard fail-closed `tenant_isolation_<table>` policy (`app.rls_bypass = 'on'` OR `organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`).
- `scc_app` grants: `REVOKE ALL` from `PUBLIC, scc_app`; `GRANT SELECT, INSERT, UPDATE` on `cross_source_correlations`; `GRANT SELECT, INSERT` ONLY on `cross_source_correlation_history` and `cross_source_correlation_audit` (**zero `DELETE`/`TRUNCATE`**).
- `downgrade()`: drops both triggers, drops `prevent_corr_append_only_mutation()`, and drops `cross_source_correlation_audit` → `cross_source_correlation_history` → `cross_source_correlations` in exact reverse FK order without touching any `0001`–`0012` table.

---

## 5. Security & Data Integrity Assessment

- **Cross-Tenant & Missing-Tenant Fail-Closed:** Standard RLS policy guarantees `SELECT` returns 0 rows and `INSERT` raises `42501` when `app.current_org_id` is unset; composite `(organization_id, id)` FKs prevent cross-tenant linking even if application code has a bug.
- **Duplicate Correlation & Concurrency Safety:**
  - `PostgresCorrelationRepository` in Task 18B MUST acquire row-level locks (`SELECT ... FOR UPDATE`) on `cross_source_correlations` during both `correlate()` version updates and `_transition()` human reviews, and use `INSERT ... ON CONFLICT (organization_id, id) DO NOTHING` / retry-read for simultaneous first-time inserts of the same deterministic `uuid5` edge.
  - Each `correlate()` batch and each human review (`approve`/`reject`/`revoke`) MUST execute inside a single ACID transaction (`save` + `history` + `audit`) so partial failures roll back atomically.
- **SoD Enforcement:** Enforced in **both** `CorrelationReviewService` (`403 SOD_VIOLATION` + `DENIED` audit event persisted in its own transaction before raising) **and** PostgreSQL `ck_cs_corr_sod_no_self_verify`.
- **Audit & History Immutability:** `cross_source_correlation_history` and `cross_source_correlation_audit` are append-only at both privilege (`SELECT, INSERT`) and trigger (`BEFORE UPDATE OR DELETE`) levels.

---

## 6. Compatibility & Regression Assessment

- **Existing API Contracts (`/api/v1/correlation/*`):** 100% preserved! `PostgresCorrelationRepository` will implement the existing `CorrelationRepository` protocol and return identical `CorrelationRecord`, `CorrelationHistoryEntry`, `CorrelationBatchResult`, and `CorrelationAuditEvent` Pydantic DTOs.
- **Existing C01 Vertical Slice (Tasks 16B & 16C):** Zero breaking changes — `correlation_links`, `assurance_runs`, `assurance_cases`, and `C01CanonicalUpsertAdapter` are completely untouched.
- **Existing Ingestion Orchestration (Task 15 / Migration `0012`):** Zero schema or runtime conflicts; `0013` cleanly builds on `0012`.
- **Existing Correlation Tests (`backend/tests/test_evidence_correlation_p1t10.py`):** **5 / 5 PASSED** on baseline `4ca86dc`; in Task 18B, FastAPI routes should inject `PostgresCorrelationRepository(db)` via `Depends(get_db)` while keeping `InMemoryCorrelationRepository` available for unit tests.

---

## 7. Carried-Forward Risks (Task 17A/17B) & Task 18 Risk Register

| Risk ID | Origin | Severity | Status | Impact on Task 18 & Mitigation |
|---|---|---|---|---|
| **`R-01`** | Task 17A/17B | **Medium** | **OPEN (Carried Forward)** | Missing worker lease fencing token on `PostgresOrchestrationStore.transition_job()` / `update_job()`. Does **not** block Migration `0013` DDL; if ingestion workers later invoke correlation automatically, `0013`'s `uq_cs_corr_org_idemp` + `FOR UPDATE` guarantees idempotent correlation writes, while `R-01` remains tracked for dedicated worker hardening. |
| **`R-03`** | Task 17A/17B | **Low/Medium** | **OPEN (Carried Forward)** | `worker.py` error path commits `transition_job(FAILED)`, `save_attempt()`, and `append_dead_letter()` in separate transactions. Independent of Task 18; remains tracked for dedicated worker hardening. |
| **`R-18-01`** | Task 18A | **Medium** | **OPEN (Pre-18B Gate)** | `CorrelationReviewService._transition()` currently writes a `DENIED` audit event and then raises `ApiException(403)`. Under a single DB session with automatic rollback on exception, that `DENIED` SoD audit row could be rolled back unless committed before raising! Task 18B MUST explicitly commit the `DENIED` SoD audit event before raising `403`. |
| **`R-18-02`** | Task 18A | **Medium** | **OPEN (Pre-18B Gate)** | Concurrent `correlate()` calls for the same edge could collide on `id` / `uq_cs_corr_org_edge` or `sequence_no`. Task 18B MUST use `FOR UPDATE` locking + deterministic `ON CONFLICT` handling. |
| **`R-18-03`** | Task 18A | **Low** | **OPEN (Pre-18B Gate)** | `backend/app/core/db_privileges.py` fail-closes on unclassified tables (`UnclassifiedTableError`). Task 18B MUST classify all 3 new tables (`64 -> 67`). |
| **`R-18-04`** | Task 18A | **Low** | **OPEN (Tooling)** | `backend/alembic/env.py` still only imports `canonical, entities, services`. Recommend importing `doc_intel_persistence`, `contract_knowledge`, `ingestion_orchestration`, and new `correlation` ORM models in Task 18B. |

---

## 8. Exact Disposable PostgreSQL Test & Verification Plan (Required in Task 18B)

Before any live migration of `supplier_contract_control`, Task 18B MUST prove all of the following on a freshly created **disposable PostgreSQL database** (`0012 -> 0013` under `scc_app`):
1. **Upgrade & Downgrade:** `0012 -> 0013`, verify single head & 67/67 `db_privileges.py` classification, downgrade `0013 -> 0012` (0 leftover tables/triggers/functions), re-upgrade `0012 -> 0013`.
2. **RLS & Tenant Isolation:** Tenant A cannot read/approve/reject/revoke Tenant B's correlations, history, or audit rows; missing `app.current_org_id` fails closed (`SELECT = 0`, `INSERT` rejected).
3. **Least-Privilege Grants:** Verify `scc_app` has `SELECT, INSERT, UPDATE` on `cross_source_correlations` and `SELECT, INSERT` ONLY on `cross_source_correlation_history` and `cross_source_correlation_audit` (`0` `DELETE`/`TRUNCATE`).
4. **Cross-Tenant FK Rejection:** Verify composite FKs reject cross-tenant `correlation_id`, `source_system_id`, `canonical_correlation_link_id`, and `actor_id`.
5. **Idempotency & Concurrency:** 2 concurrent threads calling `engine.correlate()` on identical records produce 1 persisted row (0 duplicate-key crashes); 2 concurrent approvals on the same pending correlation allow only 1 transition (`409 INVALID_STATE_TRANSITION` for the loser).
6. **Evidence Provenance, SoD & Immutability:** Self-approval blocked with `403 SOD_VIOLATION` AND `DENIED` audit row durably persisted; `UPDATE`/`DELETE`/`TRUNCATE` on history & audit tables rejected under both `scc_app` and `postgres` trigger; full engine dispose + fresh FastAPI app restart recovery verified.
7. **Regression Suites:** Existing `test_evidence_correlation_p1t10.py` (5/5), C01 E2E & Temporal Price (`16B` + `16C`), Ingestion Orchestration (`12` + `15`), Contract Knowledge (`13` + `13B`), and Frontend Vitest (`59/59`) + `npm run build`.

---

## 9. Rollback & Recovery Strategy

1. **Pre-Migration Backup (Mandatory before applying `0013` to dev DB):** Fresh `pg_dump -Fc` + `pg_restore --list` + disposable restore parity drill (same proven pattern as Task 17B).
2. **Immediate Abort (Zero post-0013 data):** `alembic downgrade 0012_ingestion_orchestration` cleanly removes all 3 `0013` tables + triggers/function with zero impact on `0001`–`0012`.
3. **Post-Data Recovery:** Forward-fix migration (`0014+`) to avoid data loss once live correlation decisions exist.

---

## 10. Explicitly `NOT VERIFIED` Items (Task 18A Is Assessment Only)

- **Migration `0013` DDL Execution on Disposable or Persistent PostgreSQL:** **NOT VERIFIED** (Migration `0013` has NOT been created or executed).
- **`PostgresCorrelationRepository` Implementation & Concurrency Proof:** **NOT VERIFIED** (not implemented in Task 18A).
- **End-to-End FastAPI `/api/v1/correlation/*` Restart Recovery on PostgreSQL:** **NOT VERIFIED** (current DI still uses `InMemoryCorrelationRepository`).

---

## 11. Mandatory Conditions Required Before Task 18B Authorization

1. ChatGPT independent review of this assessment (`SCC_TASK_18A_MIGRATION_0013_SAFETY_ASSESSMENT.md`) completed.
2. Product Owner approves Task 18B implementation (disposable-DB verification only — separate approval still required before applying `0013` to `supplier_contract_control`).
3. All 3 new tables classified in `backend/app/core/db_privileges.py` (`64 -> 67`).
4. Database-level SoD constraint (`ck_cs_corr_sod_no_self_verify`) and explicit pre-raise commit of `DENIED` SoD audit events (`R-18-01`) implemented.
5. Row-level locking (`FOR UPDATE`) and `ON CONFLICT` concurrency safety (`R-18-02`) implemented and tested under multi-threaded disposable PostgreSQL load.
6. Existing `correlation_links` (`0002`) preserved 100% intact with zero regressions on C01 (`16B`/`16C`) or Goods/Services Assurance.
7. Carried-forward risks `R-01` and `R-03` remain explicitly tracked as open hardening items.
