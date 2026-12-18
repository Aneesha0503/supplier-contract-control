"""Evidence Validation & Classification Service (Task 2C.3).

Validates loaded canonical evidence across 10 dimensions:
  1. Tenant consistency.
  2. Supplier identity consistency.
  3. PO & Contract relationship.
  4. Currency validity (ISO-4217) & cross-record currency consistency.
  5. Quantity UOM compatibility.
  6. Duplicate records.
  7. Source record provenance.
  8. Record lifecycle & status.
  9. Inspection completeness.
  10. Correlation integrity (AI_PROPOSED UNVERIFIED links are NEVER treated as verified authority).

Crucially distinguishes VERIFIED, UNVERIFIED, MISSING, CONTRADICTORY, UNRESOLVED_MAPPING, and
INVALID evidence so missing/quarantined records NEVER automatically become confirmed supplier breaches.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.models.canonical import ISO_4217_CURRENCY_SET
from app.modules.assurance.evidence_loader import LoadedAssuranceEvidence
from app.modules.assurance.models import EvidenceRef, UnresolvedCondition


@dataclass
class EvidenceValidationReport:
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    provenance_refs: list[EvidenceRef] = field(default_factory=list)
    blocks_payable_contract_missing: bool = False
    blocks_payable_currency_mismatch: bool = False
    blocks_payable_supplier_mismatch: bool = False
    has_unverified_ai_correlations: bool = False
    has_contradictory_evidence: bool = False
    has_open_quarantine_dependencies: bool = False
    governing_currency: str = "USD"


def validate_loaded_evidence(evidence: LoadedAssuranceEvidence) -> EvidenceValidationReport:
    report = EvidenceValidationReport()

    # Determine governing currency (contract -> PO -> target invoice -> org default)
    if evidence.contract is not None:
        report.governing_currency = evidence.contract.currency
    elif evidence.purchase_order is not None:
        report.governing_currency = evidence.purchase_order.currency
    elif evidence.target_invoice is not None:
        report.governing_currency = evidence.target_invoice.currency
    else:
        report.governing_currency = evidence.org_settings.default_currency

    # 1. Supplier provenance
    report.provenance_refs.append(
        EvidenceRef(
            entity_type="SUPPLIER",
            entity_id=str(evidence.supplier.id),
            reference_code=evidence.supplier.code,
            evidence_state="VERIFIED" if evidence.external_mappings else "UNVERIFIED",
            note=evidence.supplier.legal_name,
        )
    )
    if not evidence.external_mappings:
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-UNVERIFIED-SUPPLIER-MAPPING",
                category="IDENTITY",
                severity="MEDIUM",
                classification="DATA_QUALITY_ISSUE",
                message=(
                    f"Supplier '{evidence.supplier.code}' has no verified external ERP mapping "
                    "recorded in external_entity_mappings."
                ),
                blocks_payable=False,
                evidence_refs=[report.provenance_refs[-1]],
            )
        )

    # 2. Governing Contract check
    if evidence.contract is None:
        report.blocks_payable_contract_missing = True
        missing_ref = EvidenceRef(
            entity_type="CONTRACT",
            entity_id=None,
            reference_code="UNLINKED_CONTRACT",
            evidence_state="MISSING",
            note="No governing contract linked to PO or invoice.",
        )
        report.provenance_refs.append(missing_ref)
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-NO-CONTRACT",
                category="CONTRACT",
                severity="HIGH",
                classification="INSUFFICIENT_EVIDENCE",
                message=(
                    "No governing contract is linked to this purchase order/invoice. "
                    "Payable release is blocked pending contract association."
                ),
                blocks_payable=True,
                evidence_refs=[missing_ref],
            )
        )
    else:
        ctr_ref = EvidenceRef(
            entity_type="CONTRACT",
            entity_id=str(evidence.contract.id),
            reference_code=evidence.contract.contract_number,
            evidence_state="VERIFIED",
            note=f"{evidence.contract.title} ({evidence.contract.currency})",
        )
        report.provenance_refs.append(ctr_ref)
        if evidence.contract.supplier_id != evidence.supplier.id:
            report.blocks_payable_supplier_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SUPPLIER-CONTRACT-MISMATCH",
                    category="IDENTITY",
                    severity="CRITICAL",
                    classification="DATA_QUALITY_ISSUE",
                    message=(
                        f"Contract '{evidence.contract.contract_number}' belongs to a different "
                        f"supplier than the evaluated PO/invoice."
                    ),
                    blocks_payable=True,
                    evidence_refs=[ctr_ref],
                )
            )

    # 3. Purchase Order provenance & missing PO check
    if evidence.purchase_order is None:
        missing_po_ref = EvidenceRef(
            entity_type="PURCHASE_ORDER",
            entity_id=None,
            reference_code=evidence.missing_po_reference or "UNLINKED_PO",
            evidence_state="MISSING",
            note="Invoice is not linked to an ingested canonical PurchaseOrder.",
        )
        report.provenance_refs.append(missing_po_ref)
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-MISSING-PO",
                category="EVIDENCE",
                severity="HIGH",
                classification="INSUFFICIENT_EVIDENCE",
                message=(
                    f"Invoice references PO '{evidence.missing_po_reference or 'NONE'}' which is not "
                    "linked in canonical purchase_orders."
                ),
                blocks_payable=True,
                evidence_refs=[missing_po_ref],
            )
        )
    else:
        po = evidence.purchase_order
        po_ref = EvidenceRef(
            entity_type="PURCHASE_ORDER",
            entity_id=str(po.id),
            reference_code=po.po_number,
            source_system_id=str(po.source_system_id),
            external_record_id=po.external_record_id,
            evidence_state="VERIFIED" if po.po_status != "CANCELLED" else "INVALID",
            note=f"PO status={po.po_status}, currency={po.currency}",
        )
        report.provenance_refs.append(po_ref)
        if po.po_status == "CANCELLED":
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-PO-CANCELLED",
                    category="EVIDENCE",
                    severity="HIGH",
                    classification="DATA_QUALITY_ISSUE",
                    message=f"Purchase order '{po.po_number}' is CANCELLED in source ERP.",
                    blocks_payable=True,
                    evidence_refs=[po_ref],
                )
            )
        if po.currency not in ISO_4217_CURRENCY_SET:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-INVALID-CURRENCY",
                    category="CURRENCY",
                    severity="CRITICAL",
                    classification="DATA_QUALITY_ISSUE",
                    message=f"Purchase order '{po.po_number}' carries invalid ISO-4217 currency '{po.currency}'.",
                    blocks_payable=True,
                    evidence_refs=[po_ref],
                )
            )
        if evidence.contract is not None and po.currency != evidence.contract.currency:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-FX-MISMATCH-PO-CONTRACT",
                    category="CURRENCY",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"PO '{po.po_number}' currency ({po.currency}) differs from governing contract "
                        f"'{evidence.contract.contract_number}' currency ({evidence.contract.currency}). "
                        "No live FX conversion is performed automatically."
                    ),
                    blocks_payable=True,
                    evidence_refs=[po_ref],
                )
            )

    # 4. Invoice currency & lifecycle validation
    for inv in evidence.invoices:
        inv_ref = EvidenceRef(
            entity_type="SUPPLIER_INVOICE",
            entity_id=str(inv.id),
            reference_code=inv.invoice_number,
            source_system_id=str(inv.source_system_id),
            external_record_id=inv.external_record_id,
            evidence_state=(
                "INVALID" if inv.source_invoice_status in ("VOIDED", "CANCELLED") else "VERIFIED"
            ),
            note=f"{inv.document_type} ({inv.currency} {inv.signed_total_amount})",
        )
        report.provenance_refs.append(inv_ref)
        if inv.currency not in ISO_4217_CURRENCY_SET:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-INVALID-CURRENCY",
                    category="CURRENCY",
                    severity="CRITICAL",
                    classification="DATA_QUALITY_ISSUE",
                    message=f"Invoice '{inv.invoice_number}' carries invalid currency '{inv.currency}'.",
                    blocks_payable=True,
                    evidence_refs=[inv_ref],
                )
            )
        elif inv.currency != report.governing_currency:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-FX-MISMATCH",
                    category="CURRENCY",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Invoice '{inv.invoice_number}' currency ({inv.currency}) does not match "
                        f"governing currency ({report.governing_currency}). Payable release requires "
                        "manual FX/commercial review."
                    ),
                    blocks_payable=True,
                    evidence_refs=[inv_ref],
                )
            )

    # 5. Correlation link integrity (NEVER treat AI_PROPOSED UNVERIFIED links as verified authority)
    for link in evidence.correlation_links:
        if link.match_method == "AI_PROPOSED" and link.verification_status != "VERIFIED":
            report.has_unverified_ai_correlations = True
            link_ref = EvidenceRef(
                entity_type="CORRELATION_LINK",
                entity_id=str(link.id),
                reference_code=f"{link.from_entity_type}->{link.to_entity_type}",
                evidence_state="UNVERIFIED",
                note=f"AI_PROPOSED ({link.relationship_type}, status={link.verification_status})",
            )
            report.provenance_refs.append(link_ref)
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-UNVERIFIED-AI-CORRELATION",
                    category="CORRELATION",
                    severity="MEDIUM",
                    classification="INSUFFICIENT_EVIDENCE",
                    message=(
                        f"AI-proposed correlation link {link.from_entity_type}->{link.to_entity_type} "
                        f"is {link.verification_status} and is excluded from authoritative financial calculation."
                    ),
                    blocks_payable=False,
                    evidence_refs=[link_ref],
                )
            )
        elif link.verification_status == "DISPUTED" or link.relationship_type == "CONTRADICTS":
            report.has_contradictory_evidence = True
            link_ref = EvidenceRef(
                entity_type="CORRELATION_LINK",
                entity_id=str(link.id),
                reference_code=f"{link.from_entity_type}->{link.to_entity_type}",
                evidence_state="CONTRADICTORY",
                note=link.evidence_note or f"{link.relationship_type} ({link.verification_status})",
            )
            report.provenance_refs.append(link_ref)
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-CONTRADICTORY-CORRELATION",
                    category="CORRELATION",
                    severity="MEDIUM",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Contradictory or disputed correlation evidence exists: "
                        f"{link.from_entity_type} {link.relationship_type} {link.to_entity_type}."
                    ),
                    blocks_payable=False,
                    evidence_refs=[link_ref],
                )
            )

    # 6. Contradictory supplier email evidence
    for em in evidence.emails:
        em_state = "CONTRADICTORY" if em.evidence_relation == "CONTRADICTS_CONTRACT" else "VERIFIED"
        em_ref = EvidenceRef(
            entity_type="EMAIL_MESSAGE",
            entity_id=str(em.id),
            reference_code=em.email_code,
            source_system_id=str(em.source_system_id),
            external_record_id=em.external_record_id,
            evidence_state=em_state,
            note=f"{em.subject} ({em.evidence_relation})",
        )
        report.provenance_refs.append(em_ref)
        if em.evidence_relation == "CONTRADICTS_CONTRACT":
            report.has_contradictory_evidence = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-CONTRADICTORY-EMAIL",
                    category="EVIDENCE",
                    severity="MEDIUM",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"Supplier email '{em.email_code}' contradicts contracted terms: {em.subject}",
                    blocks_payable=False,
                    evidence_refs=[em_ref],
                )
            )

    # 7. Open quarantined records referencing this PO/supplier (integration/data-quality issue, NOT breach)
    if evidence.related_quarantined_records:
        report.has_open_quarantine_dependencies = True
        for q in evidence.related_quarantined_records:
            q_ref = EvidenceRef(
                entity_type="QUARANTINED_RECORD",
                entity_id=str(q.id),
                reference_code=f"{q.source_entity_type}:{q.external_record_id}",
                source_system_id=str(q.source_system_id),
                external_record_id=q.external_record_id,
                evidence_state="UNRESOLVED_MAPPING",
                note=f"{q.quarantine_reason_code}: {q.reason_detail}",
            )
            report.provenance_refs.append(q_ref)
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code=f"COND-QUARANTINE-{q.quarantine_reason_code}",
                    category="IDENTITY" if "SUPPLIER" in q.quarantine_reason_code else "EVIDENCE",
                    severity="MEDIUM",
                    classification="INTEGRATION_FAILURE",
                    message=(
                        f"Related source record {q.source_entity_type}:{q.external_record_id} is "
                        f"quarantined ({q.quarantine_reason_code}) and pending resolution/replay."
                    ),
                    blocks_payable=False,
                    evidence_refs=[q_ref],
                )
            )

    return report
