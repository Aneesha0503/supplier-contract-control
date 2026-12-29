"""Deterministic Cross-Source Correlation Rules for All 26 Relationship Families (Phase 1, Task 10).

Implements rules RULE-CORR-01 through RULE-CORR-26 across:
  A. Contract & Procurement (6)
  B. Procurement & Finance (7)
  C. Quality Assurance (6)
  D. Email & Supporting Evidence (7)

Never uses fuzzy name matching to auto-verify. Preserves all conflicts and ambiguity.
"""
from __future__ import annotations

from typing import Any, Optional

from app.modules.correlation.candidates import NormalizedRecordIndex
from app.modules.correlation.schemas import (
    ConflictingEvidenceItem,
    CorrelationCandidate,
    EvidencePriorityTier,
    MatchingEvidenceItem,
    RelationshipType,
)
from app.modules.normalization.schemas import CanonicalEntityType, NormalizedRecordResult


def _make_candidate(
    *,
    rel_type: RelationshipType,
    src: NormalizedRecordResult,
    tgt: NormalizedRecordResult,
    rule_id: str,
    tier: EvidencePriorityTier,
    evidence: list[MatchingEvidenceItem],
    conflicts: Optional[list[ConflictingEvidenceItem]] = None,
    is_ambiguous: bool = False,
    ambiguity_reason: Optional[str] = None,
    requires_human_review: bool = False,
    human_review_reason: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> CorrelationCandidate:
    return CorrelationCandidate(
        relationship_type=rel_type,
        source_entity_type=src.entity_type.value,
        source_canonical_id=src.canonical_id or "",
        source_record_id=src.source_record_id,
        source_system=src.source_system.value,
        source_version_fingerprint=src.provenance.record_version_fingerprint,
        target_entity_type=tgt.entity_type.value,
        target_canonical_id=tgt.canonical_id or "",
        target_record_id=tgt.source_record_id,
        target_system=tgt.source_system.value,
        target_version_fingerprint=tgt.provenance.record_version_fingerprint,
        rule_id=rule_id,
        priority_tier=tier,
        matching_evidence=evidence,
        conflicting_evidence=conflicts or [],
        is_ambiguous=is_ambiguous,
        ambiguity_reason=ambiguity_reason,
        requires_human_review=requires_human_review,
        human_review_reason=human_review_reason,
        metadata=metadata or {},
    )


def _check_supplier_coherence(
    src_sup: Optional[str], tgt_sup: Optional[str], conflicts: list[ConflictingEvidenceItem]
) -> None:
    if src_sup and tgt_sup and src_sup.strip() != tgt_sup.strip():
        conflicts.append(
            ConflictingEvidenceItem(
                conflict_code="SUPPLIER_MISMATCH",
                field_name="supplier_code",
                source_value=src_sup,
                target_value=tgt_sup,
                description=f"Source supplier '{src_sup}' contradicts target supplier '{tgt_sup}'.",
                severity="ERROR",
            )
        )


def _check_currency_coherence(
    src_cur: Optional[str], tgt_cur: Optional[str], conflicts: list[ConflictingEvidenceItem]
) -> None:
    if src_cur and tgt_cur and src_cur.strip().upper() != tgt_cur.strip().upper():
        conflicts.append(
            ConflictingEvidenceItem(
                conflict_code="CURRENCY_MISMATCH",
                field_name="currency",
                source_value=src_cur,
                target_value=tgt_cur,
                description=f"Source currency '{src_cur}' differs from target currency '{tgt_cur}'.",
                severity="WARNING",
            )
        )


def generate_all_correlation_candidates(idx: NormalizedRecordIndex) -> list[CorrelationCandidate]:
    out: list[CorrelationCandidate] = []

    # ── A. Contract & Procurement (6 relationship families) ──────────────────

    # 1. RULE-CORR-01: Supplier <-> Contract
    for ctr in idx.all_of(CanonicalEntityType.SUPPLIER_CONTRACT):
        p = ctr.canonical_payload or {}
        sup_code = p.get("supplier_code")
        matches = idx.lookup(CanonicalEntityType.SUPPLIER, sup_code)
        ambig = len(matches) > 1
        for sup in matches:
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.SUPPLIER_CONTRACT,
                    src=sup,
                    tgt=ctr,
                    rule_id="RULE-CORR-01",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="source_supplier_code",
                            target_field="supplier_code",
                            matched_value=str(sup_code),
                            description="Exact supplier_code match between ERP Supplier and DMS Contract.",
                        )
                    ],
                    is_ambiguous=ambig,
                    ambiguity_reason="Multiple Supplier records matched supplier_code." if ambig else None,
                )
            )

    # 2. RULE-CORR-02: Contract <-> Contract Amendment (flags unsigned drafts!)
    for amd in idx.all_of(CanonicalEntityType.CONTRACT_AMENDMENT):
        p = amd.canonical_payload or {}
        ctr_num = p.get("contract_number")
        matches = idx.lookup(CanonicalEntityType.SUPPLIER_CONTRACT, ctr_num)
        ambig = len(matches) > 1
        for ctr in matches:
            cp = ctr.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(cp.get("supplier_code"), p.get("supplier_code"), conflicts)
            signed_buyer = p.get("signed_by_buyer")
            signed_sup = p.get("signed_by_supplier")
            status_str = str(p.get("source_status") or "").upper()
            is_unsigned = (signed_buyer is False) or (signed_sup is False) or ("DRAFT" in status_str) or ("UNSIGNED" in status_str)
            if is_unsigned:
                conflicts.append(
                    ConflictingEvidenceItem(
                        conflict_code="UNSIGNED_DRAFT_AMENDMENT",
                        field_name="signed_by_buyer/signed_by_supplier",
                        source_value=cp.get("source_status"),
                        target_value=f"status={status_str}, buyer={signed_buyer}, supplier={signed_sup}",
                        description="Contract amendment is unsigned/draft; cannot be auto-verified as authoritative.",
                        severity="WARNING",
                    )
                )
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.CONTRACT_AMENDMENT,
                    src=ctr,
                    tgt=amd,
                    rule_id="RULE-CORR-02",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="contract_number",
                            target_field="contract_number",
                            matched_value=str(ctr_num),
                            description="Exact contract_number match between Contract and Amendment.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=ambig,
                    requires_human_review=is_unsigned,
                    human_review_reason="Unsigned draft amendment requires legal/human review." if is_unsigned else None,
                )
            )

    # 3. RULE-CORR-03: Contract <-> Contract Version (flags conflicting active versions)
    versions_by_ctr: dict[str, list[NormalizedRecordResult]] = {}
    for ver in idx.all_of(CanonicalEntityType.CONTRACT_VERSION):
        cn = (ver.canonical_payload or {}).get("contract_number")
        if cn:
            versions_by_ctr.setdefault(str(cn), []).append(ver)

    for ctr_num, ver_list in versions_by_ctr.items():
        active_count = sum(
            1
            for v in ver_list
            if str((v.canonical_payload or {}).get("source_version_status") or "").upper() in ("ACTIVE", "EFFECTIVE")
        )
        has_version_conflict = active_count > 1
        ctr_matches = idx.lookup(CanonicalEntityType.SUPPLIER_CONTRACT, ctr_num)
        for ctr in ctr_matches:
            for ver in ver_list:
                vp = ver.canonical_payload or {}
                conflicts: list[ConflictingEvidenceItem] = []
                if has_version_conflict:
                    conflicts.append(
                        ConflictingEvidenceItem(
                            conflict_code="CONFLICTING_ACTIVE_VERSIONS",
                            field_name="source_version_status",
                            source_value=ctr_num,
                            target_value=f"{active_count} active versions",
                            description=f"Contract '{ctr_num}' has {active_count} concurrently active versions.",
                            severity="WARNING",
                        )
                    )
                out.append(
                    _make_candidate(
                        rel_type=RelationshipType.CONTRACT_VERSION,
                        src=ctr,
                        tgt=ver,
                        rule_id="RULE-CORR-03",
                        tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                        evidence=[
                            MatchingEvidenceItem(
                                priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                                source_field="contract_number",
                                target_field="contract_number",
                                matched_value=ctr_num,
                                description="Exact contract_number link to Contract Version.",
                            )
                        ],
                        conflicts=conflicts,
                        is_ambiguous=len(ctr_matches) > 1 or has_version_conflict,
                        ambiguity_reason="Multiple active contract versions conflict." if has_version_conflict else None,
                    )
                )

    # 4. RULE-CORR-04: Contract <-> Purchase Order
    for po in idx.all_of(CanonicalEntityType.PURCHASE_ORDER):
        pp = po.canonical_payload or {}
        ctr_num = pp.get("contract_number")
        matches = idx.lookup(CanonicalEntityType.SUPPLIER_CONTRACT, ctr_num)
        ambig = len(matches) > 1
        for ctr in matches:
            cp = ctr.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(cp.get("supplier_code"), pp.get("supplier_code"), conflicts)
            _check_currency_coherence(cp.get("currency"), pp.get("currency"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.CONTRACT_PURCHASE_ORDER,
                    src=ctr,
                    tgt=po,
                    rule_id="RULE-CORR-04",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="contract_number",
                            target_field="contract_number",
                            matched_value=str(ctr_num),
                            description="Explicit contract_number reference on Purchase Order.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=ambig,
                )
            )

    # 5. RULE-CORR-05: Contract Obligation <-> Purchase Order Line (Tier 4 -> AI_PROPOSED)
    for ob in idx.all_of(CanonicalEntityType.CONTRACTUAL_OBLIGATION):
        op = ob.canonical_payload or {}
        ctr_num = op.get("contract_number")
        po_lines = idx.lookup(CanonicalEntityType.PURCHASE_ORDER_LINE, f"CTR:{ctr_num}") if ctr_num else []
        for pol in po_lines:
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.OBLIGATION_PO_LINE,
                    src=ob,
                    tgt=pol,
                    rule_id="RULE-CORR-05",
                    tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                            source_field="contract_number",
                            target_field="contract_number",
                            matched_value=str(ctr_num),
                            description="Contract obligation linked to PO line via contract_number (requires human review).",
                        )
                    ],
                )
            )

    # 6. RULE-CORR-06: Purchase Order <-> Goods Receipt (supports split deliveries)
    for grn in idx.all_of(CanonicalEntityType.GOODS_RECEIPT):
        gp = grn.canonical_payload or {}
        po_num = gp.get("po_number")
        matches = idx.lookup(CanonicalEntityType.PURCHASE_ORDER, po_num)
        ambig = len(matches) > 1
        for po in matches:
            pp = po.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(pp.get("supplier_code"), gp.get("supplier_code"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.PURCHASE_ORDER_GOODS_RECEIPT,
                    src=po,
                    tgt=grn,
                    rule_id="RULE-CORR-06",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="po_number",
                            target_field="po_number",
                            matched_value=str(po_num),
                            description="Exact po_number reference on Goods Receipt.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=ambig,
                    ambiguity_reason="Duplicate PO records matched po_number." if ambig else None,
                )
            )

    # ── B. Procurement & Finance (7 relationship families) ───────────────────

    # 7. RULE-CORR-07: Purchase Order <-> Invoice (supports multiple invoices per PO)
    for inv in idx.all_of(CanonicalEntityType.INVOICE):
        ip = inv.canonical_payload or {}
        po_num = ip.get("po_number")
        matches = idx.lookup(CanonicalEntityType.PURCHASE_ORDER, po_num)
        ambig = len(matches) > 1
        for po in matches:
            pp = po.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(pp.get("supplier_code"), ip.get("supplier_code"), conflicts)
            _check_currency_coherence(pp.get("currency"), ip.get("currency"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.PURCHASE_ORDER_INVOICE,
                    src=po,
                    tgt=inv,
                    rule_id="RULE-CORR-07",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="po_number",
                            target_field="po_number",
                            matched_value=str(po_num),
                            description="Exact po_number match between Purchase Order and Invoice.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=ambig,
                )
            )

    # 8. RULE-CORR-08: Purchase Order Line <-> Invoice Line
    inv_po_map = {
        (inv.canonical_payload or {}).get("invoice_number"): (inv.canonical_payload or {}).get("po_number")
        for inv in idx.all_of(CanonicalEntityType.INVOICE)
    }
    inv_grn_map = {
        (inv.canonical_payload or {}).get("invoice_number"): (inv.canonical_payload or {}).get("grn_numbers") or []
        for inv in idx.all_of(CanonicalEntityType.INVOICE)
    }
    for il in idx.all_of(CanonicalEntityType.INVOICE_LINE):
        ilp = il.canonical_payload or {}
        inv_num = ilp.get("invoice_number")
        po_num = inv_po_map.get(inv_num)
        po_line_num = ilp.get("po_line_number")
        if po_num and po_line_num is not None:
            pol_matches = idx.lookup(CanonicalEntityType.PURCHASE_ORDER_LINE, f"{po_num}#{po_line_num}")
            for pol in pol_matches:
                plp = pol.canonical_payload or {}
                conflicts: list[ConflictingEvidenceItem] = []
                if plp.get("sku_code") and ilp.get("sku_code") and plp["sku_code"] != ilp["sku_code"]:
                    conflicts.append(
                        ConflictingEvidenceItem(
                            conflict_code="SKU_MISMATCH",
                            field_name="sku_code",
                            source_value=plp["sku_code"],
                            target_value=ilp["sku_code"],
                            description="PO Line SKU differs from Invoice Line SKU.",
                            severity="ERROR",
                        )
                    )
                out.append(
                    _make_candidate(
                        rel_type=RelationshipType.PO_LINE_INVOICE_LINE,
                        src=pol,
                        tgt=il,
                        rule_id="RULE-CORR-08",
                        tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                        evidence=[
                            MatchingEvidenceItem(
                                priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                                source_field="po_number+line_number",
                                target_field="po_line_number",
                                matched_value=f"{po_num}#{po_line_num}",
                                description="Exact PO line number match between PO Line and Invoice Line.",
                            )
                        ],
                        conflicts=conflicts,
                        is_ambiguous=len(pol_matches) > 1,
                    )
                )

        # 10. RULE-CORR-10: Goods Receipt Line <-> Invoice Line (via parent Invoice's GRN numbers + po_line_number)
        for grn_num in inv_grn_map.get(inv_num, []):
            for grn in idx.lookup(CanonicalEntityType.GOODS_RECEIPT, grn_num):
                gp = grn.canonical_payload or {}
                for gl in gp.get("lines") or []:
                    if gl.get("po_line_number") == po_line_num and (
                        not gl.get("sku_code") or not ilp.get("sku_code") or gl.get("sku_code") == ilp.get("sku_code")
                    ):
                        out.append(
                            _make_candidate(
                                rel_type=RelationshipType.GRN_LINE_INVOICE_LINE,
                                src=grn,
                                tgt=il,
                                rule_id="RULE-CORR-10",
                                tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                                evidence=[
                                    MatchingEvidenceItem(
                                        priority_tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                                        source_field="lines[].po_line_number",
                                        target_field="po_line_number",
                                        matched_value=f"{grn_num}#L{po_line_num}",
                                        description="GRN line matched to Invoice Line via explicit GRN + PO line number.",
                                    )
                                ],
                                metadata={"grn_line_id": gl.get("source_line_id")},
                            )
                        )

    # 9. RULE-CORR-09: Goods Receipt <-> Invoice
    for inv in idx.all_of(CanonicalEntityType.INVOICE):
        ip = inv.canonical_payload or {}
        for grn_num in ip.get("grn_numbers") or []:
            matches = idx.lookup(CanonicalEntityType.GOODS_RECEIPT, grn_num)
            ambig = len(matches) > 1
            for grn in matches:
                gp = grn.canonical_payload or {}
                conflicts: list[ConflictingEvidenceItem] = []
                _check_supplier_coherence(gp.get("supplier_code"), ip.get("supplier_code"), conflicts)
                out.append(
                    _make_candidate(
                        rel_type=RelationshipType.GOODS_RECEIPT_INVOICE,
                        src=grn,
                        tgt=inv,
                        rule_id="RULE-CORR-09",
                        tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                        evidence=[
                            MatchingEvidenceItem(
                                priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                                source_field="grn_number",
                                target_field="grn_numbers[]",
                                matched_value=str(grn_num),
                                description="Explicit grn_number referenced on Invoice.",
                            )
                        ],
                        conflicts=conflicts,
                        is_ambiguous=ambig,
                    )
                )

    # 11. RULE-CORR-11: Invoice <-> Credit Note
    for crn in idx.all_of(CanonicalEntityType.CREDIT_NOTE):
        cp = crn.canonical_payload or {}
        rel_inv = cp.get("related_invoice_number")
        matches = idx.lookup(CanonicalEntityType.INVOICE, rel_inv)
        for inv in matches:
            ip = inv.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(ip.get("supplier_code"), cp.get("supplier_code"), conflicts)
            _check_currency_coherence(ip.get("currency"), cp.get("currency"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.INVOICE_CREDIT_NOTE,
                    src=inv,
                    tgt=crn,
                    rule_id="RULE-CORR-11",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="invoice_number",
                            target_field="related_invoice_number",
                            matched_value=str(rel_inv),
                            description="Exact related_invoice_number reference on Credit Note.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=len(matches) > 1,
                )
            )

    # 12. RULE-CORR-12: Invoice <-> Debit Note
    for dbn in idx.all_of(CanonicalEntityType.DEBIT_NOTE):
        dp = dbn.canonical_payload or {}
        rel_inv = dp.get("related_invoice_number")
        matches = idx.lookup(CanonicalEntityType.INVOICE, rel_inv)
        for inv in matches:
            ip = inv.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(ip.get("supplier_code"), dp.get("supplier_code"), conflicts)
            _check_currency_coherence(ip.get("currency"), dp.get("currency"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.INVOICE_DEBIT_NOTE,
                    src=inv,
                    tgt=dbn,
                    rule_id="RULE-CORR-12",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="invoice_number",
                            target_field="related_invoice_number",
                            matched_value=str(rel_inv),
                            description="Exact related_invoice_number reference on Debit Note.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=len(matches) > 1,
                )
            )

    # 13. RULE-CORR-13: Invoice <-> Payment
    for pay in idx.all_of(CanonicalEntityType.PAYMENT):
        pp = pay.canonical_payload or {}
        inv_num = pp.get("invoice_number")
        matches = idx.lookup(CanonicalEntityType.INVOICE, inv_num)
        for inv in matches:
            ip = inv.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(ip.get("supplier_code"), pp.get("supplier_code"), conflicts)
            _check_currency_coherence(ip.get("currency"), pp.get("currency"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.INVOICE_PAYMENT,
                    src=inv,
                    tgt=pay,
                    rule_id="RULE-CORR-13",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="invoice_number",
                            target_field="invoice_number",
                            matched_value=str(inv_num),
                            description="Exact invoice_number match between Invoice and Payment.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=len(matches) > 1,
                )
            )

    # ── C. Quality Assurance (6 relationship families) ───────────────────────

    # 14. RULE-CORR-14: Goods Receipt <-> Quality Inspection
    for insp in idx.all_of(CanonicalEntityType.QUALITY_INSPECTION):
        qp = insp.canonical_payload or {}
        grn_num = qp.get("grn_number")
        matches = idx.lookup(CanonicalEntityType.GOODS_RECEIPT, grn_num)
        for grn in matches:
            gp = grn.canonical_payload or {}
            conflicts: list[ConflictingEvidenceItem] = []
            _check_supplier_coherence(gp.get("supplier_code"), qp.get("supplier_code"), conflicts)
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.GOODS_RECEIPT_QUALITY_INSPECTION,
                    src=grn,
                    tgt=insp,
                    rule_id="RULE-CORR-14",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="grn_number",
                            target_field="grn_number",
                            matched_value=str(grn_num),
                            description="Exact grn_number match between ERP Goods Receipt and QMS Inspection.",
                        )
                    ],
                    conflicts=conflicts,
                    is_ambiguous=len(matches) > 1,
                )
            )

    # 15. RULE-CORR-15: Quality Inspection <-> Defect
    for defect in idx.all_of(CanonicalEntityType.DEFECT):
        dp = defect.canonical_payload or {}
        insp_num = dp.get("inspection_number")
        matches = idx.lookup(CanonicalEntityType.QUALITY_INSPECTION, insp_num)
        for insp in matches:
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.QUALITY_INSPECTION_DEFECT,
                    src=insp,
                    tgt=defect,
                    rule_id="RULE-CORR-15",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="inspection_number",
                            target_field="inspection_number",
                            matched_value=str(insp_num),
                            description="Exact inspection_number link between Quality Inspection and Defect.",
                        )
                    ],
                    is_ambiguous=len(matches) > 1,
                )
            )

        # 16. RULE-CORR-16: Defect <-> NCR
        ncr_num = dp.get("ncr_number")
        ncr_matches = idx.lookup(CanonicalEntityType.NCR, ncr_num)
        for ncr in ncr_matches:
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.DEFECT_NCR,
                    src=defect,
                    tgt=ncr,
                    rule_id="RULE-CORR-16",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="ncr_number",
                            target_field="ncr_number",
                            matched_value=str(ncr_num),
                            description="Exact ncr_number link between Defect and NCR.",
                        )
                    ],
                    is_ambiguous=len(ncr_matches) > 1,
                )
            )

    # 17. RULE-CORR-17: NCR <-> CAPA
    for capa in idx.all_of(CanonicalEntityType.CAPA):
        cp = capa.canonical_payload or {}
        ncr_num = cp.get("ncr_number")
        matches = idx.lookup(CanonicalEntityType.NCR, ncr_num)
        for ncr in matches:
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.NCR_CAPA,
                    src=ncr,
                    tgt=capa,
                    rule_id="RULE-CORR-17",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="ncr_number",
                            target_field="ncr_number",
                            matched_value=str(ncr_num),
                            description="Exact ncr_number link between NCR and CAPA.",
                        )
                    ],
                    is_ambiguous=len(matches) > 1,
                )
            )

    # 18 & 19. RULE-CORR-18 & RULE-CORR-19: Quality Certificate <-> Supplier & Contract/PO
    for cert in idx.all_of(CanonicalEntityType.QUALITY_CERTIFICATE):
        cp = cert.canonical_payload or {}
        sup_code = cp.get("supplier_code")
        for sup in idx.lookup(CanonicalEntityType.SUPPLIER, sup_code):
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.QUALITY_CERTIFICATE_SUPPLIER,
                    src=cert,
                    tgt=sup,
                    rule_id="RULE-CORR-18",
                    tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                            source_field="supplier_code",
                            target_field="source_supplier_code",
                            matched_value=str(sup_code),
                            description="Exact supplier_code match between Quality Certificate and Supplier.",
                        )
                    ],
                )
            )
        po_num = cp.get("po_number")
        for po in idx.lookup(CanonicalEntityType.PURCHASE_ORDER, po_num):
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.QUALITY_CERTIFICATE_CONTRACT_OR_PO,
                    src=cert,
                    tgt=po,
                    rule_id="RULE-CORR-19",
                    tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                            source_field="po_number",
                            target_field="po_number",
                            matched_value=str(po_num),
                            description="Exact po_number match between Quality Certificate and Purchase Order.",
                        )
                    ],
                )
            )

    # ── D. Email & Supporting Evidence (7 relationship families) ─────────────

    # 20. RULE-CORR-20: Supplier <-> Email Thread
    for thread in idx.all_of(CanonicalEntityType.EMAIL_THREAD):
        tp = thread.canonical_payload or {}
        sup_code = tp.get("supplier_code")
        matches = idx.lookup(CanonicalEntityType.SUPPLIER, sup_code)
        for sup in matches:
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.SUPPLIER_EMAIL_THREAD,
                    src=sup,
                    tgt=thread,
                    rule_id="RULE-CORR-20",
                    tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_3_VERIFIED_BUSINESS_REF,
                            source_field="source_supplier_code",
                            target_field="supplier_code",
                            matched_value=str(sup_code),
                            description="Verified supplier_code link to Email Thread.",
                        )
                    ],
                    is_ambiguous=len(matches) > 1,
                )
            )

    # 21–24. Email Thread <-> Message, Message <-> Contract / PO / Invoice
    for msg in idx.all_of(CanonicalEntityType.EMAIL_MESSAGE):
        mp = msg.canonical_payload or {}
        thread_key = mp.get("thread_key")
        for thread in idx.lookup(CanonicalEntityType.EMAIL_THREAD, thread_key):
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.EMAIL_THREAD_MESSAGE,
                    src=thread,
                    tgt=msg,
                    rule_id="RULE-CORR-21",
                    tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID,
                            source_field="thread_key",
                            target_field="thread_key",
                            matched_value=str(thread_key),
                            description="Exact thread_id membership of Email Message.",
                        )
                    ],
                )
            )

        # Emails referencing business records are Tier 4 (DOCUMENT_CONTRACT_REF -> AI_PROPOSED, never auto-verified)
        if mp.get("contract_number"):
            for ctr in idx.lookup(CanonicalEntityType.SUPPLIER_CONTRACT, mp["contract_number"]):
                out.append(
                    _make_candidate(
                        rel_type=RelationshipType.EMAIL_MESSAGE_CONTRACT,
                        src=msg,
                        tgt=ctr,
                        rule_id="RULE-CORR-22",
                        tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                        evidence=[
                            MatchingEvidenceItem(
                                priority_tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                                source_field="contract_number",
                                target_field="contract_number",
                                matched_value=str(mp["contract_number"]),
                                description="Email references contract_number (contextual communication; requires review).",
                            )
                        ],
                    )
                )

        if mp.get("po_number"):
            for po in idx.lookup(CanonicalEntityType.PURCHASE_ORDER, mp["po_number"]):
                out.append(
                    _make_candidate(
                        rel_type=RelationshipType.EMAIL_MESSAGE_PO,
                        src=msg,
                        tgt=po,
                        rule_id="RULE-CORR-23",
                        tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                        evidence=[
                            MatchingEvidenceItem(
                                priority_tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                                source_field="po_number",
                                target_field="po_number",
                                matched_value=str(mp["po_number"]),
                                description="Email references po_number (contextual communication; requires review).",
                            )
                        ],
                    )
                )

        if mp.get("invoice_number"):
            for inv in idx.lookup(CanonicalEntityType.INVOICE, mp["invoice_number"]):
                out.append(
                    _make_candidate(
                        rel_type=RelationshipType.EMAIL_MESSAGE_INVOICE,
                        src=msg,
                        tgt=inv,
                        rule_id="RULE-CORR-24",
                        tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                        evidence=[
                            MatchingEvidenceItem(
                                priority_tier=EvidencePriorityTier.TIER_4_DOCUMENT_CONTRACT_REF,
                                source_field="invoice_number",
                                target_field="invoice_number",
                                matched_value=str(mp["invoice_number"]),
                                description="Email references invoice_number (contextual communication; requires review).",
                            )
                        ],
                    )
                )

    # 25 & 26. Email Attachment <-> Supporting Document & Other Business Records
    for att in idx.all_of(CanonicalEntityType.EMAIL_ATTACHMENT_METADATA):
        ap = att.canonical_payload or {}
        sha = ap.get("sha256_digest")
        fname = str(ap.get("file_name") or "").strip().lower()
        doc_matches = idx.lookup(CanonicalEntityType.SUPPORTING_DOCUMENT, f"SHA:{sha}") if sha else []
        matched_by_sha = len(doc_matches) > 0
        if not doc_matches and fname:
            doc_matches = idx.lookup(CanonicalEntityType.SUPPORTING_DOCUMENT, f"FILE:{fname}")
        for doc in doc_matches:
            tier = (
                EvidencePriorityTier.TIER_1_EXACT_SOURCE_ID
                if matched_by_sha
                else EvidencePriorityTier.TIER_5_CONTEXTUAL_METADATA
            )
            out.append(
                _make_candidate(
                    rel_type=RelationshipType.EMAIL_ATTACHMENT_SUPPORTING_DOC,
                    src=att,
                    tgt=doc,
                    rule_id="RULE-CORR-25",
                    tier=tier,
                    evidence=[
                        MatchingEvidenceItem(
                            priority_tier=tier,
                            source_field="sha256_digest" if matched_by_sha else "file_name",
                            target_field="sha256_digest" if matched_by_sha else "file_name",
                            matched_value=str(sha if matched_by_sha else fname),
                            description=(
                                "Exact SHA-256 checksum match between Email Attachment and DMS Document."
                                if matched_by_sha
                                else "Filename-only match between Email Attachment and DMS Document (requires review)."
                            ),
                        )
                    ],
                )
            )

        # Link attachment to business record via parent email message (Tier 5 -> AI_PROPOSED)
        parent_msgs = idx.lookup(CanonicalEntityType.EMAIL_MESSAGE, ap.get("message_id"))
        for pmsg in parent_msgs:
            pmp = pmsg.canonical_payload or {}
            for ref_field, target_type in (
                ("po_number", CanonicalEntityType.PURCHASE_ORDER),
                ("invoice_number", CanonicalEntityType.INVOICE),
                ("contract_number", CanonicalEntityType.SUPPLIER_CONTRACT),
            ):
                if pmp.get(ref_field):
                    for target_rec in idx.lookup(target_type, pmp[ref_field]):
                        out.append(
                            _make_candidate(
                                rel_type=RelationshipType.EMAIL_ATTACHMENT_BUSINESS_RECORD,
                                src=att,
                                tgt=target_rec,
                                rule_id="RULE-CORR-26",
                                tier=EvidencePriorityTier.TIER_5_CONTEXTUAL_METADATA,
                                evidence=[
                                    MatchingEvidenceItem(
                                        priority_tier=EvidencePriorityTier.TIER_5_CONTEXTUAL_METADATA,
                                        source_field=f"parent_email.{ref_field}",
                                        target_field=ref_field,
                                        matched_value=str(pmp[ref_field]),
                                        description="Attachment linked contextually via parent email reference (requires human review).",
                                    )
                                ],
                            )
                        )

    return out
