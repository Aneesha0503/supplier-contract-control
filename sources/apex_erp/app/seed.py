"""Idempotent, deterministic database seeder for ApexERP from data/manufacturing_demo/apex_erp."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from sources.apex_erp.app.models import (
    ErpBase,
    ErpDocument,
    ErpGoodsReceipt,
    ErpInvoice,
    ErpPayment,
    ErpPurchaseOrder,
    ErpSeedRun,
    ErpSupplier,
    ErpSyncEvent,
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
    if db.query(ErpSyncEvent).filter(ErpSyncEvent.event_id == event_id).first() is None:
        db.add(
            ErpSyncEvent(
                event_id=event_id,
                tenant_id=tenant_id,
                source_system_code="APEX_ERP",
                entity_type=entity_type,
                source_record_id=source_record_id,
                business_key=business_key,
                event_type=event_type,
                scenario_id=scenario_id,
                occurred_at=occurred_at,
                payload_summary=payload_summary,
            )
        )


def seed_apex_erp(db_handle: SourceDatabase, dataset_root: Path) -> dict[str, Any]:
    db_handle.create_tables()
    manifest = _load_json(dataset_root / "scenario_manifest.json")
    rec_dir = dataset_root / "apex_erp" / "records"

    suppliers = _load_json(rec_dir / "suppliers.json")
    pos = _load_json(rec_dir / "purchase_orders.json")
    grns = _load_json(rec_dir / "goods_receipts.json")
    invoices = _load_json(rec_dir / "invoices.json")
    notes = _load_json(rec_dir / "credit_debit_notes.json")
    payments = _load_json(rec_dir / "payments.json")
    erp_files = [
        f
        for f in manifest["files"]
        if f["source_system_code"] == "APEX_ERP" and f["relative_path"].startswith("apex_erp/documents/")
    ]

    with db_handle.session_factory() as db:
        for row in suppliers:
            if db.get(ErpSupplier, row["source_record_id"]) is None:
                db.add(ErpSupplier(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"ERP-EVT-SUP-{row['supplier_code']}",
                tenant_id=row["tenant_id"],
                entity_type="SUPPLIER",
                source_record_id=row["source_record_id"],
                business_key=row["supplier_code"],
                event_type="SUPPLIER_SYNCED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"supplier_code": row["supplier_code"], "legal_name": row["legal_name"]},
            )

        for row in pos:
            if db.get(ErpPurchaseOrder, row["source_record_id"]) is None:
                db.add(ErpPurchaseOrder(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"ERP-EVT-PO-{row['po_number']}",
                tenant_id=row["tenant_id"],
                entity_type="PURCHASE_ORDER",
                source_record_id=row["source_record_id"],
                business_key=row["po_number"],
                event_type="PURCHASE_ORDER_RELEASED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"po_number": row["po_number"], "supplier_code": row["supplier_code"], "total_amount": row["total_amount"], "currency": row["currency"]},
            )

        for row in grns:
            if db.get(ErpGoodsReceipt, row["source_record_id"]) is None:
                db.add(ErpGoodsReceipt(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"ERP-EVT-GRN-{row['grn_number']}",
                tenant_id=row["tenant_id"],
                entity_type="GOODS_RECEIPT",
                source_record_id=row["source_record_id"],
                business_key=row["grn_number"],
                event_type="GOODS_RECEIPT_POSTED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"grn_number": row["grn_number"], "po_number": row["po_number"], "supplier_code": row["supplier_code"]},
            )

        for row in invoices + notes:
            if db.get(ErpInvoice, row["source_record_id"]) is None:
                db.add(ErpInvoice(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"ERP-EVT-INV-{row['invoice_number']}",
                tenant_id=row["tenant_id"],
                entity_type="SUPPLIER_INVOICE",
                source_record_id=row["source_record_id"],
                business_key=row["invoice_number"],
                event_type=f"{row['document_type']}_POSTED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"invoice_number": row["invoice_number"], "document_type": row["document_type"], "po_number": row["po_number"], "total_amount": row["total_amount"], "currency": row["currency"]},
            )

        for row in payments:
            if db.get(ErpPayment, row["source_record_id"]) is None:
                db.add(ErpPayment(**{k: v for k, v in row.items() if k != "source_system_code"}))
            _upsert_event(
                db,
                event_id=f"ERP-EVT-PAY-{row['payment_reference']}",
                tenant_id=row["tenant_id"],
                entity_type="PAYMENT_REFERENCE",
                source_record_id=row["source_record_id"],
                business_key=row["payment_reference"],
                event_type="PAYMENT_SETTLED",
                scenario_id=row["scenario_id"],
                occurred_at=row["created_at"],
                payload_summary={"payment_reference": row["payment_reference"], "invoice_number": row["invoice_number"], "paid_amount": row["paid_amount"], "currency": row["currency"]},
            )

        for f in erp_files:
            rel_sub = f["relative_path"].removeprefix("apex_erp/")
            refs = f.get("related_refs") or {}
            if db.get(ErpDocument, f["file_id"]) is None:
                db.add(
                    ErpDocument(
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
                        invoice_number=refs.get("invoice_number"),
                        record_version=f["record_version"],
                        created_at=f["created_at"],
                        related_refs=refs,
                    )
                )

        db.flush()
        counts = {
            "suppliers": db.query(ErpSupplier).count(),
            "purchase_orders": db.query(ErpPurchaseOrder).count(),
            "goods_receipts": db.query(ErpGoodsReceipt).count(),
            "invoices_and_notes": db.query(ErpInvoice).count(),
            "payments": db.query(ErpPayment).count(),
            "documents": db.query(ErpDocument).count(),
            "sync_events": db.query(ErpSyncEvent).count(),
        }
        if db.query(ErpSeedRun).filter(ErpSeedRun.dataset_seed == manifest["deterministic_seed"]).first() is None:
            db.add(
                ErpSeedRun(
                    dataset_seed=manifest["deterministic_seed"],
                    tenant_id=manifest["tenant_id"],
                    source_system_code="APEX_ERP",
                    record_counts=counts,
                )
            )
        db.commit()

    return {"source_system_code": "APEX_ERP", "dataset_seed": manifest["deterministic_seed"], "counts": counts}


if __name__ == "__main__":
    cfg = SourceSettings.from_env(
        source_system_code="APEX_ERP",
        service_name="ApexERP Source Provider",
        source_subdir="apex_erp",
        env_prefix="APEX_ERP",
    )
    handle = SourceDatabase(cfg.database_url, ErpBase)
    summary = seed_apex_erp(handle, cfg.dataset_root)
    print(json.dumps(summary, indent=2))
