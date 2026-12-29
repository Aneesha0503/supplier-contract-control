"""SCC Task 16C — Controlled Canonical Upsert Adapter for ApexDMS & ApexERP (No-Migration `0011`).

Reads real records from the existing mock ApexDMS and ApexERP FastAPI APIs using their
documented authentication (`X-API-Key` + `X-Tenant-ID`) and persists them idempotently
into SCC's existing PostgreSQL canonical schema at migration `0011_scc_app_privilege_parity`.

Architectural & Security Guarantees:
- Zero schema changes / zero new migrations: uses ONLY existing `0011` tables.
- Fail-closed tenant mapping: incoming `source_tenant_id` MUST be explicitly mapped to
  an SCC `organization_id` UUID. Unmapped tenants are rejected immediately.
- Least-privilege `scc_app` + PostgreSQL RLS `ENABLE`+`FORCE` compatible:
  - Calls `set_rls_org_context(db, organization_id)` before every DB query/write.
  - NEVER issues direct `UPDATE` on `contract_versions` (uses `0008` `SECURITY DEFINER`
    `public.scc_supersede_contract_version` when a newer source version supersedes an
    existing effective version, preserving immutable version history).
- Atomic batch transactions: on any unhandled mid-batch error, rolls back completely and
  NEVER advances `source_sync_checkpoints`.
- Strict quarantine: records with unmapped suppliers, unmapped contracts, or missing
  parent POs are routed to `quarantined_records` (never guessed or silently linked).
- Exact `Decimal` financial arithmetic (`quantize_ledger`) with zero float drift.
- Secret redaction: API keys and tokens are stripped from all error messages and
  quarantined payloads.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.database import set_rls_org_context
from app.core.money import quantize_ledger, to_decimal
from app.models.canonical import (
    CorrelationLink,
    ExternalMasterMapping,
    GoodsReceipt,
    GoodsReceiptLine,
    IngestionBatch,
    IngestionEvent,
    PurchaseOrder,
    PurchaseOrderLine,
    QuarantinedRecord,
    SourceSyncCheckpoint,
    SourceSystem,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.entities import (
    Contract,
    ContractAmendment,
    ContractVersion,
    Document,
    ExternalEntityMapping,
    Supplier,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_json(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_date(val: Any) -> date:
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    return date.fromisoformat(str(val)[:10])


def _parse_dt(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    raw = str(val).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _redact_secrets(message: str, secrets: tuple[str, ...]) -> str:
    redacted = message
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "[REDACTED]")
    redacted = re.sub(r"(?i)(x-api-key|authorization)\s*[:=]\s*\S+", r"\1=[REDACTED]", redacted)
    return redacted


class SourceTenantMappingError(ValueError):
    """Raised fail-closed when an incoming source tenant ID has no authorized SCC mapping."""


class SourceApiError(RuntimeError):
    """Raised when an upstream ApexDMS / ApexERP HTTP request fails."""


@dataclass(frozen=True)
class C01UpsertConfig:
    """Explicit configuration for a controlled ApexDMS + ApexERP canonical sync run."""

    source_tenant_id: str
    tenant_mapping: dict[str, UUID]
    dms_client: httpx.Client
    erp_client: httpx.Client
    dms_api_key: str
    erp_api_key: str
    scenario_ids: Optional[frozenset[str]] = None
    # ApexQMS is out of Task 16C scope; ERP-only C01 runs default to NOT_REQUIRED
    # rather than fabricating QMS inspections.
    default_inspection_required: bool = False
    # Optional deterministic failure injection hook for rollback/checkpoint atomicity tests
    fail_after_stage: Optional[str] = None

    def resolve_organization_id(self) -> UUID:
        org_id = self.tenant_mapping.get(self.source_tenant_id)
        if org_id is None:
            raise SourceTenantMappingError(
                f"Source tenant '{self.source_tenant_id}' is not mapped to any authorized SCC organization."
            )
        return org_id

    @property
    def _secrets(self) -> tuple[str, ...]:
        return (self.dms_api_key, self.erp_api_key)


@dataclass
class C01UpsertResult:
    organization_id: UUID
    source_tenant_id: str
    dms_batch_id: UUID
    erp_batch_id: UUID
    suppliers_upserted: int = 0
    contracts_upserted: int = 0
    contract_versions_inserted: int = 0
    contract_versions_skipped_immutable: int = 0
    contract_amendments_upserted: int = 0
    documents_upserted: int = 0
    purchase_orders_upserted: int = 0
    goods_receipts_upserted: int = 0
    invoices_upserted: int = 0
    correlation_links_upserted: int = 0
    events_recorded: int = 0
    events_skipped_duplicate: int = 0
    records_quarantined: int = 0
    dms_cursor_after: Optional[str] = None
    erp_cursor_after: Optional[str] = None
    contract_ids_by_number: dict[str, UUID] = field(default_factory=dict)
    po_ids_by_number: dict[str, UUID] = field(default_factory=dict)
    invoice_ids_by_number: dict[str, UUID] = field(default_factory=dict)
    supplier_ids_by_code: dict[str, UUID] = field(default_factory=dict)


class C01CanonicalUpsertAdapter:
    """Controlled, idempotent canonical upsert adapter reading real ApexDMS & ApexERP APIs."""

    def __init__(self, db: Session, config: C01UpsertConfig) -> None:
        self.db = db
        self.config = config
        self.org_id = config.resolve_organization_id()

    # ── Authenticated HTTP Retrieval Helpers ────────────────────────────────

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "X-API-Key": api_key,
            "X-Tenant-ID": self.config.source_tenant_id,
            "Accept": "application/json",
        }

    def _get_json(
        self,
        client: httpx.Client,
        api_key: str,
        path: str,
        params: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        try:
            resp = client.get(path, params=params, headers=self._headers(api_key))
        except Exception as exc:
            raise SourceApiError(_redact_secrets(f"Source API request failed for {path}: {exc}", self.config._secrets)) from exc
        if resp.status_code != 200:
            body_preview = _redact_secrets(resp.text[:300], self.config._secrets)
            raise SourceApiError(f"Source API {path} returned HTTP {resp.status_code}: {body_preview}")
        payload = resp.json()
        meta_tenant = (payload.get("meta") or {}).get("tenantId")
        if meta_tenant and meta_tenant != self.config.source_tenant_id:
            raise SourceTenantMappingError(
                f"Source API tenant mismatch on {path}: expected '{self.config.source_tenant_id}', got '{meta_tenant}'."
            )
        return payload

    def _fetch_paginated(
        self,
        client: httpx.Client,
        api_key: str,
        path: str,
        *,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        offset = 0
        while True:
            body = self._get_json(client, api_key, path, params={"limit": limit, "offset": offset})
            page = body.get("data") or []
            items.extend(page)
            pagination = body.get("pagination") or {}
            if not pagination.get("hasMore") or not page:
                break
            offset += len(page)
        return items

    def _fetch_sync_events(
        self,
        client: httpx.Client,
        api_key: str,
        *,
        cursor: Optional[int],
    ) -> tuple[list[dict[str, Any]], Optional[int]]:
        events: list[dict[str, Any]] = []
        current_cursor = cursor
        while True:
            params: dict[str, Any] = {"limit": 100}
            if current_cursor is not None:
                params["cursor"] = current_cursor
            body = self._get_json(client, api_key, "/api/v1/sync/events", params=params)
            page = body.get("data") or []
            events.extend(page)
            sync_meta = body.get("sync") or body.get("pagination") or {}
            next_c = sync_meta.get("nextCursor")
            if next_c is not None:
                current_cursor = int(next_c)
            if not sync_meta.get("hasMore") or not page:
                break
        return events, current_cursor

    def _matches_scenario(self, rec: dict[str, Any]) -> bool:
        if self.config.scenario_ids is None:
            return True
        scn = rec.get("scenarioId")
        if not scn:
            return True
        return scn in self.config.scenario_ids

    # ── Control Plane Helpers (SourceSystem, Batch, Event, Quarantine, Checkpoint) ─

    def _ensure_source_system(self, *, system_code: str, name: str, domain_type: str, vendor_type: str) -> SourceSystem:
        row = self.db.execute(
            select(SourceSystem).where(
                SourceSystem.organization_id == self.org_id,
                SourceSystem.system_code == system_code,
            )
        ).scalar_one_or_none()
        now = _utcnow()
        if row is None:
            row = SourceSystem(
                organization_id=self.org_id,
                system_code=system_code,
                name=name,
                domain_type=domain_type,
                vendor_type=vendor_type,
                integration_mode="REST_API",
                external_tenant_ref=self.config.source_tenant_id,
                is_simulated=True,
                connection_status="CONNECTED",
                last_sync_at=now,
                config_metadata={"adapter": "c01_canonical_upsert_16c"},
            )
            self.db.add(row)
            self.db.flush()
        else:
            row.external_tenant_ref = self.config.source_tenant_id
            row.connection_status = "CONNECTED"
            row.last_sync_at = now
            row.updated_at = now
            self.db.flush()
        return row

    def _record_ingestion_event(
        self,
        *,
        source_system_id: UUID,
        batch_id: UUID,
        external_event_id: str,
        source_entity_type: str,
        external_record_id: str,
        event_type: str,
        raw_payload: dict[str, Any],
        external_version: Optional[str] = None,
        source_occurred_at: Optional[datetime] = None,
        result: C01UpsertResult,
    ) -> tuple[IngestionEvent, bool]:
        existing = self.db.execute(
            select(IngestionEvent).where(
                IngestionEvent.organization_id == self.org_id,
                IngestionEvent.source_system_id == source_system_id,
                IngestionEvent.external_event_id == external_event_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            result.events_skipped_duplicate += 1
            return existing, False

        ev = IngestionEvent(
            organization_id=self.org_id,
            source_system_id=source_system_id,
            external_event_id=external_event_id,
            envelope_schema_version="1.0",
            trace_id=f"c01-{batch_id.hex[:12]}",
            source_entity_type=source_entity_type,
            external_record_id=external_record_id[:160],
            external_version=(external_version or "1.0")[:64],
            event_type=event_type[:64],
            payload_sha256=_sha256_json(raw_payload),
            raw_payload=raw_payload,
            source_occurred_at=source_occurred_at,
            batch_id=batch_id,
            processing_status="PROCESSED",
            processing_outcome="INSERTED",
            processed_at=_utcnow(),
        )
        self.db.add(ev)
        self.db.flush()
        result.events_recorded += 1
        return ev, True

    def _quarantine_record(
        self,
        *,
        source_system_id: UUID,
        ingestion_event_id: Optional[UUID],
        source_entity_type: str,
        external_record_id: str,
        reason_code: str,
        reason_detail: str,
        raw_payload: dict[str, Any],
        result: C01UpsertResult,
    ) -> QuarantinedRecord:
        safe_detail = _redact_secrets(reason_detail, self.config._secrets)
        q = QuarantinedRecord(
            organization_id=self.org_id,
            source_system_id=source_system_id,
            ingestion_event_id=ingestion_event_id,
            source_entity_type=source_entity_type,
            external_record_id=external_record_id[:160],
            quarantine_reason_code=reason_code[:64],
            reason_detail=safe_detail,
            validation_errors=[{"code": reason_code, "message": safe_detail}],
            raw_payload=raw_payload,
            resolution_status="OPEN",
        )
        self.db.add(q)
        self.db.flush()
        result.records_quarantined += 1
        return q

    def _get_checkpoint_cursor(self, source_system_id: UUID, entity_type: str) -> Optional[int]:
        cp = self.db.execute(
            select(SourceSyncCheckpoint).where(
                SourceSyncCheckpoint.organization_id == self.org_id,
                SourceSyncCheckpoint.source_system_id == source_system_id,
                SourceSyncCheckpoint.source_entity_type == entity_type,
            )
        ).scalar_one_or_none()
        if cp is None or not cp.last_cursor_token:
            return None
        try:
            return int(cp.last_cursor_token)
        except ValueError:
            return None

    def _advance_checkpoint(
        self,
        *,
        source_system_id: UUID,
        entity_type: str,
        cursor_token: Optional[str],
        batch_id: UUID,
    ) -> None:
        now = _utcnow()
        cp = self.db.execute(
            select(SourceSyncCheckpoint).where(
                SourceSyncCheckpoint.organization_id == self.org_id,
                SourceSyncCheckpoint.source_system_id == source_system_id,
                SourceSyncCheckpoint.source_entity_type == entity_type,
            )
        ).scalar_one_or_none()
        if cp is None:
            cp = SourceSyncCheckpoint(
                organization_id=self.org_id,
                source_system_id=source_system_id,
                source_entity_type=entity_type,
                last_watermark_ts=now,
                last_cursor_token=cursor_token,
                last_batch_id=batch_id,
                last_successful_sync_at=now,
                consecutive_failures=0,
                updated_at=now,
            )
            self.db.add(cp)
        else:
            cp.last_watermark_ts = now
            cp.last_cursor_token = cursor_token
            cp.last_batch_id = batch_id
            cp.last_successful_sync_at = now
            cp.consecutive_failures = 0
            cp.updated_at = now
        self.db.flush()

    def _upsert_correlation_link(
        self,
        *,
        from_type: str,
        from_id: UUID,
        to_type: str,
        to_id: UUID,
        relationship_type: str,
        match_method: str,
        anchor_contract_id: Optional[UUID] = None,
        anchor_po_id: Optional[UUID] = None,
        evidence_note: str = "",
        result: C01UpsertResult,
    ) -> CorrelationLink:
        existing = self.db.execute(
            select(CorrelationLink).where(
                CorrelationLink.organization_id == self.org_id,
                CorrelationLink.from_entity_type == from_type,
                CorrelationLink.from_entity_id == from_id,
                CorrelationLink.to_entity_type == to_type,
                CorrelationLink.to_entity_id == to_id,
                CorrelationLink.relationship_type == relationship_type,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        link = CorrelationLink(
            organization_id=self.org_id,
            anchor_contract_id=anchor_contract_id,
            anchor_po_id=anchor_po_id,
            from_entity_type=from_type,
            from_entity_id=from_id,
            to_entity_type=to_type,
            to_entity_id=to_id,
            relationship_type=relationship_type,
            match_method=match_method,
            confidence_score=Decimal("1.0000"),
            verification_status="VERIFIED",
            evidence_note=evidence_note,
        )
        self.db.add(link)
        self.db.flush()
        result.correlation_links_upserted += 1
        return link

    # ── Domain Upsert Steps ──────────────────────────────────────────────────

    def _upsert_supplier(
        self,
        raw: dict[str, Any],
        *,
        erp_sys: SourceSystem,
        batch_id: UUID,
        result: C01UpsertResult,
    ) -> Supplier:
        code = str(raw["supplierCode"]).strip()
        ext_id = str(raw["sourceRecordId"])
        sha = _sha256_json(raw)
        self._record_ingestion_event(
            source_system_id=erp_sys.id,
            batch_id=batch_id,
            external_event_id=f"ERP-SUP-{ext_id}-{sha[:12]}",
            source_entity_type="SUPPLIER",
            external_record_id=ext_id,
            event_type="SUPPLIER_UPSERT",
            raw_payload=raw,
            external_version=raw.get("recordVersion"),
            source_occurred_at=_parse_dt(raw.get("updatedAt") or raw.get("createdAt")),
            result=result,
        )

        sup = self.db.execute(
            select(Supplier).where(
                Supplier.organization_id == self.org_id,
                Supplier.code == code,
            )
        ).scalar_one_or_none()
        now = _utcnow()
        legal_name = str(raw["legalName"])
        if sup is None:
            sup = Supplier(
                organization_id=self.org_id,
                code=code,
                legal_name=legal_name,
                normalized_name=legal_name.strip().lower(),
                tax_id=raw.get("taxId"),
                category=raw.get("category"),
                tier="Tier 1",
                status="Active" if str(raw.get("status", "ACTIVE")).upper() == "ACTIVE" else str(raw.get("status")),
                country=raw.get("countryCode"),
                primary_contact={"email": raw.get("contactEmail")} if raw.get("contactEmail") else {},
                record_origin="INTEGRATED",
                source_system_id=erp_sys.id,
                external_record_id=ext_id,
                external_version=str(raw.get("recordVersion") or "1.0"),
                source_updated_at=_parse_dt(raw.get("updatedAt")),
                last_synced_at=now,
                last_source_payload_sha256=sha,
                sync_status="SYNCED",
                identity_verification_status="VERIFIED",
                candidate_review_status="RESOLVED",
                provenance_metadata={"source_system_code": "APEX_ERP", "currency": raw.get("currency")},
            )
            self.db.add(sup)
            self.db.flush()
        else:
            sup.legal_name = legal_name
            sup.normalized_name = legal_name.strip().lower()
            sup.tax_id = raw.get("taxId") or sup.tax_id
            sup.category = raw.get("category") or sup.category
            sup.country = raw.get("countryCode") or sup.country
            sup.external_version = str(raw.get("recordVersion") or sup.external_version or "1.0")
            sup.source_updated_at = _parse_dt(raw.get("updatedAt")) or sup.source_updated_at
            sup.last_synced_at = now
            sup.last_source_payload_sha256 = sha
            sup.sync_status = "SYNCED"
            sup.updated_at = now
            self.db.flush()

        # Idempotent ExternalEntityMapping
        ext_map = self.db.execute(
            select(ExternalEntityMapping).where(
                ExternalEntityMapping.organization_id == self.org_id,
                ExternalEntityMapping.source_system == "APEX_ERP",
                ExternalEntityMapping.external_vendor_id == code,
            )
        ).scalar_one_or_none()
        if ext_map is None:
            self.db.add(
                ExternalEntityMapping(
                    organization_id=self.org_id,
                    supplier_id=sup.id,
                    source_system="APEX_ERP",
                    source_system_id=erp_sys.id,
                    external_vendor_id=code,
                    business_unit=str(raw.get("countryCode") or "GLOBAL"),
                    verified=True,
                    is_primary_source=True,
                    mapping_status="ACTIVE",
                    external_version=str(raw.get("recordVersion") or "1.0"),
                    source_updated_at=_parse_dt(raw.get("updatedAt")),
                    raw_metadata={"sourceRecordId": ext_id},
                )
            )
            self.db.flush()
        else:
            ext_map.last_matched_at = now
            ext_map.updated_at = now
            self.db.flush()

        result.suppliers_upserted += 1
        result.supplier_ids_by_code[code] = sup.id
        return sup

    def _upsert_dms_document(
        self,
        raw: dict[str, Any],
        *,
        dms_sys: SourceSystem,
        supplier_id: UUID,
        contract_id: Optional[UUID],
        result: C01UpsertResult,
    ) -> Document:
        doc_code = str(raw["documentId"])
        ext_id = str(raw["sourceRecordId"])
        cat = str(raw.get("documentCategory") or "SUPPORTING").upper()
        role = "SUPPORTING_EVIDENCE"
        if "AMENDMENT" in cat:
            role = "PROPOSED_AMENDMENT" if "DRAFT" in doc_code.upper() else "EXECUTED_AMENDMENT"
        elif "CONTRACT" in cat or "MSA" in cat:
            role = "EXECUTED_CONTRACT"

        existing = self.db.execute(
            select(Document).where(
                Document.organization_id == self.org_id,
                Document.document_code == doc_code,
            )
        ).scalar_one_or_none()
        now = _utcnow()
        sha = str(raw.get("sha256") or _sha256_json(raw))[:64]
        if existing is None:
            doc = Document(
                organization_id=self.org_id,
                supplier_id=supplier_id,
                contract_id=contract_id,
                document_code=doc_code[:64],
                file_name=str(raw.get("fileName") or f"{doc_code}.pdf")[:255],
                category=cat[:100],
                plant="Global",
                uploaded_by="ApexDMS Sync",
                file_size_kb=max(0, int(raw.get("sizeBytes") or 0) // 1024),
                version="v1.0",
                verification_state="Verified",
                sha256_digest=sha,
                storage_key=f"apex_dms/{self.config.source_tenant_id}/{doc_code}",
                source_system_id=dms_sys.id,
                external_record_id=ext_id[:160],
                mime_type=str(raw.get("mimeType") or "application/pdf")[:120],
                source_uri=str(raw.get("downloadPath") or f"/api/v1/documents/{doc_code}/download")[:512],
                last_synced_at=now,
                document_role=role,
                extraction_provenance="SOURCE_STRUCTURED",
                raw_metadata=raw,
            )
            self.db.add(doc)
            self.db.flush()
            result.documents_upserted += 1
            return doc

        existing.sha256_digest = sha
        existing.last_synced_at = now
        if contract_id is not None and existing.contract_id is None:
            existing.contract_id = contract_id
        self.db.flush()
        result.documents_upserted += 1
        return existing

    @staticmethod
    def _normalize_price_schedule(
        commercial_schedule: list[dict[str, Any]],
        *,
        currency: str,
        tolerance_pct: Decimal,
    ) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for item in commercial_schedule or []:
            sku = str(item.get("sku_code") or item.get("skuCode") or item.get("sku") or "").strip().upper()
            raw_price = item.get("unit_price") or item.get("unitPrice") or item.get("contractedUnitPrice")
            if not sku or raw_price is None:
                continue
            price_dec = quantize_ledger(to_decimal(raw_price, field_name="unit_price"))
            normalized.append(
                {
                    "skuCode": sku,
                    "description": item.get("description") or sku,
                    "uom": item.get("uom") or "EA",
                    "unitPrice": str(price_dec),
                    "contractedUnitPrice": str(price_dec),
                    "currency": item.get("currency") or currency,
                    "maxAllowedVariancePct": str(tolerance_pct),
                }
            )
        return normalized

    def _upsert_contract_bundle(
        self,
        raw_contract: dict[str, Any],
        *,
        raw_versions: list[dict[str, Any]],
        raw_amendments: list[dict[str, Any]],
        raw_documents: list[dict[str, Any]],
        dms_sys: SourceSystem,
        batch_id: UUID,
        result: C01UpsertResult,
    ) -> Optional[Contract]:
        ctr_num = str(raw_contract["contractNumber"]).strip()
        ext_id = str(raw_contract["sourceRecordId"])
        sup_code = str(raw_contract.get("supplierCode") or "").strip()
        sha = _sha256_json(raw_contract)

        ev, _ = self._record_ingestion_event(
            source_system_id=dms_sys.id,
            batch_id=batch_id,
            external_event_id=f"DMS-CTR-{ext_id}-{sha[:12]}",
            source_entity_type="CONTRACT",
            external_record_id=ext_id,
            event_type="CONTRACT_UPSERT",
            raw_payload=raw_contract,
            external_version=raw_contract.get("currentVersion"),
            source_occurred_at=_parse_dt(raw_contract.get("updatedAt") or raw_contract.get("createdAt")),
            result=result,
        )

        sup_id = result.supplier_ids_by_code.get(sup_code)
        if sup_id is None:
            sup_row = self.db.execute(
                select(Supplier).where(
                    Supplier.organization_id == self.org_id,
                    Supplier.code == sup_code,
                )
            ).scalar_one_or_none()
            sup_id = sup_row.id if sup_row else None
        if sup_id is None:
            self._quarantine_record(
                source_system_id=dms_sys.id,
                ingestion_event_id=ev.id,
                source_entity_type="CONTRACT",
                external_record_id=ext_id,
                reason_code="UNMAPPED_SUPPLIER",
                reason_detail=f"Contract '{ctr_num}' references unknown supplier '{sup_code}'.",
                raw_payload=raw_contract,
                result=result,
            )
            return None

        currency = str(raw_contract.get("currency") or "USD").upper()
        tol_pct = to_decimal(raw_contract.get("priceTolerancePct", "1.5000"), field_name="priceTolerancePct")
        tcv = quantize_ledger(
            to_decimal(
                raw_contract.get("annualCeilingAmount") or raw_contract.get("totalContractValue") or "0",
                field_name="annualCeilingAmount",
            )
        )
        eff_from = _parse_date(raw_contract["effectiveFrom"])
        eff_to = _parse_date(raw_contract["effectiveTo"]) if raw_contract.get("effectiveTo") else None
        price_sched = self._normalize_price_schedule(
            raw_contract.get("commercialSchedule") or [],
            currency=currency,
            tolerance_pct=tol_pct,
        )
        now = _utcnow()

        ctr = self.db.execute(
            select(Contract).where(
                Contract.organization_id == self.org_id,
                Contract.contract_number == ctr_num,
            )
        ).scalar_one_or_none()

        ck_meta = {
            "contract_type": "MSA",
            "contract_status": "ACTIVE" if str(raw_contract.get("status", "ACTIVE")).upper() == "ACTIVE" else "EXPIRED",
            "source_system": "APEX_DMS",
            "source_record_id": ext_id,
            "original_document_refs": [d.get("documentId") for d in raw_documents if d.get("documentId")],
            "provenance": [
                {
                    "source_system": "APEX_DMS",
                    "source_record_id": ext_id,
                    "document_ref": raw_contract.get("contractNumber"),
                }
            ],
        }

        if ctr is None:
            ctr = Contract(
                organization_id=self.org_id,
                supplier_id=sup_id,
                contract_number=ctr_num,
                title=str(raw_contract.get("title") or ctr_num)[:255],
                contract_type=str(raw_contract.get("contractType") or "MSA")[:100],
                status="Active" if str(raw_contract.get("status", "ACTIVE")).upper() == "ACTIVE" else str(raw_contract.get("status")),
                currency=currency,
                total_contract_value=tcv,
                effective_date=eff_from,
                expiration_date=eff_to,
                payment_terms=str(raw_contract.get("paymentTerms") or "Net 45")[:64],
                covered_plants=[str(raw_contract["plantCode"])] if raw_contract.get("plantCode") else [],
                price_schedule=price_sched,
                record_origin="INTEGRATED",
                source_system_id=dms_sys.id,
                external_record_id=ext_id[:160],
                external_version=str(raw_contract.get("currentVersion") or "v1.0")[:64],
                source_updated_at=_parse_dt(raw_contract.get("updatedAt")),
                last_synced_at=now,
                last_source_payload_sha256=sha,
                sync_status="SYNCED",
                provenance_metadata={"contract_knowledge": ck_meta, "scenario_id": raw_contract.get("scenarioId")},
            )
            self.db.add(ctr)
            self.db.flush()
        else:
            ctr.title = str(raw_contract.get("title") or ctr.title)[:255]
            ctr.total_contract_value = tcv
            ctr.payment_terms = str(raw_contract.get("paymentTerms") or ctr.payment_terms)[:64]
            ctr.price_schedule = price_sched
            ctr.external_version = str(raw_contract.get("currentVersion") or ctr.external_version or "v1.0")[:64]
            ctr.source_updated_at = _parse_dt(raw_contract.get("updatedAt")) or ctr.source_updated_at
            ctr.last_synced_at = now
            ctr.last_source_payload_sha256 = sha
            ctr.sync_status = "SYNCED"
            meta = dict(ctr.provenance_metadata or {})
            meta["contract_knowledge"] = ck_meta
            ctr.provenance_metadata = meta
            ctr.updated_at = now
            self.db.flush()

        # Idempotent ExternalMasterMapping for CONTRACT
        master_map = self.db.execute(
            select(ExternalMasterMapping).where(
                ExternalMasterMapping.organization_id == self.org_id,
                ExternalMasterMapping.source_system_id == dms_sys.id,
                ExternalMasterMapping.entity_type == "CONTRACT",
                ExternalMasterMapping.external_entity_id == ctr_num,
            )
        ).scalar_one_or_none()
        if master_map is None:
            self.db.add(
                ExternalMasterMapping(
                    organization_id=self.org_id,
                    source_system_id=dms_sys.id,
                    entity_type="CONTRACT",
                    external_entity_id=ctr_num,
                    external_version=str(raw_contract.get("currentVersion") or "v1.0")[:64],
                    contract_id=ctr.id,
                    verified=True,
                    mapping_status="ACTIVE",
                )
            )
            self.db.flush()

        # Documents for this contract
        docs_by_code: dict[str, Document] = {}
        for raw_doc in raw_documents:
            doc = self._upsert_dms_document(
                raw_doc,
                dms_sys=dms_sys,
                supplier_id=sup_id,
                contract_id=ctr.id,
                result=result,
            )
            docs_by_code[doc.document_code] = doc
            self._upsert_correlation_link(
                from_type="CONTRACT",
                from_id=ctr.id,
                to_type="DOCUMENT",
                to_id=doc.id,
                relationship_type="REFERENCES",
                match_method="EXACT_REF_ID",
                anchor_contract_id=ctr.id,
                evidence_note=f"ApexDMS document {doc.document_code} ({doc.document_role})",
                result=result,
            )

        # Immutable ContractVersions (ordered by sequenceNumber; NEVER direct UPDATE on contract_versions!)
        sorted_versions = sorted(raw_versions, key=lambda v: int(v.get("sequenceNumber") or 1))
        existing_versions = list(
            self.db.execute(
                select(ContractVersion)
                .where(
                    ContractVersion.organization_id == self.org_id,
                    ContractVersion.contract_id == ctr.id,
                )
                .order_by(ContractVersion.sequence_number.asc())
            ).scalars()
        )
        ver_by_num: dict[str, ContractVersion] = {v.version_number: v for v in existing_versions}
        latest_version: Optional[ContractVersion] = existing_versions[-1] if existing_versions else None

        for idx, raw_v in enumerate(sorted_versions):
            v_num = str(raw_v.get("versionLabel") or raw_v.get("versionNumber"))
            if v_num in ver_by_num:
                # Finalized/persisted version is immutable — never overwrite!
                result.contract_versions_skipped_immutable += 1
                latest_version = ver_by_num[v_num]
                continue

            v_seq = int(raw_v.get("sequenceNumber") or (len(ver_by_num) + 1))
            v_eff_from = _parse_date(raw_v["effectiveFrom"])
            v_eff_to = _parse_date(raw_v["effectiveTo"]) if raw_v.get("effectiveTo") else None
            is_last_in_batch = idx == len(sorted_versions) - 1
            raw_v_status = str(raw_v.get("versionStatus") or raw_v.get("status") or "EFFECTIVE").upper()
            v_status = "SUPERSEDED" if (raw_v_status == "SUPERSEDED" or not is_last_in_batch) else "EFFECTIVE"
            v_is_current = is_last_in_batch and v_status == "EFFECTIVE"

            # If a previously persisted EFFECTIVE version is being superseded by a newly arriving version,
            # close it cleanly via the 0008 SECURITY DEFINER procedure (never direct UPDATE on contract_versions!).
            # Per Migration 0008, an already-set `effective_to` is immutable and must be passed unchanged.
            if latest_version is not None and latest_version.version_status == "EFFECTIVE" and v_is_current:
                close_date = (
                    latest_version.effective_to
                    if latest_version.effective_to is not None
                    else v_eff_from
                )
                self.db.execute(
                    text("SELECT public.scc_supersede_contract_version(:org_id, :ctr_id, :ver_id, :eff_to)"),
                    {
                        "org_id": self.org_id,
                        "ctr_id": ctr.id,
                        "ver_id": latest_version.id,
                        "eff_to": close_date,
                    },
                )
                self.db.flush()

            v_doc_code = raw_v.get("executedDocumentId") or raw_v.get("documentRef")
            v_doc = docs_by_code.get(str(v_doc_code)) if v_doc_code else None
            v_sched = self._normalize_price_schedule(
                raw_v.get("commercialSchedule") or raw_contract.get("commercialSchedule") or [],
                currency=currency,
                tolerance_pct=tol_pct,
            )
            v_kind = "BASE" if v_seq == 1 else "AMENDMENT"
            v_sha = _sha256_json(raw_v)
            exec_doc_sha = v_doc.sha256_digest if v_doc is not None else v_sha

            hdr_snapshot = {
                "price_schedule": v_sched,
                "currency": currency,
                "price_tolerance_pct": str(tol_pct),
                "_ck_meta": {
                    "version_kind": "ORIGINAL" if v_seq == 1 else "EXECUTED",
                    "execution_status": "SUPERSEDED" if v_status == "SUPERSEDED" else "EXECUTED",
                    "approval_status": "APPROVED",
                    "authority_status": "SUPERSEDED" if v_status == "SUPERSEDED" else "AUTHORITATIVE",
                    "is_finalized": True,
                    "source_document_ref": str(v_doc_code or ctr_num),
                    "document_sha256": exec_doc_sha,
                    "source_system": "APEX_DMS",
                    "source_record_id": str(raw_v.get("sourceRecordId") or f"{ctr_num}:{v_num}"),
                    "provenance": [
                        {
                            "source_system": "APEX_DMS",
                            "source_record_id": str(raw_v.get("sourceRecordId") or f"{ctr_num}:{v_num}"),
                            "document_ref": str(v_doc_code or ctr_num),
                            "document_sha256": exec_doc_sha,
                        }
                    ],
                },
            }

            cv = ContractVersion(
                organization_id=self.org_id,
                contract_id=ctr.id,
                sequence_number=v_seq,
                version_number=v_num,
                amendment_code=f"{ctr_num}-{v_num}"[:64],
                version_kind=v_kind,
                version_status=v_status,
                is_current=v_is_current,
                supersedes_version_id=latest_version.id if latest_version is not None else None,
                title=f"{ctr.title} ({v_num})"[:255],
                status="Superseded" if v_status == "SUPERSEDED" else "Executed Active",
                effective_from=v_eff_from,
                effective_to=v_eff_to,
                commercial_delta=Decimal("0.0000"),
                clause_summary=str(raw_v.get("summary") or f"Synced from ApexDMS {v_num}"),
                executed_document_id=v_doc.id if v_doc is not None else None,
                executed_document_sha256=exec_doc_sha,
                executed_at=_parse_dt(raw_v.get("createdAt")) or now,
                currency=currency,
                total_contract_value_snapshot=tcv,
                payment_terms_snapshot=ctr.payment_terms,
                covered_plants_snapshot=list(ctr.covered_plants or []),
                price_schedule_snapshot=v_sched,
                header_terms_snapshot=hdr_snapshot,
                snapshot_provenance="SOURCE_VERIFIED",
                record_origin="INTEGRATED",
                source_system_id=dms_sys.id,
                external_record_id=str(raw_v.get("sourceRecordId") or f"{ctr_num}:{v_num}")[:160],
                external_version=v_num,
                source_payload_sha256=v_sha,
                ingested_event_id=ev.id,
            )
            self.db.add(cv)
            self.db.flush()
            ver_by_num[v_num] = cv
            latest_version = cv
            result.contract_versions_inserted += 1

        if latest_version is not None and latest_version.is_current:
            ctr.current_version_id = latest_version.id
            self.db.flush()

        # Amendments (preserving executed vs unsigned draft strictly!)
        for idx, raw_amd in enumerate(sorted(raw_amendments, key=lambda a: str(a.get("amendmentNumber") or "")), start=1):
            amd_code = str(raw_amd["amendmentNumber"])
            amd_ext_id = str(raw_amd["sourceRecordId"])
            amd_sha = _sha256_json(raw_amd)
            raw_status = str(raw_amd.get("status") or "DRAFT").upper()
            is_executed = raw_status == "EXECUTED" and bool(raw_amd.get("signedByBuyer")) and bool(raw_amd.get("signedBySupplier"))
            rel_refs = raw_amd.get("relatedRefs") or {}
            amd_doc_code = (
                raw_amd.get("documentRef")
                or rel_refs.get("executed_document_id")
                or rel_refs.get("document_id")
                or (f"DMS-{amd_code}" if f"DMS-{amd_code}" in docs_by_code else None)
            )
            amd_doc = docs_by_code.get(str(amd_doc_code)) if amd_doc_code else None
            exec_doc_sha = amd_doc.sha256_digest if (is_executed and amd_doc is not None) else (amd_sha if is_executed else None)

            # Parse revised price schedule from ApexDMS flat fields (`skuCode`, `newUnitPrice`) or `commercialImpact`
            revised_prices: list[dict[str, Any]] = []
            sku = raw_amd.get("skuCode") or (raw_amd.get("commercialImpact") or {}).get("sku_code")
            new_p = raw_amd.get("newUnitPrice") or (raw_amd.get("commercialImpact") or {}).get("new_unit_price")
            if sku and new_p is not None:
                revised_prices.append(
                    {
                        "skuCode": str(sku).strip().upper(),
                        "unitPrice": str(quantize_ledger(to_decimal(new_p, field_name="newUnitPrice"))),
                        "currency": raw_amd.get("currency") or currency,
                        "maxAllowedVariancePct": str(tol_pct),
                    }
                )

            proposed_delta = {
                "price_schedule": revised_prices,
                "currency": currency,
                "_ck_meta": {
                    "amendment_number": idx,
                    "lifecycle_state": "EXECUTED" if is_executed else "DRAFT",
                    "approval_status": "APPROVED" if is_executed else "PENDING_REVIEW",
                    "execution_status": "EXECUTED" if is_executed else "DRAFT",
                    "authority_status": "AUTHORITATIVE" if is_executed else "PENDING_REVIEW",
                    "origin_type": "INTEGRATION",
                    "original_terms": {},
                    "source_document_ref": str(amd_doc_code) if amd_doc_code else None,
                    "document_sha256": amd_doc.sha256_digest if amd_doc else amd_sha,
                    "executed_document_ref": str(amd_doc_code) if is_executed and amd_doc_code else None,
                    "executed_document_sha256": exec_doc_sha,
                    "evidence_references": [
                        {
                            "source_system": "APEX_DMS",
                            "source_record_id": amd_ext_id,
                            "document_ref": str(amd_doc_code or amd_code),
                            "document_sha256": amd_doc.sha256_digest if amd_doc else amd_sha,
                        }
                    ],
                },
            }

            existing_amd = self.db.execute(
                select(ContractAmendment).where(
                    ContractAmendment.organization_id == self.org_id,
                    ContractAmendment.contract_id == ctr.id,
                    ContractAmendment.amendment_code == amd_code,
                )
            ).scalar_one_or_none()
            if existing_amd is None:
                amd_row = ContractAmendment(
                    organization_id=self.org_id,
                    contract_id=ctr.id,
                    resulting_version_id=latest_version.id if (is_executed and latest_version) else None,
                    amendment_code=amd_code[:64],
                    proposed_version_number=str(raw_amd.get("targetVersion") or f"v{idx + 1}.0")[:32],
                    amendment_kind="AMENDMENT",
                    amendment_state="EXECUTED" if is_executed else "DRAFT",
                    title=str(raw_amd.get("title") or amd_code)[:255],
                    change_summary=str(raw_amd.get("summary") or ""),
                    effective_from=_parse_date(raw_amd["effectiveFrom"]),
                    currency=currency,
                    modified_clauses=[str(raw_amd.get("amendmentType") or "PRICE_REVISION")],
                    proposed_terms_delta=proposed_delta,
                    origin_type="INTEGRATION",
                    source_system_id=dms_sys.id,
                    external_record_id=amd_ext_id[:160],
                    source_payload_sha256=amd_sha,
                    ingested_event_id=ev.id,
                    source_document_id=amd_doc.id if amd_doc else None,
                    executed_document_id=amd_doc.id if (is_executed and amd_doc) else None,
                    legal_approver=str(raw_amd.get("signedByBuyer")) if is_executed and raw_amd.get("signedByBuyer") else None,
                    executed_at=_parse_dt(raw_amd.get("updatedAt")) if is_executed else None,
                )
                self.db.add(amd_row)
            else:
                existing_amd.amendment_state = "EXECUTED" if is_executed else "DRAFT"
                existing_amd.proposed_terms_delta = proposed_delta
                existing_amd.source_payload_sha256 = amd_sha
                existing_amd.updated_at = now
            self.db.flush()
            result.contract_amendments_upserted += 1

        result.contracts_upserted += 1
        result.contract_ids_by_number[ctr_num] = ctr.id
        return ctr

    def _upsert_purchase_order(
        self,
        raw: dict[str, Any],
        *,
        erp_sys: SourceSystem,
        batch_id: UUID,
        result: C01UpsertResult,
    ) -> Optional[PurchaseOrder]:
        po_num = str(raw["poNumber"]).strip()
        ext_id = str(raw["sourceRecordId"])
        sup_code = str(raw.get("supplierCode") or "").strip()
        ctr_num = str(raw.get("contractNumber") or "").strip() or None
        sha = _sha256_json(raw)

        ev, _ = self._record_ingestion_event(
            source_system_id=erp_sys.id,
            batch_id=batch_id,
            external_event_id=f"ERP-PO-{ext_id}-{sha[:12]}",
            source_entity_type="PURCHASE_ORDER",
            external_record_id=ext_id,
            event_type="PO_UPSERT",
            raw_payload=raw,
            external_version=raw.get("recordVersion"),
            source_occurred_at=_parse_dt(raw.get("updatedAt") or raw.get("createdAt")),
            result=result,
        )

        sup_id = result.supplier_ids_by_code.get(sup_code)
        if sup_id is None:
            sup_row = self.db.execute(
                select(Supplier).where(Supplier.organization_id == self.org_id, Supplier.code == sup_code)
            ).scalar_one_or_none()
            sup_id = sup_row.id if sup_row else None
        if sup_id is None:
            self._quarantine_record(
                source_system_id=erp_sys.id,
                ingestion_event_id=ev.id,
                source_entity_type="PURCHASE_ORDER",
                external_record_id=ext_id,
                reason_code="UNMAPPED_SUPPLIER",
                reason_detail=f"PurchaseOrder '{po_num}' references unknown supplier '{sup_code}'.",
                raw_payload=raw,
                result=result,
            )
            return None

        contract_id: Optional[UUID] = None
        if ctr_num:
            contract_id = result.contract_ids_by_number.get(ctr_num)
            if contract_id is None:
                ctr_row = self.db.execute(
                    select(Contract).where(
                        Contract.organization_id == self.org_id,
                        Contract.contract_number == ctr_num,
                    )
                ).scalar_one_or_none()
                contract_id = ctr_row.id if ctr_row else None
            if contract_id is None:
                self._quarantine_record(
                    source_system_id=erp_sys.id,
                    ingestion_event_id=ev.id,
                    source_entity_type="PURCHASE_ORDER",
                    external_record_id=ext_id,
                    reason_code="UNMAPPED_CONTRACT",
                    reason_detail=f"PurchaseOrder '{po_num}' references unknown contract '{ctr_num}'.",
                    raw_payload=raw,
                    result=result,
                )
                return None

        currency = str(raw.get("currency") or "USD").upper()
        total_amt = quantize_ledger(to_decimal(raw.get("totalAmount", "0"), field_name="totalAmount"))
        status_map = {
            "RELEASED": "OPEN",
            "OPEN": "OPEN",
            "ACKNOWLEDGED": "ACKNOWLEDGED",
            "PARTIALLY_DELIVERED": "PARTIALLY_DELIVERED",
            "DELIVERED": "DELIVERED",
            "CLOSED": "CLOSED",
            "CANCELLED": "CANCELLED",
        }
        po_status = status_map.get(str(raw.get("status") or "OPEN").upper(), "OPEN")
        now = _utcnow()

        po = self.db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == self.org_id,
                PurchaseOrder.po_number == po_num,
            )
        ).scalar_one_or_none()
        if po is None:
            po = PurchaseOrder(
                organization_id=self.org_id,
                supplier_id=sup_id,
                contract_id=contract_id,
                source_system_id=erp_sys.id,
                external_record_id=ext_id[:160],
                external_version=str(raw.get("recordVersion") or "1.0")[:64],
                po_number=po_num,
                po_status=po_status,
                order_category="GOODS",
                source_currency=currency,
                currency=currency,
                source_total_amount=total_amt,
                order_date=_parse_date(raw["orderDate"]),
                expected_delivery_date=_parse_date(raw["expectedDeliveryDate"]) if raw.get("expectedDeliveryDate") else None,
                buyer_name=raw.get("buyerName"),
                payment_terms=raw.get("paymentTerms"),
                source_updated_at=_parse_dt(raw.get("updatedAt")),
                last_synced_at=now,
                ingested_event_id=ev.id,
                raw_metadata=raw,
            )
            self.db.add(po)
            self.db.flush()
        else:
            po.contract_id = contract_id
            po.po_status = po_status
            po.source_total_amount = total_amt
            po.external_version = str(raw.get("recordVersion") or po.external_version or "1.0")[:64]
            po.source_updated_at = _parse_dt(raw.get("updatedAt")) or po.source_updated_at
            po.last_synced_at = now
            po.raw_metadata = raw
            self.db.flush()

        for line in raw.get("lines") or []:
            line_num = int(line.get("line_number") or line.get("lineNumber") or 1)
            qty = quantize_ledger(to_decimal(line.get("ordered_qty") or line.get("orderedQty"), field_name="ordered_qty"))
            unit_p = quantize_ledger(to_decimal(line.get("unit_price") or line.get("unitPrice"), field_name="unit_price"))
            line_tot = quantize_ledger(
                to_decimal(line.get("line_total") or line.get("lineTotal") or (qty * unit_p), field_name="line_total")
            )
            uom = str(line.get("uom") or "EA")
            sku = str(line.get("sku_code") or line.get("skuCode") or "UNKNOWN").strip().upper()
            desc = str(line.get("description") or sku)[:255]

            existing_line = self.db.execute(
                select(PurchaseOrderLine).where(
                    PurchaseOrderLine.organization_id == self.org_id,
                    PurchaseOrderLine.purchase_order_id == po.id,
                    PurchaseOrderLine.line_number == line_num,
                )
            ).scalar_one_or_none()
            if existing_line is None:
                self.db.add(
                    PurchaseOrderLine(
                        organization_id=self.org_id,
                        purchase_order_id=po.id,
                        line_number=line_num,
                        external_line_id=str(line.get("po_line_id") or f"{po_num}-L{line_num}")[:120],
                        line_type="GOODS",
                        material_sku=sku,
                        material_description=desc,
                        source_uom=uom,
                        uom=uom,
                        ordered_qty=qty,
                        po_unit_price=unit_p,
                        source_line_total=line_tot,
                        currency=currency,
                        inspection_required=self.config.default_inspection_required,
                        expected_delivery_date=po.expected_delivery_date,
                        line_status="OPEN",
                        raw_metadata=line,
                    )
                )
            else:
                existing_line.ordered_qty = qty
                existing_line.po_unit_price = unit_p
                existing_line.source_line_total = line_tot
                existing_line.raw_metadata = line
            self.db.flush()

        if contract_id is not None:
            self._upsert_correlation_link(
                from_type="CONTRACT",
                from_id=contract_id,
                to_type="PURCHASE_ORDER",
                to_id=po.id,
                relationship_type="GOVERNS",
                match_method="EXACT_REF_ID",
                anchor_contract_id=contract_id,
                anchor_po_id=po.id,
                evidence_note=f"PO {po_num} references contract {ctr_num}",
                result=result,
            )

        result.purchase_orders_upserted += 1
        result.po_ids_by_number[po_num] = po.id
        return po

    def _upsert_goods_receipt(
        self,
        raw: dict[str, Any],
        *,
        erp_sys: SourceSystem,
        batch_id: UUID,
        result: C01UpsertResult,
    ) -> Optional[GoodsReceipt]:
        grn_num = str(raw["grnNumber"]).strip()
        ext_id = str(raw["sourceRecordId"])
        po_num = str(raw.get("poNumber") or "").strip()
        sha = _sha256_json(raw)

        ev, _ = self._record_ingestion_event(
            source_system_id=erp_sys.id,
            batch_id=batch_id,
            external_event_id=f"ERP-GRN-{ext_id}-{sha[:12]}",
            source_entity_type="GOODS_RECEIPT",
            external_record_id=ext_id,
            event_type="GRN_UPSERT",
            raw_payload=raw,
            external_version=raw.get("recordVersion"),
            source_occurred_at=_parse_dt(raw.get("updatedAt") or raw.get("createdAt")),
            result=result,
        )

        po = self.db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.organization_id == self.org_id,
                PurchaseOrder.po_number == po_num,
            )
        ).scalar_one_or_none()
        if po is None:
            self._quarantine_record(
                source_system_id=erp_sys.id,
                ingestion_event_id=ev.id,
                source_entity_type="GOODS_RECEIPT",
                external_record_id=ext_id,
                reason_code="MISSING_PARENT_PO",
                reason_detail=f"GoodsReceipt '{grn_num}' references unknown PO '{po_num}'.",
                raw_payload=raw,
                result=result,
            )
            return None

        insp_status = "NOT_REQUIRED" if not self.config.default_inspection_required else "PENDING_INSPECTION"
        now = _utcnow()
        grn = self.db.execute(
            select(GoodsReceipt).where(
                GoodsReceipt.organization_id == self.org_id,
                GoodsReceipt.grn_number == grn_num,
            )
        ).scalar_one_or_none()
        if grn is None:
            grn = GoodsReceipt(
                organization_id=self.org_id,
                supplier_id=po.supplier_id,
                purchase_order_id=po.id,
                source_system_id=erp_sys.id,
                external_record_id=ext_id[:160],
                external_version=str(raw.get("recordVersion") or "1.0")[:64],
                grn_number=grn_num,
                po_number_ref=po_num,
                receipt_date=_parse_date(raw["receiptDate"]),
                delivery_note_ref=raw.get("deliveryNoteRef"),
                receipt_status="POSTED",
                source_inspection_status=insp_status,
                source_updated_at=_parse_dt(raw.get("updatedAt")),
                last_synced_at=now,
                ingested_event_id=ev.id,
                raw_metadata=raw,
            )
            self.db.add(grn)
            self.db.flush()
        else:
            grn.last_synced_at = now
            grn.raw_metadata = raw
            self.db.flush()

        po_lines_by_num = {
            pl.line_number: pl
            for pl in self.db.execute(
                select(PurchaseOrderLine).where(
                    PurchaseOrderLine.organization_id == self.org_id,
                    PurchaseOrderLine.purchase_order_id == po.id,
                )
            ).scalars()
        }
        for idx, line in enumerate(raw.get("lines") or [], start=1):
            po_line_num = int(line.get("po_line_number") or line.get("poLineNumber") or idx)
            po_line = po_lines_by_num.get(po_line_num)
            if po_line is None:
                continue
            qty = quantize_ledger(to_decimal(line.get("received_qty") or line.get("receivedQty"), field_name="received_qty"))
            uom = str(line.get("uom") or po_line.uom)
            existing_gl = self.db.execute(
                select(GoodsReceiptLine).where(
                    GoodsReceiptLine.organization_id == self.org_id,
                    GoodsReceiptLine.goods_receipt_id == grn.id,
                    GoodsReceiptLine.line_number == idx,
                )
            ).scalar_one_or_none()
            if existing_gl is None:
                self.db.add(
                    GoodsReceiptLine(
                        organization_id=self.org_id,
                        goods_receipt_id=grn.id,
                        purchase_order_line_id=po_line.id,
                        line_number=idx,
                        external_line_id=str(line.get("grn_line_id") or f"{grn_num}-L{idx}")[:120],
                        material_sku=str(line.get("sku_code") or po_line.material_sku).strip().upper(),
                        source_uom=uom,
                        uom=uom,
                        received_qty=qty,
                        raw_metadata=line,
                    )
                )
            else:
                existing_gl.received_qty = qty
                existing_gl.raw_metadata = line
            self.db.flush()

        self._upsert_correlation_link(
            from_type="PURCHASE_ORDER",
            from_id=po.id,
            to_type="GOODS_RECEIPT",
            to_id=grn.id,
            relationship_type="FULFILLS",
            match_method="PO_NUMBER_MATCH",
            anchor_contract_id=po.contract_id,
            anchor_po_id=po.id,
            evidence_note=f"GRN {grn_num} fulfills PO {po_num}",
            result=result,
        )
        result.goods_receipts_upserted += 1
        return grn

    def _upsert_invoice(
        self,
        raw: dict[str, Any],
        *,
        erp_sys: SourceSystem,
        batch_id: UUID,
        result: C01UpsertResult,
    ) -> Optional[SupplierInvoice]:
        inv_num = str(raw["invoiceNumber"]).strip()
        ext_id = str(raw["sourceRecordId"])
        sup_code = str(raw.get("supplierCode") or "").strip()
        po_num = str(raw.get("poNumber") or "").strip() or None
        doc_type = str(raw.get("documentType") or "INVOICE").upper()
        if doc_type not in ("INVOICE", "CREDIT_NOTE", "DEBIT_NOTE"):
            doc_type = "INVOICE"
        sha = _sha256_json(raw)

        ev, _ = self._record_ingestion_event(
            source_system_id=erp_sys.id,
            batch_id=batch_id,
            external_event_id=f"ERP-INV-{ext_id}-{sha[:12]}",
            source_entity_type="SUPPLIER_INVOICE",
            external_record_id=ext_id,
            event_type="INVOICE_UPSERT",
            raw_payload=raw,
            external_version=raw.get("recordVersion"),
            source_occurred_at=_parse_dt(raw.get("updatedAt") or raw.get("createdAt")),
            result=result,
        )

        sup_id = result.supplier_ids_by_code.get(sup_code)
        if sup_id is None:
            sup_row = self.db.execute(
                select(Supplier).where(Supplier.organization_id == self.org_id, Supplier.code == sup_code)
            ).scalar_one_or_none()
            sup_id = sup_row.id if sup_row else None
        if sup_id is None:
            self._quarantine_record(
                source_system_id=erp_sys.id,
                ingestion_event_id=ev.id,
                source_entity_type="SUPPLIER_INVOICE",
                external_record_id=ext_id,
                reason_code="UNMAPPED_SUPPLIER",
                reason_detail=f"Invoice '{inv_num}' references unknown supplier '{sup_code}'.",
                raw_payload=raw,
                result=result,
            )
            return None

        po: Optional[PurchaseOrder] = None
        if po_num:
            po = self.db.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.organization_id == self.org_id,
                    PurchaseOrder.po_number == po_num,
                )
            ).scalar_one_or_none()
            if po is None:
                self._quarantine_record(
                    source_system_id=erp_sys.id,
                    ingestion_event_id=ev.id,
                    source_entity_type="SUPPLIER_INVOICE",
                    external_record_id=ext_id,
                    reason_code="MISSING_PARENT_PO",
                    reason_detail=f"Invoice '{inv_num}' references unknown PO '{po_num}'.",
                    raw_payload=raw,
                    result=result,
                )
                return None

        currency = str(raw.get("currency") or "USD").upper()
        src_sub = quantize_ledger(to_decimal(raw.get("subtotalAmount", "0"), field_name="subtotalAmount"))
        src_tax = quantize_ledger(to_decimal(raw.get("taxAmount", "0"), field_name="taxAmount"))
        src_tot = quantize_ledger(to_decimal(raw.get("totalAmount", "0"), field_name="totalAmount"))
        sign = Decimal("-1") if doc_type == "CREDIT_NOTE" else Decimal("1")
        signed_sub = quantize_ledger(abs(src_sub) * sign)
        signed_tax = quantize_ledger(abs(src_tax) * sign)
        signed_tot = quantize_ledger(abs(src_tot) * sign)
        rounding_adj = quantize_ledger(signed_tot - (signed_sub + signed_tax))
        dup_fp = hashlib.sha256(f"{self.org_id}|{sup_id}|{inv_num}|{doc_type}".encode("utf-8")).hexdigest()
        now = _utcnow()

        inv = self.db.execute(
            select(SupplierInvoice).where(
                SupplierInvoice.organization_id == self.org_id,
                SupplierInvoice.source_system_id == erp_sys.id,
                SupplierInvoice.external_record_id == ext_id,
            )
        ).scalar_one_or_none()
        if inv is None:
            inv = SupplierInvoice(
                organization_id=self.org_id,
                supplier_id=sup_id,
                contract_id=po.contract_id if po else None,
                purchase_order_id=po.id if po else None,
                source_system_id=erp_sys.id,
                external_record_id=ext_id[:160],
                external_version=str(raw.get("recordVersion") or "1.0")[:64],
                invoice_number=inv_num,
                document_type=doc_type,
                invoice_domain="GOODS",
                po_number_ref=po_num,
                grn_number_ref=raw.get("grnNumber"),
                invoice_date=_parse_date(raw["invoiceDate"]),
                due_date=_parse_date(raw["dueDate"]) if raw.get("dueDate") else None,
                source_currency=currency,
                source_subtotal_amount=src_sub,
                source_tax_amount=src_tax,
                source_total_amount=src_tot,
                currency=currency,
                signed_subtotal_amount=signed_sub,
                signed_tax_amount=signed_tax,
                rounding_adjustment_amount=rounding_adj,
                signed_total_amount=signed_tot,
                source_invoice_status="POSTED",
                source_payment_status="UNPAID",
                duplicate_fingerprint=dup_fp,
                source_updated_at=_parse_dt(raw.get("updatedAt")),
                last_synced_at=now,
                ingested_event_id=ev.id,
                raw_metadata=raw,
            )
            self.db.add(inv)
            self.db.flush()
        else:
            inv.signed_subtotal_amount = signed_sub
            inv.signed_tax_amount = signed_tax
            inv.rounding_adjustment_amount = rounding_adj
            inv.signed_total_amount = signed_tot
            inv.last_synced_at = now
            inv.raw_metadata = raw
            self.db.flush()

        po_lines_by_sku: dict[str, PurchaseOrderLine] = {}
        po_lines_by_num: dict[int, PurchaseOrderLine] = {}
        if po is not None:
            for pl in self.db.execute(
                select(PurchaseOrderLine).where(
                    PurchaseOrderLine.organization_id == self.org_id,
                    PurchaseOrderLine.purchase_order_id == po.id,
                )
            ).scalars():
                po_lines_by_sku[pl.material_sku.upper()] = pl
                po_lines_by_num[pl.line_number] = pl

        for idx, line in enumerate(raw.get("lines") or [], start=1):
            sku = str(line.get("sku_code") or line.get("skuCode") or "").strip().upper() or None
            po_line = po_lines_by_sku.get(sku) if sku else po_lines_by_num.get(idx)
            qty = quantize_ledger(
                abs(
                    to_decimal(
                        line.get("invoiced_qty")
                        or line.get("invoicedQty")
                        or line.get("billed_qty")
                        or line.get("billedQty")
                        or "0",
                        field_name="invoiced_qty",
                    )
                )
            )
            unit_p = quantize_ledger(
                abs(
                    to_decimal(
                        line.get("unit_price")
                        or line.get("unitPrice")
                        or line.get("billed_unit_price")
                        or line.get("billedUnitPrice")
                        or "0",
                        field_name="unit_price",
                    )
                )
            )
            src_l_sub = quantize_ledger(
                to_decimal(
                    line.get("line_amount")
                    or line.get("lineAmount")
                    or line.get("line_subtotal")
                    or line.get("lineSubtotal")
                    or (qty * unit_p),
                    field_name="line_amount",
                )
            )
            src_l_tax = quantize_ledger(to_decimal(line.get("tax_amount") or line.get("taxAmount") or "0", field_name="tax_amount"))
            src_l_tot = quantize_ledger(src_l_sub + src_l_tax)
            s_l_sub = quantize_ledger(abs(src_l_sub) * sign)
            s_l_tax = quantize_ledger(abs(src_l_tax) * sign)
            s_l_tot = quantize_ledger(s_l_sub + s_l_tax)

            existing_il = self.db.execute(
                select(SupplierInvoiceLine).where(
                    SupplierInvoiceLine.organization_id == self.org_id,
                    SupplierInvoiceLine.invoice_id == inv.id,
                    SupplierInvoiceLine.line_number == idx,
                )
            ).scalar_one_or_none()
            if existing_il is None:
                self.db.add(
                    SupplierInvoiceLine(
                        organization_id=self.org_id,
                        invoice_id=inv.id,
                        purchase_order_line_id=po_line.id if po_line else None,
                        line_number=idx,
                        external_line_id=str(line.get("invoice_line_id") or f"{inv_num}-L{idx}")[:120],
                        charge_type="CREDIT_ADJUSTMENT" if doc_type == "CREDIT_NOTE" else "GOODS",
                        material_sku=sku,
                        description=str(line.get("description") or sku or inv_num)[:255],
                        source_uom=line.get("uom") or (po_line.uom if po_line else "EA"),
                        uom=line.get("uom") or (po_line.uom if po_line else "EA"),
                        billed_qty=qty,
                        billed_unit_price=unit_p,
                        source_line_subtotal=src_l_sub,
                        source_tax_amount=src_l_tax,
                        source_line_total=src_l_tot,
                        signed_line_subtotal=s_l_sub,
                        signed_tax_amount=s_l_tax,
                        signed_line_total=s_l_tot,
                        raw_metadata=line,
                    )
                )
            else:
                existing_il.billed_qty = qty
                existing_il.billed_unit_price = unit_p
                existing_il.signed_line_subtotal = s_l_sub
                existing_il.signed_tax_amount = s_l_tax
                existing_il.signed_line_total = s_l_tot
                existing_il.raw_metadata = line
            self.db.flush()

        if po is not None:
            self._upsert_correlation_link(
                from_type="PURCHASE_ORDER",
                from_id=po.id,
                to_type="SUPPLIER_INVOICE",
                to_id=inv.id,
                relationship_type="CREDITS" if doc_type == "CREDIT_NOTE" else "BILLS",
                match_method="PO_NUMBER_MATCH",
                anchor_contract_id=po.contract_id,
                anchor_po_id=po.id,
                evidence_note=f"Invoice {inv_num} ({doc_type}) bills PO {po_num}",
                result=result,
            )

        result.invoices_upserted += 1
        result.invoice_ids_by_number[inv_num] = inv.id
        return inv

    # ── Orchestrated Atomic Sync Entrypoint ──────────────────────────────────

    def sync_all(self) -> C01UpsertResult:
        """Fetch real ApexERP & ApexDMS data via HTTP and upsert atomically into SCC `0011`."""
        set_rls_org_context(self.db, self.org_id)

        # 1. Fetch upstream data from real ApexERP & ApexDMS APIs before mutating SCC
        suppliers = self._fetch_paginated(self.config.erp_client, self.config.erp_api_key, "/api/v1/suppliers")
        contracts = self._fetch_paginated(self.config.dms_client, self.config.dms_api_key, "/api/v1/contracts")
        amendments = self._fetch_paginated(self.config.dms_client, self.config.dms_api_key, "/api/v1/amendments")
        documents = self._fetch_paginated(self.config.dms_client, self.config.dms_api_key, "/api/v1/documents")
        pos = self._fetch_paginated(self.config.erp_client, self.config.erp_api_key, "/api/v1/purchase-orders")
        grns = self._fetch_paginated(self.config.erp_client, self.config.erp_api_key, "/api/v1/goods-receipts")
        invoices = self._fetch_paginated(self.config.erp_client, self.config.erp_api_key, "/api/v1/invoices")

        # Filter to requested scenarios when scenario_ids is specified (suppliers always included for FK safety)
        filtered_contracts = [c for c in contracts if self._matches_scenario(c)]
        filtered_pos = [p for p in pos if self._matches_scenario(p)]
        filtered_grns = [g for g in grns if self._matches_scenario(g)]
        filtered_invoices = [i for i in invoices if self._matches_scenario(i)]

        # Also include any contract referenced by a filtered PO even if the contract's own scenarioId differs
        referenced_ctr_nums = {str(p.get("contractNumber")) for p in filtered_pos if p.get("contractNumber")}
        selected_contracts_by_num: dict[str, dict[str, Any]] = {
            str(c["contractNumber"]): c for c in filtered_contracts
        }
        for c in contracts:
            if str(c["contractNumber"]) in referenced_ctr_nums:
                selected_contracts_by_num[str(c["contractNumber"])] = c

        # Fetch immutable version history per selected contract via real `/api/v1/contracts/{id}/versions`
        versions_by_ctr: dict[str, list[dict[str, Any]]] = {}
        for ctr_num, c in selected_contracts_by_num.items():
            ver_resp = self._get_json(
                self.config.dms_client,
                self.config.dms_api_key,
                f"/api/v1/contracts/{c['sourceRecordId']}/versions",
            )
            versions_by_ctr[ctr_num] = ver_resp.get("data") or []

        amendments_by_ctr: dict[str, list[dict[str, Any]]] = {}
        for a in amendments:
            amendments_by_ctr.setdefault(str(a.get("contractNumber") or ""), []).append(a)

        docs_by_ctr: dict[str, list[dict[str, Any]]] = {}
        for d in documents:
            if d.get("contractNumber"):
                docs_by_ctr.setdefault(str(d["contractNumber"]), []).append(d)

        # 2. Atomic DB upsert inside a savepoint/transaction — rolls back cleanly on any failure
        try:
            with self.db.begin_nested():
                set_rls_org_context(self.db, self.org_id)
                erp_sys = self._ensure_source_system(
                    system_code="APEX_ERP",
                    name="ApexERP Enterprise Resource Planning",
                    domain_type="ERP",
                    vendor_type="APEX_ERP",
                )
                dms_sys = self._ensure_source_system(
                    system_code="APEX_DMS",
                    name="ApexDMS Document & Contract Management",
                    domain_type="DMS",
                    vendor_type="APEX_DMS",
                )

                dms_cursor_before = self._get_checkpoint_cursor(dms_sys.id, "SYNC_EVENTS")
                erp_cursor_before = self._get_checkpoint_cursor(erp_sys.id, "SYNC_EVENTS")
                dms_sync_events, dms_cursor_after = self._fetch_sync_events(
                    self.config.dms_client, self.config.dms_api_key, cursor=dms_cursor_before
                )
                erp_sync_events, erp_cursor_after = self._fetch_sync_events(
                    self.config.erp_client, self.config.erp_api_key, cursor=erp_cursor_before
                )

                dms_batch = IngestionBatch(
                    organization_id=self.org_id,
                    source_system_id=dms_sys.id,
                    batch_code=f"DMS-{uuid4().hex[:12].upper()}",
                    ingestion_mode="SCHEDULED_POLL",
                    entity_scope="CONTRACTS_VERSIONS_AMENDMENTS_DOCUMENTS",
                    status="RUNNING",
                )
                erp_batch = IngestionBatch(
                    organization_id=self.org_id,
                    source_system_id=erp_sys.id,
                    batch_code=f"ERP-{uuid4().hex[:12].upper()}",
                    ingestion_mode="SCHEDULED_POLL",
                    entity_scope="SUPPLIERS_POS_GRNS_INVOICES",
                    status="RUNNING",
                )
                self.db.add_all([dms_batch, erp_batch])
                self.db.flush()

                result = C01UpsertResult(
                    organization_id=self.org_id,
                    source_tenant_id=self.config.source_tenant_id,
                    dms_batch_id=dms_batch.id,
                    erp_batch_id=erp_batch.id,
                )

                # Dependency order:
                # 1) Suppliers -> 2) Contracts/Docs/Versions/Amendments -> 3) POs -> 4) GRNs -> 5) Invoices
                for s in suppliers:
                    self._upsert_supplier(s, erp_sys=erp_sys, batch_id=erp_batch.id, result=result)

                for ctr_num, c in selected_contracts_by_num.items():
                    self._upsert_contract_bundle(
                        c,
                        raw_versions=versions_by_ctr.get(ctr_num, []),
                        raw_amendments=amendments_by_ctr.get(ctr_num, []),
                        raw_documents=docs_by_ctr.get(ctr_num, []),
                        dms_sys=dms_sys,
                        batch_id=dms_batch.id,
                        result=result,
                    )

                if self.config.fail_after_stage == "CONTRACTS":
                    raise RuntimeError(
                        _redact_secrets(
                            f"Simulated mid-batch failure after CONTRACTS (api_key={self.config.dms_api_key})",
                            self.config._secrets,
                        )
                    )

                for po in filtered_pos:
                    self._upsert_purchase_order(po, erp_sys=erp_sys, batch_id=erp_batch.id, result=result)

                if self.config.fail_after_stage == "PURCHASE_ORDERS":
                    raise RuntimeError("Simulated mid-batch failure after PURCHASE_ORDERS")

                for grn in filtered_grns:
                    self._upsert_goods_receipt(grn, erp_sys=erp_sys, batch_id=erp_batch.id, result=result)

                for inv in filtered_invoices:
                    self._upsert_invoice(inv, erp_sys=erp_sys, batch_id=erp_batch.id, result=result)

                # Record incremental sync feed events idempotently
                for sev in dms_sync_events:
                    self._record_ingestion_event(
                        source_system_id=dms_sys.id,
                        batch_id=dms_batch.id,
                        external_event_id=str(sev["eventId"]),
                        source_entity_type=str(sev.get("entityType") or "SYNC_EVENT"),
                        external_record_id=str(sev.get("sourceRecordId") or sev["eventId"]),
                        event_type=str(sev.get("eventType") or "SYNC_EVENT"),
                        raw_payload=sev,
                        source_occurred_at=_parse_dt(sev.get("occurredAt")),
                        result=result,
                    )
                for sev in erp_sync_events:
                    self._record_ingestion_event(
                        source_system_id=erp_sys.id,
                        batch_id=erp_batch.id,
                        external_event_id=str(sev["eventId"]),
                        source_entity_type=str(sev.get("entityType") or "SYNC_EVENT"),
                        external_record_id=str(sev.get("sourceRecordId") or sev["eventId"]),
                        event_type=str(sev.get("eventType") or "SYNC_EVENT"),
                        raw_payload=sev,
                        source_occurred_at=_parse_dt(sev.get("occurredAt")),
                        result=result,
                    )

                now = _utcnow()
                dms_batch.status = "PARTIAL_SUCCESS" if result.records_quarantined else "SUCCEEDED"
                dms_batch.records_received = result.contracts_upserted + result.documents_upserted
                dms_batch.records_applied = result.contracts_upserted + result.contract_versions_inserted
                dms_batch.records_quarantined = result.records_quarantined
                dms_batch.completed_at = now

                erp_batch.status = "PARTIAL_SUCCESS" if result.records_quarantined else "SUCCEEDED"
                erp_batch.records_received = (
                    result.suppliers_upserted
                    + result.purchase_orders_upserted
                    + result.goods_receipts_upserted
                    + result.invoices_upserted
                )
                erp_batch.records_applied = erp_batch.records_received
                erp_batch.records_quarantined = result.records_quarantined
                erp_batch.completed_at = now

                # Advance checkpoints ONLY after all canonical upserts succeed!
                dms_token = str(dms_cursor_after) if dms_cursor_after is not None else None
                erp_token = str(erp_cursor_after) if erp_cursor_after is not None else None
                self._advance_checkpoint(
                    source_system_id=dms_sys.id,
                    entity_type="SYNC_EVENTS",
                    cursor_token=dms_token,
                    batch_id=dms_batch.id,
                )
                self._advance_checkpoint(
                    source_system_id=erp_sys.id,
                    entity_type="SYNC_EVENTS",
                    cursor_token=erp_token,
                    batch_id=erp_batch.id,
                )
                result.dms_cursor_after = dms_token
                result.erp_cursor_after = erp_token

            self.db.commit()
            return result
        except Exception as exc:
            self.db.rollback()
            safe_msg = _redact_secrets(str(exc), self.config._secrets)
            if isinstance(exc, (SourceTenantMappingError, SourceApiError)):
                raise type(exc)(safe_msg) from None
            raise RuntimeError(safe_msg) from None
