# WP-30C Stage B0 — Isolated Environment Verification & Baseline Fingerprints

**Work Package:** WP-30C — Stage B0: Backup and Sandbox Readiness  
**Authorization:** `GATE-30C-06B0 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Execution Timestamp (UTC):** `2026-12-30T20:26:30Z`

---

## 1. Verified Baseline Fingerprints Across All Environments

| Attribute | `supplier_contract_control` (Source — Untouched) | `scc_v4_wp30c_sandbox` (Provisioned Sandbox) | Disposable PG `18.7` (Verified & Dropped) | Ephemeral PG `16.16` Docker (`postgres:16-alpine`) |
|---|---|---|---|---|
| **Server Version** | `18.7` | `18.7` | `18.7` | `16.16` (`x86_64-pc-linux-musl`) |
| **Owner** | `postgres` | `postgres` | `postgres` | `postgres` |
| **Alembic Revision** | `['0001_v4_baseline']` | `['0001_v4_baseline']` | `['0001_v4_baseline']` | Ready for Stage B1 fresh/incremental test |
| **Schemas** | `['public']` | `['public']` | `['public']` | Ready (`pg_isready` exit `0`) |
| **Tables** | `248` | `248` | `248` | — |
| **Columns** | `4,945` | `4,945` | `4,945` | — |
| **Indexes** | `873` | `873` | `873` | — |
| **Forced RLS / Policies** | `240` / `240` | `240` / `240` | `240` / `240` | — |
| **Triggers** | `34` | `34` | `34` | — |
| **`public.audit_logs` rows** | `69` | `69` | `69` | — |
| **`public.correlation_links` rows** | `0` | `0` | `0` | — |
| **Lifecycle / Cleanup** | Preserved untouched | **Active & ready for Stage B1** | Dropped unconditionally | Container destroyed (`cleaned_up = True`) |

---

## 2. Shared Test Database Integrity Check

- `supplier_contract_control_test`: Verified `test_db_unchanged = True` (`0001_v4_baseline`, `248` tables, untouched).
