"""Builds scenario_manifest.json with full cross-system relationship index and file checksums."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from factory.exporters import write_json_file
from factory.scenarios.manufacturing_world import ManufacturingWorld
from factory.schemas.common import GeneratedFileRecord


def build_and_write_manifest(
    world: ManufacturingWorld,
    source_results: list[dict[str, Any]],
    output_root: Path,
) -> tuple[Path, dict[str, Any]]:
    all_files: list[GeneratedFileRecord] = []
    record_counts_by_source: dict[str, dict[str, int]] = {}
    file_counts_by_source: dict[str, int] = {}
    format_counter: Counter[str] = Counter()

    for res in source_results:
        code = res["source_system_code"]
        record_counts_by_source[code] = res["record_counts"]
        src_files: list[GeneratedFileRecord] = res["files"]
        file_counts_by_source[code] = len(src_files)
        for f in src_files:
            all_files.append(f)
            format_counter[f.file_format] += 1

    manifest: dict[str, Any] = {
        "manifest_version": "1.0",
        "factory_name": "SCC Synthetic Enterprise Data Factory",
        "deterministic_seed": world.config.seed,
        "scale": world.config.scale,
        "tenant_id": world.config.tenant_id,
        "buyer_organization": world.buyer_org,
        "source_systems": ["APEX_ERP", "APEX_DMS", "APEX_QMS", "APEX_MAIL"],
        "record_counts_by_source": record_counts_by_source,
        "file_counts_by_source": file_counts_by_source,
        "file_counts_by_format": dict(sorted(format_counter.items())),
        "total_generated_files": len(all_files),
        "scenarios": [s.to_dict() for s in world.scenarios],
        "files": [f.to_dict() for f in sorted(all_files, key=lambda x: x.relative_path)],
    }

    manifest_path = output_root / "scenario_manifest.json"
    write_json_file(manifest_path, manifest)
    return manifest_path, manifest
