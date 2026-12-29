"""ApexDMS domain data contracts (owned exclusively by ApexDMS)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class DmsContractRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    contract_number: str
    title: str
    supplier_code: str
    supplier_name: str
    plant_code: str
    contract_type: str
    currency: str
    annual_ceiling_amount: str
    price_tolerance_pct: str
    sla_delivery_grace_days: int
    sla_ld_rate_pct_per_week: str
    effective_from: str
    effective_to: Optional[str]
    status: str  # ACTIVE | EXPIRED | SUPERSEDED | DRAFT
    current_version: str
    commercial_schedule: list[dict[str, Any]]
    owner_name: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DmsContractAmendmentRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    amendment_number: str
    contract_number: str
    supplier_code: str
    title: str
    amendment_type: str  # PRICE_REVISION | RENEWAL | SCOPE_UPDATE
    status: str  # EXECUTED | UNSIGNED_DRAFT
    effective_from: str
    prior_version: str
    resulting_version: str
    sku_code: str
    prior_unit_price: str
    new_unit_price: str
    currency: str
    summary: str
    signed_by_buyer: Optional[str]
    signed_by_supplier: Optional[str]
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DmsContractVersionRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    version_id: str
    contract_number: str
    supplier_code: str
    sequence_number: int
    version_label: str
    version_status: str  # EFFECTIVE | SUPERSEDED | EXPIRED | DRAFT_UNEXECUTED
    effective_from: str
    effective_to: Optional[str]
    executed_document_id: Optional[str]
    commercial_schedule: list[dict[str, Any]]
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DmsDocumentMetadata:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    document_id: str
    document_category: str  # CONTRACT | AMENDMENT | SIGNED_CONTRACT | DELIVERY_NOTE | QUALITY_CERTIFICATE | COMMERCIAL_SCHEDULE
    title: str
    file_name: str
    relative_path: str
    file_format: str  # PDF | DOCX | XLSX
    mime_type: str
    size_bytes: int
    sha256: str
    supplier_code: str
    contract_number: Optional[str]
    po_number: Optional[str]
    grn_number: Optional[str]
    effective_date: str
    status: str
    owner_name: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
