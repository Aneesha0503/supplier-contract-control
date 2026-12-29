"""ApexDMS Structured Normalizers (Phase 1, Task 9).

Covers all 5 ApexDMS canonical entity families:
  1. SUPPLIER_CONTRACT -> contracts
  2. CONTRACT_AMENDMENT -> contract_amendments
  3. CONTRACT_VERSION -> contract_versions
  4. SUPPORTING_DOCUMENT -> documents
  5. CONTRACTUAL_OBLIGATION -> obligations (never grants contractual authority during normalization)
"""
from __future__ import annotations

from typing import Any

from app.modules.normalization.base import BaseEntityNormalizer, ReferenceContext
from app.modules.normalization.errors import (
    IssueSeverity,
    NormalizationErrorCode,
    NormalizationIssue,
)
from app.modules.normalization.registry import NormalizationRegistry
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    CrossSourceReference,
    FieldProvenance,
    SourceProviderCode,
    ValueState,
)
from app.modules.normalization.validators import (
    parse_currency_code,
    parse_decimal_money,
    parse_iso_date,
    parse_required_identifier,
    parse_uom,
)

_COMMON_META = {
    "tenant_id",
    "source_system_code",
    "source_record_id",
    "record_version",
    "scenario_id",
    "related_refs",
    "created_at",
    "updated_at",
}


def _normalize_commercial_schedule(
    raw_schedule: Any, issues: list[NormalizationIssue]
) -> list[dict[str, Any]]:
    if raw_schedule is None:
        return []
    if not isinstance(raw_schedule, list):
        issues.append(
            NormalizationIssue(
                code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                severity=IssueSeverity.ERROR,
                field_path="commercial_schedule",
                message="commercial_schedule must be a list.",
                original_value=raw_schedule,
                value_state=ValueState.INVALID.value,
            )
        )
        return []
    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_schedule):
        if not isinstance(item, dict):
            issues.append(
                NormalizationIssue(
                    code=NormalizationErrorCode.MALFORMED_NESTED_RECORD,
                    severity=IssueSeverity.ERROR,
                    field_path=f"commercial_schedule[{idx}]",
                    message="Schedule entry must be an object.",
                    original_value=item,
                    value_state=ValueState.INVALID.value,
                )
            )
            continue
        up, _ = parse_decimal_money(item, "unit_price", issues, required=True, field_path=f"commercial_schedule[{idx}].unit_price")
        ou, cu, _ = parse_uom(item, "uom", issues, required=True, field_path=f"commercial_schedule[{idx}].uom")
        normalized.append(
            {
                "sku_code": item.get("sku_code"),
                "description": item.get("description"),
                "unit_price": str(up) if up is not None else None,
                "source_uom": ou,
                "canonical_uom": cu,
            }
        )
    return normalized


class DmsSupplierContractNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_DMS
    entity_type = CanonicalEntityType.SUPPLIER_CONTRACT
    target_canonical_table = "contracts"
    known_source_fields = _COMMON_META | {
        "contract_number",
        "title",
        "contract_type",
        "supplier_code",
        "supplier_name",
        "plant_code",
        "owner_name",
        "currency",
        "annual_ceiling_amount",
        "effective_from",
        "effective_to",
        "current_version",
        "status",
        "price_tolerance_pct",
        "sla_delivery_grace_days",
        "sla_ld_rate_pct_per_week",
        "commercial_schedule",
    }

    def _source_record_id_field(self) -> str:
        return "contract_number"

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
        ctr_num, st_cn = parse_required_identifier(payload, "contract_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=True)
        ceiling, st_cl = parse_decimal_money(payload, "annual_ceiling_amount", issues, required=False)
        eff_from, st_ef = parse_iso_date(payload, "effective_from", issues, required=True)
        eff_to, st_et = parse_iso_date(payload, "effective_to", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        schedule = _normalize_commercial_schedule(payload.get("commercial_schedule"), issues)

        self._add_mapping(mappings, "contract_number", "contract_number", payload.get("contract_number"), ctr_num, st_cn)
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "annual_ceiling_amount", "annual_ceiling_amount", payload.get("annual_ceiling_amount"), str(ceiling) if ceiling is not None else None, st_cl, "DECIMAL_MONEY")
        self._add_mapping(mappings, "effective_from", "effective_from", payload.get("effective_from"), eff_from, st_ef, "ISO_DATE")
        self._add_mapping(mappings, "effective_to", "effective_to", payload.get("effective_to"), eff_to, st_et, "ISO_DATE")

        return {
            "contract_number": ctr_num,
            "title": payload.get("title"),
            "contract_type": payload.get("contract_type"),
            "supplier_code": sup_code,
            "supplier_name_source": payload.get("supplier_name"),
            "plant_code": payload.get("plant_code"),
            "owner_name": payload.get("owner_name"),
            "currency": currency,
            "annual_ceiling_amount": str(ceiling) if ceiling is not None else None,
            "effective_from": eff_from,
            "effective_to": eff_to,
            "current_version": payload.get("current_version"),
            "source_status": payload.get("status"),
            "price_tolerance_pct": str(payload.get("price_tolerance_pct")) if payload.get("price_tolerance_pct") is not None else None,
            "sla_delivery_grace_days": payload.get("sla_delivery_grace_days"),
            "sla_ld_rate_pct_per_week": str(payload.get("sla_ld_rate_pct_per_week")) if payload.get("sla_ld_rate_pct_per_week") is not None else None,
            "commercial_schedule": schedule,
        }


class DmsContractAmendmentNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_DMS
    entity_type = CanonicalEntityType.CONTRACT_AMENDMENT
    target_canonical_table = "contract_amendments"
    known_source_fields = _COMMON_META | {
        "amendment_number",
        "contract_number",
        "supplier_code",
        "title",
        "amendment_type",
        "prior_version",
        "resulting_version",
        "effective_from",
        "sku_code",
        "prior_unit_price",
        "new_unit_price",
        "currency",
        "signed_by_buyer",
        "signed_by_supplier",
        "status",
        "summary",
    }

    def _source_record_id_field(self) -> str:
        return "amendment_number"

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
        amd_num, st_an = parse_required_identifier(payload, "amendment_number", issues)
        ctr_num, st_cn = parse_required_identifier(payload, "contract_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=True)
        eff_from, st_ef = parse_iso_date(payload, "effective_from", issues, required=False)
        prior_price, st_pp = parse_decimal_money(payload, "prior_unit_price", issues, required=False)
        new_price, st_np = parse_decimal_money(payload, "new_unit_price", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=ctr_num, required=True, issues=issues)
        )

        self._add_mapping(mappings, "amendment_code", "amendment_number", payload.get("amendment_number"), amd_num, st_an)
        self._add_mapping(mappings, "prior_unit_price", "prior_unit_price", payload.get("prior_unit_price"), str(prior_price) if prior_price is not None else None, st_pp, "DECIMAL_MONEY")
        self._add_mapping(mappings, "new_unit_price", "new_unit_price", payload.get("new_unit_price"), str(new_price) if new_price is not None else None, st_np, "DECIMAL_MONEY")
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "effective_from", "effective_from", payload.get("effective_from"), eff_from, st_ef, "ISO_DATE")

        return {
            "amendment_code": amd_num,
            "contract_number": ctr_num,
            "supplier_code": sup_code,
            "title": payload.get("title"),
            "amendment_type": payload.get("amendment_type"),
            "prior_version": payload.get("prior_version"),
            "resulting_version": payload.get("resulting_version"),
            "effective_from": eff_from,
            "sku_code": payload.get("sku_code"),
            "prior_unit_price": str(prior_price) if prior_price is not None else None,
            "new_unit_price": str(new_price) if new_price is not None else None,
            "currency": currency,
            "signed_by_buyer": payload.get("signed_by_buyer"),
            "signed_by_supplier": payload.get("signed_by_supplier"),
            "source_status": payload.get("status"),
            "summary": payload.get("summary"),
        }


class DmsContractVersionNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_DMS
    entity_type = CanonicalEntityType.CONTRACT_VERSION
    target_canonical_table = "contract_versions"
    known_source_fields = _COMMON_META | {
        "version_id",
        "contract_number",
        "supplier_code",
        "sequence_number",
        "version_label",
        "version_status",
        "effective_from",
        "effective_to",
        "executed_document_id",
        "commercial_schedule",
    }

    def _source_record_id_field(self) -> str:
        return "version_id"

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
        ver_id, st_vid = parse_required_identifier(payload, "version_id", issues)
        ctr_num, st_cn = parse_required_identifier(payload, "contract_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        eff_from, st_ef = parse_iso_date(payload, "effective_from", issues, required=True)
        eff_to, st_et = parse_iso_date(payload, "effective_to", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=ctr_num, required=True, issues=issues)
        )
        schedule = _normalize_commercial_schedule(payload.get("commercial_schedule"), issues)

        self._add_mapping(mappings, "source_version_id", "version_id", payload.get("version_id"), ver_id, st_vid)
        self._add_mapping(mappings, "effective_from", "effective_from", payload.get("effective_from"), eff_from, st_ef, "ISO_DATE")
        self._add_mapping(mappings, "effective_to", "effective_to", payload.get("effective_to"), eff_to, st_et, "ISO_DATE")

        return {
            "source_version_id": ver_id,
            "contract_number": ctr_num,
            "supplier_code": sup_code,
            "sequence_number": payload.get("sequence_number"),
            "version_label": payload.get("version_label"),
            "source_version_status": payload.get("version_status"),
            "effective_from": eff_from,
            "effective_to": eff_to,
            "executed_document_id": payload.get("executed_document_id"),
            "commercial_schedule": schedule,
        }


class DmsSupportingDocumentNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_DMS
    entity_type = CanonicalEntityType.SUPPORTING_DOCUMENT
    target_canonical_table = "documents"
    known_source_fields = _COMMON_META | {
        "document_id",
        "title",
        "document_category",
        "file_name",
        "file_format",
        "mime_type",
        "size_bytes",
        "sha256",
        "relative_path",
        "effective_date",
        "owner_name",
        "status",
        "supplier_code",
        "contract_number",
        "po_number",
        "grn_number",
    }

    def _source_record_id_field(self) -> str:
        return "document_id"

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
        doc_id, st_did = parse_required_identifier(payload, "document_id", issues)
        fname, st_fn = parse_required_identifier(payload, "file_name", issues)
        eff_date, st_ed = parse_iso_date(payload, "effective_date", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=payload.get("supplier_code"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=payload.get("contract_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field="grn_number", identifier=payload.get("grn_number"))
        )

        self._add_mapping(mappings, "document_code", "document_id", payload.get("document_id"), doc_id, st_did)
        self._add_mapping(mappings, "file_name", "file_name", payload.get("file_name"), fname, st_fn)
        self._add_mapping(mappings, "effective_date", "effective_date", payload.get("effective_date"), eff_date, st_ed, "ISO_DATE")

        return {
            "document_code": doc_id,
            "title": payload.get("title"),
            "category": payload.get("document_category"),
            "file_name": fname,
            "file_format": payload.get("file_format"),
            "mime_type": payload.get("mime_type"),
            "size_bytes": payload.get("size_bytes"),
            "sha256_digest": payload.get("sha256"),
            "effective_date": eff_date,
            "owner_name": payload.get("owner_name"),
            "source_status": payload.get("status"),
            "supplier_code": payload.get("supplier_code"),
            "contract_number": payload.get("contract_number"),
            "po_number": payload.get("po_number"),
            "grn_number": payload.get("grn_number"),
        }


class DmsContractualObligationNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_DMS
    entity_type = CanonicalEntityType.CONTRACTUAL_OBLIGATION
    target_canonical_table = "obligations"
    known_source_fields = _COMMON_META | {
        "obligation_id",
        "contract_number",
        "contract_version_ref",
        "supplier_code",
        "clause_ref",
        "title",
        "category",
        "threshold",
        "verification_frequency",
        "financial_penalty_rule",
        "effective_date",
        "currency",
        "estimated_exposure",
    }

    def _source_record_id_field(self) -> str:
        return "obligation_id"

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
        ob_id, st_oid = parse_required_identifier(payload, "obligation_id", issues)
        ctr_num, st_cn = parse_required_identifier(payload, "contract_number", issues)
        clause_ref, st_cr = parse_required_identifier(payload, "clause_ref", issues)
        title, st_t = parse_required_identifier(payload, "title", issues)
        eff_date, st_ed = parse_iso_date(payload, "effective_date", issues, required=False)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=False)
        exposure, st_exp = parse_decimal_money(payload, "estimated_exposure", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=ctr_num, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=payload.get("supplier_code"))
        )

        self._add_mapping(mappings, "source_obligation_id", "obligation_id", payload.get("obligation_id"), ob_id, st_oid)
        self._add_mapping(mappings, "clause_ref", "clause_ref", payload.get("clause_ref"), clause_ref, st_cr)
        self._add_mapping(mappings, "title", "title", payload.get("title"), title, st_t)
        self._add_mapping(mappings, "effective_date", "effective_date", payload.get("effective_date"), eff_date, st_ed, "ISO_DATE")
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")
        self._add_mapping(mappings, "estimated_exposure", "estimated_exposure", payload.get("estimated_exposure"), str(exposure) if exposure is not None else None, st_exp, "DECIMAL_MONEY")

        return {
            "source_obligation_id": ob_id,
            "contract_number": ctr_num,
            "contract_version_ref": payload.get("contract_version_ref"),
            "supplier_code": payload.get("supplier_code"),
            "clause_ref": clause_ref,
            "title": title,
            "category": payload.get("category"),
            "threshold": payload.get("threshold"),
            "verification_frequency": payload.get("verification_frequency"),
            "financial_penalty_rule": payload.get("financial_penalty_rule"),
            "effective_date": eff_date,
            "currency": currency,
            "estimated_exposure": str(exposure) if exposure is not None else None,
            # Normalization NEVER grants contractual authority
            "activation_state": "DRAFT_SOURCE_NORMALIZED",
        }


def register_dms_normalizers(registry: NormalizationRegistry) -> None:
    for cls in (
        DmsSupplierContractNormalizer,
        DmsContractAmendmentNormalizer,
        DmsContractVersionNormalizer,
        DmsSupportingDocumentNormalizer,
        DmsContractualObligationNormalizer,
    ):
        registry.register(cls())
