"""End-to-end Synthetic Enterprise Data Factory pipeline."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from factory.config import FactoryConfig
from factory.generators import (
    generate_apex_dms,
    generate_apex_erp,
    generate_apex_mail,
    generate_apex_qms,
)
from factory.manifests import build_and_write_manifest
from factory.scenarios import build_manufacturing_world


def run_data_factory(config: FactoryConfig, *, clean_output: bool = True) -> dict[str, Any]:
    """Generate coherent datasets for ApexERP, ApexDMS, ApexQMS, and ApexMail."""
    output_root = Path(config.output_dir)
    if clean_output and output_root.exists():
        shutil.rmtree(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    world = build_manufacturing_world(config)
    source_results = [
        generate_apex_erp(world, output_root),
        generate_apex_dms(world, output_root),
        generate_apex_qms(world, output_root),
        generate_apex_mail(world, output_root),
    ]
    manifest_path, manifest = build_and_write_manifest(world, source_results, output_root)
    return {
        "output_root": str(output_root),
        "manifest_path": str(manifest_path),
        "manifest": manifest,
    }
