# WP-30C Stage A — Proposed Staged Implementation Sequence

**Status:** **PROPOSAL FOR FUTURE PRODUCT OWNER CONSIDERATION ONLY** (Stage B and Stage C remain **LOCKED** pending separate explicit approvals)

---

## 1. Controlled Incremental Wave Plan (`PO-07-V4` Compliant)

| Stage / Wave | Alembic Revision(s) | Scope | Target DB(s) | Mandatory Exit Criteria | Approval Gate |
|---|---|---|---|---|---|
| **Stage A (Wave 0)** | None (read-only) | Preflight, baseline, DB/backup/protected-object/dependency audit | Read-only `supplier_contract_control` | 9 `WP30C_STAGE_A_*` reports complete | **`GATE-30C-06A` (DONE)** |
| **Pre-Stage-B Gate** | None | Fresh `pg_dump -Fc` + `pg_restore --list` of `supplier_contract_control`; verify data sanitization, sandbox credentials, access controls, and prod-integration isolation | Snapshot only | Written pre-clone verification sign-off | **Required before Stage B** |
| **Stage B (Waves 1–2)** | `0002_wp30c_stage_b_tenant_root_security` | Provision approved `scc_v4_wp30c_sandbox` (+ ephemeral PG16); create `platform` schema + MockEnv `platform.tenants` + 1:1 `public.organizations` map; create `scc_tenant_resolver_owner` + `platform.resolve_*`; revoke `scc_app` `SELECT` on `platform.tenants`; cut over `app.current_tenant_id` (`ODD-01`) + migrate all `9` `set_rls_bypass` call sites | `scc_v4_wp30c_sandbox` + ephemeral PG16 ONLY (`supplier_contract_control` untouched) | `15/15` `TSEC-01`–`TSEC-15` pass on PG16 & PG18; `/auth/me`, `/admin/organizations`, `PLATFORM_ADMIN` dual-org audit pass; verified `downgrade()` | **`GATE-30C-06B` (SEPARATE PO APPROVAL)** |
| **Stage C1 (Wave 3)** | `0003_wp30c_stage_c1_shared_domains` | Create all 13 MockEnv shared schemas (`149` tables, exact columns/types/PKs/FKs/indexes/RLS/triggers); migrate existing SCC data; preserve `ODD-03` coexistence | Sandbox + ephemeral PG16 | 100% object-level parity vs. MockEnv (`0` unexpected diffs) + data reconciliation | **`GATE-30C-06C1` (SEPARATE PO APPROVAL)** |
| **Stage C2 (Wave 4)** | `0004_wp30c_stage_c2_semantic_migrations` | Implement all 7 approved semantic resolutions (document assets/versions, classifications/runs, service entry lines, quality inspections, warranty claims, maintenance work orders, risk exposures) | Sandbox + ephemeral PG16 | Zero record loss; temporal/historical semantics & regression tests pass | **`GATE-30C-06C2`** |
| **Stage C3 (Wave 5)** | `0005_wp30c_stage_c3_scc_owned_domains` | Create 8 SCC-owned schemas (`76` canonical entities); preserve `public.correlation_links` & `public.audit_logs`; migrate `integration.*` with full R-01/R-03 + `TSEC-11` verification | Sandbox + ephemeral PG16 | All 76 entities verified; all R-01/R-03 + `TSEC-11` tests pass | **`GATE-30C-06C3`** |
| **Stage C4 (Wave 6)** | `0006_wp30c_stage_c4_envelope_deepening` | Deepen all 42 generic-envelope tables with approved WP-30B typed columns, constraints, indexes & JSON backfill | Sandbox + ephemeral PG16 | 42/42 tables deepened & reconciled; zero envelope data lost | **`GATE-30C-06C4`** |
| **Stage C5 (Wave 7)** | App/ORM/API/Worker/UI alignment | Align `15` ORM model files, `24` routers, `81` `organization_id` files, workers, frontend, and `42` test suites to canonical 21-domain schema | Sandbox + ephemeral PG16 | Full backend + frontend + E2E C01 + PG16/18 regression pass | **`GATE-30C-06C5`** |
| **Stage C6 (Retirement & Dev Promotion)** | `0007_wp30c_stage_c6_legacy_retirement` | Assess `26` LEGACY REVIEW tables against all 6 `ODD-03` gates (`correlation_links` & `audit_logs` permanently excluded); separate PO checkpoint before promoting to `supplier_contract_control` | Sandbox first; dev DB only after explicit checkpoint | 6/6 retirement gates evidenced + rollback proof | **`GATE-30C-06C6`** |
