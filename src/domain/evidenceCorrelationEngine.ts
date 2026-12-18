/**
 * SCC Deterministic Dynamic Evidence Correlation & Quality-Aware Assurance Evaluation Engine.
 *
 * ARCHITECTURAL & FINANCIAL INTEGRITY PRINCIPLES:
 * - Pure deterministic accounting & compliance rules (ZERO LLM math, ZERO hardcoded scenario answers).
 * - Correlates strictly via actual record identifiers across the 4 independent simulator domains.
 * - STRICT QUALITY-AWARE ACCEPTANCE: Delivered quantities are NEVER treated as QMS-accepted when
 *   material or contract terms require inspection. Only verified QMS inspection records move units
 *   from `qualityPendingQty` into `qmsAcceptedQty` / `qmsRejectedQty`.
 * - DISJOINT QUANTITY PARTITION (when delivered <= ordered):
 *     qmsAcceptedQty + qmsRejectedQty + qualityPendingQty + undeliveredQty === orderedQty
 * - DISJOINT VALUE CLASSIFICATION AT CONTRACTED UNIT PRICE:
 *     confirmedAcceptedValueUsd + rejectedValueUsd + qualityPendingValueUsd + undeliveredValueUsd
 *       === orderedContractValueUsd
 * - ZERO DOUBLE-COUNTING HOLD WATERFALL:
 *     holdBreakdown.priceVarianceHoldUsd
 *     + holdBreakdown.rejectedGoodsHoldUsd
 *     + holdBreakdown.qualityPendingHoldUsd
 *     + holdBreakdown.undeliveredHoldUsd
 *     + holdBreakdown.contractConditionHoldUsd
 *       === recommendedHoldUsd === max(0, totalInvoicedUsd - contractuallySupportedPayableUsd)
 * - 5-STAGE GRANULAR EVIDENCE VERIFICATION:
 *     Record Exists -> Relationship Verified -> Evidence Received -> Evidence Inspected -> Obligation Verified
 *     A chain NEVER reports 100% completeness if any required GRN inspection or verification is pending.
 */

import { formatCurrency } from '@/domain/formatters'
import {
  computePctVariance,
  multiplyQtyUnitPriceToDollars,
  roundHalfUpInt,
} from '@/domain/moneyMath'
import { ERP_MATERIAL_MASTER } from '@/simulators/erp/erpStore'
import type { Contract } from '@/types/contract'
import type { AssuranceCase, ComplianceException } from '@/types/assurance'
import type {
  CorrelationChain,
  CorrelationNode,
  CorrelationUnresolvedRef,
  DeterministicAssuranceEvaluation,
  ErpGoodsReceipt,
  ErpInvoice,
  ErpPurchaseOrder,
  ErpQualityRecord,
  EvidenceVerificationStage,
  SimulatedEmail,
  UnresolvedFinancialCondition,
} from '@/types/platformWorkspaces'
import type { QmsCertificate, QmsInspectionLot, QmsNcrRecord } from '@/simulators/qms/qmsStore'
import type { DmsDocumentRecord } from '@/simulators/documents/documentStore'
import type { OrchestratedBusinessEvent } from '@/integrations/n8nOrchestrationAdapter'

export interface CorrelationEngineInputs {
  contracts: readonly Contract[]
  exceptions: readonly ComplianceException[]
  assuranceCases: readonly AssuranceCase[]
  erpPurchaseOrders: readonly ErpPurchaseOrder[]
  erpGoodsReceipts: readonly ErpGoodsReceipt[]
  erpQualityRecords: readonly ErpQualityRecord[]
  erpInvoices: readonly ErpInvoice[]
  qmsInspectionLots: readonly QmsInspectionLot[]
  qmsNcrs: readonly QmsNcrRecord[]
  qmsCertificates: readonly QmsCertificate[]
  dmsDocuments: readonly DmsDocumentRecord[]
  emails: readonly SimulatedEmail[]
  events: readonly OrchestratedBusinessEvent[]
}

const KNOWN_SEED_PO_NUMBERS = new Set([
  'PO-2026-44812',
  'PO-2026-44790',
  'PO-2026-44120',
  'PO-2026-44651',
  'PO-2026-44318',
  'PO-2026-44888',
  'PO-2026-44905',
  'PO-2026-44962',
  'PO-2026-45108',
])

const LEGACY_CHAIN_ID_BY_PO: Record<string, { id: string; code: string }> = {
  'PO-2026-44812': { id: 'chain-rm-price', code: 'CORR-2026-01' },
  'PO-2026-44790': { id: 'chain-gl-surcharge', code: 'CORR-2026-02' },
  'PO-2026-44651': { id: 'chain-vg-quality', code: 'CORR-2026-03' },
  'PO-2026-44120': { id: 'chain-ax-shortfall', code: 'CORR-2026-04' },
}

function deterministicDigest(seed: string): string {
  let hash = 2166136261
  for (let i = 0; i < seed.length; i++) {
    hash ^= seed.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  const hex1 = (hash >>> 0).toString(16).padStart(8, '0')
  const hex2 = ((hash ^ 0x5bd1e995) >>> 0).toString(16).padStart(4, '0')
  return `sha256:${hex1}...${hex2}`
}

function latestTimestamp(candidates: Array<string | undefined>): string {
  const valid = candidates.filter((c): c is string => Boolean(c && c.trim().length > 0))
  if (valid.length === 0) return new Date().toISOString()
  return valid.sort((a, b) => b.localeCompare(a))[0]
}

export function computeDynamicCorrelationChains(
  inputs: CorrelationEngineInputs
): CorrelationChain[] {
  const chains: CorrelationChain[] = []

  inputs.erpPurchaseOrders.forEach((po, poIndex) => {
    const poUpper = po.poNumber.toUpperCase()
    const nodes: CorrelationNode[] = []
    const unresolvedRefs: CorrelationUnresolvedRef[] = []
    const unresolvedFinancialConditions: UnresolvedFinancialCondition[] = []
    let stepOrder = 1

    // 1. Resolve Governing Contract & Obligations strictly by contractId / contractNumber
    const contract =
      inputs.contracts.find((c) => c.id === po.contractId) ??
      inputs.contracts.find(
        (c) => c.contractNumber.toUpperCase() === po.contractNumber.toUpperCase()
      )

    const materialSpec = ERP_MATERIAL_MASTER.find(
      (m) => m.skuCode.toUpperCase() === po.materialSku.toUpperCase()
    )
    const matchedPriceItem = contract?.priceSchedule.find(
      (ps) => ps.skuCode.toUpperCase() === po.materialSku.toUpperCase()
    )
    const contractedUnitPriceUsd = matchedPriceItem?.contractedUnitPriceUsd ?? po.unitPriceUsd
    const allowedVariancePct = matchedPriceItem?.maxAllowedVariancePct ?? 1.5

    const qualityObligation = contract?.obligations.find(
      (o) => o.category === 'Quality & Inspection'
    )
    const pricingObligation = contract?.obligations.find(
      (o) => o.category === 'Pricing & Volume Rebate'
    )
    const primaryObligation =
      contract?.obligations.find((o) => o.status === 'Breached') ??
      pricingObligation ??
      qualityObligation ??
      contract?.obligations[0]

    // Inspection is required if Material Master requires inspection OR contract includes a Quality & Inspection obligation
    const inspectionRequired = Boolean(materialSpec?.inspectionRequired || qualityObligation)

    if (contract) {
      nodes.push({
        id: `${po.poNumber}-contract`,
        stepOrder: stepOrder++,
        type: 'Contract',
        relationshipType: 'Governs PO, Pricing & Inspection',
        sourceDomain: 'CLM',
        reference: contract.contractNumber,
        title: contract.title,
        sourceSystem: 'SAP Ariba CLM',
        timestamp: contract.effectiveDate,
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Total Contract Value', value: formatCurrency(contract.totalContractValueUsd) },
          {
            label: 'Contracted Rate',
            value: `${formatCurrency(contractedUnitPriceUsd)} / ${matchedPriceItem?.uom ?? 'EA'}`,
          },
          { label: 'Payment Terms', value: contract.paymentTerms },
        ],
        summary: `Executed ${contract.contractType} (${contract.effectiveDate} to ${contract.expirationDate}; ${contract.paymentTerms}) governing ${po.materialSku} pricing and ${inspectionRequired ? 'per-shipment quality acceptance' : 'delivery'} obligations.`,
        provenanceHash: deterministicDigest(`${contract.id}:${contract.contractNumber}`),
        route: `/contracts/${contract.id}`,
      })

      if (primaryObligation) {
        nodes.push({
          id: `${po.poNumber}-obligation`,
          stepOrder: stepOrder++,
          type: 'Obligation',
          relationshipType: 'Monitored Clause Rule',
          sourceDomain: 'SCC',
          reference: `${contract.contractNumber} ${primaryObligation.clauseRef}`,
          title: primaryObligation.title,
          sourceSystem: 'SCC Obligation Registry',
          timestamp: primaryObligation.lastVerifiedAt,
          verificationStatus:
            primaryObligation.activationState === 'AI Draft — Pending Verification'
              ? 'Pending Verification'
              : 'Verified',
          alignment: 'Supports',
          keyMetrics: [
            { label: 'Threshold', value: primaryObligation.threshold },
            { label: 'Category', value: primaryObligation.category },
            { label: 'Penalty / Remedy', value: primaryObligation.financialPenaltyRule },
          ],
          summary: `${primaryObligation.title}: ${primaryObligation.threshold}. Observed baseline: ${primaryObligation.actualPerformance}.`,
          provenanceHash: deterministicDigest(`${contract.id}:${primaryObligation.id}`),
          route: `/contracts/${contract.id}`,
        })
      }
    } else {
      unresolvedRefs.push({
        id: `${po.poNumber}-unres-contract`,
        expectedType: 'Contract',
        sourceDomain: 'CLM',
        referenceHint: po.contractNumber || 'Unspecified Contract',
        reason: `No executed governing contract matched "${po.contractNumber}" in SCC Contract Registry.`,
        severity: 'Critical',
      })
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-nocontract`,
        code: 'COND-NO-CONTRACT',
        title: 'Governing Contract Missing',
        affectedAmountUsd: multiplyQtyUnitPriceToDollars(po.orderedQty, po.unitPriceUsd),
        blocksPayable: true,
        detail: `Payable approval blocked because governing contract "${po.contractNumber}" is not indexed or verified.`,
      })
    }

    // 2. Purchase Order Node (ApexERP)
    const poPriceDeviationPct = computePctVariance(contractedUnitPriceUsd, po.unitPriceUsd)
    const poPriceMismatch = Math.abs(poPriceDeviationPct) > allowedVariancePct

    nodes.push({
      id: `${po.poNumber}-po`,
      stepOrder: stepOrder++,
      type: 'Purchase Order',
      relationshipType: poPriceMismatch ? 'PO Rate Deviates from Contract' : 'Call-Off Against Contract',
      sourceDomain: 'ERP',
      reference: po.poNumber,
      title: `${po.orderedQty.toLocaleString()} × ${po.materialSku} (${po.status})`,
      sourceSystem: 'ApexERP (SAP S/4HANA Sim)',
      timestamp: po.orderDate,
      verificationStatus: poPriceMismatch ? 'Disputed' : 'Verified',
      alignment: poPriceMismatch ? 'Contradicts' : 'Supports',
      keyMetrics: [
        { label: 'Ordered Qty', value: po.orderedQty.toLocaleString() },
        { label: 'PO Unit Price', value: formatCurrency(po.unitPriceUsd) },
        {
          label: 'Ordered Contract Value',
          value: formatCurrency(multiplyQtyUnitPriceToDollars(po.orderedQty, contractedUnitPriceUsd)),
        },
      ],
      summary: poPriceMismatch
        ? `PO ${po.poNumber} unit rate (${formatCurrency(po.unitPriceUsd)}) deviates by ${poPriceDeviationPct.toFixed(2)}% from contract schedule (${formatCurrency(contractedUnitPriceUsd)}).`
        : `PO ${po.poNumber} issued for ${po.orderedQty.toLocaleString()} ${po.materialSku} at ${formatCurrency(po.unitPriceUsd)} aligned with ${po.contractNumber}.`,
      provenanceHash: deterministicDigest(`${po.id}:${po.poNumber}:${po.totalAmountUsd}`),
      route: '/erp-simulator',
    })

    // 3. Multiple Goods Receipts (GRNs) strictly matched by poNumber
    const poGrns = inputs.erpGoodsReceipts
      .filter((g) => g.poNumber.toUpperCase() === poUpper)
      .sort((a, b) => a.receiptDate.localeCompare(b.receiptDate) || a.grnNumber.localeCompare(b.grnNumber))

    const grnNumbers = new Set(poGrns.map((g) => g.grnNumber.toUpperCase()))

    // 4. QMS Inspection Lots, NCRs & Lab Certificates strictly matched by poNumber or grnNumber
    const matchedQmsLots = inputs.qmsInspectionLots.filter(
      (l) => l.poNumber.toUpperCase() === poUpper || grnNumbers.has(l.grnNumber.toUpperCase())
    )
    const matchedQmsNcrs = inputs.qmsNcrs.filter(
      (n) => n.poNumber.toUpperCase() === poUpper || grnNumbers.has(n.grnNumber.toUpperCase())
    )
    const matchedQmsCerts = inputs.qmsCertificates.filter(
      (c) => c.poNumber.toUpperCase() === poUpper || grnNumbers.has(c.grnNumber.toUpperCase())
    )
    const matchedErpQms = inputs.erpQualityRecords.filter(
      (q) =>
        (q.poNumber.toUpperCase() === poUpper || grnNumbers.has(q.grnNumber.toUpperCase())) &&
        !matchedQmsLots.some((l) => l.grnNumber.toUpperCase() === q.grnNumber.toUpperCase())
    )

    // Build lookup of VERIFIED QMS inspection disposition per GRN.
    // Sort chronologically ascending (inspectionDate -> lotNumber -> id) so a newer post-CAPA
    // re-inspection lot on the same GRN deterministically supersedes an earlier lot.
    const qmsInspectionByGrn = new Map<
      string,
      { accepted: number; rejected: number; sourceRef: string; failed: boolean }
    >()
    const chronologicalQmsLots = [...matchedQmsLots].sort(
      (a, b) =>
        a.inspectionDate.localeCompare(b.inspectionDate) ||
        a.lotNumber.localeCompare(b.lotNumber) ||
        a.id.localeCompare(b.id)
    )
    chronologicalQmsLots.forEach((lot) => {
      qmsInspectionByGrn.set(lot.grnNumber.toUpperCase(), {
        accepted: lot.acceptedQty,
        rejected: lot.rejectedQty,
        sourceRef: lot.lotNumber,
        failed: lot.rejectedQty > 0 || lot.disposition === 'Inspection Failed',
      })
    })
    matchedErpQms.forEach((eq) => {
      const key = eq.grnNumber.toUpperCase()
      if (!qmsInspectionByGrn.has(key)) {
        qmsInspectionByGrn.set(key, {
          accepted: eq.acceptedQty,
          rejected: eq.rejectedQty,
          sourceRef: eq.inspectionNumber,
          failed: eq.rejectedQty > 0 || eq.result === 'Inspection Failed',
        })
      }
    })

    // STRICT DISJOINT QUANTITY EVALUATION PER GRN:
    // Delivered quantities are NEVER counted as accepted when inspection is required and no QMS inspection exists!
    let deliveredQty = 0
    let qmsAcceptedQty = 0
    let qmsRejectedQty = 0
    let qualityPendingQty = 0
    let inspectedGrnCount = 0
    let pendingInspectionGrnCount = 0
    const pendingGrnNumbers: string[] = []

    if (poGrns.length === 0) {
      unresolvedRefs.push({
        id: `${po.poNumber}-unres-grn`,
        expectedType: 'Goods Receipt',
        sourceDomain: 'WMS',
        referenceHint: `GRN for ${po.poNumber}`,
        reason: `No Goods Receipt Note (GRN) has been posted against ${po.poNumber} yet — physical delivery unverified.`,
        severity: 'Warning',
      })
    } else {
      poGrns.forEach((grn, idx) => {
        deliveredQty += grn.receivedQty
        const qmsResult = qmsInspectionByGrn.get(grn.grnNumber.toUpperCase())
        const isPartialReceipt = poGrns.length > 1 || grn.receivedQty < po.orderedQty

        let grnStatusLabel: string
        let grnVerification: CorrelationNode['verificationStatus']
        let grnAlignment: CorrelationNode['alignment']
        let grnDispositionText: string

        if (qmsResult) {
          inspectedGrnCount += 1
          const acc = Math.min(grn.receivedQty, Math.max(0, qmsResult.accepted))
          const rej = Math.min(grn.receivedQty - acc, Math.max(0, qmsResult.rejected))
          const remPending = Math.max(0, grn.receivedQty - acc - rej)
          qmsAcceptedQty += acc
          qmsRejectedQty += rej
          qualityPendingQty += remPending
          grnStatusLabel = isPartialReceipt
            ? `Partial Receipt #${idx + 1} (${rej > 0 ? 'QMS Rejection' : 'QMS Verified'})`
            : rej > 0
              ? 'Full Receipt (QMS Rejection)'
              : 'Full Receipt (QMS Verified)'
          grnVerification = rej > 0 ? 'Disputed' : remPending > 0 ? 'Pending Verification' : 'Verified'
          grnAlignment = rej > 0 ? 'Contradicts' : 'Supports'
          grnDispositionText = `${acc.toLocaleString()} QMS-accepted / ${rej.toLocaleString()} rejected${remPending > 0 ? ` / ${remPending.toLocaleString()} pending` : ''}`
        } else if (inspectionRequired) {
          // CRITICAL QUALITY-AWARE RULE: Delivered != Accepted!
          pendingInspectionGrnCount += 1
          pendingGrnNumbers.push(grn.grnNumber)
          qualityPendingQty += grn.receivedQty
          grnStatusLabel = isPartialReceipt
            ? `Partial Receipt #${idx + 1} (Quality Pending)`
            : 'Delivered — Quality Pending'
          grnVerification = 'Pending Verification'
          grnAlignment = 'Contextual'
          grnDispositionText = `${grn.receivedQty.toLocaleString()} delivered — 0 QMS-accepted (awaiting inspection)`

          unresolvedRefs.push({
            id: `${po.poNumber}-unres-qms-${grn.grnNumber}`,
            expectedType: 'Quality Inspection',
            sourceDomain: 'QMS',
            referenceHint: `QMS Inspection for ${grn.grnNumber}`,
            reason: `${grn.receivedQty.toLocaleString()} delivered unit(s) on ${grn.grnNumber} have no ApexQMS inspection record yet — classified as Quality Pending (${formatCurrency(Math.round(grn.receivedQty * contractedUnitPriceUsd))}), not accepted.`,
            severity: 'Warning',
          })
        } else {
          // Non-inspection-required item (e.g., freight / non-lab logistics)
          inspectedGrnCount += 1
          const acc = Math.min(grn.receivedQty, Math.max(0, grn.acceptedQty))
          const rej = Math.min(grn.receivedQty - acc, Math.max(0, grn.rejectedQty))
          qmsAcceptedQty += acc
          qmsRejectedQty += rej
          grnStatusLabel = isPartialReceipt
            ? `Partial Receipt #${idx + 1} of ${poGrns.length}`
            : 'Full Goods Receipt'
          grnVerification = rej > 0 ? 'Disputed' : 'Verified'
          grnAlignment = rej > 0 ? 'Contradicts' : 'Supports'
          grnDispositionText = `${acc.toLocaleString()} accepted / ${rej.toLocaleString()} rejected`
        }

        nodes.push({
          id: `${po.poNumber}-grn-${grn.id}`,
          stepOrder: stepOrder++,
          type: 'Goods Receipt',
          relationshipType: grnStatusLabel,
          sourceDomain: 'WMS',
          reference: grn.grnNumber,
          title: `Delivered ${grn.receivedQty.toLocaleString()} (${grnDispositionText})`,
          sourceSystem: 'Manhattan WMS',
          timestamp: grn.receiptDate,
          verificationStatus: grnVerification,
          alignment: grnAlignment,
          keyMetrics: [
            { label: 'Delivered Qty', value: grn.receivedQty.toLocaleString() },
            { label: 'QMS Disposition', value: grnDispositionText },
            { label: 'Dock', value: grn.warehouseDock },
          ],
          summary: qmsResult
            ? `GRN ${grn.grnNumber} recorded at ${grn.warehouseDock} (${grn.plant}); verified by QMS (${qmsResult.sourceRef}): ${grnDispositionText}.`
            : inspectionRequired
              ? `GRN ${grn.grnNumber} received ${grn.receivedQty.toLocaleString()} unit(s) at ${grn.warehouseDock}. Because ${qualityObligation?.clauseRef ?? 'material inspection policy'} requires QMS inspection, these units remain Quality Pending until inspected.`
              : `GRN ${grn.grnNumber} received ${grn.receivedQty.toLocaleString()} unit(s) at ${grn.warehouseDock} (inspection not required).`,
          provenanceHash: deterministicDigest(`${grn.id}:${grn.grnNumber}:${grn.receivedQty}`),
          route: '/erp-simulator',
        })
      })
    }

    // QMS Inspection Lot & NCR Nodes
    matchedQmsLots.forEach((lot) => {
      const linkedNcr = matchedQmsNcrs.find(
        (n) => n.lotNumber === lot.lotNumber || n.grnNumber === lot.grnNumber
      )
      const failed = lot.rejectedQty > 0 || lot.disposition === 'Inspection Failed'
      nodes.push({
        id: `${po.poNumber}-qms-${lot.id}`,
        stepOrder: stepOrder++,
        type: 'Quality Inspection',
        relationshipType: failed ? 'QMS Rejection / NCR' : 'QMS Lot Accepted',
        sourceDomain: 'QMS',
        reference: linkedNcr ? linkedNcr.ncrNumber : lot.lotNumber,
        title: failed
          ? `${lot.acceptedQty.toLocaleString()} Acc / ${lot.rejectedQty.toLocaleString()} Rej (${linkedNcr?.defectCategory ?? lot.disposition})`
          : `Lot ${lot.lotNumber} Passed (${lot.acceptedQty.toLocaleString()} acc)`,
        sourceSystem: 'ApexQMS (ETQ Reliance Sim)',
        timestamp: lot.inspectionDate,
        verificationStatus: failed ? 'Disputed' : 'Verified',
        alignment: failed ? 'Contradicts' : 'Supports',
        keyMetrics: [
          { label: 'GRN Inspected', value: lot.grnNumber },
          { label: 'QMS Accepted / Rejected', value: `${lot.acceptedQty.toLocaleString()} / ${lot.rejectedQty.toLocaleString()}` },
          { label: 'Measured vs Required', value: `${lot.measuredSpec} vs ${lot.requiredSpec}` },
        ],
        summary: linkedNcr
          ? `${linkedNcr.ncrNumber} (${linkedNcr.severity}) on ${lot.grnNumber}: ${linkedNcr.defectDetails}`
          : `Inspection lot ${lot.lotNumber} on ${lot.grnNumber}: ${lot.acceptedQty.toLocaleString()} accepted, ${lot.rejectedQty.toLocaleString()} rejected (${lot.measuredSpec}).`,
        provenanceHash: deterministicDigest(`${lot.id}:${lot.lotNumber}:${lot.rejectedQty}`),
        route: '/qms-simulator',
      })
    })

    matchedErpQms.forEach((eq) => {
      const failed = eq.rejectedQty > 0 || eq.result === 'Inspection Failed'
      nodes.push({
        id: `${po.poNumber}-erpqms-${eq.id}`,
        stepOrder: stepOrder++,
        type: 'Quality Inspection',
        relationshipType: failed ? 'Inspection Failed' : 'Quality Passed',
        sourceDomain: 'QMS',
        reference: eq.inspectionNumber,
        title: `${eq.result} (${eq.acceptedQty.toLocaleString()} acc / ${eq.rejectedQty.toLocaleString()} rej)`,
        sourceSystem: 'ETQ Reliance QMS',
        timestamp: eq.inspectionDate,
        verificationStatus: failed ? 'Disputed' : 'Verified',
        alignment: failed ? 'Contradicts' : 'Supports',
        keyMetrics: [
          { label: 'GRN Inspected', value: eq.grnNumber },
          { label: 'Accepted / Rejected', value: `${eq.acceptedQty.toLocaleString()} / ${eq.rejectedQty.toLocaleString()}` },
          { label: 'Inspector', value: eq.inspector },
        ],
        summary: eq.defectSummary,
        provenanceHash: deterministicDigest(`${eq.id}:${eq.inspectionNumber}`),
        route: '/qms-simulator',
      })
    })

    // Certificate completeness per GRN (when inspection is required)
    const grnsMissingCert = inspectionRequired
      ? poGrns.filter(
          (g) => !matchedQmsCerts.some((c) => c.grnNumber.toUpperCase() === g.grnNumber.toUpperCase())
        )
      : []

    if (grnsMissingCert.length > 0 && pendingInspectionGrnCount === 0) {
      unresolvedRefs.push({
        id: `${po.poNumber}-unres-cert`,
        expectedType: 'Quality Inspection',
        sourceDomain: 'QMS',
        referenceHint: `CoA / MTC Certificate for ${grnsMissingCert.map((g) => g.grnNumber).join(', ')}`,
        reason: `No verified Mill Test Certificate or CoA lab sheet is indexed in ApexQMS for ${grnsMissingCert.map((g) => g.grnNumber).join(', ')}.`,
        severity: 'Warning',
      })
    }

    // 5. Multiple Invoices strictly matched by poNumber
    const poInvoices = inputs.erpInvoices.filter((i) => i.poNumber.toUpperCase() === poUpper)
    const invoiceNumbers = new Set(poInvoices.map((i) => i.invoiceNumber.toUpperCase()))

    // 6. Document Simulator (ApexDMS) strictly matched by relatedRef or contractNumber
    const poContractUpper = po.contractNumber?.toUpperCase()
    const matchedDocs = inputs.dmsDocuments.filter((d) => {
      if (d.status !== 'Published') return false
      const rel = d.relatedRef?.toUpperCase()
      if (rel && (rel === poUpper || invoiceNumbers.has(rel) || grnNumbers.has(rel))) return true
      if (d.contractNumber && poContractUpper && d.contractNumber.toUpperCase() === poContractUpper) {
        return true
      }
      return false
    })

    if (matchedDocs.length === 0) {
      unresolvedRefs.push({
        id: `${po.poNumber}-unres-dms`,
        expectedType: 'Document',
        sourceDomain: 'DMS',
        referenceHint: `Supporting Document for ${po.contractNumber} / ${po.poNumber}`,
        reason: `No published contract PDF, amendment, or delivery/invoice support file was found in ApexDMS for ${po.poNumber}.`,
        severity: 'Warning',
      })
    } else {
      matchedDocs.slice(0, 3).forEach((doc) => {
        const isDirectPoMatch = doc.relatedRef?.toUpperCase() === poUpper
        nodes.push({
          id: `${po.poNumber}-dms-${doc.id}`,
          stepOrder: stepOrder++,
          type: 'Document',
          relationshipType: isDirectPoMatch ? 'Direct PO / Delivery Evidence' : 'Contractual Control File',
          sourceDomain: 'DMS',
          reference: doc.dmsDocId,
          title: `${doc.fileName} (${doc.version})`,
          sourceSystem: 'ApexDMS (SharePoint Sim)',
          timestamp: doc.updatedAt.slice(0, 10),
          verificationStatus: 'Verified',
          alignment: 'Supports',
          keyMetrics: [
            { label: 'Library', value: doc.library },
            { label: 'Version / Format', value: `${doc.version} (${doc.mimeType})` },
            { label: 'Owner', value: doc.owner },
          ],
          summary: doc.summary,
          provenanceHash: `sha256:${doc.sha256Preview}`,
          route: '/document-simulator',
        })
      })
    }

    // 7. Supplier Emails strictly matched by poNumber or invoiceNumber
    const matchedEmails = inputs.emails.filter(
      (em) =>
        em.poNumber?.toUpperCase() === poUpper ||
        (em.invoiceNumber && invoiceNumbers.has(em.invoiceNumber.toUpperCase()))
    )

    matchedEmails.forEach((em) => {
      const alignment: CorrelationNode['alignment'] =
        em.evidenceRelation === 'Contradicts Contract'
          ? 'Contradicts'
          : em.evidenceRelation === 'Supports Finding'
            ? 'Supports'
            : 'Contextual'
      nodes.push({
        id: `${po.poNumber}-email-${em.id}`,
        stepOrder: stepOrder++,
        type: 'Supplier Email',
        relationshipType: em.evidenceRelation,
        sourceDomain: 'EMAIL',
        reference: em.emailCode,
        title: em.subject,
        sourceSystem: 'ApexMail (Exchange Sim)',
        timestamp: em.receivedAt.slice(0, 10),
        verificationStatus: alignment === 'Contradicts' ? 'Disputed' : 'Verified',
        alignment,
        keyMetrics: [
          { label: 'Sender', value: `${em.fromName} (${em.fromRole})` },
          { label: 'Scenario', value: em.scenarioTag },
          { label: 'Attachments', value: `${em.attachments.length} file(s)` },
        ],
        summary: em.evidenceNote,
        provenanceHash: deterministicDigest(`${em.id}:${em.emailCode}:${em.receivedAt}`),
        route: '/email-simulator',
      })
    })

    // 8. DISJOINT FINANCIAL CLASSIFICATION & NON-DOUBLE-COUNTED PAYABLE / HOLD WATERFALL
    const orderedQty = po.orderedQty
    const undeliveredQty = Math.max(0, orderedQty - deliveredQty)
    const overDeliveredQty = Math.max(0, deliveredQty - orderedQty)

    const orderedContractValueUsd = multiplyQtyUnitPriceToDollars(orderedQty, contractedUnitPriceUsd)
    const payableAcceptedQty = Math.min(qmsAcceptedQty, orderedQty)
    const excessAcceptedOverOrderQty = Math.max(0, qmsAcceptedQty - orderedQty)
    const confirmedAcceptedValueUsd = multiplyQtyUnitPriceToDollars(
      payableAcceptedQty,
      contractedUnitPriceUsd
    )
    const rejectedValueUsd = multiplyQtyUnitPriceToDollars(qmsRejectedQty, contractedUnitPriceUsd)
    const qualityPendingValueUsd = multiplyQtyUnitPriceToDollars(
      qualityPendingQty,
      contractedUnitPriceUsd
    )
    const undeliveredValueUsd = multiplyQtyUnitPriceToDollars(
      undeliveredQty,
      contractedUnitPriceUsd
    )
    const overDeliveredValueUsd = multiplyQtyUnitPriceToDollars(
      overDeliveredQty,
      contractedUnitPriceUsd
    )

    // Evaluate Contract-Level Financial & Acceptance Conditions
    if (overDeliveredQty > 0) {
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-overdelivery`,
        code: 'COND-OVER-DELIVERY',
        title: `Excess / Unordered Delivery (+${overDeliveredQty.toLocaleString()} units)`,
        affectedAmountUsd: overDeliveredValueUsd,
        blocksPayable: false, // Blocks ONLY unordered excess units above orderedQty
        detail: `Delivered ${deliveredQty.toLocaleString()} units against ${orderedQty.toLocaleString()} ordered (+${overDeliveredQty.toLocaleString()} excess, ${formatCurrency(overDeliveredValueUsd)}). Unordered units are excluded from confirmed payable without a PO amendment.`,
      })
    }

    if (qualityPendingQty > 0) {
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-qpending`,
        code: 'COND-QMS-PENDING',
        title: `Quality Inspection Pending (${pendingGrnNumbers.join(', ')})`,
        clauseRef: qualityObligation?.clauseRef,
        affectedAmountUsd: qualityPendingValueUsd,
        blocksPayable: false, // Blocks ONLY the quality-pending portion (already excluded from confirmedAcceptedValueUsd)
        detail: `${qualityPendingQty.toLocaleString()} delivered unit(s) (${formatCurrency(qualityPendingValueUsd)}) remain held pending ApexQMS acceptance per ${qualityObligation?.clauseRef ?? 'incoming inspection terms'}.`,
      })
    }

    if (qmsRejectedQty > 0 && qualityObligation) {
      const inspectedTotal = qmsAcceptedQty + qmsRejectedQty
      const acceptanceRatePct =
        inspectedTotal > 0 ? Number(((qmsAcceptedQty / inspectedTotal) * 100).toFixed(1)) : 0
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-qreject`,
        code: 'COND-QMS-REJECTION',
        title: `Quality Rejection & Remedy Clause (${qualityObligation.clauseRef})`,
        clauseRef: qualityObligation.clauseRef,
        affectedAmountUsd: rejectedValueUsd,
        blocksPayable: false,
        detail: `Observed lot acceptance is ${acceptanceRatePct}% (${qmsRejectedQty.toLocaleString()} rejected, ${formatCurrency(rejectedValueUsd)} excluded from payable). Remedy rule: ${qualityObligation.financialPenaltyRule}.`,
      })
    }

    const contractHasUnverifiedObligation = Boolean(
      contract &&
        contract.obligations.some(
          (o) => o.activationState === 'AI Draft — Pending Verification'
        )
    )
    if (contractHasUnverifiedObligation) {
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-draft-obl`,
        code: 'COND-DRAFT-OBLIGATION',
        title: 'Unverified AI Draft Obligation on Contract',
        affectedAmountUsd: confirmedAcceptedValueUsd,
        blocksPayable: false,
        detail: `Contract ${contract!.contractNumber} has an unverified AI-draft obligation requiring human activation review.`,
      })
    }

    // Duplicate Invoice Detection (same invoiceNumber OR same invoiceAmountUsd + invoiceDate on same PO)
    const seenInvNumbers = new Set<string>()
    const seenInvFingerprints = new Set<string>()
    let duplicateInvoiceCount = 0
    const duplicateInvoiceRefs: string[] = []
    poInvoices.forEach((inv) => {
      const numKey = inv.invoiceNumber.toUpperCase()
      const fpKey = `${inv.invoiceAmountUsd}|${inv.invoiceDate}`
      if (seenInvNumbers.has(numKey) || seenInvFingerprints.has(fpKey)) {
        duplicateInvoiceCount += 1
        duplicateInvoiceRefs.push(inv.invoiceNumber)
      }
      seenInvNumbers.add(numKey)
      seenInvFingerprints.add(fpKey)
    })

    if (duplicateInvoiceCount > 0) {
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-dupinv`,
        code: 'COND-DUPLICATE-INVOICE',
        title: `Duplicate Invoice Detected (${duplicateInvoiceRefs.join(', ')})`,
        affectedAmountUsd: poInvoices
          .filter((i) => duplicateInvoiceRefs.includes(i.invoiceNumber))
          .reduce((s, i) => s + i.invoiceAmountUsd, 0),
        blocksPayable: false,
        detail: `${duplicateInvoiceCount} duplicate invoice posting(s) detected on ${po.poNumber} — hold duplicate billing until AP reconciliation clears.`,
      })
    }

    // Multi-Currency Mismatch Check (Invoice currency vs Contract currency)
    const expectedCurrency = contract?.currency ?? 'USD'
    const mismatchedCurrencyInvoices = poInvoices.filter(
      (inv) => (inv.currency ?? 'USD') !== expectedCurrency
    )
    const currencyMismatch = mismatchedCurrencyInvoices.length > 0
    if (currencyMismatch) {
      unresolvedFinancialConditions.push({
        id: `${po.poNumber}-cond-fx`,
        code: 'COND-CURRENCY-MISMATCH',
        title: `Invoice Currency Mismatch (Expected ${expectedCurrency})`,
        affectedAmountUsd: mismatchedCurrencyInvoices.reduce((s, i) => s + i.invoiceAmountUsd, 0),
        blocksPayable: true,
        detail: `Invoice(s) ${mismatchedCurrencyInvoices.map((i) => `${i.invoiceNumber} (${i.currency})`).join(', ')} do not match governing contract currency ${expectedCurrency}. Payable held until FX conversion/amendment is verified.`,
      })
    }

    const totalInvoicedUsd = poInvoices.reduce((sum, inv) => sum + inv.invoiceAmountUsd, 0)

    // Determine explicit line-level / quantity-level billing when provided on invoices
    const invoicesWithExplicitQty = poInvoices.filter(
      (inv) =>
        (inv.lineItems && inv.lineItems.length > 0) ||
        (typeof inv.invoicedQty === 'number' && inv.invoicedQty > 0)
    )
    const hasExplicitLinePricing =
      poInvoices.length > 0 && invoicesWithExplicitQty.length === poInvoices.length

    let explicitBilledQty = 0
    let explicitPriceOverchargeUsd = 0
    if (hasExplicitLinePricing) {
      poInvoices.forEach((inv) => {
        if (inv.lineItems && inv.lineItems.length > 0) {
          inv.lineItems.forEach((li) => {
            explicitBilledQty += li.billedQty
            const unitDelta = Math.max(0, li.billedUnitPriceUsd - contractedUnitPriceUsd)
            explicitPriceOverchargeUsd += multiplyQtyUnitPriceToDollars(li.billedQty, unitDelta)
          })
        } else if (inv.invoicedQty && inv.invoicedQty > 0) {
          explicitBilledQty += inv.invoicedQty
          const unitRate =
            inv.invoicedUnitPriceUsd && inv.invoicedUnitPriceUsd > 0
              ? inv.invoicedUnitPriceUsd
              : inv.invoiceAmountUsd / inv.invoicedQty
          const unitDelta = Math.max(0, unitRate - contractedUnitPriceUsd)
          explicitPriceOverchargeUsd += multiplyQtyUnitPriceToDollars(inv.invoicedQty, unitDelta)
        }
      })
    }

    const invoicedQty = poInvoices.length > 0 ? (hasExplicitLinePricing ? explicitBilledQty : orderedQty) : 0
    const effectiveInvoicedUnitPriceUsd =
      poInvoices.length > 0 && invoicedQty > 0
        ? Number((totalInvoicedUsd / invoicedQty).toFixed(2))
        : 0

    // Contractually Supported Payable:
    // - Requires executed governing contract and matching currency (no hard payable block).
    // - Strictly limited to QMS-confirmed accepted units capped at orderedQty.
    // - Capped at totalInvoicedUsd when an invoice exists for less than confirmedAcceptedValueUsd.
    const hasHardPayableBlock = unresolvedFinancialConditions.some((c) => c.blocksPayable)
    const eligiblePayableOnAcceptedUsd = hasHardPayableBlock ? 0 : confirmedAcceptedValueUsd
    const contractuallySupportedPayableUsd =
      poInvoices.length > 0
        ? Math.min(totalInvoicedUsd, eligiblePayableOnAcceptedUsd)
        : eligiblePayableOnAcceptedUsd

    const recommendedHoldUsd =
      poInvoices.length > 0
        ? Math.max(0, roundHalfUpInt(totalInvoicedUsd - contractuallySupportedPayableUsd))
        : 0

    // STRICT DISJOINT HOLD WATERFALL (Zero Double-Counting):
    // Allocates `recommendedHoldUsd` cleanly across mutually exclusive buckets so their sum === recommendedHoldUsd.
    let remainingHold = recommendedHoldUsd

    // Bucket 1: Price Variance (uses explicit line-level billedQty × excessUnitPrice when available,
    // fixing partial-quantity inflated-rate invoices where totalInvoiced < orderedContractValue;
    // falls back to totalInvoiced - orderedContractValue for lump-sum invoices).
    const rawPriceVarianceUsd =
      poInvoices.length > 0
        ? hasExplicitLinePricing
          ? explicitPriceOverchargeUsd
          : Math.max(0, totalInvoicedUsd - orderedContractValueUsd)
        : 0
    const priceVarianceHoldUsd = Math.min(remainingHold, rawPriceVarianceUsd)
    remainingHold = Math.max(0, remainingHold - priceVarianceHoldUsd)

    // Bucket 2: Rejected Goods Hold (QMS-rejected units at contracted rate)
    const rejectedGoodsHoldUsd = Math.min(remainingHold, rejectedValueUsd)
    remainingHold = Math.max(0, remainingHold - rejectedGoodsHoldUsd)

    // Bucket 3: Quality-Pending Hold (Delivered but uninspected units at contracted rate)
    const qualityPendingHoldUsd = Math.min(remainingHold, qualityPendingValueUsd)
    remainingHold = Math.max(0, remainingHold - qualityPendingHoldUsd)

    // Bucket 4: Undelivered / Shortfall Hold (Undelivered ordered units at contracted rate)
    const undeliveredHoldUsd = Math.min(remainingHold, undeliveredValueUsd)
    remainingHold = Math.max(0, remainingHold - undeliveredHoldUsd)

    // Bucket 5: Over-Delivered / Unordered Excess Hold (Excess accepted units above orderedQty)
    const excessAcceptedHoldCap = multiplyQtyUnitPriceToDollars(
      excessAcceptedOverOrderQty,
      contractedUnitPriceUsd
    )
    const overDeliveredHoldUsd = Math.min(
      remainingHold,
      Math.max(overDeliveredValueUsd, excessAcceptedHoldCap)
    )
    remainingHold = Math.max(0, remainingHold - overDeliveredHoldUsd)

    // Bucket 6: Contract Condition / Duplicate / FX Hold (missing contract, currency mismatch, duplicate billing)
    const contractConditionHoldUsd = remainingHold

    const holdBreakdown = {
      priceVarianceHoldUsd,
      rejectedGoodsHoldUsd,
      qualityPendingHoldUsd,
      undeliveredHoldUsd,
      overDeliveredHoldUsd,
      contractConditionHoldUsd,
    }

    const totalQmsScrapUsd = matchedQmsNcrs.reduce((s, n) => s + n.estimatedScrapUsd, 0)

    if (poInvoices.length === 0) {
      unresolvedRefs.push({
        id: `${po.poNumber}-unres-inv`,
        expectedType: 'Invoice',
        sourceDomain: 'ERP',
        referenceHint: `Supplier Invoice for ${po.poNumber}`,
        reason: `No supplier invoice has been posted in Oracle Fusion AP / ApexERP against ${po.poNumber} yet.`,
        severity: 'Info',
      })
    } else {
      poInvoices.forEach((inv, idx) => {
        const invOverPayable =
          poInvoices.length === 1
            ? Math.max(0, inv.invoiceAmountUsd - contractuallySupportedPayableUsd)
            : inv.varianceUsd
        const hasHold = invOverPayable > 0
        nodes.push({
          id: `${po.poNumber}-inv-${inv.id}`,
          stepOrder: stepOrder++,
          type: 'Invoice',
          relationshipType: hasHold
            ? `Invoice #${idx + 1} Hold (+${formatCurrency(invOverPayable)})`
            : `Invoice #${idx + 1} Matched`,
          sourceDomain: 'ERP',
          reference: inv.invoiceNumber,
          title: `${formatCurrency(inv.invoiceAmountUsd)} (${inv.invoiceStatus} • ${inv.paymentStatus})`,
          sourceSystem: 'Oracle Fusion AP / ApexERP',
          timestamp: inv.invoiceDate,
          verificationStatus: hasHold ? 'Disputed' : 'Verified',
          alignment: hasHold ? 'Contradicts' : 'Supports',
          keyMetrics: [
            { label: 'Invoiced Amount', value: formatCurrency(inv.invoiceAmountUsd) },
            { label: 'Confirmed Payable', value: formatCurrency(contractuallySupportedPayableUsd) },
            { label: 'Recommended Hold', value: formatCurrency(invOverPayable) },
          ],
          summary: hasHold
            ? `Invoice ${inv.invoiceNumber} bills ${formatCurrency(inv.invoiceAmountUsd)} against contractually supported payable ${formatCurrency(contractuallySupportedPayableUsd)} (${formatCurrency(invOverPayable)} recommended hold: ${formatCurrency(priceVarianceHoldUsd)} price variance, ${formatCurrency(qualityPendingHoldUsd)} quality-pending, ${formatCurrency(rejectedGoodsHoldUsd)} rejected, ${formatCurrency(undeliveredHoldUsd)} undelivered).`
            : `Invoice ${inv.invoiceNumber} reconciles cleanly against contracted rate and QMS-verified accepted receipts.`,
          provenanceHash: deterministicDigest(`${inv.id}:${inv.invoiceNumber}:${inv.invoiceAmountUsd}`),
          route: '/erp-simulator',
        })
      })
    }

    // 9. Deterministic Compliance Rules Evaluation
    const triggeredRules: DeterministicAssuranceEvaluation['triggeredRules'] = []

    if (poPriceMismatch) {
      triggeredRules.push({
        ruleCode: 'RULE-PO-PRICE-01',
        label: 'PO vs. Contract Price Mismatch',
        severity: 'High',
        detail: `PO unit price ${formatCurrency(po.unitPriceUsd)} exceeds contracted ${formatCurrency(contractedUnitPriceUsd)} tolerance (±${allowedVariancePct}%).`,
      })
    }
    if (poGrns.length > 0 && undeliveredQty > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-QTY-PARTIAL-02',
        label: 'Partial Delivery / Undelivered Quantity',
        severity: poInvoices.length > 0 && undeliveredHoldUsd > 0 ? 'High' : 'Medium',
        detail: `Delivered ${deliveredQty.toLocaleString()} of ${orderedQty.toLocaleString()} ordered across ${poGrns.length} GRN(s) (${undeliveredQty.toLocaleString()} undelivered, valued at ${formatCurrency(undeliveredValueUsd)}).`,
      })
    }
    if (overDeliveredQty > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-QTY-OVERDELIV-02B',
        label: 'Excess / Unordered Delivery Quantity',
        severity: 'High',
        detail: `Delivered ${deliveredQty.toLocaleString()} vs ${orderedQty.toLocaleString()} ordered (+${overDeliveredQty.toLocaleString()} unordered excess, ${formatCurrency(overDeliveredValueUsd)}).`,
      })
    }
    if (duplicateInvoiceCount > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-INV-DUPLICATE-04C',
        label: 'Duplicate Invoice Detected',
        severity: 'Critical',
        detail: `Detected ${duplicateInvoiceCount} duplicate invoice posting(s): ${duplicateInvoiceRefs.join(', ')}.`,
      })
    }
    if (currencyMismatch) {
      triggeredRules.push({
        ruleCode: 'RULE-FX-MISMATCH-04D',
        label: 'Contract vs. Invoice Currency Mismatch',
        severity: 'High',
        detail: `Invoice currency differs from governing contract currency (${expectedCurrency}).`,
      })
    }
    if (qualityPendingQty > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-QMS-PENDING-03A',
        label: 'Delivered Goods Awaiting Quality Inspection',
        severity: 'Medium',
        detail: `${qualityPendingQty.toLocaleString()} unit(s) on ${pendingGrnNumbers.join(', ')} (${formatCurrency(qualityPendingValueUsd)}) remain Quality Pending — excluded from confirmed payable until inspected.`,
      })
    }
    if (qmsRejectedQty > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-QMS-REJECT-03B',
        label: 'QMS Quality Rejection / Disputed Quantity',
        severity: 'Critical',
        detail: `${qmsRejectedQty.toLocaleString()} unit(s) rejected in ApexQMS (${formatCurrency(rejectedValueUsd)} rejected value${totalQmsScrapUsd > 0 ? `; ${formatCurrency(totalQmsScrapUsd)} NCR est. scrap` : ''}).`,
      })
    }
    if (priceVarianceHoldUsd > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-PRICE-VAR-04A',
        label:
          hasExplicitLinePricing && totalInvoicedUsd <= orderedContractValueUsd
            ? 'Invoiced Unit Rate Exceeds Contracted Price'
            : 'Invoiced Price Exceeds Contract Ceiling',
        severity: priceVarianceHoldUsd >= 25000 ? 'Critical' : 'High',
        detail:
          hasExplicitLinePricing && totalInvoicedUsd <= orderedContractValueUsd
            ? `Line-level billed rate exceeds contracted rate (${formatCurrency(contractedUnitPriceUsd)}/unit) by ${formatCurrency(priceVarianceHoldUsd)} across invoiced units.`
            : `Total invoiced ${formatCurrency(totalInvoicedUsd)} exceeds ordered contract value ${formatCurrency(orderedContractValueUsd)} by ${formatCurrency(priceVarianceHoldUsd)}.`,
      })
    }
    if (recommendedHoldUsd > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-AP-HOLD-04B',
        label: 'Recommended AP Payment Hold',
        severity: recommendedHoldUsd >= 25000 ? 'Critical' : 'High',
        detail: `Hold ${formatCurrency(recommendedHoldUsd)} of ${formatCurrency(totalInvoicedUsd)} invoiced (Confirmed Payable: ${formatCurrency(contractuallySupportedPayableUsd)}).`,
      })
    }
    const contradictingEmails = matchedEmails.filter(
      (e) => e.evidenceRelation === 'Contradicts Contract'
    )
    if (contradictingEmails.length > 0) {
      triggeredRules.push({
        ruleCode: 'RULE-COMMS-CONFLICT-05',
        label: 'Contradictory Supplier Communication',
        severity: 'High',
        detail: `${contradictingEmails.map((e) => e.emailCode).join(', ')} contradicts executed contractual terms.`,
      })
    }

    // Match existing SCC Exceptions & Assurance Cases strictly by reference
    const linkedException = inputs.exceptions.find(
      (ex) =>
        ex.sourceReference.toUpperCase().includes(poUpper) ||
        Array.from(invoiceNumbers).some((inv) => ex.sourceReference.toUpperCase().includes(inv)) ||
        Array.from(grnNumbers).some((grn) => ex.sourceReference.toUpperCase().includes(grn))
    )

    const linkedCase =
      (linkedException?.linkedCaseId
        ? inputs.assuranceCases.find((c) => c.id === linkedException.linkedCaseId)
        : undefined) ??
      matchedEmails
        .map((e) => (e.caseId ? inputs.assuranceCases.find((c) => c.id === e.caseId) : undefined))
        .find((c): c is AssuranceCase => Boolean(c))

    // Strict classification guard:
    // - Missing / pending evidence NEVER automatically becomes Confirmed Non-Compliance!
    // - Only a formally verified/disputed/settled Assurance Case can elevate to Confirmed Non-Compliance.
    const hasConfirmedCase =
      linkedCase &&
      (linkedCase.status === 'Issued to Supplier' ||
        linkedCase.status === 'Supplier Disputed' ||
        linkedCase.status === 'Settlement Agreed' ||
        linkedCase.status === 'Closed - Recovered')

    const hasSubstantiveDiscrepancy =
      poPriceMismatch ||
      overDeliveredQty > 0 ||
      duplicateInvoiceCount > 0 ||
      currencyMismatch ||
      qmsRejectedQty > 0 ||
      priceVarianceHoldUsd > 0 ||
      contradictingEmails.length > 0 ||
      (poInvoices.length > 0 && undeliveredHoldUsd > 0)

    let findingClassification: DeterministicAssuranceEvaluation['findingClassification']
    if (!contract || (poGrns.length === 0 && poInvoices.length === 0 && !hasSubstantiveDiscrepancy)) {
      findingClassification = 'Evidence Insufficient'
    } else if (hasSubstantiveDiscrepancy) {
      findingClassification = hasConfirmedCase ? 'Confirmed Non-Compliance' : 'Potential Discrepancy'
    } else if (pendingInspectionGrnCount > 0 || poInvoices.length === 0 || poGrns.length === 0) {
      findingClassification = 'Evidence Insufficient'
    } else {
      findingClassification = 'Matched'
    }

    // 10. 5-STAGE GRANULAR EVIDENCE VERIFICATION & COMPLETENESS
    // A chain NEVER reaches 100% if any required GRN inspection or verification is outstanding!
    const stage1Score = contract ? 100 : 50
    const stage2Complete = Boolean(contract && matchedDocs.length > 0)
    const stage2Score = stage2Complete ? 100 : contract ? 50 : 0

    const receivedParts = (poGrns.length > 0 ? 50 : 0) + (poInvoices.length > 0 ? 50 : 0)
    const stage3Status: EvidenceVerificationStage['status'] =
      receivedParts === 100 ? 'Complete' : receivedParts > 0 ? 'Partial' : 'Pending'

    const inspectedRatio =
      poGrns.length === 0
        ? 0
        : inspectionRequired
          ? inspectedGrnCount / poGrns.length
          : 1
    const certPenalty = grnsMissingCert.length > 0 && inspectedRatio === 1 ? 15 : 0
    const stage4Score = Math.max(0, Math.round(inspectedRatio * 100) - certPenalty)
    const stage4Status: EvidenceVerificationStage['status'] =
      poGrns.length === 0
        ? 'Pending'
        : stage4Score === 100
          ? 'Complete'
          : stage4Score > 0
            ? 'Partial'
            : 'Pending'

    const stage5Complete = Boolean(
      contract &&
        !contractHasUnverifiedObligation &&
        stage3Status === 'Complete' &&
        stage4Status === 'Complete'
    )
    const stage5Partial = Boolean(
      !stage5Complete && contract && (poGrns.length > 0 || poInvoices.length > 0)
    )
    const stage5Score = stage5Complete ? 100 : stage5Partial ? 50 : 0

    const verificationStages: EvidenceVerificationStage[] = [
      {
        key: 'recordExists',
        label: 'Record Exists',
        status: stage1Score === 100 ? 'Complete' : 'Partial',
        scorePct: stage1Score,
        detail: contract
          ? `Contract ${contract.contractNumber} & PO ${po.poNumber} indexed`
          : `PO ${po.poNumber} indexed; governing contract missing`,
      },
      {
        key: 'relationshipVerified',
        label: 'Relationship Verified',
        status: stage2Score === 100 ? 'Complete' : stage2Score > 0 ? 'Partial' : 'Pending',
        scorePct: stage2Score,
        detail: stage2Complete
          ? `Contract, SKU rate & ${matchedDocs.length} ApexDMS control doc(s) matched`
          : 'Awaiting published ApexDMS control document or contract mapping',
      },
      {
        key: 'evidenceReceived',
        label: 'Evidence Received',
        status: stage3Status,
        scorePct: receivedParts,
        detail: `${poGrns.length} GRN(s) (${deliveredQty.toLocaleString()}/${orderedQty.toLocaleString()} delivered) • ${poInvoices.length} Invoice(s)`,
      },
      {
        key: 'evidenceInspected',
        label: 'Evidence Inspected',
        status: stage4Status,
        scorePct: stage4Score,
        detail:
          poGrns.length === 0
            ? 'No deliveries received for inspection'
            : inspectionRequired
              ? `${inspectedGrnCount}/${poGrns.length} GRN(s) inspected in ApexQMS${pendingInspectionGrnCount > 0 ? ` (${qualityPendingQty.toLocaleString()} units pending)` : ''}`
              : 'Lab inspection not required by material/contract policy',
      },
      {
        key: 'obligationVerified',
        label: 'Obligation Verified',
        status: stage5Complete ? 'Complete' : stage5Partial ? 'Partial' : 'Pending',
        scorePct: stage5Score,
        detail: stage5Complete
          ? `Full deterministic verification completed (${findingClassification})`
          : pendingInspectionGrnCount > 0
            ? `Pending QMS inspection on ${pendingGrnNumbers.join(', ')} before full obligation closure`
            : 'Pending delivery, inspection, or invoice evidence',
      },
    ]

    const evidenceCompletenessPct = Math.round(
      verificationStages.reduce((sum, st) => sum + st.scorePct, 0) / verificationStages.length
    )

    // 11. Assurance Finding Node
    const headlineVarianceUsd =
      recommendedHoldUsd > 0
        ? recommendedHoldUsd
        : totalQmsScrapUsd > 0
          ? totalQmsScrapUsd
          : rejectedValueUsd

    nodes.push({
      id: `${po.poNumber}-finding`,
      stepOrder: stepOrder++,
      type: 'Assurance Finding',
      relationshipType:
        findingClassification === 'Matched'
          ? 'Deterministic Check Passed'
          : findingClassification === 'Evidence Insufficient'
            ? 'Pending Required Evidence'
            : 'Deterministic Exception Finding',
      sourceDomain: 'SCC',
      reference: linkedException?.exceptionCode ?? `FND-${po.poNumber.replace('PO-', '')}`,
      title:
        triggeredRules.length > 0
          ? `${findingClassification}: ${triggeredRules[0].label}`
          : findingClassification === 'Evidence Insufficient'
            ? `Evidence Insufficient (${unresolvedRefs.length} pending item${unresolvedRefs.length === 1 ? '' : 's'})`
            : '4-Way Match Passed Within Tolerance',
      sourceSystem: 'SCC Deterministic Compliance Engine',
      timestamp: latestTimestamp([
        ...poInvoices.map((i) => i.invoiceDate),
        ...poGrns.map((g) => g.receiptDate),
        po.orderDate,
      ]),
      verificationStatus:
        findingClassification === 'Confirmed Non-Compliance' || findingClassification === 'Matched'
          ? 'Verified'
          : 'Pending Verification',
      alignment:
        findingClassification === 'Matched'
          ? 'Supports'
          : findingClassification === 'Evidence Insufficient'
            ? 'Contextual'
            : 'Contradicts',
      keyMetrics: [
        { label: 'Classification', value: findingClassification },
        { label: 'Confirmed Payable', value: formatCurrency(contractuallySupportedPayableUsd) },
        { label: 'Recommended AP Hold', value: formatCurrency(recommendedHoldUsd) },
      ],
      summary:
        triggeredRules.length > 0
          ? triggeredRules.map((r) => `[${r.ruleCode}] ${r.detail}`).join(' ')
          : findingClassification === 'Evidence Insufficient'
            ? `Required evidence is still pending (${unresolvedRefs.map((u) => u.expectedType).join(', ')}). Supplier is not classified as non-compliant.`
            : `All verified contract, PO, GRN, QMS, and AP invoice checks reconciled within tolerance.`,
      provenanceHash: deterministicDigest(
        `${po.poNumber}:${findingClassification}:${recommendedHoldUsd}:${evidenceCompletenessPct}`
      ),
      route: '/goods-assurance',
    })

    if (linkedCase) {
      nodes.push({
        id: `${po.poNumber}-case`,
        stepOrder: stepOrder++,
        type: 'Assurance Case',
        relationshipType: `Active Case (${linkedCase.status})`,
        sourceDomain: 'SCC',
        reference: linkedCase.caseNumber,
        title: linkedCase.title,
        sourceSystem: 'SCC Case Management',
        timestamp: linkedCase.openedDate,
        verificationStatus: 'Verified',
        alignment: 'Supports',
        keyMetrics: [
          { label: 'Commercial Claim', value: formatCurrency(linkedCase.claimAmountUsd) },
          { label: 'Agreed Recovery', value: formatCurrency(linkedCase.agreedRecoveryUsd) },
          { label: 'Status', value: linkedCase.status },
        ],
        summary: `Owner: ${linkedCase.owner} • Next action: ${linkedCase.nextAction}`,
        provenanceHash: deterministicDigest(`${linkedCase.id}:${linkedCase.caseNumber}`),
        route: `/assurance-cases/${linkedCase.id}`,
      })
    }

    const relatedEvents = inputs.events.filter(
      (ev) =>
        ev.relatedRef.toUpperCase() === poUpper ||
        String(ev.payloadPreview?.poNumber ?? '').toUpperCase() === poUpper ||
        grnNumbers.has(ev.relatedRef.toUpperCase()) ||
        invoiceNumbers.has(ev.relatedRef.toUpperCase())
    )
    const lastUpdatedAt = latestTimestamp([
      ...relatedEvents.map((e) => e.timestamp),
      ...matchedEmails.map((e) => e.receivedAt),
      ...matchedDocs.map((d) => d.updatedAt),
      ...poInvoices.map((i) => `${i.invoiceDate}T12:00:00Z`),
      ...poGrns.map((g) => `${g.receiptDate}T12:00:00Z`),
      `${po.orderDate}T09:00:00Z`,
    ])

    const isDynamicUserCreated = !KNOWN_SEED_PO_NUMBERS.has(po.poNumber)
    const legacyMeta = LEGACY_CHAIN_ID_BY_PO[po.poNumber]

    const evaluation: DeterministicAssuranceEvaluation = {
      orderedQty,
      deliveredQty,
      receivedQty: deliveredQty,
      qmsAcceptedQty,
      acceptedQty: qmsAcceptedQty,
      qmsRejectedQty,
      rejectedQty: qmsRejectedQty,
      qualityPendingQty,
      undeliveredQty,
      overDeliveredQty,
      shortfallQty: undeliveredQty,
      grnCount: poGrns.length,
      inspectedGrnCount,
      pendingInspectionGrnCount,
      inspectionRequired,
      invoiceCount: poInvoices.length,
      duplicateInvoiceCount,
      currencyMismatch,
      contractedUnitPriceUsd,
      poUnitPriceUsd: po.unitPriceUsd,
      effectiveInvoicedUnitPriceUsd,
      orderedContractValueUsd,
      confirmedAcceptedValueUsd,
      rejectedValueUsd,
      qualityPendingValueUsd,
      undeliveredValueUsd,
      overDeliveredValueUsd,
      invoicedQty,
      totalInvoicedUsd,
      contractuallySupportedPayableUsd,
      expectedPayableUsd: contractuallySupportedPayableUsd,
      priceVarianceUsd: priceVarianceHoldUsd,
      recommendedHoldUsd,
      holdBreakdown,
      quantityVarianceUsd: undeliveredValueUsd,
      qualityHoldUsd: rejectedValueUsd,
      paymentTerms: contract?.paymentTerms ?? 'Unverified',
      unresolvedFinancialConditions,
      verificationStages,
      triggeredRules,
      findingClassification,
    }

    const title =
      triggeredRules.length > 0
        ? `${po.materialSku}: ${triggeredRules[0].label}${recommendedHoldUsd > 0 ? ` (Hold ${formatCurrency(recommendedHoldUsd)})` : ''}`
        : findingClassification === 'Evidence Insufficient'
          ? `${po.materialSku}: Open PO Awaiting Delivery / Inspection / Invoice`
          : `${po.materialSku}: Verified 4-Way Matched Delivery`

    chains.push({
      id: legacyMeta?.id ?? `chain-dyn-${po.poNumber.toLowerCase()}`,
      chainCode: legacyMeta?.code ?? `CORR-DYN-${String(poIndex + 1).padStart(2, '0')}`,
      title,
      supplierId: po.supplierId,
      supplierName: po.supplierName,
      contractId: contract?.id ?? po.contractId,
      contractNumber: contract?.contractNumber ?? po.contractNumber,
      obligationRef: primaryObligation
        ? `${primaryObligation.clauseRef} — ${primaryObligation.title}`
        : 'Contract Price & Inspection Schedule',
      obligationSummary: primaryObligation?.threshold ?? 'Contracted pricing and quality acceptance',
      plant: po.plant,
      poNumber: po.poNumber,
      invoiceNumber:
        poInvoices.length === 0
          ? 'Pending Invoice'
          : poInvoices.length === 1
            ? poInvoices[0].invoiceNumber
            : `${poInvoices[0].invoiceNumber} (+${poInvoices.length - 1} more)`,
      caseId: linkedCase?.id,
      caseNumber: linkedCase?.caseNumber,
      financialVarianceUsd: headlineVarianceUsd,
      evidenceCompletenessPct,
      overallStatus: findingClassification,
      lastUpdatedAt,
      isDynamicUserCreated,
      unresolvedRefs,
      evaluation,
      nodes,
    })
  })

  return chains.sort((a, b) => {
    if (Boolean(a.isDynamicUserCreated) !== Boolean(b.isDynamicUserCreated)) {
      return a.isDynamicUserCreated ? -1 : 1
    }
    if (b.financialVarianceUsd !== a.financialVarianceUsd) {
      return b.financialVarianceUsd - a.financialVarianceUsd
    }
    return b.lastUpdatedAt.localeCompare(a.lastUpdatedAt)
  })
}
