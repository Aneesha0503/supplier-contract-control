"""Canonical Normalization Envelopes, Outcomes & Cross-Source Reference Schemas (Phase 1, Task 9).

Every normalized record preserves:
- Deterministic canonical representation (Python Decimal serialized as exact string in JSON)
- Original verbatim source payload (never overwritten)
- Field-level provenance mappings
- Explicit cross-source reference resolutions (deterministic IDs first; ambiguous -> unresolved)
- Explicit normalization outcomes (`NORMALIZED`, `NORMALIZED_WITH_WARNINGS`, `REJECTED`,
  `UNRESOLVED_REFERENCE`, `DUPLICATE`, `UNSUPPORTED_SCHEMA`)
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.modules.normalization.errors import NormalizationIssue


class SourceProviderCode(str, Enum):
    APEX_ERP = "APEX_ERP"
    APEX_DMS = "APEX_DMS"
    APEX_QMS = "APEX_QMS"
    APEX_MAIL = "APEX_MAIL"


class CanonicalEntityType(str, Enum):
    # ApexERP
    SUPPLIER = "SUPPLIER"
    PURCHASE_ORDER = "PURCHASE_ORDER"
    PURCHASE_ORDER_LINE = "PURCHASE_ORDER_LINE"
    GOODS_RECEIPT = "GOODS_RECEIPT"
    INVOICE = "INVOICE"
    INVOICE_LINE = "INVOICE_LINE"
    CREDIT_NOTE = "CREDIT_NOTE"
    DEBIT_NOTE = "DEBIT_NOTE"
    PAYMENT = "PAYMENT"
    # ApexDMS
    SUPPLIER_CONTRACT = "SUPPLIER_CONTRACT"
    CONTRACT_AMENDMENT = "CONTRACT_AMENDMENT"
    CONTRACT_VERSION = "CONTRACT_VERSION"
    SUPPORTING_DOCUMENT = "SUPPORTING_DOCUMENT"
    CONTRACTUAL_OBLIGATION = "CONTRACTUAL_OBLIGATION"
    # ApexQMS
    QUALITY_INSPECTION = "QUALITY_INSPECTION"
    INSPECTION_LINE = "INSPECTION_LINE"
    DEFECT = "DEFECT"
    NCR = "NCR"
    CAPA = "CAPA"
    QUALITY_CERTIFICATE = "QUALITY_CERTIFICATE"
    # ApexMail
    EMAIL_THREAD = "EMAIL_THREAD"
    EMAIL_MESSAGE = "EMAIL_MESSAGE"
    EMAIL_ATTACHMENT_METADATA = "EMAIL_ATTACHMENT_METADATA"


class NormalizationOutcome(str, Enum):
    NORMALIZED = "NORMALIZED"
    NORMALIZED_WITH_WARNINGS = "NORMALIZED_WITH_WARNINGS"
    REJECTED = "REJECTED"
    UNRESOLVED_REFERENCE = "UNRESOLVED_REFERENCE"
    DUPLICATE = "DUPLICATE"
    UNSUPPORTED_SCHEMA = "UNSUPPORTED_SCHEMA"


class ValueState(str, Enum):
    PRESENT = "PRESENT"
    MISSING = "MISSING"
    NULL = "NULL"
    INVALID = "INVALID"
    AMBIGUOUS = "AMBIGUOUS"


class FieldProvenance(BaseModel):
    """Exact field-level mapping from source field to canonical field."""

    model_config = ConfigDict(extra="forbid")

    canonical_field: str
    source_field: str
    original_value: Any = None
    normalized_value: Any = None
    value_state: ValueState = ValueState.PRESENT
    transformation: str = "DIRECT"


class CrossSourceReference(BaseModel):
    """Deterministic cross-system reference; never auto-merges by name alone."""

    model_config = ConfigDict(extra="forbid")

    reference_type: Literal[
        "SUPPLIER",
        "CONTRACT",
        "CONTRACT_VERSION",
        "PURCHASE_ORDER",
        "GOODS_RECEIPT",
        "INVOICE",
        "QUALITY_INSPECTION",
        "NCR",
        "CAPA",
        "EMAIL_THREAD",
        "EMAIL_MESSAGE",
    ]
    source_field: str
    source_identifier: Optional[str] = None
    resolved_canonical_id: Optional[str] = None
    resolution_status: Literal["RESOLVED", "UNRESOLVED", "AMBIGUOUS", "NOT_PROVIDED"] = "UNRESOLVED"
    resolution_method: Optional[str] = None
    note: Optional[str] = None


class NormalizationProvenance(BaseModel):
    """Mandatory record-level provenance & deterministic idempotency metadata."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    source_system: SourceProviderCode
    entity_type: CanonicalEntityType
    source_record_id: str
    source_record_version: str
    source_updated_at_utc: Optional[str] = None
    source_timezone: Optional[str] = None
    schema_version: str
    normalizer_version: str
    normalized_at_utc: str
    original_payload_sha256: str
    idempotency_key: str
    record_version_fingerprint: str
    target_canonical_table: str
    proposed_canonical_extension: Optional[str] = None
    field_mappings: list[FieldProvenance] = Field(default_factory=list)


class NormalizedRecordResult(BaseModel):
    """Deterministic normalization output envelope."""

    model_config = ConfigDict(extra="forbid")

    outcome: NormalizationOutcome
    canonical_id: Optional[str] = None
    entity_type: CanonicalEntityType
    source_system: SourceProviderCode
    tenant_id: str
    source_record_id: str
    canonical_payload: Optional[dict[str, Any]] = None
    original_payload: dict[str, Any]
    provenance: NormalizationProvenance
    references: list[CrossSourceReference] = Field(default_factory=list)
    issues: list[NormalizationIssue] = Field(default_factory=list)
    unsupported_fields: list[str] = Field(default_factory=list)
    change_status: Literal["NEW", "UNCHANGED_DUPLICATE", "VERSION_UPDATED"] = "NEW"
    contractual_authority_evaluated: Literal[False] = False
