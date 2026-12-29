"""Environment-driven configuration for independent source-system providers.

No secrets or database credentials are hardcoded here; all sensitive values must be
supplied via environment variables or explicit runtime config injection (e.g., in tests).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SourceSettings:
    source_system_code: str  # APEX_ERP | APEX_DMS | APEX_QMS | APEX_MAIL
    service_name: str
    database_url: str
    api_key: str
    allowed_tenants: frozenset[str]
    dataset_root: Path
    files_root: Path
    cors_origins: tuple[str, ...] = ("http://localhost:8100", "http://127.0.0.1:8100")

    def __post_init__(self) -> None:
        if not self.database_url.strip():
            raise ValueError(f"{self.source_system_code}: DATABASE_URL must be configured via environment.")
        if not self.api_key.strip():
            raise ValueError(f"{self.source_system_code}: SOURCE_API_KEY must be configured via environment.")
        if not self.allowed_tenants:
            raise ValueError(f"{self.source_system_code}: ALLOWED_TENANTS must include at least one tenant ID.")

    @classmethod
    def from_env(
        cls,
        *,
        source_system_code: str,
        service_name: str,
        source_subdir: str,
        env_prefix: str,
    ) -> "SourceSettings":
        db_url = os.getenv(f"{env_prefix}_DATABASE_URL") or os.getenv("DATABASE_URL") or ""
        api_key = os.getenv(f"{env_prefix}_API_KEY") or os.getenv("SOURCE_API_KEY") or ""
        tenants_raw = os.getenv(f"{env_prefix}_ALLOWED_TENANTS") or os.getenv("ALLOWED_TENANTS") or "org-helios-mfg-001"
        allowed = frozenset(t.strip() for t in tenants_raw.split(",") if t.strip())
        dataset_root = Path(os.getenv("DATASET_ROOT", "data/manufacturing_demo")).resolve()
        files_root_env = os.getenv(f"{env_prefix}_FILES_ROOT") or os.getenv("FILES_ROOT")
        files_root = Path(files_root_env).resolve() if files_root_env else (dataset_root / source_subdir).resolve()
        cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:8100,http://127.0.0.1:8100")
        cors = tuple(o.strip() for o in cors_raw.split(",") if o.strip())
        return cls(
            source_system_code=source_system_code,
            service_name=service_name,
            database_url=db_url,
            api_key=api_key,
            allowed_tenants=allowed,
            dataset_root=dataset_root,
            files_root=files_root,
            cors_origins=cors,
        )
