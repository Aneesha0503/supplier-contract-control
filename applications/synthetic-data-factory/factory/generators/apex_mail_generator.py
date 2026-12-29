"""ApexMail Generator — produces threads, messages, RFC 5322 .eml, .html, and PDF attachments."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from factory.config import DeterministicIdFactory
from factory.exporters import write_email_artifacts, write_json_file, write_pdf_file
from factory.scenarios.manufacturing_world import ManufacturingWorld
from factory.schemas.common import GeneratedFileRecord
from factory.schemas.mail import MailAttachmentRecord, MailMessageRecord, MailThreadRecord


def generate_apex_mail(world: ManufacturingWorld, output_root: Path) -> dict[str, Any]:
    ids = DeterministicIdFactory(world.config.seed, world.config.tenant_id)
    base = output_root / "apex_mail"
    rec_dir = base / "records"
    msg_dir = base / "messages"
    att_dir = base / "attachments"

    files: list[GeneratedFileRecord] = []
    threads: list[MailThreadRecord] = []
    messages: list[MailMessageRecord] = []
    all_attachments: list[MailAttachmentRecord] = []

    for bp in world.mail_blueprints:
        msg_ids: list[str] = []
        rfc_chain: list[str] = []
        last_sent_at = ""

        for m_idx, m in enumerate(bp.messages, start=1):
            msg_code = f"{bp.thread_id}-M{m_idx:02d}"
            rfc_id = f"<{msg_code.lower()}@apexmail.helios-mfg.example>"
            in_reply_to = rfc_chain[-1] if rfc_chain else None
            sent_at = ids.timestamp(m["day"], hours=10 + m_idx)
            last_sent_at = sent_at
            sender_name, sender_email = m["sender"]
            recipient_name, recipient_email = m["recipient"]
            cc_emails = m.get("cc", [])
            subject = bp.subject if m_idx == 1 else f"Re: {bp.subject}"

            msg_attachments: list[MailAttachmentRecord] = []
            mime_attachments: list[tuple[str, str, bytes]] = []
            if "attach_pdf" in m:
                att_fname, att_title, att_lines = m["attach_pdf"]
                att_path = att_dir / att_fname
                att_size, att_sha, att_bytes = write_pdf_file(
                    att_path,
                    title=att_title,
                    subtitle=f"Email Attachment for {msg_code} ({bp.scenario_id})",
                    metadata=[
                        ("Thread ID", bp.thread_id),
                        ("Message ID", msg_code),
                        ("Supplier Code", bp.supplier_code),
                        ("PO Number", bp.po_number or "N/A"),
                        ("Invoice Number", bp.invoice_number or "N/A"),
                    ],
                    sections=[("Attachment Details", att_lines)],
                )
                att_rel = att_path.relative_to(output_root).as_posix()
                att_rec = MailAttachmentRecord(
                    attachment_id=ids.stable_uuid("APEX_MAIL:ATT", f"{msg_code}:{att_fname}"),
                    message_id=msg_code,
                    file_name=att_fname,
                    relative_path=att_rel,
                    mime_type="application/pdf",
                    size_bytes=att_size,
                    sha256=att_sha,
                    description=att_title,
                )
                msg_attachments.append(att_rec)
                all_attachments.append(att_rec)
                mime_attachments.append((att_fname, "application/pdf", att_bytes))
                files.append(
                    GeneratedFileRecord(
                        file_id=att_rec.attachment_id,
                        source_system_code="APEX_MAIL",
                        tenant_id=world.config.tenant_id,
                        scenario_id=bp.scenario_id,
                        file_name=att_fname,
                        relative_path=att_rel,
                        file_format="PDF",
                        mime_type="application/pdf",
                        size_bytes=att_size,
                        sha256=att_sha,
                        record_version="1.0",
                        created_at=sent_at,
                        related_refs={"thread_id": bp.thread_id, "message_id": msg_code, "supplier_code": bp.supplier_code, "po_number": bp.po_number, "invoice_number": bp.invoice_number},
                    )
                )

            eml_path = msg_dir / f"{msg_code}.eml"
            html_path = msg_dir / f"{msg_code}.html"
            eml_size, eml_sha, html_size, html_sha = write_email_artifacts(
                eml_path=eml_path,
                html_path=html_path,
                rfc_message_id=rfc_id,
                in_reply_to=in_reply_to,
                references=list(rfc_chain),
                thread_id=bp.thread_id,
                scenario_id=bp.scenario_id,
                sender_name=sender_name,
                sender_email=sender_email,
                recipient_name=recipient_name,
                recipient_email=recipient_email,
                cc_emails=cc_emails,
                subject=subject,
                sent_at=sent_at,
                body_text=m["body"],
                attachments=mime_attachments,
            )

            eml_rel = eml_path.relative_to(output_root).as_posix()
            html_rel = html_path.relative_to(output_root).as_posix()
            rel_refs = {
                "supplier_code": bp.supplier_code,
                "contract_number": bp.contract_number,
                "po_number": bp.po_number,
                "grn_number": bp.grn_number,
                "invoice_number": bp.invoice_number,
                "thread_id": bp.thread_id,
            }
            messages.append(
                MailMessageRecord(
                    source_record_id=ids.stable_uuid("APEX_MAIL:MESSAGE", msg_code),
                    source_system_code="APEX_MAIL",
                    tenant_id=world.config.tenant_id,
                    scenario_id=bp.scenario_id,
                    message_id=msg_code,
                    rfc_message_id=rfc_id,
                    in_reply_to=in_reply_to,
                    thread_id=bp.thread_id,
                    direction=m["direction"],
                    sender_name=sender_name,
                    sender_email=sender_email,
                    recipient_name=recipient_name,
                    recipient_email=recipient_email,
                    cc_emails=cc_emails,
                    subject=subject,
                    sent_at=sent_at,
                    body_text=m["body"],
                    supplier_code=bp.supplier_code,
                    contract_number=bp.contract_number,
                    po_number=bp.po_number,
                    grn_number=bp.grn_number,
                    invoice_number=bp.invoice_number,
                    eml_relative_path=eml_rel,
                    eml_sha256=eml_sha,
                    html_relative_path=html_rel,
                    html_sha256=html_sha,
                    attachments=msg_attachments,
                    record_version="1.0",
                    created_at=sent_at,
                    updated_at=sent_at,
                    related_refs=rel_refs,
                )
            )
            files.append(
                GeneratedFileRecord(
                    file_id=ids.stable_uuid("APEX_MAIL:FILE", f"eml:{msg_code}"),
                    source_system_code="APEX_MAIL",
                    tenant_id=world.config.tenant_id,
                    scenario_id=bp.scenario_id,
                    file_name=eml_path.name,
                    relative_path=eml_rel,
                    file_format="EML",
                    mime_type="message/rfc822",
                    size_bytes=eml_size,
                    sha256=eml_sha,
                    record_version="1.0",
                    created_at=sent_at,
                    related_refs=rel_refs,
                )
            )
            files.append(
                GeneratedFileRecord(
                    file_id=ids.stable_uuid("APEX_MAIL:FILE", f"html:{msg_code}"),
                    source_system_code="APEX_MAIL",
                    tenant_id=world.config.tenant_id,
                    scenario_id=bp.scenario_id,
                    file_name=html_path.name,
                    relative_path=html_rel,
                    file_format="HTML",
                    mime_type="text/html",
                    size_bytes=html_size,
                    sha256=html_sha,
                    record_version="1.0",
                    created_at=sent_at,
                    related_refs=rel_refs,
                )
            )
            msg_ids.append(msg_code)
            rfc_chain.append(rfc_id)

        threads.append(
            MailThreadRecord(
                source_record_id=ids.stable_uuid("APEX_MAIL:THREAD", bp.thread_id),
                source_system_code="APEX_MAIL",
                tenant_id=world.config.tenant_id,
                scenario_id=bp.scenario_id,
                thread_id=bp.thread_id,
                subject=bp.subject,
                topic_category=bp.topic_category,
                supplier_code=bp.supplier_code,
                contract_number=bp.contract_number,
                po_number=bp.po_number,
                invoice_number=bp.invoice_number,
                message_ids=msg_ids,
                supplier_responded=bp.supplier_responded,
                last_message_at=last_sent_at,
                record_version="1.0",
                created_at=messages[-len(msg_ids)].sent_at if msg_ids else ids.timestamp(0),
                updated_at=last_sent_at,
                related_refs={"supplier_code": bp.supplier_code, "po_number": bp.po_number, "invoice_number": bp.invoice_number},
            )
        )

    for fname, payload in [
        ("threads.json", [t.to_dict() for t in threads]),
        ("messages.json", [m.to_dict() for m in messages]),
        ("attachments.json", [a.to_dict() for a in all_attachments]),
    ]:
        p = rec_dir / fname
        size, digest = write_json_file(p, payload)
        files.append(
            GeneratedFileRecord(
                file_id=ids.stable_uuid("APEX_MAIL:FILE", f"records/{fname}"),
                source_system_code="APEX_MAIL",
                tenant_id=world.config.tenant_id,
                scenario_id="SCN-ALL",
                file_name=fname,
                relative_path=p.relative_to(output_root).as_posix(),
                file_format="JSON",
                mime_type="application/json",
                size_bytes=size,
                sha256=digest,
                record_version="1.0",
                created_at=ids.timestamp(0),
            )
        )

    return {
        "source_system_code": "APEX_MAIL",
        "record_counts": {
            "threads": len(threads),
            "messages": len(messages),
            "attachments": len(all_attachments),
        },
        "files": files,
    }
