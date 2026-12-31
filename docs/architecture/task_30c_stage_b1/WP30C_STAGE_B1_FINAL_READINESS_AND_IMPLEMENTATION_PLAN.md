# WP-30C — Stage B1 Final Readiness Review & Developer Implementation Plan

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30C — Stage B1 (Waves 1–2): Migration Foundation & Modified Option A Tenant-Root Security  
**Review Status:** **`READY FOR GATE-30C-06B1 PRODUCT OWNER AUTHORIZATION`**  
**Mutations Performed in This Review:** **ZERO** (Zero code, ORM, migration, DDL, DB, role, privilege, or Git changes)  
**Date:** 2026-12-30  
**Baselines Verified:**
- `Aneesha0503/supplier-contract-control`: `main` @ `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9` (`0001_v4_baseline` frozen)
- `Aneesha0503/MockEnv_SCC`: `main` @ `06527b9925ddd23e4b7183d73ef286069778f9eb` (verbatim shared-domain authority)

---

## 1. Stage B0 Backup & Sandbox Evidence Validation

All Stage B0 deliverables (`docs/architecture/task_30c_stage_b0/`) are validated and **PASSED**:

| Check | Verified Evidence | Status |
|---|---|---|
| **Pre-clone sanitization (`supplier_contract_control`)** | All `248` tables (`56` non-empty) scanned read-only; `0` external prod URLs, `0` API keys/tokens, `0` real customer PII; `source_systems` (`1` row) is `MAXIMO-CMMS-LIVE` (`MOCK_FIXTURE`, `SIMULATED`, `config_metadata = '{}'`) | **VALIDATED** |
| **Fresh custom-format backup** | `backend/backups/scc_dev_pre_wp30c_stage_b0_20261230_202630.dump` (`1,551,061` B, SHA-256 `F17500872C38209F6BB70473942BA55E17C173F37515C91E88B2421820F63882`, `pg_dump` exit `0`, `pg_restore --list` exit `0` / `2,761` TOC entries) | **VALIDATED** |
| **Isolated sandbox (`scc_v4_wp30c_sandbox`)** | Provisioned on local PG `18.7` (`OWNER postgres`); `pg_restore --exit-on-error` exit `0` (`12.27s`); 1:1 fingerprint match (`248` tables, `4,945` cols, `873` indexes, `240` forced RLS, `34` triggers, `69` `audit_logs`, `0` `correlation_links`, `alembic_version = ['0001_v4_baseline']`) | **VALIDATED** |
| **Source DB protection** | `supplier_contract_control` unchanged (`True`), `supplier_contract_control_test` unchanged (`True`), `public.correlation_links` untouched | **VALIDATED** |
| **Disposable PG `16.16` & `18.7`** | Ephemeral PG `18.7` restore verified & dropped; ephemeral Docker `postgres:16-alpine` (`16.16`) verified healthy & destroyed (`cleaned_up = True`) | **VALIDATED** |

---

## 2. Exact `0002_wp30c_stage_b_tenant_root_security.py` Migration Plan

**File to create (ONLY after `GATE-30C-06B1` approval):**  
`backend/alembic/versions/0002_wp30c_stage_b_tenant_root_security.py`
- `revision = "0002_wp30c_stage_b_tenant_root_security"`
- `down_revision = "0001_v4_baseline"` *(preserves frozen `0001_v4_baseline` untouched per `PO-07-V4`)*

### Ordered `upgrade()` Operations (Transactional, Idempotent, PG 16 & PG 18 Compatible)

1. **Create `platform` schema & canonical MockEnv `platform.tenants` table** (exact MockEnv `001_platform_org_commercial.sql` physical definition — non-RLS root table preserved):
   - Columns: `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`, `tenant_key TEXT NOT NULL UNIQUE`, `name TEXT NOT NULL`, `status TEXT NOT NULL DEFAULT 'active'`, `default_currency CHAR(3) NOT NULL DEFAULT 'USD'`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
   - Backfill 1:1 from existing `public.organizations` (`id → id`, `code → tenant_key`, `name → name`, `'active' → status`) so existing `ORG-APEX-MFG` and `ORG-APEX-AERO` UUIDs map identically without breaking foreign keys.
2. **Create canonical tenant-context helper `public.app_current_tenant_id()`** (matching MockEnv `000_bootstrap.sql`, fail-closed returning `NULL` on unset/empty/malformed UUID):
   - `NULLIF(current_setting('app.current_tenant_id', true), '')::uuid` wrapped with `EXCEPTION WHEN invalid_text_representation THEN RETURN NULL;` so malformed strings fail closed safely (`TSEC-09`).
3. **Create dedicated minimally privileged owner role `scc_tenant_resolver_owner`** (idempotent `DO $$ IF NOT EXISTS ... END $$;`):
   - `NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS`.
   - Grant `USAGE ON SCHEMA platform` and `USAGE ON SCHEMA public` (for `public.users` during `ODD-03` coexistence until Wave 3 moves `users` to `platform.users`).
   - Grant **column-level `SELECT` ONLY** on `platform.tenants (id, tenant_key, name, status)` and `public.users (id, organization_id, email_norm, password_hash, role, is_active, locked_until, failed_login_count)` + a scoped read-only RLS policy `FOR SELECT TO scc_tenant_resolver_owner USING (true)` on `public.users` (zero `BYPASSRLS`, zero write privileges, zero access to any other table).
4. **Create the 3 narrowly scoped `SECURITY DEFINER` resolver functions** (all `OWNER TO scc_tenant_resolver_owner`, `STABLE`, `SET search_path = pg_catalog, platform, public`, explicit schema-qualified table refs, `REVOKE ALL FROM PUBLIC`, `GRANT EXECUTE TO scc_app`):
   - `platform.resolve_login_principal(p_email_norm TEXT)` → returns `(user_id, tenant_id, tenant_key, tenant_name, tenant_status, password_hash, role, is_active)` (`LIMIT 1`, `t.status = 'active'`).
   - `platform.resolve_tenant_for_authenticated_user(p_user_id UUID, p_claimed_tenant_id UUID)` → returns `(tenant_id, tenant_key, tenant_name, tenant_status, user_role)` (`LIMIT 1`, `u.id = p_user_id AND u.organization_id = p_claimed_tenant_id AND u.is_active = TRUE AND t.status = 'active'`).
   - `platform.resolve_tenant_for_platform_admin(p_actor_user_id UUID, p_target_tenant_id UUID)` → verifies `u.id = p_actor_user_id AND u.role = 'PLATFORM_ADMIN' AND u.is_active = TRUE` in DB before returning minimal `(tenant_id, tenant_key, tenant_name, tenant_status)` for `p_target_tenant_id` (`LIMIT 1`).
5. **Enforce Modified Option A privilege revocations (`SEC-30B-01`):**
   - `REVOKE ALL ON platform.tenants FROM PUBLIC, scc_app;`
   - `ALTER DEFAULT PRIVILEGES IN SCHEMA platform REVOKE ALL ON TABLES FROM scc_app;`
   - `GRANT USAGE ON SCHEMA platform TO scc_app;` (allows `EXECUTE` on `platform.resolve_*` without granting table access).
6. **Cut over all 240 existing forced RLS policies from `app.current_org_id` + `app.rls_bypass` → canonical `app.current_tenant_id` (`ODD-01` / `PO-03-V4`):**
   - Update policy expression across all 240 tenant-scoped tables to `organization_id = public.app_current_tenant_id()` (removing the `app.rls_bypass = 'on'` escape hatch completely!).
   - Preserve `public.correlation_links` (schema/constraints/rows untouched; only its RLS policy GUC expression aligns cleanly to `public.app_current_tenant_id()`) and preserve `public.audit_logs` (`trg_audit_logs_immutable` & 69 historical rows untouched).

### Ordered `downgrade()` Operations (Reversible Rollback)
1. Restore the 240 RLS policies back to `app.current_org_id` (+ `app.rls_bypass` compatibility).
2. Drop the 3 `platform.resolve_*` functions and the scoped `scc_tenant_resolver_owner` RLS policy on `public.users`.
3. Revoke grants from `scc_tenant_resolver_owner` (leave role drop optional/guarded if owned objects remain).
4. Drop `platform.tenants`, `platform` schema, and `public.app_current_tenant_id()`.
5. Verify `alembic_version` returns cleanly to `0001_v4_baseline` with zero data loss in `public.*`.

---

## 3. Complete `set_rls_bypass` (9 Files) & `app.current_org_id` (5 Files) Cutover Map

Live source inspection in this review proved that **5 of the 9 `set_rls_bypass` files are docstring-only comments (`NEVER calls set_rls_bypass`)**! Only **4 files** actually invoke or define `set_rls_bypass`:

| # | File Path | Exact Lines | Actual Usage | Exact Stage B1 Replacement |
|---:|---|---|---|---|
| 1 | `backend/app/core/database.py` | `L19-L26, L79-L80, L134, L153` | Defines `set_rls_org_context()` (`app.current_org_id`), `set_rls_bypass()`, pool checkin `RESET` | Switch `set_rls_org_context()` (and add alias `set_tenant_context()`) to `SELECT set_config('app.current_tenant_id', :tenant_id, true)`; pool checkin executes `RESET app.current_tenant_id`; remove `set_rls_bypass()` |
| 2 | `backend/app/api/v1/auth.py` | `L39, L56, L60, L64` | Pre-auth `User` lookup in rate-limit check & `POST /auth/login` | Call `SELECT * FROM platform.resolve_login_principal(:email_norm)`; on hit, bind `set_rls_org_context(db, row.tenant_id)` for audit/token ops |
| 3 | `backend/app/core/security.py` | `L322, L435, L463` | JWT tenant bind + `PLATFORM_ADMIN` dual-org `public.audit_logs` write | Verify JWT principal via `platform.resolve_tenant_for_authenticated_user(sub, org_id)`; for `PLATFORM_ADMIN` cross-tenant access, validate via `platform.resolve_tenant_for_platform_admin(actor_id, target_id)` and write home-org & target-org `public.audit_logs` rows using two scoped `SET LOCAL app.current_tenant_id` calls (zero bypass!) |
| 4 | `backend/app/seed.py` | `L19, L60, L64` | Local dev seed script | Remove `set_rls_bypass`; bind explicit per-tenant `set_rls_org_context(db, org_id)` when seeding each tenant |
| 5–9 | `backend/app/modules/assurance/{evidence_loader,result_repository}.py` & `services/{engine,evidence_loader,result_repository}.py` | Docstring L4–L6 only | **DOCSTRING ONLY** (`NEVER calls set_rls_bypass`) | **Zero runtime change needed** (already use `set_rls_org_context` exclusively!) |

**5 `app.current_org_id` Files to Cut Over to `app.current_tenant_id`:**
1. `backend/app/core/database.py` (`L20, L23, L79`)
2. `backend/app/api/v1/v4_contracts.py`
3. `backend/app/api/v1/v4_operations.py`
4. `backend/app/api/v1/v4_suppliers.py`
5. `backend/app/modules/integrations/orchestration/postgres_store.py` *(preserves R-01/R-03 lease fencing & `atomic_batch()` 100%!)*

**Also Update in Stage B1:**
- `backend/app/core/db_privileges.py` — Register Modified Option A rules (`platform.tenants` revoked from `scc_app`, `EXECUTE` on `platform.resolve_*` granted to `scc_app`).

---

## 4. Authentication Compatibility Matrix

| Flow / Endpoint | File | Stage B1 Behavior | Regression Risk |
|---|---|---|---|
| `POST /api/v1/auth/login` + rate limit | `auth.py:L39-L90` | Uses `platform.resolve_login_principal(email_norm)`; identical `HTTP 401 INVALID_CREDENTIALS` for bad email vs bad password; binds `SET LOCAL app.current_tenant_id` | Low — covered by `TSEC-01`–`TSEC-04` |
| JWT verification + `revoked_tokens` | `security.py:L300-L340` | After cryptographic JWT verify, calls `platform.resolve_tenant_for_authenticated_user(sub, org_id)` → binds `SET LOCAL app.current_tenant_id` → checks `revoked_tokens` under RLS | Low — covered by `TSEC-02`, `TSEC-05`, `TSEC-06` |
| `GET /api/v1/auth/me` | `auth.py:L181-L203` | Resolves tenant header via `platform.resolve_tenant_for_authenticated_user()` instead of direct `SELECT` on `platform.tenants` | Low — zero direct `platform.tenants` query |
| `GET /api/v1/admin/organizations` | `auth.py:L206-L260` | Non-admin returns own tenant via resolver; `PLATFORM_ADMIN` uses DB-verified admin resolver + immutable `public.audit_logs` record | Low — covered by `TSEC-12`, `TSEC-14` |
| `PLATFORM_ADMIN` cross-tenant targeting | `security.py:L420-L470` | Requires `X-Cross-Tenant-Reason >= 10` chars (`400` if missing); validates role + target via `platform.resolve_tenant_for_platform_admin()`; dual-org `public.audit_logs` writes via two scoped `SET LOCAL` calls | Low — covered by `TSEC-12` |
| Background workers (`R-01` / `R-03`) | `postgres_store.py` | Cuts over `app.current_org_id` → `app.current_tenant_id`; preserves `StaleWorkerLeaseError`, `clock_timestamp()`, `atomic_batch()`, `public.correlation_links` | Low — covered by `TSEC-11` + existing Task 23/23A/23B/23B-R tests |

---

## 5. `TSEC-01`–`TSEC-15` Execution Specification (`backend/tests/test_tenant_security_b1_tsec.py`)

New automated pytest suite executing against **both** `scc_v4_wp30c_sandbox` / disposable PG `18.7` **and** disposable Docker `postgres:16-alpine` (`16.16`) strictly under runtime role `scc_app`:
- **`TSEC-01`–`TSEC-06`:** Unauthenticated rejection (`401`), valid login/JWT resolution (`200` + `SHOW app.current_tenant_id`), invalid credentials byte-identical `401`, orphaned/suspended tenant fail-closed (`0` rows / `401`), multi-tenant explicit membership isolation, arbitrary `tenant_id` lookup rejection (`0` rows / `403`).
- **`TSEC-07`–`TSEC-11`:** Tenant A→B read (`0` rows) & write (`42501`) isolation, unset GUC fail-closed (`0` rows / `42501`), malformed/nonexistent UUID safe fail-closed, SQLAlchemy `pool_size=1` identical `pg_backend_pid()` reuse with `0` leaked rows, background worker per-job tenant context + R-01 fencing.
- **`TSEC-12`–`TSEC-15`:** `PLATFORM_ADMIN` reason guard (`400` → `200` + 2 `public.audit_logs` rows), `scc_tenant_resolver_owner` `rolsuper=false` / `rolbypassrls=false` + `pg_temp` shadow-table immunity + `PUBLIC` `EXECUTE` denied, direct `scc_app` `SELECT * FROM platform.tenants` raises `42501`, and zero `pg_default_acl` / role-membership escalation on new tables.

---

## 6. Rollback Plan, Acceptance Criteria & Estimated Wave Effort

### Rollback Plan
1. Run `alembic downgrade 0001_v4_baseline` on `scc_v4_wp30c_sandbox` and verify `0` diffs against the Stage B0 fingerprint (`248` tables, `240` forced RLS, `69` `audit_logs`, `0` `correlation_links`).
2. Full cold-restore fallback: drop/recreate `scc_v4_wp30c_sandbox` from verified `backend/backups/scc_dev_pre_wp30c_stage_b0_20261230_202630.dump` (`12.3s`).
3. `supplier_contract_control` and `supplier_contract_control_test` are never touched in Stage B1.

### Stage B1 Acceptance Criteria (All Must Pass)
1. `0002_wp30c_stage_b_tenant_root_security` upgrades cleanly and downgrades cleanly on **both** PG `16.16` and PG `18.7`.
2. **`15/15` `TSEC-01`–`TSEC-15`** pass on **both** PG `16.16` and PG `18.7`.
3. Existing auth, `PLATFORM_ADMIN`, and `R-01`/`R-03` regression suites pass `100%`.
4. `public.correlation_links` and `public.audit_logs` (`69` rows + `trg_audit_logs_immutable`) verified intact; `supplier_contract_control` & `supplier_contract_control_test` verified 100% unchanged.

### Estimated Implementation Effort by Wave
| Wave | Scope | Estimated Effort |
|---|---|---|
| **Stage B1 (Waves 1–2)** | `0002` migration + `db_privileges.py` + 4 `set_rls_bypass` files + 5 `app.current_org_id` files + `15` TSEC tests on PG 16 & 18 | **~1–1.5 sessions** |
| **Stage C1 (Wave 3)** | `0003` — 13 MockEnv shared schemas (149 tables) + data migration + parity verification | ~2 sessions |
| **Stage C2 (Wave 4)** | `0004` — 7 semantic mismatch migrations + regression | ~1 session |
| **Stage C3 (Wave 5)** | `0005` — 8 SCC-owned domain schemas (76 entities) + R-01/R-03 verification | ~1.5 sessions |
| **Stage C4 (Wave 6)** | `0006` — 42 generic-envelope deepenings | ~1.5 sessions |
| **Stage C5 (Wave 7)** | Full ORM (`15` files), router (`24` files), `organization_id` (`81` files), worker & UI alignment | ~2–3 sessions |
| **Stage C6 (Retirement)** | 6-gate assessment of `26` LEGACY REVIEW tables + dev DB promotion checkpoint | ~1 session |

---

## 7. Remaining Blockers & Explicit `GATE-30C-06B1` Approval Checklist

**Remaining Blocker:** **ONLY ONE** — explicit Product Owner authorization for **`GATE-30C-06B1`**. Zero technical blockers remain.

### Product Owner `GATE-30C-06B1` Sign-Off Checklist
- [ ] Authorize creating `backend/alembic/versions/0002_wp30c_stage_b_tenant_root_security.py` (`down_revision = "0001_v4_baseline"`).
- [ ] Authorize executing `0002` strictly against **`scc_v4_wp30c_sandbox`** (PG `18.7`) and ephemeral disposable **PG `16.16` / `18.7`** (keeping `supplier_contract_control`, `supplier_contract_control_test`, and production untouched).
- [ ] Authorize implementing Modified Option A (`scc_tenant_resolver_owner`, 3 `platform.resolve_*` functions, `platform.tenants` revocations) and updating `database.py`, `auth.py`, `security.py`, `seed.py`, `db_privileges.py`, `v4_{contracts,operations,suppliers}.py`, and `postgres_store.py`.
- [ ] Authorize creating and running `backend/tests/test_tenant_security_b1_tsec.py` (`TSEC-01`–`TSEC-15`) + R-01/R-03 regression on disposable PG `16.16` & `18.7`.
- [ ] Keep **Stage C** (`GATE-30C-06C`) and any `supplier_contract_control` migration locked for separate approval after Stage B1 completes.
