# WP-30B-03 — PostgreSQL 16 Execution Readiness & Evidence Status

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30B-03 — Final Security Design Approval & PostgreSQL 16 Verification Readiness  
**PostgreSQL 16 Live Verification Status:** **`NOT VERIFIED` (`GATE-30C-01` & `GATE-30C-03` REMAIN `OPEN`)**  
**Date:** 2026-12-30

---

## 1. Honest Current Status

- **PostgreSQL 18.7 (Local Disposable):** **VERIFIED** in `WP-30B` (`8/8` MockEnv SQL files exit `0`, `14` schemas, `150` tables, `1,150` columns, `345` FKs, `408` indexes, `148` forced RLS / `0` unforced, fail-closed `scc_app` confirmed).
- **PostgreSQL 16 (`GATE-30C-01` & `GATE-30C-03`):** **`NOT VERIFIED`**.
  - Local Docker Desktop engine (`npipe:////./pipe/dockerDesktopLinuxEngine`) is offline / stopped on this workstation.
  - WSL is not installed; no local PostgreSQL 16 binary is installed (only PostgreSQL `18.7`).
  - Neither `supplier-contract-control` nor `MockEnv_SCC` contains an existing `.github/workflows/` CI workflow. Per WP-30B-03 governance rules, no workflow files were created.
- **No Substitution Claimed:** Static SQL analysis and PostgreSQL 18.7 execution evidence are explicitly **NOT** treated as substitutes for live PostgreSQL 16 execution.

---

## 2. Authoritative Immutable Input Set (MockEnv_SCC `06527b9925ddd23e4b7183d73ef286069778f9eb`)

All eight SQL files under `MockEnv_SCC/backend/migrations_v4/sql/` must be executed **verbatim** (zero modifications) in strict lexical order with `psql -v ON_ERROR_STOP=1`:

| Order | File Name | Size (Bytes) | Verified SHA-256 Hash |
|---|---|---|---|
| 1 | `000_bootstrap.sql` | 2,702 | `A513DD56818329FCD0D3711DE954E95388BE88394F9C49FBA44402EA420D474F` |
| 2 | `001_platform_org_commercial.sql` | 20,321 | `DC84CCEE1F834E5915F15E516F8CAE55A0C71EB40C37C9341B0604528F3EAC9F` |
| 3 | `002_supplier_document.sql` | 17,198 | `A0F4FCB0F6D0B3FAEC7472BD5D1CC497B47476AC0114FD1D92F525724FCC7F29D` |
| 4 | `003_contract.sql` | 16,593 | `0B651B0CB01690F1F78AC590BFCD58781AE513379E99788510D9EEDB17354A31` |
| 5 | `004_procurement_quality_maintenance.sql` | 24,415 | `4987A84C1C056C05C08CC8DB1645C57F00FEE9D8029E4A74C3738D2792E7CD64` |
| 6 | `005_finance_trade_risk_communication.sql` | 26,008 | `44ACA688D52A6F0F6FBE288C181375E513F6F7069152C56D44B88951B675DB1D` |
| 7 | `006_fks_and_indexes.sql` | 9,826 | `098159824D319DD22FA1B08F678EE4A0844DAF3C36B6552ABDFC6604A8291A65` |
| 8 | `007_runtime_role_and_sim_state.sql` | 3,020 | `F6B7681615995497B5246EA00C7E0FFAA58A46D9C007C59D5AB5927E75EC0FDC` |

---

## 3. Ready-to-Run Execution Paths (Zero-Modification Verification)

### Path A — Local Disposable Docker (`postgres:16-alpine`) — Recommended Fast Path
**Prerequisite:** Start Docker Desktop on the local Windows workstation so `docker info` exits `0`.

**Option A1 (Automated Script — Already Prepared & Verified):**
Run the existing scratch verification harness (already supports `postgres:16-alpine`, `ON_ERROR_STOP=1`, full catalog introspection, PG16 vs PG18 parity JSON output, and unconditional `docker stop` cleanup):
```powershell
python "C:\Users\Uday\.gemini\antigravity\brain\3892b3f7-dfcb-485c-8a0b-7e7355600577\scratch\verify_mockenv_pg.py"
```

**Option A2 (Direct CLI Commands — Reproducible Anywhere with Docker):**
```powershell
# 1. Start ephemeral PostgreSQL 16 container
docker run -d --rm --name scc_disp_pg16 `
  -e POSTGRES_PASSWORD=postgres `
  -p 55432:5432 postgres:16-alpine

# 2. Wait until ready and record exact server_version
docker exec scc_disp_pg16 pg_isready -U postgres
docker exec scc_disp_pg16 psql -U postgres -c "SELECT version(); SHOW server_version;"

# 3. Create disposable DB and execute 000..007 verbatim
docker exec scc_disp_pg16 psql -U postgres -c "CREATE DATABASE scc_pg16_verify OWNER postgres;"
$env:PGPASSWORD="postgres"
Get-ChildItem "C:\Users\Uday\Desktop\MockEnv_SCC\backend\migrations_v4\sql\*.sql" | Sort-Object Name | ForEach-Object {
  Write-Host "Running $($_.Name)..."
  & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h 127.0.0.1 -p 55432 -U postgres -d scc_pg16_verify -v ON_ERROR_STOP=1 -f $_.FullName
  if ($LASTEXITCODE -ne 0) { throw "Failed on $($_.Name) with exit code $LASTEXITCODE" }
}

# 4. Cleanup unconditionally
docker stop scc_disp_pg16
```

### Path B — GitHub Actions Runner (`postgres:16-alpine` Service Container)
If local Docker remains unavailable, an authorized CI workflow can run on `ubuntu-latest` with a `services: postgres: image: postgres:16-alpine` container.
- **Repository & Permissions Required:**
  - Explicit Product Owner approval to add a `.github/workflows/verify-mockenv-pg16.yml` workflow file (currently `0` workflow files exist; not created during WP-30B-03).
  - Read-only checkout token (`contents: read`) capable of checking out `Aneesha0503/MockEnv_SCC` at pinned SHA `06527b9925ddd23e4b7183d73ef286069778f9eb`.
  - No production secrets, no database credentials, and no write permissions required.

---

## 4. Mandatory Evidence Required to Close `GATE-30C-01` & `GATE-30C-03`

When Path A or Path B is executed, capture and archive the following exact evidence before requesting `WP-30C` authorization:
1. **Runtime Identity:** Exact `SHOW server_version` (confirming `16.x`), execution host/container image digest, and UTC timestamp.
2. **Input Integrity:** SHA-256 hashes of all 8 SQL files matching the table in §2.
3. **Per-File Execution Log:** Exact order, exit code (`0` for all 8 files), duration (ms), and stderr output for `000`–`007`.
4. **PG16 Catalog Parity vs. PG18.7 (`GATE-30C-03`):**
   - `14` non-system schemas (`public` + 13 shared domains)
   - `150` tables, `1,150` columns (zero name/type/precision/nullability diffs vs. PG18.7)
   - `345` foreign keys, `408` indexes
   - `148` forced RLS tables (`0` enabled-but-unforced), `2` non-RLS tables (`platform.tenants`, `public.sim_state`)
   - Fail-closed `scc_app` query on `contract.contracts` returning `0` rows without `app.current_tenant_id`
5. **Cleanup Proof:** Confirmation that the ephemeral container (`docker ps -a`) or disposable database was destroyed after verification.
