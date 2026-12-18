"""Task 2D.4.2 — Supplier Identity, Provenance & Shared Mapping Lifecycle Foundation.

Approved decisions implemented:
- D-1: Strict supplier identity quarantine (non-unique normalized_name/tax_id/duns_number indexes
       for candidate discovery only; never auto-merge).
- D-2: Preserves the two mapping tables (`external_entity_mappings` and `external_master_mappings`)
       and existing exclusive-arc constraints.
- D-3: Adds mutable `ingestion_events.processing_outcome` column so stale updates can be marked
       `processing_status = 'PROCESSED'` with `processing_outcome = 'STALE_UPDATE_IGNORED'`
       without mutating immutable identity/payload columns or altering `trg_ingestion_events_immutable`.
- D-4: Strictly scoped to migration 0006 (supplier foundation + shared mapping lifecycle +
       ingestion_events.processing_outcome). Zero contract-versioning changes (deferred to 0007).
- D-5/D-6: Source ownership & provenance columns on `suppliers`; no unrestricted override fields.

Revision ID note: uses `0006_supplier_foundation` (24 chars) to remain safely within
Alembic's default `alembic_version.version_num VARCHAR(32)` column width.

Revision ID: 0006_supplier_foundation
Revises: 0005_services_assurance
Create Date: 2026-12-17
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_supplier_foundation"
down_revision = "0005_services_assurance"
branch_labels = None
depends_on = None

_SUPPLIER_NULLABLE_COLUMNS = (
    ("duns_number", sa.String(length=64)),
    ("tax_id", sa.String(length=100)),
    ("category", sa.String(length=120)),
    ("tier", sa.String(length=64)),
    ("country", sa.String(length=100)),
    ("region", sa.String(length=100)),
    ("headquarters", sa.String(length=255)),
    ("account_owner", sa.String(length=200)),
)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()
    json_default = sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'")

    # ── 1. suppliers: provenance, identity, sync & minimal-ERP nullability ───
    op.add_column("suppliers", sa.Column("legal_entity_id", sa.Uuid(), nullable=True))
    op.add_column("suppliers", sa.Column("normalized_name", sa.String(length=255), nullable=True))
    op.add_column(
        "suppliers",
        sa.Column("record_origin", sa.String(length=16), nullable=False, server_default="MANUAL"),
    )
    op.add_column("suppliers", sa.Column("source_system_id", sa.Uuid(), nullable=True))
    op.add_column("suppliers", sa.Column("external_record_id", sa.String(length=160), nullable=True))
    op.add_column("suppliers", sa.Column("external_version", sa.String(length=64), nullable=True))
    op.add_column("suppliers", sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("suppliers", sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("suppliers", sa.Column("last_source_payload_sha256", sa.String(length=64), nullable=True))
    op.add_column(
        "suppliers",
        sa.Column("sync_status", sa.String(length=24), nullable=False, server_default="UNSYNCED"),
    )
    op.add_column(
        "suppliers",
        sa.Column(
            "identity_verification_status",
            sa.String(length=24),
            nullable=False,
            server_default="UNVERIFIED",
        ),
    )
    op.add_column(
        "suppliers",
        sa.Column("candidate_review_status", sa.String(length=24), nullable=False, server_default="NONE"),
    )
    op.add_column(
        "suppliers",
        sa.Column("provenance_metadata", json_type, nullable=False, server_default=json_default),
    )
    op.add_column(
        "suppliers",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    for col_name, col_type in _SUPPLIER_NULLABLE_COLUMNS:
        op.alter_column("suppliers", col_name, existing_type=col_type, nullable=True)

    # Backfill normalized_name (candidate discovery only) and updated_at on existing rows
    if is_pg:
        op.execute("SELECT set_config('app.rls_bypass', 'on', true)")
        op.execute(
            """
            UPDATE suppliers
            SET normalized_name = btrim(
                    regexp_replace(
                        regexp_replace(lower(legal_name), '[^a-z0-9\\s]+', ' ', 'g'),
                        '\\s+',
                        ' ',
                        'g'
                    )
                ),
                updated_at = COALESCE(created_at, now())
            WHERE normalized_name IS NULL
            """
        )

    op.create_foreign_key(
        "fk_suppliers_org_legal_entity",
        "suppliers",
        "legal_entities",
        ["organization_id", "legal_entity_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_suppliers_org_source_sys",
        "suppliers",
        "source_systems",
        ["organization_id", "source_system_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_suppliers_record_origin",
        "suppliers",
        "record_origin IN ('MANUAL', 'INTEGRATED', 'SEED')",
    )
    op.create_check_constraint(
        "ck_suppliers_sync_status",
        "suppliers",
        "sync_status IN ('UNSYNCED', 'SYNCED', 'STALE_IGNORED', 'PENDING_REVIEW', 'CONFLICT', 'ERROR')",
    )
    op.create_check_constraint(
        "ck_suppliers_identity_verification_status",
        "suppliers",
        "identity_verification_status IN ('UNVERIFIED', 'VERIFIED', 'CANDIDATE_REVIEW', 'REJECTED')",
    )
    op.create_check_constraint(
        "ck_suppliers_candidate_review_status",
        "suppliers",
        "candidate_review_status IN ('NONE', 'PENDING_REVIEW', 'RESOLVED', 'CONFLICT')",
    )
    op.create_index(
        "uq_suppliers_org_src_ext_rec",
        "suppliers",
        ["organization_id", "source_system_id", "external_record_id"],
        unique=True,
        postgresql_where=sa.text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
    )
    op.create_index(
        "ix_suppliers_org_normalized_name",
        "suppliers",
        ["organization_id", "normalized_name"],
        unique=False,
    )
    op.create_index(
        "ix_suppliers_org_tax_id",
        "suppliers",
        ["organization_id", "tax_id"],
        unique=False,
        postgresql_where=sa.text("tax_id IS NOT NULL"),
    )
    op.create_index(
        "ix_suppliers_org_duns_number",
        "suppliers",
        ["organization_id", "duns_number"],
        unique=False,
        postgresql_where=sa.text("duns_number IS NOT NULL"),
    )
    op.create_index(
        "ix_suppliers_org_legal_entity",
        "suppliers",
        ["organization_id", "legal_entity_id"],
        unique=False,
        postgresql_where=sa.text("legal_entity_id IS NOT NULL"),
    )

    # ── 2. external_entity_mappings: shared lifecycle & verification fields ──
    op.add_column(
        "external_entity_mappings",
        sa.Column("mapping_status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
    )
    op.add_column(
        "external_entity_mappings",
        sa.Column("is_primary_source", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("external_entity_mappings", sa.Column("verified_by_id", sa.Uuid(), nullable=True))
    op.add_column(
        "external_entity_mappings",
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "external_entity_mappings",
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("external_entity_mappings", sa.Column("deactivated_by_id", sa.Uuid(), nullable=True))
    op.add_column("external_entity_mappings", sa.Column("deactivation_reason", sa.Text(), nullable=True))
    op.add_column(
        "external_entity_mappings",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.add_column(
        "external_entity_mappings",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    if is_pg:
        op.execute(
            """
            UPDATE external_entity_mappings
            SET created_at = COALESCE(first_seen_at, now()),
                updated_at = COALESCE(last_matched_at, first_seen_at, now()),
                verified_at = CASE WHEN verified = TRUE AND verified_at IS NULL THEN COALESCE(last_matched_at, now()) ELSE verified_at END
            """
        )

    op.create_foreign_key(
        "fk_ext_mapping_org_verifier",
        "external_entity_mappings",
        "users",
        ["organization_id", "verified_by_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_ext_mapping_org_deactivator",
        "external_entity_mappings",
        "users",
        ["organization_id", "deactivated_by_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_ext_mapping_status",
        "external_entity_mappings",
        "mapping_status IN ('ACTIVE', 'INACTIVE', 'DEPRECATED', 'MERGED')",
    )
    op.create_index(
        "uq_ext_mapping_org_supplier_primary",
        "external_entity_mappings",
        ["organization_id", "supplier_id"],
        unique=True,
        postgresql_where=sa.text("is_primary_source = TRUE AND mapping_status = 'ACTIVE'"),
    )
    op.create_index(
        "ix_ext_mapping_org_status",
        "external_entity_mappings",
        ["organization_id", "mapping_status", "verified"],
        unique=False,
    )

    # ── 3. external_master_mappings: shared lifecycle fields (arc preserved) ─
    op.add_column(
        "external_master_mappings",
        sa.Column("mapping_status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
    )
    op.add_column(
        "external_master_mappings",
        sa.Column("is_primary_source", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "external_master_mappings",
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("external_master_mappings", sa.Column("deactivated_by_id", sa.Uuid(), nullable=True))
    op.add_column("external_master_mappings", sa.Column("deactivation_reason", sa.Text(), nullable=True))
    op.add_column(
        "external_master_mappings",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    if is_pg:
        op.execute(
            """
            UPDATE external_master_mappings
            SET updated_at = COALESCE(last_matched_at, first_seen_at, now())
            """
        )

    op.create_foreign_key(
        "fk_ext_master_map_org_deactivator",
        "external_master_mappings",
        "users",
        ["organization_id", "deactivated_by_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_ext_master_map_status",
        "external_master_mappings",
        "mapping_status IN ('ACTIVE', 'INACTIVE', 'DEPRECATED', 'MERGED')",
    )
    op.create_index(
        "ix_ext_master_map_org_status",
        "external_master_mappings",
        ["organization_id", "entity_type", "mapping_status", "verified"],
        unique=False,
    )

    # ── 4. ingestion_events: explicit mutable processing_outcome (D-3) ───────
    op.add_column(
        "ingestion_events",
        sa.Column("processing_outcome", sa.String(length=32), nullable=True),
    )
    op.create_check_constraint(
        "ck_ingestion_events_outcome",
        "ingestion_events",
        "processing_outcome IS NULL OR processing_outcome IN ("
        "'INSERTED', 'UPDATED', 'STALE_UPDATE_IGNORED', 'DUPLICATE_IGNORED', 'QUARANTINED', 'NO_OP')",
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("SELECT set_config('app.rls_bypass', 'on', true)")

    # ── 4. ingestion_events ──────────────────────────────────────────────────
    op.drop_constraint("ck_ingestion_events_outcome", "ingestion_events", type_="check")
    op.drop_column("ingestion_events", "processing_outcome")

    # ── 3. external_master_mappings ──────────────────────────────────────────
    op.drop_index("ix_ext_master_map_org_status", table_name="external_master_mappings")
    op.drop_constraint("ck_ext_master_map_status", "external_master_mappings", type_="check")
    op.drop_constraint("fk_ext_master_map_org_deactivator", "external_master_mappings", type_="foreignkey")
    op.drop_column("external_master_mappings", "updated_at")
    op.drop_column("external_master_mappings", "deactivation_reason")
    op.drop_column("external_master_mappings", "deactivated_by_id")
    op.drop_column("external_master_mappings", "deactivated_at")
    op.drop_column("external_master_mappings", "is_primary_source")
    op.drop_column("external_master_mappings", "mapping_status")

    # ── 2. external_entity_mappings ──────────────────────────────────────────
    op.drop_index("ix_ext_mapping_org_status", table_name="external_entity_mappings")
    op.drop_index("uq_ext_mapping_org_supplier_primary", table_name="external_entity_mappings")
    op.drop_constraint("ck_ext_mapping_status", "external_entity_mappings", type_="check")
    op.drop_constraint("fk_ext_mapping_org_deactivator", "external_entity_mappings", type_="foreignkey")
    op.drop_constraint("fk_ext_mapping_org_verifier", "external_entity_mappings", type_="foreignkey")
    op.drop_column("external_entity_mappings", "updated_at")
    op.drop_column("external_entity_mappings", "created_at")
    op.drop_column("external_entity_mappings", "deactivation_reason")
    op.drop_column("external_entity_mappings", "deactivated_by_id")
    op.drop_column("external_entity_mappings", "deactivated_at")
    op.drop_column("external_entity_mappings", "verified_at")
    op.drop_column("external_entity_mappings", "verified_by_id")
    op.drop_column("external_entity_mappings", "is_primary_source")
    op.drop_column("external_entity_mappings", "mapping_status")

    # ── 1. suppliers ─────────────────────────────────────────────────────────
    op.drop_index("ix_suppliers_org_legal_entity", table_name="suppliers")
    op.drop_index("ix_suppliers_org_duns_number", table_name="suppliers")
    op.drop_index("ix_suppliers_org_tax_id", table_name="suppliers")
    op.drop_index("ix_suppliers_org_normalized_name", table_name="suppliers")
    op.drop_index("uq_suppliers_org_src_ext_rec", table_name="suppliers")
    op.drop_constraint("ck_suppliers_candidate_review_status", "suppliers", type_="check")
    op.drop_constraint("ck_suppliers_identity_verification_status", "suppliers", type_="check")
    op.drop_constraint("ck_suppliers_sync_status", "suppliers", type_="check")
    op.drop_constraint("ck_suppliers_record_origin", "suppliers", type_="check")
    op.drop_constraint("fk_suppliers_org_source_sys", "suppliers", type_="foreignkey")
    op.drop_constraint("fk_suppliers_org_legal_entity", "suppliers", type_="foreignkey")

    # Coalesce any NULLs introduced by minimal ERP payloads before restoring NOT NULL
    for col_name, col_type in _SUPPLIER_NULLABLE_COLUMNS:
        op.execute(sa.text(f"UPDATE suppliers SET {col_name} = '' WHERE {col_name} IS NULL"))
        op.alter_column("suppliers", col_name, existing_type=col_type, nullable=False)

    op.drop_column("suppliers", "updated_at")
    op.drop_column("suppliers", "provenance_metadata")
    op.drop_column("suppliers", "candidate_review_status")
    op.drop_column("suppliers", "identity_verification_status")
    op.drop_column("suppliers", "sync_status")
    op.drop_column("suppliers", "last_source_payload_sha256")
    op.drop_column("suppliers", "last_synced_at")
    op.drop_column("suppliers", "source_updated_at")
    op.drop_column("suppliers", "external_version")
    op.drop_column("suppliers", "external_record_id")
    op.drop_column("suppliers", "source_system_id")
    op.drop_column("suppliers", "record_origin")
    op.drop_column("suppliers", "normalized_name")
    op.drop_column("suppliers", "legal_entity_id")
