# SCC Task 18B — PostgreSQL Correlation Persistence Implementation Report

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `https://github.com/Aneesha0503/supplier-contract-control.git`  
**Branch:** `main`  
**Verified Starting Commit:** `10faaeabf10b2277501d00a2def8f0484147d01f` (Task 18A)  
**Target Blocker:** `GAP-02` (Code & Disposable-DB Complete; Dev DB Application Pending Separate PO Approval)  
**Alembic Code Head:** `0013_correlation_persistence` (single head; `down_revision = "0012_ingestion_orchestration"`)  
**Development Database (`supplier_contract_control`) Revision:** **`0012_ingestion_orchestration` (UNMODIFIED — Migration `0013` has NOT been applied to `supplier_contract_control`)**  
**Date:** 2026-12-29  
**Overall Status:** **`PASS`**

---

## 1. Implementation Summary

Task 18B implements durable PostgreSQL persistence for the SCC Cross-Source Evidence Correlation Engine, closing the code and repository gap (`GAP-02`) identified in Task 18A while strictly adhering to all security, concurrency, idempotency, and governance conditions:

1. **Migration `0013` (`backend/alembic/versions/0013_cross_source_correlation_persistence.py`):**
   - Revision ID: `0013_correlation_persistence` (28 chars, compliant with Alembic's `VARCHAR(32)` `alembic_version.version_num` column).
   - Down revision: `0012_ingestion_orchestration`.
   - Creates three additive tenant-isolated tables: `cross_source_correlations`, `cross_source_correlation_history`, and `cross_source_correlation_audit`.
   - Preserves existing `correlation_links` (`0002`) completely untouched — zero schema or data modifications.
2. **SQLAlchemy Models & Metadata Registration:**
   - Added `CrossSourceCorrelationORM`, `CrossSourceCorrelationHistoryORM`, and `CrossSourceCorrelationAuditORM` in `backend/app/models/correlation.py` on unified `Base.metadata` (`64 -> 67` tables).
   - Exported in `backend/app/models/__init__.py` and registered cleanly in `backend/alembic/env.py`.
3. **Centralized Least-Privilege Policy (`backend/app/core/db_privileges.py`):**
   - Classified all 3 new tables (`64 -> 67` governed tables):
     - `cross_source_correlations`: `GOVERNED_BUSINESS_ENTITY` (`SELECT, INSERT, UPDATE` for `scc_app`; NO `DELETE`/`TRUNCATE`).
     - `cross_source_correlation_history`: `IMMUTABLE_APPEND_ONLY` (`SELECT, INSERT` ONLY for `scc_app`).
     - `cross_source_correlation_audit`: `IMMUTABLE_APPEND_ONLY` (`SELECT, INSERT` ONLY for `scc_app`).
4. **PostgreSQL Repository (`backend/app/modules/correlation/postgres_repository.py`):**
   - Implements full `CorrelationRepository` protocol plus concurrency-safe `upsert_correlation()`, concurrency-safe `transition_relationship()`, and isolated-session `append_denied_audit_independent()`.
5. **Production FastAPI DI (`backend/app/api/v1/correlation.py`):**
   - Replaced `InMemoryCorrelationRepository` singleton in production dependency injection with `PostgresCorrelationRepository(db)` bound to `Depends(get_db)`.
   - Preserved `get_correlation_engine` / `get_correlation_review_service` dependency overrides so existing Task 10 unit tests remain 100% compatible.
6. **Mandatory Task 18A Safety Conditions Enforced:**
   - Corrected SoD `CHECK` constraint (`ck_cs_corr_sod_no_self_verify`).
   - Entity-type-qualified idempotency key (`compute_correlation_idempotency_key()`).
   - Independent-session denied SoD audit durability (`R-18-01`) with explicit HTTP `500 AUDIT_PERSISTENCE_FAILED` on persistence failure and zero side-effect commits on caller sessions.
   - Real PostgreSQL multi-connection concurrency verified under `FOR NO KEY UPDATE` and `INSERT ... ON CONFLICT DO NOTHING RETURNING id`.

---

## 2. Migration `0013` Schema Details

| Table | Purpose | Primary / Unique Keys | Tenant FKs | RLS & Policy | `scc_app` Grants | Immutability |
|---|---|---|---|---|---|---|
| `cross_source_correlations` | Current canonical cross-source correlation state, evidence, scores, and review metadata | `PK (id)`, `UQ (organization_id, id)`, `UQ (organization_id, relationship_type, source_entity_type, source_canonical_id, target_entity_type, target_canonical_id)`, `UQ (organization_id, idempotency_key)` | `organizations(id)`, `(organization_id, source_system_id) -> source_systems`, `(organization_id, target_system_id) -> source_systems`, `(organization_id, proposed_by_actor_id) -> users`, `(organization_id, reviewed_by_id) -> users` | `ENABLE` + `FORCE` + fail-closed `tenant_isolation_cross_source_correlations` | `SELECT, INSERT, UPDATE` | `ck_cs_corr_ver_pos`, `ck_cs_corr_conf_bounds`, `ck_cs_corr_no_self_edge`, `ck_cs_corr_sod_no_self_verify` |
| `cross_source_correlation_history` | Append-only sequential state-transition ledger (`sequence_no` 1..N per correlation) | `PK (id)`, `UQ (organization_id, id)`, `UQ (organization_id, correlation_id, sequence_no)` | `organizations(id)`, `(organization_id, correlation_id) -> cross_source_correlations`, `(organization_id, actor_id) -> users` | `ENABLE` + `FORCE` + fail-closed `tenant_isolation_cross_source_correlation_history` | `SELECT, INSERT` | Scoped `BEFORE UPDATE OR DELETE` trigger `prevent_corr_append_only_mutation()` |
| `cross_source_correlation_audit` | Append-only audit log for creations, updates, transitions, and denied SoD/RBAC attempts | `PK (id)`, `UQ (organization_id, id)` | `organizations(id)`, `(organization_id, correlation_id) -> cross_source_correlations`, `(organization_id, actor_id) -> users` | `ENABLE` + `FORCE` + fail-closed `tenant_isolation_cross_source_correlation_audit` | `SELECT, INSERT` | Scoped `BEFORE UPDATE OR DELETE` trigger `prevent_corr_append_only_mutation()` |

**Engineering Note on `correlation_links` Preservation:**
During disposable PostgreSQL migration testing, `correlation_links` (`0002`) was verified to have `PRIMARY KEY (id)` and `uq_corr_links_org_edge`, without `UNIQUE (organization_id, id)`. Because Task 18B strictly prohibits altering `correlation_links`, `canonical_correlation_link_id` is stored as an optional nullable UUID column without adding an invalid composite FK or a non-tenant-scoped single-column FK.

**Engineering Note on Revision Identifier Length:**
Alembic's `alembic_version.version_num` column is `VARCHAR(32)`. Initial testing caught a `StringDataRightTruncation` error with a 41-character name; the revision identifier was shortened to `0013_correlation_persistence` (28 characters), matching `0012_ingestion_orchestration` (28 chars) and `0011_scc_app_privilege_parity` (29 chars).

---

## 3. Repository Architecture

`PostgresCorrelationRepository` (`backend/app/modules/correlation/postgres_repository.py`) implements:
- **Deterministic RLS Binding:** Every read/write method invokes `set_rls_org_context(self.db, org_uuid)` so tenant isolation is enforced inside PostgreSQL RLS.
- **Atomic Upsert (`upsert_correlation`):**
  1. Locks existing edge with `SELECT ... FOR UPDATE` when present.
  2. For new edges, executes `INSERT ... ON CONFLICT (organization_id, id) DO NOTHING RETURNING id`. If a concurrent worker inserted the same deterministic correlation first, the losing worker falls through to `SELECT ... FOR UPDATE` on the winning row and deterministically returns `UNCHANGED_DUPLICATE` or applies a `VERSION_UPDATED` transition with monotonic `sequence_no = MAX(sequence_no) + 1`.
  3. Writes matching `cross_source_correlation_history` and `cross_source_correlation_audit` rows inside the same transaction.
- **Atomic Review Transition (`transition_relationship`):**
  1. Acquires row lock with `SELECT ... FOR NO KEY UPDATE` (`with_for_update(key_share=True)`).
  2. Enforces Separation of Duties (`proposed_by_actor_id == actor.id` on `VERIFIED` target) and writes `DENIED` audit via `append_denied_audit_independent()`.
  3. Validates FSM transition (`ALLOWED_CORRELATION_TRANSITIONS`), returning HTTP `409 INVALID_STATE_TRANSITION` to any losing concurrent reviewer.
  4. Increments `version_stamp` and appends sequential history + `SUCCESS` audit rows atomically.

---

## 4. SoD Constraint Correction

In Task 18A, the originally proposed `CHECK` expression allowed `VERIFIED` rows with a non-NULL `proposed_by_actor_id` and `reviewed_by_id IS NULL`. Task 18B enforces the corrected database-level constraint:

```sql
CONSTRAINT ck_cs_corr_sod_no_self_verify CHECK (
    state <> 'VERIFIED'
    OR proposed_by_actor_id IS NULL
    OR (reviewed_by_id IS NOT NULL AND proposed_by_actor_id <> reviewed_by_id)
)
```

- **Deterministic Tier-1 auto-verified correlations:** `engine.py` sets `proposed_by_actor_id = None` (system deterministic match), permitting `VERIFIED` with `reviewed_by_id = None`.
- **Human-proposed / review-gated correlations:** `proposed_by_actor_id` is populated; transitioning to `VERIFIED` requires a non-NULL `reviewed_by_id` strictly distinct from `proposed_by_actor_id`.
- **Verified in `test_02`:** Direct SQL tests proved `REJECT` for self-approval (`proposed == reviewed`), `REJECT` for `VERIFIED` with `proposed != NULL` and `reviewed IS NULL`, and `ALLOW` for distinct reviewer, deterministic auto-verified (`proposed IS NULL`), and non-verified states (`PENDING_REVIEW`).

---

## 5. Idempotency Key Correction

`compute_correlation_idempotency_key()` in `backend/app/modules/correlation/provenance.py` was updated to include `source_entity_type` and `target_entity_type` using deterministic JSON array serialization prior to SHA-256 hashing:

```python
payload = json.dumps(
    [
        tenant_id,
        relationship_type.value,
        source_entity_type,
        source_canonical_id,
        source_version_fingerprint,
        target_entity_type,
        target_canonical_id,
        target_version_fingerprint,
        rule_version,
    ],
    separators=(",", ":"),
)
```

**Verified in `test_01`:** Identical canonical IDs with different entity types (`PURCHASE_ORDER` vs `CONTRACT`, or `INVOICE` vs `GOODS_RECEIPT`) produce distinct 64-char SHA-256 keys, while identical inputs remain 100% deterministic.

---

## 6. Denied Audit Transaction Isolation (`R-18-01`)

`append_denied_audit_independent()` opens a **dedicated, independent SQLAlchemy `Session(bind=self.db.get_bind())`** with its own RLS context (`set_rls_org_context(audit_session, org_uuid)`), inserts the `DENIED` audit row into `cross_source_correlation_audit`, and commits only that independent session:
- **Zero Side-Effect Commits:** The caller's request session is never committed or mutated; unrelated uncommitted writes in the request session remain uncommitted and roll back cleanly when HTTP `403 SOD_VIOLATION` is raised.
- **No Lock Self-Deadlock:** Because `transition_relationship()` locks the parent `cross_source_correlations` row using `SELECT ... FOR NO KEY UPDATE` (not `FOR UPDATE`), PostgreSQL's foreign-key `FOR KEY SHARE` check in the independent audit session succeeds immediately without blocking, while concurrent reviewers (`FOR NO KEY UPDATE` vs `FOR NO KEY UPDATE`) still strictly serialize.
- **Explicit Failure Surfacing:** If the independent audit session fails to commit, `append_denied_audit_independent()` rolls back the audit session and raises HTTP `500 AUDIT_PERSISTENCE_FAILED` — never silently swallowing audit persistence failures.

---

## 7. Real PostgreSQL Concurrency Verification

Executed in `test_04_real_postgres_concurrency_inserts_updates_and_competing_reviews` using real multi-threaded `ThreadPoolExecutor` + `threading.Barrier` across separate PostgreSQL connections (`scc_app` role):
1. **Simultaneous First Inserts (4 concurrent threads):** Exactly 1 `cross_source_correlations` row created, `version_stamp == 1`, `sequence_no == [1]`, zero duplicate-key errors, 1 `NEW` + 3 `UNCHANGED_DUPLICATE`.
2. **Simultaneous Version Updates (4 concurrent threads, distinct fingerprints):** Serialized cleanly under `FOR UPDATE`, `version_stamp == 5`, contiguous gap-free `sequence_no == [1, 2, 3, 4, 5]`.
3. **Competing Human Approvals (2 distinct reviewers simultaneously approving the same `PENDING_REVIEW` edge):** Serialized cleanly under `FOR NO KEY UPDATE`; exactly 1 reviewer receives `VERIFIED` and 1 reviewer receives HTTP `409 INVALID_STATE_TRANSITION`, with exactly 1 approval history row appended.

---

## 8. RLS, Least-Privilege, Metadata & Downgrade Verification

- **Alembic Single Head:** `0013_correlation_persistence (head)` (verified via `alembic heads`).
- **Unified `Base.metadata` Parity:** `67 / 67` tables registered on `Base.metadata`; zero column drift between ORM and live disposable PostgreSQL schema.
- **Centralized Privilege Policy (`db_privileges.py`):** `67 / 67` governed tables classified and verified on disposable PostgreSQL; `0` tables owned by `scc_app`; `scc_app` has `SELECT, INSERT, UPDATE` on `cross_source_correlations` and `SELECT, INSERT` ONLY on `cross_source_correlation_history` & `cross_source_correlation_audit`.
- **RLS `ENABLE` + `FORCE` & Missing-Tenant Fail-Closed:** Verified on all 3 tables; missing `app.current_org_id` returns `0` rows on `SELECT` and rejects `INSERT`; cross-tenant visibility is `0` rows.
- **Append-Only Immutability:** `UPDATE`, `DELETE`, and `TRUNCATE` rejected for `scc_app`; `UPDATE` and `DELETE` rejected for `postgres` superuser by `prevent_corr_append_only_mutation()`.
- **Clean Downgrade & Re-Upgrade:** Verified `0012 -> 0013 -> 0012 -> 0013` on a clean disposable PostgreSQL database; downgrade removes all 3 tables and `prevent_corr_append_only_mutation()` without touching `0001–0012` objects.
- **Full Restart Recovery:** Verified in `test_05` by disposing the SQLAlchemy engine, creating a brand-new engine + FastAPI `TestClient` (no overrides for correlation repo), and confirming persisted correlations, history, and audit survive intact.

---

## 9. Regression Test Results

| Suite | Command | Result | Duration |
|---|---|---|---|
| **Task 18B Disposable PG Suite** | `pytest backend/tests/test_correlation_persistence_pg_18b.py` | **5 / 5 PASSED** | Included below |
| **Task 10 Correlation Unit & API Suite** | `pytest backend/tests/test_evidence_correlation_p1t10.py` | **5 / 5 PASSED** | Included below |
| **Task 16C C01 Canonical Upsert E2E** | `pytest backend/tests/test_c01_canonical_upsert_e2e_16c.py` | **2 / 2 PASSED** | Included below |
| **Task 16B C01 Temporal & Case Escalation** | `pytest backend/tests/test_c01_temporal_price_and_case_escalation_16b.py` | **2 / 2 PASSED** | Included below |
| **Task 15 Ingestion PG Suite** | `pytest backend/tests/test_ingestion_orchestration_pg_p1t15.py` | **5 / 5 PASSED** | Included below |
| **Task 12 Ingestion Unit & API Suite** | `pytest backend/tests/test_ingestion_orchestration_p1t12.py` | **6 / 6 PASSED** | Included below |
| **Task 13 Contract Knowledge Unit Suite** | `pytest backend/tests/test_contract_knowledge_p1t13.py` | **6 / 6 PASSED** | Included below |
| **Task 13B Contract Knowledge PG Suite** | `pytest backend/tests/test_contract_knowledge_pg_p1t13b.py` | **5 / 5 PASSED** | Included below |
| **Combined Backend Regression Run** | All 8 suites above in one run | **36 / 36 PASSED** | `112.87s` |
| **Frontend Vitest Suite** | `npm test -- --run` | **59 / 59 PASSED** (`12 / 12` files) | `3.54s` |
| **Frontend Production Build** | `npm run build` (`tsc -b && vite build`) | **PASS (0 errors)** | `14.75s` |

---

## 10. Remaining Risks & Strict Database Confirmation

### Carried-Forward Risks (Explicitly Retained OPEN)
- **`R-01` (OPEN):** Worker lease fencing token hardening in `backend/app/modules/ingestion_orchestration/` (carried forward from Task 17A/17B/18A; not closed by Task 18B).
- **`R-03` (OPEN):** Atomic failed-job / DLQ commit boundary in `backend/app/modules/ingestion_orchestration/` (carried forward from Task 17A/17B/18A; not closed by Task 18B).

### Explicit Development Database Confirmation
- **Development Database (`supplier_contract_control`):** Verified read-only at **`0012_ingestion_orchestration`** (`65` public tables; `0` `cross_source_correlation*` tables present).
- **Migration `0013_correlation_persistence` has NOT been applied to `supplier_contract_control`.**
- **Ephemeral Disposable Databases:** `0` leftover `scc_t18b_*` databases remaining on PostgreSQL.
- **Next Gate:** Independent ChatGPT review of Task 18B and explicit Product Owner approval before any controlled application of Migration `0013_correlation_persistence` to `supplier_contract_control` (**Task 18C**).
