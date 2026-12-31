# WP-30C Stage B0 — Backup Execution & Restoration Report

**Work Package:** WP-30C — Stage B0: Backup and Sandbox Readiness  
**Authorization:** `GATE-30C-06B0 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Execution Status:** **`COMPLETED — VERIFIED LIVE`**  
**Execution Timestamp (UTC):** `2026-12-30T20:26:30Z`

---

## 1. Source Database Identity Verified

- **Source DB:** `supplier_contract_control` (`127.0.0.1:5432`, `PostgreSQL 18.7`, owner `postgres`)
- **Alembic Head:** `0001_v4_baseline` (`248` tables, `4,945` cols, `873` indexes, `240` forced RLS, `34` triggers, `69` `audit_logs`, `0` `correlation_links`)
- **Source DB Unchanged After Backup & Sandbox Provisioning:** **`TRUE`** (before/after catalog and row fingerprints are byte-identical)

---

## 2. Fresh Custom-Format Backup Execution Evidence

| Attribute | Verified Value |
|---|---|
| **Archive Filename** | `scc_dev_pre_wp30c_stage_b0_20261230_202630.dump` |
| **File Path** | `backend/backups/scc_dev_pre_wp30c_stage_b0_20261230_202630.dump` |
| **Format** | PostgreSQL Custom Format (`pg_dump -Fc`, `pg_dump (PostgreSQL) 18.7`) |
| **Size** | `1,551,061` bytes (`1.48 MB`) |
| **SHA-256** | `F17500872C38209F6BB70473942BA55E17C173F37515C91E88B2421820F63882` |
| **`pg_dump` Exit Code / Duration** | `0` / `991.4 ms` |
| **`pg_restore --list` Exit Code / TOC Entries** | `0` / `2,761` archive entries |

---

## 3. Restoration Feasibility Proven Live

- **Live Sandbox Restore (`scc_v4_wp30c_sandbox`):** `pg_restore --exit-on-error` exited **`0`** in `12,265.7 ms` with **zero stderr errors or warnings**.
- **Live Disposable PG `18.7` Restore:** Restored into ephemeral disposable DB (`exit code 0`, `248` tables verified), then dropped cleanly.
- **Exact Parity Verified:** `scc_v4_wp30c_sandbox` matches `supplier_contract_control` 1:1 across schemas, tables (`248`), columns (`4,945`), indexes (`873`), forced RLS (`240`), policies (`240`), triggers (`34`), `alembic_version` (`0001_v4_baseline`), `audit_logs` (`69`), and `correlation_links` (`0`).
