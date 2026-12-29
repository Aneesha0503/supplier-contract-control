"""Shared schema dataclasses and provenance contracts for all four source systems."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional


MONEY_QUANT = Decimal("0.01")
QTY_QUANT = Decimal("0.0001")


def fmt_money(value: Decimal | str | int) -> str:
    """Format monetary values deterministically as 2-decimal strings (no float drift)."""
    return str(Decimal(str(value)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


def fmt_qty(value: Decimal | str | int) -> str:
    """Format quantities deterministically as 4-decimal strings."""
    return str(Decimal(str(value)).quantize(QTY_QUANT, rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class ProvenanceFields:
    """Required provenance metadata embedded on every generated source record."""

    source_record_id: str
    source_system_code: str  # APEX_ERP | APEX_DMS | APEX_QMS | APEX_MAIL
    tenant_id: str
    scenario_id: str
    created_at: str
    updated_at: str
    record_version: str = "1.0"
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GeneratedFileRecord:
    """Metadata and integrity checksum for every generated downloadable artifact."""

    file_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    file_name: str
    relative_path: str
    file_format: str  # PDF | CSV | XLSX | DOCX | JSON | EML | HTML
    mime_type: str
    size_bytes: int
    sha256: str
    record_version: str
    created_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScenarioDefinition:
    """Manifest entry describing each synthetic test scenario and its cross-system relationships."""

    scenario_id: str
    title: str
    category: str  # COMPLIANT | NON_COMPLIANT | EVIDENCE_INSUFFICIENT | CONFLICTING_EVIDENCE
    expected_business_condition: str
    supplier_code: str
    contract_number: str
    po_number: Optional[str]
    grn_numbers: list[str]
    inspection_numbers: list[str]
    ncr_numbers: list[str]
    capa_numbers: list[str]
    invoice_numbers: list[str]
    credit_debit_note_numbers: list[str]
    payment_numbers: list[str]
    dms_document_ids: list[str]
    email_thread_ids: list[str]
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
