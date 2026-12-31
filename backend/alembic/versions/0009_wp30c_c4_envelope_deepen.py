"""WP-30C Stage C4 (Wave 6) — Deepening of All 42 Generic-Envelope SCC-Owned Tables.

Revision ID: 0009_wp30c_c4_envelope_deepen
Revises: 0008_wp30c_c3_scc_backfill
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C4:
  - Deepens all 42 generic-envelope SCC-owned tables per
    `WP30B_42_GENERIC_ENVELOPE_DEEPENING_SPECIFICATION.csv` with approved typed business
    columns, composite tenant FKs, check constraints, and supporting tenant-scoped indexes.
  - Preserves `payload_json` intact on all 42 tables (zero envelope data discarded).
  - Never alters `public.correlation_links` (`evidence.*` stores `correlation_link_id`
    as a read-only UUID reference without modifying `public.correlation_links`).
  - Preserves `0001`/`0002`, all `public.*` legacy tables (`ODD-03`), `public.audit_logs`,
    and keeps `R-01` & `R-03` formally OPEN.
"""
from __future__ import annotations

from alembic import op

revision = "0009_wp30c_c4_envelope_deepen"
down_revision = "0008_wp30c_c3_scc_backfill"
branch_labels = None
depends_on = None

# Domain groups covering all 42 generic-envelope tables (4+1+8+5+8+5+6+5 = 42)
_DOMAIN_SPECS: tuple[tuple[str, tuple[str, ...], list[tuple[str, str]], list[str], str], ...] = (
    # 1. integration (4)
    (
        "integration",
        ("source_objects", "source_record_versions", "connector_mappings", "data_quality_issues"),
        [
            ("source_system_id", "UUID NOT NULL"),
            ("external_object_key", "VARCHAR(128) NOT NULL"),
            ("payload_sha256", "VARCHAR(64) NOT NULL"),
            ("schema_version", "VARCHAR(32) NOT NULL"),
            ("sync_state", "VARCHAR(32) NOT NULL"),
            ("detected_at", "TIMESTAMPTZ NOT NULL DEFAULT now()"),
        ],
        [
            "ADD CONSTRAINT fk_{tbl}_source_system FOREIGN KEY (tenant_id, source_system_id) REFERENCES integration.source_systems(tenant_id, id)",
        ],
        "(tenant_id, source_system_id, external_object_key)",
    ),
    # 2. mapping (1)
    (
        "mapping",
        ("identity_merge_events",),
        [
            ("source_entity_id", "UUID NOT NULL"),
            ("target_entity_id", "UUID NOT NULL"),
            ("merge_decision", "VARCHAR(32) NOT NULL"),
            ("decided_by_actor_id", "UUID NOT NULL"),
            ("decision_reason", "TEXT NOT NULL"),
            ("occurred_at", "TIMESTAMPTZ NOT NULL DEFAULT now()"),
        ],
        [
            "ADD CONSTRAINT chk_{tbl}_distinct_entities CHECK (source_entity_id <> target_entity_id)",
        ],
        "(tenant_id, source_entity_id, target_entity_id)",
    ),
    # 3. obligation (8)
    (
        "obligation",
        (
            "obligation_types",
            "obligation_scopes",
            "obligation_triggers",
            "obligation_deadlines",
            "obligation_evidence_requirements",
            "obligation_dependencies",
            "obligation_source_links",
            "obligation_applicability_instances",
        ),
        [
            ("obligation_id", "UUID NOT NULL"),
            ("contract_id", "UUID NOT NULL"),
            ("clause_ref", "VARCHAR(120) NULL"),
            ("trigger_type", "VARCHAR(48) NOT NULL"),
            ("due_date", "DATE NULL"),
            ("tolerance_days", "INTEGER NULL"),
            ("evidence_type", "VARCHAR(64) NOT NULL"),
            ("compliance_state", "VARCHAR(32) NOT NULL"),
        ],
        [
            "ADD CONSTRAINT fk_{tbl}_obligation FOREIGN KEY (tenant_id, obligation_id) REFERENCES obligation.obligations(tenant_id, id)",
            "ADD CONSTRAINT fk_{tbl}_contract FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id)",
        ],
        "(tenant_id, obligation_id, contract_id)",
    ),
    # 4. evidence (5) — correlation_link_id is a read-only UUID ref; public.correlation_links untouched
    (
        "evidence",
        (
            "evidence_versions",
            "evidence_requirements",
            "evidence_assessments",
            "evidence_conflicts",
            "evidence_provenance_events",
        ),
        [
            ("evidence_item_id", "UUID NULL"),
            ("correlation_link_id", "UUID NULL"),
            ("version_number", "INTEGER NOT NULL"),
            ("content_sha256", "VARCHAR(64) NOT NULL"),
            ("verdict", "VARCHAR(32) NOT NULL"),
            ("confidence_score", "NUMERIC(5, 4) NOT NULL"),
            ("assessed_by_actor_id", "UUID NULL"),
            ("assessed_at", "TIMESTAMPTZ NOT NULL DEFAULT now()"),
        ],
        [
            "ADD CONSTRAINT fk_{tbl}_evidence_item FOREIGN KEY (tenant_id, evidence_item_id) REFERENCES evidence.evidence_items(tenant_id, id)",
            "ADD CONSTRAINT chk_{tbl}_confidence_range CHECK (confidence_score >= 0 AND confidence_score <= 1)",
        ],
        "(tenant_id, evidence_item_id, version_number)",
    ),
    # 5. assurance (8)
    (
        "assurance",
        (
            "evaluation_targets",
            "finding_evidence_links",
            "case_tasks",
            "corrective_action_plans",
            "corrective_action_items",
            "supplier_responses",
            "case_sla_policies",
            "case_sla_events",
        ),
        [
            ("evaluation_run_id", "UUID NULL"),
            ("finding_id", "UUID NULL"),
            ("case_id", "UUID NULL"),
            ("assigned_actor_id", "UUID NULL"),
            ("sla_due_at", "TIMESTAMPTZ NULL"),
            ("remediation_status", "VARCHAR(32) NOT NULL"),
            ("financial_amount", "NUMERIC(18, 4) NULL"),
            ("currency_code", "VARCHAR(3) NULL"),
        ],
        [
            "ADD CONSTRAINT fk_{tbl}_eval_run FOREIGN KEY (tenant_id, evaluation_run_id) REFERENCES assurance.evaluation_runs(tenant_id, id)",
            "ADD CONSTRAINT fk_{tbl}_finding FOREIGN KEY (tenant_id, finding_id) REFERENCES assurance.findings(tenant_id, id)",
            "ADD CONSTRAINT fk_{tbl}_case FOREIGN KEY (tenant_id, case_id) REFERENCES assurance.assurance_cases(tenant_id, id)",
        ],
        "(tenant_id, case_id, remediation_status)",
    ),
    # 6. monitoring (5)
    (
        "monitoring",
        (
            "monitoring_subscriptions",
            "monitoring_events",
            "impact_assessments",
            "renewal_notice_calendars",
            "obligation_deadline_instances",
        ),
        [
            ("monitoring_rule_id", "UUID NULL"),
            ("contract_id", "UUID NULL"),
            ("subscriber_actor_id", "UUID NULL"),
            ("event_timestamp", "TIMESTAMPTZ NOT NULL DEFAULT now()"),
            ("severity", "VARCHAR(24) NOT NULL"),
            ("impact_amount", "NUMERIC(18, 4) NULL"),
            ("notice_deadline_date", "DATE NULL"),
        ],
        [
            "ADD CONSTRAINT fk_{tbl}_contract FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id)",
        ],
        "(tenant_id, contract_id, severity)",
    ),
    # 7. configuration (6)
    (
        "configuration",
        (
            "configuration_sets",
            "rule_versions",
            "kpi_definitions",
            "configuration_approvals",
            "scenario_definitions",
            "scenario_runs",
        ),
        [
            ("config_key", "VARCHAR(80) NOT NULL"),
            ("version_number", "INTEGER NOT NULL"),
            ("effective_from", "DATE NOT NULL"),
            ("effective_to", "DATE NULL"),
            ("approved_by_actor_id", "UUID NULL"),
            ("rule_definition_json", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
            ("is_active", "BOOLEAN NOT NULL DEFAULT true"),
        ],
        [
            "ADD CONSTRAINT chk_{tbl}_dates CHECK (effective_to IS NULL OR effective_to >= effective_from)",
        ],
        "(tenant_id, config_key, version_number)",
    ),
    # 8. analytics (5)
    (
        "analytics",
        (
            "metric_snapshots",
            "supplier_scorecards",
            "report_definitions",
            "report_runs",
            "data_lineage_edges",
        ),
        [
            ("period_month", "VARCHAR(7) NOT NULL"),
            ("supplier_id", "UUID NULL"),
            ("contract_id", "UUID NULL"),
            ("metric_code", "VARCHAR(64) NOT NULL"),
            ("metric_value", "NUMERIC(18, 4) NOT NULL"),
            ("currency_code", "VARCHAR(3) NULL"),
            ("lineage_source_id", "UUID NULL"),
            ("snapshot_at", "TIMESTAMPTZ NOT NULL DEFAULT now()"),
        ],
        [
            "ADD CONSTRAINT fk_{tbl}_supplier FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id)",
            "ADD CONSTRAINT fk_{tbl}_contract FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id)",
        ],
        "(tenant_id, period_month, metric_code)",
    ),
)


def upgrade() -> None:
    for schema, tables, cols, constraints, idx_cols in _DOMAIN_SPECS:
        for tbl in tables:
            for col_name, col_def in cols:
                op.execute(f"ALTER TABLE {schema}.{tbl} ADD COLUMN IF NOT EXISTS {col_name} {col_def};")
            for con_tpl in constraints:
                con_sql = con_tpl.format(tbl=tbl)
                op.execute(f"ALTER TABLE {schema}.{tbl} {con_sql};")
            op.execute(f"CREATE INDEX IF NOT EXISTS ix_{schema}_{tbl}_typed ON {schema}.{tbl} {idx_cols};")


def downgrade() -> None:
    for schema, tables, cols, constraints, _ in reversed(_DOMAIN_SPECS):
        for tbl in reversed(tables):
            op.execute(f"DROP INDEX IF EXISTS {schema}.ix_{schema}_{tbl}_typed;")
            for con_tpl in reversed(constraints):
                con_name = con_tpl.split()[2].format(tbl=tbl)
                op.execute(f"ALTER TABLE {schema}.{tbl} DROP CONSTRAINT IF EXISTS {con_name};")
            for col_name, _ in reversed(cols):
                op.execute(f"ALTER TABLE {schema}.{tbl} DROP COLUMN IF EXISTS {col_name};")
