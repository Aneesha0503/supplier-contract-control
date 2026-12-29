# Phase 1 — Task 13C: Consolidated Migration Chain Audit & Deployment Readiness

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Audit Type:** Strictly Read-Only Consolidated Migration Chain Audit (`0001`–`0009` applied + `0010`–`0013` proposed)  
**Date:** 2026-12-24  
**Current Applied Head (Dev & Shared Test DBs):** `0009_document_extraction_history`  
**Overall Deployment Verdict:** **NO-GO** for the full `0010`–`0013` chain (missing executable scripts for `0010`–`0012` + `down_revision` and `conftest.py` corrections required); **CONDITIONAL GO** for standalone Contract Knowledge migration after 3 targeted pre-flight corrections.

---

## 1. Existing & Proposed Migration Dependency Graph

### A. Verified Applied Chain (`backend/alembic/versions/`) — Single-Head Linear Graph

Verified via `alembic history --verbose`:

```text
<base>
  └─► 0001_milestone_1_foundation          (22 Milestone 1 tables, RLS, audit_logs + trg_audit_logs_immutable)
        └─► 0002_canonical_transactions     (18 canonical enterprise transaction tables, ISO-4217 checks)
              └─► 0003_integration_runtime  (ingestion_batches, quarantine, replay, correlation_links)
                    └─► 0004_financial_assurance (assurance_runs, assurance_checks, goods financial assurance)
                          └─► 0005_services_assurance (9 services assurance canonical tables)
                                └─► 0006_supplier_foundation (supplier identity provenance & external mappings)
                                      └─► 0007_contract_versioning (contract_amendments, immutable contract_versions)
                                            └─► 0008_cv_lifecycle_hardening (scc_lifecycle_owner, SECURITY DEFINER procs, REVOKE UPDATE on contract_versions)
                                                  └─► 0009_document_extraction_history [CURRENT HEAD] (5 doc_intel extraction/review tables + triggers)
```

- **Single-head status:** **PASS** (exactly one head: `0009_document_extraction_history`).
- **Migrations `0001`–`0009` integrity:** Untouched and consistent with `app.core.database.Base.metadata`.

### B. Proposed Chain (`0010`–`0013`) — Current Repository Reality

```text
0009_document_extraction_history [APPLIED HEAD]
  ├─► [DESIGN ONLY — NO .py FILE] 0010_cross_source_evidence_correlation  (Task 10 report)
  │     └─► [DESIGN ONLY — NO .py FILE] 0011_supplier_assurance_evaluations (Task 11 report)
  │           └─► [DESIGN ONLY — NO .py FILE] 0012_durable_ingestion_orchestration (Task 12 report)
  └─► [STAGED .py FILE] 0013_contract_knowledge_model (backend/alembic/proposed/0013_contract_knowledge_model.py)
                        down_revision = "0009_document_extraction_history"   <-- BRANCHING CONFLICT IF 0010-0012 ARE ADDED
```

---

## 2. Migration-by-Migration Findings

### Migration `0010` — Cross-Source Evidence Correlation (Task 10)
- **Artifact Status:** Design-only in `docs/architecture/phase_1_task_10_cross_source_evidence_correlation_report.md`. **No Alembic `.py` file and no SQLAlchemy ORM models exist.**
- **Proposed Tables:** `cross_source_correlations`, `cross_source_correlation_history` (append-only).
- **Shared-Table Impact:** None. Preserves `0002`/`0003` `correlation_links` untouched.
- **Compatibility:** Compatible with `0001`–`0009` and `0013`. Requires authoring executable migration script with composite FKs, RLS `ENABLE` + `FORCE`, scoped append-only trigger, least-privilege `scc_app` grants, and `downgrade()`.

### Migration `0011` — Supplier Assurance Evaluations (Task 11)
- **Artifact Status:** Design-only in `docs/architecture/phase_1_task_11_supplier_assurance_evaluation_report.md`. **No Alembic `.py` file and no SQLAlchemy ORM models exist.**
- **Proposed Tables:** `supplier_assurance_evaluations`, `supplier_assurance_findings` (append-only).
- **Shared-Table Impact:** None. Preserves `0004` `assurance_runs` and `assurance_checks` untouched.
- **Compatibility:** Compatible with `0001`–`0009`, `0010`, `0012`, and `0013`. Requires authoring executable migration script + ORM models.

### Migration `0012` — Durable Ingestion Orchestration (Task 12)
- **Artifact Status:** Design-only in `docs/architecture/phase_1_task_12_ingestion_architecture_audit.md` and `phase_1_task_12_ingestion_pipeline_report.md`. **No Alembic `.py` file and no SQLAlchemy ORM models exist.**
- **Proposed Tables:** `ingestion_jobs`, `ingestion_job_attempts` (append-only), `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit` (append-only).
- **Shared-Table Impact:** None. Preserves `0003` `ingestion_batches` untouched.
- **Compatibility:** Compatible with `0001`–`0009`, `0010`, `0011`, and `0013`. Requires authoring executable migration script with `FOR UPDATE SKIP LOCKED` partial indexes, RLS, append-only triggers, and `downgrade()`.

### Migration `0013` — Contract Knowledge Model & Obligation Lifecycle (Task 13B)
- **Artifact Status:** Executable migration file staged at `backend/alembic/proposed/0013_contract_knowledge_model.py` + ORM models in `backend/app/models/contract_knowledge.py`. Empirically tested in a disposable PostgreSQL DB (`test_contract_knowledge_pg_p1t13b.py`, 4/4 passed).
- **Shared-Table Impact:**
  - Extends `obligations` (`0001`/`0007`) additively with 28 nullable/defaulted columns, backfills existing `VERIFIED_ACTIVE` rows cleanly, adds `ck_obligations_lifecycle_state`, `ck_obligations_authority_status`, `ck_obligations_sod_proposer_verifier`, composite FKs to `users` and self-FK `obligations`, and partial unique index `uq_obligations_org_extraction_candidate`.
  - Adds 4 new tables: `contract_clauses`, `obligation_state_transitions` (append-only), `contract_authority_resolutions` (append-only), `contract_conflicts`.
  - Hardens `scc_app` grants: revokes `DELETE` on `contracts`, `contract_amendments`, `obligations`, `document_obligation_candidates`, `contract_clauses`, `contract_conflicts`; revokes `UPDATE, DELETE` on `audit_logs`, `obligation_state_transitions`, `contract_authority_resolutions`.
- **Compatibility with `0008` & `0009`:**
  - Preserves `0008` `contract_versions` immutability triggers, `scc_lifecycle_owner` ownership, and `SECURITY DEFINER` procedures completely untouched.
  - Preserves `0009` `document_obligation_candidates` and triggers completely untouched.

---

## 3. Conflicts, Risks & Missing Dependencies

| ID | Severity | Finding | Impact |
|---|---|---|---|
| **F1** | **CRITICAL** | **Migrations `0010`, `0011`, `0012` do not exist as Alembic `.py` files.** | Cannot execute `alembic upgrade head` across the full `0010`–`0013` chain. Tasks 10, 11, and 12 still run on in-memory repositories in production until their migrations and PostgreSQL repositories are implemented. |
| **F2** | **CRITICAL** | **`0013` declares `down_revision = "0009_document_extraction_history"`.** | If `0010`–`0012` are added later chaining from `0009`, placing `0013` into `versions/` as-is will create **two Alembic heads** (`0012` and `0013`), breaking single-head linear deployment. |
| **F3** | **HIGH** | **`conftest.py` `sync_test_runtime_privileges()` hardcodes only `0008`/`0009` for privilege protection.** | Lines 61–70 of `backend/tests/conftest.py` re-grant `SELECT, INSERT, UPDATE, DELETE` to `scc_app` on every table except `contract_versions` (and only when `rev` is `0008` or `0009`). Once `alembic_version` advances past `0009`, `conftest.py` would silently **undo `0008` and `0013` least-privilege revocations** on `supplier_contract_control_test`. |
| **F4** | **MEDIUM** | **Generic trigger function name `prevent_append_only_mutation()` in `0013`.** | If `0010`/`0011`/`0012` reuse the same function name for their append-only tables, `0013.downgrade()`'s `DROP FUNCTION IF EXISTS public.prevent_append_only_mutation()` will fail with a PostgreSQL dependency error. |
| **F5** | **MEDIUM** | **`ContractKnowledgeBase` is decoupled from `app.core.database.Base.metadata`.** | Deliberately isolated while `0013` is unapplied, but once `0013` is approved and applied, `ContractClauseORM`–`ContractConflictORM` and the additive `Obligation` columns must be registered on `Base` to preserve metadata/database parity checks. |
| **F6** | **LOW** | **`0013.downgrade()` does not restore revoked `DELETE`/`UPDATE` grants on `contracts`/`audit_logs`.** | Acceptable from a security standpoint (least-privilege remains intact), though rollback tests expecting exact pre-0013 grants should document this behavior explicitly. |
| **F7** | **PASS** | **Zero table, column, index, or constraint collisions across `0010`, `0011`, `0012`, and `0013`.** | All four migrations own disjoint table namespaces and do not conflict with `0001`–`0009` or with each other. |

---

## 4. Recommended Final Migration Order

### Option A — Deploy Contract Knowledge First (Recommended if Task 13B durability is needed immediately)
1. **Renumber `0013_contract_knowledge_model.py` → `0010_contract_knowledge_model.py`** (`down_revision = "0009_document_extraction_history"`), after applying corrections C1–C3 below.
2. Author and sequence the remaining three migrations linearly after it:
   - `0011_cross_source_evidence_correlation` (`down_revision = "0010_contract_knowledge_model"`)
   - `0012_supplier_assurance_evaluations` (`down_revision = "0011_cross_source_evidence_correlation"`)
   - `0013_durable_ingestion_orchestration` (`down_revision = "0012_supplier_assurance_evaluations"`)

### Option B — Keep Original Numbering (`0010` → `0011` → `0012` → `0013`)
1. Author executable Alembic scripts + SQLAlchemy ORM models + PostgreSQL repositories for:
   - `0010_cross_source_evidence_correlation` (`down_revision = "0009_document_extraction_history"`)
   - `0011_supplier_assurance_evaluations` (`down_revision = "0010_cross_source_evidence_correlation"`)
   - `0012_durable_ingestion_orchestration` (`down_revision = "0011_supplier_assurance_evaluations"`)
2. Update `0013_contract_knowledge_model.py` to `down_revision = "0012_durable_ingestion_orchestration"`.
3. Verify the full `0001` → `0013` upgrade + `0013` → `0009` downgrade + re-upgrade cycle in a disposable PostgreSQL database before applying to development.

---

## 5. Required Corrections Before Applying

1. **C1 — Scope Trigger Function Name in `0013`:** Rename `public.prevent_append_only_mutation()` → `public.prevent_ck_append_only_mutation()` in `0013_contract_knowledge_model.py` (both `upgrade()` and `downgrade()`).
2. **C2 — Harden `conftest.py` Privilege Sync:** Update `sync_test_runtime_privileges()` in `backend/tests/conftest.py` so it respects `0008` (`contract_versions` `SELECT, INSERT` only) for **all revisions ≥ `0008`** (not just a hardcoded 2-element tuple), and respects append-only `SELECT, INSERT` grants and no-`DELETE` grants introduced by `0013`+.
3. **C3 — Unify SQLAlchemy Metadata on Approval:** Once the migration is moved into `backend/alembic/versions/`, move the 4 ORM classes in `backend/app/models/contract_knowledge.py` onto `app.core.database.Base` and add the additive columns to `Obligation` in `backend/app/models/entities.py`.
4. **C4 — Resolve Ordering (`Option A` vs. `Option B`):** Either renumber `0013` to `0010` for immediate standalone deployment, or author `0010`–`0012` first and update `0013`'s `down_revision` to `"0012_durable_ingestion_orchestration"`.

---

## 6. Explicit GO / NO-GO Recommendation

- **Full Consolidated Chain (`0010`–`0013`):** **NO-GO** — `0010`, `0011`, and `0012` do not yet exist as executable Alembic files, and `0013` currently points directly to `0009`.
- **Standalone Contract Knowledge Migration (`0013` renumbered to `0010`, Option A):** **CONDITIONAL GO** — safe to approve and apply to development once corrections **C1** (scoped trigger function name), **C2** (`conftest.py` privilege sync), and **C3** (`Base.metadata` parity) are applied and verified via a fresh `upgrade` → `downgrade` → `upgrade` cycle in a disposable PostgreSQL database.

### Audit Boundary Confirmation
- Strictly read-only inspection performed; zero migrations applied, zero code or database modifications, zero live ingestion, and zero Git commits/pushes.
