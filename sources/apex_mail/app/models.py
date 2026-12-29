"""ApexMail independent SQLAlchemy 2 models (owned exclusively by apex_mail database)."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import JSON, Boolean, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from sources.shared.models import bind_common_tables


class MailBase(DeclarativeBase):
    pass


MailSyncEvent, MailAccessAuditLog, MailSeedRun = bind_common_tables(MailBase)


class MailThread(MailBase):
    __tablename__ = "mail_threads"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    thread_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    topic_category: Mapped[str] = mapped_column(String(48), nullable=False)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    message_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    supplier_responded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_message_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MailMessage(MailBase):
    __tablename__ = "mail_messages"

    source_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    message_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    rfc_message_id: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    in_reply_to: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    thread_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    sender_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sender_email: Mapped[str] = mapped_column(String(180), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(180), nullable=False)
    cc_emails: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    sent_at: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    grn_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    eml_subpath: Mapped[str] = mapped_column(String(512), nullable=False)
    eml_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    html_subpath: Mapped[str] = mapped_column(String(512), nullable=False)
    html_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    record_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    related_refs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class MailAttachment(MailBase):
    __tablename__ = "mail_attachments"

    attachment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    scenario_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    message_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    thread_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    relative_subpath: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
