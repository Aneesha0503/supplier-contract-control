# WP-30C-00 — Staged Implementation Authorization Register (`GATE-30C-06`)

**Project:** Supplier Contract Control (SCC)  
**Work Package:** WP-30C-00 — Product Owner Governance Reconciliation & Controlled Implementation Authorization  
**Status:** **`STAGE A (WP-30C WAVE 0 READ-ONLY PREFLIGHT) APPROVED BY PRODUCT OWNER (2026-12-30); STAGE B & STAGE C REMAIN LOCKED`**  
**Date:** 2026-12-30

---

## 1. Staged Authorization Model (`GATE-30C-06`)

To prevent uncontrolled big-bang schema changes, `GATE-30C-06` is split into **three explicit authorization stages**. Approval of Stage A **never** authorizes Stage B or Stage C.

| Stage | Covered `WP-30C` Waves | Permitted Activities | Strictly Prohibited Activities | Entry Preconditions | Required Exit Evidence | Authorization Status |
|---|---|---|---|---|---|---|
| **Stage A** | **Wave 0** (Preflight & Readiness) | Read-only repo inspection; DB identity & non-prod verification; backup/restore readiness check; initial schema/migration/protected-object inventory; app & worker dependency map; producing `WP30C_IMPLEMENTATION_PREFLIGHT_REPORT.md` & `WP30C_MIGRATION_SEQUENCE_AND_ROLLBACK_PLAN.md`. | **ZERO** DDL, migrations, source code edits, ORM edits, DB writes, cloning, schema modifications on `scc_v4_wp30c_sandbox` / `supplier_contract_control` / `supplier_contract_control_test` / prod, RLS/privilege edits, or Git commits/pushes. | PO confirmation of `WP-30C-00` supersessions (`PO-03-V4`/`04-V4`/`05-V4`/`07-V4`) + explicit Stage A authorization (**MET 2026-12-30**). | Verified `WP30C_IMPLEMENTATION_PREFLIGHT_REPORT.md` + `WP30C_MIGRATION_SEQUENCE_AND_ROLLBACK_PLAN.md` + pre-clone sanitization/credential/isolation checklist. | **`APPROVED (2026-12-30) — NOT YET EXECUTED`** |
| **Stage B** | **Wave 1 & Wave 2** (Migration Foundation + Tenant-Root Security) | Create controlled incremental Alembic foundation on `0001_v4_baseline`; provision `scc_v4_wp30c_sandbox` + ephemeral PG16; implement Modified Option A (`scc_tenant_resolver_owner`, `platform.resolve_*`, `platform.tenants` privilege revocations, `app.current_tenant_id` GUC cutover, auth/security updates); execute `TSEC-01`–`TSEC-15`. | Do **NOT** touch `supplier_contract_control`, `supplier_contract_control_test`, or production; do **NOT** adopt Waves 3–7 or retire legacy tables. | Stage A complete & accepted + explicit PO Stage B authorization + target sandbox DB approved. | `15/15` `TSEC` tests passing on disposable PG 16 & 18; rollback demonstrated; `WP30C_TENANT_ROOT_SECURITY_IMPLEMENTATION_REPORT.md`. | **`LOCKED — SEPARATE PO APPROVAL REQUIRED`** |
| **Stage C** | **Waves 3, 4, 5, 6, 7 & Legacy Retirement** | Separate sub-checkpoints for:<br>• **C1 (Wave 3):** 13 shared MockEnv domains<br>• **C2 (Wave 4):** 7 semantic mismatches<br>• **C3 (Wave 5):** 8 SCC-owned domains (76 entities + R-01/R-03 verification)<br>• **C4 (Wave 6):** 42 generic-envelope deepenings<br>• **C5 (Wave 7):** Full app/API/worker/frontend alignment<br>• **C6:** 6-gate legacy retirement (`26` LEGACY REVIEW tables; `correlation_links` & `audit_logs` permanently excluded). | No production changes; no legacy table drop/rename without all 6 `ODD-03` gates passing; no unverified `integration.*` cutover while R-01/R-03 tests fail. | Stage B accepted + separate PO approval per Stage C sub-wave + dev DB checkpoint before touching `supplier_contract_control`. | Complete 12-deliverable `WP-30C` acceptance package, 100% PG 16/18 parity, full security + functional regression pass, rollback proof. | **`LOCKED — SEPARATE PO APPROVAL REQUIRED`** |

---

## 2. Explicit Product Owner Confirmation Template

To unlock **Stage A (Wave 0)** only while keeping Stage B and Stage C gated, the Product Owner may respond with:
> *"Approve WP-30C-00: Supersede PO-03, PO-04, PO-05, and PO-07 as documented; keep R-01 and R-03 formally OPEN with safeguards preserved; designate `scc_v4_wp30c_sandbox` (cloned from `supplier_contract_control`) + ephemeral `postgres:16-alpine` as the approved initial non-production target; authorize **Stage A (WP-30C Wave 0 read-only preflight)** only. Stage B and Stage C remain held for separate approval."*
