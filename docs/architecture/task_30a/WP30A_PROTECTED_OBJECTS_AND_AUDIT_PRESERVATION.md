# WP-30A — Protected Objects & Audit Preservation Assessment

**Document ID:** `WP30A-PROTECTED`
**Scope:** Non-negotiable preservation of `public.correlation_links`, `public.audit_logs` (vs `platform.audit_events`), and core SCC invariants

---

## 1. Protected Invariant A — `public.correlation_links`

**Hard Rule:** `public.correlation_links` MUST NEVER be dropped, renamed, truncated, or structurally altered.

### Verified Codebase Dependencies (`22` files / `156` total occurrences)
Top verified references from `analyze_wp30a.py`:
- `backend/app/modules/integrations/correlation.py` (`42` refs) — 6-point cross-source correlation validator
- `backend/app/modules/assurance/evidence_loader.py` (`16` refs) & `services/evidence_loader.py` (`16` refs) — Goods/Services assurance evidence loading
- `backend/app/modules/cases/escalation.py` (`12` refs) — Atomic savepoint case escalation (`assurance_cases` + `evidence_items` + `correlation_links` + `audit_logs`)
- `backend/app/modules/integrations/c01_canonical_upsert.py` (`12` refs) — C01 end-to-end ApexERP/ApexDMS canonical upsert
- `backend/app/api/v1/integrations.py` (`11` refs) — Integration API endpoints
- `backend/app/models/canonical.py` (`4` refs) — `CorrelationLink` ORM model
- Test suites: `test_services_schema_and_ingestion_2d2a.py` (`10`), `test_canonical_schema_2b.py` (`7`), `test_c01_canonical_upsert_e2e_16c.py` (`5`), `test_integration_runtime_2c2.py` (`4`), `test_single_v4_baseline_parity.py`.

### Preservation Plan in the Unified V4 Physical Schema
1. Keep `public.correlation_links` in `public` with its exact columns, PK, indexes, RLS policy, and existing data untouched.
2. Keep `public.organizations(id)` synchronized 1:1 with `platform.tenants(id)` (same UUID) so `public.correlation_links.organization_id` remains referentially valid without altering a single column of `correlation_links`.
3. All new V4 evidence/correlation tables (`evidence.*` / `mapping.*`) reference `public.correlation_links(id)` read-only/additively.

---

## 2. Protected Invariant B — `public.audit_logs` vs. MockEnv `platform.audit_events`

**Critical Finding: They are NOT interchangeable.**

| Dimension | SCC `public.audit_logs` (`35` files / `176` refs) | MockEnv `platform.audit_events` (`001_platform_org_commercial.sql`) |
|---|---|---|
| **Column Count** | **`16` columns** | **`9` columns** |
| **Columns** | `id`, `organization_id`, `actor_id`, `actor_name`, `actor_role`, `module`, `action`, `entity_type`, `entity_ref`, `plant`, `outcome`, `details`, `before_state`, `after_state`, `request_id`, `created_at` | `id`, `tenant_id`, `actor`, `action`, `resource_type`, `resource_id`, `correlation_id`, `details`, `occurred_at` |
| **Compliance Features** | Structured `before_state`/`after_state` JSON diffs, `actor_id` + `actor_role` (used by WP-27B SoD checks!), `module`, `plant`, `outcome`, `request_id`, `prevent_audit_log_mutation` trigger, `IMMUTABLE_APPEND_ONLY` grants | Lightweight source-system event feed (`actor` text, `occurred_at`, `correlation_id`) |
| **Interchangeable?** | **NO.** Replacing `public.audit_logs` with `platform.audit_events` would destroy structured before/after state diffs, break `WP-27B` sanctions SoD verification (`AuditLog.actor_id`), and break `35` SCC backend files. | Keep `platform.audit_events` for source-side platform events AND **preserve `public.audit_logs` as SCC's immutable compliance audit ledger** (see Open Decision `ODD-04`). |

---

## 3. Preservation of Core SCC Invariants (C–F)

- **C. Obligation Extraction (`0009` + `0010`):** Preserve all `5` extraction history tables (`document_extraction_runs`, `document_extracted_facts`, `document_obligation_candidates`, `document_fact_corrections`, `document_review_decisions`), database SoD & immutability triggers (`prevent_doc_*_mutation`), human promotion gates, and temporal contract authority (`0010` `contract_clauses`, `contract_authority_resolutions`, `contract_conflicts`).
- **D. Assurance & Deterministic Rules:** Preserve exact `Decimal` (`NUMERIC(18,4)` / `ROUND_HALF_UP`), `PostgresV4EvaluationRepository` (`WP-27C`), `v4_domain_rules.py` (`C02`/`C05`/`P02`/`Q02`), and `WP-27B` RBAC/SoD guards.
- **E. Integration Reliability (`0012`):** Preserve `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit`, `clock_timestamp()` R-01 worker lease fencing, and R-03 atomic DLQ persistence.
- **F. Evidence Integrity (`0013` + V4 Evidence):** Preserve `cross_source_correlations`, `correlation_evidence_refs`, `correlation_decisions` (append-only trigger), `v4_evidence_assessments`, and same-session atomicity (`Task 23B-R`).
