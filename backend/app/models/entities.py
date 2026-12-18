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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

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
        CheckConstraint("annual_contracted_spend >= 0", name="ck_suppliers_spend_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    duns_number: Mapped[str] = mapped_column(String(64), nullable=False)
    tax_id: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(120), nullable=False)
    tier: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Active")
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="Low")
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    region: Mapped[str] = mapped_column(String(100), nullable=False)
    headquarters: Mapped[str] = mapped_column(String(255), nullable=False)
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
    account_owner: Mapped[str] = mapped_column(String(200), nullable=False)
    iso_certifications: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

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
        CheckConstraint("total_contract_value >= 0", name="ck_contracts_tcv_nonneg"),
        CheckConstraint("ytd_invoiced_spend >= 0", name="ck_contracts_ytd_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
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
    expiration_date: Mapped[date] = mapped_column(Date, nullable=False)
    renewal_notice_days: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    auto_renew: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payment_terms: Mapped[str] = mapped_column(String(64), nullable=False, default="Net 45")
    covered_plants: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    contract_owner: Mapped[str] = mapped_column(String(200), nullable=False)
    legal_reviewer: Mapped[str] = mapped_column(String(200), nullable=False)
    compliance_score_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("98.00")
    )
    price_schedule: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    sla_terms: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant, nullable=False, default=list)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    supplier: Mapped[Supplier] = relationship(
        back_populates="contracts",
        foreign_keys=[organization_id, supplier_id],
    )
    versions: Mapped[list[ContractVersion]] = relationship(back_populates="contract")
    obligations: Mapped[list[Obligation]] = relationship(back_populates="contract")


class ContractVersion(Base):
    __tablename__ = "contract_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_contract_versions_org_id"),
        UniqueConstraint("organization_id", "contract_id", "version_number", name="uq_contract_versions_ver"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_contract_versions_org_contract",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    version_number: Mapped[str] = mapped_column(String(32), nullable=False)
    amendment_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Executed Active")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Signed commercial delta: negative allowed for price reductions / credit amendments
    commercial_delta: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    clause_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    contract: Mapped[Contract] = relationship(
        back_populates="versions",
        foreign_keys=[organization_id, contract_id],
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
        CheckConstraint("estimated_exposure >= 0", name="ck_obligations_exposure_nonneg"),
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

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
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    contract_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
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
