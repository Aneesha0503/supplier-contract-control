# WP-30C Wave 7C — Incremental Migration Plan, Test & Rollback Strategy (Deliverables 6, 7, 8 & 9)

**Work Package:** WP-30C — Wave 7C Assessment  
**Date:** 2026-12-31

---

## 1. Incremental Wave 7C Implementation Sequence (Deliverables 6 & 7)

| Sub-Wave | Scope & Exact Files | Canonical V4 Target | Behaviour, RLS & Audit Preserved | Acceptance Criteria |
|---|---|---|---|---|
| **7C-1** *(Lowest Risk — Start Here)* | `v4_foundation.py`, `v4_suppliers.py`, `v4_contracts.py`, `v4_operations.py`, `v4_global_automotive.py`, `v4_domain_rules.py`, `evaluation/postgres_repository.py` (`7` files) | `organisation.*`, `supplier.*`, `contract.*`, `commercial.*`, `assurance.*`, `monitoring.*`, `communication.*`, `analytics.*`, `finance.*`, `trade.*`, `risk.*`, `maintenance.*`, `configuration.*` | 100% existing `/api/v1/v4/*` DTO compatibility; `app.current_tenant_id` forced RLS; `public.audit_logs` untouched; `platform.tenants` direct access denied | `test_v4_wave1_foundation_27.py`, `test_stage_c5_v4_alignment.py`, `test_wave7b_canonical_cutover.py`, `test_tenant_security_b1_tsec.py` `100%` green on disposable PG `18.7` clone |
| **7C-2** *(Core Business Workflows)* | `suppliers.py`, `contracts.py`, `documents.py`, `cases.py`, `workflows.py`, `governance.py`, `knowledge/postgres_repository.py`, `versioning_service.py`, `doc_intel/postgres_review_repository.py`, `cases/escalation.py` (`10` files) | `supplier.*`, `contract.*`, `document.*`, `obligation.*`, `evidence.*`, `assurance.*`, `configuration.*` | Frontend `/suppliers`, `/contracts`, `/documents`, `/assurance-cases`, `/workflows` DTOs 100% preserved; SoD & `public.audit_logs` intact | `test_contract_knowledge_pg_p1t13b.py`, `test_wave7b_canonical_cutover.py`, live UI smoke tests `100%` green |
| **7C-3** *(Assurance Engines & `DEF-W7B-01`)* | `assurance.py`, `services_assurance.py`, `evidence_loader.py`, `result_repository.py`, `temporal_authority.py`, `services/evidence_loader.py`, `services/rate_reconciliation.py`, `services/result_repository.py`, `services/sla_calculator.py` (`9` files) + remediate `DEF-W7B-01` (`3` test files) | `procurement.*`, `quality.*`, `maintenance.*`, `finance.*`, `commercial.*`, `monitoring.*`, `assurance.*` | Deterministic Goods & Services evaluation math (`C01`/`C02`/`P02`/`Q02`) 100% identical; `public.correlation_links` read-only preserved | `DEF-W7B-01` CLOSED; Goods & Services assurance suites `100%` green |
| **7C-4** *(Workers & Correlation — R-01/R-03 Gated)* | `integrations.py`, `postgres_store.py`, `worker.py`, `correlation/postgres_repository.py` + `12` integration modules (`16` files) | `integration.*`, `mapping.*` (**`public.correlation_links` permanently protected**) | Stale lease fencing (`R-01`), atomic DLQ rollback (`R-03`), idempotency, `TSEC-11`, zero external connector activation | All `6` R-01/R-03/correlation suites + `TSEC-11` `100%` green on disposable PG `18.7` AND PG `16.16` |

---

## 2. Regression Test Strategy (Deliverable 8)

- **Isolation Rule:** Every mutating test suite runs strictly against disposable PostgreSQL `18.7` clones (`WITH TEMPLATE supplier_contract_control`) or disposable `postgres:16-alpine` containers — **never** mutating `supplier_contract_control` or `supplier_contract_control_test`.
- **Mandatory Test Gates per Sub-Wave:**
  1. `test_tenant_security_b1_tsec.py` (`18/18` — Modified Option A, `TSEC-01`..`15`, logout/revocation, R-01/R-03, protected objects)
  2. `test_stage_c5_v4_alignment.py` (`6/6`) + `test_wave7b_canonical_cutover.py` (`3/3`)
  3. Sub-wave domain suites (`test_v4_wave1_foundation_27.py`, `test_contract_knowledge_pg_p1t13b.py`, `test_c01_*`, Goods/Services assurance)
  4. Sub-wave 7C-4 mandatory dual-engine R-01/R-03/correlation suite (`23` `DEF-C5-01` tests + `5` `test_ingestion_orchestration_pg_p1t15.py` tests on PG `18.7` AND PG `16.16`)
  5. Live authenticated HTTP smoke test + frontend `tsc -b && vite build` parity check.

---

## 3. Rollback Strategy (Deliverable 9)

- **Zero Schema/Data Destructive Risk:** Wave 7C executes **application-code changes ONLY** (`0` schema migrations, `0` legacy table drops, `0` `public.*` data modifications).
- **Instant Code Rollback:** Each sub-wave (`7C-1` through `7C-4`) is independently revertible via `git revert` with zero database downtime because all `248` legacy `public.*` tables remain intact under `ODD-03` coexistence.
- **Database Recovery Backstop:** Pre-promotion verified backup `backend/backups/scc_dev_pre_wp30c_c6_promo_20261231_052631.dump` (SHA-256 `0A311282...07AD`) remains preserved on disk.
