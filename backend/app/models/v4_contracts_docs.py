"""SCC V4 Wave 3 ORM Models — Document Versions (X12), Contract Parties (D15-SCH),
Unified Contract Lines (D04/X03), Effective-Dated Pricing Terms (C01/L-04),
Typed Amendment Changes (D05), Amendment Signatories (A03), and Obligation Versions.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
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
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class V4DocumentVersionORM(Base):
    """Immutable file versions separated from logical `documents` asset identity (X12 / L-02)."""

    __tablename__ = "v4_document_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "document_id", "version_number", name="uq_v4_doc_ver_num"),
        UniqueConstraint("organization_id", "id", name="uq_v4_doc_ver_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_v4_doc_ver_document_tenant",
        ),
        CheckConstraint("version_number >= 1", name="ck_v4_doc_ver_num_pos"),
        CheckConstraint("byte_size >= 0", name="ck_v4_doc_ver_size_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    document_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    storage_uri: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False, default="application/pdf")
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ContractPartyORM(Base):
    """Multi-party contract roles with V4 Rule 12 exclusive-arc party entity check (D15-SCH)."""

    __tablename__ = "v4_contract_parties"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_v4_ctr_party_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_v4_ctr_party_contract_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_ctr_party_sup_le_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "corporate_org_id"],
            ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"],
            name="fk_v4_ctr_party_corp_org_tenant",
        ),
        CheckConstraint(
            "((supplier_legal_entity_id IS NOT NULL)::int + (corporate_org_id IS NOT NULL)::int) = 1",
            name="ck_v4_ctr_party_exclusive_arc",
        ),
        CheckConstraint(
            "party_role IN ('BUYER', 'SUPPLIER', 'GUARANTOR', 'CONSORTIUM_LEAD', 'SUBCONTRACTOR', 'DISTRIBUTOR', 'AGENT')",
            name="ck_v4_ctr_party_role",
        ),
        Index("ix_v4_ctr_party_org_ctr", "organization_id", "contract_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    contract_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    party_role: Mapped[str] = mapped_column(String(32), nullable=False)
    supplier_legal_entity_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    corporate_org_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class V4ContractLineORM(Base):
    """Unified goods, services, and hybrid contract lines (D04 / X03)."""

    __tablename__ = "v4_contract_lines"
    __table_args__ = (
        UniqueConstraint("organization_id", "contract_id", "line_number", name="uq_v4_ctr_line_num"),
        UniqueConstraint("organization_id", "id", name="uq_v4_ctr_line_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_v4_ctr_line_contract_tenant",
        ),
        CheckConstraint(
            "line_type IN ('GOODS', 'RECURRING_SERVICE', 'MILESTONE_SERVICE', 'SUBSCRIPTION', 'CAPACITY', 'HYBRID_BUNDLE')",
            name="ck_v4_ctr_line_type",
        ),
        CheckConstraint("unit_price >= 0", name="ck_v4_ctr_line_price_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    contract_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    line_type: Mapped[str] = mapped_column(String(32), nullable=False, default="GOODS")
    item_code: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    uom_code: Mapped[str] = mapped_column(
        String(16), ForeignKey("v4_ref_units_of_measure.code"), nullable=False, default="EA"
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    contracted_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_cap_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4ContractPricingTermORM(Base):
    """Effective-dated half-open [valid_from, valid_to) pricing terms per contract line (C01/X05/L-04)."""

    __tablename__ = "v4_contract_pricing_terms"
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_v4_ctr_pt_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "contract_line_id"],
            ["v4_contract_lines.organization_id", "v4_contract_lines.id"],
            name="fk_v4_ctr_pt_line_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_v4_ctr_pt_ver_tenant",
        ),
        CheckConstraint("unit_price >= 0", name="ck_v4_ctr_pt_price_nonneg"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="ck_v4_ctr_pt_half_open"),
        Index("ix_v4_ctr_pt_org_line_dates", "organization_id", "contract_line_id", "valid_from", "valid_to"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    contract_line_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    pricing_model: Mapped[str] = mapped_column(String(32), nullable=False, default="FIXED_UNIT")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    min_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    max_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class V4AmendmentChangeORM(Base):
    """Typed structured amendment change sets (D05)."""

    __tablename__ = "v4_amendment_changes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "amendment_id"],
            ["contract_amendments.organization_id", "contract_amendments.id"],
            name="fk_v4_amd_chg_amd_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_line_id"],
            ["v4_contract_lines.organization_id", "v4_contract_lines.id"],
            name="fk_v4_amd_chg_line_tenant",
        ),
        CheckConstraint(
            "change_type IN ('PRICE_CHANGE', 'SCOPE_CHANGE', 'TERM_EXTENSION', 'SLA_CHANGE', 'PARTY_CHANGE', 'TERMINATION', 'OTHER')",
            name="ck_v4_amd_chg_type",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    amendment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    contract_line_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False)
    field_path: Mapped[str] = mapped_column(String(160), nullable=False)
    previous_value_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    new_value_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4AmendmentSignatoryORM(Base):
    """Signatory delegation-of-authority verification records for amendments (D03 / A03)."""

    __tablename__ = "v4_amendment_signatories"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "amendment_id"],
            ["contract_amendments.organization_id", "contract_amendments.id"],
            name="fk_v4_amd_sig_amd_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "evidence_document_version_id"],
            ["v4_document_versions.organization_id", "v4_document_versions.id"],
            name="fk_v4_amd_sig_docver_tenant",
        ),
        CheckConstraint("party_side IN ('BUYER', 'SUPPLIER', 'THIRD_PARTY')", name="ck_v4_amd_sig_side"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    amendment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    signatory_name: Mapped[str] = mapped_column(String(200), nullable=False)
    signatory_title: Mapped[str] = mapped_column(String(160), nullable=False)
    party_side: Mapped[str] = mapped_column(String(32), nullable=False)
    authority_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    doa_limit_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    evidence_document_version_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)


class V4ObligationVersionORM(Base):
    """Immutable point-in-time obligation snapshots linked to contract & document versions."""

    __tablename__ = "v4_obligation_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "obligation_id", "version_number", name="uq_v4_obl_ver_num"),
        UniqueConstraint("organization_id", "id", name="uq_v4_obl_ver_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "obligation_id"],
            ["obligations.organization_id", "obligations.id"],
            name="fk_v4_obl_ver_obl_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_version_id"],
            ["contract_versions.organization_id", "contract_versions.id"],
            name="fk_v4_obl_ver_ctrver_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "source_document_version_id"],
            ["v4_document_versions.organization_id", "v4_document_versions.id"],
            name="fk_v4_obl_ver_docver_tenant",
        ),
        CheckConstraint("version_number >= 1", name="ck_v4_obl_ver_num_pos"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    obligation_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    contract_version_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    obligation_text: Mapped[str] = mapped_column(Text, nullable=False)
    metric_target_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source_document_version_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
