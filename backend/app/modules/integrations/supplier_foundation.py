"""Supplier Identity, Field-Level Ownership & Stale-Update Foundation (Task 2D.4.2).

Implements approved architectural decisions:
- D-1: Strict supplier identity quarantine. Normalized names, tax IDs, and DUNS numbers are
       used for candidate discovery ONLY — this module NEVER automatically merges suppliers
       or selects a canonical supplier without an authorized human decision.
- D-2: Preserves the separate `external_entity_mappings` (supplier) and
       `external_master_mappings` (non-supplier) tables.
- D-3: Deterministic stale-update handling: older version / older timestamp / equal timestamp
       with identical payload -> `STALE_UPDATE_IGNORED` (caller marks event `PROCESSED`,
       preserves immutable event, does NOT overwrite canonical supplier, writes audit log).
       Equal timestamp with conflicting payload, or missing/uncertain ordering when prior
       ordering metadata exists -> `REVIEW_REQUIRED` (raises `QuarantineRequiredError`).
- D-5: No unrestricted override (`forceOverride` is intentionally absent).
- D-6: Field-level source ownership. Authoritative ERP fields cannot be overwritten by
       non-authoritative sources. SCC governance fields cannot be overwritten by any external
       source system.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.schemas import ApiException
from app.core.security import CurrentUser
from app.models.canonical import ExternalMasterMapping, IngestionEvent, SourceSystem
from app.models.entities import ExternalEntityMapping, Supplier
from app.modules.integrations.identity import QuarantineRequiredError

# ── D-1: Name & identifier normalization (CANDIDATE DISCOVERY ONLY) ──────────

_LEGAL_SUFFIXES: frozenset[str] = frozenset(
    {
        "inc",
        "incorporated",
        "llc",
        "llp",
        "lp",
        "ltd",
        "limited",
        "corp",
        "corporation",
        "gmbh",
        "ag",
        "sa",
        "sas",
        "bv",
        "nv",
        "plc",
        "co",
        "company",
        "pvt",
        "pty",
        "srl",
        "spa",
        "kg",
    }
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WHITESPACE_RE = re.compile(r"\s+")
_VERSION_NUM_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)$")


def normalize_supplier_name(name: Optional[str]) -> str:
    """Normalize a supplier legal name strictly for candidate discovery (D-1).

    WARNING: This function MUST NEVER be used to establish identity or auto-merge suppliers.
    """
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", name).lower().strip()
    text = _NON_ALNUM_RE.sub(" ", text)
    tokens = [tok for tok in _WHITESPACE_RE.split(text) if tok]
    # Strip trailing legal suffixes only (preserve meaningful middle words like "Co-op")
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def normalize_tax_id(tax_id: Optional[str]) -> Optional[str]:
    """Strip whitespace and punctuation and uppercase a tax ID for candidate comparison."""
    if not tax_id:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]+", "", tax_id).upper()
    return cleaned or None


def normalize_duns_number(duns: Optional[str]) -> Optional[str]:
    """Extract digits from a DUNS number for candidate comparison."""
    if not duns:
        return None
    digits = re.sub(r"\D+", "", duns)
    return digits or None


@dataclass(frozen=True)
class SupplierCandidateMatch:
    supplier_id: UUID
    supplier_code: str
    legal_name: str
    match_reasons: tuple[str, ...]  # e.g. ("TAX_ID", "NORMALIZED_NAME")


@dataclass(frozen=True)
class SupplierCandidateReport:
    candidates: tuple[SupplierCandidateMatch, ...] = ()
    has_identifier_conflict: bool = False  # True if TAX_ID, DUNS, or CODE matched any candidate

    @property
    def has_candidates(self) -> bool:
        return len(self.candidates) > 0

    @property
    def requires_human_review(self) -> bool:
        return self.has_candidates

    def to_validation_errors(self) -> list[dict[str, Any]]:
        return [
            {
                "supplierId": str(c.supplier_id),
                "supplierCode": c.supplier_code,
                "legalName": c.legal_name,
                "matchReasons": list(c.match_reasons),
            }
            for c in self.candidates
        ]


def find_supplier_identity_candidates(
    db: Session,
    *,
    organization_id: UUID,
    legal_name: Optional[str] = None,
    tax_id: Optional[str] = None,
    duns_number: Optional[str] = None,
    code: Optional[str] = None,
    exclude_supplier_id: Optional[UUID] = None,
) -> SupplierCandidateReport:
    """Discover potential matching suppliers within the same organization (D-1).

    Even when all four attributes match (tax_id, duns_number, code, normalized_name),
    returns candidates for human verification only — NEVER merges or resolves identity.
    """
    norm_name = normalize_supplier_name(legal_name)
    norm_tax = normalize_tax_id(tax_id)
    norm_duns = normalize_duns_number(duns_number)
    norm_code = code.strip().upper() if code and code.strip() else None

    if not any((norm_name, norm_tax, norm_duns, norm_code)):
        return SupplierCandidateReport()

    stmt = select(Supplier).where(Supplier.organization_id == organization_id)
    if exclude_supplier_id is not None:
        stmt = stmt.where(Supplier.id != exclude_supplier_id)
    suppliers = db.execute(stmt).scalars().all()

    matches: list[SupplierCandidateMatch] = []
    has_id_conflict = False
    for sup in suppliers:
        reasons: list[str] = []
        if norm_code and sup.code.strip().upper() == norm_code:
            reasons.append("CODE")
            has_id_conflict = True
        if norm_tax and normalize_tax_id(sup.tax_id) == norm_tax:
            reasons.append("TAX_ID")
            has_id_conflict = True
        if norm_duns and normalize_duns_number(sup.duns_number) == norm_duns:
            reasons.append("DUNS")
            has_id_conflict = True
        if norm_name and normalize_supplier_name(sup.legal_name) == norm_name:
            reasons.append("NORMALIZED_NAME")

        if reasons:
            matches.append(
                SupplierCandidateMatch(
                    supplier_id=sup.id,
                    supplier_code=sup.code,
                    legal_name=sup.legal_name,
                    match_reasons=tuple(reasons),
                )
            )

    return SupplierCandidateReport(
        candidates=tuple(matches),
        has_identifier_conflict=has_id_conflict,
    )


# ── D-6: Field-level source ownership (NO unrestricted override — D-5) ───────

# Fields owned by the authoritative external supplier master (e.g., ERP).
# Non-authoritative sources (QMS, Email, DMS, etc.) MUST NOT overwrite these.
AUTHORITATIVE_SUPPLIER_FIELDS: frozenset[str] = frozenset(
    {
        "legal_name",
        "duns_number",
        "tax_id",
        "country",
        "region",
        "headquarters",
        "status",
        "primary_contact",
        "legal_entity_id",
    }
)

# Fields owned exclusively by SCC governance/assurance workflows.
# NO external source system may overwrite these during ingestion.
SCC_GOVERNANCE_SUPPLIER_FIELDS: frozenset[str] = frozenset(
    {
        "risk_level",
        "compliance_score_pct",
        "on_time_delivery_pct",
        "quality_acceptance_pct",
        "notes",
        "account_owner",
        "monitoring_enabled",
        "tier",
        "category",
        "iso_certifications",
        "plants_served",
        "last_audit_date",
        "annual_contracted_spend",
    }
)

# Payload camelCase -> Supplier ORM snake_case field mapping for safe extraction
SUPPLIER_PAYLOAD_FIELD_MAP: dict[str, str] = {
    "legalName": "legal_name",
    "dunsNumber": "duns_number",
    "taxId": "tax_id",
    "country": "country",
    "region": "region",
    "headquarters": "headquarters",
    "status": "status",
    "primaryContact": "primary_contact",
    "legalEntityId": "legal_entity_id",
    "riskLevel": "risk_level",
    "notes": "notes",
    "accountOwner": "account_owner",
    "tier": "tier",
    "category": "category",
}

_STATUS_MAP: dict[str, str] = {
    "ACTIVE": "Active",
    "APPROVED": "Active",
    "UNDER REVIEW": "Under Review",
    "UNDER_REVIEW": "Under Review",
    "PROBATION": "Probation",
    "INACTIVE": "Suspended",
    "SUSPENDED": "Suspended",
    "BLOCKED": "Suspended",
    "DEACTIVATED": "Suspended",
    "TERMINATED": "Suspended",
}


def normalize_supplier_status(raw_status: Optional[str]) -> Optional[str]:
    """Normalize external supplier lifecycle statuses onto SCC canonical status strings."""
    if raw_status is None:
        return None
    cleaned = raw_status.strip().upper()
    if not cleaned:
        return None
    return _STATUS_MAP.get(cleaned, raw_status.strip())


def acquire_advisory_lock(db: Session, scope_key: str) -> None:
    """Acquire a transaction-scoped PostgreSQL advisory lock (`pg_advisory_xact_lock`)."""
    digest = hashlib.sha256(scope_key.encode("utf-8")).digest()
    lock_key = int.from_bytes(digest[:8], byteorder="big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})


def extract_supplier_fields_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract known supplier fields present (and non-None) in an incoming event payload."""
    extracted: dict[str, Any] = {}
    for camel, snake in SUPPLIER_PAYLOAD_FIELD_MAP.items():
        if camel in payload and payload[camel] is not None:
            val = payload[camel]
            if isinstance(val, str):
                val = val.strip()
            if snake == "status" and isinstance(val, str):
                norm = normalize_supplier_status(val)
                if norm is not None:
                    val = norm
                else:
                    continue
            extracted[snake] = val
    return extracted


def is_authoritative_supplier_source(
    source_system: SourceSystem,
    mapping: Optional[ExternalEntityMapping] = None,
) -> bool:
    """Return True if `source_system` is authoritative for supplier master fields (D-6)."""
    if mapping is not None and mapping.is_primary_source and mapping.mapping_status == "ACTIVE":
        return True
    meta = source_system.config_metadata or {}
    authoritative_for = meta.get("authoritativeFor")
    if isinstance(authoritative_for, list):
        return any(str(item).upper() == "SUPPLIER" for item in authoritative_for)
    return source_system.domain_type.upper() == "ERP"


def apply_supplier_field_updates(
    supplier: Supplier,
    *,
    incoming_fields: dict[str, Any],
    source_system: SourceSystem,
    mapping: Optional[ExternalEntityMapping] = None,
) -> tuple[list[str], list[str], list[str]]:
    """Apply permitted incoming field updates under D-6 source ownership rules.

    Returns `(applied_fields, blocked_authoritative_fields, blocked_governance_fields)`.
    No `forceOverride` parameter exists (D-5).
    """
    authoritative = is_authoritative_supplier_source(source_system, mapping)
    applied: list[str] = []
    blocked_auth: list[str] = []
    blocked_gov: list[str] = []

    for field_name, new_val in incoming_fields.items():
        if field_name in SCC_GOVERNANCE_SUPPLIER_FIELDS:
            current_val = getattr(supplier, field_name)
            if current_val != new_val:
                blocked_gov.append(field_name)
            continue

        if field_name in AUTHORITATIVE_SUPPLIER_FIELDS:
            current_val = getattr(supplier, field_name)
            if not authoritative:
                if current_val != new_val:
                    blocked_auth.append(field_name)
                continue
            if current_val != new_val:
                setattr(supplier, field_name, new_val)
                applied.append(field_name)
                if field_name == "legal_name" and isinstance(new_val, str):
                    supplier.normalized_name = normalize_supplier_name(new_val)

    return applied, blocked_auth, blocked_gov


# ── D-3: Deterministic stale-update & ordering comparison ────────────────────


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_source_version(version: Optional[str]) -> Optional[tuple[int, ...]]:
    """Parse a numeric/semver source version (e.g., 'v1', '2.1.0') into an int tuple.

    Returns None if version is empty or not strictly numeric-comparable.
    """
    if not version:
        return None
    m = _VERSION_NUM_RE.match(version.strip())
    if not m:
        return None
    return tuple(int(part) for part in m.group(1).split("."))


def _compare_version_tuples(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    """Compare two version tuples padding shorter with zeros: -1 (a<b), 0 (a==b), 1 (a>b)."""
    max_len = max(len(a), len(b))
    pa = a + (0,) * (max_len - len(a))
    pb = b + (0,) * (max_len - len(b))
    if pa < pb:
        return -1
    if pa > pb:
        return 1
    return 0


@dataclass(frozen=True)
class FreshnessDecision:
    outcome: Literal["APPLY", "STALE_UPDATE_IGNORED", "REVIEW_REQUIRED"]
    reason_code: str
    detail: str
    validation_errors: list[dict[str, Any]] = field(default_factory=list)


def compare_source_freshness(
    *,
    existing_version: Optional[str],
    existing_updated_at: Optional[datetime],
    existing_payload_sha256: Optional[str],
    incoming_version: Optional[str],
    incoming_updated_at: Optional[datetime],
    incoming_payload_sha256: Optional[str],
) -> FreshnessDecision:
    """Compare incoming source event ordering against an existing canonical record (D-3).

    Rules:
    1. If existing record has neither timestamp nor version (initial baseline) -> APPLY.
    2. If both timestamps are present:
       - incoming < existing -> STALE_UPDATE_IGNORED.
       - incoming > existing -> check version if comparable; if incoming version is strictly
         older than existing version -> REVIEW_REQUIRED (conflicting signals), else APPLY.
       - incoming == existing:
         * If comparable versions differ: incoming < existing -> STALE_UPDATE_IGNORED;
           incoming > existing -> APPLY.
         * If payloads have identical SHA-256 -> STALE_UPDATE_IGNORED (no overwrite).
         * Otherwise (conflicting or unverifiable payload) -> REVIEW_REQUIRED.
    3. If either timestamp is missing, fall back to comparable numeric/semver versions:
       - incoming < existing -> STALE_UPDATE_IGNORED.
       - incoming > existing -> APPLY.
       - incoming == existing -> if identical SHA-256 -> STALE_UPDATE_IGNORED, else REVIEW_REQUIRED.
    4. Otherwise (missing or non-comparable ordering metadata while prior metadata exists)
       -> REVIEW_REQUIRED (never silently pick a winner).
    """
    ex_ts = _ensure_utc(existing_updated_at)
    in_ts = _ensure_utc(incoming_updated_at)
    ex_ver_str = existing_version.strip() if existing_version else None
    in_ver_str = incoming_version.strip() if incoming_version else None
    ex_ver = parse_source_version(ex_ver_str)
    in_ver = parse_source_version(in_ver_str)

    same_payload = (
        bool(existing_payload_sha256)
        and bool(incoming_payload_sha256)
        and existing_payload_sha256 == incoming_payload_sha256
    )

    if ex_ts is None and ex_ver_str is None:
        return FreshnessDecision("APPLY", "INITIAL_SYNC", "No prior source ordering metadata recorded.")

    if ex_ts is not None and in_ts is not None:
        if in_ts < ex_ts:
            return FreshnessDecision(
                "STALE_UPDATE_IGNORED",
                "STALE_UPDATE_IGNORED",
                f"Incoming source timestamp {in_ts.isoformat()} is older than existing {ex_ts.isoformat()}.",
            )
        if in_ts > ex_ts:
            if ex_ver is not None and in_ver is not None and _compare_version_tuples(in_ver, ex_ver) < 0:
                return FreshnessDecision(
                    "REVIEW_REQUIRED",
                    "UNCERTAIN_ORDERING",
                    (
                        f"Conflicting ordering signals: incoming timestamp {in_ts.isoformat()} is newer "
                        f"than {ex_ts.isoformat()}, but version '{in_ver_str}' is older than '{ex_ver_str}'."
                    ),
                )
            return FreshnessDecision("APPLY", "NEWER_TIMESTAMP", "Incoming source timestamp is newer.")

        # Equal timestamps
        if ex_ver is not None and in_ver is not None:
            vcmp = _compare_version_tuples(in_ver, ex_ver)
            if vcmp < 0:
                return FreshnessDecision(
                    "STALE_UPDATE_IGNORED",
                    "STALE_UPDATE_IGNORED",
                    f"Equal timestamp {in_ts.isoformat()} with older version '{in_ver_str}' < '{ex_ver_str}'.",
                )
            if vcmp > 0:
                return FreshnessDecision(
                    "APPLY",
                    "NEWER_VERSION",
                    f"Equal timestamp {in_ts.isoformat()} with newer version '{in_ver_str}' > '{ex_ver_str}'.",
                )
        if same_payload:
            return FreshnessDecision(
                "STALE_UPDATE_IGNORED",
                "STALE_UPDATE_IGNORED",
                f"Equal timestamp {in_ts.isoformat()} with identical payload SHA-256.",
            )
        return FreshnessDecision(
            "REVIEW_REQUIRED",
            "EQUAL_TIMESTAMP_CONFLICT",
            (
                f"Equal source timestamp {in_ts.isoformat()} with differing or unverifiable payload "
                "requires human review rather than silently choosing a winner."
            ),
            validation_errors=[
                {
                    "code": "EQUAL_TIMESTAMP_CONFLICT",
                    "existingUpdatedAt": ex_ts.isoformat(),
                    "incomingUpdatedAt": in_ts.isoformat(),
                    "existingPayloadSha256": existing_payload_sha256,
                    "incomingPayloadSha256": incoming_payload_sha256,
                }
            ],
        )

    # At least one timestamp is missing -> rely on comparable versions if both exist
    if ex_ver is not None and in_ver is not None:
        vcmp = _compare_version_tuples(in_ver, ex_ver)
        if vcmp < 0:
            return FreshnessDecision(
                "STALE_UPDATE_IGNORED",
                "STALE_UPDATE_IGNORED",
                f"Incoming source version '{in_ver_str}' is older than existing '{ex_ver_str}'.",
            )
        if vcmp > 0:
            return FreshnessDecision("APPLY", "NEWER_VERSION", "Incoming source version is newer.")
        if same_payload:
            return FreshnessDecision(
                "STALE_UPDATE_IGNORED",
                "STALE_UPDATE_IGNORED",
                f"Equal source version '{in_ver_str}' with identical payload SHA-256.",
            )
        return FreshnessDecision(
            "REVIEW_REQUIRED",
            "EQUAL_TIMESTAMP_CONFLICT",
            f"Equal source version '{in_ver_str}' with conflicting payload requires human review.",
        )

    # Missing or non-comparable ordering metadata while prior metadata exists
    return FreshnessDecision(
        "REVIEW_REQUIRED",
        "UNCERTAIN_ORDERING",
        (
            "Incoming update lacks comparable source timestamp or numeric version while existing "
            "record already carries ordering metadata; human review is required."
        ),
        validation_errors=[
            {
                "code": "UNCERTAIN_ORDERING",
                "existingVersion": ex_ver_str,
                "incomingVersion": in_ver_str,
                "existingUpdatedAt": ex_ts.isoformat() if ex_ts else None,
                "incomingUpdatedAt": in_ts.isoformat() if in_ts else None,
            }
        ],
    )


@dataclass(frozen=True)
class SupplierUpdateResult:
    outcome: Literal["UPDATED", "STALE_UPDATE_IGNORED", "NO_OP"]
    applied_fields: tuple[str, ...] = ()
    blocked_authoritative_fields: tuple[str, ...] = ()
    blocked_governance_fields: tuple[str, ...] = ()
    detail: str = ""


def apply_stale_guarded_supplier_update(
    db: Session,
    *,
    supplier: Supplier,
    event: IngestionEvent,
    source_system: SourceSystem,
    mapping: Optional[ExternalEntityMapping] = None,
    incoming_fields: Optional[dict[str, Any]] = None,
    actor: Optional[CurrentUser] = None,
) -> SupplierUpdateResult:
    """Update a canonical supplier respecting D-3 freshness and D-6 field ownership.

    Raises `QuarantineRequiredError` when ordering is uncertain or timestamps tie with
    conflicting payloads. Never silently overwrites authoritative or stale records.
    """
    fields = (
        incoming_fields
        if incoming_fields is not None
        else extract_supplier_fields_from_payload(event.raw_payload)
    )
    authoritative = is_authoritative_supplier_source(source_system, mapping)

    # Check freshness against supplier's authoritative ordering metadata only when coming from
    # an authoritative source (non-authoritative sources cannot overwrite authoritative fields
    # anyway, so they record blocked fields in provenance without replacing ERP watermarks).
    if authoritative:
        decision = compare_source_freshness(
            existing_version=supplier.external_version,
            existing_updated_at=supplier.source_updated_at,
            existing_payload_sha256=supplier.last_source_payload_sha256,
            incoming_version=event.external_version,
            incoming_updated_at=event.source_occurred_at,
            incoming_payload_sha256=event.payload_sha256,
        )
        if decision.outcome == "REVIEW_REQUIRED":
            raise QuarantineRequiredError(
                decision.reason_code,
                decision.detail,
                validation_errors=decision.validation_errors,
            )
        if decision.outcome == "STALE_UPDATE_IGNORED":
            write_audit_log(
                db,
                organization_id=supplier.organization_id,
                actor=actor,
                module="Suppliers",
                action="SUPPLIER_STALE_UPDATE_IGNORED",
                entity_type="Supplier",
                entity_ref=supplier.code,
                outcome="Ignored",
                details=decision.detail,
                after_state={
                    "processingOutcome": "STALE_UPDATE_IGNORED",
                    "ingestionEventId": str(event.id),
                    "externalEventId": event.external_event_id,
                    "sourceSystemCode": source_system.system_code,
                    "existingVersion": supplier.external_version,
                    "incomingVersion": event.external_version,
                    "existingSourceUpdatedAt": (
                        supplier.source_updated_at.isoformat() if supplier.source_updated_at else None
                    ),
                    "incomingSourceOccurredAt": (
                        event.source_occurred_at.isoformat() if event.source_occurred_at else None
                    ),
                },
            )
            return SupplierUpdateResult(outcome="STALE_UPDATE_IGNORED", detail=decision.detail)

    applied, blocked_auth, blocked_gov = apply_supplier_field_updates(
        supplier,
        incoming_fields=fields,
        source_system=source_system,
        mapping=mapping,
    )
    now = datetime.now(timezone.utc)

    if authoritative:
        if supplier.source_system_id is None:
            supplier.source_system_id = source_system.id
        if supplier.external_record_id is None:
            supplier.external_record_id = event.external_record_id
        supplier.external_version = event.external_version or supplier.external_version
        if event.source_occurred_at is not None:
            supplier.source_updated_at = event.source_occurred_at
        supplier.last_synced_at = now
        supplier.last_source_payload_sha256 = event.payload_sha256
        supplier.sync_status = "SYNCED"
        supplier.updated_at = now

    if applied or blocked_auth or blocked_gov:
        meta = dict(supplier.provenance_metadata or {})
        meta["lastEventId"] = str(event.id)
        meta["lastSourceSystemCode"] = source_system.system_code
        meta["lastCheckedAt"] = now.isoformat()
        if blocked_auth:
            meta["lastBlockedAuthoritativeFields"] = sorted(blocked_auth)
            meta["lastBlockedBySource"] = source_system.system_code
        supplier.provenance_metadata = meta
        supplier.updated_at = now

        write_audit_log(
            db,
            organization_id=supplier.organization_id,
            actor=actor,
            module="Suppliers",
            action="SUPPLIER_SOURCE_UPDATE_APPLIED" if applied else "SUPPLIER_SOURCE_UPDATE_BLOCKED",
            entity_type="Supplier",
            entity_ref=supplier.code,
            outcome="Success" if not blocked_auth else "Partial",
            details=(
                f"Source '{source_system.system_code}' (authoritative={authoritative}) processed "
                f"event {event.external_event_id}: applied={applied}, "
                f"blockedAuthoritative={blocked_auth}, blockedGovernance={blocked_gov}."
            ),
            after_state={
                "appliedFields": applied,
                "blockedAuthoritativeFields": blocked_auth,
                "blockedGovernanceFields": blocked_gov,
                "sourceSystemCode": source_system.system_code,
                "authoritative": authoritative,
                "ingestionEventId": str(event.id),
            },
        )

    db.flush()
    return SupplierUpdateResult(
        outcome="UPDATED" if (applied or authoritative) else "NO_OP",
        applied_fields=tuple(applied),
        blocked_authoritative_fields=tuple(blocked_auth),
        blocked_governance_fields=tuple(blocked_gov),
        detail="Supplier provenance and permitted fields updated.",
    )


# ── Mapping lifecycle & Separation of Duties helpers (Section 6 & 7) ─────────


def assert_mapping_verification_sod(
    mapping: ExternalEntityMapping | ExternalMasterMapping,
    actor: CurrentUser,
) -> None:
    """Prevent self-verification of an identity mapping (Separation of Duties)."""
    created_by = (mapping.raw_metadata or {}).get("createdById")
    if created_by and str(actor.id) == str(created_by):
        raise ApiException(
            status_code=403,
            code="SOD_SELF_VERIFICATION_PROHIBITED",
            message="Separation of duties: the user who created an external mapping cannot verify it.",
        )


def verify_supplier_mapping(
    db: Session,
    *,
    mapping: ExternalEntityMapping,
    actor: CurrentUser,
    note: str = "",
) -> ExternalEntityMapping:
    """Verify an active supplier mapping with SoD enforcement and append-only audit logging."""
    if mapping.mapping_status != "ACTIVE":
        raise ApiException(
            status_code=409,
            code="MAPPING_NOT_ACTIVE",
            message=f"Cannot verify mapping with status '{mapping.mapping_status}'.",
        )
    assert_mapping_verification_sod(mapping, actor)
    now = datetime.now(timezone.utc)
    before = {"verified": mapping.verified, "mappingStatus": mapping.mapping_status}
    mapping.verified = True
    mapping.verified_by_id = actor.id if not actor.is_cross_tenant_admin else None
    mapping.verified_at = now
    mapping.updated_at = now
    write_audit_log(
        db,
        organization_id=mapping.organization_id,
        actor=actor,
        module="Suppliers",
        action="SUPPLIER_MAPPING_VERIFIED",
        entity_type="ExternalEntityMapping",
        entity_ref=f"{mapping.source_system}:{mapping.external_vendor_id}",
        details=note or f"Verified supplier mapping '{mapping.external_vendor_id}'.",
        before_state=before,
        after_state={"verified": True, "verifiedBy": actor.full_name, "verifiedAt": now.isoformat()},
    )
    db.flush()
    return mapping


def deactivate_supplier_mapping(
    db: Session,
    *,
    mapping: ExternalEntityMapping,
    actor: CurrentUser,
    reason: str,
    target_status: Literal["INACTIVE", "DEPRECATED", "MERGED"] = "INACTIVE",
) -> ExternalEntityMapping:
    """Deactivate/deprecate a supplier mapping without deleting historical audit lineage."""
    if not reason or len(reason.strip()) < 3:
        raise ApiException(
            status_code=422,
            code="DEACTIVATION_REASON_REQUIRED",
            message="A deactivation reason (at least 3 characters) is required.",
        )
    now = datetime.now(timezone.utc)
    before = {"mappingStatus": mapping.mapping_status, "isPrimarySource": mapping.is_primary_source}
    mapping.mapping_status = target_status
    mapping.is_primary_source = False
    mapping.deactivated_at = now
    mapping.deactivated_by_id = actor.id if not actor.is_cross_tenant_admin else None
    mapping.deactivation_reason = reason.strip()
    mapping.updated_at = now
    write_audit_log(
        db,
        organization_id=mapping.organization_id,
        actor=actor,
        module="Suppliers",
        action="SUPPLIER_MAPPING_DEACTIVATED",
        entity_type="ExternalEntityMapping",
        entity_ref=f"{mapping.source_system}:{mapping.external_vendor_id}",
        details=f"Transitioned mapping to {target_status}: {reason.strip()}",
        before_state=before,
        after_state={"mappingStatus": target_status, "deactivationReason": reason.strip()},
    )
    db.flush()
    return mapping


def set_primary_supplier_mapping(
    db: Session,
    *,
    mapping: ExternalEntityMapping,
    actor: CurrentUser,
    note: str = "",
) -> ExternalEntityMapping:
    """Promote a verified ACTIVE supplier mapping to primary source for its supplier."""
    if mapping.mapping_status != "ACTIVE":
        raise ApiException(
            status_code=409,
            code="MAPPING_NOT_ACTIVE",
            message=f"Cannot promote mapping with status '{mapping.mapping_status}' to primary source.",
        )
    if mapping.verified is not True:
        raise ApiException(
            status_code=409,
            code="MAPPING_MUST_BE_VERIFIED",
            message="Only a verified ACTIVE mapping may be designated as primary source.",
        )

    acquire_advisory_lock(db, f"{mapping.organization_id}:SUPPLIER_PRIMARY:{mapping.supplier_id}")
    now = datetime.now(timezone.utc)
    demoted_ids: list[str] = []
    siblings = (
        db.execute(
            select(ExternalEntityMapping).where(
                ExternalEntityMapping.organization_id == mapping.organization_id,
                ExternalEntityMapping.supplier_id == mapping.supplier_id,
                ExternalEntityMapping.is_primary_source.is_(True),
                ExternalEntityMapping.id != mapping.id,
            )
        )
        .scalars()
        .all()
    )
    for sib in siblings:
        sib.is_primary_source = False
        sib.updated_at = now
        demoted_ids.append(str(sib.id))
    db.flush()

    before = {"isPrimarySource": mapping.is_primary_source}
    mapping.is_primary_source = True
    mapping.updated_at = now
    write_audit_log(
        db,
        organization_id=mapping.organization_id,
        actor=actor,
        module="Suppliers",
        action="SUPPLIER_MAPPING_PRIMARY_SET",
        entity_type="ExternalEntityMapping",
        entity_ref=f"{mapping.source_system}:{mapping.external_vendor_id}",
        details=note or f"Set '{mapping.external_vendor_id}' as primary supplier source.",
        before_state=before,
        after_state={"isPrimarySource": True, "demotedMappingIds": demoted_ids},
    )
    db.flush()
    return mapping


def _master_target_filter(mapping: ExternalMasterMapping):
    """Return SQLAlchemy predicate matching the exact exclusive-arc target of `mapping`."""
    if mapping.entity_type == "CONTRACT":
        return ExternalMasterMapping.contract_id == mapping.contract_id
    if mapping.entity_type == "PLANT":
        return ExternalMasterMapping.plant_id == mapping.plant_id
    if mapping.entity_type == "LEGAL_ENTITY":
        return ExternalMasterMapping.legal_entity_id == mapping.legal_entity_id
    if mapping.entity_type == "MATERIAL_SKU":
        return ExternalMasterMapping.internal_sku_code == mapping.internal_sku_code
    return ExternalMasterMapping.internal_service_code == mapping.internal_service_code


def apply_master_mapping_lifecycle_action(
    db: Session,
    *,
    mapping: ExternalMasterMapping,
    action: Literal["VERIFY", "DEACTIVATE", "DEPRECATE", "SET_PRIMARY"],
    actor: CurrentUser,
    reason: Optional[str] = None,
    note: Optional[str] = None,
) -> ExternalMasterMapping:
    """Apply lifecycle transition on `ExternalMasterMapping` preserving SoD and exclusive-arc."""
    now = datetime.now(timezone.utc)
    if action == "VERIFY":
        if mapping.mapping_status != "ACTIVE":
            raise ApiException(
                status_code=409,
                code="MAPPING_NOT_ACTIVE",
                message=f"Cannot verify master mapping with status '{mapping.mapping_status}'.",
            )
        assert_mapping_verification_sod(mapping, actor)
        before = {"verified": mapping.verified, "mappingStatus": mapping.mapping_status}
        mapping.verified = True
        mapping.verified_by_id = actor.id if not actor.is_cross_tenant_admin else None
        mapping.verified_at = now
        mapping.updated_at = now
        write_audit_log(
            db,
            organization_id=mapping.organization_id,
            actor=actor,
            module="Integrations",
            action="MASTER_MAPPING_VERIFIED",
            entity_type="ExternalMasterMapping",
            entity_ref=f"{mapping.entity_type}:{mapping.external_entity_id}",
            details=note or f"Verified {mapping.entity_type} mapping '{mapping.external_entity_id}'.",
            before_state=before,
            after_state={"verified": True, "verifiedBy": actor.full_name},
        )
        db.flush()
        return mapping

    if action in ("DEACTIVATE", "DEPRECATE"):
        if not reason or len(reason.strip()) < 3:
            raise ApiException(
                status_code=422,
                code="DEACTIVATION_REASON_REQUIRED",
                message="A deactivation reason (at least 3 characters) is required.",
            )
        target_status = "DEPRECATED" if action == "DEPRECATE" else "INACTIVE"
        before = {"mappingStatus": mapping.mapping_status, "isPrimarySource": mapping.is_primary_source}
        mapping.mapping_status = target_status
        mapping.is_primary_source = False
        mapping.deactivated_at = now
        mapping.deactivated_by_id = actor.id if not actor.is_cross_tenant_admin else None
        mapping.deactivation_reason = reason.strip()
        mapping.updated_at = now
        write_audit_log(
            db,
            organization_id=mapping.organization_id,
            actor=actor,
            module="Integrations",
            action="MASTER_MAPPING_DEACTIVATED",
            entity_type="ExternalMasterMapping",
            entity_ref=f"{mapping.entity_type}:{mapping.external_entity_id}",
            details=f"Transitioned {mapping.entity_type} mapping to {target_status}: {reason.strip()}",
            before_state=before,
            after_state={"mappingStatus": target_status, "deactivationReason": reason.strip()},
        )
        db.flush()
        return mapping

    # SET_PRIMARY
    if mapping.mapping_status != "ACTIVE" or mapping.verified is not True:
        raise ApiException(
            status_code=409,
            code="MAPPING_MUST_BE_VERIFIED",
            message="Only a verified ACTIVE master mapping may be designated as primary source.",
        )
    acquire_advisory_lock(
        db, f"{mapping.organization_id}:MASTER_PRIMARY:{mapping.entity_type}:{mapping.external_entity_id}"
    )
    siblings = (
        db.execute(
            select(ExternalMasterMapping).where(
                ExternalMasterMapping.organization_id == mapping.organization_id,
                ExternalMasterMapping.entity_type == mapping.entity_type,
                _master_target_filter(mapping),
                ExternalMasterMapping.is_primary_source.is_(True),
                ExternalMasterMapping.id != mapping.id,
            )
        )
        .scalars()
        .all()
    )
    demoted_ids: list[str] = []
    for sib in siblings:
        sib.is_primary_source = False
        sib.updated_at = now
        demoted_ids.append(str(sib.id))
    before = {"isPrimarySource": mapping.is_primary_source}
    mapping.is_primary_source = True
    mapping.updated_at = now
    write_audit_log(
        db,
        organization_id=mapping.organization_id,
        actor=actor,
        module="Integrations",
        action="MASTER_MAPPING_PRIMARY_SET",
        entity_type="ExternalMasterMapping",
        entity_ref=f"{mapping.entity_type}:{mapping.external_entity_id}",
        details=note or f"Set {mapping.entity_type} mapping '{mapping.external_entity_id}' as primary.",
        before_state=before,
        after_state={"isPrimarySource": True, "demotedMappingIds": demoted_ids},
    )
    db.flush()
    return mapping
