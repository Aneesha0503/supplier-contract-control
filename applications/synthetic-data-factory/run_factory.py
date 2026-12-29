"""CLI entrypoint for the SCC Synthetic Enterprise Data Factory."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from factory.config import DEFAULT_SEED, DEFAULT_TENANT_ID, FactoryConfig
from factory.pipeline import run_data_factory


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate deterministic synthetic enterprise datasets for ApexERP, ApexDMS, ApexQMS, and ApexMail."
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic integer seed (default: 20260101)")
    parser.add_argument("--scale", type=int, default=1, help="Dataset scale factor >= 1 (default: 1)")
    parser.add_argument("--tenant-id", type=str, default=DEFAULT_TENANT_ID, help="Synthetic tenant/organization ID")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/manufacturing_demo"),
        help="Target output directory (default: data/manufacturing_demo)",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="Do not clean the target output directory before generating",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = FactoryConfig(
        seed=args.seed,
        scale=args.scale,
        tenant_id=args.tenant_id,
        output_dir=args.output_dir,
    )
    result = run_data_factory(cfg, clean_output=not args.no_clean)
    manifest = result["manifest"]
    summary = {
        "output_root": result["output_root"],
        "manifest_path": result["manifest_path"],
        "seed": manifest["deterministic_seed"],
        "scale": manifest["scale"],
        "scenarios": len(manifest["scenarios"]),
        "record_counts_by_source": manifest["record_counts_by_source"],
        "file_counts_by_format": manifest["file_counts_by_format"],
        "total_generated_files": manifest["total_generated_files"],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
