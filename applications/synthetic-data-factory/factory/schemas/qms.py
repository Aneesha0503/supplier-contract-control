"""ApexQMS domain data contracts (owned exclusively by ApexQMS)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class QmsInspectionRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    inspection_number: str
    lot_number: str
    supplier_code: str
    contract_number: str
    po_number: str
    grn_number: str
    plant_code: str
    sku_code: str
    uom: str
    inspected_qty: str
    accepted_qty: str
    rejected_qty: str
    disposition: str  # PASSED | PARTIAL_REJECT | FAILED | HOLD
    measured_spec: str
    required_spec: str
    inspector_name: str
    inspection_date: str
    certificate_number: str
    notes: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QmsDefectRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    defect_id: str
    inspection_number: str
    ncr_number: str
    supplier_code: str
    po_number: str
    grn_number: str
    sku_code: str
    defect_category: str
    severity: str  # CRITICAL | HIGH | MEDIUM | LOW
    defective_qty: str
    measurement_detail: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QmsNcrRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    ncr_number: str
    inspection_number: str
    supplier_code: str
    contract_number: str
    po_number: str
    grn_number: str
    plant_code: str
    sku_code: str
    severity: str
    rejected_qty: str
    estimated_scrap_amount: str
    currency: str
    defect_summary: str
    status: str  # OPEN | AWAITING_SUPPLIER | UNDER_CAPA | CLOSED
    opened_date: str
    capa_number: Optional[str]
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QmsCapaRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    capa_number: str
    ncr_number: str
    supplier_code: str
    po_number: str
    root_cause_summary: str
    corrective_action_plan: str
    owner_name: str
    due_date: str
    status: str  # OPEN | IN_PROGRESS | VERIFIED_CLOSED
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QmsQualityCertificate:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    certificate_number: str
    certificate_type: str
    inspection_number: str
    supplier_code: str
    po_number: str
    grn_number: str
    sku_code: str
    lab_facility: str
    issued_date: str
    verification_status: str  # VERIFIED | REJECTED | PENDING
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
