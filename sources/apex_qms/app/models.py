"""ApexQMS independent SQLAlchemy 2 models (owned exclusively by apex_qms database)."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sources.shared.models import bind_common_tables


class QmsBase(DeclarativeBase):
    pass


QmsSyncEvent, QmsAccessAuditLog, QmsSeedRun = bind_common_tables(QmsBase)


class QmsInspection(QmsBase):
    __tablename__ = "qms_inspections"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    inspection_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    lot_number: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    grn_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    plant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    sku_code: Mapped[str] = mapped_column(String(64), nullable=False)
    uom: Mapped[str] = mapped_column(String(16), nullable=False)
    inspected_qty: Mapped[str] = mapped_column(String(32), nullable=False)
    accepted_qty: Mapped[str] = mapped_column(String(32), nullable=False)
    rejected_qty: Mapped[str] = mapped_column(String(32), nullable=False)
    disposition: Mapped[str] = mapped_column(String(32), nullable=False)
    measured_spec: Mapped[str] = mapped_column(Text, nullable=False)
    required_spec: Mapped[str] = mapped_column(Text, nullable=False)
    inspector_name: Mapped[str] = mapped_column(String(120), nullable=False)
    inspection_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    certificate_number: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class QmsDefect(QmsBase):
    __tablename__ = "qms_defects"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    defect_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    inspection_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ncr_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False)
    grn_number: Mapped[str] = mapped_column(String(64), nullable=False)
    sku_code: Mapped[str] = mapped_column(String(64), nullable=False)
    defect_category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    defective_qty: Mapped[str] = mapped_column(String(32), nullable=False)
    measurement_detail: Mapped[str] = mapped_column(Text, nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class QmsNcr(QmsBase):
    __tablename__ = "qms_ncrs"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ncr_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    inspection_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[str] = mapped_column(String(64), nullable=False)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    grn_number: Mapped[str] = mapped_column(String(64), nullable=False)
    plant_code: Mapped[str] = mapped_column(String(32), nullable=False)
    sku_code: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    rejected_qty: Mapped[str] = mapped_column(String(32), nullable=False)
    estimated_scrap_amount: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    defect_summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    opened_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    capa_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class QmsCapa(QmsBase):
    __tablename__ = "qms_capas"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    capa_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    ncr_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False)
    root_cause_summary: Mapped[str] = mapped_column(Text, nullable=False)
    corrective_action_plan: Mapped[str] = mapped_column(Text, nullable=False)
    owner_name: Mapped[str] = mapped_column(String(120), nullable=False)
    due_date: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class QmsCertificate(QmsBase):
    __tablename__ = "qms_certificates"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    certificate_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    certificate_type: Mapped[str] = mapped_column(String(80), nullable=False)
    inspection_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(64), nullable=False)
    grn_number: Mapped[str] = mapped_column(String(64), nullable=False)
    sku_code: Mapped[str] = mapped_column(String(64), nullable=False)
    lab_facility: Mapped[str] = mapped_column(String(160), nullable=False)
    issued_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class QmsDocument(QmsBase):
    __tablename__ = "qms_documents"

    file_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_subpath: Mapped[str] = mapped_column(String(512), nullable=False)
    file_format: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
