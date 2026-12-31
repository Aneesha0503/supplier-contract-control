# WP-30B-02 — PostgreSQL 16 / 18 Catalog Parity Assessment (`GATE-30C-03`)

**Document ID:** `WP30B02-PARITY`
**Verification Timestamp:** `2026-12-30T19:39:14Z`
**Gate Status:** **`OPEN — NOT VERIFIED` (Blocked by `GATE-30C-01`)**

---

## 1. Side-by-Side Catalog Parity Matrix

| Catalog Dimension | PostgreSQL `18.7` (Live Verified in WP-30B) | PostgreSQL `16` (`postgres:16-alpine`) | Classification |
|---|---:|---|---|
| **Schemas** | `14` (`13` shared + `public`) | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Tables** | `150` (`149` shared + `public.v4_simulation_state`) | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Columns** | `1,150` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Primary Keys (`contype='p'`)** | `150` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Foreign Keys (`contype='f'`)** | `345` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Unique Constraints (`contype='u'`)** | `206` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Check Constraints (`contype='c'`)** | `103` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **NOT NULL Catalog Rows (`contype='n'`)** | `1,007` | **`NOT VERIFIED`** *(Expected: `0` in `pg_constraint`; stored in `pg_attribute.attnotnull` in PG16)* | **EXPECTED VERSION DIFFERENCE** |
| **Indexes** | `408` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Forced-RLS Tables / Policies** | `148` forced (`0` unforced) / `148` policies | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Append-Only Triggers** | `4` (`contract_events`, `credit_recovery_events`, `audit_events`, `supplier_status_history`) | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |
| **Extensions** | `btree_gist`, `pgcrypto`, `plpgsql` | **`NOT VERIFIED`** | Must verify inside `postgres:16-alpine` |
| **`scc_app` Runtime Privileges** | `SELECT` on `150` tables; fail-closed `0` rows on `contract.contracts` | **`NOT VERIFIED`** | Blocked by `GATE-30C-01` |

---

## 2. Version-Specific vs. Genuine Schema Differences
- **Documented Expected PG16 vs PG18 Catalog Difference:** PostgreSQL 18 introduced cataloged `NOT NULL` constraints in `pg_constraint` (`contype = 'n'`), whereas PostgreSQL 16 tracks `NOT NULL` strictly via `pg_attribute.attnotnull`. Parity scripts comparing PG16 and PG18 MUST compare `information_schema.columns.is_nullable` rather than `pg_constraint WHERE contype = 'n'`.
- **Genuine Schema/Security Parity Status:** Cannot be certified until live PG16 execution completes (`GATE-30C-01`).
