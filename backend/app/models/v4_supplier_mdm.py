"""SCC V4 Wave 2 ORM Models — 3-Tier Supplier Identity, Site Approvals & Merge Review (D02 / X01 / X07 / Q02).

Additive V4 canonical supplier hierarchy bridged cleanly to existing `suppliers` and `plants`
with composite tenant FKs, RLS ENABLE+FORCE, jurisdictional identifiers (no global tax-ID uniqueness),
and human-reviewed identity merge candidates.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class V4SupplierGroupORM(Base):
    __tablename__ = "v4_supplier_groups"
    __table_args__ = (
        UniqueConstraint("organization_id", "group_code", name="uq_v4_sup_grp_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_sup_grp_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    group_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    headquarters_country_code: Mapped[str] = mapped_column(
        String(2), ForeignKey("v4_ref_countries.code"), nullable=False, default="US"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4SupplierLegalEntityORM(Base):
    __tablename__ = "v4_supplier_legal_entities"
    __table_args__ = (
        UniqueConstraint("organization_id", "entity_code", name="uq_v4_sup_le_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_sup_le_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_group_id"],
            ["v4_supplier_groups.organization_id", "v4_supplier_groups.id"],
            name="fk_v4_sup_le_group_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "legacy_supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_v4_sup_le_legacy_supplier_tenant",
        ),
        Index("ix_v4_sup_le_org_legacy", "organization_id", "legacy_supplier_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    supplier_group_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    legacy_supplier_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    entity_code: Mapped[str] = mapped_column(String(64), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(240), nullable=False)
    country_code: Mapped[str] = mapped_column(
        String(2), ForeignKey("v4_ref_countries.code"), nullable=False, default="US"
    )
    jurisdictional_tax_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    duns_number: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4SupplierSiteORM(Base):
    __tablename__ = "v4_supplier_sites"
    __table_args__ = (
        UniqueConstraint("organization_id", "site_code", name="uq_v4_sup_site_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_sup_site_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_sup_site_le_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    supplier_legal_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    site_type: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUFACTURING")
    country_code: Mapped[str] = mapped_column(
        String(2), ForeignKey("v4_ref_countries.code"), nullable=False, default="US"
    )
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4SupplierSiteApprovalORM(Base):
    """Site/category/buyer-scoped supplier approvals & quality certifications (X01, Q02)."""

    __tablename__ = "v4_supplier_site_approvals"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_v4_sup_site_app_pk"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_site_id"],
            ["v4_supplier_sites.organization_id", "v4_supplier_sites.id"],
            name="fk_v4_sup_app_site_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_v4_sup_app_plant_tenant",
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_v4_sup_app_valid_range",
        ),
        Index("ix_v4_sup_app_org_site", "organization_id", "supplier_site_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    supplier_site_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    plant_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    approval_scope: Mapped[str] = mapped_column(String(120), nullable=False, default="GENERAL")
    certificate_type: Mapped[str] = mapped_column(String(64), nullable=False, default="IATF_16949")
    certificate_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="APPROVED")


class V4SupplierIdentifierORM(Base):
    """Jurisdictional supplier identifiers (VAT, EIN, GSTIN, DUNS, ERP Vendor ID) per D02."""

    __tablename__ = "v4_supplier_identifiers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_sup_id_le_tenant",
        ),
        UniqueConstraint(
            "organization_id",
            "supplier_legal_entity_id",
            "id_type",
            "jurisdiction_code",
            "id_value",
            name="uq_v4_sup_ident_scoped",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    supplier_legal_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    id_type: Mapped[str] = mapped_column(String(48), nullable=False)
    jurisdiction_code: Mapped[str] = mapped_column(String(16), nullable=False, default="US")
    id_value: Mapped[str] = mapped_column(String(120), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNVERIFIED")
    source_system: Mapped[str] = mapped_column(String(64), nullable=False, default="MANUAL")


class V4IdentityMergeCandidateORM(Base):
    """Human-reviewed identity deduplication & merge candidate queue (D02, X07)."""

    __tablename__ = "v4_identity_merge_candidates"
    __table_args__ = (
        CheckConstraint("source_entity_id <> target_entity_id", name="ck_v4_merge_distinct_entities"),
        CheckConstraint("match_score >= 0 AND match_score <= 1", name="ck_v4_merge_score_range"),
        CheckConstraint(
            "status IN ('PENDING_REVIEW', 'APPROVED_MERGE', 'REJECTED', 'MERGED')",
            name="ck_v4_merge_status",
        ),
        Index("ix_v4_merge_cand_org_status", "organization_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    entity_domain: Mapped[str] = mapped_column(String(48), nullable=False, default="SUPPLIER_LEGAL_ENTITY")
    source_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    target_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    match_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    match_reasons_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    proposed_by_actor: Mapped[str] = mapped_column(String(120), nullable=False, default="SYSTEM")
    reviewed_by_actor_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
