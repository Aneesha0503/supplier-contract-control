"""14-Category Document Classification Engine (+ UNKNOWN & MIXED_CONTENT) (Phase 1, Task 7).

Consumes Task 6 `ParsedDocumentResult` directly. Uses deterministic rule-based signals first,
falls back to provider-independent AI classification for ambiguous documents, detects mixed
content without forcing an incorrect category, and preserves append-only reclassification history.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from app.modules.doc_intel.llm_provider import LlmProvider
from app.modules.doc_intel.schemas import ParsedDocumentResult


class DocumentCategory(str, Enum):
    SUPPLIER_CONTRACT = "SUPPLIER_CONTRACT"
    CONTRACT_AMENDMENT = "CONTRACT_AMENDMENT"
    PURCHASE_ORDER = "PURCHASE_ORDER"
    INVOICE = "INVOICE"
    CREDIT_NOTE = "CREDIT_NOTE"
    DEBIT_NOTE = "DEBIT_NOTE"
    GOODS_RECEIPT_NOTE = "GOODS_RECEIPT_NOTE"
    DELIVERY_NOTE = "DELIVERY_NOTE"
    QUALITY_CERTIFICATE = "QUALITY_CERTIFICATE"
    INSPECTION_REPORT = "INSPECTION_REPORT"
    NON_CONFORMANCE_REPORT = "NON_CONFORMANCE_REPORT"
    CAPA_REPORT = "CAPA_REPORT"
    SUPPLIER_CORRESPONDENCE = "SUPPLIER_CORRESPONDENCE"
    GENERAL_SUPPORTING_DOCUMENT = "GENERAL_SUPPORTING_DOCUMENT"
    UNKNOWN = "UNKNOWN"
    MIXED_CONTENT = "MIXED_CONTENT"


MANDATORY_REVIEW_CATEGORIES = frozenset({
    DocumentCategory.SUPPLIER_CONTRACT,
    DocumentCategory.CONTRACT_AMENDMENT,
    DocumentCategory.UNKNOWN,
    DocumentCategory.MIXED_CONTENT,
})

_RULE_SIGNALS: list[tuple[DocumentCategory, list[re.Pattern[str]]]] = [
    (DocumentCategory.CONTRACT_AMENDMENT, [re.compile(r"(?i)\b(contract\s+amendment|amendment\s+#?\d+|amd-\d{4}|addendum\s+to\s+contract)\b")]),
    (DocumentCategory.SUPPLIER_CONTRACT, [re.compile(r"(?i)\b(master\s+supply\s+agreement|framework\s+agreement|supplier\s+contract|ctr-\d{4}|msa-\d{4})\b")]),
    (DocumentCategory.CREDIT_NOTE, [re.compile(r"(?i)\b(credit\s+note|credit\s+memo|crn-\d{4})\b")]),
    (DocumentCategory.DEBIT_NOTE, [re.compile(r"(?i)\b(debit\s+note|debit\s+memo|dbn-\d{4})\b")]),
    (DocumentCategory.INVOICE, [re.compile(r"(?i)\b(tax\s+invoice|commercial\s+invoice|supplier\s+invoice|invoice\s+number|inv-\d{4})\b")]),
    (DocumentCategory.PURCHASE_ORDER, [re.compile(r"(?i)\b(purchase\s+order|po\s+number|po-\d{4})\b")]),
    (DocumentCategory.GOODS_RECEIPT_NOTE, [re.compile(r"(?i)\b(goods\s+receipt\s+note|grn\s+number|grn-\d{4})\b")]),
    (DocumentCategory.DELIVERY_NOTE, [re.compile(r"(?i)\b(delivery\s+note|bill\s+of\s+lading|packing\s+list|dn-\d{4})\b")]),
    (DocumentCategory.NON_CONFORMANCE_REPORT, [re.compile(r"(?i)\b(non-?conformance\s+report|ncr\s+number|ncr-\d{4})\b")]),
    (DocumentCategory.CAPA_REPORT, [re.compile(r"(?i)\b(corrective\s+and\s+preventive\s+action|capa\s+report|capa-\d{4})\b")]),
    (DocumentCategory.INSPECTION_REPORT, [re.compile(r"(?i)\b(quality\s+inspection\s+report|lot\s+inspection|inspection\s+id|ins-\d{4})\b")]),
    (DocumentCategory.QUALITY_CERTIFICATE, [re.compile(r"(?i)\b(mill\s+test\s+certificate|quality\s+certificate|certificate\s+of\s+analysis|cert-\d{4})\b")]),
    (DocumentCategory.SUPPLIER_CORRESPONDENCE, [re.compile(r"(?i)\b(subject:|from:|thread\s+id|dear\s+[a-z]+,)\b")]),
    (DocumentCategory.GENERAL_SUPPORTING_DOCUMENT, [re.compile(r"(?i)\b(commercial\s+schedule|price\s+schedule|rate\s+sheet|supporting\s+document)\b")]),
]


@dataclass(frozen=True)
class ClassificationResult:
    category: DocumentCategory
    secondary_categories: list[DocumentCategory]
    confidence: float
    method: str  # RULE_BASED | AI_ASSISTED | HUMAN_RECLASSIFIED
    model_version: Optional[str]
    requires_human_review: bool
    rationale: str
    classified_at: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["category"] = self.category.value
        out["secondary_categories"] = [c.value for c in self.secondary_categories]
        return out


@dataclass
class ClassificationHistory:
    document_id: str
    entries: list[ClassificationResult] = field(default_factory=list)

    @property
    def current(self) -> Optional[ClassificationResult]:
        return self.entries[-1] if self.entries else None

    def append(self, result: ClassificationResult) -> None:
        self.entries.append(result)


class DocumentClassifierService:
    """Rule-first + AI-fallback document classifier preserving append-only history."""

    def __init__(
        self,
        *,
        llm_provider: Optional[LlmProvider] = None,
        min_confidence_threshold: float = 0.65,
    ) -> None:
        self.llm_provider = llm_provider
        self.min_confidence_threshold = min_confidence_threshold

    def classify(
        self,
        parsed: ParsedDocumentResult,
        *,
        history: Optional[ClassificationHistory] = None,
    ) -> ClassificationResult:
        now = datetime.now(timezone.utc).isoformat()
        prov = parsed.provenance

        # Strong MIME signal for EML correspondence
        if prov.mime_type == "message/rfc822" or parsed.email_headers:
            res = ClassificationResult(
                category=DocumentCategory.SUPPLIER_CORRESPONDENCE,
                secondary_categories=[],
                confidence=0.98,
                method="RULE_BASED",
                model_version="rule-classifier-1.0",
                requires_human_review=False,
                rationale="RFC 5322 email MIME type and structured email headers detected.",
                classified_at=now,
            )
            if history is not None:
                history.append(res)
            return res

        haystack = f"{prov.original_filename}\n{parsed.full_text}"
        matched: list[DocumentCategory] = []
        for cat, patterns in _RULE_SIGNALS:
            if any(p.search(haystack) for p in patterns):
                matched.append(cat)

        # Resolve hierarchical / cross-reference pairs cleanly:
        # - Amendments cite their parent Contract; Credit/Debit notes cite Invoices;
        # - Downstream documents (Invoices, GRNs, Delivery Notes, QMS reports) cite PO-YYYY-NNN numbers!
        if DocumentCategory.CONTRACT_AMENDMENT in matched and DocumentCategory.SUPPLIER_CONTRACT in matched:
            matched.remove(DocumentCategory.SUPPLIER_CONTRACT)
        if DocumentCategory.CREDIT_NOTE in matched and DocumentCategory.INVOICE in matched:
            matched.remove(DocumentCategory.INVOICE)
        if DocumentCategory.DEBIT_NOTE in matched and DocumentCategory.INVOICE in matched:
            matched.remove(DocumentCategory.INVOICE)
        _po_referencing_docs = {
            DocumentCategory.INVOICE,
            DocumentCategory.CREDIT_NOTE,
            DocumentCategory.DEBIT_NOTE,
            DocumentCategory.GOODS_RECEIPT_NOTE,
            DocumentCategory.DELIVERY_NOTE,
            DocumentCategory.INSPECTION_REPORT,
            DocumentCategory.NON_CONFORMANCE_REPORT,
            DocumentCategory.CAPA_REPORT,
            DocumentCategory.QUALITY_CERTIFICATE,
        }
        if (
            DocumentCategory.PURCHASE_ORDER in matched
            and any(d in matched for d in _po_referencing_docs)
            and not re.search(r"(?i)\bpurchase\s+order\b", haystack)
        ):
            matched.remove(DocumentCategory.PURCHASE_ORDER)

        # Mixed-content detection: multiple unrelated primary document categories in one file
        if len(matched) >= 2:
            res = ClassificationResult(
                category=DocumentCategory.MIXED_CONTENT,
                secondary_categories=matched,
                confidence=0.72,
                method="RULE_BASED",
                model_version="rule-classifier-1.0",
                requires_human_review=True,
                rationale=f"Multiple distinct document signatures detected: {[c.value for c in matched]}.",
                classified_at=now,
            )
            if history is not None:
                history.append(res)
            return res

        if len(matched) == 1:
            cat = matched[0]
            res = ClassificationResult(
                category=cat,
                secondary_categories=[],
                confidence=0.92,
                method="RULE_BASED",
                model_version="rule-classifier-1.0",
                requires_human_review=(cat in MANDATORY_REVIEW_CATEGORIES or parsed.ocr_pages_count > 0),
                rationale=f"Matched deterministic structural/identifier rules for {cat.value}.",
                classified_at=now,
            )
            if history is not None:
                history.append(res)
            return res

        # Ambiguous document -> AI-assisted fallback if provider is available
        if self.llm_provider is not None:
            llm_res = self.llm_provider.complete_structured_json(
                task_name="classify_document",
                system_prompt="Classify the untrusted document into one of the 14 SCC categories, UNKNOWN, or MIXED_CONTENT.",
                untrusted_content=haystack,
                prompt_version="classify_v1.0",
                schema_version="1.0",
                temperature=0.0,
            )
            raw_cat = str(llm_res.parsed_json.get("category") or "UNKNOWN").upper()
            try:
                cat = DocumentCategory(raw_cat)
            except ValueError:
                cat = DocumentCategory.UNKNOWN
            conf = float(llm_res.parsed_json.get("confidence", 0.0))
            if conf < self.min_confidence_threshold:
                cat = DocumentCategory.UNKNOWN
            sec = []
            for s in llm_res.parsed_json.get("secondary_categories", []):
                try:
                    sec.append(DocumentCategory(str(s).upper()))
                except ValueError:
                    pass
            res = ClassificationResult(
                category=cat,
                secondary_categories=sec,
                confidence=round(conf, 4),
                method="AI_ASSISTED",
                model_version=f"{llm_res.provider_name}:{llm_res.model_version}",
                requires_human_review=(
                    cat in MANDATORY_REVIEW_CATEGORIES
                    or conf < 0.85
                    or parsed.ocr_pages_count > 0
                    or llm_res.prompt_injection_detected
                ),
                rationale=str(llm_res.parsed_json.get("rationale") or "AI-assisted classification."),
                classified_at=llm_res.extracted_at,
            )
            if history is not None:
                history.append(res)
            return res

        res = ClassificationResult(
            category=DocumentCategory.UNKNOWN,
            secondary_categories=[],
            confidence=0.25,
            method="RULE_BASED",
            model_version="rule-classifier-1.0",
            requires_human_review=True,
            rationale="No deterministic rule matched and no AI classifier configured; left as UNKNOWN.",
            classified_at=now,
        )
        if history is not None:
            history.append(res)
        return res

    def reclassify(
        self,
        *,
        history: ClassificationHistory,
        new_category: DocumentCategory,
        rationale: str,
        reviewer_id: str,
    ) -> ClassificationResult:
        """Append a human reclassification without overwriting prior classification history."""
        res = ClassificationResult(
            category=new_category,
            secondary_categories=[],
            confidence=1.0,
            method="HUMAN_RECLASSIFIED",
            model_version=f"reviewer:{reviewer_id}",
            requires_human_review=False,
            rationale=rationale,
            classified_at=datetime.now(timezone.utc).isoformat(),
        )
        history.append(res)
        return res
