"""Deterministic RFC 4180 UTF-8 CSV exporter."""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Sequence

from .checksums import sha256_bytes


def write_csv_file(path: Path, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow(["" if v is None else str(v) for v in row])
    raw = buf.getvalue().encode("utf-8")
    path.write_bytes(raw)
    return len(raw), sha256_bytes(raw)
