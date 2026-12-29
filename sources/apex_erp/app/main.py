"""ApexERP Independent Read-Only FastAPI Application (Port 8101, Database: apex_erp)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from sources.apex_erp.app.models import (
    ErpAccessAuditLog,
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
from sources.shared.auth import RequestAuthContext, build_auth_dependency
from sources.shared.config import SourceSettings
from sources.shared.database import SourceDatabase
from sources.shared.pagination import paginated_response, query_incremental_events, single_response
from sources.shared.storage import build_file_download_response


def _ser_supplier(s: ErpSupplier) -> dict[str, Any]:
    return {
        "sourceRecordId": s.source_record_id,
        "sourceSystemCode": "APEX_ERP",
        "tenantId": s.tenant_id,
        "scenarioId": s.scenario_id,
        "supplierCode": s.supplier_code,
        "legalName": s.legal_name,
        "taxId": s.tax_id,
        "dunsNumber": s.duns_number,
        "country": s.country,
        "address": s.address,
        "primaryContactName": s.primary_contact_name,
        "primaryContactEmail": s.primary_contact_email,
        "paymentTerms": s.payment_terms,
        "defaultCurrency": s.default_currency,
        "assignedPlantCode": s.assigned_plant_code,
        "status": s.status,
        "recordVersion": s.record_version,
        "createdAt": s.created_at,
        "updatedAt": s.updated_at,
        "relatedRefs": s.related_refs,
    }


def _ser_po(p: ErpPurchaseOrder) -> dict[str, Any]:
    return {
        "sourceRecordId": p.source_record_id,
        "sourceSystemCode": "APEX_ERP",
        "tenantId": p.tenant_id,
        "scenarioId": p.scenario_id,
        "poNumber": p.po_number,
        "supplierCode": p.supplier_code,
        "contractNumber": p.contract_number,
        "contractVersionRef": p.contract_version_ref,
        "plantCode": p.plant_code,
        "buyerName": p.buyer_name,
        "orderDate": p.order_date,
        "promisedDeliveryDate": p.promised_delivery_date,
        "currency": p.currency,
        "totalAmount": p.total_amount,
        "status": p.status,
        "lines": p.lines,
        "recordVersion": p.record_version,
        "createdAt": p.created_at,
        "updatedAt": p.updated_at,
        "relatedRefs": p.related_refs,
    }


def _ser_grn(g: ErpGoodsReceipt) -> dict[str, Any]:
    return {
        "sourceRecordId": g.source_record_id,
        "sourceSystemCode": "APEX_ERP",
        "tenantId": g.tenant_id,
        "scenarioId": g.scenario_id,
        "grnNumber": g.grn_number,
        "poNumber": g.po_number,
        "supplierCode": g.supplier_code,
        "plantCode": g.plant_code,
        "receiptDate": g.receipt_date,
        "deliveryNoteRef": g.delivery_note_ref,
        "receivedBy": g.received_by,
        "status": g.status,
        "lines": g.lines,
        "recordVersion": g.record_version,
        "createdAt": g.created_at,
        "updatedAt": g.updated_at,
        "relatedRefs": g.related_refs,
    }


def _ser_invoice(i: ErpInvoice) -> dict[str, Any]:
    return {
        "sourceRecordId": i.source_record_id,
        "sourceSystemCode": "APEX_ERP",
        "tenantId": i.tenant_id,
        "scenarioId": i.scenario_id,
        "invoiceNumber": i.invoice_number,
        "documentType": i.document_type,
        "supplierCode": i.supplier_code,
        "poNumber": i.po_number,
        "contractNumber": i.contract_number,
        "grnNumbers": i.grn_numbers,
        "relatedInvoiceNumber": i.related_invoice_number,
        "invoiceDate": i.invoice_date,
        "dueDate": i.due_date,
        "currency": i.currency,
        "subtotalAmount": i.subtotal_amount,
        "taxAmount": i.tax_amount,
        "totalAmount": i.total_amount,
        "status": i.status,
        "lines": i.lines,
        "notes": i.notes,
        "recordVersion": i.record_version,
        "createdAt": i.created_at,
        "updatedAt": i.updated_at,
        "relatedRefs": i.related_refs,
    }


def _ser_payment(p: ErpPayment) -> dict[str, Any]:
    return {
        "sourceRecordId": p.source_record_id,
        "sourceSystemCode": "APEX_ERP",
        "tenantId": p.tenant_id,
        "scenarioId": p.scenario_id,
        "paymentReference": p.payment_reference,
        "invoiceNumber": p.invoice_number,
        "supplierCode": p.supplier_code,
        "paymentDate": p.payment_date,
        "paymentMethod": p.payment_method,
        "currency": p.currency,
        "paidAmount": p.paid_amount,
        "bankTraceId": p.bank_trace_id,
        "status": p.status,
        "recordVersion": p.record_version,
        "createdAt": p.created_at,
        "updatedAt": p.updated_at,
        "relatedRefs": p.related_refs,
    }


def _ser_doc(d: ErpDocument) -> dict[str, Any]:
    return {
        "fileId": d.file_id,
        "sourceSystemCode": "APEX_ERP",
        "tenantId": d.tenant_id,
        "scenarioId": d.scenario_id,
        "fileName": d.file_name,
        "fileFormat": d.file_format,
        "mimeType": d.mime_type,
        "sizeBytes": d.size_bytes,
        "sha256": d.sha256,
        "supplierCode": d.supplier_code,
        "poNumber": d.po_number,
        "invoiceNumber": d.invoice_number,
        "recordVersion": d.record_version,
        "createdAt": d.created_at,
        "relatedRefs": d.related_refs,
        "downloadPath": f"/api/v1/documents/{d.file_id}/download",
    }


def create_app(settings: Optional[SourceSettings] = None) -> FastAPI:
    cfg = settings or SourceSettings.from_env(
        source_system_code="APEX_ERP",
        service_name="ApexERP — Synthetic Enterprise ERP Provider",
        source_subdir="apex_erp",
        env_prefix="APEX_ERP",
    )
    db_handle = SourceDatabase(cfg.database_url, ErpBase)
    db_handle.create_tables()
    auth_dep = build_auth_dependency(cfg, db_handle.get_session, ErpAccessAuditLog)

    app = FastAPI(
        title=cfg.service_name,
        version="1.0.0",
        description="Independent synthetic Enterprise Resource Planning (ApexERP) read-only source provider.",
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
        seed_run = db.execute(select(ErpSeedRun).order_by(ErpSeedRun.id.desc())).scalars().first()
        return single_response(
            item={
                "sourceSystemCode": cfg.source_system_code,
                "serviceName": cfg.service_name,
                "seeded": seed_run is not None,
                "datasetSeed": seed_run.dataset_seed if seed_run else None,
                "recordCounts": {
                    "suppliers": db.query(ErpSupplier).filter(ErpSupplier.tenant_id == ctx.tenant_id).count(),
                    "purchaseOrders": db.query(ErpPurchaseOrder).filter(ErpPurchaseOrder.tenant_id == ctx.tenant_id).count(),
                    "goodsReceipts": db.query(ErpGoodsReceipt).filter(ErpGoodsReceipt.tenant_id == ctx.tenant_id).count(),
                    "invoicesAndNotes": db.query(ErpInvoice).filter(ErpInvoice.tenant_id == ctx.tenant_id).count(),
                    "payments": db.query(ErpPayment).filter(ErpPayment.tenant_id == ctx.tenant_id).count(),
                    "documents": db.query(ErpDocument).filter(ErpDocument.tenant_id == ctx.tenant_id).count(),
                    "syncEvents": db.query(ErpSyncEvent).filter(ErpSyncEvent.tenant_id == ctx.tenant_id).count(),
                },
            },
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/suppliers", tags=["Suppliers"])
    def list_suppliers(
        supplier_code: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(ErpSupplier).where(ErpSupplier.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(ErpSupplier.supplier_code == supplier_code)
        rows = db.execute(q.order_by(ErpSupplier.supplier_code.asc())).scalars().all()
        return paginated_response(
            items=[_ser_supplier(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/suppliers/{supplier_id}", tags=["Suppliers"])
    def get_supplier(
        supplier_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(ErpSupplier).where(
                ErpSupplier.tenant_id == ctx.tenant_id,
                or_(ErpSupplier.source_record_id == supplier_id, ErpSupplier.supplier_code == supplier_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "SUPPLIER_NOT_FOUND", "message": "Supplier not found."})
        return single_response(item=_ser_supplier(row), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/purchase-orders", tags=["Purchase Orders"])
    def list_purchase_orders(
        supplier_code: Optional[str] = Query(default=None),
        contract_number: Optional[str] = Query(default=None),
        scenario_id: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(ErpPurchaseOrder).where(ErpPurchaseOrder.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(ErpPurchaseOrder.supplier_code == supplier_code)
        if contract_number:
            q = q.where(ErpPurchaseOrder.contract_number == contract_number)
        if scenario_id:
            q = q.where(ErpPurchaseOrder.scenario_id == scenario_id)
        if date_from:
            q = q.where(ErpPurchaseOrder.order_date >= date_from)
        if date_to:
            q = q.where(ErpPurchaseOrder.order_date <= date_to)
        rows = db.execute(q.order_by(ErpPurchaseOrder.po_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_po(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/purchase-orders/{po_id}", tags=["Purchase Orders"])
    def get_purchase_order(
        po_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(ErpPurchaseOrder).where(
                ErpPurchaseOrder.tenant_id == ctx.tenant_id,
                or_(ErpPurchaseOrder.source_record_id == po_id, ErpPurchaseOrder.po_number == po_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "PO_NOT_FOUND", "message": "Purchase order not found."})
        return single_response(item=_ser_po(row), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/goods-receipts", tags=["Goods Receipts"])
    def list_goods_receipts(
        supplier_code: Optional[str] = Query(default=None),
        po_number: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(ErpGoodsReceipt).where(ErpGoodsReceipt.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(ErpGoodsReceipt.supplier_code == supplier_code)
        if po_number:
            q = q.where(ErpGoodsReceipt.po_number == po_number)
        if date_from:
            q = q.where(ErpGoodsReceipt.receipt_date >= date_from)
        if date_to:
            q = q.where(ErpGoodsReceipt.receipt_date <= date_to)
        rows = db.execute(q.order_by(ErpGoodsReceipt.grn_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_grn(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/invoices", tags=["Invoices & Credit/Debit Notes"])
    def list_invoices(
        supplier_code: Optional[str] = Query(default=None),
        po_number: Optional[str] = Query(default=None),
        document_type: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(ErpInvoice).where(ErpInvoice.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(ErpInvoice.supplier_code == supplier_code)
        if po_number:
            q = q.where(ErpInvoice.po_number == po_number)
        if document_type:
            q = q.where(ErpInvoice.document_type == document_type.upper())
        if date_from:
            q = q.where(ErpInvoice.invoice_date >= date_from)
        if date_to:
            q = q.where(ErpInvoice.invoice_date <= date_to)
        rows = db.execute(q.order_by(ErpInvoice.invoice_number.asc())).scalars().all()
        return paginated_response(
            items=[_ser_invoice(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/invoices/{invoice_id}", tags=["Invoices & Credit/Debit Notes"])
    def get_invoice(
        invoice_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(ErpInvoice).where(
                ErpInvoice.tenant_id == ctx.tenant_id,
                or_(ErpInvoice.source_record_id == invoice_id, ErpInvoice.invoice_number == invoice_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "INVOICE_NOT_FOUND", "message": "Invoice not found."})
        return single_response(item=_ser_invoice(row), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/payments", tags=["Payments"])
    def list_payments(
        supplier_code: Optional[str] = Query(default=None),
        invoice_number: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(ErpPayment).where(ErpPayment.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(ErpPayment.supplier_code == supplier_code)
        if invoice_number:
            q = q.where(ErpPayment.invoice_number == invoice_number)
        if date_from:
            q = q.where(ErpPayment.payment_date >= date_from)
        if date_to:
            q = q.where(ErpPayment.payment_date <= date_to)
        rows = db.execute(q.order_by(ErpPayment.payment_reference.asc())).scalars().all()
        return paginated_response(
            items=[_ser_payment(r) for r in rows[offset : offset + limit]],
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
        q = select(ErpDocument).where(ErpDocument.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(ErpDocument.supplier_code == supplier_code)
        if file_format:
            q = q.where(ErpDocument.file_format == file_format.upper())
        rows = db.execute(q.order_by(ErpDocument.file_name.asc())).scalars().all()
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
            select(ErpDocument).where(
                ErpDocument.tenant_id == ctx.tenant_id,
                or_(ErpDocument.file_id == document_id, ErpDocument.file_name == document_id),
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
            ErpSyncEvent,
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
