"""Standardized pagination envelope and incremental sync feed query helpers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session


def paginated_response(
    *,
    items: list[dict[str, Any]],
    total: int,
    limit: int,
    offset: int,
    source_system_code: str,
    tenant_id: str,
) -> dict[str, Any]:
    return {
        "data": items,
        "pagination": {
            "total": total,
            "limit": limit,
            "offset": offset,
            "hasMore": (offset + len(items)) < total,
        },
        "meta": {
            "sourceSystem": source_system_code,
            "tenantId": tenant_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    }


def single_response(
    *,
    item: dict[str, Any],
    source_system_code: str,
    tenant_id: str,
) -> dict[str, Any]:
    return {
        "data": item,
        "meta": {
            "sourceSystem": source_system_code,
            "tenantId": tenant_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    }


def query_incremental_events(
    db: Session,
    event_model: type[Any],
    *,
    tenant_id: str,
    source_system_code: str,
    since: Optional[str] = None,
    cursor: Optional[int] = None,
    entity_type: Optional[str] = None,
    limit: int = 50,
) -> dict[str, Any]:
    stmt = select(event_model).where(event_model.tenant_id == tenant_id)
    if since:
        stmt = stmt.where(event_model.occurred_at >= since)
    if cursor is not None:
        stmt = stmt.where(event_model.event_seq > cursor)
    if entity_type:
        stmt = stmt.where(event_model.entity_type == entity_type.upper())

    all_matching = db.execute(stmt.order_by(event_model.event_seq.asc())).scalars().all()
    page = all_matching[:limit]
    has_more = len(all_matching) > limit
    next_cursor = page[-1].event_seq if page else cursor

    return {
        "data": [
            {
                "eventSeq": ev.event_seq,
                "eventId": ev.event_id,
                "tenantId": ev.tenant_id,
                "sourceSystemCode": ev.source_system_code,
                "entityType": ev.entity_type,
                "sourceRecordId": ev.source_record_id,
                "businessKey": ev.business_key,
                "eventType": ev.event_type,
                "scenarioId": ev.scenario_id,
                "occurredAt": ev.occurred_at,
                "payloadSummary": ev.payload_summary,
            }
            for ev in page
        ],
        "sync": {
            "cursor": cursor,
            "nextCursor": next_cursor,
            "hasMore": has_more,
            "totalRemaining": len(all_matching),
            "mode": "READ_ONLY_INCREMENTAL_FEED",
        },
        "meta": {
            "sourceSystem": source_system_code,
            "tenantId": tenant_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    }
