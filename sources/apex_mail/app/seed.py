"""Idempotent, deterministic database seeder for ApexMail from data/manufacturing_demo/apex_mail."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from sources.apex_mail.app.models import (
    MailAttachment,
    MailBase,
    MailMessage,
    MailSeedRun,
    MailSyncEvent,
    MailThread,
)
from sources.shared.config import SourceSettings
from sources.shared.database import SourceDatabase


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _upsert_event(
    db: Session,
    *,
    event_id: str,
    tenant_id: str,
    entity_type: str,
    source_record_id: str,
    business_key: str,
    event_type: str,
    scenario_id: str,
    occurred_at: str,
    payload_summary: dict[str, Any],
) -> None:
    if db.query(MailSyncEvent).filter(MailSyncEvent.event_id == event_id).first() is None:
        db.add(
            MailSyncEvent(
                event_id=event_id,
                tenant_id=tenant_id,
                source_system_code="APEX_MAIL",
                entity_type=entity_type,
                source_record_id=source_record_id,
                business_key=business_key,
                event_type=event_type,
                scenario_id=scenario_id,
                occurred_at=occurred_at,
                payload_summary=payload_summary,
            )
        )


def seed_apex_mail(db_handle: SourceDatabase, dataset_root: Path) -> dict[str, Any]:
    db_handle.create_tables()
    manifest = _load_json(dataset_root / "scenario_manifest.json")
    rec_dir = dataset_root / "apex_mail" / "records"

    threads = _load_json(rec_dir / "threads.json")
    messages = _load_json(rec_dir / "messages.json")

    with db_handle.session_factory() as db:
        for row in threads:
            if db.get(MailThread, row["source_record_id"]) is None:
                db.add(MailThread(**{k: v for k, v in row.items() if k != "source_system_code"}))

        for row in messages:
            if db.get(MailMessage, row["source_record_id"]) is None:
                data = {
                    k: v
                    for k, v in row.items()
                    if k not in ("source_system_code", "eml_relative_path", "html_relative_path", "attachments")
                }
                data["eml_subpath"] = row["eml_relative_path"].removeprefix("apex_mail/")
                data["html_subpath"] = row["html_relative_path"].removeprefix("apex_mail/")
                db.add(MailMessage(**data))

            _upsert_event(
                db,
                event_id=f"MAIL-EVT-MSG-{row['message_id']}",
                tenant_id=row["tenant_id"],
                entity_type="EMAIL_MESSAGE",
                source_record_id=row["source_record_id"],
                business_key=row["message_id"],
                event_type=f"EMAIL_{row['direction']}",
                scenario_id=row["scenario_id"],
                occurred_at=row["sent_at"],
                payload_summary={
                    "message_id": row["message_id"],
                    "thread_id": row["thread_id"],
                    "direction": row["direction"],
                    "subject": row["subject"],
                    "supplier_code": row["supplier_code"],
                },
            )

            for att in row.get("attachments", []):
                if db.get(MailAttachment, att["attachment_id"]) is None:
                    db.add(
                        MailAttachment(
                            attachment_id=att["attachment_id"],
                            tenant_id=row["tenant_id"],
                            scenario_id=row["scenario_id"],
                            message_id=row["message_id"],
                            thread_id=row["thread_id"],
                            supplier_code=row["supplier_code"],
                            file_name=att["file_name"],
                            relative_subpath=att["relative_path"].removeprefix("apex_mail/"),
                            mime_type=att["mime_type"],
                            size_bytes=att["size_bytes"],
                            sha256=att["sha256"],
                            description=att["description"],
                        )
                    )

        db.flush()
        counts = {
            "threads": db.query(MailThread).count(),
            "messages": db.query(MailMessage).count(),
            "attachments": db.query(MailAttachment).count(),
            "sync_events": db.query(MailSyncEvent).count(),
        }
        if db.query(MailSeedRun).filter(MailSeedRun.dataset_seed == manifest["deterministic_seed"]).first() is None:
            db.add(
                MailSeedRun(
                    dataset_seed=manifest["deterministic_seed"],
                    tenant_id=manifest["tenant_id"],
                    source_system_code="APEX_MAIL",
                    record_counts=counts,
                )
            )
        db.commit()

    return {"source_system_code": "APEX_MAIL", "dataset_seed": manifest["deterministic_seed"], "counts": counts}


if __name__ == "__main__":
    cfg = SourceSettings.from_env(
        source_system_code="APEX_MAIL",
        service_name="ApexMail Source Provider",
        source_subdir="apex_mail",
        env_prefix="APEX_MAIL",
    )
    handle = SourceDatabase(cfg.database_url, MailBase)
    summary = seed_apex_mail(handle, cfg.dataset_root)
    print(json.dumps(summary, indent=2))
