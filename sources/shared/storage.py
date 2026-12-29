"""Safe original-file resolution, path-traversal protection, and SHA-256 download responses."""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_safe_file(files_root: Path, relative_subpath: str) -> Path:
    """Resolve `relative_subpath` strictly inside `files_root`, rejecting path traversal."""
    if not relative_subpath or "\x00" in relative_subpath:
        raise HTTPException(status_code=400, detail={"code": "INVALID_FILE_PATH", "message": "Invalid file path."})

    normalized = relative_subpath.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("~") or ":" in normalized:
        raise HTTPException(status_code=400, detail={"code": "PATH_TRAVERSAL_BLOCKED", "message": "Absolute paths are forbidden."})

    parts = [p for p in normalized.split("/") if p]
    if any(p == ".." for p in parts):
        raise HTTPException(status_code=400, detail={"code": "PATH_TRAVERSAL_BLOCKED", "message": "Path traversal is forbidden."})

    root_resolved = files_root.resolve()
    candidate = (root_resolved / normalized).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        raise HTTPException(status_code=403, detail={"code": "PATH_TRAVERSAL_BLOCKED", "message": "Requested file escapes source storage boundary."})

    if not candidate.exists() or not candidate.is_file():
        raise HTTPException(status_code=404, detail={"code": "FILE_NOT_FOUND", "message": "Requested file does not exist in source storage."})

    return candidate


def build_file_download_response(
    *,
    files_root: Path,
    relative_subpath: str,
    file_name: str,
    mime_type: str,
    expected_sha256: str,
) -> FileResponse:
    path = resolve_safe_file(files_root, relative_subpath)
    actual_sha256 = sha256_file(path)
    if expected_sha256 and actual_sha256.lower() != expected_sha256.lower():
        raise HTTPException(
            status_code=500,
            detail={"code": "CHECKSUM_MISMATCH", "message": "Stored file failed SHA-256 integrity verification."},
        )
    return FileResponse(
        path=path,
        media_type=mime_type,
        filename=file_name,
        headers={
            "X-Content-SHA256": actual_sha256,
            "X-Content-Size-Bytes": str(path.stat().st_size),
        },
    )
