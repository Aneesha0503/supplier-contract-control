# Phase 1 — Task 13F: Database Privilege Parity & Migration Reproducibility Audit

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-24  
**Audit Type:** Strictly Read-Only Audit on Existing Databases + Fresh Disposable PostgreSQL Reproducibility Test (`0001`–`0010`)  
**Overall Audit Verdict:** **FAIL** (Fresh empty database upgraded `0001` → `0010` as admin role `postgres` fails runtime privilege reproducibility: **49 of 59** application tables have **zero** `scc_app` grants without manual SQL or `conftest.py` intervention.)

---

## 1. Executive Summary

While the Alembic schema graph (`0001` → `0010`) executes cleanly to a single head (`0010_contract_knowledge_model`) with intact RLS `ENABLE`+`FORCE` policies and immutability triggers, **runtime privilege reproducibility for `scc_app` fails on a fresh database**:

- Migrations `0001` through `0007` contain **zero `GRANT ... TO scc_app` statements**.
- Only Migrations `0008` (`contract_versions`), `0009` (5 extraction review tables), and `0010` (4 contract knowledge tables) explicitly grant least-privilege access to `scc_app`.
- Consequently, on a clean PostgreSQL database migrated `0001` → `0010` as an admin/migrator role (`postgres` or `scc_test_migrator`), **only 10 of 59 application tables** are accessible to `scc_app`, while **49 tables** (including `contracts`, `contract_amendments`, `obligations`, `audit_logs`, `organizations`, `suppliers`, `users`) return `ERROR: permission denied`.
- Additionally, on `supplier_contract_control` (dev), 48 legacy tables from `0001`–`0006` are still **owned by `scc_app`** (because `0001`–`0006` were originally run as `scc_app`), giving `scc_app` excessive owner-level `DELETE`/`TRUNCATE`/`TRIGGER`/`REFERENCES` privileges on non-`0010`-revoked tables.

---

## 2. Database Environment & Migration Revision Comparison

| Database | Pre-Audit Revision | Post-Audit Revision | Table Count | `scc_app` Grant Rows | Modified During Audit? |
|---|---|---|---:|---:|:---:|
| `supplier_contract_control` (Dev) | `0010_contract_knowledge_model` | `0010_contract_knowledge_model` | 60 (59 app + `alembic_version`) | 368 | **NO** |
| `supplier_contract_control_test` (Shared Test) | `0009_document_extraction_history` | `0009_document_extraction_history` | 56 (55 app + `alembic_version`) | 219 | **NO** |
| `scc_t13f_fresh_repro_*` (Disposable) | *(empty)* | `0010_contract_knowledge_model` *(dropped on exit)* | 60 (59 app + `alembic_version`) | 24 (10 tables only) | Ephemeral (cleaned up) |

---

## 3. Table-by-Table Privilege Matrix (Key Governed Tables Across All 3 Environments)

| Table | Category | Expected `scc_app` Grants | Dev (`supplier_contract_control`, `0010`) | Shared Test (`supplier_contract_control_test`, `0009`) | Fresh Disposable (`0001`→`0010`, Zero Manual SQL) | RLS `ENABLE`+`FORCE` | Trigger / Enforcement | Privilege Source |
|---|---|---|---|---|---|:-:|:---:|---|
| `contract_versions` | Immutable Versions | `SELECT, INSERT` | `INSERT, SELECT` (owner: `postgres`) | `INSERT, SELECT` (owner: `scc_test_migrator`) | `INSERT, SELECT` | `t` / `t` | `trg_contract_versions_immutable` + `0008` `SECURITY DEFINER` | Migration `0008` |
| `audit_logs` | Append-Only | `SELECT, INSERT` | `INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE` (owner: `scc_app`) | `DELETE, INSERT, SELECT, UPDATE` (legacy `conftest` pre-13D) | **`NONE`** (FAIL) | `t` / `t` | `trg_audit_logs_immutable` | Legacy `scc_app` owner + `0010` revoke |
| `document_review_decisions` | Append-Only | `SELECT, INSERT` | `INSERT, SELECT` (owner: `postgres`) | `DELETE, INSERT, SELECT, UPDATE` (legacy `conftest` pre-13D) | `INSERT, SELECT` | `t` / `t` | `trg_doc_review_decisions_append_only` | Migration `0009` |
| `obligation_state_transitions` | Append-Only | `SELECT, INSERT` | `INSERT, SELECT` (owner: `postgres`) | *(N/A at `0009`)* | `INSERT, SELECT` | `t` / `t` | `trg_obligation_transitions_immutable` (`prevent_ck_append_only_mutation`) | Migration `0010` |
| `contract_authority_resolutions` | Append-Only | `SELECT, INSERT` | `INSERT, SELECT` (owner: `postgres`) | *(N/A at `0009`)* | `INSERT, SELECT` | `t` / `t` | `trg_authority_resolutions_immutable` (`prevent_ck_append_only_mutation`) | Migration `0010` |
| `contracts` | Governed Entity | `SELECT, INSERT, UPDATE` | `INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE` (owner: `scc_app`) | `DELETE, INSERT, SELECT, UPDATE` | **`NONE`** (FAIL) | `t` / `t` | Composite tenant FKs | Legacy `scc_app` owner + `0010` revoke |
| `contract_amendments` | Governed Entity | `SELECT, INSERT, UPDATE` | `INSERT, SELECT, UPDATE` (owner: `postgres`, manual fix in 13E) | `DELETE, INSERT, SELECT, UPDATE` | **`NONE`** (FAIL) | `t` / `t` | Composite tenant FKs + SoD CHECK | Manual SQL (Task 13E) |
| `obligations` | Governed Entity | `SELECT, INSERT, UPDATE` | `INSERT, REFERENCES, SELECT, TRIGGER, TRUNCATE, UPDATE` (owner: `scc_app`) | `DELETE, INSERT, SELECT, UPDATE` | **`NONE`** (FAIL) | `t` / `t` | Composite tenant FKs + SoD CHECK | Legacy `scc_app` owner + `0010` revoke |
| `document_obligation_candidates` | Governed Entity | `SELECT, INSERT, UPDATE` | `INSERT, SELECT, UPDATE` (owner: `postgres`) | `DELETE, INSERT, SELECT, UPDATE` | `INSERT, SELECT, UPDATE` | `t` / `t` | Composite tenant FKs | Migration `0009` |
| `contract_clauses` | Governed Entity | `SELECT, INSERT, UPDATE` | `INSERT, SELECT, UPDATE` (owner: `postgres`) | *(N/A at `0009`)* | `INSERT, SELECT, UPDATE` | `t` / `t` | Composite tenant FKs | Migration `0010` |
| `contract_conflicts` | Governed Entity | `SELECT, INSERT, UPDATE` | `INSERT, SELECT, UPDATE` (owner: `postgres`) | *(N/A at `0009`)* | `INSERT, SELECT, UPDATE` | `t` / `t` | Composite tenant FKs | Migration `0010` |
| Remaining 45 app tables (`0001`–`0006`) | Mixed Governed / System | Least-privilege per category | `ALL` (owner: `scc_app`) | `DELETE, INSERT, SELECT, UPDATE` | **`NONE`** (FAIL) | `t`/`t` (except global `organizations`, `login_attempts`) | Composite tenant FKs | Legacy `scc_app` owner (dev) / `conftest.py` (test) |

---

## 4. RLS & Tenant-Isolation Findings

- **PASS:** Every tenant-scoped table across `0001`–`0010` (57 of 59 tables; only global `organizations` and pre-auth `login_attempts` are non-RLS by design) has `relrowsecurity = true` AND `relforcerowsecurity = true` (`ENABLE` + `FORCE`) in dev, shared test, and fresh disposable DBs.
- **Important Security Risk on Dev (`tableowner = scc_app`):** Even though `FORCE ROW LEVEL SECURITY` applies RLS to table owners, owning 48 tables as `scc_app` allows `scc_app` to `ALTER TABLE ... DISABLE ROW LEVEL SECURITY`, `DROP TRIGGER`, or `REVOKE/GRANT` on its own tables! Ownership of all tables MUST belong to the migration admin role (`postgres` / `scc_migrator`), never `scc_app`.

---

## 5. `contract_amendments` Missing-Grant Root Cause

1. **Why it happened:** Migrations `0001`–`0006` were originally executed as `scc_app` on `supplier_contract_control`, making `scc_app` the table owner (masking the absence of `GRANT` statements in `0001`–`0007`). Migration `0007` (`contract_amendments`) was executed as `postgres` without any `GRANT ... TO scc_app` block.
2. **Does it affect other environments?** **YES — worse than just `contract_amendments`.** On any fresh environment migrated `0001` → `0010` as `postgres`/`scc_migrator`, **49 tables** (all `0001`–`0007` tables except `contract_versions`) have **zero** `scc_app` grants.
3. **Does later privilege sync remove it?** No — `0010` ran `REVOKE DELETE ON public.contract_amendments FROM PUBLIC, scc_app` (which did not grant `SELECT, INSERT, UPDATE`), and `conftest.py` (post-Task 13D) explicitly grants `SELECT, INSERT, UPDATE` (no `DELETE`) on `contract_amendments`.
4. **Permanent fix:** Establish all `scc_app` table ownership transfers and least-privilege grants inside a dedicated additive Alembic migration (`0011_scc_app_least_privilege_parity.py`) backed by a centralized table-classification policy shared with `conftest.py`.
5. **Safe without `DELETE`?** **YES** — `GRANT SELECT, INSERT, UPDATE` (with `REVOKE ALL` first) provides full operational access with zero `DELETE`/`TRUNCATE`/`TRIGGER`/`REFERENCES` exposure.

---

## 6. Privilege Synchronization Findings (`backend/tests/conftest.py`)

- **Post-Task 13D `sync_test_runtime_privileges()`:** Verified clean for the 11 core Contract Knowledge & Extraction Review tables (`contract_versions`, 4 append-only tables, 6 no-`DELETE` governed tables).
- **Remaining Gap in `conftest.py`:**
  1. Other governed business tables from `0001`–`0006` (e.g., `suppliers`, `purchase_orders`, `goods_receipts`, `supplier_invoices`, `assurance_cases`, `ingestion_events`, `service_*`) currently fall into the `else:` branch granting `DELETE` in `conftest.py`.
  2. `conftest.py` should not be the only place granting base `0001`–`0007` permissions — the Alembic migration chain itself must be self-sufficient so a fresh database works without `conftest.py`.

---

## 7. Fresh Database Migration Reproducibility Results

Executed on ephemeral database `scc_t13f_fresh_repro_*` (created empty, upgraded `0001` → `0010` as `postgres`, zero manual SQL grants, dropped cleanly on exit):

- `alembic upgrade head`: **PASS** (`exit 0`)
- `alembic heads`: **PASS** (`0010_contract_knowledge_model (head)`, single head)
- RLS `ENABLE` + `FORCE`: **PASS** (all 11 key governed tables = `t` / `t`)
- `scc_app` runtime `SELECT` probes (10 key tables):
  - **6 PASSED:** `contract_versions`, `contract_clauses`, `obligation_state_transitions`, `contract_authority_resolutions`, `document_obligation_candidates`, `document_review_decisions`
  - **4 FAILED (`permission denied`):** `contracts`, `contract_amendments`, `obligations`, `audit_logs`
- Total fresh DB tables with `scc_app` grants: **10 / 59** (**49 tables missing grants**).

---

## 8. Security Regression Results

- **Disposable PostgreSQL Security Suite (Task 13D / Task 13E baseline, verified on ephemeral DBs):** **56 / 56 backend tests passed** (RLS tenant isolation, cross-tenant FK rejection, append-only triggers, `0008` `contract_versions` immutability, multi-session `SELECT ... FOR UPDATE` concurrency, unified Task 8B ↔ Task 13 promotion & duplicate prevention, restart recovery, downgrade/re-upgrade).
- **Fresh Zero-Manual-Grant Reproducibility Probes (Task 13F):** **6 / 10 passed, 4 / 10 failed** due to missing `0001`–`0007` grants in migrations.
- **Dev & Shared Test DBs:** Strictly read-only inspection only (zero writes/mutations).

---

## 9. Identified Defects & Severity

| ID | Severity | Defect |
|---|---|---|
| **D1** | **CRITICAL** | **Fresh DB migration reproducibility failure:** 49 of 59 tables (`0001`–`0007`, including `contracts`, `contract_amendments`, `obligations`, `audit_logs`) have **zero `scc_app` grants** when migrated from scratch as an admin/migrator role. |
| **D2** | **HIGH** | **Excessive table ownership on `supplier_contract_control` (dev):** 48 legacy tables (`0001`–`0006`) are owned by `scc_app`, giving the runtime role owner-level DDL/trigger/RLS-disable capability and legacy `TRUNCATE`/`TRIGGER`/`REFERENCES` grants. |
| **D3** | **MEDIUM** | **Broad `else:` `DELETE` grant in `conftest.py`:** `sync_test_runtime_privileges()` still grants `DELETE` to `scc_app` on non-contract governed tables (`suppliers`, `purchase_orders`, `assurance_cases`, `ingestion_events`, etc.). |
| **D4** | **LOW** | **`docker-compose.yml` defaults `POSTGRES_USER` to `scc_app`:** Running Alembic with `POSTGRES_USER=scc_app` causes migrations to run as the runtime role instead of a dedicated `scc_migrator` / `postgres` admin role, perpetuating D2. |

---

## 10. Recommended Permanent Remediation (For Next Approved Task)

1. **Create a centralized privilege policy module** (`backend/app/core/db_privileges.py`) classifying all 59 tables into explicit least-privilege tiers:
   - **Immutable / Append-Only (`SELECT, INSERT`):** `contract_versions`, `audit_logs`, `ingestion_events`, `document_review_decisions`, `obligation_state_transitions`, `contract_authority_resolutions`.
   - **Governed Business Entities (`SELECT, INSERT, UPDATE` — no `DELETE`):** `contracts`, `contract_amendments`, `obligations`, `contract_clauses`, `contract_conflicts`, `document_obligation_candidates`, `document_extraction_runs`, `document_extracted_facts`, `document_fact_corrections`, `suppliers`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `quality_inspections`, `non_conformance_reports`, `supplier_invoices`, `supplier_invoice_lines`, `payment_references`, `assurance_runs`, `assurance_checks`, `assurance_cases`, `recovery_claims`, `approval_workflows`, `documents`, `evidence_items`, `correlation_links`, `external_entity_mappings`, `external_master_mappings`, `service_*`, `organizations`, `legal_entities`, `plants`, `users`, `organization_settings`, `source_systems`, `source_sync_checkpoints`, `ingestion_batches`, `quarantined_records`, `supplier_email_messages`, `email_attachments`, `transactions`.
   - **Ephemeral Auth/Idempotency Tables (`SELECT, INSERT, UPDATE, DELETE` if cleanup needed, or `SELECT, INSERT, UPDATE`):** `revoked_tokens`, `idempotency_keys`, `login_attempts`.
2. **Author Migration `0011_scc_app_least_privilege_parity.py`** (`down_revision = "0010_contract_knowledge_model"`):
   - Reassign ownership of any `scc_app`-owned tables in `public` to `current_user` (when `current_user <> 'scc_app'`).
   - Grant `USAGE` on schema `public` and `USAGE, SELECT` on all sequences in `public` to `scc_app`.
   - `REVOKE ALL` from `PUBLIC, scc_app` on all 59 tables, then apply the exact least-privilege `GRANT` per tier above (preserving `0008` `contract_versions` + `scc_lifecycle_owner` grants intact).
3. **Update `conftest.py` (`sync_test_runtime_privileges`)** to import the exact same classification from `db_privileges.py` (and add a fresh-DB reproducibility test asserting `alembic upgrade head` passes with **zero** calls to `sync_test_runtime_privileges()`!).
4. **Update `docker-compose.yml`** to separate `POSTGRES_USER` (migrator/admin) from runtime `DATABASE_URL` (`scc_app`) in a future infra pass.

---

## 11. Exact Files Requiring Changes in a Future Implementation Task

- `backend/app/core/db_privileges.py` *(new — centralized table privilege classification)*
- `backend/alembic/versions/0011_scc_app_least_privilege_parity.py` *(new — additive ownership + least-privilege parity migration)*
- `backend/tests/conftest.py` *(align `sync_test_runtime_privileges()` with `db_privileges.py`)*
- `backend/tests/test_privilege_parity_p1t13f.py` *(new — fresh disposable DB zero-manual-grant reproducibility test)*
- `docker-compose.yml` *(optional infra separation of migrator vs. `scc_app` role)*

---

## 12. Confirmation of Database & Boundary Safety

- **`supplier_contract_control` (Dev):** **NOT modified** — confirmed `0010_contract_knowledge_model`, `60` tables, `368` `scc_app` grant rows before and after audit.
- **`supplier_contract_control_test` (Shared Test):** **NOT modified** — confirmed `0009_document_extraction_history`, `56` tables, `219` `scc_app` grant rows before and after audit.
- **`scc_t13f_fresh_repro_*` (Disposable):** Created solely for read-only migration reproducibility testing and dropped cleanly upon completion.
- Zero migrations applied to existing DBs, zero live ingestion or Apex source calls, zero external LLM calls, and zero Git commits or pushes.
