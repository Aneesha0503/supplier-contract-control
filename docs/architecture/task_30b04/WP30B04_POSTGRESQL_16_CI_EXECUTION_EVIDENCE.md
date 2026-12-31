# WP-30B-04 — PostgreSQL 16 Execution Evidence & Optional CI Proposal

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30B-04 — Disposable PostgreSQL 16 Verification & Catalog Parity  
**Verification Status:** **`VERIFIED — LIVE DISPOSABLE POSTGRESQL 16.16`**  
**Execution Timestamp (UTC):** `2026-12-30T19:55:12.145876+00:00`  
**Repositories Verified (Zero Modifications):**
- `Aneesha0503/MockEnv_SCC` (`main`, `HEAD = 06527b9925ddd23e4b7183d73ef286069778f9eb`, clean working tree)
- `Aneesha0503/supplier-contract-control` (`main`, `HEAD = d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`, zero tracked modifications)

---

## 1. Execution Environment & Why Zero Repo Modifications Were Required

Local Docker Desktop (`Docker Engine - Community 29.10.1`, context `desktop-linux`) was active during WP-30B-04, enabling genuine disposable **`postgres:16-alpine`** execution locally **without** needing to commit or push a temporary GitHub Actions workflow to `MockEnv_SCC` (respecting §3 & §11 governance restrictions 100%).

| Attribute | Verified Value |
|---|---|
| **Execution Engine** | Local disposable Docker container (`postgres:16-alpine`, `--rm`) |
| **PostgreSQL Full Version** | `PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit` |
| **PostgreSQL `server_version`** | `16.16` |
| **Container Name / ID** | `scc_disp_wp30b04_pg16_870a2e` / `ab06e3203b5878288f04e5201a4b93611d0b45233f3c61360f5c223e0848f151` |
| **Image Digest** | `sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93` |
| **Disposable Database** | `scc_disp_wp30b04_pg16_870a2e` (isolated port `127.0.0.1:55432`) |
| **GitHub Actions Run URL / ID** | `N/A — Executed directly on local disposable postgres:16-alpine Docker container (zero CI workflow committed/pushed)` |
| **Cleanup Proof** | `docker stop scc_disp_wp30b04_pg16_870a2e` executed unconditionally in `finally:`; `docker ps -a --filter name=scc_disp_wp30b04_pg16_870a2e` returned empty (`pg16_container_removed = True`) |

---

## 2. Inspection of Existing Verification Tooling (`verify_mockenv_pg.py`)

Inspected `scratch/verify_mockenv_pg.py` (276 lines):
- **PG16 support:** Yes — checks `docker info`, launches ephemeral `postgres:16-alpine` on port `55432`, waits via `pg_isready`, runs `verify_on_pg()`, and stops container in `finally:`.
- **Connection & order:** Connects as `postgres`, creates a disposable DB, executes `sorted(MOCK_SQL_DIR.glob("*.sql"))` (`000`–`007`) verbatim via `psql -v ON_ERROR_STOP=1`.
- **Catalog & security checks:** Captures schemas, tables, columns, constraint totals, indexes, RLS enabled/forced status, policies, `app_*` routines, triggers, extensions, `scc_app` grants, and unset-GUC fail-closed checks; writes machine-readable JSON.
- **WP-30B-04 extension (uncommitted scratch script only):** `scratch/run_wp30b04_pg16_verify.py` preserved the exact verbatim `psql -v ON_ERROR_STOP=1` execution model while adding SHA-256 verification, object-level PG16-vs-PG18 diffing, `pg_default_acl` inspection, and full Section 9 live security checks (tenant isolation, append-only trigger tamper tests, role separation).

---

## 3. Verbatim SQL Execution Results (`000`–`007` on PostgreSQL `16.16`)

All 8 files executed verbatim in exact lexical order with `psql -v ON_ERROR_STOP=1`. **8/8 exited `0` with `0` errors and `0` warnings.**

| Order | Filename | Size (B) | Verified Live SHA-256 | PG 16.16 Exit | PG 16.16 Duration | PG 18.7 Exit | Warnings |
|---:|---|---:|---|---:|---:|---:|---:|
| 1 | `000_bootstrap.sql` | 2,702 | `A513DD56818329FCD0D3711DE954E95388BE88394F9C49FBA44402EA420D474F` | `0` | 223.3 ms | `0` | 0 |
| 2 | `001_platform_org_commercial.sql` | 20,321 | `DC84CCEE1F834E5915F15E516F8CAE55A0C71EB40C37C9341B0604528F3EAC9F` | `0` | 753.9 ms | `0` | 0 |
| 3 | `002_supplier_document.sql` | 17,198 | `A0F4FCB0F6D0B3FAEC7472BD5D1CC497B7476AC0114FD1D92F525724FCC7F29D`* | `0` | 509.4 ms | `0` | 0 |
| 4 | `003_contract.sql` | 16,593 | `0B651B0CB01690F1F78AC590BFCD58781AE513379E99788510D9EEDB17354A31` | `0` | 608.3 ms | `0` | 0 |
| 5 | `004_procurement_quality_maintenance.sql` | 24,415 | `4987A84C1C056C05C08CC8DB1645C57F00FEE9D8029E4A74C3738D2792E7CD64` | `0` | 717.9 ms | `0` | 0 |
| 6 | `005_finance_trade_risk_communication.sql` | 26,008 | `44ACA688D52A6F0F6FBE288C181375E513F6F7069152C56D44B88951B675DB1D` | `0` | 1,235.6 ms | `0` | 0 |
| 7 | `006_fks_and_indexes.sql` | 9,826 | `098159824D319DD22FA1B08F678EE4A0844DAF3C36B6552ABDFC6604A8291A65` | `0` | 372.8 ms | `0` | 0 |
| 8 | `007_runtime_role_and_sim_state.sql` | 3,020 | `F6B7681615995497B5246EA00C7E0FFAA58A46D9C007C59D5AB5927E75EC0FDC` | `0` | 185.7 ms | `0` | 0 |

*\*Integrity Note: `002_supplier_document.sql` on disk is 100% unmodified at `MockEnv_SCC` commit `06527b9925ddd23e4b7183d73ef286069778f9eb` (`git status` clean). Live hash computation caught a 1-character transcription typo in the WP-30B-03 markdown table (65 chars vs. actual 64-char SHA-256). Recorded transparently in `WP30B04_SQL_FILE_INTEGRITY_REPORT.csv`.*

---

## 4. PostgreSQL 16.16 vs. PostgreSQL 18.7 Catalog Parity Summary

Full object-by-object comparison is published in [WP30B04_POSTGRESQL_16_18_OBJECT_PARITY.csv](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_30b04/WP30B04_POSTGRESQL_16_18_OBJECT_PARITY.csv) and the full 1,150-column catalog in [WP30B04_POSTGRESQL_16_COMPLETE_CATALOG.csv](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_30b04/WP30B04_POSTGRESQL_16_COMPLETE_CATALOG.csv).

| Object Category | PG 16.16 | PG 18.7 | Object-Level Diffs | Classification |
|---|---:|---:|---:|---|
| Non-system schemas | 14 | 14 | 0 | `EXACT_MATCH` |
| Tables | 150 | 150 | 0 | `EXACT_MATCH` |
| Columns (name/type/precision/nullability/default) | 1,150 | 1,150 | 0 | `EXACT_MATCH` |
| `NOT NULL` columns (`information_schema.columns.is_nullable = 'NO'`) | 1,007 | 1,007 | 0 | `EXACT_MATCH` |
| Primary keys (`contype = 'p'`) | 150 | 150 | 0 | `EXACT_MATCH` |
| Foreign keys (`contype = 'f'`) | 345 | 345 | 0 | `EXACT_MATCH` |
| Composite tenant FKs (`tenant_id, ...`) | 197 | 197 | 0 | `EXACT_MATCH` |
| Unique constraints (`contype = 'u'`) | 206 | 206 | 0 | `EXACT_MATCH` |
| Check constraints (`contype = 'c'`) | 103 | 103 | 0 | `EXACT_MATCH` |
| `pg_constraint` `NOT NULL` rows (`contype = 'n'`) | 0 | 1,007 | 1,007 | **`EXPECTED VERSION DIFFERENCE`** (PG 18 catalog representation of `NOT NULL` vs. PG 16 `pg_attribute.attnotnull`; all 1,007 `NOT NULL` columns match 100%) |
| Indexes | 408 | 408 | 0 | `EXACT_MATCH` |
| RLS-enabled / Forced-RLS tables | 148 / 148 | 148 / 148 | 0 | `EXACT_MATCH` |
| Non-RLS tables | 2 (`platform.permissions`, `platform.tenants`) | 2 (`platform.permissions`, `platform.tenants`) | 0 | `EXACT_MATCH` |
| RLS policies | 148 | 148 | 0 | `EXACT_MATCH` |
| Append-only triggers | 4 | 4 | 0 | `EXACT_MATCH` |
| Custom `public.app_*` routines | 4 | 4 | 0 | `EXACT_MATCH` |
| Extensions (`btree_gist`, `pgcrypto`, `plpgsql`) | `1.7`, `1.3`, `1.0` | `1.8`, `1.4`, `1.0` | 2 minor versions | **`EXPECTED VERSION DIFFERENCE`** (bundled PG 16 vs PG 18 contrib extension versions) |
| `scc_app` table grants (`SELECT`) | 150 | 150 | 0 | `EXACT_MATCH` |
| `pg_default_acl` entries | 13 schemas (`scc_app=r/postgres`) | 13 schemas (`scc_app=r/postgres`) | 0 | `EXACT_MATCH` |

**Result:** `0` unexpected structural differences, `0` compatibility risks, `0` security differences between PG 16.16 and PG 18.7, and `0` blocking failures.

---

## 5. Uncommitted Optional GitHub Actions Workflow Proposal (Reference Only)

Because live PG 16.16 verification succeeded locally via Docker without touching any repository, **no CI workflow file was created or pushed**. If the Product Owner later wishes to automate PG16 checks in GitHub Actions, the minimal `workflow_dispatch`-only proposal is:

```yaml
# UNCOMMITTED PROPOSAL ONLY — NOT CREATED IN ANY REPOSITORY
name: Verify MockEnv V4 SQL on Disposable PG16
on:
  workflow_dispatch:
permissions:
  contents: read
jobs:
  verify-pg16:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: scc_pg16_verify
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
    steps:
      - uses: actions/checkout@v4
      - name: Verify SQL hashes and execute 000-007 verbatim
        env:
          PGPASSWORD: postgres
        run: |
          psql -h 127.0.0.1 -U postgres -d scc_pg16_verify -c "SELECT version(); SHOW server_version;"
          sha256sum backend/migrations_v4/sql/*.sql
          for f in $(ls backend/migrations_v4/sql/*.sql | sort); do
            echo "=== Executing $f ==="
            psql -h 127.0.0.1 -U postgres -d scc_pg16_verify -v ON_ERROR_STOP=1 -f "$f"
          done
```
