"""Migration 0015: SCC V4 Wave 2 — 3-Tier Supplier Identity, Site Approvals & Merge Review (D02 / X01 / X07 / Q02).

Additive migration preserving existing `suppliers` table and backfilling 1:1 default
`v4_supplier_groups` -> `v4_supplier_legal_entities` -> `v4_supplier_sites` records
for every existing supplier. Enforces composite tenant FKs, RLS ENABLE+FORCE
(`app.current_org_id`), and least-privilege `scc_app` grants.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015_v4_supplier_mdm"
down_revision = "0014_v4_platform_org_config"
branch_labels = None
depends_on = None

WAVE2_TABLES = [
    "v4_supplier_groups",
    "v4_supplier_legal_entities",
    "v4_supplier_sites",
    "v4_supplier_site_approvals",
    "v4_supplier_identifiers",
    "v4_identity_merge_candidates",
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
        "v4_supplier_groups",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("group_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("headquarters_country_code", sa.String(2), sa.ForeignKey("v4_ref_countries.code"), nullable=False, server_default="US"),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "group_code", name="uq_v4_sup_grp_org_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_sup_grp_org_pk"),
    )
    op.create_table(
        "v4_supplier_legal_entities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("supplier_group_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("legacy_supplier_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entity_code", sa.String(64), nullable=False),
        sa.Column("legal_name", sa.String(240), nullable=False),
        sa.Column("country_code", sa.String(2), sa.ForeignKey("v4_ref_countries.code"), nullable=False, server_default="US"),
        sa.Column("jurisdictional_tax_id", sa.String(80), nullable=True),
        sa.Column("duns_number", sa.String(32), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "entity_code", name="uq_v4_sup_le_org_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_sup_le_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_group_id"], ["v4_supplier_groups.organization_id", "v4_supplier_groups.id"], name="fk_v4_sup_le_group_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "legacy_supplier_id"], ["suppliers.organization_id", "suppliers.id"], name="fk_v4_sup_le_legacy_supplier_tenant"),
    )
    op.create_index("ix_v4_sup_le_org_legacy", "v4_supplier_legal_entities", ["organization_id", "legacy_supplier_id"])

    op.create_table(
        "v4_supplier_sites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("site_type", sa.String(32), nullable=False, server_default="MANUFACTURING"),
        sa.Column("country_code", sa.String(2), sa.ForeignKey("v4_ref_countries.code"), nullable=False, server_default="US"),
        sa.Column("city", sa.String(120), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "site_code", name="uq_v4_sup_site_org_code"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_sup_site_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_sup_site_le_tenant"),
    )
    op.create_table(
        "v4_supplier_site_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("supplier_site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approval_scope", sa.String(120), nullable=False, server_default="GENERAL"),
        sa.Column("certificate_type", sa.String(64), nullable=False, server_default="IATF_16949"),
        sa.Column("certificate_number", sa.String(120), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="APPROVED"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_sup_site_app_pk"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_site_id"], ["v4_supplier_sites.organization_id", "v4_supplier_sites.id"], name="fk_v4_sup_app_site_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "plant_id"], ["plants.organization_id", "plants.id"], name="fk_v4_sup_app_plant_tenant"),
        sa.CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="ck_v4_sup_app_valid_range"),
    )
    op.create_index("ix_v4_sup_app_org_site", "v4_supplier_site_approvals", ["organization_id", "supplier_site_id", "status"])

    op.create_table(
        "v4_supplier_identifiers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("id_type", sa.String(48), nullable=False),
        sa.Column("jurisdiction_code", sa.String(16), nullable=False, server_default="US"),
        sa.Column("id_value", sa.String(120), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="UNVERIFIED"),
        sa.Column("source_system", sa.String(64), nullable=False, server_default="MANUAL"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_sup_id_le_tenant"),
        sa.UniqueConstraint("organization_id", "supplier_legal_entity_id", "id_type", "jurisdiction_code", "id_value", name="uq_v4_sup_ident_scoped"),
    )
    op.create_table(
        "v4_identity_merge_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("entity_domain", sa.String(48), nullable=False, server_default="SUPPLIER_LEGAL_ENTITY"),
        sa.Column("source_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("match_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("match_reasons_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("proposed_by_actor", sa.String(120), nullable=False, server_default="SYSTEM"),
        sa.Column("reviewed_by_actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("source_entity_id <> target_entity_id", name="ck_v4_merge_distinct_entities"),
        sa.CheckConstraint("match_score >= 0 AND match_score <= 1", name="ck_v4_merge_score_range"),
        sa.CheckConstraint("status IN ('PENDING_REVIEW', 'APPROVED_MERGE', 'REJECTED', 'MERGED')", name="ck_v4_merge_status"),
    )
    op.create_index("ix_v4_merge_cand_org_status", "v4_identity_merge_candidates", ["organization_id", "status"])

    # Deterministic 1:1 backfill from existing `suppliers` into 3-tier V4 supplier hierarchy
    op.execute(
        """
        INSERT INTO v4_supplier_groups (id, organization_id, group_code, name, headquarters_country_code, status)
        SELECT id, organization_id, 'GRP-' || code, legal_name, 'US', 'ACTIVE'
        FROM suppliers
        ON CONFLICT (organization_id, group_code) DO NOTHING;

        INSERT INTO v4_supplier_legal_entities (id, organization_id, supplier_group_id, legacy_supplier_id, entity_code, legal_name, country_code, jurisdictional_tax_id, duns_number, status)
        SELECT id, organization_id, id, id, 'LE-' || code, legal_name, 'US', tax_id, duns_number, 'ACTIVE'
        FROM suppliers
        ON CONFLICT (organization_id, entity_code) DO NOTHING;

        INSERT INTO v4_supplier_sites (id, organization_id, supplier_legal_entity_id, site_code, name, site_type, country_code, status)
        SELECT id, organization_id, id, 'SITE-' || code, legal_name || ' Primary Site', 'MANUFACTURING', 'US', 'ACTIVE'
        FROM suppliers
        ON CONFLICT (organization_id, site_code) DO NOTHING;
        """
    )

    for tbl in WAVE2_TABLES:
        _enable_tenant_rls(tbl)
        _grant_scc_app(tbl)


def downgrade() -> None:
    for tbl in reversed(WAVE2_TABLES):
        op.drop_table(tbl)
