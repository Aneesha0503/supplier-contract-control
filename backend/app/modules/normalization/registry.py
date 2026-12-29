"""Central Normalization Registry & Engine Entrypoint (Phase 1, Task 9)."""
from __future__ import annotations

from typing import Any, Optional

from app.modules.normalization.base import BaseEntityNormalizer, ReferenceContext
from app.modules.normalization.errors import NormalizationError, NormalizationErrorCode
from app.modules.normalization.provenance import InMemoryIdempotencyLedger
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    NormalizedRecordResult,
    SourceProviderCode,
)


class NormalizationRegistry:
    """Registry mapping `(SourceProviderCode, CanonicalEntityType)` -> `BaseEntityNormalizer`."""

    def __init__(self) -> None:
        self._normalizers: dict[tuple[SourceProviderCode, CanonicalEntityType], BaseEntityNormalizer] = {}

    def register(self, normalizer: BaseEntityNormalizer) -> None:
        key = (normalizer.source_system, normalizer.entity_type)
        self._normalizers[key] = normalizer

    def get(
        self, source_system: SourceProviderCode, entity_type: CanonicalEntityType
    ) -> BaseEntityNormalizer:
        key = (source_system, entity_type)
        if key not in self._normalizers:
            raise NormalizationError(
                NormalizationErrorCode.UNSUPPORTED_ENTITY_TYPE,
                f"No normalizer registered for ({source_system.value}, {entity_type.value}).",
            )
        return self._normalizers[key]

    def supported_entities(
        self, source_system: Optional[SourceProviderCode] = None
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for (src, etype), norm in sorted(
            self._normalizers.items(), key=lambda kv: (kv[0][0].value, kv[0][1].value)
        ):
            if source_system is not None and src != source_system:
                continue
            rows.append(
                {
                    "source_system": src.value,
                    "entity_type": etype.value,
                    "normalizer_version": norm.normalizer_version,
                    "supported_schema_versions": sorted(norm.supported_schema_versions),
                    "target_canonical_table": norm.target_canonical_table,
                    "proposed_canonical_extension": norm.proposed_canonical_extension,
                }
            )
        return rows

    def normalize(
        self,
        *,
        source_system: SourceProviderCode,
        entity_type: CanonicalEntityType,
        payload: dict[str, Any],
        tenant_id: str,
        schema_version: str = "1.0",
        ref_ctx: Optional[ReferenceContext] = None,
        ledger: Optional[InMemoryIdempotencyLedger] = None,
        require_resolved_references: bool = False,
    ) -> NormalizedRecordResult:
        normalizer = self.get(source_system, entity_type)
        return normalizer.normalize(
            payload,
            tenant_id=tenant_id,
            schema_version=schema_version,
            ref_ctx=ref_ctx,
            ledger=ledger,
            require_resolved_references=require_resolved_references,
        )


def build_default_normalization_registry() -> NormalizationRegistry:
    from app.modules.normalization.dms import register_dms_normalizers
    from app.modules.normalization.erp import register_erp_normalizers
    from app.modules.normalization.mail import register_mail_normalizers
    from app.modules.normalization.qms import register_qms_normalizers

    registry = NormalizationRegistry()
    register_erp_normalizers(registry)
    register_dms_normalizers(registry)
    register_qms_normalizers(registry)
    register_mail_normalizers(registry)
    return registry
