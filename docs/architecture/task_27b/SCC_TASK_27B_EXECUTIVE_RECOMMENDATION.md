# SCC Task 27B — Executive Recommendation & Decision Summary

**Document ID:** `SCC-27B-EXEC`
**Assessment Date:** 2026-12-30
**Repository / Branch:** `Aneesha0503/supplier-contract-control` (`main`)
**Verified Starting Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`
**Task Mode:** Strictly Read-Only Design & Planning (zero code, ORM, migration, or database mutations)
**Architecture Readiness Verdict:** **`READY FOR PHASED IMPLEMENTATION UPON PRODUCT OWNER APPROVAL`**
**Recommended Option:** **`OPTION C — One Consolidated Baseline Per Major V4 Release + Small Bounded Incremental Migrations Between Releases`**

---

## 1. Option Evaluation & Final Recommendation (Section 13)

- **OPTION A (One consolidated baseline + indefinite incrementals):** Safe, but within 12–18 months the incremental chain grows back into the exact 18+ migration burden we are eliminating today.
- **OPTION B (One permanent migration file repeatedly edited):** **REJECTED (Hard Prohibition).** Editing an already-applied Alembic revision breaks revision determinism, destroys auditability, and makes existing databases impossible to upgrade safely without destructive rebuilds.
- **OPTION C (RECOMMENDED — One consolidated baseline per major V4 release + small bounded incrementals between releases):** Delivers **one single baseline (`0001_v4_baseline.py`)** for all fresh installations (`Path A`), **100% deterministic, zero-data-loss upgrades** for existing databases (`Path B`), minimal active migration count (`<= 6` files per major release), and automated SHA-256 catalog parity enforcement.

---

## 2. Direct Answers to All 15 Executive Questions (Section 12)

### Q1. How many migration files currently exist?
**`18` active migration files** in `backend/alembic/versions/` (`0` files in `proposed/`), totaling **`10,213` lines of code** (`0001_milestone_1_foundation.py` through `0018_v4_global_automotive_eam_trade_risk.py`).

### Q2. What is the complete dependency chain?
A strictly linear, single-head chain with zero branches or merges:
`0001_milestone_1_foundation` → `0002_canonical_transactions` → `0003_integration_runtime` → `0004_financial_assurance` → `0005_services_assurance` → `0006_supplier_foundation` → `0007_contract_versioning` → `0008_cv_lifecycle_hardening` → `0009_document_extraction_history` → `0010_contract_knowledge_model` → `0011_scc_app_privilege_parity` → `0012_ingestion_orchestration` → `0013_correlation_persistence` → `0014_v4_platform_org_config` → `0015_v4_supplier_mdm` → `0016_v4_contracts_docs` → `0017_v4_assurance_ops_analytics` → `0018_v4_global_auto_eam_trade`.

### Q3. Which migrations are required for the current application?
All `18` are currently required sequentially to build a fresh DB matching the `117` ORM models (`67` pre-V4 foundation tables from `0001`–`0013` + `50` `v4_*` tables from `0014`–`0018`). Zero migrations are destructive. Dev DB (`supplier_contract_control`) is at `0018`; Shared Test DB (`supplier_contract_control_test`) is at `0013`.

### Q4. Can all approved schema structures be represented by one consolidated V4 baseline?
**Yes.** Read-only introspection proved **100% structural parity** at `0018`: `117/117` ORM tables == `117/117` `db_privileges.py` entries == `117/117` Dev DB app tables, with `0` column mismatches and `0` nullability mismatches. All `117` tables, `110` forced RLS policies, `17` PL/pgSQL functions, `16` triggers, `scc_app` least-privilege grants, and `v4_ref_*` idempotent seeds can be represented cleanly in one explicit `0001_v4_baseline.py`.

### Q5. Can fresh installations use only this baseline?
**Yes (Path A).** A fresh PostgreSQL database will run only `alembic upgrade 0001_v4_baseline` (via `DATABASE_ADMIN_URL`) and immediately reach 100% catalog parity with `0018` without ever executing `0001`–`0018`.

### Q6. How can existing databases safely transition to the baseline?
Via **Path B** ([SCC_EXISTING_DATABASE_TRANSITION_STRATEGY.md](SCC_EXISTING_DATABASE_TRANSITION_STRATEGY.md)):
- Take and verify a `pg_dump -Fc` backup (`pg_restore --list`).
- If `< 0018` (e.g., `0012` or `0013` like `supplier_contract_control_test`), first upgrade to `0018` via the archived `0001`–`0018` bridge.
- Run `verify_schema_parity.py` to prove **100% SHA-256 catalog fingerprint equality** with fresh `0001_v4_baseline`.
- Execute a controlled transactional version-bridge updating `alembic_version` from `0018_v4_global_auto_eam_trade` to `0001_v4_baseline` with an audit log entry. **Never blindly stamp an unverified or drifted database.**

### Q7. What is the safest way to retire the old migration chain from active use?
Move `0001`–`0018` out of `backend/alembic/versions/` into **`backend/alembic/archive/legacy_0001_0018/`** (preserved permanently in Git history as well) with a dedicated `alembic_legacy.ini` for Path B upgrades of any pre-`0018` database or backup. Never delete them outright.

### Q8. What should the future schema change process look like?
**Option C:** Keep `0001_v4_baseline.py` immutable. Add future PO-approved V4 domains as small, cohesive, immutable incremental migrations (`0002_v4_commercial`, `0003_v4_procurement_quality_evidence`, etc.). At major release boundaries (`V4.1`, `V5.0`), after all environments reach head, archive the prior release chain and cut a new verified baseline.

### Q9. How can migration testing effort be reduced?
Fresh disposable-DB tests execute `1` baseline (`0001_v4_baseline`) + `0`–`5` active incrementals instead of replaying `18` historical scripts (`10,213` LOC), while an automated CI parity script validates tables, columns, RLS, functions, triggers, and grants in seconds.

### Q10. How will ORM/schema consistency be enforced?
Via `backend/scripts/verify_schema_parity.py` (`MIG-WP-01`) running in pytest and CI: checks `Base.metadata == DB catalog == TABLE_PRIVILEGE_POLICY`, zero column/nullability drift, `alembic.autogenerate.compare_metadata()` zero-diff check, and `110/110` forced RLS.

### Q11. How will schema drift be detected?
Via deterministic **SHA-256 PostgreSQL catalog fingerprinting** across tables, columns, constraints, indexes, RLS policies, PL/pgSQL functions, triggers, and `scc_app` grants ([SCC_DATABASE_SCHEMA_DRIFT_DETECTION_DESIGN.md](SCC_DATABASE_SCHEMA_DRIFT_DETECTION_DESIGN.md)). Any out-of-band DDL or missing RLS causes an immediate non-zero CI/pre-deploy failure.

### Q12. How will existing data and `correlation_links` be preserved?
- `public.correlation_links` and `public.audit_logs` are hard-coded verbatim into `0001_v4_baseline.py` and protected by a mandatory CI invariant assertion.
- Path B performs zero destructive DDL on `0018` databases and asserts `100%` pre/post row-count preservation across all core tables plus verified `pg_dump -Fc` backups.

### Q13. What are the risks of consolidating the migration chain?
All `10` risks are catalogued in [SCC_MIGRATION_RISK_AND_DATA_PRESERVATION_REGISTER.csv](SCC_MIGRATION_RISK_AND_DATA_PRESERVATION_REGISTER.csv) (`MIG-R01`–`MIG-R10`): premature stamping without equivalence (`CRITICAL`), accidental `correlation_links` alteration (`CRITICAL`), omitting PostgreSQL-specific RLS/functions/triggers via `create_all()` (`CRITICAL`), stranding pre-`0018` DBs (`HIGH`), and Option B anti-pattern (`HIGH`). Every risk has a blocking automated mitigation.

### Q14. What Product Owner decisions and approvals are needed?
1. **Approval of Option C & Task 27B Plan** (authorizes `MIG-WP-01` read-only parity/drift tooling — zero DB or migration changes).
2. **Explicit PO Migration Consolidation Approval** (authorizes `MIG-WP-02` & `MIG-WP-03`: archiving `0001`–`0018`, authoring `0001_v4_baseline.py`, and proving equivalence on disposable PG only).
3. **Separate Explicit PO Dev-DB Transition Approval** (authorizes `MIG-WP-04`: verified backup + Path B version-bridge on `supplier_contract_control` and `supplier_contract_control_test`).
4. *(Unchanged from Task 27A)* `PO-03`, `PO-04`, `PO-05`, `D11`, `D12` remain required before any future `0002+` net-new domain migrations; `R-01` & `R-03` remain `OPEN`.

### Q15. What is the exact implementation sequence?
From [SCC_MIGRATION_IMPLEMENTATION_WORK_PACKAGE_REGISTER.csv](SCC_MIGRATION_IMPLEMENTATION_WORK_PACKAGE_REGISTER.csv):
1. **`MIG-WP-01` (Recommended Immediate Next Task — Zero Migration/DB Change):** Build `backend/scripts/verify_schema_parity.py` + pytest/CI drift & parity checks.
2. **`MIG-WP-02` (PO Consolidation Approval — Disposable PG Only):** Archive `0001`–`0018` under `backend/alembic/archive/legacy_0001_0018/` and author deterministic `0001_v4_baseline.py`.
3. **`MIG-WP-03` (Disposable PG Only):** Prove SHA-256 equivalence between Path A (`0001_v4_baseline`) and Path B (`0012`/`0013`/`0018` → `0001_v4_baseline`) with `100%` data & `correlation_links` preservation.
4. **`MIG-WP-04` (Separate PO Dev-DB Approval + Verified Backup):** Execute Path B version-bridge on `supplier_contract_control` (and `supplier_contract_control_test`).
5. **`MIG-WP-05` (Ongoing Option C Evolution):** Apply future PO-approved V4 domain expansions as small incremental migrations (`0002_v4_commercial`, etc.) on top of `0001_v4_baseline`.
