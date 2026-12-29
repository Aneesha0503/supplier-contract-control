"""Deterministic Supplier Assurance Rule Catalogue & Registry (Phase 1, Task 11)."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from app.modules.assurance.evaluation.schemas import FindingCategory


@dataclass(frozen=True)
class EvaluationRuleMetadata:
    rule_id: str
    rule_version: str
    category: FindingCategory
    title: str
    description: str

    def to_dict(self) -> dict[str, str]:
        d = asdict(self)
        d["category"] = self.category.value
        return d


EVALUATION_RULE_CATALOGUE: tuple[EvaluationRuleMetadata, ...] = (
    # Contractual Authority & Obligations
    EvaluationRuleMetadata("EVAL-CTR-01", "1.0.0", FindingCategory.CONTRACTUAL, "Unsigned Draft Amendment Excluded", "Excludes unsigned or draft amendments from contractual authority and routes to human review."),
    EvaluationRuleMetadata("EVAL-CTR-02", "1.0.0", FindingCategory.CONTRACTUAL, "Expired Contract Coverage", "Flags orders or invoices executed outside the authoritative contract effective date window."),
    EvaluationRuleMetadata("EVAL-CTR-03", "1.0.0", FindingCategory.CONTRACTUAL, "Authoritative Contract & Amendment Version Resolution", "Resolves the effective signed contract version or executed amendment pricing for the order date."),
    # Delivery
    EvaluationRuleMetadata("EVAL-DEL-01", "1.0.0", FindingCategory.DELIVERY, "Missing Delivery Evidence (No GRN)", "Flags invoices lacking supporting Goods Receipt Notes as INSUFFICIENT_EVIDENCE rather than confirmed failure."),
    EvaluationRuleMetadata("EVAL-DEL-02", "1.0.0", FindingCategory.DELIVERY, "Delivery Delay Beyond SLA Grace Window", "Compares actual GRN receipt date against PO promised date plus contractual SLA grace days."),
    EvaluationRuleMetadata("EVAL-DEL-03", "1.0.0", FindingCategory.DELIVERY, "Delivery Against Cancelled or Expired Order", "Flags goods receipts recorded against cancelled or expired purchase orders."),
    # Quantity
    EvaluationRuleMetadata("EVAL-QTY-01", "1.0.0", FindingCategory.QUANTITY, "Multi-GRN Ordered vs Delivered Reconciliation", "Reconciles aggregate GRN receipts across partial/split deliveries against PO ordered quantity."),
    EvaluationRuleMetadata("EVAL-QTY-02", "1.0.0", FindingCategory.QUANTITY, "QMS-Verified Accepted vs Rejected Quantity", "Never treats uninspected or rejected quantities as QMS-accepted quantities."),
    EvaluationRuleMetadata("EVAL-QTY-03", "1.0.0", FindingCategory.QUANTITY, "Invoiced Quantity Exceeding QMS-Accepted Quantity", "Detects billing for rejected, uninspected, or undelivered quantities."),
    # Quality
    EvaluationRuleMetadata("EVAL-QMS-01", "1.0.0", FindingCategory.QUALITY, "Quality Rejection & Open Defect Evaluation", "Evaluates QMS inspection rejections and defect severity without treating supplier claims as closure."),
    EvaluationRuleMetadata("EVAL-QMS-02", "1.0.0", FindingCategory.QUALITY, "Open / High-Severity NCR & CAPA Tracking", "Tracks NCR severity, scrap exposure, and overdue or open CAPA corrective actions."),
    EvaluationRuleMetadata("EVAL-QMS-03", "1.0.0", FindingCategory.QUALITY, "Quality Certificate Verification", "Verifies presence and verification status of required supplier quality certificates."),
    # Financial
    EvaluationRuleMetadata("EVAL-FIN-01", "1.0.0", FindingCategory.FINANCIAL, "Invoice Unit Price vs Authoritative Contract Rate", "Detects invoice unit price exceeding the authoritative signed contract/amendment unit price."),
    EvaluationRuleMetadata("EVAL-FIN-02", "1.0.0", FindingCategory.FINANCIAL, "Duplicate Invoice Detection", "Detects duplicate billing for the same PO, SKU, quantity, and amount."),
    EvaluationRuleMetadata("EVAL-FIN-03", "1.0.0", FindingCategory.FINANCIAL, "Currency Mismatch Detection", "Flags currency mismatches across contract, PO, and invoice without assuming conversion rates."),
    EvaluationRuleMetadata("EVAL-FIN-04", "1.0.0", FindingCategory.FINANCIAL, "Credit & Debit Note Offset Reconciliation", "Applies credit and debit notes without double-counting to separate gross, confirmed, and recoverable exposure."),
    # Evidence & Email Claims
    EvaluationRuleMetadata("EVAL-EVD-01", "1.0.0", FindingCategory.EVIDENCE, "Unanswered Supplier Clarification / Missing Evidence", "Flags missing supplier responses or missing inspection/receipt documentation as INSUFFICIENT_EVIDENCE."),
    EvaluationRuleMetadata("EVAL-EVD-02", "1.0.0", FindingCategory.EVIDENCE, "Conflicting Cross-Source & Unverified Supplier Email Claims", "Tags supplier email statements as unverified claims and flags contradictions across ERP, DMS, QMS, and Email."),
)
