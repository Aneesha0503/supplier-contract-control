"""Migration 0014: SCC V4 Wave 1 — Platform, Organisation Hierarchy, Reference Data & Configuration.

Additive V4 foundation preserving all existing 0001–0013 tables, data, triggers, and RLS policies.
Creates 18 V4 canonical tables:
  - 5 global ISO/UNECE reference tables (seeded deterministically)
  - 7 platform domain tables (v4_tenants, groups, roles, permissions, service_accounts, memberships, role_bindings with V4 Rule 12 exclusive-arc CHECK)
  - 4 organisation domain tables (v4_corporate_organisations, v4_business_units, v4_site_calendars, v4_site_holidays)
  - 2 configuration domain tables (v4_tolerance_profiles, v4_approval_matrices)
Enforces composite tenant FKs, RLS ENABLE+FORCE on all 13 tenant-scoped tables, and least-privilege scc_app grants.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_v4_platform_org_config"
down_revision = "0013_correlation_persistence"
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "v4_tenants",
    "v4_platform_groups",
    "v4_platform_roles",
    "v4_platform_permissions",
    "v4_service_accounts",
    "v4_group_memberships",
    "v4_role_bindings",
    "v4_corporate_organisations",
    "v4_business_units",
    "v4_site_calendars",
    "v4_site_holidays",
    "v4_tolerance_profiles",
    "v4_approval_matrices",
]

GLOBAL_REF_TABLES = [
    "v4_ref_countries",
    "v4_ref_currencies",
    "v4_ref_units_of_measure",
    "v4_ref_incoterms",
    "v4_ref_languages",
]


def _enable_tenant_rls(table: str) -> None:
    op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY;')
    op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY;')
    op.execute(
        f'CREATE POLICY "tenant_isolation_{table}" ON "{table}" '
        f"USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) "
        f"WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);"
    )


def _grant_scc_app(table: str) -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'scc_app') THEN
                REVOKE ALL ON TABLE public."{table}" FROM PUBLIC, scc_app;
                GRANT SELECT, INSERT, UPDATE ON TABLE public."{table}" TO scc_app;
            END IF;
        END $$;
        """
    )


def upgrade() -> None:
    op.create_table(
        "v4_ref_countries",
        sa.Column("code", sa.String(2), primary_key=True),
        sa.Column("alpha3_code", sa.String(3), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("region_code", sa.String(32), nullable=False, server_default="GLOBAL"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "v4_ref_currencies",
        sa.Column("code", sa.String(3), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("minor_unit", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("symbol", sa.String(8), nullable=False, server_default="$"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "v4_ref_units_of_measure",
        sa.Column("code", sa.String(16), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="QUANTITY"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "v4_ref_incoterms",
        sa.Column("code", sa.String(8), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("version_year", sa.Integer(), nullable=False, server_default="2020"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "v4_ref_languages",
        sa.Column("code", sa.String(8), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )

    op.execute(
        """
        INSERT INTO v4_ref_countries (code, alpha3_code, name, region_code) VALUES
            ('US', 'USA', 'United States', 'NA'),
            ('DE', 'DEU', 'Germany', 'EMEA'),
            ('MX', 'MEX', 'Mexico', 'NA'),
            ('JP', 'JPN', 'Japan', 'APAC'),
            ('GB', 'GBR', 'United Kingdom', 'EMEA'),
            ('CN', 'CHN', 'China', 'APAC'),
            ('IN', 'IND', 'India', 'APAC')
        ON CONFLICT (code) DO NOTHING;

        INSERT INTO v4_ref_currencies (code, name, minor_unit, symbol) VALUES
            ('USD', 'US Dollar', 2, '$'),
            ('EUR', 'Euro', 2, '€'),
            ('GBP', 'British Pound', 2, '£'),
            ('JPY', 'Japanese Yen', 0, '¥'),
            ('MXN', 'Mexican Peso', 2, '$'),
            ('CNY', 'Chinese Yuan', 2, '¥'),
            ('INR', 'Indian Rupee', 2, '₹')
        ON CONFLICT (code) DO NOTHING;

        INSERT INTO v4_ref_units_of_measure (code, name, category) VALUES
            ('EA', 'Each', 'QUANTITY'),
            ('KG', 'Kilogram', 'WEIGHT'),
            ('HR', 'Hour', 'TIME'),
            ('DAY', 'Day', 'TIME'),
            ('BOX', 'Box', 'PACKAGING'),
            ('SET', 'Set', 'QUANTITY')
        ON CONFLICT (code) DO NOTHING;

        INSERT INTO v4_ref_incoterms (code, name, version_year) VALUES
            ('EXW', 'Ex Works', 2020),
            ('FCA', 'Free Carrier', 2020),
            ('FOB', 'Free On Board', 2020),
            ('CIF', 'Cost Insurance and Freight', 2020),
            ('DAP', 'Delivered at Place', 2020),
            ('DDP', 'Delivered Duty Paid', 2020)
        ON CONFLICT (code) DO NOTHING;

        INSERT INTO v4_ref_languages (code, name) VALUES
            ('en', 'English'),
            ('de', 'German'),
            ('es', 'Spanish'),
            ('ja', 'Japanese'),
            ('zh', 'Chinese')
        ON CONFLICT (code) DO NOTHING;
        """
    )

    op.create_table(
        "v4_tenants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("tenant_key", sa.String(80), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("residency_region", sa.String(32), nullable=False, server_default="US-EAST"),
        sa.Column("deployment_tier", sa.String(32), nullable=False, server_default="SHARED_RLS"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", name="uq_v4_tenants_org_id"),
        sa.UniqueConstraint("tenant_key", name="uq_v4_tenants_key"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_tenants_org_pk"),
    )
    op.create_table(
        "v4_platform_groups",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("group_key", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "group_key", name="uq_v4_groups_org_key"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_groups_org_pk"),
    )
    op.create_table(
        "v4_platform_roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("role_key", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("scope_type", sa.String(32), nullable=False, server_default="TENANT"),
        sa.Column("is_system_role", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "role_key", name="uq_v4_roles_org_key"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_roles_org_pk"),
    )
    op.create_table(
        "v4_platform_permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("permission_key", sa.String(120), nullable=False),
        sa.Column("resource", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.UniqueConstraint("organization_id", "permission_key", name="uq_v4_perms_org_key"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_perms_org_pk"),
    )
    op.create_table(
        "v4_service_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("account_key", sa.String(80), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("credential_ref", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("last_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "account_key", name="uq_v4_svc_accts_org_key"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_svc_accts_org_pk"),
    )
    op.create_table(
        "v4_group_memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("group_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id", "user_id"], ["users.organization_id", "users.id"], name="fk_v4_gm_user_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "group_id"], ["v4_platform_groups.organization_id", "v4_platform_groups.id"], name="fk_v4_gm_group_tenant"),
        sa.UniqueConstraint("organization_id", "user_id", "group_id", name="uq_v4_gm_org_user_grp"),
    )
    op.create_table(
        "v4_role_bindings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("principal_type", sa.String(32), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("group_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("service_account_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope_type", sa.String(32), nullable=False, server_default="TENANT"),
        sa.Column("scope_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id", "role_id"], ["v4_platform_roles.organization_id", "v4_platform_roles.id"], name="fk_v4_rb_role_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "user_id"], ["users.organization_id", "users.id"], name="fk_v4_rb_user_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "group_id"], ["v4_platform_groups.organization_id", "v4_platform_groups.id"], name="fk_v4_rb_group_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "service_account_id"], ["v4_service_accounts.organization_id", "v4_service_accounts.id"], name="fk_v4_rb_svc_acct_tenant"),
        sa.CheckConstraint(
            "((user_id IS NOT NULL)::int + (group_id IS NOT NULL)::int + (service_account_id IS NOT NULL)::int) = 1",
            name="ck_v4_role_bindings_exclusive_principal_arc",
        ),
        sa.CheckConstraint("principal_type IN ('USER', 'GROUP', 'SERVICE_ACCOUNT')", name="ck_v4_role_bindings_principal_type"),
    )
    op.create_index("ix_v4_role_bindings_org_scope", "v4_role_bindings", ["organization_id", "scope_type", "scope_id"])

    op.create_table(
        "v4_corporate_organisations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("org_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("parent_org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("country_code", sa.String(2), sa.ForeignKey("v4_ref_countries.code"), nullable=False, server_default="US"),
        sa.Column("default_currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "org_code", name="uq_v4_corp_org_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_corp_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "parent_org_id"], ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"], name="fk_v4_corp_org_parent_tenant"),
    )
    op.create_table(
        "v4_business_units",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("corporate_org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unit_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("cost_center", sa.String(64), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "unit_code", name="uq_v4_bu_org_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_bu_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "corporate_org_id"], ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"], name="fk_v4_bu_corp_org_tenant"),
    )
    op.create_table(
        "v4_site_calendars",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("plant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("calendar_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("work_days_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[\"MON\",\"TUE\",\"WED\",\"THU\",\"FRI\"]'::jsonb")),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.UniqueConstraint("organization_id", "calendar_code", name="uq_v4_site_cal_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_site_cal_pk"),
        sa.ForeignKeyConstraint(["organization_id", "plant_id"], ["plants.organization_id", "plants.id"], name="fk_v4_site_cal_plant_tenant"),
    )
    op.create_table(
        "v4_site_holidays",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("calendar_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("is_recurring", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.ForeignKeyConstraint(["organization_id", "calendar_id"], ["v4_site_calendars.organization_id", "v4_site_calendars.id"], name="fk_v4_site_hol_cal_tenant"),
        sa.UniqueConstraint("organization_id", "calendar_id", "holiday_date", name="uq_v4_site_hol_date"),
    )
    op.create_table(
        "v4_tolerance_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("profile_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("domain_scope", sa.String(32), nullable=False, server_default="GOODS"),
        sa.Column("price_variance_pct", sa.Numeric(8, 4), nullable=False, server_default="0.0000"),
        sa.Column("qty_variance_pct", sa.Numeric(8, 4), nullable=False, server_default="0.0000"),
        sa.Column("amount_threshold", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("effective_from", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.UniqueConstraint("organization_id", "profile_code", name="uq_v4_tol_prof_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_tol_prof_pk"),
        sa.CheckConstraint("price_variance_pct >= 0", name="ck_v4_tol_price_nonneg"),
        sa.CheckConstraint("qty_variance_pct >= 0", name="ck_v4_tol_qty_nonneg"),
        sa.CheckConstraint("amount_threshold >= 0", name="ck_v4_tol_amt_nonneg"),
    )
    op.create_table(
        "v4_approval_matrices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("matrix_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("domain_scope", sa.String(32), nullable=False, server_default="RECOVERY_CLAIM"),
        sa.Column("min_amount", sa.Numeric(18, 4), nullable=False, server_default="0.0000"),
        sa.Column("max_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("required_role_key", sa.String(80), nullable=False),
        sa.Column("require_sod", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sla_hours", sa.Integer(), nullable=False, server_default="48"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.UniqueConstraint("organization_id", "matrix_code", name="uq_v4_app_mat_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_app_mat_pk"),
        sa.CheckConstraint("min_amount >= 0", name="ck_v4_app_mat_min_nonneg"),
        sa.CheckConstraint("max_amount IS NULL OR max_amount >= min_amount", name="ck_v4_app_mat_range"),
    )

    op.execute(
        """
        INSERT INTO v4_tenants (id, organization_id, tenant_key, name, status)
        SELECT id, id, code, name, 'ACTIVE' FROM organizations
        ON CONFLICT (organization_id) DO NOTHING;

        INSERT INTO v4_corporate_organisations (id, organization_id, org_code, name, country_code, default_currency_code, status)
        SELECT id, id, code, name, 'US', 'USD', 'ACTIVE' FROM organizations
        ON CONFLICT (organization_id, org_code) DO NOTHING;
        """
    )

    for tbl in TENANT_TABLES:
        _enable_tenant_rls(tbl)
        _grant_scc_app(tbl)
    for tbl in GLOBAL_REF_TABLES:
        _grant_scc_app(tbl)


def downgrade() -> None:
    for tbl in reversed(TENANT_TABLES):
        op.drop_table(tbl)
    for tbl in reversed(GLOBAL_REF_TABLES):
        op.drop_table(tbl)
