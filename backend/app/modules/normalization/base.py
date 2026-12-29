"""Base Normalizer Contract & Cross-Source Reference Resolution Context (Phase 1, Task 9)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from app.modules.normalization.errors import (
    IssueSeverity,
    NormalizationErrorCode,
    NormalizationIssue,
)
from app.modules.normalization.provenance import (
    InMemoryIdempotencyLedger,
    compute_deterministic_canonical_id,
    compute_idempotency_key,
    compute_payload_sha256,
    compute_version_fingerprint,
)
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    CrossSourceReference,
    FieldProvenance,
    NormalizationOutcome,
    NormalizationProvenance,
    NormalizedRecordResult,
    SourceProviderCode,
    ValueState,
)
from app.modules.normalization.validators import parse_utc_timestamp

SUPPORTED_SCHEMA_VERSIONS: set[str] = {"1.0", "1.1", "v1", "v1.0"}


@dataclass
class ReferenceContext:
    """Tenant-scoped deterministic identifier directory for cross-source reference resolution.

    Never auto-merges records by name or description similarity.
    Keys are `(tenant_id, ref_type, external_identifier)` -> set of canonical IDs.
    If >1 canonical ID matches, the reference is marked `AMBIGUOUS`.
    """

    _index: dict[tuple[str, str, str], set[str]] = field(default_factory=dict)

    def register(self, *, tenant_id: str, ref_type: str, identifier: str, canonical_id: str) -> None:
        key = (tenant_id, ref_type.upper(), identifier.strip())
        self._index.setdefault(key, set()).add(canonical_id)

    def resolve(
        self,
        *,
        tenant_id: str,
        ref_type: str,
        source_field: str,
        identifier: Optional[str],
        required: bool = False,
        issues: Optional[list[NormalizationIssue]] = None,
    ) -> CrossSourceReference:
        if identifier is None or not str(identifier).strip():
            if required and issues is not None:
                issues.append(
                    NormalizationIssue(
                        code=NormalizationErrorCode.BROKEN_SOURCE_REFERENCE,
                        severity=IssueSeverity.ERROR,
                        field_path=source_field,
                        message=f"Required {ref_type} reference '{source_field}' is missing.",
                        original_value=identifier,
                        value_state=ValueState.MISSING.value,
                    )
                )
            return CrossSourceReference(
                reference_type=ref_type,  # type: ignore[arg-type]
                source_field=source_field,
                source_identifier=None,
                resolution_status="NOT_PROVIDED",
            )

        ident = str(identifier).strip()
        matches = self._index.get((tenant_id, ref_type.upper(), ident), set())
        if len(matches) == 1:
            return CrossSourceReference(
                reference_type=ref_type,  # type: ignore[arg-type]
                source_field=source_field,
                source_identifier=ident,
                resolved_canonical_id=next(iter(matches)),
                resolution_status="RESOLVED",
                resolution_method="EXACT_DETERMINISTIC_ID",
            )
        if len(matches) > 1:
            if issues is not None:
                issues.append(
                    NormalizationIssue(
                        code=NormalizationErrorCode.AMBIGUOUS_IDENTITY_REFERENCE,
                        severity=IssueSeverity.WARNING,
                        field_path=source_field,
                        message=(
                            f"Ambiguous {ref_type} reference '{ident}' matched {len(matches)} canonical records; "
                            "deferred to evidence correlation without auto-merging."
                        ),
                        original_value=ident,
                        value_state=ValueState.AMBIGUOUS.value,
                    )
                )
            return CrossSourceReference(
                reference_type=ref_type,  # type: ignore[arg-type]
                source_field=source_field,
                source_identifier=ident,
                resolution_status="AMBIGUOUS",
                note=f"Matched {len(matches)} canonical IDs; manual/evidence correlation required.",
            )

        if required and issues is not None:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.BROKEN_SOURCE_REFERENCE,
                    severity=IssueSeverity.WARNING,
                    field_path=source_field,
                    message=f"Referenced {ref_type} '{ident}' could not be resolved in tenant '{tenant_id}'.",
                    original_value=ident,
                    value_state=ValueState.AMBIGUOUS.value,
                )
            )
        return CrossSourceReference(
            reference_type=ref_type,  # type: ignore[arg-type]
            source_field=source_field,
            source_identifier=ident,
            resolution_status="UNRESOLVED",
            note="Deferred for downstream evidence correlation or replay.",
        )


class BaseEntityNormalizer(ABC):
    """Abstract base normalizer enforcing deterministic mapping, provenance, and validation."""

    source_system: SourceProviderCode
    entity_type: CanonicalEntityType
    target_canonical_table: str
    proposed_canonical_extension: Optional[str] = None
    normalizer_version: str = "1.0.0"
    supported_schema_versions: set[str] = SUPPORTED_SCHEMA_VERSIONS
    known_source_fields: set[str] = set()

    def _source_record_id_field(self) -> str:
        return "source_record_id"

    def _extract_source_record_id(self, payload: dict[str, Any]) -> Optional[str]:
        for key in (self._source_record_id_field(), "source_record_id"):
            val = payload.get(key)
            if val is not None and str(val).strip():
                return str(val).strip()
        return None

    def _add_mapping(
        self,
        mappings: list[FieldProvenance],
        canonical_field: str,
        source_field: str,
        original_value: Any,
        normalized_value: Any,
        value_state: ValueState = ValueState.PRESENT,
        transformation: str = "DIRECT",
    ) -> None:
        mappings.append(
            FieldProvenance(
                canonical_field=canonical_field,
                source_field=source_field,
                original_value=original_value,
                normalized_value=normalized_value,
                value_state=value_state,
                transformation=transformation,
            )
        )

    @abstractmethod
    def _normalize_body(
        self,
        *,
        payload: dict[str, Any],
        tenant_id: str,
        issues: list[NormalizationIssue],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        ref_ctx: ReferenceContext,
    ) -> dict[str, Any]:
        """Map source fields to canonical dict, recording field provenance, references, and issues."""

    def normalize(
        self,
        payload: dict[str, Any],
        *,
        tenant_id: str,
        schema_version: str = "1.0",
        ref_ctx: Optional[ReferenceContext] = None,
        ledger: Optional[InMemoryIdempotencyLedger] = None,
        require_resolved_references: bool = False,
    ) -> NormalizedRecordResult:
        original_copy = deepcopy(payload) if isinstance(payload, dict) else {"_raw": payload}
        payload_sha = compute_payload_sha256(original_copy)
        now_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        issues: list[NormalizationIssue] = []
        mappings: list[FieldProvenance] = []
        references: list[CrossSourceReference] = []
        ctx = ref_ctx or ReferenceContext()

        raw_record_id = self._extract_source_record_id(original_copy) or ""
        raw_version = str(original_copy.get("record_version") or "1.0").strip()
        updated_utc, src_tz, _ = parse_utc_timestamp(
            original_copy, "updated_at", issues, required=False
        )

        # 1. Schema version gate
        if schema_version not in self.supported_schema_versions:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.UNSUPPORTED_SCHEMA_VERSION,
                    severity=IssueSeverity.ERROR,
                    field_path="schema_version",
                    message=f"Unsupported schema_version '{schema_version}' for {self.entity_type.value}.",
                    original_value=schema_version,
                    value_state=ValueState.INVALID.value,
                )
            )
            return self._build_result(
                outcome=NormalizationOutcome.UNSUPPORTED_SCHEMA,
                tenant_id=tenant_id,
                source_record_id=raw_record_id,
                raw_version=raw_version,
                updated_utc=updated_utc,
                src_tz=src_tz,
                schema_version=schema_version,
                now_utc=now_utc,
                payload_sha=payload_sha,
                canonical_id=None,
                canonical_payload=None,
                original_copy=original_copy,
                mappings=mappings,
                references=references,
                issues=issues,
                unsupported_fields=[],
                change_status="NEW",
            )

        # 2. Tenant & source system boundary validation
        payload_tenant = original_copy.get("tenant_id")
        if payload_tenant is not None and str(payload_tenant).strip() and str(payload_tenant).strip() != tenant_id:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_TENANT_SOURCE,
                    severity=IssueSeverity.ERROR,
                    field_path="tenant_id",
                    message=(
                        f"Payload tenant_id '{payload_tenant}' does not match authorized tenant '{tenant_id}'."
                    ),
                    original_value=payload_tenant,
                    value_state=ValueState.INVALID.value,
                )
            )

        payload_src = original_copy.get("source_system_code")
        if payload_src is not None and str(payload_src).strip() and str(payload_src).strip() != self.source_system.value:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.INVALID_TENANT_SOURCE,
                    severity=IssueSeverity.ERROR,
                    field_path="source_system_code",
                    message=(
                        f"Payload source_system_code '{payload_src}' does not match expected provider "
                        f"'{self.source_system.value}'."
                    ),
                    original_value=payload_src,
                    value_state=ValueState.INVALID.value,
                )
            )

        if not raw_record_id:
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.MISSING_MANDATORY_IDENTIFIER,
                    severity=IssueSeverity.ERROR,
                    field_path=self._source_record_id_field(),
                    message="Source record lacks a mandatory source record identifier.",
                    original_value=None,
                    value_state=ValueState.MISSING.value,
                )
            )

        # 3. Detect unsupported/unmapped fields (reported explicitly, never silently discarded)
        unsupported_fields = sorted(
            k for k in original_copy.keys() if self.known_source_fields and k not in self.known_source_fields
        )

        # 4. Run entity-specific deterministic mapping
        canonical_payload = self._normalize_body(
            payload=original_copy,
            tenant_id=tenant_id,
            issues=issues,
            mappings=mappings,
            references=references,
            ref_ctx=ctx,
        )

        # 5. Deterministic canonical ID, idempotency key & change detection
        canonical_id = (
            compute_deterministic_canonical_id(
                tenant_id=tenant_id,
                source_system=self.source_system,
                entity_type=self.entity_type,
                source_record_id=raw_record_id,
            )
            if raw_record_id
            else None
        )
        idem_key = compute_idempotency_key(
            tenant_id=tenant_id,
            source_system=self.source_system,
            entity_type=self.entity_type,
            source_record_id=raw_record_id or "MISSING",
            source_record_version=raw_version,
            payload_sha256=payload_sha,
        )
        ver_fp = compute_version_fingerprint(
            source_record_version=raw_version,
            source_updated_at=updated_utc,
            payload_sha256=payload_sha,
        )

        has_errors = any(i.severity == IssueSeverity.ERROR for i in issues)
        has_warnings = any(i.severity == IssueSeverity.WARNING for i in issues)
        has_unresolved_or_ambiguous_ref = any(
            r.resolution_status in ("UNRESOLVED", "AMBIGUOUS") for r in references
        )

        change_status: str = "NEW"
        if not has_errors and ledger is not None and raw_record_id:
            change_status = ledger.check_and_record(
                tenant_id=tenant_id,
                source_system=self.source_system,
                entity_type=self.entity_type,
                source_record_id=raw_record_id,
                idempotency_key=idem_key,
                version_fingerprint=ver_fp,
            )

        # 6. Determine explicit outcome
        if has_errors:
            outcome = NormalizationOutcome.REJECTED
            canonical_out = None
        elif change_status == "UNCHANGED_DUPLICATE":
            outcome = NormalizationOutcome.DUPLICATE
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.DUPLICATE_SOURCE_RECORD,
                    severity=IssueSeverity.WARNING,
                    field_path=self._source_record_id_field(),
                    message=(
                        f"Unchanged source record '{raw_record_id}' (version {raw_version}) was already normalized."
                    ),
                    original_value=raw_record_id,
                    value_state=ValueState.PRESENT.value,
                )
            )
            canonical_out = canonical_payload
        elif require_resolved_references and has_unresolved_or_ambiguous_ref:
            outcome = NormalizationOutcome.UNRESOLVED_REFERENCE
            canonical_out = canonical_payload
        elif has_warnings or has_unresolved_or_ambiguous_ref or unsupported_fields:
            outcome = NormalizationOutcome.NORMALIZED_WITH_WARNINGS
            canonical_out = canonical_payload
        else:
            outcome = NormalizationOutcome.NORMALIZED
            canonical_out = canonical_payload

        return self._build_result(
            outcome=outcome,
            tenant_id=tenant_id,
            source_record_id=raw_record_id,
            raw_version=raw_version,
            updated_utc=updated_utc,
            src_tz=src_tz,
            schema_version=schema_version,
            now_utc=now_utc,
            payload_sha=payload_sha,
            canonical_id=canonical_id,
            canonical_payload=canonical_out,
            original_copy=original_copy,
            mappings=mappings,
            references=references,
            issues=issues,
            unsupported_fields=unsupported_fields,
            change_status=change_status,
            idem_key=idem_key,
            ver_fp=ver_fp,
        )

    def _build_result(
        self,
        *,
        outcome: NormalizationOutcome,
        tenant_id: str,
        source_record_id: str,
        raw_version: str,
        updated_utc: Optional[str],
        src_tz: Optional[str],
        schema_version: str,
        now_utc: str,
        payload_sha: str,
        canonical_id: Optional[str],
        canonical_payload: Optional[dict[str, Any]],
        original_copy: dict[str, Any],
        mappings: list[FieldProvenance],
        references: list[CrossSourceReference],
        issues: list[NormalizationIssue],
        unsupported_fields: list[str],
        change_status: str,
        idem_key: Optional[str] = None,
        ver_fp: Optional[str] = None,
    ) -> NormalizedRecordResult:
        prov = NormalizationProvenance(
            tenant_id=tenant_id,
            source_system=self.source_system,
            entity_type=self.entity_type,
            source_record_id=source_record_id,
            source_record_version=raw_version,
            source_updated_at_utc=updated_utc,
            source_timezone=src_tz,
            schema_version=schema_version,
            normalizer_version=self.normalizer_version,
            normalized_at_utc=now_utc,
            original_payload_sha256=payload_sha,
            idempotency_key=idem_key
            or compute_idempotency_key(
                tenant_id=tenant_id,
                source_system=self.source_system,
                entity_type=self.entity_type,
                source_record_id=source_record_id or "MISSING",
                source_record_version=raw_version,
                payload_sha256=payload_sha,
            ),
            record_version_fingerprint=ver_fp
            or compute_version_fingerprint(
                source_record_version=raw_version,
                source_updated_at=updated_utc,
                payload_sha256=payload_sha,
            ),
            target_canonical_table=self.target_canonical_table,
            proposed_canonical_extension=self.proposed_canonical_extension,
            field_mappings=mappings,
        )
        return NormalizedRecordResult(
            outcome=outcome,
            canonical_id=canonical_id,
            entity_type=self.entity_type,
            source_system=self.source_system,
            tenant_id=tenant_id,
            source_record_id=source_record_id,
            canonical_payload=canonical_payload,
            original_payload=original_copy,
            provenance=prov,
            references=references,
            issues=issues,
            unsupported_fields=unsupported_fields,
            change_status=change_status,  # type: ignore[arg-type]
        )
