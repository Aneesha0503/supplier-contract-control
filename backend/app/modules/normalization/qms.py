"""ApexQMS Structured Normalizers (Phase 1, Task 9).

Covers all 6 ApexQMS canonical entity families:
  1. QUALITY_INSPECTION -> quality_inspections
  2. INSPECTION_LINE -> quality_inspection_lines (proposed canonical extension)
  3. DEFECT -> quality_defects (proposed canonical extension)
  4. NCR -> non_conformance_reports
  5. CAPA -> capa_records (proposed canonical extension)
  6. QUALITY_CERTIFICATE -> documents + quality_certificates (proposed canonical extension)
"""
from __future__ import annotations

from typing import Any

from app.modules.normalization.base import BaseEntityNormalizer, ReferenceContext
from app.modules.normalization.errors import NormalizationIssue
from app.modules.normalization.registry import NormalizationRegistry
from app.modules.normalization.schemas import (
    CanonicalEntityType,
    CrossSourceReference,
    FieldProvenance,
    SourceProviderCode,
)
from app.modules.normalization.validators import (
    parse_currency_code,
    parse_decimal_money,
    parse_decimal_quantity,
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


class QmsQualityInspectionNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_QMS
    entity_type = CanonicalEntityType.QUALITY_INSPECTION
    target_canonical_table = "quality_inspections"
    known_source_fields = _COMMON_META | {
        "inspection_number",
        "supplier_code",
        "contract_number",
        "po_number",
        "grn_number",
        "plant_code",
        "sku_code",
        "lot_number",
        "inspection_date",
        "inspector_name",
        "inspected_qty",
        "accepted_qty",
        "rejected_qty",
        "uom",
        "disposition",
        "required_spec",
        "measured_spec",
        "certificate_number",
        "notes",
    }

    def _source_record_id_field(self) -> str:
        return "inspection_number"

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
        insp_num, st_in = parse_required_identifier(payload, "inspection_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        insp_date, st_id = parse_iso_date(payload, "inspection_date", issues, required=True)
        insp_qty, st_iq = parse_decimal_quantity(payload, "inspected_qty", issues, required=True)
        acc_qty, st_aq = parse_decimal_quantity(payload, "accepted_qty", issues, required=True)
        rej_qty, st_rq = parse_decimal_quantity(payload, "rejected_qty", issues, required=True)
        orig_u, canon_u, st_u = parse_uom(payload, "uom", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field="grn_number", identifier=payload.get("grn_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CONTRACT", source_field="contract_number", identifier=payload.get("contract_number"))
        )

        self._add_mapping(mappings, "inspection_number", "inspection_number", payload.get("inspection_number"), insp_num, st_in)
        self._add_mapping(mappings, "inspection_date", "inspection_date", payload.get("inspection_date"), insp_date, st_id, "ISO_DATE")
        self._add_mapping(mappings, "inspected_qty", "inspected_qty", payload.get("inspected_qty"), str(insp_qty) if insp_qty is not None else None, st_iq, "DECIMAL")
        self._add_mapping(mappings, "accepted_qty", "accepted_qty", payload.get("accepted_qty"), str(acc_qty) if acc_qty is not None else None, st_aq, "DECIMAL")
        self._add_mapping(mappings, "rejected_qty", "rejected_qty", payload.get("rejected_qty"), str(rej_qty) if rej_qty is not None else None, st_rq, "DECIMAL")
        self._add_mapping(mappings, "uom", "uom", orig_u, canon_u, st_u, "UOM_SYNONYM")

        return {
            "inspection_number": insp_num,
            "supplier_code": sup_code,
            "contract_number": payload.get("contract_number"),
            "po_number": payload.get("po_number"),
            "grn_number": payload.get("grn_number"),
            "plant_code": payload.get("plant_code"),
            "sku_code": payload.get("sku_code"),
            "lot_number": payload.get("lot_number"),
            "inspection_date": insp_date,
            "inspector_name": payload.get("inspector_name"),
            "inspected_qty": str(insp_qty) if insp_qty is not None else None,
            "accepted_qty": str(acc_qty) if acc_qty is not None else None,
            "rejected_qty": str(rej_qty) if rej_qty is not None else None,
            "source_uom": orig_u,
            "canonical_uom": canon_u,
            "disposition": payload.get("disposition"),
            "required_spec": payload.get("required_spec"),
            "measured_spec": payload.get("measured_spec"),
            "certificate_number": payload.get("certificate_number"),
            "notes": payload.get("notes"),
        }


class QmsInspectionLineNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_QMS
    entity_type = CanonicalEntityType.INSPECTION_LINE
    target_canonical_table = "quality_inspections"
    proposed_canonical_extension = "quality_inspection_lines"
    known_source_fields = _COMMON_META | {
        "inspection_line_id",
        "inspection_number",
        "line_number",
        "sku_code",
        "characteristic",
        "required_spec",
        "measured_spec",
        "inspected_qty",
        "accepted_qty",
        "rejected_qty",
        "uom",
        "result",
    }

    def _source_record_id_field(self) -> str:
        return "inspection_line_id"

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
        lid, st_lid = parse_required_identifier(payload, "inspection_line_id", issues)
        insp_num, st_in = parse_required_identifier(payload, "inspection_number", issues)
        iq, st_iq = parse_decimal_quantity(payload, "inspected_qty", issues, required=True)
        aq, st_aq = parse_decimal_quantity(payload, "accepted_qty", issues, required=True)
        rq, st_rq = parse_decimal_quantity(payload, "rejected_qty", issues, required=True)
        ou, cu, st_u = parse_uom(payload, "uom", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="QUALITY_INSPECTION", source_field="inspection_number", identifier=insp_num, required=True, issues=issues)
        )

        self._add_mapping(mappings, "source_line_id", "inspection_line_id", payload.get("inspection_line_id"), lid, st_lid)
        self._add_mapping(mappings, "inspected_qty", "inspected_qty", payload.get("inspected_qty"), str(iq) if iq is not None else None, st_iq, "DECIMAL")
        self._add_mapping(mappings, "accepted_qty", "accepted_qty", payload.get("accepted_qty"), str(aq) if aq is not None else None, st_aq, "DECIMAL")
        self._add_mapping(mappings, "rejected_qty", "rejected_qty", payload.get("rejected_qty"), str(rq) if rq is not None else None, st_rq, "DECIMAL")
        self._add_mapping(mappings, "uom", "uom", ou, cu, st_u, "UOM_SYNONYM")

        return {
            "source_line_id": lid,
            "inspection_number": insp_num,
            "line_number": payload.get("line_number"),
            "sku_code": payload.get("sku_code"),
            "characteristic": payload.get("characteristic"),
            "required_spec": payload.get("required_spec"),
            "measured_spec": payload.get("measured_spec"),
            "inspected_qty": str(iq) if iq is not None else None,
            "accepted_qty": str(aq) if aq is not None else None,
            "rejected_qty": str(rq) if rq is not None else None,
            "source_uom": ou,
            "canonical_uom": cu,
            "result": payload.get("result"),
        }


class QmsDefectNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_QMS
    entity_type = CanonicalEntityType.DEFECT
    target_canonical_table = "non_conformance_reports"
    proposed_canonical_extension = "quality_defects"
    known_source_fields = _COMMON_META | {
        "defect_id",
        "inspection_number",
        "ncr_number",
        "supplier_code",
        "po_number",
        "grn_number",
        "sku_code",
        "defect_category",
        "severity",
        "defective_qty",
        "measurement_detail",
    }

    def _source_record_id_field(self) -> str:
        return "defect_id"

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
        def_id, st_did = parse_required_identifier(payload, "defect_id", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        def_qty, st_dq = parse_decimal_quantity(payload, "defective_qty", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="QUALITY_INSPECTION", source_field="inspection_number", identifier=payload.get("inspection_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="NCR", source_field="ncr_number", identifier=payload.get("ncr_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field="grn_number", identifier=payload.get("grn_number"))
        )

        self._add_mapping(mappings, "defect_id", "defect_id", payload.get("defect_id"), def_id, st_did)
        self._add_mapping(mappings, "defective_qty", "defective_qty", payload.get("defective_qty"), str(def_qty) if def_qty is not None else None, st_dq, "DECIMAL")

        return {
            "defect_id": def_id,
            "inspection_number": payload.get("inspection_number"),
            "ncr_number": payload.get("ncr_number"),
            "supplier_code": sup_code,
            "po_number": payload.get("po_number"),
            "grn_number": payload.get("grn_number"),
            "sku_code": payload.get("sku_code"),
            "defect_category": payload.get("defect_category"),
            "severity": payload.get("severity"),
            "defective_qty": str(def_qty) if def_qty is not None else None,
            "measurement_detail": payload.get("measurement_detail"),
        }


class QmsNcrNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_QMS
    entity_type = CanonicalEntityType.NCR
    target_canonical_table = "non_conformance_reports"
    known_source_fields = _COMMON_META | {
        "ncr_number",
        "inspection_number",
        "capa_number",
        "supplier_code",
        "contract_number",
        "po_number",
        "grn_number",
        "plant_code",
        "sku_code",
        "opened_date",
        "severity",
        "status",
        "rejected_qty",
        "estimated_scrap_amount",
        "currency",
        "defect_summary",
    }

    def _source_record_id_field(self) -> str:
        return "ncr_number"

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
        ncr_num, st_nn = parse_required_identifier(payload, "ncr_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        opened, st_od = parse_iso_date(payload, "opened_date", issues, required=True)
        rej_qty, st_rq = parse_decimal_quantity(payload, "rejected_qty", issues, required=True)
        scrap_amt, st_sa = parse_decimal_money(payload, "estimated_scrap_amount", issues, required=False)
        currency, st_cur = parse_currency_code(payload, "currency", issues, required=scrap_amt is not None)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="QUALITY_INSPECTION", source_field="inspection_number", identifier=payload.get("inspection_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field="grn_number", identifier=payload.get("grn_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="CAPA", source_field="capa_number", identifier=payload.get("capa_number"))
        )

        self._add_mapping(mappings, "ncr_number", "ncr_number", payload.get("ncr_number"), ncr_num, st_nn)
        self._add_mapping(mappings, "opened_date", "opened_date", payload.get("opened_date"), opened, st_od, "ISO_DATE")
        self._add_mapping(mappings, "rejected_qty", "rejected_qty", payload.get("rejected_qty"), str(rej_qty) if rej_qty is not None else None, st_rq, "DECIMAL")
        self._add_mapping(mappings, "estimated_scrap_amount", "estimated_scrap_amount", payload.get("estimated_scrap_amount"), str(scrap_amt) if scrap_amt is not None else None, st_sa, "DECIMAL_MONEY")
        self._add_mapping(mappings, "currency", "currency", payload.get("currency"), currency, st_cur, "ISO_4217")

        return {
            "ncr_number": ncr_num,
            "inspection_number": payload.get("inspection_number"),
            "capa_number": payload.get("capa_number"),
            "supplier_code": sup_code,
            "contract_number": payload.get("contract_number"),
            "po_number": payload.get("po_number"),
            "grn_number": payload.get("grn_number"),
            "plant_code": payload.get("plant_code"),
            "sku_code": payload.get("sku_code"),
            "opened_date": opened,
            "severity": payload.get("severity"),
            "status": payload.get("status"),
            "rejected_qty": str(rej_qty) if rej_qty is not None else None,
            "estimated_scrap_amount": str(scrap_amt) if scrap_amt is not None else None,
            "currency": currency,
            "defect_summary": payload.get("defect_summary"),
        }


class QmsCapaNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_QMS
    entity_type = CanonicalEntityType.CAPA
    target_canonical_table = "non_conformance_reports"
    proposed_canonical_extension = "capa_records"
    known_source_fields = _COMMON_META | {
        "capa_number",
        "ncr_number",
        "supplier_code",
        "po_number",
        "owner_name",
        "due_date",
        "status",
        "root_cause_summary",
        "corrective_action_plan",
    }

    def _source_record_id_field(self) -> str:
        return "capa_number"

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
        capa_num, st_cn = parse_required_identifier(payload, "capa_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        due_date, st_dd = parse_iso_date(payload, "due_date", issues, required=False)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="NCR", source_field="ncr_number", identifier=payload.get("ncr_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )

        self._add_mapping(mappings, "capa_number", "capa_number", payload.get("capa_number"), capa_num, st_cn)
        self._add_mapping(mappings, "due_date", "due_date", payload.get("due_date"), due_date, st_dd, "ISO_DATE")

        return {
            "capa_number": capa_num,
            "ncr_number": payload.get("ncr_number"),
            "supplier_code": sup_code,
            "po_number": payload.get("po_number"),
            "owner_name": payload.get("owner_name"),
            "due_date": due_date,
            "status": payload.get("status"),
            "root_cause_summary": payload.get("root_cause_summary"),
            "corrective_action_plan": payload.get("corrective_action_plan"),
        }


class QmsQualityCertificateNormalizer(BaseEntityNormalizer):
    source_system = SourceProviderCode.APEX_QMS
    entity_type = CanonicalEntityType.QUALITY_CERTIFICATE
    target_canonical_table = "documents"
    proposed_canonical_extension = "quality_certificates"
    known_source_fields = _COMMON_META | {
        "certificate_number",
        "certificate_type",
        "supplier_code",
        "po_number",
        "grn_number",
        "inspection_number",
        "sku_code",
        "issued_date",
        "lab_facility",
        "verification_status",
    }

    def _source_record_id_field(self) -> str:
        return "certificate_number"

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
        cert_num, st_cn = parse_required_identifier(payload, "certificate_number", issues)
        sup_code, st_sc = parse_required_identifier(payload, "supplier_code", issues)
        issued_date, st_id = parse_iso_date(payload, "issued_date", issues, required=True)

        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="SUPPLIER", source_field="supplier_code", identifier=sup_code, required=True, issues=issues)
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="PURCHASE_ORDER", source_field="po_number", identifier=payload.get("po_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="GOODS_RECEIPT", source_field="grn_number", identifier=payload.get("grn_number"))
        )
        references.append(
            ref_ctx.resolve(tenant_id=tenant_id, ref_type="QUALITY_INSPECTION", source_field="inspection_number", identifier=payload.get("inspection_number"))
        )

        self._add_mapping(mappings, "certificate_number", "certificate_number", payload.get("certificate_number"), cert_num, st_cn)
        self._add_mapping(mappings, "issued_date", "issued_date", payload.get("issued_date"), issued_date, st_id, "ISO_DATE")

        return {
            "certificate_number": cert_num,
            "certificate_type": payload.get("certificate_type"),
            "supplier_code": sup_code,
            "po_number": payload.get("po_number"),
            "grn_number": payload.get("grn_number"),
            "inspection_number": payload.get("inspection_number"),
            "sku_code": payload.get("sku_code"),
            "issued_date": issued_date,
            "lab_facility": payload.get("lab_facility"),
            "verification_status": payload.get("verification_status"),
        }


def register_qms_normalizers(registry: NormalizationRegistry) -> None:
    for cls in (
        QmsQualityInspectionNormalizer,
        QmsInspectionLineNormalizer,
        QmsDefectNormalizer,
        QmsNcrNormalizer,
        QmsCapaNormalizer,
        QmsQualityCertificateNormalizer,
    ):
        registry.register(cls())
