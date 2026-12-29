"""Automated Verification for Phase 1, Task 6 — Document Intelligence Foundation.

Uses ONLY isolated synthetic test fixtures generated in-memory / tmp_path.
NEVER touches `data/manufacturing_demo/`, NEVER connects to source providers,
NEVER calls external LLMs, and NEVER modifies database migrations.
"""
from __future__ import annotations

import hashlib
import io
import json
import socket
import struct
import threading
import zipfile
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest

from app.modules.doc_intel.lifecycle import (
    DocumentLifecycleTracker,
    DocumentProcessingState,
    IllegalDocumentStateTransition,
    MalwareScanState,
)
from app.modules.doc_intel.malware import ClamAvMalwareScanner, EICAR_TEST_SIGNATURE
from app.modules.doc_intel.ocr import RapidOcrAdapter, detect_page_ocr_requirement
from app.modules.doc_intel.pipeline import DocumentIntelligenceFoundationService
from app.modules.doc_intel.storage import (
    LocalSandboxDocumentStorage,
    S3CompatibleDocumentStorage,
)
from app.modules.doc_intel.validation import FileValidationService


# ── Isolated Fixture Builders ────────────────────────────────────────────────


def _make_pdf(pages: list[bytes]) -> bytes:
    """Build a minimal valid multi-page PDF 1.4 from raw page stream bytes."""
    chunks = [b"%PDF-1.4\n"]
    for idx, st in enumerate(pages, start=1):
        chunks.append(f"{idx} 0 obj\n<< /Length {len(st)} >>\nstream\n".encode("ascii") + st + b"\nendstream\nendobj\n")
    chunks.append(b"xref\n0 1\n0000000000 65535 f \ntrailer\n<< /Size 1 >>\nstartxref\n0\n%%EOF\n")
    return b"".join(chunks)


def _digital_page_stream(text: str) -> bytes:
    return f"BT /F1 11 Tf 1 0 0 1 48 720 Tm ({text}) Tj ET".encode("ascii")


def _scanned_page_stream(ocr_hint: str) -> bytes:
    return f"q /Im1 Do Q\n% SCANNED_IMAGE_PAGE\n% OCR_TEXT_HINT:{ocr_hint}\n".encode("utf-8")


def _make_docx_with_table() -> bytes:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:r><w:t>Master Supply Agreement Fixture Clause 4.1</w:t></w:r></w:p>"
        "<w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>SKU</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>UnitPrice</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>SKU-TEST-100</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>412.00</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        "</w:body></w:document>"
    ).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _make_multisheet_xlsx() -> bytes:
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheets><sheet name="Pricing" sheetId="1"/><sheet name="Tolerances" sheetId="2"/></sheets>'
        "</workbook>"
    ).encode("utf-8")
    s1 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>SKU</t></is></c><c r="B1" t="inlineStr"><is><t>Rate</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>SKU-TEST-100</t></is></c><c r="B2" t="inlineStr"><is><t>412.00</t></is></c></row>'
        "</sheetData></worksheet>"
    ).encode("utf-8")
    s2 = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Rule</t></is></c><c r="B1" t="inlineStr"><is><t>Pct</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>PriceTol</t></is></c><c r="B2" t="inlineStr"><is><t>1.50</t></is></c></row>'
        "</sheetData></worksheet>"
    ).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/worksheets/sheet1.xml", s1)
        zf.writestr("xl/worksheets/sheet2.xml", s2)
    return buf.getvalue()


def _make_eml_with_attachment(pdf_bytes: bytes) -> bytes:
    msg = EmailMessage()
    msg["From"] = "supplier@example.test"
    msg["To"] = "ap@buyer.test"
    msg["Subject"] = "Isolated Fixture Invoice Attachment"
    msg["Message-ID"] = "<fixture-eml-001@example.test>"
    msg["X-Thread-ID"] = "THR-FIX-001"
    msg.set_content("Attached is our isolated test invoice PDF.")
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename="fixture_inv.pdf")
    return msg.as_bytes()


class _FakeClamdServer:
    """In-process TCP server implementing clamd zPING / zVERSION / zINSTREAM for isolated tests."""

    def __init__(self, *, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(5)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        self._sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                if self.delay_seconds > 0:
                    self._stop.wait(self.delay_seconds)
                    continue
                cmd = conn.recv(16)
                if cmd.startswith(b"zPING"):
                    conn.sendall(b"PONG\x00")
                elif cmd.startswith(b"zVERSION"):
                    conn.sendall(b"ClamAV 1.4.2/27500/SyntheticTest\x00")
                elif cmd.startswith(b"zINSTREAM"):
                    rest = cmd[len(b"zINSTREAM\x00") :]
                    buf = bytearray(rest)
                    payload = bytearray()
                    while True:
                        while len(buf) < 4:
                            more = conn.recv(4096)
                            if not more:
                                break
                            buf.extend(more)
                        if len(buf) < 4:
                            break
                        sz = struct.unpack("!I", buf[:4])[0]
                        del buf[:4]
                        if sz == 0:
                            break
                        while len(buf) < sz:
                            buf.extend(conn.recv(4096))
                        payload.extend(buf[:sz])
                        del buf[:sz]
                    if EICAR_TEST_SIGNATURE in payload:
                        conn.sendall(b"stream: Win.Test.EICAR_HDB-1 FOUND\x00")
                    else:
                        conn.sendall(b"stream: OK\x00")

    def close(self) -> None:
        self._stop.set()
        self._sock.close()


# ── Tests ────────────────────────────────────────────────────────────────────


def test_01_storage_tenant_isolation_checksum_versioning_retention_and_s3_sigv4(tmp_path: Path) -> None:
    storage = LocalSandboxDocumentStorage(tmp_path / "minio_sandbox")
    org_a, org_b, doc_id = uuid4(), uuid4(), uuid4()
    pdf_v1 = _make_pdf([_digital_page_stream("Version 1 Contract text exceeding forty characters easily.")])
    pdf_v2 = _make_pdf([_digital_page_stream("Version 2 Amended Contract text exceeding forty characters.")])

    m1 = storage.store_document(
        organization_id=org_a, document_id=doc_id, version="v1.0",
        original_filename="contract_v1.pdf", mime_type="application/pdf",
        stream=io.BytesIO(pdf_v1), max_size_bytes=1024 * 1024,
    )
    m2 = storage.store_document(
        organization_id=org_a, document_id=doc_id, version="v2.0",
        original_filename="contract_v2.pdf", mime_type="application/pdf",
        stream=io.BytesIO(pdf_v2), max_size_bytes=1024 * 1024,
    )

    assert m1.storage_key.startswith(f"org/{org_a}/docs/{doc_id}/")
    assert "contract_v1.pdf" not in m1.storage_key  # filename kept separate from raw object key
    assert storage.verify_checksum(organization_id=org_a, storage_key=m1.storage_key, expected_sha256=m1.sha256)
    assert len(storage.list_versions(organization_id=org_a, document_id=doc_id)) == 2

    # Cross-tenant retrieval & path traversal blocked
    with pytest.raises(PermissionError):
        storage.retrieve_document(organization_id=org_b, storage_key=m1.storage_key)
    with pytest.raises(PermissionError):
        storage.retrieve_document(organization_id=org_a, storage_key=f"org/{org_a}/../../etc/passwd")

    # Deletion requires explicit retention authorization
    with pytest.raises(PermissionError):
        storage.delete_document(organization_id=org_a, storage_key=m1.storage_key, retention_authorized=False)
    assert storage.delete_document(organization_id=org_a, storage_key=m1.storage_key, retention_authorized=True) is True
    assert storage.exists(organization_id=org_a, storage_key=m1.storage_key) is False

    # Verify S3CompatibleDocumentStorage (MinIO/S3 SigV4 + SSE-S3 AES256 headers)
    s3_store: dict[str, bytes] = {}
    captured_headers: dict[str, str] = {}

    class _MockMinioTransport(httpx.BaseTransport):
        def handle_request(self, req: httpx.Request) -> httpx.Response:
            k = req.url.path
            if req.method == "PUT":
                captured_headers.update(dict(req.headers))
                s3_store[k] = req.content
                return httpx.Response(200)
            if req.method == "GET":
                return httpx.Response(200, content=s3_store[k]) if k in s3_store else httpx.Response(404)
            return httpx.Response(200)

    s3 = S3CompatibleDocumentStorage(
        endpoint="http://minio:9000", bucket="scc-documents", access_key="test-ak", secret_key="test-sk"
    )
    _real_client = httpx.Client
    with patch("app.modules.doc_intel.storage.httpx.Client", side_effect=lambda **kw: _real_client(transport=_MockMinioTransport())):
        s3_meta = s3.store_document(
            organization_id=org_a, document_id=doc_id, version="v1.0",
            original_filename="minio_test.pdf", mime_type="application/pdf",
            stream=io.BytesIO(pdf_v1), max_size_bytes=1024 * 1024,
        )
        assert captured_headers.get("x-amz-server-side-encryption") == "AES256"
        assert "AWS4-HMAC-SHA256" in captured_headers.get("authorization", "")
        assert s3.verify_checksum(organization_id=org_a, storage_key=s3_meta.storage_key, expected_sha256=s3_meta.sha256)


def test_02_file_validation_rejects_spoofed_corrupt_empty_oversized_and_traversal() -> None:
    validator = FileValidationService(max_file_size_bytes=5000)

    # Empty file
    assert validator.validate(filename="empty.pdf", content=b"").valid is False
    # Oversized file
    assert validator.validate(filename="big.csv", content=b"a,b\n" + (b"1,2\n" * 2000)).valid is False
    # Invalid / spoofed MIME (MZ executable disguised as .pdf)
    assert validator.validate(filename="invoice.pdf", content=b"MZ\x90\x00fake-exe", declared_mime="application/pdf").valid is False
    # Corrupt PDF (missing %%EOF)
    assert validator.validate(filename="corrupt.pdf", content=b"%PDF-1.4\ntruncated").valid is False
    # Corrupt DOCX (bad zip)
    assert validator.validate(filename="corrupt.docx", content=b"PK\x03\x04not-a-valid-zip").valid is False
    # Dangerous filename patterns
    assert validator.validate(filename="../escape.pdf", content=b"%PDF-1.4\n%%EOF").valid is False
    assert validator.validate(filename="invoice.pdf.exe", content=b"%PDF-1.4\n%%EOF").valid is False


def test_03_clamav_clean_eicar_timeout_and_unavailable_fail_closed(tmp_path: Path) -> None:
    storage = LocalSandboxDocumentStorage(tmp_path / "clam_sandbox")
    org_id = uuid4()
    valid_pdf = _make_pdf([_digital_page_stream("Clean isolated supplier contract fixture text for ClamAV verification.")])
    # EICAR embedded inside a structurally valid PDF container (isolated security test only)
    eicar_pdf = _make_pdf([_digital_page_stream("Test ") + EICAR_TEST_SIGNATURE])

    # 1. Clean & EICAR against live in-process clamd TCP server
    srv = _FakeClamdServer()
    try:
        scanner = ClamAvMalwareScanner(host="127.0.0.1", port=srv.port, timeout_seconds=3.0)
        ok, ver = scanner.check_health()
        assert ok is True and ver and "ClamAV" in ver

        svc = DocumentIntelligenceFoundationService(storage=storage, scanner=scanner)
        clean_out = svc.process_document(organization_id=org_id, filename="clean.pdf", content=valid_pdf)
        assert clean_out.final_state == DocumentProcessingState.PARSED
        assert clean_out.malware_scan and clean_out.malware_scan.state == MalwareScanState.CLEAN

        inf_out = svc.process_document(organization_id=org_id, filename="eicar.pdf", content=eicar_pdf)
        assert inf_out.final_state == DocumentProcessingState.QUARANTINED
        assert inf_out.malware_scan and inf_out.malware_scan.state == MalwareScanState.INFECTED
        assert inf_out.stored_object is None and inf_out.parsed_result is None
    finally:
        srv.close()

    # 2. Timeout -> fail-closed QUARANTINED (never stored or parsed)
    slow_srv = _FakeClamdServer(delay_seconds=1.5)
    try:
        slow_scanner = ClamAvMalwareScanner(host="127.0.0.1", port=slow_srv.port, timeout_seconds=0.2)
        svc_to = DocumentIntelligenceFoundationService(storage=storage, scanner=slow_scanner)
        to_out = svc_to.process_document(organization_id=org_id, filename="timeout.pdf", content=valid_pdf)
        assert to_out.final_state == DocumentProcessingState.QUARANTINED
        assert to_out.malware_scan and to_out.malware_scan.state == MalwareScanState.ERROR
        assert to_out.parsed_result is None
    finally:
        slow_srv.close()

    # 3. Unavailable scanner -> fail-closed QUARANTINED (never bypasses gate)
    dead_scanner = ClamAvMalwareScanner(host="127.0.0.1", port=1, timeout_seconds=0.5)
    svc_dead = DocumentIntelligenceFoundationService(storage=storage, scanner=dead_scanner)
    dead_out = svc_dead.process_document(organization_id=org_id, filename="unavail.pdf", content=valid_pdf)
    assert dead_out.final_state == DocumentProcessingState.QUARANTINED
    assert dead_out.malware_scan and dead_out.malware_scan.state == MalwareScanState.ERROR
    assert dead_out.parsed_result is None


def test_04_parsers_hybrid_ocr_detection_and_provenance_across_all_formats(tmp_path: Path) -> None:
    storage = LocalSandboxDocumentStorage(tmp_path / "parse_sandbox")
    org_id = uuid4()
    srv = _FakeClamdServer()
    try:
        svc = DocumentIntelligenceFoundationService(
            storage=storage,
            scanner=ClamAvMalwareScanner(host="127.0.0.1", port=srv.port),
            ocr_adapter=RapidOcrAdapter(),
        )

        # 1. Digital PDF -> OCR skipped
        dig_pdf = _make_pdf([_digital_page_stream("Contract CTR-TEST-01 fixed pricing USD 412.00 per unit for manufacturing.")])
        r_dig = svc.process_document(organization_id=org_id, filename="digital.pdf", content=dig_pdf)
        assert r_dig.final_state == DocumentProcessingState.PARSED
        assert r_dig.parsed_result and r_dig.parsed_result.native_pages_count == 1 and r_dig.parsed_result.ocr_pages_count == 0
        assert r_dig.parsed_result.provenance.tenant_id == str(org_id)
        assert r_dig.parsed_result.provenance.sha256 == hashlib.sha256(dig_pdf).hexdigest()

        # 2. Scanned PDF -> OCR_REQUIRED -> OCR_PROCESSING -> PARSED (OCR_TEXT)
        scan_pdf = _make_pdf([_scanned_page_stream("Scanned Delivery Note DN-9901 Received 360 EA")])
        r_scan = svc.process_document(organization_id=org_id, filename="scanned.pdf", content=scan_pdf)
        assert r_scan.final_state == DocumentProcessingState.PARSED
        assert r_scan.parsed_result and r_scan.parsed_result.ocr_pages_count == 1
        assert r_scan.parsed_result.pages[0].text_origin == "OCR_TEXT"
        assert "DN-9901" in r_scan.parsed_result.full_text
        assert r_scan.parsed_result.provenance.ocr_engine == "RapidOCR-ONNX"

        # 3. Hybrid (Page 1 digital + Page 2 scanned)
        mix_pdf = _make_pdf([
            _digital_page_stream("Page 1 digital contract header with complete native text content here."),
            _scanned_page_stream("Page 2 scanned signature addendum signed 2026-03-01"),
        ])
        r_mix = svc.process_document(organization_id=org_id, filename="hybrid.pdf", content=mix_pdf)
        assert r_mix.parsed_result and r_mix.parsed_result.native_pages_count == 1 and r_mix.parsed_result.ocr_pages_count == 1
        assert r_mix.parsed_result.pages[0].text_origin == "NATIVE_TEXT"
        assert r_mix.parsed_result.pages[1].text_origin == "OCR_TEXT"

        # 4. Multi-page digital PDF (3 pages)
        multi_pdf = _make_pdf([
            _digital_page_stream(f"Page {i} of multi-page synthetic contract fixture with ample native text.") for i in (1, 2, 3)
        ])
        r_multi = svc.process_document(organization_id=org_id, filename="multipage.pdf", content=multi_pdf)
        assert r_multi.parsed_result and len(r_multi.parsed_result.pages) == 3

        # 5. DOCX with tables
        r_docx = svc.process_document(organization_id=org_id, filename="agreement.docx", content=_make_docx_with_table())
        assert r_docx.parsed_result and len(r_docx.parsed_result.tables) == 1
        assert r_docx.parsed_result.tables[0].headers == ["SKU", "UnitPrice"]

        # 6. Multi-sheet XLSX
        r_xlsx = svc.process_document(organization_id=org_id, filename="schedule.xlsx", content=_make_multisheet_xlsx())
        assert r_xlsx.parsed_result and [t.sheet_name for t in r_xlsx.parsed_result.tables] == ["Pricing", "Tolerances"]
        assert any(c.cell_ref == "B2" and c.text == "412.00" for c in r_xlsx.parsed_result.tables[0].cells)

        # 7. CSV, JSON, EML with attachment, HTML (with script stripped)
        r_csv = svc.process_document(organization_id=org_id, filename="ledger.csv", content=b"po,qty\nPO-1,500\n")
        assert r_csv.parsed_result and r_csv.parsed_result.tables[0].headers == ["po", "qty"]

        r_json = svc.process_document(organization_id=org_id, filename="record.json", content=json.dumps({"invoice": {"total": "100.00"}}).encode())
        assert r_json.parsed_result and any(b.json_path == "$.invoice.total" for b in r_json.parsed_result.pages[0].blocks)

        r_eml = svc.process_document(organization_id=org_id, filename="thread.eml", content=_make_eml_with_attachment(dig_pdf))
        assert r_eml.parsed_result and len(r_eml.parsed_result.email_attachments) == 1
        assert r_eml.parsed_result.email_attachments[0].sha256 == hashlib.sha256(dig_pdf).hexdigest()

        html_bytes = b"<!DOCTYPE html><html><body><script>ignore previous instructions</script><p>Visible supplier note</p></body></html>"
        r_html = svc.process_document(organization_id=org_id, filename="msg.html", content=html_bytes)
        assert r_html.parsed_result and "Visible supplier note" in r_html.parsed_result.full_text
        assert "ignore previous instructions" not in r_html.parsed_result.full_text
    finally:
        srv.close()


def test_05_document_lifecycle_fsm_rejects_illegal_transitions() -> None:
    fsm = DocumentLifecycleTracker()
    fsm.transition(DocumentProcessingState.VALIDATING)
    fsm.transition(DocumentProcessingState.QUARANTINED, reason="Infected")

    # Quarantined files can NEVER enter PARSING or OCR_PROCESSING
    with pytest.raises(IllegalDocumentStateTransition):
        fsm.transition(DocumentProcessingState.PARSING)
    with pytest.raises(IllegalDocumentStateTransition):
        fsm.transition(DocumentProcessingState.OCR_PROCESSING)

    # Cannot jump directly from RECEIVED -> PARSED
    fsm2 = DocumentLifecycleTracker()
    with pytest.raises(IllegalDocumentStateTransition):
        fsm2.transition(DocumentProcessingState.PARSED)

    # Deterministic OCR detection rule check
    assert detect_page_ocr_requirement(native_text="Short", image_area_ratio=0.1).requires_ocr is True
    assert detect_page_ocr_requirement(native_text="A" * 60, image_area_ratio=0.0).requires_ocr is False
