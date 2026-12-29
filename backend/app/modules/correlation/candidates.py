"""Tenant-Isolated Normalized Record Index for Cross-Source Correlation (Phase 1, Task 10)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.modules.normalization.schemas import CanonicalEntityType, NormalizedRecordResult


@dataclass
class NormalizedRecordIndex:
    """In-memory tenant-scoped index of normalized records for deterministic rule evaluation.

    Strictly filters out records belonging to any other tenant (prevents cross-tenant
    identifier collisions at index construction time).
    """

    tenant_id: str
    records_by_type: dict[CanonicalEntityType, list[NormalizedRecordResult]] = field(
        default_factory=lambda: defaultdict(list)
    )
    by_key: dict[tuple[CanonicalEntityType, str], list[NormalizedRecordResult]] = field(
        default_factory=lambda: defaultdict(list)
    )
    cross_tenant_rejected_count: int = 0

    @classmethod
    def build(
        cls, tenant_id: str, records: list[NormalizedRecordResult]
    ) -> "NormalizedRecordIndex":
        idx = cls(tenant_id=tenant_id)
        for rec in records:
            if rec.tenant_id != tenant_id:
                idx.cross_tenant_rejected_count += 1
                continue
            if rec.canonical_payload is None or rec.canonical_id is None:
                continue
            idx.records_by_type[rec.entity_type].append(rec)
            payload = rec.canonical_payload
            for k in _extract_index_keys(rec.entity_type, payload):
                idx.by_key[(rec.entity_type, k)].append(rec)
        return idx

    def lookup(self, entity_type: CanonicalEntityType, key: str | None) -> list[NormalizedRecordResult]:
        if not key or not str(key).strip():
            return []
        return list(self.by_key.get((entity_type, str(key).strip()), []))

    def all_of(self, entity_type: CanonicalEntityType) -> list[NormalizedRecordResult]:
        return list(self.records_by_type.get(entity_type, []))


def _extract_index_keys(etype: CanonicalEntityType, payload: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    if etype == CanonicalEntityType.SUPPLIER:
        for f in ("source_supplier_code", "duns_number", "tax_id"):
            if payload.get(f):
                keys.append(str(payload[f]).strip())
    elif etype == CanonicalEntityType.SUPPLIER_CONTRACT:
        if payload.get("contract_number"):
            keys.append(str(payload["contract_number"]).strip())
    elif etype == CanonicalEntityType.PURCHASE_ORDER:
        if payload.get("po_number"):
            keys.append(str(payload["po_number"]).strip())
    elif etype == CanonicalEntityType.PURCHASE_ORDER_LINE:
        if payload.get("po_number") and payload.get("line_number") is not None:
            keys.append(f"{payload['po_number']}#{payload['line_number']}")
        if payload.get("contract_number"):
            keys.append(f"CTR:{payload['contract_number']}")
    elif etype == CanonicalEntityType.GOODS_RECEIPT:
        if payload.get("grn_number"):
            keys.append(str(payload["grn_number"]).strip())
    elif etype in (CanonicalEntityType.INVOICE, CanonicalEntityType.CREDIT_NOTE, CanonicalEntityType.DEBIT_NOTE):
        if payload.get("invoice_number"):
            keys.append(str(payload["invoice_number"]).strip())
    elif etype == CanonicalEntityType.INVOICE_LINE:
        if payload.get("invoice_number"):
            keys.append(f"INV:{payload['invoice_number']}")
    elif etype == CanonicalEntityType.QUALITY_INSPECTION:
        if payload.get("inspection_number"):
            keys.append(str(payload["inspection_number"]).strip())
    elif etype == CanonicalEntityType.NCR:
        if payload.get("ncr_number"):
            keys.append(str(payload["ncr_number"]).strip())
    elif etype == CanonicalEntityType.CAPA:
        if payload.get("capa_number"):
            keys.append(str(payload["capa_number"]).strip())
    elif etype == CanonicalEntityType.EMAIL_THREAD:
        if payload.get("thread_key"):
            keys.append(str(payload["thread_key"]).strip())
    elif etype == CanonicalEntityType.EMAIL_MESSAGE:
        if payload.get("message_id"):
            keys.append(str(payload["message_id"]).strip())
    elif etype == CanonicalEntityType.SUPPORTING_DOCUMENT:
        if payload.get("sha256_digest"):
            keys.append(f"SHA:{payload['sha256_digest']}")
        if payload.get("file_name"):
            keys.append(f"FILE:{str(payload['file_name']).strip().lower()}")
    return keys
