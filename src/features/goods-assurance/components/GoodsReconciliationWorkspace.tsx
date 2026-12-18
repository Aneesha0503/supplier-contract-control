import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  DollarSign,
  FileSearch,
  PackageCheck,
  Receipt,
  Scale,
  ShieldAlert,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import type { GoodsEvaluationResponse } from '@/types/goodsAssurance'
import {
  allocationStatusMeta,
  evidenceStateBadgeMeta,
  formatDecimalAmount,
  formatDecimalPercent,
  formatDecimalPlain,
  formatIsoTimestamp,
  isDecimalNonZero,
  isDecimalPositive,
  nextRecommendedAction,
  outcomeBadgeMeta,
  paymentClassificationMeta,
  priceBasisLabel,
  priceStatusMeta,
  ruleStatusBadgeMeta,
  scopeLabel,
  severityBadgeMeta,
} from '../utils/goodsDisplay'

interface GoodsReconciliationWorkspaceProps {
  evaluation: GoodsEvaluationResponse | null
  isLoading: boolean
  error: Error | null
  onRetry: () => void
}

function MetricRow({
  label,
  value,
  emphasis,
  tone = 'default',
}: {
  label: string
  value: string
  emphasis?: boolean
  tone?: 'default' | 'emerald' | 'amber' | 'red'
}) {
  const toneClass =
    tone === 'emerald'
      ? 'text-emerald-700'
      : tone === 'amber'
        ? 'text-amber-700'
        : tone === 'red'
          ? 'text-red-700'
          : 'text-slate-900'
  return (
    <div
      className={`flex items-center justify-between gap-3 py-1.5 text-xs ${
        emphasis ? 'border-t border-slate-200 pt-2 font-semibold' : 'border-b border-slate-100 last:border-0'
      }`}
    >
      <span className="text-slate-600">{label}</span>
      <span className={`font-mono tabular-nums ${toneClass}`}>{value}</span>
    </div>
  )
}

export function GoodsReconciliationWorkspace({
  evaluation,
  isLoading,
  error,
  onRetry,
}: GoodsReconciliationWorkspaceProps) {
  const [subTab, setSubTab] = React.useState('stage4-exposure')

  if (isLoading) {
    return <LoadingState variant="detail" />
  }
  if (error) {
    return <ErrorState error={error} onRetry={onRetry} />
  }
  if (!evaluation) {
    return (
      <EmptyState
        icon={<PackageCheck className="h-5 w-5 text-slate-400" />}
        title="No evaluation selected"
        description="Select a persisted evaluation from Evaluation History or run a new Goods Assurance evaluation."
      />
    )
  }

  const ccy = evaluation.currency
  const outcomeMeta = outcomeBadgeMeta(evaluation.overallOutcome)
  const linePrices = evaluation.linePrices ?? []
  const lineQuantities = evaluation.lineQuantities ?? []
  const invoiceEvaluations = evaluation.invoiceEvaluations ?? []
  const exposure = evaluation.exposure ?? null
  const paymentRec = evaluation.paymentReconciliation ?? null
  const ruleResults = evaluation.ruleResults ?? []
  const unresolved = evaluation.unresolvedConditions ?? []
  const trace = evaluation.calculationTrace ?? []
  const provenance = evaluation.evidenceProvenance ?? []

  const flaggedRules = ruleResults.filter((r) => r.status !== 'PASS')
  const blockingCount = unresolved.filter((u) => u.blocksPayable).length

  return (
    <div className="space-y-4">
      {/* Snapshot Header */}
      <Card>
        <CardContent className="p-4 sm:p-5 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-semibold text-slate-900">
                  {evaluation.runCode}
                </span>
                <Badge variant="blue">{scopeLabel(evaluation.evaluationScope)}</Badge>
                <Badge variant={outcomeMeta.variant}>{outcomeMeta.label}</Badge>
                {evaluation.reusedExistingRun && (
                  <Badge variant="slate">Reused Existing Run</Badge>
                )}
              </div>
              <p className="text-xs text-slate-600">{evaluation.summary}</p>
            </div>
            <div className="text-right font-mono text-[11px] text-slate-500 space-y-0.5 shrink-0">
              <div>Rule {evaluation.ruleVersion}</div>
              <div>Completeness: {formatDecimalPercent(evaluation.evidenceCompletenessPct)}</div>
              <div>Executed: {formatIsoTimestamp(evaluation.executedAt)}</div>
              <div title={evaluation.evidenceFingerprint}>
                Fingerprint: {evaluation.evidenceFingerprint.slice(0, 12)}…
              </div>
            </div>
          </div>

          <div className="flex items-start gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600" />
            <span>
              <strong className="text-slate-900">Recommended Next Step:</strong>{' '}
              {nextRecommendedAction(evaluation)}
            </span>
          </div>

          {!exposure && (
            <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
              <span>
                Detailed snapshot breakdown is unavailable for this run (backend returned summary
                fields only). Re-run the evaluation to generate a full 4-stage snapshot.
              </span>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 4-Stage Reconciliation Matrix + Rules / Unresolved / Trace */}
      <Tabs value={subTab} onValueChange={setSubTab}>
        <TabsList className="flex flex-wrap h-auto gap-1">
          <TabsTrigger value="stage1-price" className="text-xs">
            <Scale className="h-3.5 w-3.5 mr-1.5" />
            1. Contract vs PO ({linePrices.length})
          </TabsTrigger>
          <TabsTrigger value="stage2-qty" className="text-xs">
            <PackageCheck className="h-3.5 w-3.5 mr-1.5" />
            2. PO / GRN / Quality ({lineQuantities.length})
          </TabsTrigger>
          <TabsTrigger value="stage3-invoice" className="text-xs">
            <Receipt className="h-3.5 w-3.5 mr-1.5" />
            3. Invoices ({invoiceEvaluations.length})
          </TabsTrigger>
          <TabsTrigger value="stage4-exposure" className="text-xs">
            <DollarSign className="h-3.5 w-3.5 mr-1.5" />
            4. Exposure & Payments
          </TabsTrigger>
          <TabsTrigger value="rules" className="text-xs">
            <ClipboardList className="h-3.5 w-3.5 mr-1.5" />
            Rules ({flaggedRules.length}/{ruleResults.length})
          </TabsTrigger>
          <TabsTrigger value="unresolved" className="text-xs">
            <ShieldAlert className="h-3.5 w-3.5 mr-1.5" />
            Unresolved ({unresolved.length})
          </TabsTrigger>
          <TabsTrigger value="trace" className="text-xs">
            <FileSearch className="h-3.5 w-3.5 mr-1.5" />
            Evidence & Trace ({provenance.length})
          </TabsTrigger>
        </TabsList>

        {/* Stage 1: Contract vs PO Price */}
        <TabsContent value="stage1-price" className="mt-3">
          {linePrices.length === 0 ? (
            <EmptyState
              icon={<Scale className="h-5 w-5 text-slate-400" />}
              title="No price reconciliation lines in snapshot"
              description="This evaluation snapshot contains no PO line price comparisons."
            />
          ) : (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">Stage 1 — Contract vs Purchase Order Price</CardTitle>
                <CardDescription className="text-xs">
                  Authoritative unit prices resolved strictly by the backend engine.
                </CardDescription>
              </CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-y border-slate-200 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-4 py-2">Line / SKU</th>
                      <th className="px-4 py-2 text-right">Contract Price</th>
                      <th className="px-4 py-2 text-right">PO Price</th>
                      <th className="px-4 py-2 text-right">Authoritative</th>
                      <th className="px-4 py-2 text-right">Delta / Var %</th>
                      <th className="px-4 py-2">Basis & Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {linePrices.map((lp) => {
                      const sm = priceStatusMeta(lp.contractPriceStatus)
                      return (
                        <tr key={lp.poLineId} className="hover:bg-slate-50/70">
                          <td className="px-4 py-2.5 font-mono">
                            <div className="font-semibold text-slate-900">
                              #{lp.lineNumber} • {lp.materialSku}
                            </div>
                            <div className="text-[10px] text-slate-400">{lp.poLineId.slice(0, 8)}…</div>
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                            {formatDecimalAmount(lp.contractUnitPrice, lp.currency)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                            {formatDecimalAmount(lp.poUnitPrice, lp.currency)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums font-semibold text-slate-900">
                            {formatDecimalAmount(lp.authoritativeUnitPrice, lp.currency)}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                            <div
                              className={
                                lp.poExceedsContractTolerance ? 'text-red-700 font-semibold' : 'text-slate-700'
                              }
                            >
                              {formatDecimalAmount(lp.poVsContractDelta, lp.currency)}
                            </div>
                            <div className="text-[10px] text-slate-500">
                              {formatDecimalPercent(lp.poVsContractVariancePct)} (tol{' '}
                              {formatDecimalPercent(lp.allowedVariancePct)})
                            </div>
                          </td>
                          <td className="px-4 py-2.5 space-y-1">
                            <Badge variant={sm.variant}>{sm.label}</Badge>
                            <div className="text-[10px] text-slate-500">
                              {priceBasisLabel(lp.priceBasis)}
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Stage 2: PO vs GRN vs Quality Acceptance */}
        <TabsContent value="stage2-qty" className="mt-3">
          {lineQuantities.length === 0 ? (
            <EmptyState
              icon={<PackageCheck className="h-5 w-5 text-slate-400" />}
              title="No quantity reconciliation lines in snapshot"
              description="This evaluation snapshot contains no PO / GRN / QMS quantity records."
            />
          ) : (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  Stage 2 — PO vs GRN & Quality Acceptance (Disjoint Quantities)
                </CardTitle>
                <CardDescription className="text-xs">
                  Quality-pending and over-delivered quantities are kept strictly separate from
                  QMS-accepted quantities.
                </CardDescription>
              </CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-y border-slate-200 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Line / SKU</th>
                      <th className="px-3 py-2 text-right">Ordered</th>
                      <th className="px-3 py-2 text-right">Received</th>
                      <th className="px-3 py-2 text-right">Accepted</th>
                      <th className="px-3 py-2 text-right">Rejected</th>
                      <th className="px-3 py-2 text-right">Pending QMS</th>
                      <th className="px-3 py-2 text-right">Undelivered</th>
                      <th className="px-3 py-2 text-right">Over-Deliv.</th>
                      <th className="px-3 py-2">GRNs / Flags</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {lineQuantities.map((lq) => (
                      <tr key={lq.poLineId} className="hover:bg-slate-50/70">
                        <td className="px-3 py-2.5 font-mono">
                          <div className="font-semibold text-slate-900">
                            #{lq.lineNumber} • {lq.materialSku}
                          </div>
                          <div className="text-[10px] text-slate-500">UOM: {lq.uom}</div>
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                          {formatDecimalPlain(lq.orderedQty)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                          {formatDecimalPlain(lq.receivedQty)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono tabular-nums font-semibold text-emerald-700">
                          {formatDecimalPlain(lq.acceptedQty)}
                        </td>
                        <td
                          className={`px-3 py-2.5 text-right font-mono tabular-nums ${
                            isDecimalPositive(lq.rejectedQty) ? 'text-red-700 font-semibold' : 'text-slate-500'
                          }`}
                        >
                          {formatDecimalPlain(lq.rejectedQty)}
                        </td>
                        <td
                          className={`px-3 py-2.5 text-right font-mono tabular-nums ${
                            isDecimalPositive(lq.qualityPendingQty)
                              ? 'text-amber-700 font-semibold'
                              : 'text-slate-500'
                          }`}
                        >
                          {formatDecimalPlain(lq.qualityPendingQty)}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono tabular-nums text-slate-700">
                          {formatDecimalPlain(lq.undeliveredQty)}
                        </td>
                        <td
                          className={`px-3 py-2.5 text-right font-mono tabular-nums ${
                            isDecimalPositive(lq.overDeliveredQty)
                              ? 'text-amber-700 font-semibold'
                              : 'text-slate-500'
                          }`}
                        >
                          {formatDecimalPlain(lq.overDeliveredQty)}
                        </td>
                        <td className="px-3 py-2.5 space-y-1">
                          <div className="text-[11px] text-slate-600 tabular-nums">
                            {lq.postedGrnCount} GRN • {lq.inspectedGrnCount} insp.
                            {lq.supersededInspectionCount > 0
                              ? ` • ${lq.supersededInspectionCount} sup.`
                              : ''}
                          </div>
                          <div className="flex flex-wrap gap-1">
                            {lq.ambiguousInspectionLineage && (
                              <Badge variant="red">Ambiguous Lineage</Badge>
                            )}
                            {lq.uomMismatchDetected && <Badge variant="red">UOM Mismatch</Badge>}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Stage 3: Invoice Reconciliation */}
        <TabsContent value="stage3-invoice" className="mt-3 space-y-3">
          {invoiceEvaluations.length === 0 ? (
            <EmptyState
              icon={<Receipt className="h-5 w-5 text-slate-400" />}
              title="No invoices linked to this evaluation"
              description="No supplier invoices, credit notes, or debit notes were included in this snapshot."
            />
          ) : (
            invoiceEvaluations.map((inv) => (
              <Card key={inv.invoiceId}>
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <CardTitle className="text-sm font-mono">{inv.invoiceNumber}</CardTitle>
                      <Badge variant="blue">{inv.documentType}</Badge>
                      <Badge variant="slate">{inv.sourceInvoiceStatus}</Badge>
                      {inv.isDuplicate && <Badge variant="red">Duplicate</Badge>}
                      {inv.currencyMismatch && (
                        <Badge variant="amber">
                          FX Mismatch ({inv.sourceCurrency} vs {inv.currency})
                        </Badge>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-4 font-mono text-xs tabular-nums">
                      <span>
                        Total:{' '}
                        <strong>{formatDecimalAmount(inv.signedTotalAmount, inv.currency)}</strong>
                      </span>
                      <span className="text-emerald-700">
                        Payable:{' '}
                        <strong>{formatDecimalAmount(inv.supportedPayable, inv.currency)}</strong>
                      </span>
                      <span className={isDecimalPositive(inv.recommendedHold) ? 'text-red-700' : 'text-slate-600'}>
                        Hold:{' '}
                        <strong>{formatDecimalAmount(inv.recommendedHold, inv.currency)}</strong>
                      </span>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="p-0 overflow-x-auto">
                  {inv.lineEvaluations.length === 0 ? (
                    <div className="px-4 py-3 text-xs text-slate-500">
                      Header-only invoice evaluation (no line-level breakdown).
                    </div>
                  ) : (
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-50 border-y border-slate-200 text-[11px] font-medium text-slate-500">
                        <tr>
                          <th className="px-3 py-2">Line / SKU</th>
                          <th className="px-3 py-2 text-right">Billed Qty</th>
                          <th className="px-3 py-2 text-right">Billed / Auth Price</th>
                          <th className="px-3 py-2 text-right">Subtotal / Tax</th>
                          <th className="px-3 py-2 text-right">Supported Payable</th>
                          <th className="px-3 py-2 text-right">Price Var. Hold</th>
                          <th className="px-3 py-2">Allocation</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {inv.lineEvaluations.map((le) => {
                          const am = allocationStatusMeta(le.allocationStatus)
                          return (
                            <tr key={`${inv.invoiceId}-${le.lineNumber}`}>
                              <td className="px-3 py-2 font-mono">
                                #{le.lineNumber} {le.materialSku ?? le.chargeType}
                              </td>
                              <td className="px-3 py-2 text-right font-mono tabular-nums">
                                {formatDecimalPlain(le.billedQty)}
                              </td>
                              <td className="px-3 py-2 text-right font-mono tabular-nums">
                                <div>{formatDecimalAmount(le.billedUnitPrice, inv.currency)}</div>
                                <div className="text-[10px] text-slate-500">
                                  Auth: {formatDecimalAmount(le.authoritativeUnitPrice, inv.currency)}
                                </div>
                              </td>
                              <td className="px-3 py-2 text-right font-mono tabular-nums">
                                <div>{formatDecimalAmount(le.signedLineSubtotal, inv.currency)}</div>
                                <div className="text-[10px] text-slate-500">
                                  Tax: {formatDecimalAmount(le.signedTaxAmount, inv.currency)}
                                </div>
                              </td>
                              <td className="px-3 py-2 text-right font-mono tabular-nums text-emerald-700 font-semibold">
                                {formatDecimalAmount(le.supportedPayable, inv.currency)}
                              </td>
                              <td
                                className={`px-3 py-2 text-right font-mono tabular-nums ${
                                  isDecimalPositive(le.priceVarianceHold) ? 'text-red-700' : 'text-slate-500'
                                }`}
                              >
                                {formatDecimalAmount(le.priceVarianceHold, inv.currency)}
                              </td>
                              <td className="px-3 py-2">
                                <Badge variant={am.variant}>{am.label}</Badge>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  )}
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>

        {/* Stage 4: Exposure & Payments */}
        <TabsContent value="stage4-exposure" className="mt-3 space-y-4">
          {!exposure ? (
            <EmptyState
              icon={<DollarSign className="h-5 w-5 text-slate-400" />}
              title="Exposure breakdown unavailable"
              description="No structured FinancialExposureBreakdown was persisted on this run."
            />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Ordered Goods & Invoiced Exposure</CardTitle>
                  <CardDescription className="text-xs">
                    Disjoint valuations at authoritative unit price (zero double-counting).
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <MetricRow label="PO Ordered Value" value={formatDecimalAmount(exposure.poOrderedValue, ccy)} />
                  <MetricRow label="Accepted Goods Value" value={formatDecimalAmount(exposure.acceptedGoodsValue, ccy)} tone="emerald" />
                  <MetricRow label="Quality-Pending Value" value={formatDecimalAmount(exposure.qualityPendingValue, ccy)} tone={isDecimalPositive(exposure.qualityPendingValue) ? 'amber' : 'default'} />
                  <MetricRow label="Rejected Goods Value" value={formatDecimalAmount(exposure.rejectedGoodsValue, ccy)} tone={isDecimalPositive(exposure.rejectedGoodsValue) ? 'red' : 'default'} />
                  <MetricRow label="Undelivered Goods Value" value={formatDecimalAmount(exposure.undeliveredGoodsValue, ccy)} />
                  <MetricRow label="Over-Delivered Value (Separate)" value={formatDecimalAmount(exposure.overDeliveredGoodsValue, ccy)} tone={isDecimalPositive(exposure.overDeliveredGoodsValue) ? 'amber' : 'default'} />
                  <MetricRow label="Gross Invoiced Base" value={formatDecimalAmount(exposure.grossInvoicedBaseAmount, ccy)} emphasis />
                  <MetricRow label="Credit Note Adjustments" value={formatDecimalAmount(exposure.creditNoteAdjustments, ccy)} />
                  <MetricRow label="Debit Note Adjustments" value={formatDecimalAmount(exposure.debitNoteAdjustments, ccy)} />
                  <MetricRow label="Net Invoiced Base" value={formatDecimalAmount(exposure.netInvoicedBaseAmount, ccy)} />
                  <MetricRow label="Invoiced Tax" value={formatDecimalAmount(exposure.invoicedTaxAmount, ccy)} />
                  <MetricRow label="Net Invoiced Total (incl. Tax)" value={formatDecimalAmount(exposure.netInvoicedTotalWithTax, ccy)} emphasis />
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Supported Payable, Holds & Settlement</CardTitle>
                  <CardDescription className="text-xs">
                    Authoritative backend Decimal partition — never recalculated in the browser.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <MetricRow label="Supported Payable" value={formatDecimalAmount(exposure.supportedPayable, ccy)} tone="emerald" emphasis />
                  <MetricRow label="Price Variance Hold" value={formatDecimalAmount(exposure.priceVarianceHold, ccy)} tone={isDecimalPositive(exposure.priceVarianceHold) ? 'red' : 'default'} />
                  <MetricRow label="Quality-Rejection Hold" value={formatDecimalAmount(exposure.qualityRejectionHold, ccy)} tone={isDecimalPositive(exposure.qualityRejectionHold) ? 'red' : 'default'} />
                  <MetricRow label="Quality-Pending Hold" value={formatDecimalAmount(exposure.qualityPendingHold, ccy)} tone={isDecimalPositive(exposure.qualityPendingHold) ? 'amber' : 'default'} />
                  <MetricRow label="Undelivered Quantity Hold" value={formatDecimalAmount(exposure.undeliveredQuantityHold, ccy)} />
                  <MetricRow label="Over-Delivery Hold" value={formatDecimalAmount(exposure.overDeliveryHold, ccy)} />
                  <MetricRow label="Excess Quantity Exposure" value={formatDecimalAmount(exposure.excessQuantityExposure, ccy)} />
                  <MetricRow label="Duplicate Invoice Exposure" value={formatDecimalAmount(exposure.duplicateInvoiceExposure, ccy)} />
                  <MetricRow label="Other Unresolved Exposure" value={formatDecimalAmount(exposure.otherUnresolvedExposure, ccy)} />
                  <MetricRow label="Total Recommended Hold" value={formatDecimalAmount(exposure.totalRecommendedHold, ccy)} tone={isDecimalPositive(exposure.totalRecommendedHold) ? 'red' : 'default'} emphasis />
                  <MetricRow label="Previously Paid (Confirmed)" value={formatDecimalAmount(exposure.previouslyPaidAmount, ccy)} />
                  <MetricRow label="Remaining Payable" value={formatDecimalAmount(exposure.remainingPayable, ccy)} tone="emerald" />
                  <MetricRow label="Potential Recovery (Overpayment)" value={formatDecimalAmount(exposure.potentialRecoveryAmount, ccy)} tone={isDecimalPositive(exposure.potentialRecoveryAmount) ? 'amber' : 'default'} />
                </CardContent>
              </Card>
            </div>
          )}

          {paymentRec && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  Payment Reconciliation ({paymentRec.payments.length} reference(s))
                </CardTitle>
                <CardDescription className="text-xs">
                  Confirmed: {formatDecimalAmount(paymentRec.confirmedPaidAmount, paymentRec.currency)} •
                  Pending: {formatDecimalAmount(paymentRec.pendingPaymentAmount, paymentRec.currency)} •
                  Reversed: {formatDecimalAmount(paymentRec.reversedOrCancelledAmount, paymentRec.currency)} •
                  Unallocated: {formatDecimalAmount(paymentRec.unallocatedPaymentAmount, paymentRec.currency)}
                </CardDescription>
              </CardHeader>
              <CardContent className="p-0 overflow-x-auto">
                {paymentRec.payments.length === 0 ? (
                  <div className="px-4 py-3 text-xs text-slate-500">
                    No payment references linked to this evaluation.
                  </div>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 border-y border-slate-200 text-[11px] font-medium text-slate-500">
                      <tr>
                        <th className="px-4 py-2">Payment Ref</th>
                        <th className="px-4 py-2">Source Status</th>
                        <th className="px-4 py-2">Classification</th>
                        <th className="px-4 py-2 text-right">Amount</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {paymentRec.payments.map((p) => {
                        const pm = paymentClassificationMeta(p.classification)
                        return (
                          <tr key={p.paymentId}>
                            <td className="px-4 py-2 font-mono">{p.paymentRef}</td>
                            <td className="px-4 py-2 text-slate-600">{p.paymentStatus}</td>
                            <td className="px-4 py-2">
                              <Badge variant={pm.variant}>{pm.label}</Badge>
                            </td>
                            <td className="px-4 py-2 text-right font-mono tabular-nums">
                              {formatDecimalAmount(p.paidAmount, p.currency)}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Rules & Findings */}
        <TabsContent value="rules" className="mt-3">
          {ruleResults.length === 0 ? (
            <EmptyState
              icon={<ClipboardList className="h-5 w-5 text-slate-400" />}
              title="No rule results recorded"
              description="No deterministic rule evaluations were attached to this snapshot."
            />
          ) : (
            <Card>
              <CardContent className="p-0 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-4 py-2">Rule</th>
                      <th className="px-4 py-2">Family</th>
                      <th className="px-4 py-2">Status / Severity</th>
                      <th className="px-4 py-2 text-right">Exposure</th>
                      <th className="px-4 py-2">Explanation</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {ruleResults.map((rr) => {
                      const rm = ruleStatusBadgeMeta(rr.status)
                      const sm = severityBadgeMeta(rr.severity)
                      return (
                        <tr key={rr.ruleId} className="hover:bg-slate-50/70">
                          <td className="px-4 py-2.5">
                            <div className="font-mono text-[11px] font-semibold text-slate-900">
                              {rr.ruleId}
                            </div>
                            <div className="text-[11px] text-slate-600">{rr.ruleName}</div>
                          </td>
                          <td className="px-4 py-2.5 text-slate-600">{rr.ruleFamily}</td>
                          <td className="px-4 py-2.5 space-x-1 whitespace-nowrap">
                            <Badge variant={rm.variant}>{rm.label}</Badge>
                            <Badge variant={sm.variant}>{sm.label}</Badge>
                          </td>
                          <td
                            className={`px-4 py-2.5 text-right font-mono tabular-nums ${
                              isDecimalNonZero(rr.calculatedExposure) ? 'text-red-700 font-semibold' : 'text-slate-500'
                            }`}
                          >
                            {formatDecimalAmount(rr.calculatedExposure, ccy)}
                          </td>
                          <td className="px-4 py-2.5 text-slate-700 max-w-md">{rr.explanation}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Unresolved Conditions */}
        <TabsContent value="unresolved" className="mt-3">
          {unresolved.length === 0 ? (
            <EmptyState
              icon={<CheckCircle2 className="h-5 w-5 text-emerald-500" />}
              title="No unresolved conditions"
              description="All evaluated evidence, currency, contract, and mapping checks resolved cleanly."
            />
          ) : (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  Unresolved Conditions ({unresolved.length} total, {blockingCount} blocking payable)
                </CardTitle>
              </CardHeader>
              <CardContent className="divide-y divide-slate-100 p-0">
                {unresolved.map((u, idx) => {
                  const sm = severityBadgeMeta(u.severity)
                  return (
                    <div key={`${u.code}-${idx}`} className="px-4 py-3 text-xs space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-semibold text-slate-900">{u.code}</span>
                        <Badge variant="slate">{u.category}</Badge>
                        <Badge variant={sm.variant}>{sm.label}</Badge>
                        {u.blocksPayable && <Badge variant="red">Blocks Payable</Badge>}
                        <span className="text-[11px] text-slate-500">{u.classification}</span>
                      </div>
                      <p className="text-slate-700">{u.message}</p>
                    </div>
                  )
                })}
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* Evidence & Trace */}
        <TabsContent value="trace" className="mt-3 grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Evidence Provenance ({provenance.length})</CardTitle>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              {provenance.length === 0 ? (
                <div className="px-4 py-3 text-xs text-slate-500">No evidence items recorded.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-y border-slate-200 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Type / Ref</th>
                      <th className="px-3 py-2">State</th>
                      <th className="px-3 py-2">Note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {provenance.map((ev, idx) => {
                      const em = evidenceStateBadgeMeta(ev.evidenceState)
                      return (
                        <tr key={`${ev.entityType}-${ev.entityId ?? idx}`}>
                          <td className="px-3 py-2 font-mono">
                            <div className="font-semibold text-slate-900">{ev.referenceCode}</div>
                            <div className="text-[10px] text-slate-500">{ev.entityType}</div>
                          </td>
                          <td className="px-3 py-2">
                            <Badge variant={em.variant}>{em.label}</Badge>
                          </td>
                          <td className="px-3 py-2 text-slate-600">{ev.note || '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Calculation Trace ({trace.length})</CardTitle>
            </CardHeader>
            <CardContent className="p-0 overflow-x-auto">
              {trace.length === 0 ? (
                <div className="px-4 py-3 text-xs text-slate-500">No calculation trace steps.</div>
              ) : (
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-y border-slate-200 text-[11px] font-medium text-slate-500">
                    <tr>
                      <th className="px-3 py-2">Step / Formula</th>
                      <th className="px-3 py-2">Precision</th>
                      <th className="px-3 py-2 text-right">Output</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {trace.map((ct) => (
                      <tr key={ct.stepId}>
                        <td className="px-3 py-2 font-mono">
                          <div className="font-semibold text-slate-900">{ct.stepId}</div>
                          <div className="text-[10px] text-slate-500">{ct.formulaId}</div>
                        </td>
                        <td className="px-3 py-2 font-mono text-[10px] text-slate-500">
                          {ct.decimalPrecision} ({ct.roundingMode})
                        </td>
                        <td className="px-3 py-2 text-right font-mono tabular-nums font-semibold">
                          {formatDecimalAmount(ct.outputAmount, ct.currency)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
