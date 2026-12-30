"""Migration 0016: SCC V4 Wave 3 — Document Versions, Multi-Party Contracts, Unified Lines,
Effective-Dated Pricing, Typed Amendment Changes, Signatory Authority & Obligation Versions.

Additive migration preserving all existing 0001–0015 tables, data, and 0007/0008 contract version
immutability triggers. Adds append-only triggers on `v4_document_versions` and `v4_obligation_versions`,
V4 Rule 12 exclusive-arc CHECK on `v4_contract_parties`, half-open `[valid_from, valid_to)` CHECK on
`v4_contract_pricing_terms`, RLS ENABLE+FORCE (`app.current_org_id`), and least-privilege `scc_app` grants.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016_v4_contracts_docs"
down_revision = "0015_v4_supplier_mdm"
branch_labels = None
depends_on = None

IMM_TABLES = ["v4_document_versions", "v4_obligation_versions"]
GOV_TABLES = [
    "v4_contract_parties",
    "v4_contract_lines",
    "v4_contract_pricing_terms",
    "v4_amendment_changes",
    "v4_amendment_signatories",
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
        "v4_document_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("storage_uri", sa.String(500), nullable=False),
        sa.Column("sha256_checksum", sa.String(64), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False, server_default="application/pdf"),
        sa.Column("byte_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "document_id", "version_number", name="uq_v4_doc_ver_num"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_doc_ver_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "document_id"], ["documents.organization_id", "documents.id"], name="fk_v4_doc_ver_document_tenant"),
        sa.CheckConstraint("version_number >= 1", name="ck_v4_doc_ver_num_pos"),
        sa.CheckConstraint("byte_size >= 0", name="ck_v4_doc_ver_size_nonneg"),
    )

    op.create_table(
        "v4_contract_parties",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("party_role", sa.String(32), nullable=False),
        sa.Column("supplier_legal_entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("corporate_org_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("effective_from", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_ctr_party_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "contract_id"], ["contracts.organization_id", "contracts.id"], name="fk_v4_ctr_party_contract_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "supplier_legal_entity_id"], ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"], name="fk_v4_ctr_party_sup_le_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "corporate_org_id"], ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"], name="fk_v4_ctr_party_corp_org_tenant"),
        sa.CheckConstraint("((supplier_legal_entity_id IS NOT NULL)::int + (corporate_org_id IS NOT NULL)::int) = 1", name="ck_v4_ctr_party_exclusive_arc"),
        sa.CheckConstraint("party_role IN ('BUYER', 'SUPPLIER', 'GUARANTOR', 'CONSORTIUM_LEAD', 'SUBCONTRACTOR', 'DISTRIBUTOR', 'AGENT')", name="ck_v4_ctr_party_role"),
    )
    op.create_index("ix_v4_ctr_party_org_ctr", "v4_contract_parties", ["organization_id", "contract_id"])

    op.create_table(
        "v4_contract_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("contract_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("line_type", sa.String(32), nullable=False, server_default="GOODS"),
        sa.Column("item_code", sa.String(80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("uom_code", sa.String(16), sa.ForeignKey("v4_ref_units_of_measure.code"), nullable=False, server_default="EA"),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("contracted_quantity", sa.Numeric(18, 4), nullable=True),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("line_cap_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "contract_id", "line_number", name="uq_v4_ctr_line_num"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_ctr_line_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "contract_id"], ["contracts.organization_id", "contracts.id"], name="fk_v4_ctr_line_contract_tenant"),
        sa.CheckConstraint("line_type IN ('GOODS', 'RECURRING_SERVICE', 'MILESTONE_SERVICE', 'SUBSCRIPTION', 'CAPACITY', 'HYBRID_BUNDLE')", name="ck_v4_ctr_line_type"),
        sa.CheckConstraint("unit_price >= 0", name="ck_v4_ctr_line_price_nonneg"),
    )

    op.create_table(
        "v4_contract_pricing_terms",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("contract_line_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("contract_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("pricing_model", sa.String(32), nullable=False, server_default="FIXED_UNIT"),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("v4_ref_currencies.code"), nullable=False, server_default="USD"),
        sa.Column("min_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("max_qty", sa.Numeric(18, 4), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_ctr_pt_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "contract_line_id"], ["v4_contract_lines.organization_id", "v4_contract_lines.id"], name="fk_v4_ctr_pt_line_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_version_id"], ["contract_versions.organization_id", "contract_versions.id"], name="fk_v4_ctr_pt_ver_tenant"),
        sa.CheckConstraint("unit_price >= 0", name="ck_v4_ctr_pt_price_nonneg"),
        sa.CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_v4_ctr_pt_half_open"),
    )
    op.create_index("ix_v4_ctr_pt_org_line_dates", "v4_contract_pricing_terms", ["organization_id", "contract_line_id", "valid_from", "valid_to"])

    op.create_table(
        "v4_amendment_changes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("amendment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("contract_line_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("change_type", sa.String(32), nullable=False),
        sa.Column("field_path", sa.String(160), nullable=False),
        sa.Column("previous_value_json", postgresql.JSONB(), nullable=True),
        sa.Column("new_value_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "amendment_id"], ["contract_amendments.organization_id", "contract_amendments.id"], name="fk_v4_amd_chg_amd_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_line_id"], ["v4_contract_lines.organization_id", "v4_contract_lines.id"], name="fk_v4_amd_chg_line_tenant"),
        sa.CheckConstraint("change_type IN ('PRICE_CHANGE', 'SCOPE_CHANGE', 'TERM_EXTENSION', 'SLA_CHANGE', 'PARTY_CHANGE', 'TERMINATION', 'OTHER')", name="ck_v4_amd_chg_type"),
    )

    op.create_table(
        "v4_amendment_signatories",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("amendment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("signatory_name", sa.String(200), nullable=False),
        sa.Column("signatory_title", sa.String(160), nullable=False),
        sa.Column("party_side", sa.String(32), nullable=False),
        sa.Column("authority_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("doa_limit_amount", sa.Numeric(18, 4), nullable=True),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_document_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id", "amendment_id"], ["contract_amendments.organization_id", "contract_amendments.id"], name="fk_v4_amd_sig_amd_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "evidence_document_version_id"], ["v4_document_versions.organization_id", "v4_document_versions.id"], name="fk_v4_amd_sig_docver_tenant"),
        sa.CheckConstraint("party_side IN ('BUYER', 'SUPPLIER', 'THIRD_PARTY')", name="ck_v4_amd_sig_side"),
    )

    op.create_table(
        "v4_obligation_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("obligation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("contract_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("obligation_text", sa.Text(), nullable=False),
        sa.Column("metric_target_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("valid_from", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("source_document_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "obligation_id", "version_number", name="uq_v4_obl_ver_num"),
        sa.UniqueConstraint("organization_id", "id", name="uq_v4_obl_ver_org_pk"),
        sa.ForeignKeyConstraint(["organization_id", "obligation_id"], ["obligations.organization_id", "obligations.id"], name="fk_v4_obl_ver_obl_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "contract_version_id"], ["contract_versions.organization_id", "contract_versions.id"], name="fk_v4_obl_ver_ctrver_tenant"),
        sa.ForeignKeyConstraint(["organization_id", "source_document_version_id"], ["v4_document_versions.organization_id", "v4_document_versions.id"], name="fk_v4_obl_ver_docver_tenant"),
        sa.CheckConstraint("version_number >= 1", name="ck_v4_obl_ver_num_pos"),
    )

    # Deterministic 1:1 backfill of existing `documents` into `v4_document_versions` (v1)
    op.execute(
        """
        INSERT INTO v4_document_versions (id, organization_id, document_id, version_number, storage_uri, sha256_checksum, mime_type, byte_size, is_current)
        SELECT id, organization_id, id, 1,
               COALESCE(storage_key, source_uri, 'legacy://' || id::text),
               COALESCE(sha256_digest, repeat('0', 64)),
               COALESCE(mime_type, 'application/pdf'),
               COALESCE(file_size_kb, 0) * 1024,
               true
        FROM documents
        ON CONFLICT (organization_id, document_id, version_number) DO NOTHING;
        """
    )

    # Append-only immutability triggers on v4_document_versions and v4_obligation_versions
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_v4_version_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is immutable/append-only; UPDATE and DELETE are prohibited.', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER trg_v4_doc_versions_immutable
            BEFORE UPDATE OR DELETE ON v4_document_versions
            FOR EACH ROW EXECUTE FUNCTION prevent_v4_version_mutation();

        CREATE TRIGGER trg_v4_obl_versions_immutable
            BEFORE UPDATE OR DELETE ON v4_obligation_versions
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
    op.execute("DROP TRIGGER IF EXISTS trg_v4_obl_versions_immutable ON v4_obligation_versions;")
    op.execute("DROP TRIGGER IF EXISTS trg_v4_doc_versions_immutable ON v4_document_versions;")
    op.execute("DROP FUNCTION IF EXISTS prevent_v4_version_mutation();")
    op.drop_table("v4_obligation_versions")
    op.drop_table("v4_amendment_signatories")
    op.drop_table("v4_amendment_changes")
    op.drop_table("v4_contract_pricing_terms")
    op.drop_table("v4_contract_lines")
    op.drop_table("v4_contract_parties")
    op.drop_table("v4_document_versions")
