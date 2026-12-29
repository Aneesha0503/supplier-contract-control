"""Dedicated File Validation Service (Phase 1, Task 6).

Never trusts browser-supplied filenames or MIME types. Validates extension, magic bytes,
actual MIME type, file size, empty files, dangerous filename patterns, ZIP decompression
bombs (for OOXML DOCX/XLSX), and structural integrity for all supported SCC formats.
"""
from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

DEFAULT_MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB
MAX_ZIP_ENTRIES = 500
MAX_ZIP_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB
MAX_ZIP_COMPRESSION_RATIO = 100.0

SUPPORTED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".json": "application/json",
    ".eml": "message/rfc822",
    ".html": "text/html",
    ".htm": "text/html",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

DANGEROUS_EXTENSIONS = frozenset({
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".vbs", ".js", ".msi", ".scr", ".com", ".jar", ".php"
})

_DANGEROUS_NAME_RE = re.compile(r"(\.\.|/|\\|\x00|[\x01-\x1f])")


@dataclass(frozen=True)
class FileValidationResult:
    valid: bool
    detected_mime: Optional[str]
    extension: str
    size_bytes: int
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class FileValidationService:
    def __init__(self, *, max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE) -> None:
        self.max_file_size_bytes = max_file_size_bytes

    def validate(
        self,
        *,
        filename: str,
        content: bytes,
        declared_mime: Optional[str] = None,
    ) -> FileValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        if not filename or not filename.strip():
            return FileValidationResult(False, None, "", len(content), ["Filename is empty."])

        if _DANGEROUS_NAME_RE.search(filename):
            errors.append("Filename contains forbidden path traversal or control characters.")

        suffixes = [s.lower() for s in Path(filename).suffixes]
        ext = suffixes[-1] if suffixes else ""
        if any(s in DANGEROUS_EXTENSIONS for s in suffixes):
            errors.append(f"Dangerous executable or script extension detected in '{filename}'.")

        if ext not in SUPPORTED_EXTENSIONS:
            errors.append(f"Unsupported file extension '{ext or '<none>'}'.")

        size_bytes = len(content)
        if size_bytes == 0:
            errors.append("File is empty (0 bytes).")
        elif size_bytes > self.max_file_size_bytes:
            errors.append(
                f"File size ({size_bytes} bytes) exceeds maximum allowed limit ({self.max_file_size_bytes} bytes)."
            )

        if errors:
            return FileValidationResult(False, None, ext, size_bytes, errors, warnings)

        detected_mime = self._detect_and_verify_structure(ext, content, errors)
        if errors:
            return FileValidationResult(False, detected_mime, ext, size_bytes, errors, warnings)

        expected_mime = SUPPORTED_EXTENSIONS[ext]
        if detected_mime != expected_mime:
            errors.append(
                f"MIME/magic-byte mismatch: extension '{ext}' expects '{expected_mime}', "
                f"but file content detected as '{detected_mime or 'unknown'}'."
            )
            return FileValidationResult(False, detected_mime, ext, size_bytes, errors, warnings)

        if declared_mime and declared_mime.split(";")[0].strip().lower() != detected_mime:
            warnings.append(
                f"Client-declared MIME '{declared_mime}' differed from verified MIME '{detected_mime}'; using verified MIME."
            )

        return FileValidationResult(True, detected_mime, ext, size_bytes, [], warnings)

    def _detect_and_verify_structure(self, ext: str, content: bytes, errors: list[str]) -> Optional[str]:
        # Executable magic-byte blocklist (MZ PE, ELF, Mach-O)
        if content.startswith((b"MZ", b"\x7fELF", b"\xfe\xed\xfa\xce", b"\xcf\xfa\xed\xfe")):
            errors.append("Executable binary signature detected.")
            return "application/octet-stream"

        if ext == ".pdf":
            if not content.startswith(b"%PDF-"):
                errors.append("Invalid PDF magic bytes (missing %PDF- header).")
                return "application/octet-stream"
            if b"%%EOF" not in content[-1024:]:
                errors.append("Corrupt PDF: missing %%EOF trailer.")
            return "application/pdf"

        if ext in (".docx", ".xlsx"):
            if not content.startswith(b"PK\x03\x04"):
                errors.append(f"Invalid OOXML ZIP magic bytes for {ext}.")
                return "application/octet-stream"
            return self._validate_ooxml_zip(ext, content, errors)

        if ext == ".png":
            if not content.startswith(b"\x89PNG\r\n\x1a\n"):
                errors.append("Invalid PNG magic bytes.")
                return "application/octet-stream"
            return "image/png"

        if ext in (".jpg", ".jpeg"):
            if not (content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9")):
                errors.append("Invalid or truncated JPEG magic bytes.")
                return "application/octet-stream"
            return "image/jpeg"

        if ext in (".tif", ".tiff"):
            if not content.startswith((b"II*\x00", b"MM\x00*")):
                errors.append("Invalid TIFF magic bytes.")
                return "application/octet-stream"
            return "image/tiff"

        # Text-based formats: must decode as UTF-8 / Latin-1 without NUL bytes
        if b"\x00" in content[:4096]:
            errors.append(f"Binary NUL bytes detected inside text format '{ext}'.")
            return "application/octet-stream"
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"Invalid UTF-8 encoding for '{ext}'.")
            return "application/octet-stream"

        if ext == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"Corrupt JSON document: {exc.msg}.")
            return "application/json"

        if ext == ".csv":
            rows = list(csv.reader(io.StringIO(text)))
            if len(rows) < 1 or not any(cell.strip() for cell in rows[0]):
                errors.append("Corrupt or empty CSV header.")
            return "text/csv"

        if ext == ".eml":
            parsed = email.message_from_bytes(content, policy=email.policy.default)
            if not (parsed.get("From") or parsed.get("Subject") or parsed.get("Message-ID")):
                errors.append("Corrupt EML: missing standard RFC 5322 email headers (From/Subject/Message-ID).")
            return "message/rfc822"

        if ext in (".html", ".htm"):
            lower = text.lower()
            if "<html" not in lower and "<!doctype html" not in lower and "<body" not in lower and "<div" not in lower:
                errors.append("Invalid HTML: no recognizable HTML structure found.")
            return "text/html"

        return None

    def _validate_ooxml_zip(self, ext: str, content: bytes, errors: list[str]) -> str:
        try:
            with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ZIP_ENTRIES:
                    errors.append(f"Archive exceeds maximum entry count ({MAX_ZIP_ENTRIES}).")
                    return "application/zip"

                total_uncompressed = 0
                names: set[str] = set()
                for info in infos:
                    if ".." in info.filename or info.filename.startswith("/"):
                        errors.append(f"Archive contains unsafe member path '{info.filename}'.")
                    total_uncompressed += info.file_size
                    names.add(info.filename)

                if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                    errors.append("Archive exceeds maximum uncompressed size limit (zip-bomb guard).")
                if len(content) > 0 and (total_uncompressed / len(content)) > MAX_ZIP_COMPRESSION_RATIO:
                    errors.append("Archive compression ratio exceeds safe threshold (zip-bomb guard).")

                if ext == ".docx":
                    if "word/document.xml" not in names:
                        errors.append("Corrupt DOCX: missing word/document.xml.")
                    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if ext == ".xlsx":
                    if "xl/workbook.xml" not in names:
                        errors.append("Corrupt XLSX: missing xl/workbook.xml.")
                    return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        except zipfile.BadZipFile:
            errors.append(f"Corrupt OOXML archive for {ext}.")
        return "application/octet-stream"
