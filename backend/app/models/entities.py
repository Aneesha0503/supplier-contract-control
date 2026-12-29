from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.canonical import iso_4217_check_sql

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    default_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    default_timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="America/Chicago")
    retention_years: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    legal_entities: Mapped[list[LegalEntity]] = relationship(back_populates="organization")
    plants: Mapped[list[Plant]] = relationship(back_populates="organization")
    users: Mapped[list[User]] = relationship(back_populates="organization")


class LegalEntity(Base):
    __tablename__ = "legal_entities"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_legal_entities_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_legal_entities_org_code"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    tax_registration: Mapped[str] = mapped_column(String(100), nullable=False)
    functional_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="legal_entities")
    plants: Mapped[list[Plant]] = relationship(back_populates="legal_entity", overlaps="plants")


class Plant(Base):
    __tablename__ = "plants"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_plants_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_plants_org_code"),
        ForeignKeyConstraint(
            ["organization_id", "legal_entity_id"],
            ["legal_entities.organization_id", "legal_entities.id"],
            name="fk_plants_org_legal_entity",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    legal_entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="America/Chicago")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    organization: Mapped[Organization] = relationship(
        back_populates="plants", overlaps="legal_entity,plants"
    )
    legal_entity: Mapped[LegalEntity] = relationship(
        back_populates="plants",
        foreign_keys=[organization_id, legal_entity_id],
        overlaps="organization,plants",
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_users_org_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="users")


class RevokedToken(Base):
    """Persistent JWT revocation ledger keyed by JWT ID (jti)."""

    __tablename__ = "revoked_tokens"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            name="fk_revoked_tokens_org_user",
            ondelete="RESTRICT",
        ),
    )

    jti: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    reason: Mapped[str] = mapped_column(String(120), nullable=False, default="user_logout")


class LoginAttempt(Base):
    """Persistent login attempt ledger for brute-force rate limiting."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_email_ip_time", "email", "client_ip", "attempted_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    client_ip: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class OrganizationSetting(Base):
    __tablename__ = "organization_settings"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_org_settings_org_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    price_variance_tolerance_pct: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("1.5000")
    )
    quantity_shortfall_tolerance_pct: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("2.0000")
    )
    auto_escalate_threshold_usd: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("25000.0000")
    )
    dual_approval_threshold_usd: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("50000.0000")
    )
    default_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    erp_sync_schedule: Mapped[str] = mapped_column(String(64), nullable=False, default="Every 4 Hours")
    notify_procurement_leads: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_plant_controllers: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_suppliers_org_id"),
        UniqueConstraint("organization_id", "code", name="uq_suppliers_org_code"),
        ForeignKeyConstraint(
            ["organization_id", "legal_entity_id"],
            ["legal_entities.organization_id", "legal_entities.id"],
            name="fk_suppliers_org_legal_entity",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_suppliers_org_source_sys",
            ondelete="RESTRICT",
        ),
        CheckConstraint("annual_contracted_spend >= 0", name="ck_suppliers_spend_nonneg"),
        CheckConstraint(
            "record_origin IN ('MANUAL', 'INTEGRATED', 'SEED')",
            name="ck_suppliers_record_origin",
        ),
        CheckConstraint(
            "sync_status IN ('UNSYNCED', 'SYNCED', 'STALE_IGNORED', 'PENDING_REVIEW', 'CONFLICT', 'ERROR')",
            name="ck_suppliers_sync_status",
        ),
        CheckConstraint(
            "identity_verification_status IN ('UNVERIFIED', 'VERIFIED', 'CANDIDATE_REVIEW', 'REJECTED')",
            name="ck_suppliers_identity_verification_status",
        ),
        CheckConstraint(
            "candidate_review_status IN ('NONE', 'PENDING_REVIEW', 'RESOLVED', 'CONFLICT')",
            name="ck_suppliers_candidate_review_status",
        ),
        Index(
            "uq_suppliers_org_src_ext_rec",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
        Index("ix_suppliers_org_normalized_name", "organization_id", "normalized_name"),
        Index(
            "ix_suppliers_org_tax_id",
            "organization_id",
            "tax_id",
            postgresql_where=text("tax_id IS NOT NULL"),
        ),
        Index(
            "ix_suppliers_org_duns_number",
            "organization_id",
            "duns_number",
            postgresql_where=text("duns_number IS NOT NULL"),
        ),
        Index(
            "ix_suppliers_org_legal_entity",
            "organization_id",
            "legal_entity_id",
            postgresql_where=text("legal_entity_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    legal_entity_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Candidate discovery only — NEVER used to establish identity or auto-merge (Decision D-1)
    normalized_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    duns_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tax_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    tier: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Active")
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="Low")
    country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    headquarters: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    plants_served: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    annual_contracted_spend: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    compliance_score_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("98.00")
    )
    on_time_delivery_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("97.50")
    )
    quality_acceptance_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("99.00")
    )
    last_audit_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    primary_contact: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    account_owner: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    iso_certifications: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Task 2D.4.2 supplier provenance, identity & synchronization columns
    record_origin: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_source_payload_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNSYNCED")
    identity_verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNVERIFIED")
    candidate_review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="NONE")
    provenance_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    contracts: Mapped[list[Contract]] = relationship(back_populates="supplier")
    external_mappings: Mapped[list[ExternalEntityMapping]] = relationship(back_populates="supplier")


class ExternalEntityMapping(Base):
    __tablename__ = "external_entity_mappings"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "source_system",
            "external_vendor_id",
            name="uq_ext_mapping_org_sys_vendor",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_ext_mapping_org_supplier",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_ext_mapping_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ext_mapping_org_verifier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "deactivated_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_ext_mapping_org_deactivator",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "mapping_status IN ('ACTIVE', 'INACTIVE', 'DEPRECATED', 'MERGED')",
            name="ck_ext_mapping_status",
        ),
        Index(
            "uq_ext_mapping_org_src_vendor",
            "organization_id",
            "source_system_id",
            "external_vendor_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL"),
        ),
        Index(
            "uq_ext_mapping_org_supplier_primary",
            "organization_id",
            "supplier_id",
            unique=True,
            postgresql_where=text("is_primary_source = TRUE AND mapping_status = 'ACTIVE'"),
        ),
        Index(
            "ix_ext_mapping_org_status",
            "organization_id",
            "mapping_status",
            "verified",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    external_vendor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    external_contract_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    business_unit: Mapped[str] = mapped_column(String(120), nullable=False)
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sync_cadence: Mapped[str] = mapped_column(String(64), nullable=False, default="Every 4 Hours")
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_matched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Task 2B additive supplier-only source provenance columns
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    # Task 2D.4.2 shared mapping lifecycle & verification provenance columns
    mapping_status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    is_primary_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    deactivation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    supplier: Mapped[Supplier] = relationship(
        back_populates="external_mappings",
        foreign_keys=[organization_id, supplier_id],
    )


class Contract(Base):
    __tablename__ = "contracts"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_contracts_org_id"),
        UniqueConstraint("organization_id", "contract_number", name="uq_contracts_org_number"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_contracts_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "legal_entity_id"],
            ["legal_entities.organization_id", "legal_entities.id"],
            name="fk_contracts_org_legal_entity",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "parent_contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_contracts_org_parent",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_contracts_org_src_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "id", "current_version_id"],
            ["contract_versions.organization_id", "contract_versions.contract_id", "contract_versions.id"],
            name="fk_contracts_org_current_ver",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint("total_contract_value >= 0", name="ck_contracts_tcv_nonneg"),
        CheckConstraint("ytd_invoiced_spend >= 0", name="ck_contracts_ytd_nonneg"),
        CheckConstraint(
            "record_origin IN ('MANUAL', 'INTEGRATED', 'SEED')",
            name="ck_contracts_record_origin",
        ),
        CheckConstraint(
            "sync_status IN ('UNSYNCED', 'SYNCED', 'STALE_IGNORED', 'PENDING_REVIEW', 'CONFLICT', 'ERROR')",
            name="ck_contracts_sync_status",
        ),
        Index(
            "uq_contracts_org_src_ext_rec",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
        Index(
            "ix_contracts_org_parent",
            "organization_id",
            "parent_contract_id",
            postgresql_where=text("parent_contract_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    legal_entity_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    parent_contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    current_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contract_number: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    contract_type: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Active")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    total_contract_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    ytd_invoiced_spend: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiration_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    renewal_notice_days: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    auto_renew: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payment_terms: Mapped[str] = mapped_column(String(64), nullable=False, default="Net 45")
    covered_plants: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    contract_owner: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    legal_reviewer: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    compliance_score_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("98.00")
    )
    price_schedule: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    sla_terms: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    record_origin: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_source_payload_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(24), nullable=False, default="UNSYNCED")
    provenance_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    supplier: Mapped[Supplier] = relationship(
        back_populates="contracts",
        foreign_keys=[organization_id, supplier_id],
        overlaps="current_version",
    )
    versions: Mapped[list[ContractVersion]] = relationship(
        back_populates="contract",
        foreign_keys="[ContractVersion.organization_id, ContractVersion.contract_id]",
        overlaps="current_version,contracts,supplier",
    )
    current_version: Mapped[Optional[ContractVersion]] = relationship(
        foreign_keys=[organization_id, id, current_version_id],
        primaryjoin="and_(Contract.organization_id == ContractVersion.organization_id, Contract.id == ContractVersion.contract_id, Contract.current_version_id == ContractVersion.id)",
        viewonly=True,
        overlaps="versions,contract,contracts,supplier",
    )
    amendments: Mapped[list[ContractAmendment]] = relationship(
        back_populates="contract",
        foreign_keys="[ContractAmendment.organization_id, ContractAmendment.contract_id]",
        overlaps="supplier,contracts,versions",
    )
    obligations: Mapped[list[Obligation]] = relationship(
        back_populates="contract",
        overlaps="supplier,contracts,versions,amendments",
    )


class ContractAmendment(Base):
    """Amendment workflow record staging draft, reviewed, approved, executed, rejected & withdrawn changes."""

    __tablename__ = "contract_amendments"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_contract_amendments_org_id"),
        UniqueConstraint(
            "organization_id",
            "contract_id",
            "amendment_code",
            name="uq_contract_amendments_org_ctr_code",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_amd_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "target_base_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_amd_org_base_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "resulting_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_amd_org_res_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_amd_org_src_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_amd_org_ing_evt",
            ondelete="SET NULL (ingested_event_id)",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_amd_org_src_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "executed_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_amd_org_exec_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "submitted_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_submitter",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "reviewed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_reviewer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "approved_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_approver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "executed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_amd_org_executor",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "amendment_kind IN ('AMENDMENT', 'RENEWAL', 'TERMINATION', 'CORRECTION')",
            name="ck_amd_kind",
        ),
        CheckConstraint(
            "amendment_state IN ('DRAFT', 'RECEIVED', 'UNDER_REVIEW', 'APPROVED', 'EXECUTED', "
            "'SCHEDULED', 'EFFECTIVE', 'SUPERSEDED', 'REJECTED', 'WITHDRAWN')",
            name="ck_amd_state",
        ),
        CheckConstraint(
            "origin_type IN ('INTEGRATION', 'AI_EXTRACTED', 'MANUAL_FALLBACK')",
            name="ck_amd_origin_type",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_amd_dates",
        ),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_amd_currency_iso4217"),
        CheckConstraint(
            "executed_by_id IS NULL OR submitted_by_id IS NULL "
            "OR origin_type <> 'MANUAL_FALLBACK' OR executed_by_id <> submitted_by_id",
            name="ck_amd_sod_exec_submitter",
        ),
        Index(
            "uq_contract_amendments_org_src_ext",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
        Index(
            "ix_contract_amendments_org_ctr_state",
            "organization_id",
            "contract_id",
            "amendment_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    target_base_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    resulting_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    amendment_code: Mapped[str] = mapped_column(String(64), nullable=False)
    proposed_version_number: Mapped[str] = mapped_column(String(32), nullable=False)
    amendment_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="AMENDMENT")
    amendment_state: Mapped[str] = mapped_column(String(32), nullable=False, default="RECEIVED")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    change_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    commercial_delta: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    modified_clauses: Mapped[list[Any]] = mapped_column(JSONVariant, nullable=False, default=list)
    proposed_terms_delta: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    origin_type: Mapped[str] = mapped_column(String(24), nullable=False, default="INTEGRATION")
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    source_payload_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    executed_document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    submitted_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reviewed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    approved_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    executed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    legal_approver: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    contract: Mapped[Contract] = relationship(
        back_populates="amendments",
        foreign_keys=[organization_id, contract_id],
        overlaps="supplier,contracts,versions,obligations",
    )


class ContractVersion(Base):
    __tablename__ = "contract_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_contract_versions_org_id"),
        UniqueConstraint("organization_id", "contract_id", "id", name="uq_contract_versions_org_ctr_id"),
        UniqueConstraint("organization_id", "contract_id", "version_number", name="uq_contract_versions_ver"),
        UniqueConstraint("organization_id", "contract_id", "sequence_number", name="uq_contract_versions_seq"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_contract_versions_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supersedes_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_cv_org_supersedes",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "originating_amendment_id"],
            ["contract_amendments.organization_id", "contract_amendments.id"],
            name="fk_cv_org_amendment",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
        ),
        ForeignKeyConstraint(
            ["organization_id", "executed_document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_cv_org_exec_doc",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_cv_org_src_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ingested_event_id"],
            ["ingestion_events.organization_id", "ingestion_events.id"],
            name="fk_cv_org_ing_evt",
            ondelete="SET NULL (ingested_event_id)",
        ),
        ForeignKeyConstraint(
            ["organization_id", "created_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_cv_org_creator",
            ondelete="RESTRICT",
        ),
        CheckConstraint("sequence_number >= 1", name="ck_cv_sequence_pos"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_cv_dates",
        ),
        CheckConstraint(
            "version_kind IN ('BASE', 'AMENDMENT', 'RENEWAL', 'TERMINATION', 'CORRECTION')",
            name="ck_cv_version_kind",
        ),
        CheckConstraint(
            "version_status IN ('SCHEDULED', 'EFFECTIVE', 'SUPERSEDED', 'TERMINATED')",
            name="ck_cv_version_status",
        ),
        CheckConstraint(
            "snapshot_provenance IN ('SOURCE_VERIFIED', 'BASELINE_CAPTURED', 'INFERRED_UNVERIFIED')",
            name="ck_cv_snapshot_provenance",
        ),
        CheckConstraint(
            "record_origin IN ('MANUAL', 'INTEGRATED', 'SEED')",
            name="ck_cv_record_origin",
        ),
        CheckConstraint("total_contract_value_snapshot >= 0", name="ck_cv_tcv_nonneg"),
        CheckConstraint(iso_4217_check_sql("currency"), name="ck_cv_currency_iso4217"),
        CheckConstraint(
            "NOT is_current OR version_status = 'EFFECTIVE'",
            name="ck_cv_current_must_be_effective",
        ),
        Index(
            "uq_contract_versions_org_ctr_current",
            "organization_id",
            "contract_id",
            unique=True,
            postgresql_where=text("is_current = TRUE"),
        ),
        Index(
            "uq_contract_versions_org_src_ext",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_number: Mapped[str] = mapped_column(String(32), nullable=False)
    amendment_code: Mapped[str] = mapped_column(String(64), nullable=False)
    version_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="BASE")
    version_status: Mapped[str] = mapped_column(String(24), nullable=False, default="EFFECTIVE")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supersedes_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    originating_amendment_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Executed Active")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Signed commercial delta: negative allowed for price reductions / credit amendments
    commercial_delta: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    clause_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    executed_document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    executed_document_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    legal_approver: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    modified_clauses: Mapped[list[Any]] = mapped_column(JSONVariant, nullable=False, default=list)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    total_contract_value_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    payment_terms_snapshot: Mapped[str] = mapped_column(String(64), nullable=False, default="Net 45")
    covered_plants_snapshot: Mapped[list[Any]] = mapped_column(JSONVariant, nullable=False, default=list)
    price_schedule_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )
    sla_terms_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )
    header_terms_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    obligations_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )
    snapshot_provenance: Mapped[str] = mapped_column(
        String(24), nullable=False, default="BASELINE_CAPTURED"
    )
    record_origin: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    source_payload_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ingested_event_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    contract: Mapped[Contract] = relationship(
        back_populates="versions",
        foreign_keys=[organization_id, contract_id],
        overlaps="current_version,supplier,contracts,amendments,obligations",
    )


class Obligation(Base):
    __tablename__ = "obligations"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_obligations_org_id"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_obligations_org_contract",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_obligations_org_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_obligations_org_verifier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "proposed_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_obligations_org_proposer",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "superseded_by_obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_obligations_org_superseded_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("estimated_exposure >= 0", name="ck_obligations_exposure_nonneg"),
        CheckConstraint(
            "lifecycle_state IN ('DETECTED','EXTRACTED','PENDING_REVIEW','APPROVED','ACTIVE',"
            "'SUSPENDED','FULFILLED','BREACHED','EXPIRED','SUPERSEDED','REJECTED','WITHDRAWN')",
            name="ck_obligations_lifecycle_state",
        ),
        CheckConstraint(
            "authority_status IN ('AUTHORITATIVE','PENDING_EXECUTION','PENDING_EFFECTIVE_DATE',"
            "'PENDING_REVIEW','CONFLICTED','SUPERSEDED','EXPIRED','UNVERIFIED')",
            name="ck_obligations_authority_status",
        ),
        CheckConstraint(
            "verified_by_id IS NULL OR proposed_by_id IS NULL OR verified_by_id <> proposed_by_id",
            name="ck_obligations_sod_proposer_verifier",
        ),
        Index(
            "uq_obligations_org_extraction_candidate",
            "organization_id",
            "extraction_candidate_id",
            unique=True,
            postgresql_where=text("extraction_candidate_id IS NOT NULL"),
        ),
        Index(
            "ix_obligations_org_contract_state",
            "organization_id",
            "contract_id",
            "lifecycle_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    clause_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    threshold: Mapped[str] = mapped_column(String(255), nullable=False)
    actual_performance: Mapped[str] = mapped_column(String(255), nullable=False, default="Pending baseline")
    verification_frequency: Mapped[str] = mapped_column(String(64), nullable=False, default="Monthly")
    financial_penalty_rule: Mapped[str] = mapped_column(Text, nullable=False, default="")
    activation_state: Mapped[str] = mapped_column(
        String(64), nullable=False, default="DRAFT_AI_EXTRACTED"
    )
    compliance_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Pending Verification"
    )
    estimated_exposure: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Additive Migration 0010 Contract Knowledge & Obligation Lifecycle columns
    lifecycle_state: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    authority_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING_REVIEW")
    origin_type: Mapped[str] = mapped_column(String(32), nullable=False, default="AI_EXTRACTED")
    responsible_party: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    beneficiary: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    expected_action: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    expected_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    expected_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    unit_of_measurement: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source_document_ref: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    extraction_run_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    extraction_candidate_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    proposed_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    superseded_by_obligation_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    supersedes_obligation_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    provenance_json: Mapped[list[Any]] = mapped_column(JSONVariant, nullable=False, default=list)
    correction_history_json: Mapped[list[Any]] = mapped_column(JSONVariant, nullable=False, default=list)
    approval_rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version_stamp: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    contract: Mapped[Contract] = relationship(
        back_populates="obligations",
        foreign_keys=[organization_id, contract_id],
    )


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_documents_org_id"),
        UniqueConstraint("organization_id", "document_code", name="uq_documents_org_code"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_documents_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_documents_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "superseded_by_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_documents_org_superseded",
            ondelete="RESTRICT",
        ),
        # Task 2B additive native composite FKs (zero polymorphic columns)
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_documents_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_documents_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_documents_org_grn",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "quality_inspection_id"],
            ["quality_inspections.organization_id", "quality_inspections.id"],
            name="fk_documents_org_qms_insp",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_documents_org_invoice",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "email_message_id"],
            ["supplier_email_messages.organization_id", "supplier_email_messages.id"],
            name="fk_documents_org_email",
            ondelete="RESTRICT",
        ),
        # Task 2D.2a additive native composite FKs for Services canonical evidence
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_documents_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_documents_org_ses",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "milestone_id"],
            ["service_milestones.organization_id", "service_milestones.id"],
            name="fk_documents_org_milestone",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "sla_measurement_id"],
            ["service_sla_measurements.organization_id", "service_sla_measurements.id"],
            name="fk_documents_org_sla_meas",
            ondelete="RESTRICT",
        ),
        # Task 2D.4.5C-R1 contract versioning & amendment evidence FKs
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_documents_org_contract_ver",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_amendment_id"],
            ["contract_amendments.organization_id", "contract_amendments.id"],
            name="fk_documents_org_contract_amd",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "document_role IN ('EXECUTED_CONTRACT', 'EXECUTED_AMENDMENT', 'PROPOSED_AMENDMENT', "
            "'COMMERCIAL_SCHEDULE', 'SIGNATURE_CERTIFICATE', 'SUPPORTING_EVIDENCE')",
            name="ck_documents_role",
        ),
        CheckConstraint(
            "extraction_provenance IN ('UNEXTRACTED', 'AI_EXTRACTED_UNVERIFIED', 'HUMAN_VERIFIED', 'SOURCE_STRUCTURED')",
            name="ck_documents_extraction_provenance",
        ),
        Index(
            "uq_documents_org_src_ext",
            "organization_id",
            "source_system_id",
            "external_record_id",
            unique=True,
            postgresql_where=text("source_system_id IS NOT NULL AND external_record_id IS NOT NULL"),
        ),
        Index(
            "ix_documents_org_po",
            "organization_id",
            "purchase_order_id",
            postgresql_where=text("purchase_order_id IS NOT NULL"),
        ),
        Index(
            "ix_documents_org_grn",
            "organization_id",
            "goods_receipt_id",
            postgresql_where=text("goods_receipt_id IS NOT NULL"),
        ),
        Index(
            "ix_documents_org_invoice",
            "organization_id",
            "invoice_id",
            postgresql_where=text("invoice_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    document_code: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    plant: Mapped[str] = mapped_column(String(120), nullable=False, default="Global")
    uploaded_by: Mapped[str] = mapped_column(String(200), nullable=False)
    file_size_kb: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0")
    verification_state: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Pending Extraction"
    )
    extracted_clauses_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sha256_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    superseded_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Task 2B additive provenance, object-storage & native canonical transaction FKs
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    external_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False, default="application/pdf")
    storage_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="s3_compatible")
    storage_bucket: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    source_uri: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    goods_receipt_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    quality_inspection_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    invoice_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    email_message_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_sheet_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    milestone_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    sla_measurement_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    contract_amendment_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    document_role: Mapped[str] = mapped_column(String(32), nullable=False, default="SUPPORTING_EVIDENCE")
    extraction_provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="UNEXTRACTED")


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_transactions_org_id"),
        UniqueConstraint("organization_id", "dedupe_hash", name="uq_transactions_org_dedupe"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_transactions_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_transactions_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_transactions_org_plant",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    plant_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    business_module: Mapped[str] = mapped_column(String(64), nullable=False)
    txn_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    external_txn_id: Mapped[str] = mapped_column(String(120), nullable=False)
    po_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    accepted_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    # Signed total_amount: allows negative credit notes / return adjustments
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    dedupe_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_metadata: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AssuranceRun(Base):
    __tablename__ = "assurance_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_assurance_runs_org_id"),
        UniqueConstraint("organization_id", "run_code", name="uq_assurance_runs_org_code"),
        UniqueConstraint("organization_id", "dedupe_key", name="uq_assurance_runs_org_dedupe"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_assurance_runs_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_assurance_runs_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_assurance_runs_org_contract_version",
            ondelete="RESTRICT",
        ),
        # Task 2C.3 additive composite FKs for PO/Invoice financial assurance evaluations
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_assurance_runs_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_assurance_runs_org_invoice",
            ondelete="RESTRICT",
        ),
        # Task 2D.2a additive composite FKs for Services Assurance evaluation targets
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_assurance_runs_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_assurance_runs_org_ses",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "evaluation_scope IN ('CONTRACT', 'PURCHASE_ORDER', 'INVOICE', 'PO_INVOICES', "
            "'SERVICE_WORK_ORDER', 'SERVICE_ENTRY_SHEET', 'SERVICE_PERIOD', 'SERVICE_INVOICE')",
            name="ck_assurance_runs_scope",
        ),
        Index("ix_assurance_runs_org_po", "organization_id", "purchase_order_id"),
        Index("ix_assurance_runs_org_invoice", "organization_id", "invoice_id"),
        Index("ix_assurance_runs_org_wo", "organization_id", "work_order_id"),
        Index("ix_assurance_runs_org_ses", "organization_id", "service_entry_sheet_id"),
        Index("ix_assurance_runs_org_fingerprint", "organization_id", "evidence_fingerprint"),
        Index("ix_assurance_runs_org_ctr_ver", "organization_id", "contract_version_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    # Nullable as of Migration 0004 so POs/invoices missing a governing contract can be evaluated & persisted
    contract_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    run_code: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_point: Mapped[str] = mapped_column(String(64), nullable=False)
    business_module: Mapped[str] = mapped_column(String(64), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    initiated_by: Mapped[str] = mapped_column(String(200), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    calculated_exposure: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dedupe_key: Mapped[str] = mapped_column(String(128), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Task 2C.3 additive columns for deterministic financial assurance persistence & traceability
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    invoice_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    # Task 2D.2a additive Services Assurance evaluation anchors
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_sheet_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    evaluation_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="CONTRACT")
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="2c3.v1")
    evidence_fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    recommended_payable: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    recommended_hold: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    evidence_completeness_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("0.00")
    )
    result_payload: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)

    checks: Mapped[list[AssuranceCheck]] = relationship(back_populates="run")


class AssuranceCheck(Base):
    __tablename__ = "assurance_checks"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_assurance_checks_org_id"),
        UniqueConstraint("organization_id", "dedupe_key", name="uq_assurance_checks_org_dedupe"),
        ForeignKeyConstraint(
            ["organization_id", "run_id"],
            ["assurance_runs.organization_id", "assurance_runs.id"],
            name="fk_assurance_checks_org_run",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_assurance_checks_org_obligation",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "severity IN ('INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_assurance_checks_severity",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    obligation_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    calculated_exposure: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    missing_evidence: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    dedupe_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Task 2C.3 additive columns for versioned rule traceability & evidence provenance
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False, default="2c3.v1")
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)

    run: Mapped[AssuranceRun] = relationship(
        back_populates="checks",
        foreign_keys=[organization_id, run_id],
    )


class AssuranceCase(Base):
    __tablename__ = "assurance_cases"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_cases_org_id"),
        UniqueConstraint("organization_id", "case_number", name="uq_cases_org_number"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_id"],
            ["suppliers.organization_id", "suppliers.id"],
            name="fk_cases_org_supplier",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_cases_org_contract",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_cases_org_obligation",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "check_id"],
            ["assurance_checks.organization_id", "assurance_checks.id"],
            name="fk_cases_org_check",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "owner_id"],
            ["users.organization_id", "users.id"],
            name="fk_cases_org_owner",
            ondelete="RESTRICT",
        ),
        CheckConstraint("claim_amount >= 0", name="ck_cases_claim_nonneg"),
        CheckConstraint("agreed_recovery >= 0", name="ck_cases_recovery_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    obligation_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    check_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    case_number: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    business_module: Mapped[str] = mapped_column(String(64), nullable=False)
    lifecycle_state: Mapped[str] = mapped_column(
        String(48), nullable=False, default="POTENTIAL_EXCEPTION"
    )
    classification: Mapped[str] = mapped_column(
        String(48), nullable=False, default="POTENTIAL_EXCEPTION"
    )
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="High")
    claim_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    agreed_recovery: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    owner_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    owner_name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_resolution_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    clause_citations: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    next_action: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_insufficient_since: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    capa_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    evidence_items: Mapped[list[EvidenceItem]] = relationship(back_populates="assurance_case")
    recovery_claims: Mapped[list[RecoveryClaim]] = relationship(back_populates="assurance_case")
    approvals: Mapped[list[ApprovalWorkflow]] = relationship(back_populates="assurance_case")


class EvidenceItem(Base):
    __tablename__ = "evidence_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_evidence_org_case",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_evidence_org_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "transaction_id"],
            ["transactions.organization_id", "transactions.id"],
            name="fk_evidence_org_transaction",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "verified_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_evidence_org_verifier",
            ondelete="RESTRICT",
        ),
        # Task 2B additive native composite FKs + single-target arc check (zero polymorphic columns)
        ForeignKeyConstraint(
            ["organization_id", "source_system_id"],
            ["source_systems.organization_id", "source_systems.id"],
            name="fk_evidence_org_source_sys",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_id"],
            ["purchase_orders.organization_id", "purchase_orders.id"],
            name="fk_evidence_org_po",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "purchase_order_line_id"],
            ["purchase_order_lines.organization_id", "purchase_order_lines.id"],
            name="fk_evidence_org_po_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_id"],
            ["goods_receipts.organization_id", "goods_receipts.id"],
            name="fk_evidence_org_grn",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "goods_receipt_line_id"],
            ["goods_receipt_lines.organization_id", "goods_receipt_lines.id"],
            name="fk_evidence_org_grn_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "quality_inspection_id"],
            ["quality_inspections.organization_id", "quality_inspections.id"],
            name="fk_evidence_org_qms_insp",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "ncr_id"],
            ["non_conformance_reports.organization_id", "non_conformance_reports.id"],
            name="fk_evidence_org_ncr",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_id"],
            ["supplier_invoices.organization_id", "supplier_invoices.id"],
            name="fk_evidence_org_invoice",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "invoice_line_id"],
            ["supplier_invoice_lines.organization_id", "supplier_invoice_lines.id"],
            name="fk_evidence_org_invoice_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "email_message_id"],
            ["supplier_email_messages.organization_id", "supplier_email_messages.id"],
            name="fk_evidence_org_email",
            ondelete="RESTRICT",
        ),
        # Task 2D.2a additive native composite FKs for Services canonical evidence
        ForeignKeyConstraint(
            ["organization_id", "work_order_id"],
            ["service_work_orders.organization_id", "service_work_orders.id"],
            name="fk_evidence_org_wo",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_sheet_id"],
            ["service_entry_sheets.organization_id", "service_entry_sheets.id"],
            name="fk_evidence_org_ses",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_entry_line_id"],
            ["service_entry_lines.organization_id", "service_entry_lines.id"],
            name="fk_evidence_org_ses_line",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "milestone_id"],
            ["service_milestones.organization_id", "service_milestones.id"],
            name="fk_evidence_org_milestone",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "timesheet_id"],
            ["service_timesheets.organization_id", "service_timesheets.id"],
            name="fk_evidence_org_timesheet",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["service_incidents.organization_id", "service_incidents.id"],
            name="fk_evidence_org_incident",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "sla_measurement_id"],
            ["service_sla_measurements.organization_id", "service_sla_measurements.id"],
            name="fk_evidence_org_sla_meas",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "evidence_role IN ('SUPPORTING', 'CONTRADICTING', 'CONTEXTUAL')",
            name="ck_evidence_role_valid",
        ),
        CheckConstraint(
            "num_nonnulls("
            "purchase_order_id, purchase_order_line_id, goods_receipt_id, goods_receipt_line_id, "
            "quality_inspection_id, ncr_id, invoice_id, invoice_line_id, email_message_id, "
            "work_order_id, service_entry_sheet_id, service_entry_line_id, milestone_id, "
            "timesheet_id, incident_id, sla_measurement_id"
            ") <= 1",
            name="ck_evidence_single_canonical_target",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    case_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    document_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    transaction_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    field_label: Mapped[str] = mapped_column(String(200), nullable=False)
    contract_expectation: Mapped[str] = mapped_column(String(255), nullable=False)
    observed_value: Mapped[str] = mapped_column(String(255), nullable=False)
    source_system: Mapped[str] = mapped_column(String(100), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    provenance_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_by_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Task 2B additive provenance & native canonical target FKs
    source_system_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    evidence_role: Mapped[str] = mapped_column(String(32), nullable=False, default="SUPPORTING")
    external_record_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    source_snapshot: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)
    purchase_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    purchase_order_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    goods_receipt_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    goods_receipt_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    quality_inspection_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    ncr_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    invoice_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    invoice_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    email_message_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    work_order_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_sheet_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    service_entry_line_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    milestone_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    timesheet_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    incident_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    sla_measurement_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)

    assurance_case: Mapped[AssuranceCase] = relationship(
        back_populates="evidence_items",
        foreign_keys=[organization_id, case_id],
    )


class RecoveryClaim(Base):
    __tablename__ = "recovery_claims"
    __table_args__ = (
        UniqueConstraint("organization_id", "claim_ref", name="uq_recovery_claims_org_ref"),
        ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_recovery_org_case",
            ondelete="CASCADE",
        ),
        CheckConstraint("claim_amount > 0", name="ck_recovery_claim_positive"),
        CheckConstraint("recovered_amount >= 0", name="ck_recovery_recovered_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    case_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    claim_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    mechanism: Mapped[str] = mapped_column(String(64), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    claim_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    # Signed adjustment amount: allows negative credit adjustments / commercial offsets
    adjustment_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    recovered_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Identified")
    settlement_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    finance_owner: Mapped[str] = mapped_column(String(200), nullable=False, default="Richard Sterling")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    assurance_case: Mapped[AssuranceCase] = relationship(
        back_populates="recovery_claims",
        foreign_keys=[organization_id, case_id],
    )


class ApprovalWorkflow(Base):
    __tablename__ = "approval_workflows"
    __table_args__ = (
        UniqueConstraint("organization_id", "workflow_code", name="uq_approvals_org_code"),
        ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_approvals_org_case",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "submitted_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_approvals_org_submitter",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "decided_by_id"],
            ["users.organization_id", "users.id"],
            name="fk_approvals_org_decider",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "decided_by_id IS NULL OR decided_by_id <> submitted_by_id",
            name="ck_approvals_segregation_of_duties",
        ),
        CheckConstraint("amount >= 0", name="ck_approvals_amount_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    case_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    workflow_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    workflow_type: Mapped[str] = mapped_column(String(100), nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(255), nullable=False)
    contract_number: Mapped[str] = mapped_column(String(100), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    current_stage: Mapped[str] = mapped_column(String(120), nullable=False, default="Stage 1 — Finance Review")
    approver_role: Mapped[str] = mapped_column(String(64), nullable=False, default="FINANCE_CONTROLLER")
    assigned_approver: Mapped[str] = mapped_column(String(200), nullable=False)
    submitted_by_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    submitted_by_name: Mapped[str] = mapped_column(String(200), nullable=False)
    decided_by_id: Mapped[Optional[UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    decided_by_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Pending Approval")
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sla_due_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    assurance_case: Mapped[Optional[AssuranceCase]] = relationship(
        back_populates="approvals",
        foreign_keys=[organization_id, case_id],
    )


class AuditLog(Base):
    """Append-only immutable audit log table protected by PostgreSQL BEFORE UPDATE/DELETE trigger."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_org_created", "organization_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # Deliberately NOT a composite FK to users so Platform Admin cross-tenant audits can record actor_id cleanly
    actor_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    module: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    plant: Mapped[str] = mapped_column(String(120), nullable=False, default="Global")
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="Success")
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    before_state: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)
    after_state: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "idempotency_key", "endpoint", name="uq_idempotency_org_key_ep"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
