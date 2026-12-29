"""Typed Pydantic request/response schemas and event envelope contracts for Task 2C.2."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import Field

from app.core.schemas import ApiModel

SUPPORTED_ENVELOPE_SCHEMA_VERSIONS: frozenset[str] = frozenset({"1.0"})
MAX_EVENT_PAYLOAD_BYTES: int = 2 * 1024 * 1024  # 2 MB cap per event payload

SUPPORTED_ENTITY_TYPES: frozenset[str] = frozenset(
    {
        "SUPPLIER",
        "SUPPLIER_REF",
        "MASTER_MAPPING",
        "PURCHASE_ORDER",
        "GOODS_RECEIPT",
        "QUALITY_INSPECTION",
        "NCR",
        "SUPPLIER_INVOICE",
        "PAYMENT_REFERENCE",
        "EMAIL_MESSAGE",
        "DOCUMENT",
        # Task 2D.2a Services Assurance canonical entity types
        "SERVICE_RATE_CARD",
        "SERVICE_SLA_DEFINITION",
        "SERVICE_WORK_ORDER",
        "SERVICE_ENTRY_SHEET",
        "SERVICE_MILESTONE",
        "SERVICE_TIMESHEET",
        "SERVICE_INCIDENT",
        "SERVICE_SLA_MEASUREMENT",
    }
)


class IngestionEventEnvelopeIn(ApiModel):
    """Standard versioned ingestion event envelope accepted by Integration Gateway."""

    envelope_schema_version: str = Field(default="1.0", min_length=1, max_length=16)
    trace_id: Optional[str] = Field(default=None, max_length=64)
    organization_id: Optional[UUID] = None  # Validated strictly against authenticated tenant principal
    source_system_id: UUID
    external_event_id: str = Field(min_length=1, max_length=160)
    source_entity_type: str = Field(min_length=2, max_length=48)
    external_record_id: str = Field(min_length=1, max_length=160)
    external_version: Optional[str] = Field(default=None, max_length=64)
    event_type: str = Field(min_length=2, max_length=64)
    payload_sha256: Optional[str] = Field(default=None, min_length=64, max_length=64)
    raw_payload: dict[str, Any]
    source_occurred_at: Optional[datetime] = None


class SourceSystemCreateRequest(ApiModel):
    system_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=200)
    domain_type: Literal[
        "ERP", "QMS", "EMAIL", "DMS", "CLM", "WMS", "CMMS", "ITSM", "EAM", "WFM", "TMS"
    ]
    vendor_type: str = Field(min_length=2, max_length=64)
    integration_mode: Literal[
        "SIMULATED", "REST_API", "WEBHOOK", "POLLING", "SFTP", "MANUAL_IMPORT"
    ] = "SIMULATED"
    external_tenant_ref: Optional[str] = Field(default=None, max_length=120)
    is_simulated: bool = True
    sync_schedule: Optional[str] = Field(default="Every 4 Hours", max_length=64)
    config_metadata: dict[str, Any] = Field(default_factory=dict)


class SourceSystemUpdateRequest(ApiModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    connection_status: Optional[
        Literal["CONNECTED", "DEGRADED", "DISCONNECTED", "CREDENTIAL_EXPIRED", "DISABLED"]
    ] = None
    sync_schedule: Optional[str] = Field(default=None, max_length=64)
    last_error_code: Optional[str] = Field(default=None, max_length=64)
    config_metadata: Optional[dict[str, Any]] = None


class ExternalMasterMappingCreateRequest(ApiModel):
    source_system_id: UUID
    entity_type: Literal["CONTRACT", "PLANT", "LEGAL_ENTITY", "MATERIAL_SKU", "SERVICE_CODE"]
    external_entity_id: str = Field(min_length=1, max_length=160)
    external_version: Optional[str] = Field(default=None, max_length=64)
    contract_id: Optional[UUID] = None
    plant_id: Optional[UUID] = None
    legal_entity_id: Optional[UUID] = None
    internal_sku_code: Optional[str] = Field(default=None, max_length=100)
    internal_service_code: Optional[str] = Field(default=None, max_length=100)
    verified: bool = False
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class SyncFixtureRequest(ApiModel):
    scenario: str = Field(default="full_happy_path", min_length=2, max_length=80)
    process_immediately: bool = True
    max_events: int = Field(default=50, ge=1, le=200)


class WorkerProcessRequest(ApiModel):
    max_events: int = Field(default=25, ge=1, le=200)
    lease_seconds: int = Field(default=60, ge=5, le=600)


class QuarantineResolveRequest(ApiModel):
    action: Literal[
        "MAP_PENDING_REPLAY",
        "SUPPRESS",
        "CREATE_NEW_AND_REPLAY",
        "VERIFY_MAPPING_AND_REPLAY",
    ]
    resolved_supplier_id: Optional[UUID] = None
    resolved_contract_id: Optional[UUID] = None
    mapping_id: Optional[UUID] = None
    resolution_note: str = Field(min_length=3, max_length=1000)


class ExternalEntityMappingPatchRequest(ApiModel):
    action: Optional[Literal["VERIFY", "DEACTIVATE", "DEPRECATE", "SET_PRIMARY"]] = None
    reason: Optional[str] = Field(default=None, max_length=1000)
    note: Optional[str] = Field(default=None, max_length=1000)
    monitoring_enabled: Optional[bool] = None
    sync_cadence: Optional[str] = Field(default=None, max_length=64)


class ExternalMasterMappingPatchRequest(ApiModel):
    action: Literal["VERIFY", "DEACTIVATE", "DEPRECATE", "SET_PRIMARY"]
    reason: Optional[str] = Field(default=None, max_length=1000)
    note: Optional[str] = Field(default=None, max_length=1000)


class QuarantineReplayRequest(ApiModel):
    record_ids: Optional[list[UUID]] = None
    max_records: int = Field(default=25, ge=1, le=100)


class CorrelationLinkCreateRequest(ApiModel):
    anchor_po_id: Optional[UUID] = None
    anchor_contract_id: Optional[UUID] = None
    anchor_work_order_id: Optional[UUID] = None
    assurance_case_id: Optional[UUID] = None
    from_entity_type: str = Field(min_length=2, max_length=48)
    from_entity_id: UUID
    to_entity_type: str = Field(min_length=2, max_length=48)
    to_entity_id: UUID
    relationship_type: Literal[
        "GOVERNS",
        "FULFILLS",
        "INSPECTS",
        "REJECTS",
        "BILLS",
        "CREDITS",
        "PAYS",
        "REFERENCES",
        "SUPPORTS",
        "CONTRADICTS",
        "EXECUTES",
        "CERTIFIES",
        "ACCEPTS",
        "MEASURES",
        "LOGS_TIME",
        "REPORTS_INCIDENT",
        "TRIGGERS_CREDIT",
    ]
    match_method: Literal[
        "EXACT_REF_ID",
        "PO_NUMBER_MATCH",
        "GRN_NUMBER_MATCH",
        "WO_NUMBER_MATCH",
        "SES_NUMBER_MATCH",
        "HUMAN_VERIFIED",
        "AI_PROPOSED",
    ]
    confidence_score: Decimal = Field(default=Decimal("1.0000"), ge=Decimal("0"), le=Decimal("1"))
    verification_status: Literal["VERIFIED", "UNVERIFIED", "DISPUTED", "SUPERSEDED"] = "UNVERIFIED"
    evidence_note: str = ""


class CorrelationLinkVerifyRequest(ApiModel):
    evidence_note: str = ""


class CorrelationLinkDisputeRequest(ApiModel):
    evidence_note: str = Field(min_length=5, max_length=1000)


class SourceConnectionCreateRequest(ApiModel):
    source_system_code: Literal["APEX_ERP", "APEX_DMS", "APEX_QMS", "APEX_MAIL"]
    connection_name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=500)
    api_base_url: str = Field(min_length=8, max_length=500)
    api_key: str = Field(min_length=4, max_length=512)
    external_tenant_ref: str = Field(min_length=2, max_length=120)


class SourceConnectionUpdateRequest(ApiModel):
    connection_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, max_length=500)
    api_base_url: Optional[str] = Field(default=None, min_length=8, max_length=500)
    api_key: Optional[str] = Field(default=None, min_length=4, max_length=512)
    external_tenant_ref: Optional[str] = Field(default=None, min_length=2, max_length=120)


class SourceConnectionDraftTestRequest(ApiModel):
    source_system_code: Literal["APEX_ERP", "APEX_DMS", "APEX_QMS", "APEX_MAIL"]
    api_base_url: str = Field(min_length=8, max_length=500)
    api_key: str = Field(min_length=4, max_length=512)
    external_tenant_ref: str = Field(min_length=2, max_length=120)
