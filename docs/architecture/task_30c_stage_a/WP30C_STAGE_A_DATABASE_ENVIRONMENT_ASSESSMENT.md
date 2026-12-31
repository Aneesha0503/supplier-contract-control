# WP-30C Stage A — Database Environment & Backup Readiness Assessment

**Evidence Tag:** `Verified by live inspection` (read-only connection with `default_transaction_read_only=on`, `2026-12-30T20:14:58Z`)

---

## 1. PostgreSQL Cluster & Environment Distinction

- **Host / Port:** `127.0.0.1:5432` (local non-production workstation cluster).
- **Server Version:** `PostgreSQL 18.7 on x86_64-windows, compiled by msvc-19.44.35230, 64-bit`.
- **Disposable PG16 Engine:** Local Docker Desktop (`postgres:16-alpine` / `PostgreSQL 16.16`) verified active in `WP-30B-04`.
- **Production Environment:** **NONE configured** in local `.env`, `docker-compose.yml`, or local PostgreSQL cluster (`Verified from repository source` & `Verified by live inspection`).

| Database Name | Role / Classification | Owner | Size | Alembic Revision | Tables | Stage A Action | Stage B Target Status |
|---|---|---|---|---|---:|---|---|
| `supplier_contract_control` | **SCC Development DB** | `postgres` | 28 MB | `0001_v4_baseline` | 248 | Read-only inspection only | **PROHIBITED** without separate checkpoint |
| `supplier_contract_control_test` | **SCC Shared Automated Test DB** | `scc_test_migrator` | 40 MB | `0001_v4_baseline` | 248 | Read-only revision check only | **PROHIBITED** |
| `scc_v4_wp30c_sandbox` | **Proposed Non-Prod Sandbox (Not Yet Created)** | Proposed: `postgres` | N/A | N/A | N/A | **NOT created / NOT cloned** | **NOT YET AUTHORIZED** — requires Stage B PO approval + pre-clone checks |
| Ephemeral `postgres:16-alpine` | **Disposable PG16 CI/Parity Container** | `postgres` | Ephemeral | Ephemeral | Ephemeral | Not launched in Stage A | Recommended alongside sandbox in Stage B |
| Other local DBs (`atlas_db`, `npaa_*`, etc.) | Unrelated local projects | `postgres` | — | — | — | **UNTOUCHED / OUT OF SCOPE** | **OUT OF SCOPE** |

---

## 2. Database Roles Verified Live (`pg_roles`)

| Role | `rolsuper` | `rolinherit` | `rolcreaterole` | `rolcreatedb` | `rolcanlogin` | `rolbypassrls` | Assessment |
|---|---|---|---|---|---|---|---|
| `postgres` | `true` | `true` | `true` | `true` | `true` | `true` | Authorized migration administrator (DBA) |
| `scc_app` | `false` | `false` | `false` | `false` | `true` | `false` | Least-privilege runtime role (clean separation verified) |
| `scc_lifecycle_owner` | `false` | `false` | `false` | `false` | `false` | `false` | Existing non-login, non-superuser owner role (useful precedent for `scc_tenant_resolver_owner`) |
| `scc_test_migrator` | `false` | `true` | `true` | `false` | `true` | `false` | Test DB owner (`supplier_contract_control_test`) |
| `scc_tenant_resolver_owner` | — | — | — | — | — | — | **Does not exist yet** (`Verified by live inspection`); to be created in Stage B |

---

## 3. Backup & Restoration Readiness (Zero Restore Executed)

- **`pg_dump` binary:** `pg_dump (PostgreSQL) 18.7` (`C:\Program Files\PostgreSQL\18\bin\pg_dump.exe`) — `Verified by live inspection`.
- **`pg_restore` binary:** `pg_restore (PostgreSQL) 18.7` (`C:\Program Files\PostgreSQL\18\bin\pg_restore.exe`) — `Verified by live inspection`.
- **Existing Archives in `backend/backups/`:**
  1. `scc_dev_pre_0013_v4.dump` (`712,992` bytes)
  2. `scc_dev_pre_single_baseline_20261230_103456.dump` (`958,614` bytes)
  3. `scc_pre_v4_single_baseline_20261230.dump` (`958,614` bytes) — verified read-only via `pg_restore --list`: **exit code `0`, `1,573` TOC entries**.
- **Readiness Gap Identified:** The latest dump (`958,614` B) predates the current 248-table `0001_v4_baseline` state. **Mandatory Pre-Stage-B Action:** Take a fresh `pg_dump -Fc` of `supplier_contract_control` and verify it with `pg_restore --list` before any Stage B cloning.

---

## 4. Mandatory Pre-Clone Verification Checklist (Required Before Any Stage B Cloning)

| Pre-Clone Check | Current Stage A Observation | Status |
|---|---|---|
| **Data sanitization** | `supplier_contract_control` contains synthetic seed data (`2` orgs, `7` users, `4` suppliers, `4` contracts, `69` audit logs); zero real customer/production PII (`Verified by live inspection` row counts; full column-level PII scan `Not verified` until pre-clone gate). | **MUST VERIFY BEFORE CLONE** |
| **Credentials** | Sandbox must use dedicated non-production credentials; never reuse production secrets. | **MUST VERIFY BEFORE CLONE** |
| **Access controls** | Sandbox owned by `postgres`; runtime strictly via `scc_app` (`NOSUPERUSER NOBYPASSRLS`); `scc_tenant_resolver_owner` created with `NOLOGIN NOSUPERUSER NOBYPASSRLS`. | **MUST VERIFY BEFORE CLONE** |
| **Isolation from production integrations** | Zero production DB URLs, zero live ApexERP/DMS/QMS/Mail prod endpoints, zero external LLM calls enabled. | **VERIFIED LOCALLY; RE-CONFIRM BEFORE CLONE** |
