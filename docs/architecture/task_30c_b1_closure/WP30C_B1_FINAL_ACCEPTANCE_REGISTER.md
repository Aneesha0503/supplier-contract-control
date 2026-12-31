# WP-30C — Stage B1 Final Acceptance Register

**Work Package:** WP-30C — Stage B1 Security Closure Review  
**Stage B1 Security Closure Verdict:** **`ACCEPTED WITH MINOR DEFENSE-IN-DEPTH CONDITION (`0002b`)`**  
**Date:** 2026-12-30

---

## 1. Stage B1 Acceptance Matrix

| Acceptance Criterion | Required Standard | Verified Result | Status |
|---|---|---|---|
| Incremental migration `0002_wp30c_tenant_root_security` | `down_revision = 0001_v4_baseline`; `0001` untouched | Verified on PG `18.7` & PG `16.16` | **ACCEPTED** |
| Dedicated non-superuser owner `scc_tenant_resolver_owner` | `NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS` | Verified live (`13` column-level `SELECT` grants only; `0` table grants) | **ACCEPTED** |
| `platform.tenants` direct access revoked (`SEC-30B-01`) | `scc_app` `SELECT` raises `42501`; blanket `platform` default ACLs revoked | Verified live (`TSEC-14`, `TSEC-15`) | **ACCEPTED** |
| `SECURITY DEFINER` `search_path` contract | Contract: `pg_catalog, platform` | Currently `pg_catalog, platform, public` — proven **safe** (`0` non-superuser `CREATE` on `public`, `0` unqualified refs); tiny additive `0002b` proposed | **ACCEPTED WITH CONDITION (`0002b`)** |
| `app.current_tenant_id` cutover across 240 RLS policies | `0` remaining `app.current_org_id` or `app.rls_bypass` policies | `240` new / `0` old verified live | **ACCEPTED** |
| `TSEC-01`–`TSEC-15` + Auth/Admin/R-01/R-03 regressions | `100%` pass on PG `18.7` and PG `16.16` under `scc_app` | `18/18 PASS` on PG `18.7` & `18/18 PASS` on PG `16.16` | **ACCEPTED** |
| Rollback (`downgrade` → `re-upgrade`) | Reversible with zero data loss | Exit `0` on PG `18.7` & PG `16.16` (`69` `audit_logs` preserved) | **ACCEPTED** |
| Protected objects & source DBs | `correlation_links`, `audit_logs`, `supplier_contract_control`, `supplier_contract_control_test` untouched | Verified 100% intact | **ACCEPTED** |
| Risk governance (`R-01` & `R-03`) | Remain formally `OPEN` | Formally `OPEN`; safeguards verified intact | **ACCEPTED** |
