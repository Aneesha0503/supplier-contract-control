# WP-30C-00 — Target Environment Authorization Register

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30C-00 — Product Owner Governance Reconciliation & Controlled Implementation Authorization  
**Authorization Status:** **`STAGE A READ-ONLY PREFLIGHT APPROVED (2026-12-30); NO DATABASE AUTHORIZED FOR SCHEMA MODIFICATION OR CLONING YET`**  
**Date:** 2026-12-30

---

## 1. Strict Environment Rule (Confirmed by Product Owner 2026-12-30)

- **No changes** to `supplier_contract_control`, `supplier_contract_control_test`, or production are authorized.
- **Proposed `scc_v4_wp30c_sandbox` is NOT authorized for schema modification** by the Stage A confirmation.
- **Mandatory Pre-Clone Gate:** Before any database cloning may occur in a future authorized stage, Antigravity must verify:
  1. Data sanitization requirements,
  2. Access credentials and role separation,
  3. Access controls, and
  4. Complete isolation from production integrations.
- Stage B and Stage C require separate explicit Product Owner approvals.

---

## 2. Candidate Target Environments for Product Owner Selection

| Attribute | **Recommended Initial Target (Option 1): Newly Provisioned Disposable / Staging-Local PG Database** | **Existing Development Database (Option 2 — Deferred Until Post-Wave-1 Checkpoint)** |
|---|---|---|
| **Database Name** | `scc_v4_wp30c_sandbox` (freshly provisioned clone of `supplier_contract_control` at `0001_v4_baseline` + ephemeral `postgres:16-alpine` Docker disposable DBs for CI/parity) | `supplier_contract_control` |
| **PostgreSQL Version** | Dual-verified: local PostgreSQL `18.7` (`127.0.0.1:5432`) **AND** ephemeral Docker `postgres:16-alpine` (`16.16`) | Local PostgreSQL `18.7` (`127.0.0.1:5432`) |
| **Hosting Environment** | Local non-production workstation PostgreSQL instance + ephemeral local Docker container | Local non-production workstation PostgreSQL instance |
| **Database & Schema Ownership** | `postgres` (migration administrator); runtime role `scc_app` (`NOSUPERUSER NOBYPASSRLS`); dedicated resolver owner `scc_tenant_resolver_owner` (`NOLOGIN NOSUPERUSER NOBYPASSRLS`) | `postgres` (hardened in Task 13I); runtime role `scc_app` |
| **Access Credentials & Role Model** | Migration execution via `postgres` (DBA role); application/test execution strictly via least-privilege `scc_app` | Same (`postgres` for DDL, `scc_app` for runtime) |
| **Backup & Restoration Approach** | Cloned from verified `pg_dump -Fc` snapshot of `supplier_contract_control` (verified via `pg_restore --list`) before Wave 1; disposable DBs dropped/recreated cleanly per test cycle | Mandatory pre-migration `pg_dump -Fc` + `pg_restore --list` verification + separate PO approval checkpoint required before touching `supplier_contract_control` |
| **Existing Data Preservation** | Preserves cloned realistic SCC baseline data inside `scc_v4_wp30c_sandbox` to test data migration & reconciliation **with zero risk** to `supplier_contract_control` | All existing dev records, `public.audit_logs`, `public.correlation_links`, and `public.alembic_version` must be 100% preserved |
| **Current Authorization Status** | **`RECOMMENDED — AWAITING PO APPROVAL`** | **`NOT AUTHORIZED FOR INITIAL WAVES (HOLD FOR SEPARATE CHECKPOINT)`** |

---

## 3. Product Owner Selection Required

To authorize `WP-30C` execution, the Product Owner must explicitly confirm:
1. **For Stage A (Wave 0 — Read-Only Preflight):** Authorize **read-only inspection** of `supplier_contract_control` (metadata, table/column counts, protected objects, backup verification — **zero writes/DDL**).
2. **For Stage B (Wave 1 — Separate Approval):** Authorize provisioning and migrating **`scc_v4_wp30c_sandbox`** (cloned from `supplier_contract_control` via `pg_dump -Fc`) plus ephemeral `postgres:16-alpine` containers — keeping `supplier_contract_control` untouched until a later explicit checkpoint.
