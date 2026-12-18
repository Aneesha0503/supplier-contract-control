"""Evidence Validation & Classification for Services Assurance (Task 2D.2b).

Supports explicit evidence states:
  VERIFIED | UNVERIFIED | MISSING | CONTRADICTORY | UNRESOLVED_MAPPING | INVALID

Enforces:
- AI_PROPOSED correlation links NEVER contribute to authoritative calculations.
- Unverified evidence cannot be treated as confirmed service completion.
- Missing parent records (contract, work order) remain unresolved.
- Contradictory emails or disputed correlation links are explicitly surfaced.
- Open quarantined records emit INTEGRATION_FAILURE, never supplier non-compliance.
- Currency mismatches block payable without automatic FX conversion.
- Missing source provenance (missing source_system_id / external_record_id) is surfaced.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.models.canonical import ISO_4217_CURRENCY_SET
from app.modules.assurance.models import UnresolvedCondition
from app.modules.assurance.services.evidence_loader import LoadedServiceEvidence
from app.modules.assurance.services.schemas import ServiceEvidenceItem


@dataclass
class ServiceEvidenceValidationReport:
    unresolved_conditions: list[UnresolvedCondition] = field(default_factory=list)
    evidence_items: list[ServiceEvidenceItem] = field(default_factory=list)
    blocks_payable_contract_missing: bool = False
    blocks_payable_currency_mismatch: bool = False
    blocks_payable_supplier_mismatch: bool = False
    has_missing_work_order: bool = False
    has_unverified_supplier_mapping: bool = False
    has_unverified_ai_correlations: bool = False
    has_contradictory_evidence: bool = False
    has_open_quarantine_dependencies: bool = False
    has_missing_provenance: bool = False
    governing_currency: str = "USD"
    resolved_timezone: str = "UTC"


def validate_service_evidence(evidence: LoadedServiceEvidence) -> ServiceEvidenceValidationReport:
    report = ServiceEvidenceValidationReport()

    # Governing timezone: Plant -> Organization -> UTC
    if evidence.plant is not None and evidence.plant.timezone:
        report.resolved_timezone = evidence.plant.timezone
    elif evidence.organization.default_timezone:
        report.resolved_timezone = evidence.organization.default_timezone
    else:
        report.resolved_timezone = "UTC"

    # Governing currency: Contract -> PO -> Work Order -> SES -> Invoice -> Org default
    if evidence.contract is not None:
        report.governing_currency = evidence.contract.currency
    elif evidence.purchase_order is not None:
        report.governing_currency = evidence.purchase_order.currency
    elif evidence.work_order is not None:
        report.governing_currency = evidence.work_order.currency
    elif evidence.target_entry_sheet is not None:
        report.governing_currency = evidence.target_entry_sheet.currency
    elif evidence.target_invoice is not None:
        report.governing_currency = evidence.target_invoice.currency
    else:
        report.governing_currency = evidence.org_settings.default_currency

    # 1. Supplier & external mapping
    has_mapping = len(evidence.external_mappings) > 0
    sup_item = ServiceEvidenceItem(
        entity_type="SUPPLIER",
        entity_id=str(evidence.supplier.id),
        reference_code=evidence.supplier.code,
        evidence_state="VERIFIED" if has_mapping else "UNRESOLVED_MAPPING",
        evidence_timestamp=evidence.supplier.created_at.isoformat() if evidence.supplier.created_at else None,
        note=evidence.supplier.legal_name,
    )
    report.evidence_items.append(sup_item)
    if not has_mapping:
        report.has_unverified_supplier_mapping = True
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-SVC-UNRESOLVED-SUPPLIER-MAPPING",
                category="IDENTITY",
                severity="MEDIUM",
                classification="DATA_QUALITY_ISSUE",
                message=f"Supplier '{evidence.supplier.code}' has no external mapping in external_entity_mappings.",
                blocks_payable=False,
                evidence_refs=[sup_item.to_evidence_ref()],
            )
        )

    # 2. Governing Contract
    if evidence.contract is None:
        report.blocks_payable_contract_missing = True
        missing_ctr = ServiceEvidenceItem(
            entity_type="CONTRACT",
            entity_id=None,
            reference_code="UNLINKED_CONTRACT",
            evidence_state="MISSING",
            note="No governing contract linked to service record.",
        )
        report.evidence_items.append(missing_ctr)
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-SVC-NO-CONTRACT",
                category="CONTRACT",
                severity="HIGH",
                classification="INSUFFICIENT_EVIDENCE",
                message="No governing contract is linked; payable release is blocked pending contract association.",
                blocks_payable=True,
                evidence_refs=[missing_ctr.to_evidence_ref()],
            )
        )
    else:
        ctr_item = ServiceEvidenceItem(
            entity_type="CONTRACT",
            entity_id=str(evidence.contract.id),
            reference_code=evidence.contract.contract_number,
            evidence_state="VERIFIED" if evidence.contract.status == "Active" else "UNVERIFIED",
            evidence_timestamp=evidence.contract.created_at.isoformat() if evidence.contract.created_at else None,
            note=f"{evidence.contract.title} ({evidence.contract.currency})",
        )
        report.evidence_items.append(ctr_item)
        if evidence.contract.supplier_id != evidence.supplier.id:
            report.blocks_payable_supplier_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-SUPPLIER-CONTRACT-MISMATCH",
                    category="IDENTITY",
                    severity="CRITICAL",
                    classification="DATA_QUALITY_ISSUE",
                    message="Supplier on service record does not match supplier on linked contract.",
                    blocks_payable=True,
                    evidence_refs=[ctr_item.to_evidence_ref()],
                )
            )

    # 3. Work Order presence & provenance
    if evidence.work_order is None:
        report.has_missing_work_order = True
        missing_wo = ServiceEvidenceItem(
            entity_type="SERVICE_WORK_ORDER",
            entity_id=None,
            reference_code="UNLINKED_WORK_ORDER",
            evidence_state="MISSING",
            note="No linked ServiceWorkOrder found for this evaluation scope.",
        )
        report.evidence_items.append(missing_wo)
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-SVC-NO-WORK-ORDER",
                category="EVIDENCE",
                severity="MEDIUM",
                classification="INSUFFICIENT_EVIDENCE",
                message="No linked service work order found; verify whether this is a recurring non-WO retainer.",
                blocks_payable=False,
                evidence_refs=[missing_wo.to_evidence_ref()],
            )
        )
    else:
        wo = evidence.work_order
        wo_state = "VERIFIED" if wo.source_system_id and wo.external_record_id else "UNVERIFIED"
        wo_item = ServiceEvidenceItem(
            entity_type="SERVICE_WORK_ORDER",
            entity_id=str(wo.id),
            reference_code=wo.work_order_number,
            evidence_state=wo_state,
            source_system_id=str(wo.source_system_id) if wo.source_system_id else None,
            external_record_id=wo.external_record_id,
            evidence_timestamp=(wo.actual_completed_at or wo.actual_start_at or wo.created_at).isoformat(),
            note=f"{wo.work_order_type} / {wo.billing_model} ({wo.work_order_status})",
        )
        report.evidence_items.append(wo_item)
        if wo.currency != report.governing_currency:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-WO-CURRENCY-MISMATCH",
                    category="CURRENCY",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"Work order currency {wo.currency} differs from governing currency {report.governing_currency}.",
                    blocks_payable=True,
                    evidence_refs=[wo_item.to_evidence_ref()],
                )
            )

    # 4. Rate cards provenance check
    for rc in evidence.rate_cards:
        has_prov = bool(rc.source_system_id and rc.external_record_id) or rc.verified_by_id is not None
        if not has_prov and rc.activation_state == "VERIFIED_ACTIVE":
            report.has_missing_provenance = True
        report.evidence_items.append(
            ServiceEvidenceItem(
                entity_type="SERVICE_RATE_CARD",
                entity_id=str(rc.id),
                reference_code=rc.rate_card_code,
                evidence_state="VERIFIED" if rc.activation_state == "VERIFIED_ACTIVE" else "UNVERIFIED",
                source_system_id=str(rc.source_system_id) if rc.source_system_id else None,
                external_record_id=rc.external_record_id,
                evidence_timestamp=rc.created_at.isoformat(),
                note=f"{rc.service_code} {rc.contracted_rate} {rc.currency}/{rc.billing_unit} ({rc.activation_state})",
            )
        )

    # 5. Purchase order provenance & currency
    if evidence.purchase_order is not None:
        po = evidence.purchase_order
        po_item = ServiceEvidenceItem(
            entity_type="PURCHASE_ORDER",
            entity_id=str(po.id),
            reference_code=po.po_number,
            evidence_state="VERIFIED" if po.source_system_id and po.external_record_id else "UNVERIFIED",
            source_system_id=str(po.source_system_id),
            external_record_id=po.external_record_id,
            evidence_timestamp=po.order_date.isoformat(),
            note=f"{po.order_category} ({po.currency})",
        )
        report.evidence_items.append(po_item)
        if po.currency != report.governing_currency:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-PO-CURRENCY-MISMATCH",
                    category="CURRENCY",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"PO currency {po.currency} differs from governing currency {report.governing_currency}.",
                    blocks_payable=True,
                    evidence_refs=[po_item.to_evidence_ref()],
                )
            )

    # 6. Service entry sheets provenance & currency
    for ses in evidence.entry_sheets:
        if not ses.external_record_id:
            report.has_missing_provenance = True
        state = "VERIFIED" if ses.acceptance_status == "ACCEPTED" and ses.accepted_at is not None else "UNVERIFIED"
        ses_item = ServiceEvidenceItem(
            entity_type="SERVICE_ENTRY_SHEET",
            entity_id=str(ses.id),
            reference_code=ses.ses_number,
            evidence_state=state,
            source_system_id=str(ses.source_system_id),
            external_record_id=ses.external_record_id,
            evidence_timestamp=(ses.accepted_at or ses.submitted_at or ses.created_at).isoformat(),
            note=f"status={ses.acceptance_status}, latest={ses.is_latest}",
        )
        report.evidence_items.append(ses_item)
        if ses.is_latest and ses.acceptance_status not in ("REVERSED", "SUPERSEDED"):
            if ses.currency != report.governing_currency or ses.currency not in ISO_4217_CURRENCY_SET:
                report.blocks_payable_currency_mismatch = True
                report.unresolved_conditions.append(
                    UnresolvedCondition(
                        code="COND-SVC-SES-CURRENCY-MISMATCH",
                        category="CURRENCY",
                        severity="HIGH",
                        classification="FINANCIAL_DISCREPANCY",
                        message=f"SES '{ses.ses_number}' currency {ses.currency} differs from governing {report.governing_currency}.",
                        blocks_payable=True,
                        evidence_refs=[ses_item.to_evidence_ref()],
                    )
                )

    # 7. Invoices currency & provenance
    for inv in evidence.invoices:
        if inv.source_invoice_status in ("VOIDED", "CANCELLED"):
            continue
        inv_item = ServiceEvidenceItem(
            entity_type="SUPPLIER_INVOICE",
            entity_id=str(inv.id),
            reference_code=inv.invoice_number,
            evidence_state="VERIFIED" if inv.source_system_id and inv.external_record_id else "UNVERIFIED",
            source_system_id=str(inv.source_system_id),
            external_record_id=inv.external_record_id,
            evidence_timestamp=inv.invoice_date.isoformat(),
            note=f"{inv.document_type}/{inv.invoice_domain} {inv.signed_total_amount} {inv.currency}",
        )
        report.evidence_items.append(inv_item)
        if inv.currency != report.governing_currency or inv.currency not in ISO_4217_CURRENCY_SET:
            report.blocks_payable_currency_mismatch = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-INV-CURRENCY-MISMATCH",
                    category="CURRENCY",
                    severity="HIGH",
                    classification="FINANCIAL_DISCREPANCY",
                    message=(
                        f"Invoice '{inv.invoice_number}' currency {inv.currency} differs from governing "
                        f"currency {report.governing_currency}. Payable blocked; no auto-FX performed."
                    ),
                    blocks_payable=True,
                    evidence_refs=[inv_item.to_evidence_ref()],
                )
            )

    # 8. Correlation links (AI_PROPOSED excluded from authoritative math; DISPUTED -> contradictory)
    for cl in evidence.correlation_links:
        cl_state = "VERIFIED" if cl.verification_status == "VERIFIED" else (
            "CONTRADICTORY" if cl.verification_status in ("DISPUTED", "REJECTED") else "UNVERIFIED"
        )
        cl_item = ServiceEvidenceItem(
            entity_type="CORRELATION_LINK",
            entity_id=str(cl.id),
            reference_code=f"{cl.from_entity_type}->{cl.to_entity_type}",
            evidence_state=cl_state,
            evidence_timestamp=cl.created_at.isoformat(),
            correlation_ref=str(cl.id),
            note=f"method={cl.match_method}, status={cl.verification_status}, rel={cl.relationship_type}",
        )
        report.evidence_items.append(cl_item)
        if cl.match_method == "AI_PROPOSED" and cl.verification_status != "VERIFIED":
            report.has_unverified_ai_correlations = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-UNVERIFIED-AI-CORRELATION",
                    category="CORRELATION",
                    severity="LOW",
                    classification="INSUFFICIENT_EVIDENCE",
                    message=(
                        f"AI_PROPOSED correlation link ({cl.relationship_type}) is {cl.verification_status} "
                        "and excluded from authoritative calculations."
                    ),
                    blocks_payable=False,
                    evidence_refs=[cl_item.to_evidence_ref()],
                )
            )
        if cl.verification_status == "DISPUTED":
            report.has_contradictory_evidence = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-CONTRADICTORY-CORRELATION",
                    category="CORRELATION",
                    severity="MEDIUM",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"Disputed correlation link ({cl.relationship_type}) requires human review.",
                    blocks_payable=False,
                    evidence_refs=[cl_item.to_evidence_ref()],
                )
            )

    # 9. Emails (contradictory communications)
    for em in evidence.emails:
        rel = (em.evidence_relation or "").upper()
        is_contra = rel in ("CONTRADICTS_CONTRACT", "CONTRADICTING", "CONTRADICTORY", "DISPUTING")
        em_item = ServiceEvidenceItem(
            entity_type="EMAIL_MESSAGE",
            entity_id=str(em.id),
            reference_code=em.email_code,
            evidence_state="CONTRADICTORY" if is_contra else "VERIFIED",
            source_system_id=str(em.source_system_id) if em.source_system_id else None,
            external_record_id=em.external_record_id,
            evidence_timestamp=em.sent_at.isoformat() if em.sent_at else None,
            note=f"subject={em.subject[:80]}, relation={em.evidence_relation}",
        )
        report.evidence_items.append(em_item)
        if is_contra:
            report.has_contradictory_evidence = True
            report.unresolved_conditions.append(
                UnresolvedCondition(
                    code="COND-SVC-CONTRADICTORY-EMAIL",
                    category="EVIDENCE",
                    severity="MEDIUM",
                    classification="FINANCIAL_DISCREPANCY",
                    message=f"Supplier email '{em.email_code}' contradicts service evidence: {em.subject}",
                    blocks_payable=False,
                    evidence_refs=[em_item.to_evidence_ref()],
                )
            )

    # 10. Documents provenance
    for doc in evidence.documents:
        if not doc.source_system_id and not doc.sha256_digest:
            report.has_missing_provenance = True
        doc_state = "VERIFIED" if (doc.verification_state or "").lower() in ("verified", "approved") else "UNVERIFIED"
        report.evidence_items.append(
            ServiceEvidenceItem(
                entity_type="DOCUMENT",
                entity_id=str(doc.id),
                reference_code=doc.document_code,
                evidence_state=doc_state,
                source_system_id=str(doc.source_system_id) if doc.source_system_id else None,
                external_record_id=doc.external_record_id,
                evidence_timestamp=doc.uploaded_at.isoformat() if doc.uploaded_at else None,
                note=f"{doc.category}: {doc.file_name}",
            )
        )

    # 11. Open quarantined records
    for qr in evidence.related_quarantined_records:
        report.has_open_quarantine_dependencies = True
        qr_item = ServiceEvidenceItem(
            entity_type="QUARANTINED_RECORD",
            entity_id=str(qr.id),
            reference_code=qr.external_record_id,
            evidence_state="UNRESOLVED_MAPPING",
            source_system_id=str(qr.source_system_id),
            external_record_id=qr.external_record_id,
            evidence_timestamp=qr.created_at.isoformat(),
            note=f"{qr.source_entity_type}: {qr.quarantine_reason_code}",
        )
        report.evidence_items.append(qr_item)
        report.unresolved_conditions.append(
            UnresolvedCondition(
                code="COND-SVC-QUARANTINE-OPEN",
                category="EVIDENCE",
                severity="MEDIUM",
                classification="INTEGRATION_FAILURE",
                message=(
                    f"Open quarantined {qr.source_entity_type} '{qr.external_record_id}' "
                    f"({qr.quarantine_reason_code}). Resolve and replay before treating omissions as breach."
                ),
                blocks_payable=False,
                evidence_refs=[qr_item.to_evidence_ref()],
            )
        )

    return report
