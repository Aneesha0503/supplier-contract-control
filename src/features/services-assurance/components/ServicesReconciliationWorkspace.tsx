import * as React from 'react'
import {
  CheckCircle2,
  Clock,
  FileText,
  Layers,
  Play,
  ShieldAlert,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import type { ApiError } from '@/types/api'
import type { ServiceEvaluationResponse, ServiceRuleStatus } from '@/types/servicesAssurance'
import {
  allocationBasisMeta,
  evidenceStateBadgeMeta,
  formatDecimalAmount,
  formatDecimalPercent,
  formatDecimalPlain,
  formatIsoTimestamp,
  fulfillmentStatusMeta,
  isDecimalNonZero,
  nextRecommendedAction,
  outcomeBadgeMeta,
  ruleStatusBadgeMeta,
  scopeLabel,
  slaStatusBadgeMeta,
} from '../utils/decimalDisplay'

interface ServicesReconciliationWorkspaceProps {
  evaluation: ServiceEvaluationResponse | null
  isLoading: boolean
  error: ApiError | Error | null
  onRetry?: () => void
  onOpenRunDialog?: () => void
  onBackToHistory?: () => void
}

function MetricRow({
  label,
  value,
  hint,
  tone = 'default',
}: {
  label: string
  value: string
  hint?: string
  tone?: 'default' | 'emerald' | 'amber' | 'red'
}) {
  const valClass =
    tone === 'emerald'
      ? 'text-emerald-700'
      : tone === 'amber'
        ? 'text-amber-700'
        : tone === 'red'
          ? 'text-red-700'
          : 'text-slate-900'
  return (
    <div className="flex items-start justify-between gap-4 border-b border-slate-100 py-2 last:border-b-0">
      <div className="min-w-0">
        <div className="text-xs font-medium text-slate-700">{label}</div>
        {hint && <div className="text-[11px] text-slate-500">{hint}</div>}
      </div>
      <div className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${valClass}`}>
        {value}
      </div>
    </div>
  )
}

export function ServicesReconciliationWorkspace({
  evaluation,
  isLoading,
  error,
  onRetry,
  onOpenRunDialog,
  onBackToHistory,
}: ServicesReconciliationWorkspaceProps) {
  const [findingFilter, setFindingFilter] = React.useState<ServiceRuleStatus | 'ALL' | 'ISSUES'>(
    'ISSUES'
  )

  if (isLoading) {
    return <LoadingState variant="detail" />
  }

  if (error) {
    return <ErrorState error={error} onRetry={onRetry} />
  }

  if (!evaluation) {
    return (
      <EmptyState
        title="No evaluation selected"
        description="Select a persisted evaluation from the Evaluation History tab or run a new Services Assurance evaluation to inspect backend-authoritative reconciliation details."
        icon={<Layers className="h-5 w-5" />}
        action={
          <div className="flex flex-wrap justify-center gap-2">
            {onBackToHistory && (
              <Button variant="outline" size="sm" onClick={onBackToHistory}>
                View Evaluation History
              </Button>
            )}
            {onOpenRunDialog && (
              <Button size="sm" onClick={onOpenRunDialog}>
                <Play className="h-3.5 w-3.5" />
                Run Evaluation
              </Button>
            )}
          </div>
        }
      />
    )
  }

  const outcome = outcomeBadgeMeta(evaluation.overallOutcome)
  const exp = evaluation.exposure
  const del = evaluation.delivery
  const pay = evaluation.paymentReconciliation
  const ccy = exp?.currency ?? evaluation.currency

  const filteredRules = evaluation.ruleResults.filter((r) => {
    if (findingFilter === 'ALL') return true
    if (findingFilter === 'ISSUES') return r.status !== 'PASS'
    return r.status === findingFilter
  })

  const issueCount = evaluation.ruleResults.filter((r) => r.status !== 'PASS').length

  return (
    <div className="space-y-5">
      {/* Authoritative Evaluation Header */}
      <Card>
        <CardContent className="p-5 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-semibold text-slate-900">
                  {evaluation.runCode}
                </span>
                <Badge variant="blue">{scopeLabel(evaluation.evaluationScope)}</Badge>
                <Badge variant={outcome.variant}>{outcome.label}</Badge>
                {evaluation.reusedExistingRun && (
                  <Badge variant="slate">Reused Existing Run</Badge>
                )}
              </div>
              <p className="text-xs text-slate-600">{evaluation.summary}</p>
            </div>
            <div className="text-right font-mono text-[11px] text-slate-500 space-y-0.5">
              <div>Rule v{evaluation.ruleVersion}</div>
              <div>Completeness: {formatDecimalPercent(evaluation.evidenceCompletenessPct)}</div>
              <div>Executed: {formatIsoTimestamp(evaluation.executedAt)}</div>
              <div>Fingerprint: {evaluation.evidenceFingerprint.slice(0, 12)}…</div>
            </div>
          </div>

          <div className="flex items-start gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
            <div>
              <span className="font-semibold text-slate-900">Recommended Next Step: </span>
              {nextRecommendedAction(evaluation)}
            </div>
          </div>
        </CardContent>
      </Card>

      <Tabs defaultValue="exposure">
        <TabsList className="flex-wrap h-auto">
          <TabsTrigger value="exposure">Exposure & Payments</TabsTrigger>
          <TabsTrigger value="delivery">Delivery & Acceptance</TabsTrigger>
          <TabsTrigger value="rates">Rates ({evaluation.rateResolutions.length})</TabsTrigger>
          <TabsTrigger value="invoices">
            Invoices ({evaluation.invoiceEvaluations.length})
          </TabsTrigger>
          <TabsTrigger value="sla">SLA ({evaluation.slaMeasurements.length})</TabsTrigger>
          <TabsTrigger value="findings">
            Findings ({issueCount}/{evaluation.ruleResults.length})
          </TabsTrigger>
          <TabsTrigger value="evidence">
            Evidence & Trace ({evaluation.evidenceItems.length})
          </TabsTrigger>
        </TabsList>

        {/* 1. Exposure & Payments */}
        <TabsContent value="exposure" className="space-y-4">
          {!exp ? (
            <EmptyState
              title="Exposure breakdown unavailable"
              description="The backend did not include a financial exposure snapshot for this evaluation."
            />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Service Value & Invoiced Exposure</CardTitle>
                  <CardDescription>
                    Backend-authoritative Python Decimal figures (displayed verbatim, zero browser
                    recalculation).
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <MetricRow
                    label="Contractual Service Value"
                    value={formatDecimalAmount(exp.contractualServiceValue, ccy)}
                  />
                  <MetricRow
                    label="Authorized Service Commitment"
                    value={formatDecimalAmount(exp.authorizedServiceCommitment, ccy)}
                  />
                  <MetricRow
                    label="Submitted Service Value"
                    value={formatDecimalAmount(exp.submittedServiceValue, ccy)}
                  />
                  <MetricRow
                    label="Accepted Service Value"
                    value={formatDecimalAmount(exp.acceptedServiceValue, ccy)}
                    tone="emerald"
                  />
                  <MetricRow
                    label="Pending Service Value"
                    value={formatDecimalAmount(exp.pendingServiceValue, ccy)}
                    hint="Awaiting buyer acceptance — not classified as excess or breach"
                    tone={isDecimalNonZero(exp.pendingServiceValue) ? 'amber' : 'default'}
                  />
                  <MetricRow
                    label="Rejected Service Value"
                    value={formatDecimalAmount(exp.rejectedServiceValue, ccy)}
                    hint="Not automatically a recoverable amount"
                    tone={isDecimalNonZero(exp.rejectedServiceValue) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Gross Service Invoice Amount"
                    value={formatDecimalAmount(exp.grossServiceInvoiceAmount, ccy)}
                  />
                  <MetricRow
                    label="Credit Note Adjustments"
                    value={formatDecimalAmount(exp.creditNoteAdjustments, ccy)}
                  />
                  <MetricRow
                    label="Debit Note Adjustments"
                    value={formatDecimalAmount(exp.debitNoteAdjustments, ccy)}
                  />
                  <MetricRow
                    label="Net Service Invoice Amount"
                    value={formatDecimalAmount(exp.invoiceAmount, ccy)}
                  />
                  <MetricRow
                    label="Service Tax Amount"
                    value={formatDecimalAmount(exp.serviceTaxAmount, ccy)}
                  />
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Supported Payable, Holds & Settlement</CardTitle>
                  <CardDescription>
                    Confirmed verified payments are strictly separated from estimated proportional
                    mixed-invoice allocations.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <MetricRow
                    label="Supported Invoice Amount"
                    value={formatDecimalAmount(exp.supportedInvoiceAmount, ccy)}
                    tone="emerald"
                  />
                  <MetricRow
                    label="Price Discrepancy Hold"
                    value={formatDecimalAmount(exp.priceDiscrepancy, ccy)}
                    tone={isDecimalNonZero(exp.priceDiscrepancy) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Pending Acceptance Hold"
                    value={formatDecimalAmount(exp.pendingAcceptanceHold, ccy)}
                    tone={isDecimalNonZero(exp.pendingAcceptanceHold) ? 'amber' : 'default'}
                  />
                  <MetricRow
                    label="Rejected Service Hold"
                    value={formatDecimalAmount(exp.rejectedServiceHold, ccy)}
                    tone={isDecimalNonZero(exp.rejectedServiceHold) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Excess Quantity Hold"
                    value={formatDecimalAmount(exp.excessQuantityHold, ccy)}
                    hint="Strictly billed qty above submitted/supported SES or milestone qty"
                    tone={isDecimalNonZero(exp.excessQuantityHold) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Unsupported Line Hold"
                    value={formatDecimalAmount(exp.unsupportedLineHold, ccy)}
                    hint="Missing SES ref, unresolved rate, or header-only invoice"
                    tone={isDecimalNonZero(exp.unsupportedLineHold) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Duplicate Invoice Exposure"
                    value={formatDecimalAmount(exp.duplicateInvoiceExposure, ccy)}
                    tone={isDecimalNonZero(exp.duplicateInvoiceExposure) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Total Recommended Hold"
                    value={formatDecimalAmount(exp.totalRecommendedHold, ccy)}
                    tone={isDecimalNonZero(exp.totalRecommendedHold) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Potential SLA Credit (Informational)"
                    value={formatDecimalAmount(exp.potentialSlaCredit, ccy)}
                    hint="NOT auto-deducted as an approved credit note"
                    tone={isDecimalNonZero(exp.potentialSlaCredit) ? 'amber' : 'default'}
                  />
                  <MetricRow
                    label="Confirmed Verified Payments"
                    value={formatDecimalAmount(exp.confirmedPayments, ccy)}
                    hint="Direct service & balanced explicit line-level allocations only"
                    tone="emerald"
                  />
                  <MetricRow
                    label="Estimated Service Payment Allocation"
                    value={formatDecimalAmount(exp.estimatedServicePaymentAmount, ccy)}
                    hint="ESTIMATED proportional split — NOT verified settlement evidence"
                    tone={isDecimalNonZero(exp.estimatedServicePaymentAmount) ? 'amber' : 'default'}
                  />
                  <MetricRow
                    label="Remaining Payable (Verified Basis)"
                    value={formatDecimalAmount(exp.remainingPayableExposure, ccy)}
                  />
                  <MetricRow
                    label="Remaining Payable (After Estimated Allocations)"
                    value={formatDecimalAmount(exp.estimatedRemainingPayableAfterEstimates, ccy)}
                    hint="Informational estimate only"
                  />
                  <MetricRow
                    label="Potential Recovery Exposure"
                    value={formatDecimalAmount(exp.potentialRecoveryExposure, ccy)}
                    tone={isDecimalNonZero(exp.potentialRecoveryExposure) ? 'red' : 'default'}
                  />
                </CardContent>
              </Card>
            </div>
          )}

          {/* Payment Attribution Table */}
          <Card>
            <CardHeader>
              <CardTitle>Payment Attribution & Settlement Evidence</CardTitle>
              <CardDescription>
                {pay
                  ? `Duplicate payments: ${formatDecimalAmount(pay.duplicatePaymentAmount, pay.currency)} • Unallocated supplier payments: ${formatDecimalAmount(pay.unallocatedPaymentAmount, pay.currency)}`
                  : 'No payment reconciliation snapshot available.'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!pay || pay.payments.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No invoice-linked payment references recorded for this evaluation.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Payment Ref</TableHead>
                        <TableHead>Allocation Basis</TableHead>
                        <TableHead>Source Paid</TableHead>
                        <TableHead>Service Share</TableHead>
                        <TableHead>Goods Share</TableHead>
                        <TableHead>Other Share</TableHead>
                        <TableHead>Delta</TableHead>
                        <TableHead>Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {pay.payments.map((p) => {
                        const meta = allocationBasisMeta(p.allocationBasis)
                        return (
                          <TableRow key={p.paymentId}>
                            <TableCell className="font-mono text-xs">{p.paymentRef}</TableCell>
                            <TableCell>
                              <Badge variant={meta.variant}>{meta.label}</Badge>
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalAmount(p.sourcePaidAmount, p.sourceCurrency)}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalAmount(p.allocatedServiceAmount, p.currency)}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalAmount(p.allocatedGoodsAmount, p.currency)}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalAmount(p.allocatedOtherAmount, p.currency)}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalPlain(p.allocationReconciliationDelta)}
                            </TableCell>
                            <TableCell className="text-xs">{p.status}</TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* 2. Delivery & Acceptance */}
        <TabsContent value="delivery" className="space-y-4">
          {!del ? (
            <EmptyState
              title="Delivery summary unavailable"
              description="No delivery and acceptance snapshot was returned for this evaluation."
            />
          ) : (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>Delivery & Acceptance Reconciliation</CardTitle>
                    <CardDescription>
                      Billing Model: {del.billingModel} (
                      {del.isQuantityBased ? 'Quantity-based' : 'Non-quantity / Milestone or Fixed'})
                    </CardDescription>
                  </div>
                  <Badge variant={fulfillmentStatusMeta(del.fulfillmentStatus).variant}>
                    {fulfillmentStatusMeta(del.fulfillmentStatus).label}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2">
                <div>
                  <MetricRow label="Due Date Used" value={del.dueDateUsed ?? 'Unavailable'} />
                  <MetricRow
                    label="Authorized Quantity"
                    value={
                      del.isQuantityBased
                        ? formatDecimalPlain(del.authorizedQty, del.uom)
                        : 'Not applicable'
                    }
                  />
                  <MetricRow
                    label="Submitted Quantity"
                    value={formatDecimalPlain(del.submittedQty, del.uom)}
                  />
                  <MetricRow
                    label="Accepted Quantity"
                    value={formatDecimalPlain(del.acceptedQty, del.uom)}
                    tone="emerald"
                  />
                  <MetricRow
                    label="Pending Quantity"
                    value={formatDecimalPlain(del.pendingQty, del.uom)}
                    tone={isDecimalNonZero(del.pendingQty) ? 'amber' : 'default'}
                  />
                  <MetricRow
                    label="Rejected Quantity"
                    value={formatDecimalPlain(del.rejectedQty, del.uom)}
                    tone={isDecimalNonZero(del.rejectedQty) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Excess Submitted Quantity"
                    value={formatDecimalPlain(del.excessSubmittedQty, del.uom)}
                    tone={isDecimalNonZero(del.excessSubmittedQty) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Completion"
                    value={formatDecimalPercent(del.completionPct)}
                  />
                </div>
                <div>
                  <MetricRow label="Active SES Count" value={String(del.activeSesCount)} />
                  <MetricRow label="Duplicate SES Count" value={String(del.duplicateSesCount)} />
                  <MetricRow
                    label="Superseded / Reversed SES"
                    value={`${del.supersededSesCount} / ${del.reversedSesCount}`}
                  />
                  <MetricRow
                    label="Milestones (Accepted / Total)"
                    value={`${del.milestonesAccepted} / ${del.milestonesTotal}`}
                  />
                  <MetricRow
                    label="Overdue Milestones"
                    value={String(del.overdueMilestoneCount)}
                    tone={del.overdueMilestoneCount > 0 ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Timesheet Approved Hours"
                    value={formatDecimalPlain(del.timesheetApprovedHours, 'HR')}
                  />
                  <MetricRow
                    label="Timesheet Mismatch Hours"
                    value={formatDecimalPlain(del.timesheetMismatchHours, 'HR')}
                    tone={isDecimalNonZero(del.timesheetMismatchHours) ? 'red' : 'default'}
                  />
                  <MetricRow
                    label="Missing Completion Evidence"
                    value={String(del.missingCompletionEvidenceCount)}
                  />
                </div>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        {/* 3. Rates */}
        <TabsContent value="rates">
          <Card>
            <CardHeader>
              <CardTitle>Contractual Rate Resolutions</CardTitle>
              <CardDescription>
                Resolved deterministically by service date, plant specificity, UOM, tier, and
                overtime multiplier.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {evaluation.rateResolutions.length === 0 ? (
                <p className="text-xs text-slate-500">No rate resolutions recorded.</p>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Target</TableHead>
                        <TableHead>Service Code</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Basis</TableHead>
                        <TableHead>Authoritative Rate</TableHead>
                        <TableHead>Source Rate</TableHead>
                        <TableHead>Blocks Payable</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {evaluation.rateResolutions.map((r) => (
                        <TableRow key={r.targetKey}>
                          <TableCell className="font-mono text-xs">{r.targetKey}</TableCell>
                          <TableCell className="font-mono text-xs">{r.serviceCode}</TableCell>
                          <TableCell className="text-xs">{r.resolutionStatus}</TableCell>
                          <TableCell className="text-xs">{r.rateBasis}</TableCell>
                          <TableCell className="font-mono text-xs">
                            {formatDecimalAmount(r.authoritativeRate, r.currency)}
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            {formatDecimalAmount(r.sourceUnitRate, r.currency)}
                          </TableCell>
                          <TableCell>
                            <Badge variant={r.blocksPayable ? 'red' : 'emerald'}>
                              {r.blocksPayable ? 'Yes' : 'No'}
                            </Badge>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* 4. Invoices & Mixed Allocation */}
        <TabsContent value="invoices" className="space-y-4">
          {evaluation.mixedInvoiceAllocations.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Mixed Goods & Services Invoice Allocations</CardTitle>
                <CardDescription>
                  Goods and Services lines remain strictly separated; line subtotals reconcile to
                  the single canonical invoice header.
                </CardDescription>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Invoice</TableHead>
                      <TableHead>Header Subtotal</TableHead>
                      <TableHead>Service Lines</TableHead>
                      <TableHead>Goods Lines</TableHead>
                      <TableHead>Other Lines</TableHead>
                      <TableHead>Delta</TableHead>
                      <TableHead>Balanced</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {evaluation.mixedInvoiceAllocations.map((m) => (
                      <TableRow key={m.invoiceId}>
                        <TableCell className="font-mono text-xs">{m.invoiceNumber}</TableCell>
                        <TableCell className="font-mono text-xs">
                          {formatDecimalAmount(m.headerSignedSubtotal, m.currency)}
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {formatDecimalAmount(m.serviceLinesSubtotal, m.currency)}
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {formatDecimalAmount(m.goodsLinesSubtotal, m.currency)}
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {formatDecimalAmount(m.otherLinesSubtotal, m.currency)}
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {formatDecimalPlain(m.reconciliationDelta)}
                        </TableCell>
                        <TableCell>
                          <Badge variant={m.isBalanced ? 'emerald' : 'red'}>
                            {m.isBalanced ? 'Balanced' : 'Mismatch'}
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Evaluated Service Invoices & Memos</CardTitle>
            </CardHeader>
            <CardContent>
              {evaluation.invoiceEvaluations.length === 0 ? (
                <p className="text-xs text-slate-500">No service invoices linked to this evaluation.</p>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Invoice #</TableHead>
                        <TableHead>Type / Domain</TableHead>
                        <TableHead>Service Billed</TableHead>
                        <TableHead>Supported</TableHead>
                        <TableHead>Hold</TableHead>
                        <TableHead>Flags</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {evaluation.invoiceEvaluations.map((inv) => (
                        <TableRow key={inv.invoiceId}>
                          <TableCell className="font-mono text-xs">{inv.invoiceNumber}</TableCell>
                          <TableCell className="text-xs">
                            {inv.documentType} / {inv.invoiceDomain}
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            {formatDecimalAmount(inv.serviceBilledBase, inv.currency)}
                          </TableCell>
                          <TableCell className="font-mono text-xs text-emerald-700">
                            {formatDecimalAmount(inv.supportedInvoiceAmount, inv.currency)}
                          </TableCell>
                          <TableCell className="font-mono text-xs text-red-700">
                            {formatDecimalAmount(inv.recommendedHold, inv.currency)}
                          </TableCell>
                          <TableCell className="space-x-1">
                            {inv.isDuplicate && <Badge variant="red">Duplicate</Badge>}
                            {inv.currencyMismatch && <Badge variant="amber">FX Mismatch</Badge>}
                            {!inv.isDuplicate && !inv.currencyMismatch && (
                              <span className="text-xs text-slate-400">—</span>
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* 5. SLA */}
        <TabsContent value="sla">
          <Card>
            <CardHeader>
              <CardTitle>SLA Measurements & Credit Eligibility</CardTitle>
              <CardDescription>
                Evaluated deterministically with contractual reopen policies, approved pauses only,
                and overlapping-incident credit deduplication.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {evaluation.slaMeasurements.length === 0 ? (
                <p className="text-xs text-slate-500">
                  No SLA incidents or measurements evaluated for this scope.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Incident</TableHead>
                        <TableHead>SLA / Metric</TableHead>
                        <TableHead>Net / Threshold</TableHead>
                        <TableHead>Paused (Appr / Unappr)</TableHead>
                        <TableHead>Reopen Policy</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Potential Credit</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {evaluation.slaMeasurements.map((s, idx) => {
                        const meta = slaStatusBadgeMeta(s.breachStatus)
                        return (
                          <TableRow key={`${s.incidentId ?? 'periodic'}-${s.slaDefinitionId ?? idx}-${idx}`}>
                            <TableCell className="font-mono text-xs">
                              {s.incidentRef ?? 'Periodic'}
                            </TableCell>
                            <TableCell className="text-xs">
                              <div className="font-medium">{s.slaDefinitionRef ?? 'Missing Def'}</div>
                              <div className="text-[11px] text-slate-500">{s.measurementType}</div>
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalPlain(s.netElapsedHours ?? s.measuredValue)} /{' '}
                              {formatDecimalPlain(s.applicableThreshold)}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalPlain(s.pausedHours)}h /{' '}
                              {formatDecimalPlain(s.unapprovedPausedHours)}h
                            </TableCell>
                            <TableCell className="text-xs">
                              {s.reopenPolicyApplied ?? (s.isReopened ? 'Missing' : 'N/A')}
                            </TableCell>
                            <TableCell>
                              <Badge variant={meta.variant}>{meta.label}</Badge>
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {formatDecimalAmount(s.potentialCreditAmount, s.creditCurrency)}
                              {s.creditDeduplicated && (
                                <span className="ml-1 text-[10px] text-slate-500">(dedup)</span>
                              )}
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* 6. Findings */}
        <TabsContent value="findings">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Deterministic Rule Findings</CardTitle>
                  <CardDescription>
                    {issueCount} non-passing rule(s) out of {evaluation.ruleResults.length} evaluated.
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(['ISSUES', 'ALL', 'FAIL', 'REVIEW_REQUIRED', 'INSUFFICIENT_EVIDENCE', 'WARNING'] as const).map(
                    (f) => (
                      <Button
                        key={f}
                        size="sm"
                        variant={findingFilter === f ? 'default' : 'outline'}
                        onClick={() => setFindingFilter(f)}
                        className="h-7 text-[11px]"
                      >
                        {f === 'ISSUES' ? `Issues (${issueCount})` : f.replace(/_/g, ' ')}
                      </Button>
                    )
                  )}
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {filteredRules.length === 0 ? (
                <p className="text-xs text-slate-500">No rules match the active status filter.</p>
              ) : (
                <div className="space-y-2">
                  {filteredRules.map((r) => {
                    const meta = ruleStatusBadgeMeta(r.status)
                    return (
                      <div
                        key={r.ruleId}
                        className="rounded-md border border-slate-200 p-3 text-xs space-y-1"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono font-semibold text-slate-900">
                              {r.ruleId}
                            </span>
                            <span className="font-medium text-slate-700">{r.ruleName}</span>
                            <Badge variant={meta.variant}>{meta.label}</Badge>
                            <Badge variant="slate">{r.severity}</Badge>
                          </div>
                          {isDecimalNonZero(r.calculatedExposure) && (
                            <span className="font-mono font-semibold text-red-700">
                              {formatDecimalAmount(r.calculatedExposure, ccy)}
                            </span>
                          )}
                        </div>
                        <p className="text-slate-600">{r.explanation}</p>
                        {r.missingEvidence.length > 0 && (
                          <p className="text-[11px] text-amber-800">
                            Missing evidence: {r.missingEvidence.join('; ')}
                          </p>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* 7. Evidence & Trace */}
        <TabsContent value="evidence" className="space-y-4">
          {evaluation.unresolvedConditions.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-amber-600" />
                  Unresolved Conditions ({evaluation.unresolvedConditions.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {evaluation.unresolvedConditions.map((c, idx) => (
                  <div
                    key={`${c.code}-${idx}`}
                    className="flex items-start justify-between gap-3 rounded border border-amber-200 bg-amber-50/40 px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-mono font-semibold text-slate-900">{c.code}</span>
                      <p className="text-slate-700 mt-0.5">{c.message}</p>
                    </div>
                    <Badge variant={c.blocksPayable ? 'red' : 'amber'}>
                      {c.blocksPayable ? 'Blocks Payable' : c.classification}
                    </Badge>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-slate-600" />
                  Evidence Provenance ({evaluation.evidenceItems.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 max-h-96 overflow-y-auto">
                {evaluation.evidenceItems.length === 0 ? (
                  <p className="text-xs text-slate-500">No evidence items recorded.</p>
                ) : (
                  evaluation.evidenceItems.map((item, idx) => {
                    const meta = evidenceStateBadgeMeta(item.evidenceState)
                    return (
                      <div
                        key={`${item.entityType}-${item.entityId ?? idx}-${idx}`}
                        className="flex items-start justify-between gap-2 border-b border-slate-100 pb-2 text-xs last:border-b-0"
                      >
                        <div className="min-w-0">
                          <div className="font-mono font-medium text-slate-900">
                            {item.entityType}: {item.referenceCode}
                          </div>
                          {item.note && <div className="text-[11px] text-slate-500">{item.note}</div>}
                        </div>
                        <Badge variant={meta.variant}>{meta.label}</Badge>
                      </div>
                    )
                  })
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Clock className="h-4 w-4 text-slate-600" />
                  Calculation Trace ({evaluation.calculationTrace.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 max-h-96 overflow-y-auto">
                {evaluation.calculationTrace.length === 0 ? (
                  <p className="text-xs text-slate-500">No calculation trace entries recorded.</p>
                ) : (
                  evaluation.calculationTrace.map((t) => (
                    <div
                      key={t.stepId}
                      className="rounded border border-slate-200 bg-slate-50/60 p-2.5 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-slate-900">
                          {t.stepId} • {t.formulaId}
                        </span>
                        <span className="font-mono text-blue-700">
                          {formatDecimalAmount(t.outputAmount, t.currency)}
                        </span>
                      </div>
                      <div className="font-mono text-[10px] text-slate-500">
                        {t.decimalPrecision} • {t.roundingMode} • {t.ruleVersion}
                      </div>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  )
}
