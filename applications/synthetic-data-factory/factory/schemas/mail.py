"""ApexMail domain data contracts (owned exclusively by ApexMail)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class MailAttachmentRecord:
    attachment_id: str
    message_id: str
    file_name: str
    relative_path: str
    mime_type: str
    size_bytes: int
    sha256: str
    description: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MailMessageRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    message_id: str
    rfc_message_id: str
    in_reply_to: Optional[str]
    thread_id: str
    direction: str  # INBOUND | OUTBOUND
    sender_name: str
    sender_email: str
    recipient_name: str
    recipient_email: str
    cc_emails: list[str]
    subject: str
    sent_at: str
    body_text: str
    supplier_code: str
    contract_number: Optional[str]
    po_number: Optional[str]
    grn_number: Optional[str]
    invoice_number: Optional[str]
    eml_relative_path: str
    eml_sha256: str
    html_relative_path: str
    html_sha256: str
    attachments: list[MailAttachmentRecord]
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MailThreadRecord:
    source_record_id: str
    source_system_code: str
    tenant_id: str
    scenario_id: str
    thread_id: str
    subject: str
    topic_category: str  # ACKNOWLEDGEMENT | DISPUTE | CLARIFICATION | QUALITY_ESCALATION | DELAY_NOTICE | NO_RESPONSE
    supplier_code: str
    contract_number: Optional[str]
    po_number: Optional[str]
    invoice_number: Optional[str]
    message_ids: list[str]
    supplier_responded: bool
    last_message_at: str
    record_version: str
    created_at: str
    updated_at: str
    related_refs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
