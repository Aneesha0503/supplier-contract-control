"""SCC V4 Wave 1 ORM Models — Platform, Organisation Hierarchy, Reference Data & Configuration.

Implements additive V4 canonical tables bridged cleanly to existing SCC tables
(`organizations`, `users`, `plants`) with composite tenant FKs, RLS ENABLE+FORCE,
V4 Rule 12 exclusive-arc constraints, and exact NUMERIC financial precision.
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


# ── Global Reference Data (`configuration` domain — ISO/UNECE canonical sets) ─


class V4RefCountryORM(Base):
    __tablename__ = "v4_ref_countries"

    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    alpha3_code: Mapped[str] = mapped_column(String(3), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    region_code: Mapped[str] = mapped_column(String(32), nullable=False, default="GLOBAL")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4RefCurrencyORM(Base):
    __tablename__ = "v4_ref_currencies"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    minor_unit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    symbol: Mapped[str] = mapped_column(String(8), nullable=False, default="$")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4RefUnitOfMeasureORM(Base):
    __tablename__ = "v4_ref_units_of_measure"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="QUANTITY")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4RefIncotermORM(Base):
    __tablename__ = "v4_ref_incoterms"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version_year: Mapped[int] = mapped_column(Integer, nullable=False, default=2020)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4RefLanguageORM(Base):
    __tablename__ = "v4_ref_languages"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ── Platform Domain (Tenants, Scoped RBAC, Service Accounts) ─────────────────


class V4TenantORM(Base):
    __tablename__ = "v4_tenants"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_v4_tenants_org_id"),
        UniqueConstraint("tenant_key", name="uq_v4_tenants_key"),
        UniqueConstraint("organization_id", "id", name="uq_v4_tenants_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    tenant_key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    residency_region: Mapped[str] = mapped_column(String(32), nullable=False, default="US-EAST")
    deployment_tier: Mapped[str] = mapped_column(String(32), nullable=False, default="SHARED_RLS")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class V4PlatformGroupORM(Base):
    __tablename__ = "v4_platform_groups"
    __table_args__ = (
        UniqueConstraint("organization_id", "group_key", name="uq_v4_groups_org_key"),
        UniqueConstraint("organization_id", "id", name="uq_v4_groups_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    group_key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4PlatformRoleORM(Base):
    __tablename__ = "v4_platform_roles"
    __table_args__ = (
        UniqueConstraint("organization_id", "role_key", name="uq_v4_roles_org_key"),
        UniqueConstraint("organization_id", "id", name="uq_v4_roles_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    role_key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="TENANT")
    is_system_role: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4PlatformPermissionORM(Base):
    __tablename__ = "v4_platform_permissions"
    __table_args__ = (
        UniqueConstraint("organization_id", "permission_key", name="uq_v4_perms_org_key"),
        UniqueConstraint("organization_id", "id", name="uq_v4_perms_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    permission_key: Mapped[str] = mapped_column(String(120), nullable=False)
    resource: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class V4ServiceAccountORM(Base):
    __tablename__ = "v4_service_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", "account_key", name="uq_v4_svc_accts_org_key"),
        UniqueConstraint("organization_id", "id", name="uq_v4_svc_accts_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    account_key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    credential_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    last_rotated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4GroupMembershipORM(Base):
    __tablename__ = "v4_group_memberships"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            name="fk_v4_gm_user_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "group_id"],
            ["v4_platform_groups.organization_id", "v4_platform_groups.id"],
            name="fk_v4_gm_group_tenant",
        ),
        UniqueConstraint("organization_id", "user_id", "group_id", name="uq_v4_gm_org_user_grp"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    group_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class V4RoleBindingORM(Base):
    """V4 Rule 12 compliant polymorphic role binding with exclusive-arc principal check."""

    __tablename__ = "v4_role_bindings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "role_id"],
            ["v4_platform_roles.organization_id", "v4_platform_roles.id"],
            name="fk_v4_rb_role_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["users.organization_id", "users.id"],
            name="fk_v4_rb_user_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "group_id"],
            ["v4_platform_groups.organization_id", "v4_platform_groups.id"],
            name="fk_v4_rb_group_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "service_account_id"],
            ["v4_service_accounts.organization_id", "v4_service_accounts.id"],
            name="fk_v4_rb_svc_acct_tenant",
        ),
        CheckConstraint(
            "((user_id IS NOT NULL)::int + (group_id IS NOT NULL)::int + (service_account_id IS NOT NULL)::int) = 1",
            name="ck_v4_role_bindings_exclusive_principal_arc",
        ),
        CheckConstraint(
            "principal_type IN ('USER', 'GROUP', 'SERVICE_ACCOUNT')",
            name="ck_v4_role_bindings_principal_type",
        ),
        Index("ix_v4_role_bindings_org_scope", "organization_id", "scope_type", "scope_id"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    principal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    user_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    group_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    service_account_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    role_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, default="TENANT")
    scope_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


# ── Organisation Domain (Buyer Corporate Hierarchy, Business Units, Calendars)


class V4CorporateOrganisationORM(Base):
    __tablename__ = "v4_corporate_organisations"
    __table_args__ = (
        UniqueConstraint("organization_id", "org_code", name="uq_v4_corp_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_corp_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "parent_org_id"],
            ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"],
            name="fk_v4_corp_org_parent_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    org_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    parent_org_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    country_code: Mapped[str] = mapped_column(
        String(2), ForeignKey("v4_ref_countries.code"), nullable=False, default="US"
    )
    default_currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4BusinessUnitORM(Base):
    __tablename__ = "v4_business_units"
    __table_args__ = (
        UniqueConstraint("organization_id", "unit_code", name="uq_v4_bu_org_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_bu_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "corporate_org_id"],
            ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"],
            name="fk_v4_bu_corp_org_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    corporate_org_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    cost_center: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4SiteCalendarORM(Base):
    __tablename__ = "v4_site_calendars"
    __table_args__ = (
        UniqueConstraint("organization_id", "calendar_code", name="uq_v4_site_cal_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_site_cal_pk"),
        ForeignKeyConstraint(
            ["organization_id", "plant_id"],
            ["plants.organization_id", "plants.id"],
            name="fk_v4_site_cal_plant_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    plant_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    calendar_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    work_days_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=lambda: ["MON", "TUE", "WED", "THU", "FRI"])
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class V4SiteHolidayORM(Base):
    __tablename__ = "v4_site_holidays"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "calendar_id"],
            ["v4_site_calendars.organization_id", "v4_site_calendars.id"],
            name="fk_v4_site_hol_cal_tenant",
        ),
        UniqueConstraint("organization_id", "calendar_id", "holiday_date", name="uq_v4_site_hol_date"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    calendar_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    is_recurring: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


# ── Configuration Domain (Tolerance Profiles & Approval Matrices) ────────────


class V4ToleranceProfileORM(Base):
    __tablename__ = "v4_tolerance_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "profile_code", name="uq_v4_tol_prof_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_tol_prof_pk"),
        CheckConstraint("price_variance_pct >= 0", name="ck_v4_tol_price_nonneg"),
        CheckConstraint("qty_variance_pct >= 0", name="ck_v4_tol_qty_nonneg"),
        CheckConstraint("amount_threshold >= 0", name="ck_v4_tol_amt_nonneg"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    profile_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    domain_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="GOODS")
    price_variance_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=Decimal("0.0000"))
    qty_variance_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=Decimal("0.0000"))
    amount_threshold: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class V4ApprovalMatrixORM(Base):
    __tablename__ = "v4_approval_matrices"
    __table_args__ = (
        UniqueConstraint("organization_id", "matrix_code", name="uq_v4_app_mat_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_app_mat_pk"),
        CheckConstraint("min_amount >= 0", name="ck_v4_app_mat_min_nonneg"),
        CheckConstraint("max_amount IS NULL OR max_amount >= min_amount", name="ck_v4_app_mat_range"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    matrix_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    domain_scope: Mapped[str] = mapped_column(String(32), nullable=False, default="RECOVERY_CLAIM")
    min_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    max_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    required_role_key: Mapped[str] = mapped_column(String(80), nullable=False)
    require_sod: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sla_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=48)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
