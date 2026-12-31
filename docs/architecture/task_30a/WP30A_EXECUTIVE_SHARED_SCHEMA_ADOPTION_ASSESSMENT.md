# WP-30A — Executive Shared Schema Adoption Assessment

**Document ID:** `WP30A-EXEC`
**Assessment Date:** 2026-12-30
**Governance Mode:** Strictly READ-ONLY Assessment — ZERO source code, ORM, migration, baseline SQL, database, or Git commit/push mutations
**Final Verdict:** **`PASS WITH CONDITIONS`** *(Evidence is complete and sufficient to proceed to **WP-30B** [Unified V4 Physical Schema Specification & Open-Decision Resolution] and then **WP-30C** [Controlled Physical Adoption Implementation], subject to explicit Product Owner approval of the unresolved design decisions in `WP30A_OPEN_DESIGN_DECISIONS.md`.)*

---

## 1. Architectural Objective & Repository Baselines

**Approved Architectural Direction:** Build **one complete canonical V4 physical schema** in which **`MockEnv_SCC` V4** is the physical schema authority for all **13 shared enterprise domains (`149` entities)**, while **SCC** retains and integrates all **8 SCC-owned application domains (`76` entities)** and all existing SCC security, audit, extraction, deterministic assurance, and correlation functionality.

| Repository | Branch | Verified HEAD Commit | Working Tree Status | Primary Physical Schema Artifact |
|---|---|---|---|---|
| `Aneesha0503/MockEnv_SCC` | `main` | `06527b9925ddd23e4b7183d73ef286069778f9eb` (`2026-12-29 12:24:52 +0000`) | Clean (read-only clone) | `backend/migrations_v4/sql/000_bootstrap.sql` – `007_runtime_role_and_sim_state.sql` (`14` schemas, `150` tables = `149` shared + `public.v4_simulation_state`, `345` FKs, `148` `app_apply_tenant_rls` calls, `4` `app_make_append_only` calls) |
| `Aneesha0503/supplier-contract-control` | `main` | `d72ac22ddd7ba849a4fd7c3bc7a5bdffb20262d9` (`2026-12-30 18:50:55 +0000`) | Pre-existing untracked preserved (`backend/backups/`, `backend/alembic/schema/`, `SCC_TASK_18B_INDEPENDENT_REVIEW.md`); zero tracked changes | `backend/alembic/baseline/v4_baseline_schema.sql` (`1` schema `public`, `247` app tables + `alembic_version` = `248`, `598` FKs, `240` forced RLS / `0` unforced, verified live read-only on `supplier_contract_control` PG 18.7) |

*Verification Honesty Note:* **MockEnv_SCC's live PostgreSQL catalog is `NOT VERIFIED`** (no running MockEnv PostgreSQL instance locally); all MockEnv findings are verified directly from its executable SQL files `000`–`007`. SCC's schema is verified from both `v4_baseline_schema.sql` and live read-only queries against `supplier_contract_control`.

---

## 2. Exact Computed Shared-Domain Adoption Breakdown (`149` Entities)

From [WP30A_COMPLETE_SHARED_ENTITY_PHYSICAL_CROSSWALK.csv](WP30A_COMPLETE_SHARED_ENTITY_PHYSICAL_CROSSWALK.csv):

| WP-30A Adoption Classification | Exact Count | % of 149 | Operational Meaning |
|---|---:|---:|---|
| **`EXACT MATCH`** | **`0`** | `0.0%` | Zero exact physical matches today (schema namespace `13 schemas` vs `public` + `tenant_id` vs `organization_id`) |
| **`ADOPT WITH DIRECT ALIGNMENT`** | **`88`** | `59.1%` | Currently generic-envelope `v4_*` tables in SCC with minimal direct app dependencies — can adopt MockEnv's exact physical DDL directly |
| **`ADOPT WITH DATA/STRUCTURE MIGRATION`** | **`51`** | `34.2%` | Active SCC tables with real API, service, worker, and test dependencies requiring coordinated ORM/service/query migration |
| **`SEMANTIC DESIGN REVIEW REQUIRED`** | **`7`** | `4.7%` | Re-verified 7 semantic mismatches (`document_assets`, `document_classifications`, `service_entry_lines`, `inspections`, `warranty_claims`, `work_orders`, `risk_exposures`) |
| **`DEPENDENCY BLOCKED`** | **`3`** | `2.0%` | Root tenant/org anchors (`platform.tenants`, `organisation.organisations`, `organisation.sites`) referenced by `240` RLS policies & `598` FKs |
| **TOTAL SHARED ENTITIES** | **`149`** | **`100.0%`** | All `149` entities inventoried across all `13` shared domains |

---

## 3. Complete SCC Physical Table Classification (`248` Tables)

From [WP30A_COMPLETE_SCC_DATABASE_OBJECT_INVENTORY.csv](WP30A_COMPLETE_SCC_DATABASE_OBJECT_INVENTORY.csv):

| Classification | Count | Scope |
|---|---:|---|
| **`REPLACE`** | **`88`** | Generic-envelope shared-domain tables replaced cleanly with authoritative MockEnv physical DDL |
| **`ADOPT`** | **`51`** | Active shared-domain SCC tables aligned to MockEnv's exact schema, columns, types, constraints, and `tenant_id` |
| **`REDESIGN`** | **`49`** | `7` shared semantic-mismatch tables + `42` SCC-owned generic-envelope tables deepened with typed columns & FKs to the 13 shared schemas |
| **`PRESERVE`** | **`26`** | Core SCC-owned application tables (`0009` extraction history, `0010` contract knowledge, `0012` ingestion queue, `0013` PG correlation, `obligations`, `evidence_items`, `assurance_cases`, `approval_workflows`, etc.) |
| **`LEGACY REVIEW`** | **`26`** | Pre-V4 coexisting legacy tables — candidates for eventual retirement ONLY after full dependency migration (NOT approved for deletion) |
| **`MERGE`** | **`5`** | `v4_ref_*` lookup tables merged into authoritative MockEnv `platform`/`commercial` reference tables after parity verification |
| **`PROTECTED`** | **`3`** | **`public.correlation_links`** (NEVER drop/rename/truncate/alter), **`public.audit_logs`** (append-only ledger distinct from `platform.audit_events`), **`public.alembic_version`** (DBA-only) |
| **TOTAL** | **`248`** | **`247` application tables + `1` `alembic_version`** |

---

## 4. Key Architectural Findings & Readiness Verdict

1. **Blast Radius Is Manageable Because `88` Shared Tables Are Envelopes:** `141` of SCC's `247` tables have zero direct hardcoded repository/service/worker dependencies outside the dynamic `v4_domains.py` registry — meaning `59.1%` of the shared schema adoption (`88` tables) can adopt MockEnv's exact physical DDL cleanly with low refactoring risk.
2. **Real Refactoring Surface Is Precisely Bounded:**
   - Tenant GUC (`app.current_org_id` / `set_rls_org_context`): **`31` backend files / `194` occurrences** + `17` PL/pgSQL functions + `240` RLS policies.
   - Protected `public.correlation_links`: **`22` files / `156` occurrences** — remains permanently untouched in `public`.
   - Protected `public.audit_logs`: **`35` files / `176` occurrences** — structurally richer (`16` columns with `before_state`/`after_state`/`actor_role`/`module`/`outcome`) than MockEnv's `platform.audit_events` (`9` columns) and MUST NOT be replaced by `platform.audit_events`.
3. **Verdict — `PASS WITH CONDITIONS`:**
   - Evidence is **complete and sufficient to proceed to `WP-30B`** (Unified V4 Physical Schema Specification & PO Decision Resolution) and subsequently **`WP-30C`** (Controlled Physical Adoption Implementation).
   - **Mandatory Pre-Implementation Conditions:** Explicit Product Owner resolution of the `9` open design decisions in [WP30A_OPEN_DESIGN_DECISIONS.md](WP30A_OPEN_DESIGN_DECISIONS.md) (especially tenant transition strategy, `7` semantic mismatches, `public.audit_logs` vs `platform.audit_events`, and live disposable PG verification of MockEnv SQL `000`–`007`).
   - **Stopped per Section 13:** No implementation, migration, or Git commit/push has been performed.
