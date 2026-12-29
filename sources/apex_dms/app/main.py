"""ApexDMS Independent Read-Only FastAPI Application (Port 8102, Database: apex_dms)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from sources.apex_dms.app.models import (
    DmsAccessAuditLog,
    DmsAmendment,
    DmsBase,
    DmsContract,
    DmsContractVersion,
    DmsDocument,
    DmsSeedRun,
    DmsSyncEvent,
)
from sources.shared.auth import RequestAuthContext, build_auth_dependency
from sources.shared.config import SourceSettings
from sources.shared.database import SourceDatabase
from sources.shared.pagination import paginated_response, query_incremental_events, single_response
from sources.shared.storage import build_file_download_response


def _ser_contract(c: DmsContract) -> dict[str, Any]:
    return {
        "sourceRecordId": c.source_record_id,
        "sourceSystemCode": "APEX_DMS",
        "tenantId": c.tenant_id,
        "scenarioId": c.scenario_id,
        "contractNumber": c.contract_number,
        "title": c.title,
        "supplierCode": c.supplier_code,
        "supplierName": c.supplier_name,
        "plantCode": c.plant_code,
        "contractType": c.contract_type,
        "currency": c.currency,
        "annualCeilingAmount": c.annual_ceiling_amount,
        "priceTolerancePct": c.price_tolerance_pct,
        "slaDeliveryGraceDays": c.sla_delivery_grace_days,
        "slaLdRatePctPerWeek": c.sla_ld_rate_pct_per_week,
        "effectiveFrom": c.effective_from,
        "effectiveTo": c.effective_to,
        "status": c.status,
        "currentVersion": c.current_version,
        "commercialSchedule": c.commercial_schedule,
        "ownerName": c.owner_name,
        "recordVersion": c.record_version,
        "createdAt": c.created_at,
        "updatedAt": c.updated_at,
        "relatedRefs": c.related_refs,
    }


def _ser_version(v: DmsContractVersion) -> dict[str, Any]:
    return {
        "sourceRecordId": v.source_record_id,
        "sourceSystemCode": "APEX_DMS",
        "tenantId": v.tenant_id,
        "scenarioId": v.scenario_id,
        "versionId": v.version_id,
        "contractNumber": v.contract_number,
        "supplierCode": v.supplier_code,
        "sequenceNumber": v.sequence_number,
        "versionLabel": v.version_label,
        "versionStatus": v.version_status,
        "effectiveFrom": v.effective_from,
        "effectiveTo": v.effective_to,
        "executedDocumentId": v.executed_document_id,
        "commercialSchedule": v.commercial_schedule,
        "recordVersion": v.record_version,
        "createdAt": v.created_at,
        "updatedAt": v.updated_at,
        "relatedRefs": v.related_refs,
    }


def _ser_amendment(a: DmsAmendment) -> dict[str, Any]:
    return {
        "sourceRecordId": a.source_record_id,
        "sourceSystemCode": "APEX_DMS",
        "tenantId": a.tenant_id,
        "scenarioId": a.scenario_id,
        "amendmentNumber": a.amendment_number,
        "contractNumber": a.contract_number,
        "supplierCode": a.supplier_code,
        "title": a.title,
        "amendmentType": a.amendment_type,
        "status": a.status,
        "effectiveFrom": a.effective_from,
        "priorVersion": a.prior_version,
        "resultingVersion": a.resulting_version,
        "skuCode": a.sku_code,
        "priorUnitPrice": a.prior_unit_price,
        "newUnitPrice": a.new_unit_price,
        "currency": a.currency,
        "summary": a.summary,
        "signedByBuyer": a.signed_by_buyer,
        "signedBySupplier": a.signed_by_supplier,
        "recordVersion": a.record_version,
        "createdAt": a.created_at,
        "updatedAt": a.updated_at,
        "relatedRefs": a.related_refs,
    }


def _ser_doc(d: DmsDocument) -> dict[str, Any]:
    return {
        "sourceRecordId": d.source_record_id,
        "sourceSystemCode": "APEX_DMS",
        "tenantId": d.tenant_id,
        "scenarioId": d.scenario_id,
        "documentId": d.document_id,
        "documentCategory": d.document_category,
        "title": d.title,
        "fileName": d.file_name,
        "fileFormat": d.file_format,
        "mimeType": d.mime_type,
        "sizeBytes": d.size_bytes,
        "sha256": d.sha256,
        "supplierCode": d.supplier_code,
        "contractNumber": d.contract_number,
        "poNumber": d.po_number,
        "grnNumber": d.grn_number,
        "effectiveDate": d.effective_date,
        "status": d.status,
        "ownerName": d.owner_name,
        "recordVersion": d.record_version,
        "createdAt": d.created_at,
        "updatedAt": d.updated_at,
        "relatedRefs": d.related_refs,
        "downloadPath": f"/api/v1/documents/{d.document_id}/download",
    }


def create_app(settings: Optional[SourceSettings] = None) -> FastAPI:
    cfg = settings or SourceSettings.from_env(
        source_system_code="APEX_DMS",
        service_name="ApexDMS — Synthetic Document Management Provider",
        source_subdir="apex_dms",
        env_prefix="APEX_DMS",
    )
    db_handle = SourceDatabase(cfg.database_url, DmsBase)
    db_handle.create_tables()
    auth_dep = build_auth_dependency(cfg, db_handle.get_session, DmsAccessAuditLog)

    app = FastAPI(
        title=cfg.service_name,
        version="1.0.0",
        description="Independent synthetic Document Management System (ApexDMS) read-only source provider.",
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
        seed_run = db.execute(select(DmsSeedRun).order_by(DmsSeedRun.id.desc())).scalars().first()
        return single_response(
            item={
                "sourceSystemCode": cfg.source_system_code,
                "serviceName": cfg.service_name,
                "seeded": seed_run is not None,
                "datasetSeed": seed_run.dataset_seed if seed_run else None,
                "recordCounts": {
                    "contracts": db.query(DmsContract).filter(DmsContract.tenant_id == ctx.tenant_id).count(),
                    "amendments": db.query(DmsAmendment).filter(DmsAmendment.tenant_id == ctx.tenant_id).count(),
                    "contractVersions": db.query(DmsContractVersion).filter(DmsContractVersion.tenant_id == ctx.tenant_id).count(),
                    "documents": db.query(DmsDocument).filter(DmsDocument.tenant_id == ctx.tenant_id).count(),
                    "syncEvents": db.query(DmsSyncEvent).filter(DmsSyncEvent.tenant_id == ctx.tenant_id).count(),
                },
            },
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/contracts", tags=["Contracts"])
    def list_contracts(
        supplier_code: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(DmsContract).where(DmsContract.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(DmsContract.supplier_code == supplier_code)
        if status:
            q = q.where(DmsContract.status == status.upper())
        if date_from:
            q = q.where(DmsContract.effective_from >= date_from)
        if date_to:
            q = q.where(DmsContract.effective_from <= date_to)
        rows = db.execute(q.order_by(DmsContract.contract_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_contract(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/contracts/{contract_id}", tags=["Contracts"])
    def get_contract(
        contract_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(DmsContract).where(
                DmsContract.tenant_id == ctx.tenant_id,
                or_(DmsContract.source_record_id == contract_id, DmsContract.contract_number == contract_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "CONTRACT_NOT_FOUND", "message": "Contract not found."})
        return single_response(item=_ser_contract(row), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/contracts/{contract_id}/versions", tags=["Contracts"])
    def list_contract_versions(
        contract_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        contract = db.execute(
            select(DmsContract).where(
                DmsContract.tenant_id == ctx.tenant_id,
                or_(DmsContract.source_record_id == contract_id, DmsContract.contract_number == contract_id),
            )
        ).scalar_one_or_none()
        if contract is None:
            raise HTTPException(status_code=404, detail={"code": "CONTRACT_NOT_FOUND", "message": "Contract not found."})
        rows = db.execute(
            select(DmsContractVersion)
            .where(
                DmsContractVersion.tenant_id == ctx.tenant_id,
                DmsContractVersion.contract_number == contract.contract_number,
            )
            .order_by(DmsContractVersion.sequence_number.asc())
        ).scalars().all()
        return paginated_response(
            items=[_ser_version(r) for r in rows],
            total=len(rows),
            limit=len(rows) or 1,
            offset=0,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/amendments", tags=["Amendments"])
    def list_amendments(
        supplier_code: Optional[str] = Query(default=None),
        contract_number: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(DmsAmendment).where(DmsAmendment.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(DmsAmendment.supplier_code == supplier_code)
        if contract_number:
            q = q.where(DmsAmendment.contract_number == contract_number)
        rows = db.execute(q.order_by(DmsAmendment.amendment_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_amendment(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/documents", tags=["Documents"])
    def list_documents(
        supplier_code: Optional[str] = Query(default=None),
        contract_number: Optional[str] = Query(default=None),
        category: Optional[str] = Query(default=None),
        file_format: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(DmsDocument).where(DmsDocument.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(DmsDocument.supplier_code == supplier_code)
        if contract_number:
            q = q.where(DmsDocument.contract_number == contract_number)
        if category:
            q = q.where(DmsDocument.document_category == category.upper())
        if file_format:
            q = q.where(DmsDocument.file_format == file_format.upper())
        if date_from:
            q = q.where(DmsDocument.effective_date >= date_from)
        if date_to:
            q = q.where(DmsDocument.effective_date <= date_to)
        rows = db.execute(q.order_by(DmsDocument.document_id.asc())).scalars().all()
        return paginated_response(
            items=[_ser_doc(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/documents/{document_id}", tags=["Documents"])
    def get_document(
        document_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(DmsDocument).where(
                DmsDocument.tenant_id == ctx.tenant_id,
                or_(DmsDocument.source_record_id == document_id, DmsDocument.document_id == document_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "DOCUMENT_NOT_FOUND", "message": "Document not found."})
        return single_response(item=_ser_doc(row), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/documents/{document_id}/download", tags=["Documents"])
    def download_document(
        document_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(DmsDocument).where(
                DmsDocument.tenant_id == ctx.tenant_id,
                or_(DmsDocument.source_record_id == document_id, DmsDocument.document_id == document_id),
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
            DmsSyncEvent,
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
