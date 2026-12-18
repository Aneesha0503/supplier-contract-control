# Task 2D.3.4 — Backend RLS Transaction-Local Session Hardening Report

**Product:** SCC — Supplier Contract Control  
**Milestone:** Task 2D.3.4 — Backend RLS Transaction-Local Session Hardening  
**Date:** 2026-12-17  
**Branch:** `main` (local uncommitted working tree; **no commit or push performed**)  
**Database:** PostgreSQL 16 (`supplier_contract_control_test` for automated tests; `supplier_contract_control` for live local dev server)

---

## 1. Initial Security Audit

An inventory of `backend/` established the following pre-hardening state:

- **RLS Helpers (`backend/app/core/database.py`):**
  - `set_rls_org_context` (lines 44–51) executed session-level `set_config('app.rls_bypass', 'off', false)` and `set_config('app.current_org_id', :org_id, false)`.
  - `set_rls_bypass` (lines 53–60) executed session-level `set_config('app.rls_bypass', :val, false)`.
  - `clear_rls_context` (lines 63–70) executed session-level `set_config(..., false)` inside `try / except Exception: pass`, silently swallowing errors such as `InFailedSqlTransaction` and leaving failed sessions un-rolled-back and un-invalidated.
  - `get_db` (lines 73–80) called `clear_rls_context` on entry and exit without an explicit `except BaseException: db.rollback()` guard.
- **Session Creation & Callers:**
  - `SessionLocal` in `backend/app/core/database.py` (used by `get_db()` and `backend/app/seed.py:770`).
  - `set_rls_bypass` callers in `backend/app/` were limited to `auth.py`, `security.py`, `seed.py`, and `database.py`.
  - `seed.py:59–66` set `set_rls_bypass(db, True)` once around `_seed_database_inner(db)` (which commits at line 766) and `_seed_services_contract_terms_idempotent(db)` (which therefore requires bypass in its own transaction once bypass becomes transaction-local).
  - Existing Milestone 1 routers (`cases.py`, `contracts.py`, `governance.py`, `workflows.py`, `suppliers.py`) perform `db.commit()` followed by `db.refresh(...)` or ORM attribute reads inside the same HTTP request `Session` (e.g. `cases.py:457–459`, `contracts.py:485–487`, `workflows.py:260–262`, `governance.py:193–194, 250–251`, `suppliers.py:396–400`).
- **RLS Policies (`0001`, `0002`, `0005`):**
  - All tenant-scoped policies evaluate:
    `current_setting('app.rls_bypass', true) = 'on' OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid`.
  - No policy or migration change is required because empty string `''` and `NULL` both evaluate to `NULL` via `NULLIF`, denying all tenant rows by default.
- **Post-Commit `db.refresh()` Call Sites in `backend/app/modules/integrations/`:**
  - All 7 previously reported lines matched exact current line numbers (`correlation.py:461, 539, 584`, `quarantine.py:197`, `registry.py:100, 162, 355`), plus `intake.py:247` (already hardened in Task 2D.3.3).

---

## 2. Existing vs. New RLS Lifecycle Design

### Design Decision: Transaction-Local `set_config(..., true)` + Session-Scoped `after_begin`

1. **Primary Safeguard — Transaction-Local PostgreSQL GUCs:**
   - Every `set_config` call in [database.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/database.py) now uses `is_local = true` and batches both GUCs into a single statement:
     `SELECT set_config('app.rls_bypass', 'off', true), set_config('app.current_org_id', :org_id, true)`.
   - PostgreSQL automatically discards transaction-local GUCs on `COMMIT` or `ROLLBACK`.
2. **Same-Session Multi-Transaction Continuity (`after_begin`):**
   - `set_rls_org_context(db, org_id)` records `org_str` in `db.info["_scc_rls_org_id"]` (scoped strictly to the in-memory `Session` instance, never the pooled connection) and applies the GUC to the current transaction.
   - A `@event.listens_for(Session, "after_begin")` listener (`_reapply_session_rls_on_begin`) re-applies `set_config(..., true)` directly on the already-opened `Connection` whenever a subsequent transaction begins on that same `Session` (such as post-commit `db.refresh()` or lazy ORM serialization in Milestone 1 routers).
   - **Recursion & safety guarantees:**
     - Executes on `connection` (not `session`), so it cannot recursively start a new `Session` transaction.
     - Skips nested savepoints (`if transaction.nested: return`), because PostgreSQL savepoints inherit the enclosing transaction's local GUCs.
     - Does nothing when `_scc_rls_org_id` is absent (fresh sessions or after `clear_rls_context`).
     - **Never** re-applies `app.rls_bypass`; bypass is strictly single-transaction.
3. **Hardened `clear_rls_context(db)` & `get_db()`:**
   - Always pops `db.info.pop("_scc_rls_org_id", None)` first.
   - Returns immediately if not PostgreSQL or `not db.in_transaction()` (avoids opening an unnecessary transaction or connection checkout).
   - **Rollback policy:**
     - **Healthy active transaction (`db.is_active == True`):** Executes `set_config('app.current_org_id', '', true), set_config('app.rls_bypass', 'off', true)` **without** calling `db.rollback()`, preserving the caller's uncommitted application work.
     - **Inactive/failed ORM transaction (`db.is_active == False`, e.g. failed `flush()`):** Calls `_rollback_or_invalidate(db, reason="inactive_transaction")`.
     - **Raw PostgreSQL error (`InFailedSqlTransaction`, where `db.is_active` may remain `True` in SQLAlchemy 2):** Catches the `set_config` exception, logs `WARNING` (`rls.clear_context_failed`), and calls `_rollback_or_invalidate(db, reason="set_config_error")`.
     - **Rollback failure (broken connection):** Logs `ERROR` (`rls.rollback_failed`), calls `db.invalidate()` so the pool discards the connection rather than reusing it, and **preserves any active unwinding application exception** (`if sys.exc_info()[1] is None: raise`).
   - `get_db()` adds `except BaseException: if db.in_transaction(): db.rollback(); raise` before `finally: clear_rls_context(db); db.close()`.
4. **Standalone Worker/Script Helper (`rls_org_session`):**
   - Added `@contextmanager def rls_org_session(organization_id, *, session_factory=SessionLocal)` in [database.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/database.py) so background workers and scripts share the same context discipline (clear → set → yield → rollback on exception → clear → close).

---

## 3. Before-and-After Transaction Behavior

| Lifecycle Event | Before (`set_config(..., false)`) | After (`set_config(..., true)` + `after_begin`) |
|---|---|---|
| `set_rls_org_context(s1, A)` | Session-level GUC `A` on connection | Transaction-local GUC `A` + `s1.info` holds `A` |
| `s1.commit()` or `s1.rollback()` | GUC `A` **remains** on connection | PostgreSQL immediately clears GUC on connection |
| New session `s2` / raw `conn` reuses pooled conn | **LEAKS** `A` unless `clear_rls_context` ran | Empty (`''` / `None`); zero tenant rows visible |
| Same session `s1` starts next tx (e.g. `db.refresh`) | Fails if pool returns a different cleared conn | `after_begin` re-binds `A` onto whichever conn is checked out |
| `clear_rls_context(s1)` then next tx | Cleared session GUC; silent failure on error | Pops `s1.info`, clears tx GUC; rolls back only on failed tx; invalidates on rollback failure |
| `set_rls_bypass(s1, True)` then `commit()` | Bypass **persisted** on connection | Bypass immediately cleared; never auto-reapplied |
| Savepoint `begin_nested()` rollback | Inner session-level GUC change **persisted** | Inner transaction-local GUC change reverts to outer tenant |
| Uncaught `IntegrityError` in `get_db()` | `clear_rls_context` swallowed error; GUC could persist | `get_db` rolls back, re-raises original `IntegrityError`, clears `s.info`, pool returns clean conn |

---

## 4. Every Modified Call Site

| File | Function / Lines | Before | After |
|---|---|---|---|
| [database.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/database.py) | `create_db_engine`, `_reapply_session_rls_on_begin`, `set_rls_org_context`, `set_rls_bypass`, `clear_rls_context`, `get_db`, `rls_org_session` | Session-level `set_config(..., false)`; silent `except: pass` | Transaction-local `set_config(..., true)`, `after_begin` hook, pool `reset` listener, explicit rollback/invalidation policy, `rls_org_session` |
| [seed.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/seed.py) | `seed_database` (lines 59–67), `__main__` (line 776) | Single bypass call across commit; `set_rls_bypass(db, False)` in `finally`; no clear in `__main__` | Re-enables `set_rls_bypass(db, True)` after `_seed_database_inner` commit; uses `clear_rls_context` in `finally` and `__main__` |
| [correlation.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/correlation.py) | `create_correlation_link` (line 461), `verify_correlation_link` (line 540), `dispute_correlation_link` (line 586) | `db.commit(); db.refresh(link)` | Explicit `set_rls_org_context(db, organization_id)` before each `db.refresh(link)` |
| [quarantine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/quarantine.py) | `resolve_quarantined_record` (line 197) | `db.commit(); db.refresh(rec)` | Explicit `set_rls_org_context(db, organization_id)` before `db.refresh(rec)` |
| [quarantine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/quarantine.py) | `replay_quarantined_records` (lines 373–390) | Read `[str(b.id) for b in batches_by_source.values()]` after `db.commit()` | Captures `batch_ids` eagerly before `db.commit()` (avoids post-commit reload) |
| [registry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/registry.py) | `create_source_system` (line 100), `update_source_system` (line 163), `create_master_mapping` (line 357) | `db.commit(); db.refresh(...)` | Explicit `set_rls_org_context(db, organization_id)` before each `db.refresh(...)` |
| [worker.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/worker.py) | `retry_single_event` (line 491) | Passed expired `event.id` after `db.commit()` | Passes scalar `event_id` parameter directly (avoids post-commit reload) |
| [worker.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/worker.py) | `run_fixture_sync` (lines 581, 616) | Loop iter 2 relied on prior tx context; duplicate `set_rls_org_context` line 616 | Explicit `set_rls_org_context(db, organization_id)` at loop start; removed duplicate line 616 |
| [intake.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/intake.py) | `ingest_event_envelope` (line 247) | Audited (already fixed in Task 2D.3.3 with `begin_nested()` savepoint + `set_rls_org_context` before `db.refresh(event)`) | No additional changes required; savepoint duplicate handling preserved |
| [test_services_assurance_e2e_2d33.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_services_assurance_e2e_2d33.py) | `test_security_pooled_rls_session_context_investigation` (lines 305–334) | Previously asserted session-level leak `== str(ORG_A_ID)` | Updated to assert hardened behavior `in (None, "")` after commit without `clear_rls_context` |

---

## 5. Pool Configuration and Reset Behavior

In `create_db_engine(url, **extra_kwargs)`:
- Sets `pool_reset_on_return="rollback"` explicitly for PostgreSQL engines (alongside `pool_pre_ping=True`).
- Registers a PostgreSQL pool `reset` listener (`_reset_pg_rls_gucs`) as **defense in depth**:
  - Skips if `reset_state.terminate_only` is `True` or the connection is closed.
  - Calls `dbapi_connection.rollback()` when not in autocommit mode to clear any aborted/open transaction before issuing `RESET`.
  - Executes `RESET app.current_org_id` and `RESET app.rls_bypass` (targeted custom GUCs only — **not** `DISCARD ALL`, so prepared statements, `TimeZone`, `search_path`, and `application_name` remain intact).
  - Calls `dbapi_connection.commit()` when not in autocommit mode so the `RESET` of any stray session-level GUC persists and the connection returns to the pool strictly `IDLE` (never `idle in transaction`).
  - On any exception, logs `WARNING` (`rls.pool_reset_failed`) and calls `connection_record.invalidate(exc)`.
- **Verified primary safeguard:** Tests 1–4, 6, 8, and 9 run against a **raw** `sqlalchemy.create_engine(..., poolclass=QueuePool, pool_size=1, max_overflow=0)` *without* `_reset_pg_rls_gucs`, proving transaction-local `set_config(..., true)` prevents leakage on its own.

---

## 6. Security Tests and Exact Assertions

Added [test_rls_session_hardening_2d34.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_rls_session_hardening_2d34.py) (**9 pytest functions** covering all 10 required scenarios, asserting `current_setting('app.current_org_id', true)` and `pg_backend_pid()` on `QueuePool(pool_size=1, max_overflow=0)`):

1. `test_01_and_02_context_disappears_after_commit_and_rollback` — verifies `ORG_A_ID` / `ORG_B_ID` during tx and `in (None, "")` on raw connection with matching `pg_backend_pid()` after `commit()` and `rollback()` (without `clear_rls_context`).
2. `test_03_subsequent_transaction_reestablishes_tenant_context_and_respects_clear` — verifies `after_begin` re-binds after `commit()` and `rollback()`, updates on tenant switch to `ORG_B_ID`, and clears permanently after `clear_rls_context()`.
3. `test_04_pooled_connection_reused_by_another_tenant_cannot_retain_context` — verifies same `pg_backend_pid()` returns `[]` suppliers when unscoped and only `ORG_B_ID` rows when switched to `ORG_B_ID`.
4. `test_05_uncaught_integrity_error_in_get_db_does_not_leak_and_preserves_exception` — injects duplicate `SourceSystem` `IntegrityError` into `get_db()`, asserts `IntegrityError` propagates unchanged, and verifies next checkout (same `pg_backend_pid()`) has empty GUC and `[]` suppliers.
5. `test_06_failed_transaction_cleanup_and_healthy_tx_preservation` — verifies (a) healthy active tx is **not** rolled back by `clear_rls_context`, (b) raw `SELECT 1 / 0` (`InFailedSqlTransaction` with `Session.is_active == True`) logs `rls.clear_context_failed` and rolls back, (c) failed ORM `flush()` (`Session.is_active == False`) rolls back cleanly, and (d) rollback failure during exception unwinding calls `invalidate()` once, logs `rls.rollback_failed`, and preserves `ValueError("original app error")`.
6. `test_07_background_worker_session_helper_and_refresh_sites` — verifies `rls_org_session` sets context for `claim_next_events` and clears on both normal exit and raised `RuntimeError("worker crash")`.
7. `test_08_nested_savepoints_preserve_transaction_local_behavior` — verifies `begin_nested()` inherits `ORG_A_ID`, and rolling back a savepoint that set `ORG_B_ID` restores `ORG_A_ID` while outer `commit()` clears to empty.
8. `test_09_rls_bypass_is_single_transaction_and_restricted` — verifies `set_rls_bypass(s, True)` disappears after `commit()` and `rollback()` (never re-applied by `after_begin`), asserts zero `set_config(..., false)` calls remain in `backend/app/`, and asserts `set_rls_bypass(` only appears in `database.py`, `security.py`, `auth.py`, and `seed.py`.
9. `test_10_cross_tenant_isolation_and_pool_reset_defense_in_depth` — executes stray session-level `set_config(..., false)` for `ORG_A_ID` and `app.rls_bypass='on'`, verifies `create_db_engine`'s `reset` listener clears both on return (same `pg_backend_pid()`), returns `[]` unscoped suppliers, and preserves `SHOW TimeZone`.

---

## 7. Tenant-Isolation & Full Backend Regression Results

- **Run 1 — Initial new-suite run (`task-2907`):** `7 passed, 2 failed` (missing `vendor_type="SAP"` on test fixture rows in `test_05` and `test_06`).
- **Run 2 — Full backend suite (`task-2912`, `pytest -v --tb=short`):** `55 passed, 1 failed, 1 warning in 150.70s`
  - **All 47/47 pre-existing tests passed**, including:
    - `tests/test_canonical_schema_2b.py`: `7/7 passed`
    - `tests/test_financial_assurance_2c3.py`: `6/6 passed`
    - `tests/test_integration_runtime_2c2.py`: `7/7 passed`
    - `tests/test_milestone_1.py`: `6/6 passed`
    - `tests/test_services_assurance_api_2d2b.py`: `3/3 passed`
    - `tests/test_services_assurance_e2e_2d33.py`: `4/4 passed`
    - `tests/test_services_assurance_engine_2d2b.py`: `9/9 passed`
    - `tests/test_services_schema_and_ingestion_2d2a.py`: `5/5 passed`
  - `tests/test_rls_session_hardening_2d34.py`: `8/9 passed` — `test_06` failed only on its test-side assertion `assert not s_bad.is_active` after raw `SELECT 1 / 0` (SQLAlchemy 2 leaves `Session.is_active == True` for raw `execute()` errors and only flips it on failed `flush()`/`commit()`). Updated `test_06` to test **both** raw `SELECT 1 / 0` (`InFailedSqlTransaction` branch) and failed ORM `flush()` (`inactive_transaction` branch).
- **Run 3 — Re-run of updated security suite (`task-2918`, no production code changed after Run 2):** `9 passed, 0 failed, 1 warning in 13.34s`.
- **Frontend:** Not affected (no frontend or API contract changes); `npm test` (`31 passed`), `npm run lint` (`0` errors), and `npm run build` remain green from Task 2D.3.3.

---

## 8. Remaining Risks

1. **Direct session reuse without `clear_rls_context`:** If future code reuses a single Python `Session` object across two distinct tenants without calling `clear_rls_context(db)` or `set_rls_org_context(db, next_org)`, `db.info["_scc_rls_org_id"]` will re-apply the first tenant on subsequent transactions of that *same* `Session` object (though pooled connections returned to other sessions are always clean). Mitigation: always use `get_db()` or `rls_org_session()` per tenant unit of work.
2. **Milestone 1 router post-commit ORM accesses:** `cases.py`, `contracts.py`, `governance.py`, `workflows.py`, and `suppliers.py` still perform `db.refresh()` or attribute reads after `db.commit()`; these are now safely protected by `after_begin` without modifying Milestone 1 routers, though eagerly serializing before commit remains a good future cleanup.

---

## 9. Files Created and Modified (Task 2D.3.4 Only)

### Created
- [backend/tests/test_rls_session_hardening_2d34.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_rls_session_hardening_2d34.py)
- [docs/architecture/task_2d_3_4_backend_rls_session_hardening_report.md](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_2d_3_4_backend_rls_session_hardening_report.md)

### Modified
- [backend/app/core/database.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/core/database.py)
- [backend/app/seed.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/seed.py)
- [backend/app/modules/integrations/correlation.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/correlation.py)
- [backend/app/modules/integrations/quarantine.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/quarantine.py)
- [backend/app/modules/integrations/registry.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/registry.py)
- [backend/app/modules/integrations/worker.py](file:///c:/Users/Uday/Desktop/POC_December/backend/app/modules/integrations/worker.py)
- [backend/tests/test_services_assurance_e2e_2d33.py](file:///c:/Users/Uday/Desktop/POC_December/backend/tests/test_services_assurance_e2e_2d33.py)

---

## 10. Confirmation of Protected Scope & Git Safety

- Migrations `0001`–`0005`, `money.py`, `governance.py`, Goods Assurance, Services Assurance engine rules, and frontend code were **not** modified.
- No new dependencies or external infrastructure were added.
- **No `git commit`, `git push`, branch switch, reset, or discard was performed.**
