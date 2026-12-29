"""ApexMail Structured Normalizers (Phase 1, Task 9).

Covers all 3 ApexMail canonical entity families:
  1. EMAIL_THREAD -> supplier_email_threads (proposed canonical extension)
  2. EMAIL_MESSAGE -> supplier_email_messages
  3. EMAIL_ATTACHMENT_METADATA -> email_attachments
"""
from __future__ import annotations

from typing import Any

from app.modules.normalization.base import BaseEntityNormalizer, ReferenceContext
from app.modules.normalization.errors import NormalizationIssue
from app.modules.normalization.registry import NormalizationRegistry
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    CrossSourceReference,
    FieldProvenance,
    SourceProviderCode,
)
from app.modules.normalization.validators import (
    parse_required_identifier,
    parse_utc_timestamp,
)

_COMMON_META = {
    "tenant_id",
    "source_system_code",
    "source_record_id",
    "record_version",
    "scenario_id",
    "related_refs",
    "created_at",
    "updated_at",
}


class MailEmailThreadNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_MAIL
    entity_type = CanonicalEntityType.EMAIL_THREAD
    target_canonical_table = "supplier_email_messages"
    proposed_canonical_extension = "supplier_email_threads"
    known_source_fields = _COMMON_META | {
        "thread_id",
        "subject",
        "topic_category",
        "supplier_code",
        "contract_number",
        "po_number",
        "invoice_number",
        "message_ids",
        "supplier_responded",
        "last_message_at",
    }

    def _source_record_id_field(self) -> str:
        return "thread_id"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        thread_id, st_tid = parse_required_identifier(payload, "thread_id", issues)
        subject, st_sub = parse_required_identifier(payload, "subject", issues)
        last_utc, last_tz, st_lm = parse_utc_timestamp(payload, "last_message_at", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=payload.get("supplier_code"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=payload.get("contract_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="INVOICE", source_field="invoice_number", identifier=payload.get("invoice_number"))
        )

        self._add_mapping(mappings, "thread_key", "thread_id", payload.get("thread_id"), thread_id, st_tid)
        self._add_mapping(mappings, "subject", "subject", payload.get("subject"), subject, st_sub)
        self._add_mapping(mappings, "last_message_at_utc", "last_message_at", payload.get("last_message_at"), last_utc, st_lm, "UTC_TIMESTAMP")

        return {
            "thread_key": thread_id,
            "subject": subject,
            "topic_category": payload.get("topic_category"),
            "supplier_code": payload.get("supplier_code"),
            "contract_number": payload.get("contract_number"),
            "po_number": payload.get("po_number"),
            "invoice_number": payload.get("invoice_number"),
            "message_ids": list(payload.get("message_ids") or []),
            "supplier_responded": payload.get("supplier_responded"),
            "last_message_at_utc": last_utc,
            "last_message_source_timezone": last_tz,
        }


class MailEmailMessageNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_MAIL
    entity_type = CanonicalEntityType.EMAIL_MESSAGE
    target_canonical_table = "supplier_email_messages"
    known_source_fields = _COMMON_META | {
        "message_id",
        "rfc_message_id",
        "thread_id",
        "in_reply_to",
        "direction",
        "sender_name",
        "sender_email",
        "recipient_name",
        "recipient_email",
        "cc_emails",
        "subject",
        "body_text",
        "sent_at",
        "supplier_code",
        "contract_number",
        "po_number",
        "grn_number",
        "invoice_number",
        "eml_relative_path",
        "eml_sha256",
        "html_relative_path",
        "html_sha256",
        "attachments",
    }

    def _source_record_id_field(self) -> str:
        return "message_id"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        msg_id, st_mid = parse_required_identifier(payload, "message_id", issues)
        sender_email, st_se = parse_required_identifier(payload, "sender_email", issues)
        subject, st_sub = parse_required_identifier(payload, "subject", issues)
        sent_utc, sent_tz, st_sent = parse_utc_timestamp(payload, "sent_at", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="EMAIL_THREAD", source_field="thread_id", identifier=payload.get("thread_id"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=payload.get("supplier_code"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=payload.get("contract_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field="grn_number", identifier=payload.get("grn_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="INVOICE", source_field="invoice_number", identifier=payload.get("invoice_number"))
        )

        self._add_mapping(mappings, "message_id", "message_id", payload.get("message_id"), msg_id, st_mid)
        self._add_mapping(mappings, "sender_email", "sender_email", payload.get("sender_email"), sender_email, st_se)
        self._add_mapping(mappings, "subject", "subject", payload.get("subject"), subject, st_sub)
        self._add_mapping(mappings, "sent_at_utc", "sent_at", payload.get("sent_at"), sent_utc, st_sent, "UTC_TIMESTAMP")

        return {
            "message_id": msg_id,
            "rfc_message_id": payload.get("rfc_message_id"),
            "thread_key": payload.get("thread_id"),
            "in_reply_to": payload.get("in_reply_to"),
            "direction": payload.get("direction"),
            "sender_name": payload.get("sender_name"),
            "sender_email": sender_email,
            "recipient_name": payload.get("recipient_name"),
            "recipient_email": payload.get("recipient_email"),
            "cc_emails": list(payload.get("cc_emails") or []),
            "subject": subject,
            "body_text": payload.get("body_text"),
            "sent_at_utc": sent_utc,
            "sent_source_timezone": sent_tz,
            "supplier_code": payload.get("supplier_code"),
            "contract_number": payload.get("contract_number"),
            "po_number": payload.get("po_number"),
            "grn_number": payload.get("grn_number"),
            "invoice_number": payload.get("invoice_number"),
            "eml_sha256": payload.get("eml_sha256"),
            "html_sha256": payload.get("html_sha256"),
            "attachment_count": len(payload.get("attachments") or []),
        }


class MailEmailAttachmentMetadataNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_MAIL
    entity_type = CanonicalEntityType.EMAIL_ATTACHMENT_METADATA
    target_canonical_table = "email_attachments"
    known_source_fields = _COMMON_META | {
        "attachment_id",
        "message_id",
        "file_name",
        "mime_type",
        "size_bytes",
        "sha256",
        "relative_path",
        "description",
    }

    def _source_record_id_field(self) -> str:
        return "attachment_id"

    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        att_id, st_aid = parse_required_identifier(payload, "attachment_id", issues)
        msg_id, st_mid = parse_required_identifier(payload, "message_id", issues)
        fname, st_fn = parse_required_identifier(payload, "file_name", issues)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="EMAIL_MESSAGE", source_field="message_id", identifier=msg_id, required=True, issues=issues)
        )

        self._add_mapping(mappings, "attachment_id", "attachment_id", payload.get("attachment_id"), att_id, st_aid)
        self._add_mapping(mappings, "message_id", "message_id", payload.get("message_id"), msg_id, st_mid)
        self._add_mapping(mappings, "file_name", "file_name", payload.get("file_name"), fname, st_fn)

        return {
            "attachment_id": att_id,
            "message_id": msg_id,
            "file_name": fname,
            "mime_type": payload.get("mime_type"),
            "size_bytes": payload.get("size_bytes"),
            "sha256_digest": payload.get("sha256"),
            "description": payload.get("description"),
        }


def register_mail_normalizers(registry: NormalizationRegistry) -> None:
    for cls in (
        MailEmailThreadNormalizer,
        MailEmailMessageNormalizer,
        MailEmailAttachmentMetadataNormalizer,
    ):
        registry.register(cls())
