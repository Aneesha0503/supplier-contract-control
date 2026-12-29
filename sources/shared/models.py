"""Reusable per-source governance tables: incremental sync events, audit logs, and seed runs."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def bind_common_tables(base_cls: type[DeclarativeBase]) -> tuple[type[Any], type[Any], type[Any]]:
    """Create isolated SyncEvent, AccessAuditLog, and SeedRun ORM classes bound to `base_cls`."""

    class SourceSyncEvent(base_cls):  # type: ignore[valid-type, misc]
        __tablename__ = "source_sync_events"

        event_seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        event_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
        tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
        source_system_code: Mapped[str] = mapped_column(String(32), nullable=False)
        entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
        source_record_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
        business_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
        event_type: Mapped[str] = mapped_column(String(64), nullable=False)
        scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
        occurred_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
        payload_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    class SourceAccessAuditLog(base_cls):  # type: ignore[valid-type, misc]
        __tablename__ = "source_access_audit_logs"

        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
        source_system_code: Mapped[str] = mapped_column(String(32), nullable=False)
        method: Mapped[str] = mapped_column(String(12), nullable=False)
        path: Mapped[str] = mapped_column(String(255), nullable=False)
        status_code: Mapped[int] = mapped_column(Integer, nullable=False)
        detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
        accessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    class SourceSeedRun(base_cls):  # type: ignore[valid-type, misc]
        __tablename__ = "source_seed_runs"

        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        dataset_seed: Mapped[int] = mapped_column(Integer, nullable=False)
        tenant_id: Mapped[str] = mapped_column(String(80), nullable=False)
        source_system_code: Mapped[str] = mapped_column(String(32), nullable=False)
        record_counts: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
        seeded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    return SourceSyncEvent, SourceAccessAuditLog, SourceSeedRun
