"""Migration 0017: SCC V4 Wave 4 — Durable Assurance Evaluation & M:N Case-Findings (GAP-03),
A01/X15 Credit Entitlement & Append-Only Recovery Ledger, Outbound Communication (GAP-07),
Continuous Monitoring (GAP-06/L02), and Governed Spend Facts (GAP-08/D12).
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017_v4_assurance_ops_analytics"
down_revision = "0016_v4_contracts_docs"
branch_labels = None
depends_on = None

IMM_TABLES = ["v4_credit_applications"]
GOV_TABLES = [
    "v4_evaluation_runs",
    "v4_findings",
    "v4_case_findings",
    "v4_credit_entitlements",
    "v4_communication_threads",
    "v4_communication_messages",
    "v4_monitoring_rules",
    "v4_monitoring_alerts",
    "v4_spend_facts",
]


def _enable_tenant_rls(table: str) -> None:
    op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY;')
    op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY;')
    op.execute(
        f'CREATE POLICY "tenant_isolation_{table}" ON "{table}" '
        f"USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) "
        f"WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);"
    )


def _grant_scc_app(table: str, immutable: bool = False) -> None:
    privs = "SELECT, INSERT" if immutable else "SELECT, INSERT, UPDATE"
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app') THEN
                REVOKE ALL ON TABLE public."{table}" FROM PUBLIC, scc_app;
                GRANT {privs} ON TABLE public."{table}" TO scc_app;
            END IF;
        END $$;
        """
    )


def upgrade() -> None:
    op.create_table(
        "v4_evaluation_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("run_code", sa.String(80), nullable=False),
        sa.Column("engine_version", sa.String(32), nullable=False, server_default="4.0.0"),
        sa.Column("rule_set_version", sa.String(32), nullable=False, server_default="v4-core"),
        sa.Column("status", sa.String(32), nullable=False, server_default="COMPLETED"),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("organization_id", "run_code", name="uq_v4_eval_run_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_eval_run_org_pk"),
    )
    op.create_table(
        "v4_findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("evaluation_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("finding_code", sa.String(80), nullable=False),
        sa.Column("rule_id", sa.String(64), nullable=False),
        sa.Column("scenario_code", sa.String(32), nullable=False, server_default="C01"),
        sa.Column("severity", sa.String(24), nullable=False, server_default="HIGH"),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("financial_exposure_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("evidence_refs_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "finding_code", name="uq_v4_finding_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_finding_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "evaluation_run_id"], ["v4_evaluation_runs.organization_id", "v4_evaluation_runs.id"], name="fk_v4_finding_run_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_finding_sup_le_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_id"], ["contracts.organization_id", "contracts.id"], name="fk_v4_finding_ctr_tenant"),
        sa.CheckConstraint("financial_exposure_amount >= 0", name="ck_v4_finding_exp_nonneg"),
    )
    op.create_index("ix_v4_findings_org_scenario_status", "v4_findings", ["organization_id", "scenario_code", "status"])

    op.create_table(
        "v4_case_findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("finding_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("link_reason", sa.String(200), nullable=False, server_default="ESCALATED_FINDING"),
        sa.Column("linked_by_actor", sa.String(120), nullable=False, server_default="SYSTEM"),
        sa.Column("linked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "case_id", "finding_id", name="uq_v4_case_finding_pair"),
        sa.ForeignKeyConstraint(["organization_id", "case_id"], ["assurance_cases.organization_id", "assurance_cases.id"], name="fk_v4_cf_case_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "finding_id"], ["v4_findings.organization_id", "v4_findings.id"], name="fk_v4_cf_finding_tenant"),
    )

    op.create_table(
        "v4_credit_entitlements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("entitlement_code", sa.String(80), nullable=False),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("finding_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entitled_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("applied_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "entitlement_code", name="uq_v4_cred_ent_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_cred_ent_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_cred_ent_sup_le_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_id"], ["contracts.organization_id", "contracts.id"], name="fk_v4_cred_ent_ctr_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "finding_id"], ["v4_findings.organization_id", "v4_findings.id"], name="fk_v4_cred_ent_finding_tenant"),
        sa.CheckConstraint("entitled_amount > 0", name="ck_v4_cred_ent_pos"),
        sa.CheckConstraint("applied_amount >= 0 AND applied_amount <= entitled_amount", name="ck_v4_cred_ent_applied_bounds"),
        sa.CheckConstraint("status IN ('OPEN', 'REQUESTED', 'PARTIALLY_APPLIED', 'APPLIED', 'OVERDUE', 'DISPUTED', 'CLOSED')", name="ck_v4_cred_ent_status"),
    )

    op.create_table(
        "v4_credit_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("credit_entitlement_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("credit_note_number", sa.String(80), nullable=False),
        sa.Column("applied_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("applied_date", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("payment_reference", sa.String(120), nullable=True),
        sa.Column("recorded_by_actor", sa.String(120), nullable=False, server_default="SYSTEM"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "credit_entitlement_id"], ["v4_credit_entitlements.organization_id", "v4_credit_entitlements.id"], name="fk_v4_cred_app_ent_tenant"),
        sa.CheckConstraint("applied_amount > 0", name="ck_v4_cred_app_pos"),
    )

    op.create_table(
        "v4_communication_threads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("thread_code", sa.String(80), nullable=False),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("subject", sa.String(240), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False, server_default="EMAIL"),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "thread_code", name="uq_v4_comm_thread_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_comm_thread_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "case_id"], ["assurance_cases.organization_id", "assurance_cases.id"], name="fk_v4_comm_thread_case_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_comm_thread_sup_le_tenant"),
    )

    op.create_table(
        "v4_communication_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("thread_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("sender_address", sa.String(200), nullable=False),
        sa.Column("recipient_addresses_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("delivery_status", sa.String(32), nullable=False, server_default="SENT"),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "thread_id"], ["v4_communication_threads.organization_id", "v4_communication_threads.id"], name="fk_v4_comm_msg_thread_tenant"),
        sa.CheckConstraint("direction IN ('OUTBOUND', 'INBOUND')", name="ck_v4_comm_msg_dir"),
    )

    op.create_table(
        "v4_monitoring_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("rule_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("monitor_type", sa.String(32), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("severity", sa.String(24), nullable=False, server_default="MEDIUM"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "rule_code", name="uq_v4_mon_rule_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_mon_rule_org_pk"),
        sa.CheckConstraint("monitor_type IN ('CONTRACT_EXPIRY', 'CERT_EXPIRY', 'CREDIT_OVERDUE', 'DELIVERY_DELAY', 'OBLIGATION_DEADLINE')", name="ck_v4_mon_rule_type"),
    )

    op.create_table(
        "v4_monitoring_alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("monitoring_rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_entity_type", sa.String(48), nullable=False),
        sa.Column("subject_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("alert_message", sa.Text(), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id", "monitoring_rule_id"], ["v4_monitoring_rules.organization_id", "v4_monitoring_rules.id"], name="fk_v4_mon_alert_rule_tenant"),
        sa.CheckConstraint("status IN ('OPEN', 'ACKNOWLEDGED', 'ESCALATED', 'RESOLVED', 'DISMISSED')", name="ck_v4_mon_alert_status"),
    )
    op.create_index("ix_v4_mon_alert_org_status", "v4_monitoring_alerts", ["organization_id", "status"])

    op.create_table(
        "v4_spend_facts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("period_month", sa.String(7), nullable=False),
        sa.Column("corporate_org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("po_committed_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("grn_accepted_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("invoiced_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("credited_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("paid_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("reconciliation_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "corporate_org_id"], ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"], name="fk_v4_spend_corp_org_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_spend_sup_le_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_id"], ["contracts.organization_id", "contracts.id"], name="fk_v4_spend_ctr_tenant"),
    )
    op.create_index("ix_v4_spend_facts_org_period", "v4_spend_facts", ["organization_id", "period_month"])

    # Append-only trigger on v4_credit_applications
    op.execute(
        """
        CREATE TRIGGER trg_v4_credit_apps_immutable
            BEFORE UPDATE OR DELETE ON v4_credit_applications
            FOR EACH ROW EXECUTE FUNCTION prevent_v4_version_mutation();
        """
    )

    for tbl in IMM_TABLES:
        _enable_tenant_rls(tbl)
        _grant_scc_app(tbl, immutable=True)
    for tbl in GOV_TABLES:
        _enable_tenant_rls(tbl)
        _grant_scc_app(tbl, immutable=False)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_v4_credit_apps_immutable ON v4_credit_applications;")
    op.drop_table("v4_spend_facts")
    op.drop_table("v4_monitoring_alerts")
    op.drop_table("v4_monitoring_rules")
    op.drop_table("v4_communication_messages")
    op.drop_table("v4_communication_threads")
    op.drop_table("v4_credit_applications")
    op.drop_table("v4_credit_entitlements")
    op.drop_table("v4_case_findings")
    op.drop_table("v4_findings")
    op.drop_table("v4_evaluation_runs")
