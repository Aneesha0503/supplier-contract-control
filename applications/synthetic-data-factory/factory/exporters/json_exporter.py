"""Canonical UTF-8 JSON exporter."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .checksums import sha256_bytes


def write_json_file(path: Path, payload: Any) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    path.write_bytes(raw)
    return len(raw), sha256_bytes(raw)
