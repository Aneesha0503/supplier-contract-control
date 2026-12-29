# Phase 1 — Task 13G: Centralized Database Privilege Policy & Least-Privilege Migration (`0011`) — Completion Report

**Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)  
**Date:** 2026-12-24  
**Overall Verdict:** **PASS** (Ready for Migration `0011` approval; validated exclusively against disposable PostgreSQL databases; both existing databases untouched).

---

## 1. Executive Summary

Task 13G establishes a single, machine-validated PostgreSQL least-privilege architecture for SCC (`backend/app/core/db_privileges.py` + Migration `0011_scc_app_least_privilege_parity.py`) and validates both fresh-environment reproducibility and legacy-ownership remediation in isolated disposable PostgreSQL databases:

- **All 59 application tables** across Migrations `0001`–`0010` are explicitly classified in `TABLE_PRIVILEGE_POLICY` with fail-closed validation (`UnclassifiedTableError`).
- **Fresh empty database (`0001` → `0011`)** works end-to-end under `scc_app` with **zero manual SQL grants** and **zero calls to `sync_test_runtime_privileges()`**.
- **Historical ownership database (`0001`–`0006` owned by `scc_app` → `0010` → `0011`)** transfers all 48 legacy `scc_app`-owned tables to the migration administrator role and converges to the **exact identical 59-table effective privilege map** as the fresh database (`grants_historical == grants_fresh`).

---

## 2. Existing Role & Ownership Findings

Verified via `pg_roles` and `alembic/env.py`:

| Role | `rolsuper` | `rolcreaterole` | `rolcreatedb` | `rolcanlogin` | Responsibility |
|---|:---:|:---:|:---:|:---:|---|
| `postgres` | `t` | `t` | `t` | `t` | Local superuser / migration administrator when configured in `DATABASE_URL` |
| `scc_test_migrator` | `f` | `t` | `f` | `t` | Dedicated non-superuser migration administrator role for test environments |
| `scc_lifecycle_owner` | `f` | `f` | `f` | `f` | `NOLOGIN` owner of `0008` `SECURITY DEFINER` contract-version procedures |
| `scc_app` | `f` | `f` | `f` | `t` | Unprivileged application runtime role (must never own tables or sequences) |

- Migration `0011` dynamically resolves the migration administrator role via `SELECT current_user` (never hardcoded to `postgres`) and fails closed if `current_user == 'scc_app'`.
- Repository scan (`db.delete(` / `delete(` across `backend/app/`) confirmed **zero application `DELETE` operations** across all 59 tables.

---

## 3. Centralized Privilege Policy (`backend/app/core/db_privileges.py`)

- Single source of truth consumed by both `0011_scc_app_least_privilege_parity.py` and `backend/tests/conftest.py`.
- Enforces:
  - Explicit 59-table allowlist (`TABLE_PRIVILEGE_POLICY`).
  - Explicit sequence allowlist (`SEQUENCE_PRIVILEGE_POLICY`).
  - Fail-closed `validate_all_tables_classified(db_tables)` rejecting any unclassified table.
  - Zero wildcard grants; zero `DELETE`, `TRUNCATE`, `REFERENCES`, or `TRIGGER` grants to `scc_app`.

---

## 4. Complete 59-Table Privilege Classification Matrix (`public` Schema)

| Classification | `SELECT` | `INSERT` | `UPDATE` | `DELETE` | Count | Tables |
|---|:---:|:---:|:---:|:---:|---:|---|
| **`IMMUTABLE_APPEND_ONLY`** | Yes | Yes | **No** | **No** | **5** | `audit_logs`, `contract_authority_resolutions`, `contract_versions`, `document_review_decisions`, `obligation_state_transitions` |
| **`GOVERNED_BUSINESS_ENTITY`** | Yes | Yes | Yes | **No** | **51** | `approval_workflows`, `assurance_cases`, `assurance_checks`, `assurance_runs`, `contract_amendments`, `contract_clauses`, `contract_conflicts`, `contracts`, `correlation_links`, `document_extracted_facts`, `document_extraction_runs`, `document_fact_corrections`, `document_obligation_candidates`, `documents`, `email_attachments`, `evidence_items`, `external_entity_mappings`, `external_master_mappings`, `goods_receipt_lines`, `goods_receipts`, `ingestion_batches`, `ingestion_events`, `legal_entities`, `non_conformance_reports`, `obligations`, `organization_settings`, `organizations`, `payment_references`, `plants`, `purchase_order_lines`, `purchase_orders`, `quality_inspections`, `quarantined_records`, `recovery_claims`, `service_entry_lines`, `service_entry_sheets`, `service_incidents`, `service_milestones`, `service_rate_cards`, `service_sla_definitions`, `service_sla_measurements`, `service_timesheets`, `service_work_orders`, `source_sync_checkpoints`, `source_systems`, `supplier_email_messages`, `supplier_invoice_lines`, `supplier_invoices`, `suppliers`, `transactions`, `users` |
| **`EPHEMERAL_OPERATIONAL`** | Yes | Yes | **No** | **No** | **3** | `idempotency_keys`, `login_attempts`, `revoked_tokens` |
| **Total** | | | | | **59** | *(100% of application tables in `public`; `alembic_version` receives `SELECT` only)* |

---

## 5. Sequence Privilege Matrix

- Inspected `pg_sequences` in `public`: **0 sequences exist** (all 59 tables use UUID primary keys).
- `SEQUENCE_PRIVILEGE_POLICY` is explicitly defined as an empty allowlist `()`; Migration `0011` revokes `ALL` on any sequence from `PUBLIC, scc_app` and transfers any `scc_app`-owned sequence to the migration administrator, granting `USAGE, SELECT` only to explicitly allowlisted future sequences.

---

## 6. Migration `0011` Implementation Details

- **File:** `backend/alembic/versions/0011_scc_app_least_privilege_parity.py`
- **Revision:** `revision = "0011_scc_app_privilege_parity"` *(29 chars — fits PostgreSQL `alembic_version.version_num VARCHAR(32)`)*
- **Down Revision:** `down_revision = "0010_contract_knowledge_model"`
- **Migrations `0001`–`0010`:** Untouched.

---

## 7. Ownership Transfer Verification

- In Scenario 2 (48 legacy `0001`–`0006` tables explicitly assigned `OWNER TO scc_app`), running `alembic upgrade 0011_scc_app_privilege_parity` transferred ownership of every single table to the migration administrator (`remaining_scc_owned == []`).

---

## 8. `PUBLIC` Privilege Remediation

- Revoked `CREATE ON SCHEMA public` from `PUBLIC, scc_app` and revoked `ALL` on all 59 tables + `alembic_version` from `PUBLIC, scc_app` before applying exact allowlisted grants.
- Verified `information_schema.role_table_grants WHERE grantee = 'PUBLIC'` returns **0 rows** across all 59 application tables.

---

## 9. Default Privilege Configuration

- Configured role- and schema-scoped default privileges for future objects created by the active migration administrator:
  - `ALTER DEFAULT PRIVILEGES FOR ROLE "<migrator>" IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC, "scc_app";`
  - `ALTER DEFAULT PRIVILEGES FOR ROLE "<migrator>" IN SCHEMA public REVOKE ALL ON SEQUENCES FROM PUBLIC, "scc_app";`
- **Note:** PostgreSQL `ALTER DEFAULT PRIVILEGES` applies specifically to objects subsequently created by that exact role in schema `public`; any future migration introducing new tables must explicitly classify them in `db_privileges.py` and grant permissions explicitly.

---

## 10. RLS & Tenant Isolation Verification

- Verified `relrowsecurity = true` and `relforcerowsecurity = true` (`ENABLE` + `FORCE`) on **all 57 tenant-scoped tables** (only global `organizations` and pre-auth `login_attempts` are non-RLS by design).
- Verified cross-tenant `SELECT` returns `0` rows under `scc_app` and cross-tenant composite FK insert raises PostgreSQL `IntegrityError`.

---

## 11. Fresh Database Scenario Results (`scc_t13g_fresh_*`)

- Started from empty PostgreSQL database, executed `alembic upgrade head` (`0001` → `0011`) with **zero manual SQL grants** and **zero calls to `sync_test_runtime_privileges()`**:
  - Single head confirmed: `0011_scc_app_privilege_parity (head)`.
  - `0` tables owned by `scc_app`; `0` `PUBLIC` grants.
  - All `59 / 59` tables match `POLICY_BY_TABLE` privilege-for-privilege.
  - `ContractKnowledgeService(PostgresContractKnowledgeRepository(db))` registered and queried contracts & obligations cleanly as `scc_app`.

---

## 12. Historical Ownership Scenario Results (`scc_t13g_hist_*`)

- Upgraded to `0006`, reassigned all 48 legacy tables to `OWNER TO scc_app`, upgraded `0007` → `0010` as `postgres`, then applied `0011`:
  - All 48 `scc_app`-owned tables transferred cleanly to `postgres`.
  - Effective 59-table `scc_app` privilege snapshot is **100% identical** to Scenario 1 (`grants_historical == grants_fresh`).

---

## 13. Effective PostgreSQL Permission Probes (`scc_app`)

Executed **17 actual unauthorized SQL probes** (`DELETE` on governed/ephemeral tables, `UPDATE` & `DELETE` on immutable/append-only tables: `contracts`, `contract_amendments`, `obligations`, `suppliers`, `contract_clauses`, `contract_versions`, `audit_logs`, `obligation_state_transitions`, `contract_authority_resolutions`, `document_review_decisions`, `revoked_tokens`) plus **2 tenant-isolation / cross-tenant FK probes**:
- **19 / 19 security probes passed** (17 rejected with PostgreSQL `ProgrammingError: permission denied`, 1 cross-tenant FK rejected with `IntegrityError`, 1 cross-tenant `SELECT` returned `0` rows).

---

## 14. Regression Test Results

- **Backend Pytest (Complete 58-test Phase 1 Suite run exclusively against ephemeral disposable PostgreSQL DBs):**
  - `test_privilege_parity_p1t13g.py` (2/2 passed)
  - `test_contract_knowledge_pg_p1t13b.py` (5/5 passed)
  - `test_contract_knowledge_p1t13.py` (6/6 passed)
  - `test_ingestion_orchestration_p1t12.py` (6/6 passed)
  - `test_supplier_assurance_eval_p1t11.py` (4/4 passed)
  - `test_evidence_correlation_p1t10.py` (5/5 passed)
  - `test_structured_normalization_p1t9.py` (5/5 passed)
  - `test_extraction_review_pg_p1t8b.py` (6/6 passed)
  - `test_extraction_review_p1t8.py` (5/5 passed)
  - `test_semantic_extraction_p1t7.py` (5/5 passed)
  - `test_doc_intel_foundation_p1t6.py` (5/5 passed)
  - `test_connection_management_p1t3.py` (4/4 passed)
  - **Total:** **58 passed, 0 failed** (`71.09s`).
- **Frontend Vitest + Production Build (`tsc -b && vite build`):**
  - **Vitest:** **12 test files passed (12), 59 tests passed (59), 0 failed** (`2.59s`).
  - **Build:** **0 errors**, built cleanly in `9.74s`.

---

## 15. Downgrade Behavior & Limitations

- `0011_scc_app_least_privilege_parity.py` implements an intentional **fail-closed `downgrade()`** that raises `RuntimeError` rather than restoring unsafe `scc_app` table ownership or excessive `DELETE`/`UPDATE`/`TRUNCATE` privileges. Verified in `test_02` (`alembic downgrade 0010_contract_knowledge_model` exited non-zero with `"one-way security hardening"`). Rollback of a hardened environment should be performed via a verified pre-migration `pg_dump` backup.

---

## 16. Unresolved Issues

- None blocking Migration `0011` approval. (Separating `POSTGRES_USER` from `scc_app` in `docker-compose.yml` remains an optional future infrastructure hardening pass.)

---

## 17. Exact Files Created or Modified & Existing DB Confirmation

- **Created:**
  - `backend/app/core/db_privileges.py`
  - `backend/alembic/versions/0011_scc_app_least_privilege_parity.py`
  - `backend/tests/test_privilege_parity_p1t13g.py`
  - `docs/architecture/phase_1_task_13g_centralized_privilege_policy_report.md`
- **Modified:**
  - `backend/tests/conftest.py` (aligned `sync_test_runtime_privileges()` with `db_privileges.py`)
  - `backend/tests/test_contract_knowledge_pg_p1t13b.py` (updated single-head assertion to `0011_scc_app_privilege_parity`)
- **Existing Databases Verified Untouched:**
  - `supplier_contract_control` (Dev): `0010_contract_knowledge_model` (`60` tables, `368` `scc_app` grant rows — unchanged).
  - `supplier_contract_control_test` (Shared Test): `0009_document_extraction_history` (`56` tables, `219` `scc_app` grant rows — unchanged).
- Zero live ingestion, zero Apex calls, zero external LLM calls, and zero Git commits/pushes.
