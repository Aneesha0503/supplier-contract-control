"""Deterministic RFC 5322 (.eml) and HTML email message exporters."""
from __future__ import annotations

import html
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from typing import Optional, Sequence

from .checksums import sha256_bytes


def _render_html_body(
    *,
    subject: str,
    sender_name: str,
    sender_email: str,
    recipient_name: str,
    recipient_email: str,
    cc_emails: Sequence[str],
    sent_at: str,
    thread_id: str,
    scenario_id: str,
    body_text: str,
    attachment_names: Sequence[str],
) -> str:
    escaped_body = "<br/>\n".join(html.escape(line) for line in body_text.splitlines())
    cc_line = f"<div><strong>Cc:</strong> {html.escape(', '.join(cc_emails))}</div>" if cc_emails else ""
    att_block = ""
    if attachment_names:
        items = "".join(f"<li>{html.escape(a)}</li>" for a in attachment_names)
        att_block = f"<hr/><div><strong>Attachments:</strong><ul>{items}</ul></div>"
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8"/>'
        f"<title>{html.escape(subject)}</title>"
        "<style>body{font-family:Arial,sans-serif;color:#1e293b;max-width:760px;margin:24px auto;line-height:1.5;}"
        ".hdr{background:#f8fafc;border:1px solid #cbd5e1;padding:12px 16px;border-radius:6px;margin-bottom:16px;font-size:13px;}"
        "</style></head><body>"
        f'<div class="hdr"><div><strong>Subject:</strong> {html.escape(subject)}</div>'
        f"<div><strong>From:</strong> {html.escape(sender_name)} &lt;{html.escape(sender_email)}&gt;</div>"
        f"<div><strong>To:</strong> {html.escape(recipient_name)} &lt;{html.escape(recipient_email)}&gt;</div>"
        f"{cc_line}"
        f"<div><strong>Date:</strong> {html.escape(sent_at)}</div>"
        f"<div><strong>Thread ID:</strong> {html.escape(thread_id)} | <strong>Scenario:</strong> {html.escape(scenario_id)}</div>"
        "</div>"
        f"<div>{escaped_body}</div>"
        f"{att_block}"
        "</body></html>\n"
    )


def write_email_artifacts(
    *,
    eml_path: Path,
    html_path: Path,
    rfc_message_id: str,
    in_reply_to: Optional[str],
    references: Sequence[str],
    thread_id: str,
    scenario_id: str,
    sender_name: str,
    sender_email: str,
    recipient_name: str,
    recipient_email: str,
    cc_emails: Sequence[str],
    subject: str,
    sent_at: str,
    body_text: str,
    attachments: Sequence[tuple[str, str, bytes]] = (),
) -> tuple[int, str, int, str]:
    """Write deterministic .eml (with MIME attachments) and .html files.

    Returns (eml_size, eml_sha256, html_size, html_sha256).
    """
    eml_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.parent.mkdir(parents=True, exist_ok=True)

    html_doc = _render_html_body(
        subject=subject,
        sender_name=sender_name,
        sender_email=sender_email,
        recipient_name=recipient_name,
        recipient_email=recipient_email,
        cc_emails=cc_emails,
        sent_at=sent_at,
        thread_id=thread_id,
        scenario_id=scenario_id,
        body_text=body_text,
        attachment_names=[a[0] for a in attachments],
    )
    html_bytes = html_doc.encode("utf-8")
    html_path.write_bytes(html_bytes)

    msg = EmailMessage()
    msg["Message-ID"] = rfc_message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = " ".join(references)
    msg["From"] = f"{sender_name} <{sender_email}>"
    msg["To"] = f"{recipient_name} <{recipient_email}>"
    if cc_emails:
        msg["Cc"] = ", ".join(cc_emails)
    msg["Subject"] = subject
    dt = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
    msg["Date"] = format_datetime(dt)
    msg["X-Thread-ID"] = thread_id
    msg["X-Scenario-ID"] = scenario_id
    msg["X-Source-System"] = "APEX_MAIL"

    msg.set_content(body_text, subtype="plain", charset="utf-8")
    msg.add_alternative(html_doc, subtype="html", charset="utf-8")

    # Use deterministic MIME boundaries so repeated runs produce identical SHA-256 checksums
    boundary_seed = sha256_bytes(f"{rfc_message_id}:{thread_id}:{sent_at}".encode("utf-8"))[:16]
    if msg.is_multipart():
        msg.set_boundary(f"===SCC_ALT_{boundary_seed}===")

    for idx, (att_name, mime_type, att_bytes) in enumerate(attachments):
        maintype, subtype = mime_type.split("/", 1)
        msg.add_attachment(att_bytes, maintype=maintype, subtype=subtype, filename=att_name)
        if msg.is_multipart():
            msg.set_boundary(f"===SCC_MIX_{boundary_seed}_{idx}===")

    eml_bytes = msg.as_bytes()
    eml_path.write_bytes(eml_bytes)
    return len(eml_bytes), sha256_bytes(eml_bytes), len(html_bytes), sha256_bytes(html_bytes)
