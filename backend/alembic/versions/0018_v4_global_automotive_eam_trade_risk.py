"""Migration 0018: SCC V4 Wave 5 — Global Automotive & EAM Extension
(Maintenance/Assets S07/M01, Warranty G02, Trade Tariffs E03, Append-Only FX E04/X11, Sanctions E01/R02/X10).
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018_v4_global_auto_eam_trade"
down_revision = "0017_v4_assurance_ops_analytics"
branch_labels = None
depends_on = None

IMM_TABLES = ["v4_fx_rate_sets"]
GOV_TABLES = [
    "v4_maintenance_assets",
    "v4_pm_plans",
    "v4_work_order_task_results",
    "v4_warranty_terms",
    "v4_warranty_claims",
    "v4_tariff_measures",
    "v4_sanctions_screenings",
    "v4_risk_exposure_snapshots",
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
        "v4_maintenance_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("asset_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("plant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("asset_category", sa.String(64), nullable=False, server_default="PRODUCTION_LINE"),
        sa.Column("criticality", sa.String(24), nullable=False, server_default="HIGH"),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPERATIONAL"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "asset_code", name="uq_v4_asset_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_asset_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "plant_id"], ["plants.organization_id", "plants.id"], name="fk_v4_asset_plant_tenant"),
    )
    op.create_table(
        "v4_pm_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("plan_code", sa.String(64), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("contract_line_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("frequency_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("required_tasks_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.UniqueConstraint("organization_id", "plan_code", name="uq_v4_pm_plan_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_pm_plan_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "asset_id"], ["v4_maintenance_assets.organization_id", "v4_maintenance_assets.id"], name="fk_v4_pm_asset_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_line_id"], ["v4_contract_lines.organization_id", "v4_contract_lines.id"], name="fk_v4_pm_ctr_line_tenant"),
        sa.CheckConstraint("frequency_days >= 1", name="ck_v4_pm_freq_pos"),
    )
    op.create_table(
        "v4_work_order_task_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("work_order_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pm_plan_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("task_code", sa.String(64), nullable=False),
        sa.Column("task_name", sa.String(200), nullable=False),
        sa.Column("technical_completed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("contractual_accepted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by_actor", sa.String(120), nullable=True),
        sa.Column("evidence_document_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id", "work_order_id"], ["service_work_orders.organization_id", "service_work_orders.id"], name="fk_v4_wotr_wo_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "pm_plan_id"], ["v4_pm_plans.organization_id", "v4_pm_plans.id"], name="fk_v4_wotr_pm_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "evidence_document_version_id"], ["v4_document_versions.organization_id", "v4_document_versions.id"], name="fk_v4_wotr_docver_tenant"),
    )
    op.create_table(
        "v4_warranty_terms",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("contract_line_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("warranty_months", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("coverage_scope", sa.String(160), nullable=False, server_default="DEFECTS_IN_MATERIAL_AND_WORKMANSHIP"),
        sa.Column("remedy_type", sa.String(48), nullable=False, server_default="FREE_REPLACEMENT"),
        sa.Column("labor_covered", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("parts_covered", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_warr_term_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "contract_line_id"], ["v4_contract_lines.organization_id", "v4_contract_lines.id"], name="fk_v4_warr_line_tenant"),
        sa.CheckConstraint("warranty_months >= 1", name="ck_v4_warr_months_pos"),
    )
    op.create_table(
        "v4_warranty_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("claim_code", sa.String(80), nullable=False),
        sa.Column("warranty_term_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("defect_description", sa.Text(), nullable=False),
        sa.Column("replacement_po_number", sa.String(80), nullable=True),
        sa.Column("billed_invoice_number", sa.String(80), nullable=True),
        sa.Column("duplicate_charge_detected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("claimed_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "claim_code", name="uq_v4_warr_claim_code"),
        sa.ForeignKeyConstraint(["organization_id", "warranty_term_id"], ["v4_warranty_terms.organization_id", "v4_warranty_terms.id"], name="fk_v4_warr_claim_term_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_warr_claim_sup_le_tenant"),
        sa.CheckConstraint("claimed_amount >= 0", name="ck_v4_warr_claim_amt_nonneg"),
    )
    op.create_table(
        "v4_tariff_measures",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("measure_code", sa.String(80), nullable=False),
        sa.Column("hs_code", sa.String(24), nullable=False),
        sa.Column("origin_country_code", sa.String(2), sa.ForeignKey("v4_ref_countries.code"), nullable=False),
        sa.Column("destination_country_code", sa.String(2), sa.ForeignKey("v4_ref_countries.code"), nullable=False),
        sa.Column("duty_rate_pct", sa.Numeric(8, 4), nullable=False),
        sa.Column("provider_source", sa.String(80), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.UniqueConstraint("organization_id", "measure_code", name="uq_v4_tariff_code"),
        sa.CheckConstraint("duty_rate_pct >= 0", name="ck_v4_tariff_rate_nonneg"),
        sa.CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_v4_tariff_half_open"),
    )
    op.create_table(
        "v4_fx_rate_sets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("provider_source", sa.String(80), nullable=False),
        sa.Column("rate_type", sa.String(32), nullable=False, server_default="SPOT_FIXING"),
        sa.Column("base_currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False),
        sa.Column("quote_currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False),
        sa.Column("fixing_date", sa.Date(), nullable=False),
        sa.Column("exchange_rate", sa.Numeric(18, 8), nullable=False),
        sa.Column("source_version", sa.String(64), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("exchange_rate > 0", name="ck_v4_fx_rate_pos"),
    )
    op.create_index("ix_v4_fx_org_pair_date", "v4_fx_rate_sets", ["organization_id", "base_currency_code", "quote_currency_code", "fixing_date"])

    op.create_table(
        "v4_sanctions_screenings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("screening_code", sa.String(80), nullable=False),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("list_provider", sa.String(80), nullable=False),
        sa.Column("list_version", sa.String(64), nullable=False),
        sa.Column("match_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("matched_name", sa.String(240), nullable=False),
        sa.Column("review_status", sa.String(32), nullable=False, server_default="PENDING_HUMAN_REVIEW"),
        sa.Column("reviewed_by_actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("screened_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "screening_code", name="uq_v4_sanc_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_sanc_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_sanc_sup_le_tenant"),
        sa.CheckConstraint("match_score >= 0 AND match_score <= 1", name="ck_v4_sanc_score_range"),
        sa.CheckConstraint("review_status IN ('PENDING_HUMAN_REVIEW', 'CONFIRMED_MATCH', 'FALSE_POSITIVE', 'ESCALATED')", name="ck_v4_sanc_status"),
    )
    op.create_table(
        "v4_risk_exposure_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("screening_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exposed_contracts_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("exposed_open_po_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("propagated_to_affiliates", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "screening_id"], ["v4_sanctions_screenings.organization_id", "v4_sanctions_screenings.id"], name="fk_v4_risk_exp_sanc_tenant"),
        sa.CheckConstraint("exposed_contracts_count >= 0", name="ck_v4_risk_exp_cnt_nonneg"),
        sa.CheckConstraint("exposed_open_po_amount >= 0", name="ck_v4_risk_exp_amt_nonneg"),
    )

    op.execute(
        """
        CREATE TRIGGER trg_v4_fx_rates_immutable
            BEFORE UPDATE OR DELETE ON v4_fx_rate_sets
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
    op.execute("DROP TRIGGER IF EXISTS trg_v4_fx_rates_immutable ON v4_fx_rate_sets;")
    op.drop_table("v4_risk_exposure_snapshots")
    op.drop_table("v4_sanctions_screenings")
    op.drop_table("v4_fx_rate_sets")
    op.drop_table("v4_tariff_measures")
    op.drop_table("v4_warranty_claims")
    op.drop_table("v4_warranty_terms")
    op.drop_table("v4_work_order_task_results")
    op.drop_table("v4_pm_plans")
    op.drop_table("v4_maintenance_assets")
