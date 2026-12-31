# WP-30C Stage C5B — PostgreSQL 16.16 & 18.7 Verification Report

**Work Package:** WP-30C — `GATE-30C-06C5B` (`DEF-C5-01` Remediation)  
**Date:** 2026-12-31  
**Dual-Engine Parity Verdict:** **`PASS` (`47/47` on PG 18.7 AND `47/47` on PG 16.16)**

---

## 1. Verified Database Engines

| Engine | Runtime Environment | Exact `SELECT version()` | Execution Role | `DEF-C5-01` (6 Files) | B1 TSEC + C5 Regression | Cleanup |
|---|---|---|---|---|---|---|
| **PostgreSQL 18.7** | Local `127.0.0.1:5432` (ephemeral DBs per test + `scc_v4_wp30c_sandbox` for B1/C5) | `PostgreSQL 18.7 on x86_64-windows` | `scc_app` (least-privilege `NOBYPASSRLS`) | **`23/23 PASSED`** (`194.68s`) | **`24/24 PASSED`** (`6.30s`) | Ephemeral DBs dropped in `finally:` |
| **PostgreSQL 16.16** | Disposable Docker container (`postgres:16-alpine`, Docker Engine `29.10.1`, port `55432`, `--rm`) | `PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit` | `scc_app` (least-privilege `NOBYPASSRLS`) | **`23/23 PASSED`** (`199.17s`) | **`24/24 PASSED`** (`5.90s`) | Container stopped & removed (`--rm`) |

---

## 2. Protected Databases & Objects Invariance Check (Post-Execution)

| Database | Alembic Revision | `public.correlation_links` | `public.audit_logs` | Status |
|---|---|---|---|---|
| `supplier_contract_control` | `['0001_v4_baseline']` | `0` rows (schema/grants untouched) | `69` rows (untouched) | **VERIFIED UNTOUCHED** |
| `supplier_contract_control_test` | `['0001_v4_baseline']` | `0` rows (schema/grants untouched) | `6` rows (untouched) | **VERIFIED UNTOUCHED** |
| `scc_v4_wp30c_sandbox` | `['0009_wp30c_c4_envelope_deepen']` | `0` rows (schema/grants untouched) | `224` rows (append-only verified) | **VERIFIED INTACT** |
