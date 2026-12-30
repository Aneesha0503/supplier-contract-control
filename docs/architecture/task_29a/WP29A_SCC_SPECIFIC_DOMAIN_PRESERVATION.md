# WP-29A — SCC-Specific Application Domain Preservation Assessment

**Document ID:** `WP29A-SCC-PRESERVE`
**Scope:** All **8 SCC-Owned Application Domains (`76` Canonical Entities)** + Protected Invariant `public.correlation_links`

---

## 1. Architectural Boundary Confirmation

Per the V4 Reference Architecture, **`MockEnv_SCC`** intentionally implements ONLY the **13 shared enterprise/source-data domains (`149` entities)** plus `public.v4_simulation_state`. **`SCC`** exclusively owns the **8 application compliance domains (`76` entities)**. Aligning the 13 shared domains MUST NEVER weaken, drop, or overwrite any of SCC's 8 owned domains.

---

## 2. Verification of All 8 SCC-Owned Domains (`76` Entities)

| # | SCC-Owned V4 Domain | Canonical Entities | Active SCC PostgreSQL Tables & Services | Preservation Requirement |
|---:|---|---:|---|---|
| 1 | **`integration`** | `13` | `source_systems`, `source_sync_checkpoints`, `ingestion_jobs`, `ingestion_job_attempts`, `ingestion_idempotency_receipts`, `ingestion_dead_letters`, `source_retrieval_audit` + `4` `v4_*` tables | Preserve R-01 worker lease fencing (`clock_timestamp()`) & R-03 atomic DLQ persistence |
| 2 | **`mapping`** | `6` | `v4_identity_merge_candidates`, `v4_identity_merge_events`, `v4_ref_*`, `cross_source_correlation*` (`0013`) | Preserve maker-checker SoD (`WP-27B`) and same-session correlation atomicity (`23B-R`) |
| 3 | **`obligation`** | `11` | `obligations`, `document_obligation_candidates`, `v4_obligation_versions`, `v4_obligation_*` (`9` tables) | Preserve Task 8B human promotion gate & Task 10 temporal contract authority |
| 4 | **`evidence`** | `7` | **`public.correlation_links` (PROTECTED)**, `evidence_items`, `correlation_evidence_refs`, `v4_evidence_versions`, `v4_evidence_requirements`, `v4_evidence_assessments`, `v4_evidence_conflicts`, `v4_evidence_provenance_events` | **NEVER drop, rename, truncate, or structurally alter `public.correlation_links`** |
| 5 | **`assurance`** | `16` | `assurance_cases`, `approval_workflows`, `v4_evaluation_runs`, `v4_findings`, `v4_case_findings`, `v4_evaluation_targets`, `v4_finding_evidence_links`, `v4_case_tasks`, `v4_corrective_action_*`, `v4_supplier_responses`, `v4_case_sla_*` + `PostgresV4EvaluationRepository` (`WP-27C`) + `v4_domain_rules.py` | Preserve exact `Decimal` determinism (`C01`, `C02`, `C05`, `P02`, `Q02`), SoD workflows, and zero in-memory evaluation storage |
| 6 | **`monitoring`** | `7` | `v4_monitoring_rules`, `v4_alert_events`, `v4_monitoring_subscriptions`, `v4_monitoring_events`, `v4_impact_assessments`, `v4_renewal_notice_calendars`, `v4_obligation_deadline_instances` | Preserve append-only event history & RLS |
| 7 | **`configuration`** | `10` | `v4_tolerance_profiles`, `v4_approval_matrices`, `v4_configuration_sets`, `v4_rule_versions`, `v4_kpi_definitions`, `v4_configuration_approvals`, `v4_scenario_definitions`, `v4_scenario_runs` | Preserve RBAC `rules:edit` + transactional `audit_logs` |
| 8 | **`analytics`** | `6` | `v4_spend_facts`, `v4_metric_snapshots`, `v4_supplier_scorecards`, `v4_report_definitions`, `v4_report_runs`, `v4_data_lineage_edges` | Preserve reconciled spend grain (no double-counting) & immutable snapshots |

---

## 3. Protected Invariants Verified Live on `supplier_contract_control`

- **`public.correlation_links`:** Verified intact (`correlation_links_present = True`, `0` rows in current local Dev DB, schema & constraints unmodified).
- **`public.audit_logs`:** Verified append-only with `prevent_audit_log_mutation` trigger and `SELECT, INSERT` only for `scc_app`.
- **Document Extraction History (`0009`) & Contract Knowledge (`0010`):** All `17` PL/pgSQL lifecycle & immutability functions and `34` triggers verified intact.
