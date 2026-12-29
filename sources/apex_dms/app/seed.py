"""Idempotent, deterministic database seeder for ApexDMS from data/manufacturing_demo/apex_dms."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from sources.apex_dms.app.models import (
    DmsAmendment,
    DmsBase,
    DmsContract,
    DmsContractVersion,
    DmsDocument,
    DmsSeedRun,
    DmsSyncEvent,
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
    if db.query(DmsSyncEvent).filter(DmsSyncEvent.event_id == event_id).first() is None:
        db.add(
            DmsSyncEvent(
                event_id=event_id,
                tenant_id=tenant_id,
                source_system_code="APEX_DMS",
                entity_type=entity_type,
                source_record_id=source_record_id,
                business_key=business_key,
                event_type=event_type,
                scenario_id=scenario_id,
                occurred_at=occurred_at,
                payload_summary=payload_summary,
            )
        )


def seed_apex_dms(db_handle: SourceDatabase, dataset_root: Path) -> dict[str, Any]:
    db_handle.create_tables()
    manifest = _load_json(dataset_root / "scenario_manifest.json")
    rec_dir = dataset_root / "apex_dms" / "records"

    contracts = _load_json(rec_dir / "contracts.json")
    amendments = _load_json(rec_dir / "amendments.json")
    versions = _load_json(rec_dir / "contract_versions.json")
    documents = _load_json(rec_dir / "documents.json")

    with db_handle.session_factory() as db:
        for row in contracts:
            if db.get(DmsContract, row["source_record_id"]) is None:
                db.add(DmsContract(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"DMS-EVT-CTR-{row['contract_number']}",
                tenant_id=row["tenant_id"],
                entity_type="CONTRACT",
                source_record_id=row["source_record_id"],
                business_key=row["contract_number"],
                event_type="CONTRACT_PUBLISHED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"contract_number": row["contract_number"], "supplier_code": row["supplier_code"], "status": row["status"], "current_version": row["current_version"]},
            )

        for row in amendments:
            if db.get(DmsAmendment, row["source_record_id"]) is None:
                db.add(DmsAmendment(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"DMS-EVT-AMD-{row['amendment_number']}",
                tenant_id=row["tenant_id"],
                entity_type="CONTRACT_AMENDMENT",
                source_record_id=row["source_record_id"],
                business_key=row["amendment_number"],
                event_type=f"AMENDMENT_{row['status']}",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"amendment_number": row["amendment_number"], "contract_number": row["contract_number"], "status": row["status"]},
            )

        for row in versions:
            if db.get(DmsContractVersion, row["source_record_id"]) is None:
                db.add(DmsContractVersion(**{k: v for k, v in row.items() if k != "source_system_code"}))

        for row in documents:
            if db.get(DmsDocument, row["source_record_id"]) is None:
                data = {k: v for k, v in row.items() if k not in ("source_system_code", "relative_path")}
                data["relative_subpath"] = row["relative_path"].removeprefix("apex_dms/")
                db.add(DmsDocument(**data))
            _upsert_event(
                db,
                event_id=f"DMS-EVT-DOC-{row['document_id']}",
                tenant_id=row["tenant_id"],
                entity_type="DOCUMENT",
                source_record_id=row["source_record_id"],
                business_key=row["document_id"],
                event_type="DOCUMENT_PUBLISHED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"document_id": row["document_id"], "category": row["document_category"], "file_name": row["file_name"], "sha256": row["sha256"]},
            )

        db.flush()
        counts = {
            "contracts": db.query(DmsContract).count(),
            "amendments": db.query(DmsAmendment).count(),
            "contract_versions": db.query(DmsContractVersion).count(),
            "documents": db.query(DmsDocument).count(),
            "sync_events": db.query(DmsSyncEvent).count(),
        }
        if db.query(DmsSeedRun).filter(DmsSeedRun.dataset_seed == manifest["deterministic_seed"]).first() is None:
            db.add(
                DmsSeedRun(
                    dataset_seed=manifest["deterministic_seed"],
                    tenant_id=manifest["tenant_id"],
                    source_system_code="APEX_DMS",
                    record_counts=counts,
                )
            )
        db.commit()

    return {"source_system_code": "APEX_DMS", "dataset_seed": manifest["deterministic_seed"], "counts": counts}


if __name__ == "__main__":
    cfg = SourceSettings.from_env(
        source_system_code="APEX_DMS",
        service_name="ApexDMS Source Provider",
        source_subdir="apex_dms",
        env_prefix="APEX_DMS",
    )
    handle = SourceDatabase(cfg.database_url, DmsBase)
    summary = seed_apex_dms(handle, cfg.dataset_root)
    print(json.dumps(summary, indent=2))
