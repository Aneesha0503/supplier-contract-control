# WP-30C Stage A — Migration History & Alembic Chain Assessment

**Evidence Tag:** `Verified by live inspection` & `Verified from repository source`

---

## 1. Current Active Alembic Graph

| Attribute | Verified Value | Source |
|---|---|---|
| **Active `backend/alembic/versions/` files** | `1` file: `0001_v4_baseline.py` | `Verified from repository source` |
| **`alembic heads` output** | `0001_v4_baseline (head)` (single head, exit `0`) | `Verified by live inspection` |
| **`backend/alembic/baseline/` SQL assets** | `v4_baseline_schema.sql` (`983,529` B), `v4_baseline_ref_seeds.sql` (`4,306` B) | `Verified from repository source` |
| **Live `supplier_contract_control` `public.alembic_version`** | `['0001_v4_baseline']` (`1` row, `postgres`-owned) | `Verified by live inspection` |
| **Live `supplier_contract_control_test` `public.alembic_version`** | `['0001_v4_baseline']` (`1` row) | `Verified by live inspection` |
| **Historical migrations `0001`–`0018`** | Preserved in Git history at commit `22cac78` (removed from active dir under `PO-07`) | `Verified from repository source` |

---

## 2. Compatibility With `PO-07-V4` Incremental Migration Strategy

Under approved **`PO-07-V4`**, `0001_v4_baseline` is now **FROZEN** as the immutable deployed base revision. All `WP-30C` migrations will stack cleanly on top of `0001_v4_baseline`:

```text
0001_v4_baseline (FROZEN DEPLOYED BASE — NEVER REWRITTEN OR RESET)
  └── 0002_wp30c_stage_b_tenant_root_security        [Stage B — Wave 1/2]
        └── 0003_wp30c_stage_c1_shared_domains       [Stage C — Wave 3: 13 MockEnv schemas]
              └── 0004_wp30c_stage_c2_semantic_map   [Stage C — Wave 4: 7 semantic migrations]
                    └── 0005_wp30c_stage_c3_scc_domains [Stage C — Wave 5: 8 SCC schemas]
                          └── 0006_wp30c_stage_c4_deepening [Stage C — Wave 6: 42 envelope tables]
                                └── 0007_wp30c_stage_c6_legacy_retire [Stage C — Post-6-Gate only]
```

### Mandatory Migration Foundation Rules for Stage B
1. **Never modify `0001_v4_baseline.py` or `v4_baseline_schema.sql`.**
2. **Never use `DROP SCHEMA public CASCADE`** or falsify `public.alembic_version`.
3. **Explicit circular-FK handling:** Create schemas and tables first, populate/migrate data second, attach cross-schema/composite tenant FKs and constraints third (matching MockEnv's proven `001`–`005` → `006_fks_and_indexes.sql` pattern).
4. **Reversible `downgrade()`** verified on disposable PG 16 and PG 18 at every wave before advancing.
