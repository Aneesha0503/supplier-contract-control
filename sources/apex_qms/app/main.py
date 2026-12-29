"""ApexQMS Independent Read-Only FastAPI Application (Port 8103, Database: apex_qms)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from sources.apex_qms.app.models import (
    QmsAccessAuditLog,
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
from sources.shared.auth import RequestAuthContext, build_auth_dependency
from sources.shared.config import SourceSettings
from sources.shared.database import SourceDatabase
from sources.shared.pagination import paginated_response, query_incremental_events, single_response
from sources.shared.storage import build_file_download_response


def _ser_inspection(i: QmsInspection) -> dict[str, Any]:
    return {
        "sourceRecordId": i.source_record_id,
        "sourceSystemCode": "APEX_QMS",
        "tenantId": i.tenant_id,
        "scenarioId": i.scenario_id,
        "inspectionNumber": i.inspection_number,
        "lotNumber": i.lot_number,
        "supplierCode": i.supplier_code,
        "contractNumber": i.contract_number,
        "poNumber": i.po_number,
        "grnNumber": i.grn_number,
        "plantCode": i.plant_code,
        "skuCode": i.sku_code,
        "uom": i.uom,
        "inspectedQty": i.inspected_qty,
        "acceptedQty": i.accepted_qty,
        "rejectedQty": i.rejected_qty,
        "disposition": i.disposition,
        "measuredSpec": i.measured_spec,
        "requiredSpec": i.required_spec,
        "inspectorName": i.inspector_name,
        "inspectionDate": i.inspection_date,
        "certificateNumber": i.certificate_number,
        "notes": i.notes,
        "recordVersion": i.record_version,
        "createdAt": i.created_at,
        "updatedAt": i.updated_at,
        "relatedRefs": i.related_refs,
    }


def _ser_defect(d: QmsDefect) -> dict[str, Any]:
    return {
        "sourceRecordId": d.source_record_id,
        "sourceSystemCode": "APEX_QMS",
        "tenantId": d.tenant_id,
        "scenarioId": d.scenario_id,
        "defectId": d.defect_id,
        "inspectionNumber": d.inspection_number,
        "ncrNumber": d.ncr_number,
        "supplierCode": d.supplier_code,
        "poNumber": d.po_number,
        "grnNumber": d.grn_number,
        "skuCode": d.sku_code,
        "defectCategory": d.defect_category,
        "severity": d.severity,
        "defectiveQty": d.defective_qty,
        "measurementDetail": d.measurement_detail,
        "recordVersion": d.record_version,
        "createdAt": d.created_at,
        "updatedAt": d.updated_at,
        "relatedRefs": d.related_refs,
    }


def _ser_ncr(n: QmsNcr) -> dict[str, Any]:
    return {
        "sourceRecordId": n.source_record_id,
        "sourceSystemCode": "APEX_QMS",
        "tenantId": n.tenant_id,
        "scenarioId": n.scenario_id,
        "ncrNumber": n.ncr_number,
        "inspectionNumber": n.inspection_number,
        "supplierCode": n.supplier_code,
        "contractNumber": n.contract_number,
        "poNumber": n.po_number,
        "grnNumber": n.grn_number,
        "plantCode": n.plant_code,
        "skuCode": n.sku_code,
        "severity": n.severity,
        "rejectedQty": n.rejected_qty,
        "estimatedScrapAmount": n.estimated_scrap_amount,
        "currency": n.currency,
        "defectSummary": n.defect_summary,
        "status": n.status,
        "openedDate": n.opened_date,
        "capaNumber": n.capa_number,
        "recordVersion": n.record_version,
        "createdAt": n.created_at,
        "updatedAt": n.updated_at,
        "relatedRefs": n.related_refs,
    }


def _ser_capa(c: QmsCapa) -> dict[str, Any]:
    return {
        "sourceRecordId": c.source_record_id,
        "sourceSystemCode": "APEX_QMS",
        "tenantId": c.tenant_id,
        "scenarioId": c.scenario_id,
        "capaNumber": c.capa_number,
        "ncrNumber": c.ncr_number,
        "supplierCode": c.supplier_code,
        "poNumber": c.po_number,
        "rootCauseSummary": c.root_cause_summary,
        "correctiveActionPlan": c.corrective_action_plan,
        "ownerName": c.owner_name,
        "dueDate": c.due_date,
        "status": c.status,
        "recordVersion": c.record_version,
        "createdAt": c.created_at,
        "updatedAt": c.updated_at,
        "relatedRefs": c.related_refs,
    }


def _ser_cert(c: QmsCertificate) -> dict[str, Any]:
    return {
        "sourceRecordId": c.source_record_id,
        "sourceSystemCode": "APEX_QMS",
        "tenantId": c.tenant_id,
        "scenarioId": c.scenario_id,
        "certificateNumber": c.certificate_number,
        "certificateType": c.certificate_type,
        "inspectionNumber": c.inspection_number,
        "supplierCode": c.supplier_code,
        "poNumber": c.po_number,
        "grnNumber": c.grn_number,
        "skuCode": c.sku_code,
        "labFacility": c.lab_facility,
        "issuedDate": c.issued_date,
        "verificationStatus": c.verification_status,
        "recordVersion": c.record_version,
        "createdAt": c.created_at,
        "updatedAt": c.updated_at,
        "relatedRefs": c.related_refs,
    }


def _ser_doc(d: QmsDocument) -> dict[str, Any]:
    return {
        "fileId": d.file_id,
        "sourceSystemCode": "APEX_QMS",
        "tenantId": d.tenant_id,
        "scenarioId": d.scenario_id,
        "fileName": d.file_name,
        "fileFormat": d.file_format,
        "mimeType": d.mime_type,
        "sizeBytes": d.size_bytes,
        "sha256": d.sha256,
        "supplierCode": d.supplier_code,
        "poNumber": d.po_number,
        "recordVersion": d.record_version,
        "createdAt": d.created_at,
        "relatedRefs": d.related_refs,
        "downloadPath": f"/api/v1/documents/{d.file_id}/download",
    }


def create_app(settings: Optional[SourceSettings] = None) -> FastAPI:
    cfg = settings or SourceSettings.from_env(
        source_system_code="APEX_QMS",
        service_name="ApexQMS — Synthetic Quality Management Provider",
        source_subdir="apex_qms",
        env_prefix="APEX_QMS",
    )
    db_handle = SourceDatabase(cfg.database_url, QmsBase)
    db_handle.create_tables()
    auth_dep = build_auth_dependency(cfg, db_handle.get_session, QmsAccessAuditLog)

    app = FastAPI(
        title=cfg.service_name,
        version="1.0.0",
        description="Independent synthetic Quality Management System (ApexQMS) read-only source provider.",
    )
    app.state.settings = cfg
    app.state.db_handle = db_handle
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["Health"])
    def health():
        ok, dialect = db_handle.check_health()
        return {
            "status": "ok" if ok else "degraded",
            "sourceSystemCode": cfg.source_system_code,
            "databaseConnected": ok,
            "databaseDialect": dialect,
        }

    @app.get("/api/v1/metadata", tags=["Metadata"])
    def metadata(
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        seed_run = db.execute(select(QmsSeedRun).order_by(QmsSeedRun.id.desc())).scalars().first()
        return single_response(
            item={
                "sourceSystemCode": cfg.source_system_code,
                "serviceName": cfg.service_name,
                "seeded": seed_run is not None,
                "datasetSeed": seed_run.dataset_seed if seed_run else None,
                "recordCounts": {
                    "inspections": db.query(QmsInspection).filter(QmsInspection.tenant_id == ctx.tenant_id).count(),
                    "defects": db.query(QmsDefect).filter(QmsDefect.tenant_id == ctx.tenant_id).count(),
                    "ncrs": db.query(QmsNcr).filter(QmsNcr.tenant_id == ctx.tenant_id).count(),
                    "capas": db.query(QmsCapa).filter(QmsCapa.tenant_id == ctx.tenant_id).count(),
                    "certificates": db.query(QmsCertificate).filter(QmsCertificate.tenant_id == ctx.tenant_id).count(),
                    "documents": db.query(QmsDocument).filter(QmsDocument.tenant_id == ctx.tenant_id).count(),
                    "syncEvents": db.query(QmsSyncEvent).filter(QmsSyncEvent.tenant_id == ctx.tenant_id).count(),
                },
            },
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/inspections", tags=["Inspections"])
    def list_inspections(
        supplier_code: Optional[str] = Query(default=None),
        po_number: Optional[str] = Query(default=None),
        grn_number: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(QmsInspection).where(QmsInspection.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(QmsInspection.supplier_code == supplier_code)
        if po_number:
            q = q.where(QmsInspection.po_number == po_number)
        if grn_number:
            q = q.where(QmsInspection.grn_number == grn_number)
        if date_from:
            q = q.where(QmsInspection.inspection_date >= date_from)
        if date_to:
            q = q.where(QmsInspection.inspection_date <= date_to)
        rows = db.execute(q.order_by(QmsInspection.inspection_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_inspection(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/inspections/{inspection_id}", tags=["Inspections"])
    def get_inspection(
        inspection_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(QmsInspection).where(
                QmsInspection.tenant_id == ctx.tenant_id,
                or_(QmsInspection.source_record_id == inspection_id, QmsInspection.inspection_number == inspection_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "INSPECTION_NOT_FOUND", "message": "Inspection not found."})
        return single_response(item=_ser_inspection(row), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/defects", tags=["Defects"])
    def list_defects(
        supplier_code: Optional[str] = Query(default=None),
        ncr_number: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(QmsDefect).where(QmsDefect.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(QmsDefect.supplier_code == supplier_code)
        if ncr_number:
            q = q.where(QmsDefect.ncr_number == ncr_number)
        rows = db.execute(q.order_by(QmsDefect.defect_id.asc())).scalars().all()
        return paginated_response(
            items=[_ser_defect(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/ncrs", tags=["NCRs"])
    def list_ncrs(
        supplier_code: Optional[str] = Query(default=None),
        po_number: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(QmsNcr).where(QmsNcr.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(QmsNcr.supplier_code == supplier_code)
        if po_number:
            q = q.where(QmsNcr.po_number == po_number)
        rows = db.execute(q.order_by(QmsNcr.ncr_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_ncr(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/capa", tags=["CAPA"])
    def list_capas(
        supplier_code: Optional[str] = Query(default=None),
        ncr_number: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(QmsCapa).where(QmsCapa.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(QmsCapa.supplier_code == supplier_code)
        if ncr_number:
            q = q.where(QmsCapa.ncr_number == ncr_number)
        rows = db.execute(q.order_by(QmsCapa.capa_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_capa(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/certificates", tags=["Certificates"])
    def list_certificates(
        supplier_code: Optional[str] = Query(default=None),
        po_number: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(QmsCertificate).where(QmsCertificate.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(QmsCertificate.supplier_code == supplier_code)
        if po_number:
            q = q.where(QmsCertificate.po_number == po_number)
        rows = db.execute(q.order_by(QmsCertificate.certificate_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_cert(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/documents", tags=["Documents"])
    def list_documents(
        supplier_code: Optional[str] = Query(default=None),
        file_format: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(QmsDocument).where(QmsDocument.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(QmsDocument.supplier_code == supplier_code)
        if file_format:
            q = q.where(QmsDocument.file_format == file_format.upper())
        rows = db.execute(q.order_by(QmsDocument.file_name.asc())).scalars().all()
        return paginated_response(
            items=[_ser_doc(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/documents/{document_id}/download", tags=["Documents"])
    def download_document(
        document_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(QmsDocument).where(
                QmsDocument.tenant_id == ctx.tenant_id,
                or_(QmsDocument.file_id == document_id, QmsDocument.file_name == document_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "DOCUMENT_NOT_FOUND", "message": "Document not found."})
        return build_file_download_response(
            files_root=cfg.files_root,
            relative_subpath=row.relative_subpath,
            file_name=row.file_name,
            mime_type=row.mime_type,
            expected_sha256=row.sha256,
        )

    @app.get("/api/v1/sync/events", tags=["Incremental Feed"])
    def list_sync_events(
        since: Optional[str] = Query(default=None),
        cursor: Optional[int] = Query(default=None, ge=0),
        entity_type: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        return query_incremental_events(
            db,
            QmsSyncEvent,
            tenant_id=ctx.tenant_id,
            source_system_code=cfg.source_system_code,
            since=since,
            cursor=cursor,
            entity_type=entity_type,
            limit=limit,
        )

    return app


def get_app() -> FastAPI:
    return create_app()
