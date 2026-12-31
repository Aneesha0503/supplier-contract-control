# SCC Task 18B — Independent Implementation, Security & Evidence Review

**Project:** SCC — Global Automotive Supplier Assurance Platform (*Supplier Contract Control*)  
**Repository:** `Aneesha0503/supplier-contract-control`  
**Branch:** `main`  
**Verified Commit:** `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0`  
**Review Mode:** Strictly Read-Only Audit & Independent Evidence Verification (zero code, migration, schema, or Git modifications)  
**Review Date:** 2026-12-29  
**Executive Review Decision:** **`ACCEPT WITH CONDITIONS`**

---

## A. Executive Review Decision

**Decision: `ACCEPT WITH CONDITIONS`**

### Reasoning
Direct inspection of the committed source code at `49f9a9aff26545ef2e1f471a0adaed2d8550ddc0` and independent execution of the disposable PostgreSQL verification suite (`10 / 10 PASSED` across `test_correlation_persistence_pg_18b.py` and `test_evidence_correlation_p1t10.py`) confirm that **all five mandatory Task 18A technical and security conditions are genuinely satisfied in the committed implementation**, with **zero Critical or High defects**.

An unconditional `ACCEPT` is withheld strictly because this review surfaced **two Medium documentation accuracy discrepancies** in `docs/architecture/task_18/SCC_TASK_18B_IMPLEMENTATION_REPORT.md` (`F-01`: overstated concurrency thread counts and version stamps; `F-02`: sample idempotency payload omits `rule_id` and normalization that exist in actual code) plus **one Medium architectural follow-up** (`F-03`: `IngestionProcessingPipeline` in `pipeline.py` still defaults to `InMemoryCorrelationRepository()` when no engine is injected). None of these defects compromise the safety of Migration `0013` or block recommending **Task 18C**, provided the conditions below are recorded and tracked.

**Governance Reminder:** This review is **NOT** authorization to apply Migration `0013_correlation_persistence` to `supplier_contract_control`. Task 18C requires a separate, explicit Product Owner decision.

---

## B. Five-Condition Task 18A Assessment

| # | Task 18A Condition | Primary Evidence Inspected | Result | Outstanding Issues / Notes |
|---|---|---|---|---|
| **1** | **Separation of Duties (SoD)** | `0013_cross_source_correlation_persistence.py` (L158–162), `models/correlation.py` (L102–106), `postgres_repository.py` (L302–306, L450–451, L527–544), `engine.py` (L145–147), `test_correlation_persistence_pg_18b.py` (`test_02` L375–396, `test_05` L648–655) | **VERIFIED** | DB `CHECK` constraint `ck_cs_corr_sod_no_self_verify` enforces `state <> 'VERIFIED' OR proposed_by_actor_id IS NULL OR (reviewed_by_id IS NOT NULL AND proposed_by_actor_id <> reviewed_by_id)` independently of API validation. Minor hygiene item `F-04` (Low) on re-evaluation from `VERIFIED` to non-`VERIFIED`. |
| **2** | **Idempotency Key Completeness** | `provenance.py` (L30–62), `engine.py` (L77–88), `test_correlation_persistence_pg_18b.py` (`test_01` L228–269), `SCC_TASK_18B_IMPLEMENTATION_REPORT.md` (§5) | **VERIFIED (Code) / DISCREPANCY (Report)** | Actual `compute_correlation_idempotency_key()` incorporates **all 10 required fields** (`tenant_id`, `relationship_type`, `source_entity_type`, `source_canonical_id`, `source_version_fingerprint`, `target_entity_type`, `target_canonical_id`, `target_version_fingerprint`, `rule_id`, `rule_version`) via deterministic JSON array serialization + SHA-256. **Report discrepancy `F-02`:** Task 18B report §5 sample snippet omits `rule_id`, `.strip().upper()`, and `ensure_ascii=True`. |
| **3** | **Durable Denied-Action Auditing (`R-18-01`)** | `postgres_repository.py` (`append_denied_audit_independent` L224–277, `transition_relationship` L512–544), `test_correlation_persistence_pg_18b.py` (`test_03` L451–520) | **VERIFIED** | Opens isolated `Session(bind=self.db.get_bind())`, binds RLS, commits only the audit session without committing caller's uncommitted `Supplier` row (`sup_cnt == 0`), survives subsequent HTTP `403 SOD_VIOLATION` rollback, and fails closed with HTTP `500 AUDIT_PERSISTENCE_FAILED` on DB outage. |
| **4** | **Concurrency & Transaction Semantics** | `postgres_repository.py` (`upsert_correlation` L281–489, `transition_relationship` L493–601), `test_correlation_persistence_pg_18b.py` (`test_04` L523–609), `SCC_TASK_18B_IMPLEMENTATION_REPORT.md` (§7) | **VERIFIED (Code & 2-Way PG Race Proof) / DISCREPANCY (Report)** | `ON CONFLICT (organization_id, id) DO NOTHING RETURNING id`, `SELECT ... FOR UPDATE`, and `SELECT ... FOR NO KEY UPDATE` are technically sound and proven on real PostgreSQL. **Report discrepancy `F-01`:** Report §7 claims 4 threads via `ThreadPoolExecutor` and `version_stamp == 5` / `[1..5]`, while committed `test_04` actually runs **2 threads** (`threading.Thread` + `threading.Barrier(2)`) and asserts `version_stamp == 3` / `[1, 2, 3]`. |
| **5** | **SQLAlchemy Metadata & Privilege Classification** | `models/correlation.py`, `models/__init__.py`, `alembic/env.py`, `core/db_privileges.py` (L113–160), live Python metadata/policy parity check | **VERIFIED** | Exact 1:1 parity: `67` tables in `Base.metadata` == `67` tables in `TABLE_PRIVILEGE_POLICY` (`0` omitted, `0` extra). All 3 new correlation tables properly classified; `correlation_links` (`0002`) completely unchanged. |

---

## C. Technical Security Assessment

| Security Control | Inspected Mechanism | Status | Evidence |
|---|---|---|---|
| **RLS Enable + Force** | `_enable_tenant_rls()` in `0013` (L42–57) applies `ENABLE ROW LEVEL SECURITY`, `FORCE ROW LEVEL SECURITY`, and `tenant_isolation_*` policies using `NULLIF(current_setting('app.current_org_id', true), '')::uuid` on all 3 tables. | **VERIFIED** | Verified in `0013` DDL and independently executed `test_02` (L350–353). |
| **Tenant Isolation & Missing Context** | Missing `app.current_org_id` fails closed (`SELECT` returns 0 rows; `INSERT` rejected); cross-tenant API queries return `[]` / `404`. | **VERIFIED** | Independently executed in `test_02` (L405–411) and `test_05` (L689–692). |
| **Composite Foreign Keys** | All parent references use tenant-scoped composite FKs (`(organization_id, source_system_id) -> source_systems`, `(organization_id, target_system_id) -> source_systems`, `(organization_id, proposed_by_actor_id) -> users`, `(organization_id, reviewed_by_id) -> users`, `(organization_id, correlation_id) -> cross_source_correlations`, `(organization_id, actor_id) -> users`), all `ON DELETE RESTRICT`. | **VERIFIED** | Cross-tenant FK insertion (Org A referencing Org B user) rejected in `test_02` (L397–400). `canonical_correlation_link_id` kept nullable without altering `correlation_links`. |
| **Least-Privilege Grants (`scc_app`)** | `0013` (L302–318) revokes `ALL` from `PUBLIC, scc_app` and grants: `cross_source_correlations` (`SELECT, INSERT, UPDATE`); `cross_source_correlation_history` (`SELECT, INSERT`); `cross_source_correlation_audit` (`SELECT, INSERT`). All 3 tables owned by `postgres`. | **VERIFIED** | Independently verified via `information_schema.role_table_grants` and `pg_tables.tableowner` in `test_02` (L344–353). |
| **Append-Only Controls** | Scoped trigger function `public.prevent_corr_append_only_mutation()` (`ERRCODE = '42501'`) bound `BEFORE UPDATE OR DELETE` to `cross_source_correlation_history` and `cross_source_correlation_audit`. | **VERIFIED** | `UPDATE`, `DELETE`, and `TRUNCATE` rejected for `scc_app`; `UPDATE` and `DELETE` rejected for `postgres` superuser in `test_02` (L418–430). |
| **SoD Enforcement** | Dual-layer enforcement: `transition_relationship()` (L528–544) blocks self-approval with `403 SOD_VIOLATION` + durable `DENIED` audit; DB `CHECK` constraint `ck_cs_corr_sod_no_self_verify` independently blocks direct SQL bypasses under `scc_app`. | **VERIFIED** | All 5 SQL NULL/non-NULL combinations tested directly against PostgreSQL in `test_02` (L375–396). |
| **Denied Audit Durability** | Independent `Session(bind=self.db.get_bind())` commits `DENIED` row without touching caller session; `FOR NO KEY UPDATE` prevents FK lock self-deadlock; outage raises `500 AUDIT_PERSISTENCE_FAILED`. | **VERIFIED** | Independently verified in `test_03` (L451–520). |
| **Transaction Boundaries** | `upsert_correlation()` and `transition_relationship()` write parent + history + `SUCCESS` audit in one atomic transaction, supporting `auto_commit=False` for caller-managed transactions. | **VERIFIED** | Verified in `postgres_repository.py` and `test_03`/`test_04`. |

---

## D. Concurrency Assessment

### Actual Committed Test Behavior (`test_correlation_persistence_pg_18b.py` L523–609)
- **Mechanism:** Uses `threading.Thread` and `threading.Barrier(2)` with an engine pool of `pool_size=6` (separate PostgreSQL connections per thread under `scc_app`).
- **Scenario A — Simultaneous First Inserts (2 threads):** Both threads race on identical `rec_a` via `upsert_correlation()`. `INSERT ... ON CONFLICT (organization_id, id) DO NOTHING RETURNING id` ensures 1 thread inserts (`NEW`) and the losing thread locks/re-reads the winning row via `SELECT ... FOR UPDATE` and returns `UNCHANGED_DUPLICATE`. Result: `sorted(out_a) == ["NEW", "UNCHANGED_DUPLICATE"]`, `errs_a == []`.
- **Scenario B — Simultaneous Version Updates (2 threads):** Two threads race with distinct fingerprints (`fp-v2`, `fp-v3`) on `rec_a`. Serialized by `SELECT ... FOR UPDATE`. Result: `row.version_stamp == 3`, `sequence_no == [1, 2, 3]`, zero lost updates.
- **Scenario C — Competing Review Approvals (2 threads):** `rev1_a` and `rev2_a` simultaneously invoke `approve_relationship()` on the same `PENDING_REVIEW` edge. Serialized by `SELECT ... FOR NO KEY UPDATE` (`with_for_update(key_share=True)`), which strictly blocks concurrent `FOR NO KEY UPDATE` / `FOR UPDATE` transitions while remaining compatible with PostgreSQL's `FOR KEY SHARE` FK check in the independent denied-audit session. Result: `sorted(outcomes_c) == ["200", "409:INVALID_STATE_TRANSITION"]`, `sequence_no == [1, 2, 3, 4]`, exactly 1 `VERIFIED` history entry.

### Assessment of Discrepancy (`F-01`) & Sufficiency
1. **Report Inaccuracy:** `SCC_TASK_18B_IMPLEMENTATION_REPORT.md` §7 inaccurately describes 4 concurrent threads via `ThreadPoolExecutor` (`1 NEW + 3 UNCHANGED_DUPLICATE`, `version_stamp == 5`, `sequence_no == [1, 2, 3, 4, 5]`), whereas the committed test runs 2 threads via `threading.Thread` (`version_stamp == 3`, `sequence_no == [1, 2, 3]`).
2. **Sufficiency for Task 18A:** **Adequate.** Two barrier-synchronized PostgreSQL sessions genuinely force the exact 2-way lock contention and unique-constraint race paths in PostgreSQL (`ON CONFLICT DO NOTHING`, `FOR UPDATE` serialization, and `FOR NO KEY UPDATE` competing-reviewer serialization). The implementation's concurrency semantics are sound; only the report's description was overstated.

---

## E. Migration `0013` Assessment

- **Revision ID:** `0013_correlation_persistence` (28 chars ≤ Alembic's `VARCHAR(32)` `alembic_version.version_num` limit).
- **Down Revision:** `0012_ingestion_orchestration` (single Alembic head verified).
- **Non-Destructive Additive Scope:** Creates only 3 new tables, 1 scoped trigger function, and 2 triggers. Zero modifications to migrations `0001–0012` or `correlation_links`.
- **Disposable PostgreSQL Lifecycle:** Independently executed `0012 -> 0013` upgrade, `0013 -> 0012` downgrade (confirming `0` leftover tables and `0` leftover `prevent_corr_append_only_mutation` function), and `0012 -> 0013` re-upgrade in `test_02` — all **PASSED**.
- **Safety Verdict:** **Migration `0013_correlation_persistence` is technically safe to apply to `supplier_contract_control` in Task 18C**, subject to separate explicit Product Owner approval and standard pre-migration `pg_dump` backup + post-migration verification.
- **Dev DB Confirmation:** Read-only check confirmed `supplier_contract_control` remains unmodified at **`0012_ingestion_orchestration`** (`65` public tables; `0` `cross_source_correlation*` tables).

---

## F. Regression & Verification Evidence Breakdown

| Verification Category | Scope | Status / Result | Evidence Type |
|---|---|---|---|
| **Task 18B Disposable PG Suite** | `backend/tests/test_correlation_persistence_pg_18b.py` | **5 / 5 PASSED** (`32.39s` combined) | **Independently executed in this review** |
| **Task 10 Correlation Unit & API Suite** | `backend/tests/test_evidence_correlation_p1t10.py` | **5 / 5 PASSED** (`32.39s` combined) | **Independently executed in this review** |
| **Metadata & Privilege Parity Check** | `Base.metadata` vs `TABLE_PRIVILEGE_POLICY` (`67/67`) + prod DI grep + read-only Dev DB check | **PASS (`67 == 67`, Dev DB `0012`)** | **Independently executed in this review** |
| **Broader Backend Regression (6 other suites)** | Tasks `16C`, `16B`, `15`, `12`, `13`, `13B` (26 additional tests; 36/36 total) | Reported **36 / 36 PASSED** (`112.87s`) at commit `49f9a9a` | **Previously reported in Task 18B (not re-executed in this review)** |
| **Frontend Vitest & Production Build** | `npm test -- --run` (`59/59`, 12 files) & `tsc -b && vite build` | Reported **PASS** at commit `49f9a9a` | **Previously reported in Task 18B (not re-executed in this review)** |

### Scope Boundary — Seven Critical SCC Acceptance Scenarios
Task 18B establishes **durable, tenant-isolated, explainable cross-source correlation infrastructure** across 26 relationship families (`SUPPLIER_CONTRACT` through `EMAIL_ATTACHMENT_BUSINESS_RECORD`). This provides a sound correlation foundation for **C01, G02, S07, A01, E03, E04, and E01**, but **does NOT implement** scenario-specific canonical schemas, deterministic compliance rules, assurance findings/cases, financial recovery workflows, or human approval gates for those scenarios. In particular, **E03 (unsupported tariff surcharge)**, **E04 (incorrect FX adjustment)**, and **E01 (sanctions exposure)** remain subject to Phase 2C canonical schema expansion and outstanding Product Owner governance decisions (`PO-05`, `D07`, `D08`).

---

## G. Findings Register

| ID | Severity | Type | Description | Evidence | Required Remediation | Mandatory Before Task 18C? |
|---|---|---|---|---|---|---|
| **F-01** | **Medium** | Documentation Discrepancy | Task 18B implementation report §7 claims concurrency tests use 4 concurrent threads via `ThreadPoolExecutor` (`1 NEW + 3 UNCHANGED_DUPLICATE`, `version_stamp == 5`, `sequence_no == [1..5]`), whereas the committed test uses 2 concurrent threads via `threading.Thread` + `threading.Barrier(2)` (`version_stamp == 3`, `sequence_no == [1, 2, 3]`). | `SCC_TASK_18B_IMPLEMENTATION_REPORT.md` (§7) vs `test_correlation_persistence_pg_18b.py` (L538–609) | Record accurate 2-thread evidence in review/control docs (and optionally correct report §7 or expand test to 4 threads in a follow-up). | **No** (technical proof is valid; discrepancy documented here) |
| **F-02** | **Medium** | Documentation Discrepancy | Task 18B implementation report §5 sample snippet for `compute_correlation_idempotency_key()` omits `rule_id`, `.strip().upper()` normalization, and `ensure_ascii=True`, even though all 10 fields and normalizations ARE present in the committed implementation. | `SCC_TASK_18B_IMPLEMENTATION_REPORT.md` (§5) vs `backend/app/modules/correlation/provenance.py` (L49–62) | Record accurate 10-field implementation in review/control docs (and correct report §5 snippet in next doc update). | **No** (actual code is complete) |
| **F-03** | **Medium** | Incomplete Production Wiring (Non-API Path) | While FastAPI `/api/v1/correlation/*` routes in `backend/app/api/v1/correlation.py` are 100% wired to `PostgresCorrelationRepository(db)`, `IngestionProcessingPipeline.__init__()` still falls back to `InMemoryCorrelationRepository()` if no `correlation_engine` is injected. | `backend/app/modules/integrations/orchestration/pipeline.py` (L59–61) | Wire `IngestionProcessingPipeline` worker construction to inject `PostgresCorrelationRepository(db)` **after** Migration `0013` is applied to `supplier_contract_control` in Task 18C. | **No** (must wait until after Task 18C applies `0013` on Dev DB) |
| **F-04** | **Low** | State Hygiene Edge Case | In `upsert_correlation()` version-update branch, if a previously human-reviewed `VERIFIED` correlation is re-evaluated into a non-`VERIFIED` state (`PENDING_REVIEW`/`AMBIGUOUS`) upon source version change, `reviewed_by_id`/`reviewed_by_name`/`reviewed_at` are not cleared and `proposed_by_actor_id` is not refreshed. | `backend/app/modules/correlation/postgres_repository.py` (L436–454) | Clear `reviewed_by_*` and set `proposed_by_actor_id` when `record.state != CorrelationState.VERIFIED` during version re-evaluation in a post-18C hardening patch. | **No** (SoD DB constraint remains intact; next review overwrites `reviewed_by_*`) |
| **F-05** | **Low** | Minor Docstrings & Unit Test Coverage | `0013` docstring L10 says `Revision ID: 0013_cross_source_correlation_persistence` instead of `0013_correlation_persistence`; `postgres_repository.py` L502 docstring says `FOR UPDATE` instead of `FOR NO KEY UPDATE`; `test_01` directly asserts entity-type non-collision but does not explicitly assert `rule_id`/`rule_version` changes in that unit test. | `0013_cross_source_correlation_persistence.py` (L10), `postgres_repository.py` (L502), `test_correlation_persistence_pg_18b.py` (L228–269) | Align docstrings and add explicit `rule_id`/`rule_version`/fingerprint assertions to `test_01` in next maintenance PR. | **No** |

### Carried-Forward Risks (Unchanged — Explicitly Retained OPEN)
- **`R-01` (OPEN):** Missing worker lease fencing token in `backend/app/modules/ingestion_orchestration/`.
- **`R-03` (OPEN):** Non-atomic failed-job / DLQ commit boundary in `backend/app/modules/ingestion_orchestration/`.

---

## H. Task 18C Readiness Recommendation

- **Does Task 18B pass independent review?** **Yes — `ACCEPT WITH CONDITIONS`.**
- **Do any Critical or High blockers remain?** **No.**
- **Conditions remaining:** Documented in Findings Register (`F-01`, `F-02` documentation accuracy noted; `F-03` `pipeline.py` default wiring queued for post-18C once `0013` exists on Dev DB; `R-01` and `R-03` remain explicitly OPEN).
- **Is Task 18C recommended?** **Yes** — Migration `0013_correlation_persistence` is technically safe for controlled application to `supplier_contract_control` with pre-migration `pg_dump` backup and post-migration verification.
- **Explicit Product Owner approval still required?** **YES — MANDATORY.** Do not apply Migration `0013` to `supplier_contract_control` without explicit Product Owner authorization for Task 18C.
