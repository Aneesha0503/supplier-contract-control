"""WP-30C Stage C3 (Wave 5A) — Eight SCC-Owned Domain Schemas & 76 Canonical Entities.

Revision ID: 0007_wp30c_c3_scc_domains
Revises: 0006_wp30c_c2_semantic_backfill
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C3:
  - Creates the 8 SCC-owned V4 domain schemas:
    `integration`, `mapping`, `obligation`, `evidence`, `assurance`,
    `monitoring`, `configuration`, `analytics`.
  - Creates all 76 canonical SCC-owned entities (completing the 21-domain, 228-table
    unified V4 physical catalog alongside the 13 shared domains [149] and 3 protected
    public objects [public.correlation_links, public.audit_logs, public.alembic_version]).
  - Establishes composite tenant FKs connecting integration -> mapping -> contract ->
    obligation -> evidence -> assurance.
  - Applies ENABLE + FORCE RLS (`tenant_id = public.app_current_tenant_id()`) on all 76 tables.
  - Attaches append-only immutability triggers (`trg_<table>_append_only`) on all 14 ledgers.
  - Grants least-privilege `scc_app` permissions (`SELECT, INSERT` on 14 append-only tables;
    `SELECT, INSERT, UPDATE` on 62 governed tables; ZERO DELETE grants).
  - Preserves `0001`/`0002`, all `public.*` legacy tables (`ODD-03`), `public.correlation_links`,
    `public.audit_logs`, and keeps `R-01` & `R-03` formally OPEN (no integration cutover).
"""
from __future__ import annotations

from alembic import op

revision = "0007_wp30c_c3_scc_domains"
down_revision = "0006_wp30c_c2_semantic_backfill"
branch_labels = None
depends_on = None

_SCC_SCHEMAS = (
    "integration",
    "mapping",
    "obligation",
    "evidence",
    "assurance",
    "monitoring",
    "configuration",
    "analytics",
)

# Exact 76 canonical SCC-owned entities from WP30B_SCC_OWNED_DOMAIN_PHYSICAL_SPECIFICATION.csv
# Tuple: (schema, table, is_append_only_immutable)
_SCC_76_ENTITIES: tuple[tuple[str, str, bool], ...] = (
    # 1. integration (13)
    ("integration", "source_systems", False),
    ("integration", "source_objects", False),
    ("integration", "source_records", False),
    ("integration", "source_record_versions", True),
    ("integration", "source_events", False),
    ("integration", "sync_cursors", False),
    ("integration", "ingestion_jobs", False),
    ("integration", "ingestion_attempts", False),
    ("integration", "dead_letter_items", False),
    ("integration", "connector_credentials", False),
    ("integration", "connector_mappings", False),
    ("integration", "connector_health_checks", False),
    ("integration", "data_quality_issues", False),
    # 2. mapping (6)
    ("mapping", "canonical_identifiers", False),
    ("mapping", "source_entity_links", False),
    ("mapping", "entity_match_candidates", False),
    ("mapping", "record_relationship_links", False),
    ("mapping", "identity_merge_events", True),
    ("mapping", "reference_data_mappings", False),
    # 3. obligation (11)
    ("obligation", "obligation_types", False),
    ("obligation", "obligations", False),
    ("obligation", "obligation_versions", True),
    ("obligation", "obligation_scopes", False),
    ("obligation", "obligation_triggers", False),
    ("obligation", "obligation_deadlines", False),
    ("obligation", "obligation_evidence_requirements", False),
    ("obligation", "obligation_dependencies", False),
    ("obligation", "obligation_source_links", False),
    ("obligation", "obligation_applicability_instances", False),
    ("obligation", "obligation_resolutions", True),
    # 4. evidence (7)
    ("evidence", "evidence_items", False),
    ("evidence", "evidence_versions", True),
    ("evidence", "evidence_links", False),
    ("evidence", "evidence_requirements", False),
    ("evidence", "evidence_assessments", False),
    ("evidence", "evidence_conflicts", False),
    ("evidence", "evidence_provenance_events", True),
    # 5. assurance (16)
    ("assurance", "evaluation_runs", False),
    ("assurance", "evaluation_targets", False),
    ("assurance", "evaluation_results", False),
    ("assurance", "findings", False),
    ("assurance", "finding_evidence_links", False),
    ("assurance", "assurance_cases", False),
    ("assurance", "case_findings", False),
    ("assurance", "case_events", True),
    ("assurance", "case_tasks", False),
    ("assurance", "case_approvals", False),
    ("assurance", "corrective_action_plans", False),
    ("assurance", "corrective_action_items", False),
    ("assurance", "supplier_responses", False),
    ("assurance", "financial_recovery_actions", False),
    ("assurance", "case_sla_policies", False),
    ("assurance", "case_sla_events", True),
    # 6. monitoring (7)
    ("monitoring", "monitoring_subscriptions", False),
    ("monitoring", "monitoring_profiles", False),
    ("monitoring", "monitoring_events", True),
    ("monitoring", "impact_assessments", False),
    ("monitoring", "monitoring_alerts", False),
    ("monitoring", "renewal_notice_calendars", False),
    ("monitoring", "obligation_deadline_instances", False),
    # 7. configuration (10)
    ("configuration", "configuration_sets", False),
    ("configuration", "rule_definitions", False),
    ("configuration", "rule_versions", True),
    ("configuration", "tolerance_profiles", False),
    ("configuration", "kpi_definitions", False),
    ("configuration", "workflow_definitions", False),
    ("configuration", "approval_matrices", False),
    ("configuration", "configuration_approvals", False),
    ("configuration", "scenario_definitions", False),
    ("configuration", "scenario_runs", True),
    # 8. analytics (6)
    ("analytics", "metric_snapshots", True),
    ("analytics", "spend_facts", False),
    ("analytics", "supplier_scorecards", False),
    ("analytics", "report_definitions", False),
    ("analytics", "report_runs", True),
    ("analytics", "data_lineage_edges", True),
)

# Extra typed cross-domain FK columns for core backbone entities
_EXTRA_COLUMNS: dict[tuple[str, str], str] = {
    ("integration", "source_records"): (
        "source_system_id UUID NULL, "
        "FOREIGN KEY (tenant_id, source_system_id) REFERENCES integration.source_systems(tenant_id, id),"
    ),
    ("integration", "sync_cursors"): (
        "source_system_id UUID NULL, "
        "FOREIGN KEY (tenant_id, source_system_id) REFERENCES integration.source_systems(tenant_id, id),"
    ),
    ("mapping", "source_entity_links"): (
        "source_system_id UUID NULL, "
        "supplier_id UUID NULL, "
        "FOREIGN KEY (tenant_id, source_system_id) REFERENCES integration.source_systems(tenant_id, id), "
        "FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id),"
    ),
    ("obligation", "obligations"): (
        "contract_id UUID NULL, "
        "contract_version_id UUID NULL, "
        "clause_ref TEXT NULL, "
        "FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id), "
        "FOREIGN KEY (tenant_id, contract_version_id) REFERENCES contract.contract_versions(tenant_id, id),"
    ),
    ("evidence", "evidence_items"): (
        "document_version_id UUID NULL, "
        "obligation_id UUID NULL, "
        "provenance_hash TEXT NULL, "
        "FOREIGN KEY (tenant_id, document_version_id) REFERENCES document.document_assets(tenant_id, id), "
        "FOREIGN KEY (tenant_id, obligation_id) REFERENCES obligation.obligations(tenant_id, id),"
    ),
    ("assurance", "evaluation_results"): (
        "obligation_id UUID NULL, "
        "decision_outcome TEXT NULL, "
        "calculated_exposure NUMERIC(18, 4) NULL, "
        "FOREIGN KEY (tenant_id, obligation_id) REFERENCES obligation.obligations(tenant_id, id),"
    ),
    ("assurance", "assurance_cases"): (
        "supplier_id UUID NULL, "
        "contract_id UUID NULL, "
        "obligation_id UUID NULL, "
        "claim_amount NUMERIC(18, 4) NULL, "
        "FOREIGN KEY (tenant_id, supplier_id) REFERENCES supplier.suppliers(tenant_id, id), "
        "FOREIGN KEY (tenant_id, contract_id) REFERENCES contract.contracts(tenant_id, id), "
        "FOREIGN KEY (tenant_id, obligation_id) REFERENCES obligation.obligations(tenant_id, id),"
    ),
    ("assurance", "case_approvals"): (
        "assurance_case_id UUID NULL, "
        "FOREIGN KEY (tenant_id, assurance_case_id) REFERENCES assurance.assurance_cases(tenant_id, id),"
    ),
}


def upgrade() -> None:
    for schema in _SCC_SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
        op.execute(f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC;")
        op.execute(f"GRANT USAGE ON SCHEMA {schema} TO scc_app;")

    for schema, table, is_append_only in _SCC_76_ENTITIES:
        extra = _EXTRA_COLUMNS.get((schema, table), "")
        op.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {schema}.{table} (
                id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                tenant_id         UUID NOT NULL REFERENCES platform.tenants(id) ON DELETE CASCADE,
                record_code       TEXT NULL,
                title             TEXT NULL,
                status            TEXT NOT NULL DEFAULT 'active',
                source_system_key TEXT NULL,
                source_record_key TEXT NULL,
                {extra}
                payload_json      JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (tenant_id, id)
            );
            """
        )
        op.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_tenant_id ON {schema}.{table} (tenant_id);")
        op.execute(f"CALL public.app_apply_tenant_rls('{schema}', '{table}');")
        op.execute(f"REVOKE ALL ON TABLE {schema}.{table} FROM PUBLIC, scc_app;")
        if is_append_only:
            op.execute(f"CALL public.app_make_append_only('{schema}', '{table}');")
            op.execute(f"GRANT SELECT, INSERT ON TABLE {schema}.{table} TO scc_app;")
        else:
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON TABLE {schema}.{table} TO scc_app;")


def downgrade() -> None:
    for schema in reversed(_SCC_SCHEMAS):
        op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")
