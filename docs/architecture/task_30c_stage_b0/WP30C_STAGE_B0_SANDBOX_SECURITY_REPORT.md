# WP-30C Stage B0 — Sandbox Security, Credentials & Isolation Report

**Work Package:** WP-30C — Stage B0: Backup and Sandbox Readiness  
**Authorization:** `GATE-30C-06B0 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Security & Isolation Status:** **`VERIFIED — ISOLATED NON-PRODUCTION SANDBOX READY`**

---

## 1. Sandbox Role & Ownership Verification

| Role | Attributes | Role in `scc_v4_wp30c_sandbox` | Verified |
|---|---|---|---|
| `postgres` | `SUPERUSER` (DBA) | Database & table owner (`owner = postgres`) | `Verified by live inspection` |
| `scc_app` | `LOGIN NOSUPERUSER NOINHERIT NOCREATEDB NOCREATEROLE NOBYPASSRLS` | Least-privilege runtime & TSEC test role | `Verified by live inspection` |
| `scc_tenant_resolver_owner` | Reserved for Stage B1 | **NOT created in Stage B0** (strictly deferred to Stage B1) | `Verified by live inspection` |

---

## 2. Isolation & Non-Mutation Proofs

- **`supplier_contract_control` unchanged:** Before/after fingerprints are 100% identical (`source_dev_unchanged = True`).
- **`supplier_contract_control_test` unchanged:** Before/after fingerprints are 100% identical (`test_db_unchanged = True`).
- **Production isolation:** Strictly local `127.0.0.1:5432` (PG `18.7`) and ephemeral local Docker `127.0.0.1:55432` (`postgres:16-alpine` `16.16`). Zero production DBs, zero live external connectors, zero external LLM calls.
- **`public.correlation_links` preserved:** Untouched in `supplier_contract_control` and identically restored (`0` rows, `18` cols, `postgres`-owned, forced RLS) in `scc_v4_wp30c_sandbox`.
- **Prohibited operations:** Zero migrations, zero DDL, zero source/ORM edits, zero RLS/privilege changes, and zero Git commits/pushes.
