"""Idempotent, deterministic database seeder for ApexQMS from data/manufacturing_demo/apex_qms."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from sources.apex_qms.app.models import (
    QmsBase,
    QmsCapa,
    QmsCertificate,
    QmsDefect,
    QmsDocument,
    QmsInspection,
    QmsNcr,
    QmsSeedRun,
    QmsSyncEvent,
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
    if db.query(QmsSyncEvent).filter(QmsSyncEvent.event_id == event_id).first() is None:
        db.add(
            QmsSyncEvent(
                event_id=event_id,
                tenant_id=tenant_id,
                source_system_code="APEX_QMS",
                entity_type=entity_type,
                source_record_id=source_record_id,
                business_key=business_key,
                event_type=event_type,
                scenario_id=scenario_id,
                occurred_at=occurred_at,
                payload_summary=payload_summary,
            )
        )


def seed_apex_qms(db_handle: SourceDatabase, dataset_root: Path) -> dict[str, Any]:
    db_handle.create_tables()
    manifest = _load_json(dataset_root / "scenario_manifest.json")
    rec_dir = dataset_root / "apex_qms" / "records"

    inspections = _load_json(rec_dir / "inspections.json")
    defects = _load_json(rec_dir / "defects.json")
    ncrs = _load_json(rec_dir / "ncrs.json")
    capas = _load_json(rec_dir / "capas.json")
    certs = _load_json(rec_dir / "quality_certificates.json")
    qms_files = [
        f
        for f in manifest["files"]
        if f["source_system_code"] == "APEX_QMS" and f["relative_path"].startswith("apex_qms/documents/")
    ]

    with db_handle.session_factory() as db:
        for row in inspections:
            if db.get(QmsInspection, row["source_record_id"]) is None:
                db.add(QmsInspection(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"QMS-EVT-INS-{row['inspection_number']}",
                tenant_id=row["tenant_id"],
                entity_type="QUALITY_INSPECTION",
                source_record_id=row["source_record_id"],
                business_key=row["inspection_number"],
                event_type="INSPECTION_RECORDED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"inspection_number": row["inspection_number"], "grn_number": row["grn_number"], "accepted_qty": row["accepted_qty"], "rejected_qty": row["rejected_qty"], "disposition": row["disposition"]},
            )

        for row in defects:
            if db.get(QmsDefect, row["source_record_id"]) is None:
                db.add(QmsDefect(**{k: v for k, v in row.items() if k != "source_system_code"}))

        for row in ncrs:
            if db.get(QmsNcr, row["source_record_id"]) is None:
                db.add(QmsNcr(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"QMS-EVT-NCR-{row['ncr_number']}",
                tenant_id=row["tenant_id"],
                entity_type="NCR",
                source_record_id=row["source_record_id"],
                business_key=row["ncr_number"],
                event_type="NCR_OPENED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"ncr_number": row["ncr_number"], "severity": row["severity"], "rejected_qty": row["rejected_qty"], "po_number": row["po_number"]},
            )

        for row in capas:
            if db.get(QmsCapa, row["source_record_id"]) is None:
                db.add(QmsCapa(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"QMS-EVT-CAPA-{row['capa_number']}",
                tenant_id=row["tenant_id"],
                entity_type="CAPA",
                source_record_id=row["source_record_id"],
                business_key=row["capa_number"],
                event_type="CAPA_CREATED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"capa_number": row["capa_number"], "ncr_number": row["ncr_number"], "status": row["status"]},
            )

        for row in certs:
            if db.get(QmsCertificate, row["source_record_id"]) is None:
                db.add(QmsCertificate(**{k: v for k, v in row.items() if k != "source_system_code"}))

        for f in qms_files:
            rel_sub = f["relative_path"].removeprefix("apex_qms/")
            refs = f.get("related_refs") or {}
            if db.get(QmsDocument, f["file_id"]) is None:
                db.add(
                    QmsDocument(
                        file_id=f["file_id"],
                        tenant_id=f["tenant_id"],
                        scenario_id=f["scenario_id"],
                        file_name=f["file_name"],
                        relative_subpath=rel_sub,
                        file_format=f["file_format"],
                        mime_type=f["mime_type"],
                        size_bytes=f["size_bytes"],
                        sha256=f["sha256"],
                        supplier_code=refs.get("supplier_code"),
                        po_number=refs.get("po_number"),
                        record_version=f["record_version"],
                        created_at=f["created_at"],
                        related_refs=refs,
                    )
                )

        db.flush()
        counts = {
            "inspections": db.query(QmsInspection).count(),
            "defects": db.query(QmsDefect).count(),
            "ncrs": db.query(QmsNcr).count(),
            "capas": db.query(QmsCapa).count(),
            "certificates": db.query(QmsCertificate).count(),
            "documents": db.query(QmsDocument).count(),
            "sync_events": db.query(QmsSyncEvent).count(),
        }
        if db.query(QmsSeedRun).filter(QmsSeedRun.dataset_seed == manifest["deterministic_seed"]).first() is None:
            db.add(
                QmsSeedRun(
                    dataset_seed=manifest["deterministic_seed"],
                    tenant_id=manifest["tenant_id"],
                    source_system_code="APEX_QMS",
                    record_counts=counts,
                )
            )
        db.commit()

    return {"source_system_code": "APEX_QMS", "dataset_seed": manifest["deterministic_seed"], "counts": counts}


if __name__ == "__main__":
    cfg = SourceSettings.from_env(
        source_system_code="APEX_QMS",
        service_name="ApexQMS Source Provider",
        source_subdir="apex_qms",
        env_prefix="APEX_QMS",
    )
    handle = SourceDatabase(cfg.database_url, QmsBase)
    summary = seed_apex_qms(handle, cfg.dataset_root)
    print(json.dumps(summary, indent=2))
