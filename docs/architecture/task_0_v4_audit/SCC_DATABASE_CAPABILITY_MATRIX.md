# SCC Database & Persistence Capability Matrix (Audit D)

**Audit Mode:** Strictly Read-Only (inspected via SQLAlchemy metadata, Alembic migrations, and read-only `SELECT` queries against PostgreSQL 18 on `localhost:5432`)

---

## 1. Live PostgreSQL Environment Snapshot

| Database | Purpose | Alembic Revision | DB Owner | App Tables | RLS `ENABLE`+`FORCE` | `scc_app` Owned | `scc_app` Granted |
|---|---|---|---|---:|---:|---:|---:|
| **`supplier_contract_control`** | Local Development DB (active backend) | `0011_scc_app_privilege_parity` | `postgres` | **59** | **57** *(excl. `organizations`, `login_attempts`)* | **0** | **59 / 59** |
| **`supplier_contract_control_test`** | Legacy Shared Test DB | `0009_document_extraction_history` | `scc_test_migrator` | **55** | **53** | **0** | **55 / 55** |
| **Codebase Head (`alembic heads`)** | Target Schema in `backend/alembic/versions/` | `0012_ingestion_orchestration` *(single head)* | `postgres` (enforced) | **64** | **62** | **0** | **64 / 64** |

### Environment Drift Findings
1. **Dev DB is 1 migration behind code head:** `supplier_contract_control` is at `0011`, while `backend/app/api/v1/ingestion_orchestration.py` now injects `PostgresOrchestrationStore(db)` expecting the 5 tables from Migration `0012`. Applying `0012` to dev (after backup & approval) is required before calling `/api/v1/integrations/ingestion/*` on the live dev server.
2. **Shared Test DB is 3 migrations behind code head (`0009`):** All Phase 1 Tasks 13B–15 PostgreSQL tests run against freshly created & dropped ephemeral disposable databases so `supplier_contract_control_test` remains untouched.

---

## 2. Migration Lineage (`0001` through `0012`)

| Rev | File | Scope & Key Security Controls |
|---|---|---|
| `0001` | `0001_milestone_1_foundation.py` | 22 core tables (`organizations`, `legal_entities`, `plants`, `users`, `suppliers`, `contracts`, `obligations`, `documents`, `evidence_items`, `assurance_runs/findings/cases`, `audit_logs`, `workflows`, etc.) |
| `0002` | `0002_canonical_enterprise_transactions.py` | 18 canonical transaction tables (`source_systems`, `external_master_mappings`, `ingestion_batches`, `source_sync_checkpoints`, `ingestion_events`, `quarantined_records`, `purchase_orders/lines`, `goods_receipts/lines`, `quality_inspections`, `non_conformance_reports`, `supplier_invoices/lines`, `payment_references`, `supplier_email_messages`, `email_attachments`, `correlation_links`) |
| `0003` | `0003_integration_runtime.py` | Integration runtime constraints, `trg_ingestion_events_immutable` append-only trigger |
| `0004` | `0004_financial_assurance.py` | Goods Financial Assurance runs, results, findings (`financial_assurance_*`) |
| `0005` | `0005_services_assurance_canonical.py` | 9 Services Assurance canonical tables (`service_rate_cards`, `service_sla_definitions`, `service_work_orders`, `service_entry_sheets/lines`, `service_milestones`, `service_timesheets`, `service_incidents`, `service_sla_measurements`) + Services Assurance evaluation persistence |
| `0006` | `0006_supplier_identity_provenance.py` | Supplier onboarding provenance, verification status, `supplier_identity_review_queue`, shared mapping lifecycle |
| `0007` | `0007_contract_versioning.py` | `contract_versions` (immutable snapshots), `contract_amendments`, `trg_contract_versions_immutable` |
| `0008` | `0008_contract_version_lifecycle_hardening.py` | `SECURITY DEFINER` PostgreSQL lifecycle procedures + `scc_lifecycle_owner` non-login role; revokes direct `UPDATE` on `contract_versions` from `scc_app` |
| `0009` | `0009_document_extraction_history.py` | 5 extraction persistence & HITL review tables (`document_extraction_runs`, `document_extracted_facts`, `document_obligation_candidates`, `document_fact_corrections`, `document_review_decisions`) + SoD constraint + append-only trigger |
| `0010` | `0010_contract_knowledge_model.py` | 4 Contract Knowledge tables (`contract_clauses`, `obligation_state_transitions`, `contract_authority_resolutions`, `contract_conflicts`) + additive `obligations` columns + `prevent_ck_append_only_mutation()` |
| `0011` | `0011_scc_app_least_privilege_parity.py` | Centralized 59-table privilege parity, transfers all legacy ownership away from `scc_app` to `postgres`, revokes `PUBLIC` grants, one-way fail-closed security hardening |
| `0012` | `0012_ingestion_orchestration.py` | 5 durable ingestion orchestration tables (`ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`) + `FOR UPDATE SKIP LOCKED` partial index + `prevent_ing_append_only_mutation()` *(validated on disposable PG; not yet applied to dev)* |

---

## 3. Centralized Least-Privilege Policy (`backend/app/core/db_privileges.py`)

All **64** SQLAlchemy tables in `Base.metadata` are explicitly classified (unclassified tables fail closed via `UnclassifiedTableError`):
- **6 `IMMUTABLE_APPEND_ONLY` tables (`SELECT, INSERT` only for `scc_app`):** `audit_logs`, `contract_versions`, `obligation_state_transitions`, `contract_authority_resolutions`, `document_review_decisions`, `source_retrieval_audit` *(plus `revoked_tokens` / `ingestion_events` protected by triggers/revocations)*.
- **55 `GOVERNED_BUSINESS_ENTITY` tables (`SELECT, INSERT, UPDATE` — zero `DELETE` for `scc_app`).**
- **3 `EPHEMERAL_OPERATIONAL` tables (`SELECT, INSERT, UPDATE, DELETE` where justified by session/rate-limit lifecycle).**
- **Tenant Isolation:** Composite `(organization_id, id)` FKs + PostgreSQL RLS `ENABLE` and `FORCE` + transaction-local `set_config('app.current_org_id', ..., true)` enforced on every request via `get_db()` and `set_rls_org_context()`.

---

## 4. Persisted vs. In-Memory Module Matrix

| SCC Module | Persisted in PostgreSQL? | Backing Tables / Store | Can Support Release 1 Without Migration? |
|---|:---:|---|:---:|
| Auth, Users, Orgs, RBAC, Audit | **Yes** | `organizations`, `users`, `audit_logs`, `revoked_tokens` | Yes |
| Suppliers & Identity Review | **Yes** | `suppliers`, `external_entity_mappings`, `supplier_identity_review_queue` | Yes |
| Contracts, Versioning & Knowledge | **Yes** | `contracts`, `contract_versions`, `contract_amendments`, `contract_clauses`, `obligations`, `obligation_state_transitions`, `contract_authority_resolutions`, `contract_conflicts` | Yes |
| Document Intel & Extraction Review | **Yes** | `documents`, `document_extraction_runs`, `document_extracted_facts`, `document_obligation_candidates`, `document_fact_corrections`, `document_review_decisions` | Yes |
| Goods & Services Assurance Engines | **Yes** | `financial_assurance_*`, `service_*` | Yes |
| Assurance Cases & Approvals | **Yes** | `assurance_cases`, `case_comments`, `approval_decisions` | Yes |
| Durable Ingestion Orchestration | **Code Yes / Dev DB Pending** | `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`, `source_sync_checkpoints` | **No — must apply `0012` to dev DB** |
| **Cross-Source Correlation (Task 10)** | **NO (In-Memory)** | `InMemoryCorrelationRepository` (`api/v1/correlation.py`) | **No — requires Migration `0013`** |
| **Unified Assurance Eval (Task 11)** | **NO (In-Memory)** | `InMemoryAssuranceEvaluationRepository` (`api/v1/supplier_assurance_eval.py`) | **No — requires Migration `0014`** |
| **Continuous Monitoring** | **NO (Missing)** | None | **No — requires new monitoring tables** |
| **Outbound Supplier Comms** | **NO (Missing)** | Inbound `supplier_email_messages` only | **No — requires threads/outbound tables** |
| **Governed Analytics / Scorecards** | **NO (Missing)** | Live operational queries only | **No — requires snapshot/lineage tables** |

### Release-1 Verdict Without Migrations
**NO.** Existing dev DB (`0011`) supports standalone Goods/Services Assurance, Supplier Intelligence, Contract Knowledge, and Extraction Review, **but cannot support an end-to-end automated Release 1** without:
1. Applying already-built Migration `0012` (Durable Ingestion),
2. Implementing Migration `0013` (Correlation Persistence), and
3. Implementing Migration `0014` (Unified Assurance Evaluation Persistence).
