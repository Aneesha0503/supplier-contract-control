import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { StatusBadge } from './StatusBadge'
import { formatCurrency, formatDate, formatNumber, formatPercent } from '@/domain/formatters'
import type { ReconciliationState, ReconciliationStepCheck } from '@/types/extensions'
import type { PartialGrnBreakdownDto } from '@/services/reconciliationService'

interface ReconciliationChainDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  referenceCode: string
  title: string
  subtitle: string
  overallState: ReconciliationState
  financialDeltaUsd: number
  contractId: string
  steps: ReconciliationStepCheck[]
  partialDelivery?: PartialGrnBreakdownDto
}

export function ReconciliationChainDialog({
  open,
  onOpenChange,
  referenceCode,
  title,
  subtitle,
  overallState,
  financialDeltaUsd,
  contractId,
  steps,
  partialDelivery,
}: ReconciliationChainDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <div className="flex flex-wrap items-center gap-2 mb-1">
            <span className="font-mono text-xs font-semibold text-slate-500">{referenceCode}</span>
            <StatusBadge status={overallState} />
            <span className="text-xs font-semibold text-slate-700 tabular-nums">
              Commercial Variance:{' '}
              <span className={financialDeltaUsd > 0 ? 'text-red-700' : 'text-emerald-700'}>
                {formatCurrency(financialDeltaUsd)}
              </span>
            </span>
          </div>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{subtitle}</DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          {steps.map((step, index) => (
            <div
              key={step.stageKey}
              className={`rounded-md border p-3.5 ${
                step.state === 'Mismatched' || step.state === 'Missing Evidence'
                  ? 'border-red-200 bg-red-50/30'
                  : step.state === 'Pending Evidence'
                    ? 'border-amber-200 bg-amber-50/30'
                    : 'border-slate-200 bg-slate-50/40'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
                <div className="flex items-center gap-2">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-900 text-[10px] font-semibold text-white tabular-nums">
                    {index + 1}
                  </span>
                  <span className="text-xs font-semibold text-slate-900">{step.stageLabel}</span>
                </div>
                <StatusBadge status={step.state} />
              </div>

              <div className="grid gap-2 sm:grid-cols-[1fr_auto_1fr] items-center">
                <div className="rounded border border-slate-200 bg-white px-3 py-2">
                  <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                    {step.leftSourceLabel}
                  </div>
                  <div className="mt-0.5 text-xs font-semibold text-slate-900 tabular-nums">
                    {step.leftValue}
                  </div>
                </div>
                <ArrowRight className="hidden sm:block h-4 w-4 text-slate-400" />
                <div className="rounded border border-slate-200 bg-white px-3 py-2">
                  <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                    {step.rightSourceLabel}
                  </div>
                  <div className="mt-0.5 text-xs font-semibold text-slate-900 tabular-nums">
                    {step.rightValue}
                  </div>
                </div>
              </div>

              <p className="mt-2 text-xs text-slate-600">{step.varianceNote}</p>
            </div>
          ))}
        </div>

        {partialDelivery && (
          <div className="rounded-md border border-slate-200 bg-slate-50/60 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h4 className="text-xs font-semibold text-slate-900">
                  Partial Delivery & Multi-GRN Reconciliation ({partialDelivery.poNumber})
                </h4>
                <p className="text-[11px] text-slate-500">
                  {partialDelivery.summary.grnCount} partial shipments • Ordered{' '}
                  {formatNumber(partialDelivery.summary.orderedQty)} {partialDelivery.uom} • Accepted{' '}
                  {formatNumber(partialDelivery.summary.totalAcceptedQty)} ({formatPercent(partialDelivery.summary.fulfillmentPct)})
                  {partialDelivery.summary.openBackorderQty > 0
                    ? ` • Open Backorder: ${formatNumber(partialDelivery.summary.openBackorderQty)} ${partialDelivery.uom}`
                    : ''}
                  {partialDelivery.summary.overbilledQty > 0
                    ? ` • Overbilled Qty: ${formatNumber(partialDelivery.summary.overbilledQty)} ${partialDelivery.uom}`
                    : ''}
                </p>
              </div>
            </div>

            <div className="overflow-x-auto rounded border border-slate-200 bg-white">
              <table className="w-full text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-[10px] uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-2.5 py-2 text-left">GRN / BOL</th>
                    <th className="px-2.5 py-2 text-left">Date</th>
                    <th className="px-2.5 py-2 text-right">Rec / Acc / Rej</th>
                    <th className="px-2.5 py-2 text-left">Invoice Line</th>
                    <th className="px-2.5 py-2 text-right">Billed Qty</th>
                    <th className="px-2.5 py-2 text-left">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {partialDelivery.deliveries.map((del) => (
                    <tr key={del.grnNumber}>
                      <td className="px-2.5 py-2 font-mono text-[11px]">
                        <div className="font-semibold text-slate-900">{del.grnNumber}</div>
                        <div className="text-slate-400">{del.bolRef}</div>
                      </td>
                      <td className="px-2.5 py-2 tabular-nums whitespace-nowrap text-slate-600">
                        {formatDate(del.deliveryDate)}
                      </td>
                      <td className="px-2.5 py-2 text-right tabular-nums whitespace-nowrap">
                        {formatNumber(del.receivedQty)} /{' '}
                        <strong className="text-slate-900">{formatNumber(del.acceptedQty)}</strong> /{' '}
                        <span className={del.rejectedQty > 0 ? 'font-semibold text-red-700' : 'text-slate-400'}>
                          {formatNumber(del.rejectedQty)}
                        </span>
                      </td>
                      <td className="px-2.5 py-2 font-mono text-[11px] text-slate-700">
                        {del.invoiceRef}
                      </td>
                      <td
                        className={`px-2.5 py-2 text-right font-semibold tabular-nums ${
                          del.invoicedQty > del.acceptedQty ? 'text-red-700' : 'text-slate-800'
                        }`}
                      >
                        {formatNumber(del.invoicedQty)}
                      </td>
                      <td className="px-2.5 py-2">
                        <StatusBadge status={del.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Close
          </Button>
          <Button variant="outline" asChild>
            <Link to={`/contracts/${contractId}`}>Inspect Contract</Link>
          </Button>
          <Button asChild>
            <Link to="/assurance-cases">Open Assurance Cases</Link>
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
