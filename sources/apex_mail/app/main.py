"""ApexMail Independent Read-Only FastAPI Application (Port 8104, Database: apex_mail)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from sources.apex_mail.app.models import (
    MailAccessAuditLog,
    MailAttachment,
    MailBase,
    MailMessage,
    MailSeedRun,
    MailSyncEvent,
    MailThread,
)
from sources.shared.auth import RequestAuthContext, build_auth_dependency
from sources.shared.config import SourceSettings
from sources.shared.database import SourceDatabase
from sources.shared.pagination import paginated_response, query_incremental_events, single_response
from sources.shared.storage import build_file_download_response


def _ser_thread(t: MailThread) -> dict[str, Any]:
    return {
        "sourceRecordId": t.source_record_id,
        "sourceSystemCode": "APEX_MAIL",
        "tenantId": t.tenant_id,
        "scenarioId": t.scenario_id,
        "threadId": t.thread_id,
        "subject": t.subject,
        "topicCategory": t.topic_category,
        "supplierCode": t.supplier_code,
        "contractNumber": t.contract_number,
        "poNumber": t.po_number,
        "invoiceNumber": t.invoice_number,
        "messageIds": t.message_ids,
        "supplierResponded": t.supplier_responded,
        "lastMessageAt": t.last_message_at,
        "recordVersion": t.record_version,
        "createdAt": t.created_at,
        "updatedAt": t.updated_at,
        "relatedRefs": t.related_refs,
    }


def _ser_attachment(a: MailAttachment) -> dict[str, Any]:
    return {
        "attachmentId": a.attachment_id,
        "sourceSystemCode": "APEX_MAIL",
        "tenantId": a.tenant_id,
        "scenarioId": a.scenario_id,
        "messageId": a.message_id,
        "threadId": a.thread_id,
        "supplierCode": a.supplier_code,
        "fileName": a.file_name,
        "mimeType": a.mime_type,
        "sizeBytes": a.size_bytes,
        "sha256": a.sha256,
        "description": a.description,
        "downloadPath": f"/api/v1/attachments/{a.attachment_id}/download",
    }


def _ser_message(m: MailMessage, attachments: list[MailAttachment]) -> dict[str, Any]:
    return {
        "sourceRecordId": m.source_record_id,
        "sourceSystemCode": "APEX_MAIL",
        "tenantId": m.tenant_id,
        "scenarioId": m.scenario_id,
        "messageId": m.message_id,
        "rfcMessageId": m.rfc_message_id,
        "inReplyTo": m.in_reply_to,
        "threadId": m.thread_id,
        "direction": m.direction,
        "senderName": m.sender_name,
        "senderEmail": m.sender_email,
        "recipientName": m.recipient_name,
        "recipientEmail": m.recipient_email,
        "ccEmails": m.cc_emails,
        "subject": m.subject,
        "sentAt": m.sent_at,
        "bodyText": m.body_text,
        "supplierCode": m.supplier_code,
        "contractNumber": m.contract_number,
        "poNumber": m.po_number,
        "grnNumber": m.grn_number,
        "invoiceNumber": m.invoice_number,
        "emlSha256": m.eml_sha256,
        "htmlSha256": m.html_sha256,
        "emlDownloadPath": f"/api/v1/messages/{m.message_id}/eml",
        "htmlDownloadPath": f"/api/v1/messages/{m.message_id}/html",
        "attachments": [_ser_attachment(a) for a in attachments],
        "recordVersion": m.record_version,
        "createdAt": m.created_at,
        "updatedAt": m.updated_at,
        "relatedRefs": m.related_refs,
    }


def create_app(settings: Optional[SourceSettings] = None) -> FastAPI:
    cfg = settings or SourceSettings.from_env(
        source_system_code="APEX_MAIL",
        service_name="ApexMail — Synthetic Supplier Communication Provider",
        source_subdir="apex_mail",
        env_prefix="APEX_MAIL",
    )
    db_handle = SourceDatabase(cfg.database_url, MailBase)
    db_handle.create_tables()
    auth_dep = build_auth_dependency(cfg, db_handle.get_session, MailAccessAuditLog)

    app = FastAPI(
        title=cfg.service_name,
        version="1.0.0",
        description="Independent synthetic Supplier Email Communication (ApexMail) read-only source provider.",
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
        seed_run = db.execute(select(MailSeedRun).order_by(MailSeedRun.id.desc())).scalars().first()
        return single_response(
            item={
                "sourceSystemCode": cfg.source_system_code,
                "serviceName": cfg.service_name,
                "seeded": seed_run is not None,
                "datasetSeed": seed_run.dataset_seed if seed_run else None,
                "recordCounts": {
                    "threads": db.query(MailThread).filter(MailThread.tenant_id == ctx.tenant_id).count(),
                    "messages": db.query(MailMessage).filter(MailMessage.tenant_id == ctx.tenant_id).count(),
                    "attachments": db.query(MailAttachment).filter(MailAttachment.tenant_id == ctx.tenant_id).count(),
                    "syncEvents": db.query(MailSyncEvent).filter(MailSyncEvent.tenant_id == ctx.tenant_id).count(),
                },
            },
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/threads", tags=["Threads"])
    def list_threads(
        supplier_code: Optional[str] = Query(default=None),
        po_number: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(MailThread).where(MailThread.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(MailThread.supplier_code == supplier_code)
        if po_number:
            q = q.where(MailThread.po_number == po_number)
        if date_from:
            q = q.where(MailThread.last_message_at >= date_from)
        if date_to:
            q = q.where(MailThread.last_message_at <= date_to)
        rows = db.execute(q.order_by(MailThread.thread_id.asc())).scalars().all()
        return paginated_response(
            items=[_ser_thread(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/threads/{thread_id}", tags=["Threads"])
    def get_thread(
        thread_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(MailThread).where(
                MailThread.tenant_id == ctx.tenant_id,
                or_(MailThread.source_record_id == thread_id, MailThread.thread_id == thread_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "THREAD_NOT_FOUND", "message": "Email thread not found."})
        msgs = db.execute(
            select(MailMessage)
            .where(MailMessage.tenant_id == ctx.tenant_id, MailMessage.thread_id == row.thread_id)
            .order_by(MailMessage.sent_at.asc())
        ).scalars().all()
        atts = db.execute(
            select(MailAttachment).where(MailAttachment.tenant_id == ctx.tenant_id, MailAttachment.thread_id == row.thread_id)
        ).scalars().all()
        atts_by_msg: dict[str, list[MailAttachment]] = {}
        for a in atts:
            atts_by_msg.setdefault(a.message_id, []).append(a)
        payload = _ser_thread(row)
        payload["messages"] = [_ser_message(m, atts_by_msg.get(m.message_id, [])) for m in msgs]
        return single_response(item=payload, source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/messages", tags=["Messages"])
    def list_messages(
        supplier_code: Optional[str] = Query(default=None),
        thread_id: Optional[str] = Query(default=None),
        direction: Optional[str] = Query(default=None),
        date_from: Optional[str] = Query(default=None),
        date_to: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(MailMessage).where(MailMessage.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(MailMessage.supplier_code == supplier_code)
        if thread_id:
            q = q.where(MailMessage.thread_id == thread_id)
        if direction:
            q = q.where(MailMessage.direction == direction.upper())
        if date_from:
            q = q.where(MailMessage.sent_at >= date_from)
        if date_to:
            q = q.where(MailMessage.sent_at <= date_to)
        rows = db.execute(q.order_by(MailMessage.message_id.asc())).scalars().all()
        atts = db.execute(select(MailAttachment).where(MailAttachment.tenant_id == ctx.tenant_id)).scalars().all()
        atts_by_msg: dict[str, list[MailAttachment]] = {}
        for a in atts:
            atts_by_msg.setdefault(a.message_id, []).append(a)
        return paginated_response(
            items=[_ser_message(r, atts_by_msg.get(r.message_id, [])) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/messages/{message_id}", tags=["Messages"])
    def get_message(
        message_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(MailMessage).where(
                MailMessage.tenant_id == ctx.tenant_id,
                or_(MailMessage.source_record_id == message_id, MailMessage.message_id == message_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Email message not found."})
        atts = db.execute(
            select(MailAttachment).where(MailAttachment.tenant_id == ctx.tenant_id, MailAttachment.message_id == row.message_id)
        ).scalars().all()
        return single_response(item=_ser_message(row, atts), source_system_code=cfg.source_system_code, tenant_id=ctx.tenant_id)

    @app.get("/api/v1/messages/{message_id}/eml", tags=["Messages"])
    def download_message_eml(
        message_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(MailMessage).where(
                MailMessage.tenant_id == ctx.tenant_id,
                or_(MailMessage.source_record_id == message_id, MailMessage.message_id == message_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Email message not found."})
        return build_file_download_response(
            files_root=cfg.files_root,
            relative_subpath=row.eml_subpath,
            file_name=f"{row.message_id}.eml",
            mime_type="message/rfc822",
            expected_sha256=row.eml_sha256,
        )

    @app.get("/api/v1/messages/{message_id}/html", tags=["Messages"])
    def download_message_html(
        message_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(MailMessage).where(
                MailMessage.tenant_id == ctx.tenant_id,
                or_(MailMessage.source_record_id == message_id, MailMessage.message_id == message_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "MESSAGE_NOT_FOUND", "message": "Email message not found."})
        return build_file_download_response(
            files_root=cfg.files_root,
            relative_subpath=row.html_subpath,
            file_name=f"{row.message_id}.html",
            mime_type="text/html",
            expected_sha256=row.html_sha256,
        )

    @app.get("/api/v1/attachments", tags=["Attachments"])
    def list_attachments(
        supplier_code: Optional[str] = Query(default=None),
        message_id: Optional[str] = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        q = select(MailAttachment).where(MailAttachment.tenant_id == ctx.tenant_id)
        if supplier_code:
            q = q.where(MailAttachment.supplier_code == supplier_code)
        if message_id:
            q = q.where(MailAttachment.message_id == message_id)
        rows = db.execute(q.order_by(MailAttachment.file_name.asc())).scalars().all()
        return paginated_response(
            items=[_ser_attachment(r) for r in rows[offset : offset + limit]],
            total=len(rows),
            limit=limit,
            offset=offset,
            source_system_code=cfg.source_system_code,
            tenant_id=ctx.tenant_id,
        )

    @app.get("/api/v1/attachments/{attachment_id}/download", tags=["Attachments"])
    def download_attachment(
        attachment_id: str,
        ctx: RequestAuthContext = Depends(auth_dep),
        db: Session = Depends(db_handle.get_session),
    ):
        row = db.execute(
            select(MailAttachment).where(
                MailAttachment.tenant_id == ctx.tenant_id,
                or_(MailAttachment.attachment_id == attachment_id, MailAttachment.file_name == attachment_id),
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail={"code": "ATTACHMENT_NOT_FOUND", "message": "Attachment not found."})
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
            MailSyncEvent,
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
