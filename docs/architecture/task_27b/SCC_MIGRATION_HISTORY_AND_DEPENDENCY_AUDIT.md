# SCC Task 27B — Migration History & Dependency Audit

**Document ID:** `SCC-27B-HIST`
**Assessment Date:** 2026-12-30
**Repository / Branch:** `Aneesha0503/supplier-contract-control` (`main`)
**Verified Starting Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`
**Companion CSV:** [SCC_MIGRATION_REVISION_CROSSWALK.csv](SCC_MIGRATION_REVISION_CROSSWALK.csv)

---

## 1. Executive Audit Findings

Read-only inspection of `backend/alembic/`, `backend/app/models/`, `backend/app/core/db_privileges.py`, and the local PostgreSQL databases established:

- **Active Migration Files:** **`18`** Python revisions in `backend/alembic/versions/` (`0` files in `proposed/`), totaling **`10,013` lines of migration code**.
- **Graph Topology:** Strictly **single-head linear chain** from `0001_milestone_1_foundation` (`down_revision = None`) to `0018_v4_global_auto_eam_trade` (verified via `alembic heads`). Zero merge revisions, zero branches, zero destructive `DROP TABLE` / `DROP COLUMN` calls in `upgrade()`.
- **Known Local Database Revisions (Read-Only Verified):**
  - Development DB (`supplier_contract_control`): **`0018_v4_global_auto_eam_trade`** (`118` public tables = `117` app + `alembic_version`).
  - Shared Test DB (`supplier_contract_control_test`): **`0013_correlation_persistence`**.
- **Startup & CI Behaviour:** `backend/app/main.py` and `backend/app/core/database.py` perform **zero** automatic startup migrations (`alembic upgrade` or `Base.metadata.create_all()`). Migrations are executed explicitly via CLI/DBA role (`DATABASE_ADMIN_URL`).
- **Role-Separation Finding:** `backend/alembic.ini` defaults `sqlalchemy.url` to `scc_app`, which intentionally lacks privileges on `public.alembic_version` (verified: `InsufficientPrivilege: permission denied for table alembic_version`). All migration operations and read-only catalog checks against `alembic_version` require the `postgres` DBA role.

---

## 2. Complete Linear Dependency Graph (`0001` → `0018`)

```mermaid
flowchart LR
    M01["0001_milestone_1_foundation<br/>(+22 tbls, RLS, triggers)"] --> M02["0002_canonical_transactions<br/>(+18 tbls, 3 alt)"]
    M02 --> M03["0003_integration_runtime<br/>(3 alt, 1 trg)"]
    M03 --> M04["0004_financial_assurance<br/>(2 alt)"]
    M04 --> M05["0005_services_assurance<br/>(+9 tbls, 10 alt)"]
    M05 --> M06["0006_supplier_foundation<br/>(4 alt)"]
    M06 --> M07["0007_contract_versioning<br/>(+1 tbl, 4 alt, backfill)"]
    M07 --> M08["0008_cv_lifecycle_hardening<br/>(9 funcs/trgs, grants)"]
    M08 --> M09["0009_document_extraction_history<br/>(+5 tbls, 6 trgs, SoD)"]
    M09 --> M10["0010_contract_knowledge_model<br/>(+4 tbls, 3 trgs)"]
    M10 --> M11["0011_scc_app_privilege_parity<br/>(least-priv policy)"]
    M11 --> M12["0012_ingestion_orchestration<br/>(+5 tbls, 2 trgs)"]
    M12 --> M13["0013_correlation_persistence<br/>(+3 tbls, 3 trgs)"]
    M13 --> M14["0014_v4_platform_org_config<br/>(+18 v4 tbls, ref seeds)"]
    M14 --> M15["0015_v4_supplier_mdm<br/>(+6 v4 tbls, seeds)"]
    M15 --> M16["0016_v4_contracts_docs<br/>(+7 v4 tbls, 3 trgs)"]
    M16 --> M17["0017_v4_assurance_ops_analytics<br/>(+10 v4 tbls, 1 trg)"]
    M17 --> M18["0018_v4_global_auto_eam_trade<br/>(+9 v4 tbls, 1 trg)"]
```

---

## 3. Structural Breakdown Across Historical Phases

| Phase | Revisions | Files | Total LOC | Tables Created | Tables Altered | Destructive Ops | Key PostgreSQL Objects Added |
|---|---|---:|---:|---:|---:|---:|---|
| **Legacy Core & Assurance** | `0001`–`0006` | 6 | 4,824 | 49 | 22 | 0 | `correlation_links`, `audit_logs`, core ERP/QMS/Services tables, initial RLS |
| **Contract Lifecycle & Doc Intel** | `0007`–`0010` | 4 | 3,305 | 10 | 7 | 0 | Contract version lifecycle PL/pgSQL functions, Task 8B extraction immutability & SoD, Task 10 knowledge model |
| **Security, Queue & Correlation** | `0011`–`0013` | 3 | 784 | 8 | 3 | 0 | Centralized `scc_app` least-privilege ownership parity, `0012` durable queue, `0013` PG correlation |
| **V4 Waves 1–5** | `0014`–`0018` | 5 | 1,300 | 50 | 0 | 0 | 50 additive `v4_*` tables, forced RLS, append-only FX & version triggers, idempotent ref-data seeds |
| **TOTAL** | **`0001`–`0018`** | **18** | **10,213** | **117** | **32** | **0** | **`117` app tables + `110` forced RLS + `17` functions + `16` triggers** |

---

## 4. Why Consolidation Is Justified Now

1. **High Maintenance Overhead on Fresh Installs:** Every fresh database or disposable test DB currently replays `18` sequential scripts (`>10,000` LOC), including intermediate column alterations in `0003`/`0004`/`0006`/`0008` and legacy ownership transfers in `0011` that exist only because `0001`–`0010` preceded centralized privilege management.
2. **100% Clean Target State Already Achieved:** At `0018_v4_global_auto_eam_trade`, `Base.metadata` (`117` tables), `TABLE_PRIVILEGE_POLICY` (`117` tables), and Dev DB (`117` app tables) have **zero table, column, or nullability drift** — making `0018` an ideal, mathematically clean snapshot point for a single consolidated V4 baseline (`0001_v4_baseline.py`).
3. **Preservation Requirement:** Historical migrations `0001`–`0018` must be **archived** (not deleted) so existing databases still at `0012` or `0013` (such as `supplier_contract_control_test` at `0013`) can safely bridge to `0018` before transitioning to `0001_v4_baseline`.
