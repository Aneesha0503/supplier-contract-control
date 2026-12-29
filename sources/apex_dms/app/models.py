"""ApexDMS independent SQLAlchemy 2 models (owned exclusively by apex_dms database)."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sources.shared.models import bind_common_tables


class DmsBase(DeclarativeBase):
    pass


DmsSyncEvent, DmsAccessAuditLog, DmsSeedRun = bind_common_tables(DmsBase)


class DmsContract(DmsBase):
    __tablename__ = "dms_contracts"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_name: Mapped[str] = mapped_column(String(200), nullable=False)
    plant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    contract_type: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    annual_ceiling_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    price_tolerance_pct: Mapped[str] = mapped_column(String(16), nullable=False)
    sla_delivery_grace_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sla_ld_rate_pct_per_week: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_from: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    effective_to: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    current_version: Mapped[str] = mapped_column(String(32), nullable=False)
    commercial_schedule: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DmsAmendment(DmsBase):
    __tablename__ = "dms_amendments"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    amendment_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    amendment_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    effective_from: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    prior_version: Mapped[str] = mapped_column(String(32), nullable=False)
    resulting_version: Mapped[str] = mapped_column(String(32), nullable=False)
    sku_code: Mapped[str] = mapped_column(String(64), nullable=False)
    prior_unit_price: Mapped[str] = mapped_column(String(32), nullable=False)
    new_unit_price: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    signed_by_buyer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    signed_by_supplier: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DmsContractVersion(DmsBase):
    __tablename__ = "dms_contract_versions"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version_label: Mapped[str] = mapped_column(String(32), nullable=False)
    version_status: Mapped[str] = mapped_column(String(32), nullable=False)
    effective_from: Mapped[str] = mapped_column(String(32), nullable=False)
    effective_to: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    executed_document_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    commercial_schedule: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class DmsDocument(DmsBase):
    __tablename__ = "dms_documents"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    document_category: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_subpath: Mapped[str] = mapped_column(String(512), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    grn_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    effective_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
