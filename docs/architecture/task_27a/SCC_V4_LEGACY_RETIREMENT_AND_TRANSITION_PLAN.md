# SCC Task 27A — Legacy Retirement & Strangler-Fig Transition Plan

**Document ID:** `SCC-27A-RET`
**Baseline Commit:** `c0e1108756bdd4a884f32ac02b56e7891fb59d21`
**Companion CSV:** [SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv](SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv) (`67` legacy tables classified)

---

## 1. Core Principle: Zero Blanket Deletion, Permanent Preservation of Protected Ledgers

SCC will transition from its current hybrid state (`67` legacy tables + `50` `v4_*` tables; `17` legacy routers + `5` V4 routers; `18` legacy UI pages + `/v4-command-center`) to a **single V4-native platform** using a controlled **Strangler-Fig transition**.

### Permanently Protected Tables (NEVER Drop, Rename, or Destructively Alter)
1. **`public.correlation_links` — `PRESERVE_PERMANENTLY_DO_NOT_MODIFY`:** Non-negotiable architectural invariant. Existing rows, schema, constraints, and references MUST remain intact permanently. V4 evidence structures (`0013` + future `WP-28A` evidence bundles) extend it additively.
2. **`public.audit_logs` — `PRESERVE_PERMANENTLY_APPEND_ONLY`:** Immutable enterprise compliance ledger shared by both legacy and V4 mutations.
3. **Immutable History Tables (`0009` extraction history, `0010` contract knowledge audit, `0012` source retrieval audit, `0013` correlation decisions, `0018` FX rate sets):** Retained permanently as canonical V4 audit/provenance ledgers.

---

## 2. Classification of the 67 Legacy Tables

From [SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv](SCC_V4_LEGACY_TO_V4_SCHEMA_CROSSWALK.csv):
- **`PRESERVE_PERMANENTLY_DO_NOT_MODIFY` (`1` table):** `correlation_links`.
- **`RETAIN_AS_CANONICAL_FOUNDATION` (`~28` tables):** Battle-tested tables that already satisfy V4 semantics with no replacement needed (e.g., `audit_logs`, `0009` extraction history tables, `0010` contract knowledge/amendment tables, `0012` durable ingestion queue tables, `0013` PostgreSQL correlation tables, `documents`).
- **`BRIDGE_THEN_RETIRE` (`~38` tables):** Legacy domain tables that overlap with `v4_*` equivalents (e.g., `suppliers` → `v4_suppliers`, `contract_rates` → `v4_contract_lines`/`v4_price_schedules`, `obligations` → `v4_obligations`, `invoices` → `v4_invoices`, `dispute_cases` → `v4_assurance_cases`, `assurance_checks` → `v4_evaluation_runs`/`v4_findings`).

---

## 3. Mandatory 6-Gate Retirement Protocol

No legacy table, FastAPI router, or React service file may be deprecated or removed until **all 6 gates** pass and are documented:

| Gate | Requirement | Verification Evidence |
|---|---|---|
| **Gate 1 — V4 Parity & Backfill** | Target V4 table(s) exist with full canonical columns, forced RLS, `db_privileges.py` classification, and verified idempotent backfill from legacy rows. | Disposable PG backfill + row-count & checksum parity test |
| **Gate 2 — Dual-Read / Cutover Parity** | V4 service/repository produces identical deterministic business outcomes (including `Decimal` totals and temporal authority) as the legacy path. | Automated shadow/parity pytest suite (`100%` pass) |
| **Gate 3 — Zero Active Consumers** | Zero backend services, background workers, or frontend React components read or write the legacy route/table. | Static grep + OpenAPI consumer check + Vitest suite |
| **Gate 4 — Deprecation Window** | Legacy HTTP routes return `Deprecation: true` + `Sunset` header for a full release window with `0` production/UAT hits. | Access log / telemetry verification |
| **Gate 5 — Archive & Restorable Backup** | Full `pg_dump -Fc` backup verified via `pg_restore --list` plus immutable cold-archive export of legacy rows. | Verified backup manifest |
| **Gate 6 — Explicit PO Sign-Off** | Written Product Owner approval specifically naming the legacy tables/routes to retire. | Recorded in `DECISION_REGISTER.md` |

---

## 4. Phased Retirement Sequence

1. **Wave 6 (`WP-27B` / `WP-27C`):** Retire `InMemoryEvaluationRepository` immediately (no legacy table dropped); add RBAC/SoD/`audit_logs` to all `/api/v1/v4/*` routes.
2. **Wave 8 (`WP-28C`):** Cut over all `17` legacy UI screens to `/api/v1/v4/*` clients; remove `goodsAssuranceApi.ts` mock fallback, `aiMockEngine.ts`, and static metrics in `EventMonitoringPage.tsx`.
3. **Wave 10 (`WP-29A`):** Freeze legacy write routes (`410 Gone` / read-only compatibility views) after Gates 1–4 pass; verify zero regressions across full backend + frontend + disposable PG suites.
4. **Wave 11 (`WP-29A` / Post-Gate 6):** Execute PO-approved retirement migration for `BRIDGE_THEN_RETIRE` tables only, preserving `correlation_links`, `audit_logs`, and all immutable provenance ledgers permanently.
