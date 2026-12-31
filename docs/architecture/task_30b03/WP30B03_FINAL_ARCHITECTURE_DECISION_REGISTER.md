# WP-30B-03 — Final Architecture Decision Register

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30B-03 — Final Security Design Approval & PostgreSQL 16 Verification Readiness  
**Status:** DESIGN & VERIFICATION ONLY (Implementation NOT Authorized)  
**Date:** 2026-12-30  
**Repositories Verified:**
- `Aneesha0503/supplier-contract-control` (`main`, `HEAD = d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9`, working tree clean of tracked modifications)
- `Aneesha0503/MockEnv_SCC` (`main`, `HEAD = 06527b9925ddd23e4b7183d73ef286069778f9eb`, verbatim reference)

---

## 1. Governing Architectural Direction

> **"One complete canonical V4 physical schema, matching `MockEnv_SCC` for the 13 shared domains and preserving all 8 SCC-owned domains and existing SCC functionality."**

> **Governing Security Principle:** *"Don't compromise the security of the platform to save implementation time, and don't unnecessarily redesign a canonical schema that already works."*

### Critical Governance Distinction
- **Design Approval ≠ Implementation Approval:** All decisions recorded as `DESIGN APPROVED` below establish the authoritative target blueprint for `WP-30C`. They do **NOT** authorize modifying SCC source code, ORM models, Alembic migrations, baseline SQL, live PostgreSQL databases, RLS policies, roles, privileges, or MockEnv SQL files.
- **Separate `WP-30C` Authorization Required:** Implementation may begin ONLY after all blocking preconditions in `WP30B03_FINAL_WP30C_PRECONDITION_REGISTER.md` (specifically live PostgreSQL 16 execution evidence for `GATE-30C-01` and `GATE-30C-03`) are closed and the Product Owner grants explicit `WP-30C` execution authorization.

---

## 2. Consolidated Architecture Decision Register

| Decision ID | Topic | Selected Decision | Design Status | Implementation Status | Authority & Evidence Reference |
|---|---|---|---|---|---|
| **ODD-01** | Canonical Tenant Context GUC | **Option A — Clean Single Cutover to `app.current_tenant_id`**. Retire `app.current_org_id`; update all SCC RLS policies, `set_tenant_context()`, middleware, and background workers in one coordinated `WP-30C` cutover. No permanent dual-GUC architecture. | **DESIGN APPROVED** | `NOT IMPLEMENTED` | Product Owner approval (WP-30B §2); `WP30B_V4_UNIFIED_PHYSICAL_SCHEMA_SPEC.md` |
| **ODD-02** | SCC-Owned Schema Namespace | **Option A — 8 Domain-Qualified PostgreSQL Schemas**: `integration`, `mapping`, `obligation`, `evidence`, `assurance`, `monitoring`, `configuration`, `analytics`. Combined with 13 MockEnv shared schemas = **21 domain schemas** total. | **DESIGN APPROVED** | `NOT IMPLEMENTED` | Product Owner approval (WP-30B §2); `WP30B_V4_UNIFIED_TABLE_CATALOG.csv` (228 tables) |
| **ODD-03** | Legacy Table Coexistence & Retirement | **Option A — Controlled Temporary Coexistence** during `WP-30C` waves. Legacy tables may only be retired after passing all 6 retirement gates (data migration, app deps, API/worker deps, business verification, RLS/grants, regression/rollback). | **DESIGN APPROVED** | `NOT IMPLEMENTED` | Product Owner approval (WP-30B §2); `WP30B_LEGACY_RETIREMENT_GATES.md` |
| **ODD-04** | Shared Physical Authority (`13` Domains) | **MockEnv_SCC V4 (`06527b9925ddd23e4b7183d73ef286069778f9eb`)** is the authoritative physical schema for all 13 shared enterprise domains (`149` canonical entities + `1` `public.sim_state` / `150` MockEnv tables). SCC adopts verbatim column names, types, precision, constraints, FKs, and indexes. | **DESIGN APPROVED** | `NOT IMPLEMENTED` | Product Owner approval (WP-30B §2); verified zero-diff against PG 18.7 (`WP30B01_RECONCILIATION_REPORT.md`) |
| **ODD-05** | 42 Generic-Envelope SCC Tables | Deepen all 42 generic-envelope SCC tables with explicit V4 typed columns while retaining additive extensibility (`metadata_json` / `payload_json` where canonical) in `WP-30C`. | **DESIGN APPROVED** | `NOT IMPLEMENTED` | `WP30B_GENERIC_ENVELOPE_DEEPENING_SPECS.md` |
| **ODD-06** | 7 Semantic Mismatches | Adopt the 7 canonical resolutions documented in WP-30B (including unified `contract.contract_lines`, `organisation.organisations`, `platform.tenants` root, and temporal authority resolution). | **DESIGN APPROVED** | `NOT IMPLEMENTED` | `WP30B_SEMANTIC_MISMATCH_RESOLUTIONS.md` |
| **ODD-07** | Protected Objects & Invariants | Retain `public.correlation_links` (zero destructive alterations), `public.audit_logs` (append-only trigger protected), and `public.alembic_version` (`postgres`-owned). Keep `R-01` and `R-03` formally `OPEN` until independent governance closure. | **DESIGN APPROVED (MANDATORY INVARIANT)** | `PRESERVED` | `PROJECT_STATUS.md`, `DECISION_REGISTER.md`, WP-30B §4 |
| **ODD-08** | Verbatim PostgreSQL 16 Verification of MockEnv `000`–`007` | Must execute all 8 MockEnv SQL files verbatim (`ON_ERROR_STOP=1`) on genuine disposable PostgreSQL 16 (`postgres:16-alpine` or authorized PG16 CI runner) and verify catalog parity against PG 18.7. Static analysis or PG18 results are **NOT** accepted as substitutes. | **DESIGN APPROVED (VERIFICATION REQUIRED)** | **OPEN / NOT VERIFIED** (`GATE-30C-01`, `GATE-30C-03`) | `WP30B03_POSTGRESQL_16_EXECUTION_READINESS.md` (Docker daemon offline locally) |
| **ODD-09** | Unified Baseline vs Incremental Migrations | Preserve single consolidated V4 baseline approach (`PO-07`) for fresh installations while enforcing controlled, verified cutover scripts for existing dev DBs (`supplier_contract_control`) only after explicit PO execution approval. | **DESIGN APPROVED** | `NOT IMPLEMENTED` | `PO-07` (`daba703`, hardened `0f2e7a8`) |
| **SEC-30B-01** | Tenant-Root Security (`platform.tenants`) | **Modified Option A (Hardened Least-Privilege)**: Preserve MockEnv's canonical `platform.tenants` physical definition and non-RLS convention. Revoke direct `SELECT` on `platform.tenants` (and blanket `platform` `ALTER DEFAULT PRIVILEGES`) from `scc_app`. Route authenticated tenant bootstrap exclusively through tightly scoped `SECURITY DEFINER` resolver functions owned by a **dedicated minimally privileged role (`scc_tenant_resolver_owner`)** — **NOT** the `postgres` superuser — with fixed `SET search_path = pg_catalog, platform`, schema-qualified object references, restricted `EXECUTE` grants, fail-closed error handling, and auditability. | **DESIGN APPROVED (FINAL)** | `NOT IMPLEMENTED` | Product Owner selection (WP-30B-03 §1); `WP30B03_TENANT_BOOTSTRAP_FINAL_SECURITY_DESIGN.md` |

---

## 3. Target Unified Physical Schema Summary (21 Domain Schemas, 228 Tables)

| Domain Group | Schemas | Canonical Entity / Table Count | Physical Authority | RLS Target |
|---|---|---|---|---|
| **13 Shared Enterprise Domains** | `platform`, `organisation`, `supplier`, `document`, `contract`, `commercial`, `procurement`, `quality`, `maintenance`, `finance`, `trade`, `risk`, `communication` | 149 shared tables (`+1` `public.sim_state` in MockEnv only; omitted from SCC production unless explicitly approved) | `MockEnv_SCC` (`06527b99`) | `148` `ENABLE + FORCE ROW LEVEL SECURITY`; `platform.tenants` protected via **Modified Option A** (no direct `scc_app` `SELECT`) |
| **8 SCC-Owned Domains** | `integration`, `mapping`, `obligation`, `evidence`, `assurance`, `monitoring`, `configuration`, `analytics` | 76 SCC-owned tables | SCC V4 Canonical Specification (WP-30B) | `100%` tenant-scoped tables `ENABLE + FORCE ROW LEVEL SECURITY` on `app.current_tenant_id` |
| **Protected `public` Objects** | `public` | 3 protected tables (`public.correlation_links`, `public.audit_logs`, `public.alembic_version`) | SCC Governance Invariants | `correlation_links` & `audit_logs` RLS-protected + append-only triggers; `alembic_version` `postgres`-owned |
| **Total Target Catalog** | **21 domain schemas + `public`** | **228 canonical tables** | Unified V4 Specification | Fail-closed `app.current_tenant_id` + Modified Option A tenant-root |

---

## 4. Explicit Deferred / Unchanged Governance Items

- **PO-02, PO-03, PO-04, PO-05:** Governance state unchanged during `WP-30B-03`.
- **R-01 (Worker Lease Fencing) & R-03 (Atomic Failed-Job/DLQ):** Remain formally `OPEN` pending independent risk governance closure; `WP-30C` must preserve all R-01/R-03 safeguards when migrating `integration.*` tables to `app.current_tenant_id`.
- **MockEnv_SCC SQL Files (`000`–`007`):** Untouched and immutable reference baseline.
