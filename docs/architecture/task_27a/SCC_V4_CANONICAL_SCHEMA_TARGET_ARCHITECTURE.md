# SCC Task 27A — V4 Canonical Schema Target Architecture

**Document ID:** `SCC-27A-SCH`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Database Baseline:** `supplier_contract_control` at `0018_v4_global_auto_eam_trade` (`118` public tables, `110` RLS policies / `0` unforced, `31` triggers, `468` FKs)
**Companion CSVs:** [SCC_V4_SCHEMA_GAP_REGISTER.csv](SCC_V4_SCHEMA_GAP_REGISTER.csv), [SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv](SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv)

---

## 1. Core Architectural Principle: Single Canonical V4 Schema

SCC's target database architecture is **one unified, multi-tenant, temporal, evidence-backed PostgreSQL schema** aligned to **SCC Canonical Data Schema v4.0**. Today's hybrid state (`67` legacy tables + `50` `v4_*` tables) is an intentional, safe transitional bridge — **not** the end state.

### Non-Negotiable Database Invariants
1. **Permanent Preservation of `public.correlation_links`:** `correlation_links` and all existing rows MUST NEVER be dropped, renamed, truncated, or structurally altered. All V4 evidence and correlation structures extend it additively.
2. **Tenant Isolation & Forced RLS:** Every tenant-scoped table MUST carry a non-null tenant key, composite tenant-safe foreign keys, `ENABLE ROW LEVEL SECURITY`, and `FORCE ROW LEVEL SECURITY` failing closed when `app.current_tenant_id` is unset.
3. **Least-Privilege Runtime Role (`scc_app`):** Managed exclusively via `backend/app/core/db_privileges.py` and Alembic migrations. `postgres` owns all tables/sequences/functions; `scc_app` receives only classified least-privilege grants (`READ_WRITE`, `APPEND_ONLY`, `READ_ONLY`), never `TRUNCATE` or `DDL`.
4. **Immutable Append-Only Ledgers:** Audit logs (`audit_logs`), extraction history (`0009`), contract knowledge audit (`0010`), source retrieval audit (`0012`), correlation decisions (`0013`), and future V4 evidence attestations MUST enforce PostgreSQL `BEFORE UPDATE OR DELETE` immutability triggers.
5. **Financial Determinism:** All monetary amounts, unit prices, quantities, FX rates, and percentages MUST use exact `NUMERIC` / `Decimal` — never floating-point `FLOAT`/`DOUBLE PRECISION`.

---

## 2. Resolution of the Four High-Impact Schema Decisions

### 2.1 Tenant & Organization Unification (`PO-03`)
- **Current State:** Legacy `0001`–`0013` tables use `organization_id` referencing `organizations(id)`. Wave 1 (`0014`) added `v4_tenants` and `v4_legal_entities` while continuing to enforce RLS on `organization_id`.
- **Target Architecture:** Adopt a **1:1 deterministic mapping** where `v4_tenants.id == organizations.id` for existing tenants, with `v4_legal_entities` representing subsidiary legal entities beneath the tenant root. All RLS policies standardize on `current_setting('app.current_tenant_id', true)::uuid`, eliminating dual-key ambiguity without rewriting legacy FKs.
- **Gate:** Requires formal Product Owner sign-off on `PO-03` before authoring Migration `0019+`.

### 2.2 Contract Pricing & Unified `v4_contract_lines` (`PO-04`)
- **Current State:** Legacy `contract_rates` and `contract_pricing_tiers` coexist with Wave 2 `v4_contract_lines` and `v4_price_schedules`. Task 16B temporal resolution reads legacy `contract_versions` + `contract_amendments` + `contract_rates`.
- **Target Architecture:** Establish `v4_contract_lines` + `v4_price_schedules` as the single canonical pricing authority, linked by `(organization_id, contract_version_id)` so every executed amendment produces an immutable versioned price snapshot. Legacy `contract_rates` transitions to a read-only compatibility projection during cutover, then retires under the 6-gate protocol.
- **Gate:** Requires formal Product Owner sign-off on `PO-04`.

### 2.3 Integration & Deletion Tombstones (`D11`)
- **Current State:** `0012_ingestion_orchestration` handles pull-based sync jobs, leases, heartbeats, idempotency receipts, and DLQ atomically. However, source-system soft/hard deletes are not represented as canonical tombstones.
- **Target Architecture:** Add `v4_webhook_endpoints`, `v4_webhook_deliveries`, and `v4_source_deletion_tombstones` (append-only) in Migration `0021` (`WP-28B`), preserving historical evidence integrity even when an upstream ERP/DMS record is deleted.

### 2.4 Retention Policies & Legal Holds (`D12`)
- **Current State:** `platform.retention_policies`, `platform.legal_holds`, and `evidence.evidence_retention_locks` are `BLOCKED`.
- **Target Architecture:** Implement policy-driven retention schedules and immutable legal-hold overrides (`v4_retention_policies`, `v4_legal_holds`) that block purge jobs whenever an active assurance case, dispute, or regulatory hold references a document or evidence bundle.

---

## 3. Target Migration Sequence Beyond `0018` (Proposed — None Authored Yet)

No migrations were created or modified in Task 27A. Subject to PO approvals:

| Proposed Revision | Work Package | Prerequisite Gate | Scope |
|---|---|---|---|
| *(None — Zero Migration)* | `WP-27B` | None (Immediate) | V4 API RBAC, SoD, and `audit_logs` hardening on existing `0014`–`0018` tables |
| *(None — Zero Migration)* | `WP-27C` | None (Immediate) | Cutover `supplier_assurance_eval.py` off `InMemoryEvaluationRepository` onto existing `0017` `v4_evaluation_runs`/`v4_findings` |
| `0019_v4_commercial_domain` | `WP-27D` | `PO-03`, `PO-04` | `commercial` domain (6 core entities: escalations, volume rebates, tooling amortization, penalties, surcharges) |
| `0020_v4_procurement_quality_evidence` | `WP-28A` | `PO-04` | `procurement` bridge (`contract_line_id` + 5 entities), `quality` (5 entities), `evidence` bundles/assessments (5 entities, reading `correlation_links` non-destructively), `identity_merge_events` |
| `0021_v4_integration_webhooks_tombstones` | `WP-28B` | `D11`, `D12` | Webhooks, deletion tombstones, retention policies, legal holds, obligation lifecycle extensions |
| `0022_v4_analytics_monitoring_config` | `WP-28D` | `PO-03` | Remaining `obligation`, `monitoring`, `configuration`, and `analytics` entities |
| `0023+` *(Phase 2C)* | `WP-29B` | `PO-05` | Deferred `29` Global Automotive entities (`trade`, `risk`, `supplier`, `commercial`, `quality`) |

---

## 4. Physical Naming & Compatibility Strategy

- **Short-to-Medium Term (Waves 6–10):** Keep the `v4_*` physical table prefix for all newly added tables to guarantee zero collision with the `67` legacy tables and zero downtime during strangler-fig cutover.
- **Long Term (Post-Retirement Wave 12):** After each legacy table passes all 6 retirement gates, expose canonical unprefixed PostgreSQL views (or controlled rename migrations in a dedicated maintenance window) — **except `correlation_links` and `audit_logs`, which retain their exact physical names permanently.**
