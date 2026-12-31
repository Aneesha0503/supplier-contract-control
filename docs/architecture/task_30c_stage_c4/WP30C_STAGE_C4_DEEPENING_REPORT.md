# WP-30C Stage C4 — 42 Generic-Envelope Deepening & Typed-Column Mapping Report

**Project:** Supplier Contract Control (SCC) — Global Automotive Supplier Assurance Platform  
**Work Package:** WP-30C — Stage C4 (Wave 6: Deepening of the 42 Generic-Envelope Tables)  
**Authorization:** `GATE-30C-06C4 = APPROVED WITH CONDITIONS` (2026-12-30)  
**Migration Created:** `backend/alembic/versions/0009_wp30c_c4_envelope_deepen.py` (`revision = "0009_wp30c_c4_envelope_deepen"`, `29` chars ≤ `32`, `down_revision = "0008_wp30c_c3_scc_backfill"`)  
**Date:** 2026-12-30

---

## 1. Entity-by-Entity Deepening & Typed-Column Mapping Register (`42` Tables / `315` Typed Columns)

| Domain | Deepened Tables (`42` Total) | Typed Business Columns Added | Composite Tenant FKs / Check Constraints | Supporting Indexes | `payload_json` Preserved |
|---|---|---|---|---|---|
| `integration` (`4`) | `source_objects`, `source_record_versions`, `connector_mappings`, `data_quality_issues` | `source_system_id`, `external_object_key`, `payload_sha256`, `schema_version`, `sync_state`, `detected_at` (`24` cols) | `FK (tenant_id, source_system_id) -> integration.source_systems` | `4` `ix_integration_*_typed` | `4/4` |
| `mapping` (`1`) | `identity_merge_events` | `source_entity_id`, `target_entity_id`, `merge_decision`, `decided_by_actor_id`, `decision_reason`, `occurred_at` (`6` cols) | `CHECK (source_entity_id <> target_entity_id)` | `1` `ix_mapping_*_typed` | `1/1` |
| `obligation` (`8`) | `obligation_types`, `obligation_scopes`, `obligation_triggers`, `obligation_deadlines`, `obligation_evidence_requirements`, `obligation_dependencies`, `obligation_source_links`, `obligation_applicability_instances` | `obligation_id`, `contract_id`, `clause_ref`, `trigger_type`, `due_date`, `tolerance_days`, `evidence_type`, `compliance_state` (`64` cols) | `FK -> obligation.obligations`, `FK -> contract.contracts` | `8` `ix_obligation_*_typed` | `8/8` |
| `evidence` (`5`) | `evidence_versions`, `evidence_requirements`, `evidence_assessments`, `evidence_conflicts`, `evidence_provenance_events` | `evidence_item_id`, `correlation_link_id` *(read-only UUID ref — `public.correlation_links` untouched)*, `version_number`, `content_sha256`, `verdict`, `confidence_score`, `assessed_by_actor_id`, `assessed_at` (`40` cols) | `FK -> evidence.evidence_items`, `CHECK (confidence_score BETWEEN 0 AND 1)` | `5` `ix_evidence_*_typed` | `5/5` |
| `assurance` (`8`) | `evaluation_targets`, `finding_evidence_links`, `case_tasks`, `corrective_action_plans`, `corrective_action_items`, `supplier_responses`, `case_sla_policies`, `case_sla_events` | `evaluation_run_id`, `finding_id`, `case_id`, `assigned_actor_id`, `sla_due_at`, `remediation_status`, `financial_amount`, `currency_code` (`64` cols) | `FK -> assurance.evaluation_runs`, `findings`, `assurance_cases` | `8` `ix_assurance_*_typed` | `8/8` |
| `monitoring` (`5`) | `monitoring_subscriptions`, `monitoring_events`, `impact_assessments`, `renewal_notice_calendars`, `obligation_deadline_instances` | `monitoring_rule_id`, `contract_id`, `subscriber_actor_id`, `event_timestamp`, `severity`, `impact_amount`, `notice_deadline_date` (`35` cols) | `FK -> contract.contracts` | `5` `ix_monitoring_*_typed` | `5/5` |
| `configuration` (`6`) | `configuration_sets`, `rule_versions`, `kpi_definitions`, `configuration_approvals`, `scenario_definitions`, `scenario_runs` | `config_key`, `version_number`, `effective_from`, `effective_to`, `approved_by_actor_id`, `rule_definition_json`, `is_active` (`42` cols) | `CHECK (effective_to IS NULL OR effective_to >= effective_from)` | `6` `ix_configuration_*_typed` | `6/6` |
| `analytics` (`5`) | `metric_snapshots`, `supplier_scorecards`, `report_definitions`, `report_runs`, `data_lineage_edges` | `period_month`, `supplier_id`, `contract_id`, `metric_code`, `metric_value`, `currency_code`, `lineage_source_id`, `snapshot_at` (`40` cols) | `FK -> supplier.suppliers`, `FK -> contract.contracts` | `5` `ix_analytics_*_typed` | `5/5` |
| **Total** | **`42` tables** | **`315` typed columns (`0` missing)** | **All composite FKs & CHECKs active** | **`42/42` indexes** | **`42/42`** |

---

## 2. Historical Envelope Data Reconciliation

- Live pre-deepening scan of all `42` `public.v4_*` envelope source tables in `scc_v4_wp30c_sandbox` confirmed **`0` historical rows** (`NON_EMPTY_ENVELOPE_SOURCES = []`), resulting in **`0` unmapped, `0` invalid, and `0` conflicting records**.
- `payload_json` remains intact on all `42` deepened tables for full backward envelope compatibility and zero silent information loss.
