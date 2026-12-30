# SCC Task 27B — Future Migration & Versioning Strategy

**Document ID:** `SCC-27B-FUT`
**Baseline Commit:** `f63fab93c7af879b149109c5a6cf942f026e2919`
**Recommended Strategy:** **OPTION C — One Consolidated Baseline Per Major V4 Release + Small Incremental Migrations Between Releases**

---

## 1. Evaluation of the Three Architectural Options

| Criterion | Option A: One Consolidated Baseline + Indefinite Incrementals | Option B: One Permanent Migration File Edited Repeatedly | **Option C (RECOMMENDED): Major-Release Baselines + Small Bounded Incrementals** |
|---|---|---|---|
| **Fresh Install Speed & Simplicity** | Fast initially, slows down again after 20+ future migrations | Fast, but broken for upgrades | **Always fast (`1` baseline + `0`–`5` incrementals)** |
| **Safe Existing-DB Upgrades** | Safe | **UNSAFE / BROKEN** — Alembic skips already-applied revision IDs, making live DB upgrades impossible without destructive rebuilds | **100% Safe** — standard Alembic forward upgrades inside a release, verified equivalence bridge at major release boundaries |
| **Ongoing Maintenance Burden** | Gradually grows back to 18+ files over time | Catastrophic operational risk | **Minimal** — active chain stays capped at `<= 5–8` files per major release |
| **Reproducibility & Auditability** | High | **FAILS** (mutable history destroys audit trail) | **High** — every migration file is immutable once merged; old baselines archived cleanly in Git + `alembic/archive/` |
| **Verdict** | Acceptable short-term, re-accumulates debt | **REJECTED (Hard Prohibition)** | **RECOMMENDED TARGET ARCHITECTURE** |

---

## 2. How Option C Operates Day-to-Day

```mermaid
flowchart LR
    B1["Major Release 4.0 Baseline<br/>0001_v4_baseline (117 tables)"] --> I2["0002_v4_commercial<br/>(WP-27D)"]
    I2 --> I3["0003_v4_procurement_quality_evidence<br/>(WP-28A)"]
    I3 --> I4["0004_v4_integration_governance<br/>(WP-28B)"]
    I4 --> I5["0005_v4_monitoring_analytics<br/>(WP-28D)"]
    I5 -.->|"Major Release 4.1 Re-Baseline<br/>(only when all envs >= 0005)"| B2["0001_v4_1_baseline<br/>(Single file for fresh installs)"]
```

### Operating Rules for Future Schema Changes
1. **Immutability Rule:** Once a migration file (baseline or incremental) is merged to `main` or applied to any shared environment, it is **NEVER edited**.
2. **Domain-Scoped Incrementals (No Micro-Migrations):** Bundle cohesive, PO-approved domain changes into a single reviewed incremental migration (e.g., `0002_v4_commercial` instead of 6 separate per-table migrations).
3. **Bounded Active Chain:** Keep `backend/alembic/versions/` small (`1` baseline + `<= 6` incrementals).
4. **Controlled Major-Release Re-Baselining:** Only at a major release boundary (e.g., `V4.0` → `V4.1`) AND only after all active environments reach the prior release head, archive the prior release's files under `backend/alembic/archive/<release>/` and cut a new single consolidated baseline verified by exact SHA-256 catalog equivalence.

---

## 3. Authoritative Database Version & Compatibility Tracking

Relying solely on `public.alembic_version` is necessary but not sufficient (an operator could manually stamp `alembic_version` without matching RLS or triggers). SCC will pair:
1. **`public.alembic_version`:** Standard Alembic revision pointer (owned by `postgres`, read/write restricted to DBA migration role).
2. **Expected Schema Contract Constant (`backend/app/core/schema_contract.py`):** Declares `EXPECTED_ALEMBIC_HEAD`, `EXPECTED_APP_TABLE_COUNT`, `EXPECTED_RLS_TABLE_COUNT`, `REQUIRED_FUNCTIONS`, and `REQUIRED_PROTECTED_TABLES = ("correlation_links", "audit_logs")`.
3. **Startup / Health Compatibility Verification:** Non-mutating readiness check (or CI/deploy pre-flight script under DBA role) verifying that the connected database satisfies the application's declared schema contract before serving traffic.
