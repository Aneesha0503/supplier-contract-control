import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Briefcase,
  CheckCircle2,
  ExternalLink,
  FileCheck2,
  FileText,
  FlaskConical,
  Mail,
  Package,
  Paperclip,
  Receipt,
  ShieldCheck,
  X,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { formatCurrency } from '@/domain/formatters'
import { sccSourceAdapter } from '@/integrations/sccSourceAdapter'
import type { AiCitation } from '@/types/platformWorkspaces'

interface SourceEvidenceDrawerProps {
  citation: AiCitation | null
  onClose: () => void
}

function getCitationIcon(type: AiCitation['type']) {
  switch (type) {
    case 'Contract':
      return <FileText className="h-4 w-4 text-blue-700" />
    case 'Purchase Order':
    case 'Goods Receipt':
      return <Package className="h-4 w-4 text-indigo-700" />
    case 'Invoice':
      return <Receipt className="h-4 w-4 text-amber-700" />
    case 'Quality NCR':
      return <FlaskConical className="h-4 w-4 text-red-700" />
    case 'Email':
      return <Mail className="h-4 w-4 text-sky-700" />
    case 'Document':
      return <FileCheck2 className="h-4 w-4 text-teal-700" />
    case 'Assurance Case':
      return <Briefcase className="h-4 w-4 text-emerald-700" />
  }
}

export function SourceEvidenceDrawer({ citation, onClose }: SourceEvidenceDrawerProps) {
  const navigate = useNavigate()

  const resolved = React.useMemo(
    () => (citation ? sccSourceAdapter.resolveCitationRecord(citation) : null),
    [citation]
  )

  if (!citation || !resolved) return null

  return (
    <aside
      aria-label="In-place source evidence inspector"
      className="flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden shadow-xs h-full"
    >
      {/* Top Drawer Header */}
      <div className="flex items-start justify-between gap-2 border-b border-slate-200 bg-slate-50/80 px-3.5 py-2.5">
        <div className="min-w-0 flex items-start gap-2">
          <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-slate-200 bg-white">
            {getCitationIcon(citation.type)}
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-xs font-semibold text-slate-900 truncate">
                {citation.reference}
              </span>
              <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                {citation.type}
              </span>
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500 truncate">
              {citation.sourceSystem}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close source evidence drawer"
          className="rounded p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700 cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Provenance Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-white px-3.5 py-2 text-[10px]">
        <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
          <ShieldCheck className="h-3.5 w-3.5" />
          Read-Only Adapter Lookup
        </span>
        <span className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-medium text-slate-600">
          Simulated / Mock Record
        </span>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 overflow-y-auto px-3.5 py-3 space-y-3.5 max-h-[calc(100vh-14.5rem)] text-xs">
        {/* Cited Excerpt Callout */}
        <div className="rounded-md border border-blue-200 bg-blue-50/50 p-2.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-blue-800">
            Cited Excerpt in Finding
          </div>
          <p className="mt-1 text-xs text-slate-800 leading-relaxed">{citation.excerpt}</p>
        </div>

        {/* Kind-specific Real Source Record Content */}
        {resolved.kind === 'Contract' && (
          <div className="space-y-3">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-900">{resolved.contract.title}</div>
              <div className="text-[11px] text-slate-500">
                {resolved.contract.supplierName} ({resolved.contract.supplierCode})
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
              <div>
                <div className="text-slate-400">Total Value</div>
                <div className="font-semibold text-slate-900 tabular-nums">
                  {formatCurrency(resolved.contract.totalContractValueUsd)}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Compliance Score</div>
                <div className="font-semibold text-slate-900 tabular-nums">
                  {resolved.contract.complianceScorePct}%
                </div>
              </div>
              <div>
                <div className="text-slate-400">Term Dates</div>
                <div className="font-medium text-slate-700">
                  {resolved.contract.effectiveDate} → {resolved.contract.expirationDate}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Payment Terms</div>
                <div className="font-medium text-slate-700">{resolved.contract.paymentTerms}</div>
              </div>
            </div>

            {resolved.dmsDocument && (
              <div className="rounded-md border border-emerald-200 bg-emerald-50/40 p-2.5 text-[11px] space-y-1">
                <div className="flex items-center gap-1.5 font-semibold text-emerald-900">
                  <FileCheck2 className="h-3.5 w-3.5 text-emerald-700" />
                  ApexDMS Executed Source ({resolved.dmsDocument.dmsDocId})
                </div>
                <div className="font-mono text-[10px] text-slate-700 truncate">
                  {resolved.dmsDocument.fileName} ({resolved.dmsDocument.version})
                </div>
                <div className="font-mono text-[10px] text-slate-500">
                  SHA-256: {resolved.dmsDocument.sha256Preview}
                </div>
              </div>
            )}

            <div className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                Governing Obligations ({resolved.contract.obligations.length})
              </div>
              {resolved.contract.obligations.map((ob) => {
                const hint = resolved.matchedClauseHint?.toLowerCase() ?? ''
                const isHighlighted =
                  hint.length > 0 &&
                  (ob.clauseRef.toLowerCase().includes(hint.replace('§', '').trim()) ||
                    hint.includes(ob.clauseRef.toLowerCase().replace('sec ', '').trim()))
                return (
                  <div
                    key={ob.id}
                    className={`rounded-md border p-2.5 space-y-1 ${
                      isHighlighted
                        ? 'border-blue-400 bg-blue-50/50 ring-1 ring-blue-200'
                        : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-slate-900">
                        {ob.clauseRef}
                      </span>
                      <StatusBadge status={ob.status} />
                    </div>
                    <div className="font-medium text-slate-800">{ob.title}</div>
                    <div className="text-[11px] text-slate-600">
                      <span className="font-medium text-slate-700">Threshold:</span> {ob.threshold}
                    </div>
                    <div className="text-[11px] text-slate-600">
                      <span className="font-medium text-slate-700">Observed:</span>{' '}
                      {ob.actualPerformance}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      Remedy: {ob.financialPenaltyRule}
                    </div>
                  </div>
                )
              })}
            </div>

            {resolved.contract.priceSchedule.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Contract Price Schedule
                </div>
                <div className="rounded-md border border-slate-200 divide-y divide-slate-100">
                  {resolved.contract.priceSchedule.map((ps) => (
                    <div key={ps.id} className="p-2 text-[11px] flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-slate-900">{ps.skuCode}</div>
                        <div className="text-slate-500 truncate">{ps.description}</div>
                      </div>
                      <div className="text-right shrink-0 tabular-nums">
                        <div className="text-slate-700">
                          Contract: <strong>{formatCurrency(ps.contractedUnitPriceUsd)}</strong>/{ps.uom}
                        </div>
                        <div
                          className={
                            ps.latestInvoicedUnitPriceUsd > ps.contractedUnitPriceUsd
                              ? 'text-red-700 font-semibold'
                              : 'text-emerald-700'
                          }
                        >
                          Latest: {formatCurrency(ps.latestInvoicedUnitPriceUsd)}/{ps.uom}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {resolved.kind === 'Purchase Order' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="font-semibold text-slate-900">{resolved.po.supplierName}</div>
              <StatusBadge status={resolved.po.status} />
            </div>
            <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
              <div>
                <div className="text-slate-400">Contract</div>
                <div className="font-mono font-semibold text-slate-800">{resolved.po.contractNumber}</div>
              </div>
              <div>
                <div className="text-slate-400">Plant</div>
                <div className="font-medium text-slate-800">{resolved.po.plant}</div>
              </div>
              <div>
                <div className="text-slate-400">Ordered</div>
                <div className="font-semibold text-slate-900 tabular-nums">
                  {resolved.po.orderedQty.toLocaleString()} @ {formatCurrency(resolved.po.unitPriceUsd)}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Expected Delivery</div>
                <div className="font-medium text-slate-800">{resolved.po.expectedDeliveryDate}</div>
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                PO Line Items ({resolved.po.lineItems.length})
              </div>
              {resolved.po.lineItems.map((li) => (
                <div key={li.lineNumber} className="rounded-md border border-slate-200 p-2 text-[11px]">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-slate-900">
                      #{li.lineNumber} {li.skuCode}
                    </span>
                    <span className="font-semibold text-slate-800 tabular-nums">
                      {formatCurrency(li.lineTotalUsd)}
                    </span>
                  </div>
                  <div className="text-slate-600">{li.materialDescription}</div>
                  <div className="mt-1 text-slate-500 tabular-nums">
                    Ordered {li.orderedQty.toLocaleString()} {li.uom} • Received{' '}
                    {li.receivedQty.toLocaleString()} {li.uom}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {resolved.kind === 'Goods Receipt' && (
          <div className="space-y-3">
            {resolved.grnAudit && (
              <>
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">{resolved.grnAudit.supplierName}</div>
                  <StatusBadge status={resolved.grnAudit.matchStatus} />
                </div>
                <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
                  <div>
                    <div className="text-slate-400">PO / Invoice</div>
                    <div className="font-mono font-semibold text-slate-800">
                      {resolved.grnAudit.poNumber}
                    </div>
                    <div className="font-mono text-[10px] text-slate-500">
                      {resolved.grnAudit.invoiceNumber}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Received Date</div>
                    <div className="font-medium text-slate-800">{resolved.grnAudit.receivedDate}</div>
                    <div className="text-[10px] text-slate-500">{resolved.grnAudit.plant}</div>
                  </div>
                  <div>
                    <div className="text-slate-400">Quantities (Ord / Acc / Rej)</div>
                    <div className="font-semibold text-slate-900 tabular-nums">
                      {resolved.grnAudit.orderedQty.toLocaleString()} /{' '}
                      <span className="text-emerald-700">
                        {resolved.grnAudit.acceptedQty.toLocaleString()}
                      </span>{' '}
                      /{' '}
                      <span className={resolved.grnAudit.rejectedQty > 0 ? 'text-red-700' : 'text-slate-500'}>
                        {resolved.grnAudit.rejectedQty.toLocaleString()}
                      </span>
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Financial Variance</div>
                    <div className="font-semibold text-red-700 tabular-nums">
                      {formatCurrency(resolved.grnAudit.varianceUsd)}
                    </div>
                  </div>
                </div>
              </>
            )}

            {resolved.qmsLot && (
              <div className="rounded-md border border-slate-200 bg-white p-2.5 text-[11px] space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-slate-900">
                    QMS Lot {resolved.qmsLot.lotNumber}
                  </span>
                  <StatusBadge status={resolved.qmsLot.disposition} />
                </div>
                <div className="text-slate-600">
                  Required Spec: <strong className="text-slate-800">{resolved.qmsLot.requiredSpec}</strong>
                </div>
                <div className="text-slate-600">
                  Measured Spec: <strong className="text-slate-800">{resolved.qmsLot.measuredSpec}</strong>
                </div>
                <div className="text-[10px] text-slate-500">
                  Inspector: {resolved.qmsLot.inspector} • Cert: {resolved.qmsLot.certificateRef}
                </div>
              </div>
            )}
          </div>
        )}

        {resolved.kind === 'Invoice' && (
          <div className="space-y-3">
            {resolved.invoice && (
              <>
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">{resolved.invoice.supplierName}</div>
                  <StatusBadge status={resolved.invoice.paymentStatus} />
                </div>
                <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
                  <div>
                    <div className="text-slate-400">Contracted Amount</div>
                    <div className="font-semibold text-slate-900 tabular-nums">
                      {formatCurrency(resolved.invoice.contractedAmountUsd)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Invoiced Amount</div>
                    <div className="font-semibold text-red-700 tabular-nums">
                      {formatCurrency(resolved.invoice.invoiceAmountUsd)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Detected Variance</div>
                    <div className="font-bold text-red-700 tabular-nums">
                      +{formatCurrency(resolved.invoice.varianceUsd)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Invoice Status</div>
                    <div className="mt-0.5">
                      <StatusBadge status={resolved.invoice.invoiceStatus} />
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">PO / Contract</div>
                    <div className="font-mono text-slate-800">{resolved.invoice.poNumber}</div>
                    <div className="font-mono text-[10px] text-slate-500">
                      {resolved.invoice.contractNumber}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Invoice / Due Date</div>
                    <div className="text-slate-700">
                      {resolved.invoice.invoiceDate} / {resolved.invoice.dueDate}
                    </div>
                  </div>
                </div>
              </>
            )}

            {resolved.grnAudit && (
              <div className="rounded-md border border-slate-200 p-2.5 text-[11px] space-y-1">
                <div className="font-semibold text-slate-800">
                  4-Way Unit Rate Check ({resolved.grnAudit.materialSku})
                </div>
                <div className="flex justify-between text-slate-600 tabular-nums">
                  <span>Contracted Unit Price</span>
                  <strong className="text-slate-900">
                    {formatCurrency(resolved.grnAudit.contractedUnitPriceUsd)}
                  </strong>
                </div>
                <div className="flex justify-between text-slate-600 tabular-nums">
                  <span>Invoiced Unit Price</span>
                  <strong className="text-red-700">
                    {formatCurrency(resolved.grnAudit.invoicedUnitPriceUsd)}
                  </strong>
                </div>
                <div className="flex justify-between text-slate-600 tabular-nums">
                  <span>Accepted / Ordered Qty</span>
                  <strong className="text-slate-900">
                    {resolved.grnAudit.acceptedQty.toLocaleString()} /{' '}
                    {resolved.grnAudit.orderedQty.toLocaleString()}
                  </strong>
                </div>
              </div>
            )}
          </div>
        )}

        {resolved.kind === 'Quality NCR' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="font-semibold text-slate-900">{resolved.ncr.supplierName}</div>
              <StatusBadge status={resolved.ncr.severity} />
            </div>
            <div className="rounded-md border border-red-200 bg-red-50/40 p-2.5 text-[11px] space-y-1">
              <div className="font-semibold text-red-900">
                {resolved.ncr.defectCategory} — {resolved.ncr.status}
              </div>
              <p className="text-slate-700 leading-relaxed">{resolved.ncr.defectDetails}</p>
            </div>
            <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
              <div>
                <div className="text-slate-400">Rejected Qty</div>
                <div className="font-semibold text-red-700 tabular-nums">
                  {resolved.ncr.rejectedQty.toLocaleString()} units
                </div>
              </div>
              <div>
                <div className="text-slate-400">Est. Scrap Exposure</div>
                <div className="font-semibold text-red-700 tabular-nums">
                  {formatCurrency(resolved.ncr.estimatedScrapUsd)}
                </div>
              </div>
              <div>
                <div className="text-slate-400">PO / GRN</div>
                <div className="font-mono text-slate-800">{resolved.ncr.poNumber}</div>
                <div className="font-mono text-[10px] text-slate-500">{resolved.ncr.grnNumber}</div>
              </div>
              <div>
                <div className="text-slate-400">Plant / Opened</div>
                <div className="text-slate-800">{resolved.ncr.plant}</div>
                <div className="text-[10px] text-slate-500">{resolved.ncr.openedDate}</div>
              </div>
            </div>
            {resolved.lot && (
              <div className="rounded-md border border-slate-200 p-2.5 text-[11px] space-y-1">
                <div className="font-semibold text-slate-800">
                  Inspection Lot {resolved.lot.lotNumber}
                </div>
                <div className="text-slate-600">
                  Required: <strong>{resolved.lot.requiredSpec}</strong>
                </div>
                <div className="text-slate-600">
                  Measured: <strong className="text-red-700">{resolved.lot.measuredSpec}</strong>
                </div>
                {resolved.certificate && (
                  <div className="text-[10px] text-slate-500 pt-1 border-t border-slate-100">
                    Lab Cert {resolved.certificate.certificateNumber} ({resolved.certificate.labFacility})
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {resolved.kind === 'Email' && (
          <div className="space-y-3">
            {[resolved.email, ...resolved.additionalEmails].map((em) => (
              <div
                key={em.id}
                className="rounded-md border border-slate-200 bg-white overflow-hidden divide-y divide-slate-100"
              >
                <div className="bg-slate-50/70 p-2.5 space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-mono text-[11px] font-semibold text-slate-900">
                      {em.emailCode}
                    </span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                        em.evidenceRelation === 'Contradicts Contract'
                          ? 'bg-red-50 text-red-700'
                          : 'bg-blue-50 text-blue-700'
                      }`}
                    >
                      {em.evidenceRelation}
                    </span>
                  </div>
                  <div className="text-xs font-semibold text-slate-900">{em.subject}</div>
                  <div className="text-[11px] text-slate-500">
                    From: {em.fromName} ({em.fromEmail})
                  </div>
                  <div className="text-[10px] text-slate-500">
                    Contract: <span className="font-mono">{em.contractNumber}</span>
                    {em.poNumber ? ` • PO: ${em.poNumber}` : ''}
                  </div>
                </div>

                <div className="p-2.5 space-y-2.5">
                  {em.thread.map((msg) => (
                    <div
                      key={msg.id}
                      className="rounded border border-slate-100 bg-slate-50/40 p-2 text-[11px] space-y-1"
                    >
                      <div className="flex items-center justify-between text-[10px] text-slate-500">
                        <strong className="text-slate-800">{msg.senderName}</strong>
                        <span>{new Date(msg.timestamp).toLocaleDateString()}</span>
                      </div>
                      <p className="text-slate-700 leading-relaxed whitespace-pre-line">{msg.body}</p>
                    </div>
                  ))}

                  {em.attachments.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                        Attachments ({em.attachments.length})
                      </div>
                      {em.attachments.map((att) => (
                        <div
                          key={att.id}
                          className="rounded border border-slate-200 bg-white p-2 text-[11px] space-y-0.5"
                        >
                          <div className="flex items-center gap-1.5 font-medium text-slate-800">
                            <Paperclip className="h-3 w-3 text-slate-400 shrink-0" />
                            <span className="truncate">{att.fileName}</span>
                            <span className="text-[10px] text-slate-400 shrink-0">
                              ({att.sizeKb} KB)
                            </span>
                          </div>
                          <div className="text-[10px] text-slate-600">{att.extractedSummary}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {resolved.kind === 'Document' && (
          <div className="space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="font-semibold text-slate-900 break-all">
                  {resolved.document.fileName}
                </div>
                <div className="text-[11px] text-slate-500">
                  {resolved.document.supplierName} • {resolved.document.plant}
                </div>
              </div>
              <StatusBadge status={resolved.document.status} />
            </div>

            <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
              <div>
                <div className="text-slate-400">DMS Document ID</div>
                <div className="font-mono font-semibold text-slate-900">
                  {resolved.document.dmsDocId}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Version / Format</div>
                <div className="font-semibold text-slate-900">
                  {resolved.document.version} ({resolved.document.mimeType},{' '}
                  {resolved.document.sizeKb.toLocaleString()} KB)
                </div>
              </div>
              <div>
                <div className="text-slate-400">Library / Owner</div>
                <div className="font-medium text-slate-800 capitalize">
                  {resolved.document.library} • {resolved.document.owner}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Contract / Ref</div>
                <div className="font-mono text-slate-800">
                  {resolved.document.contractNumber ?? resolved.document.relatedRef ?? '—'}
                </div>
              </div>
            </div>

            <div className="rounded-md border border-emerald-200 bg-emerald-50/40 p-2.5 text-[11px] space-y-1">
              <div className="font-semibold text-emerald-900">Document Integrity & Intake</div>
              <div className="font-mono text-[10px] text-slate-700">
                SHA-256 Preview: {resolved.document.sha256Preview}
              </div>
              <div className="text-[10px] text-slate-600">
                Intake Bus Sync:{' '}
                <strong>
                  {resolved.document.syncedToSccViaN8n
                    ? 'Published via Simulated WF-DMS-04'
                    : 'Not yet published'}
                </strong>
              </div>
              <p className="text-slate-700 pt-1 leading-relaxed">{resolved.document.summary}</p>
            </div>

            {resolved.linkedContract && (
              <div className="rounded-md border border-slate-200 p-2.5 text-[11px] space-y-0.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Linked Governing Contract
                </div>
                <div className="font-mono font-semibold text-slate-900">
                  {resolved.linkedContract.contractNumber} — {resolved.linkedContract.title}
                </div>
                <div className="text-slate-500">
                  {resolved.linkedContract.obligations.length} monitored obligations •{' '}
                  {resolved.linkedContract.complianceScorePct}% compliant
                </div>
              </div>
            )}
          </div>
        )}

        {resolved.kind === 'Assurance Case' && (
          <div className="space-y-3">
            <div className="space-y-1">
              <div className="text-xs font-semibold text-slate-900">
                {resolved.assuranceCase.title}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <StatusBadge status={resolved.assuranceCase.status} />
                <StatusBadge status={resolved.assuranceCase.severity} />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-200 bg-slate-50/60 p-2.5 text-[11px]">
              <div>
                <div className="text-slate-400">Commercial Claim</div>
                <div className="font-bold text-red-700 tabular-nums">
                  {formatCurrency(resolved.assuranceCase.claimAmountUsd)}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Agreed Recovery</div>
                <div className="font-bold text-emerald-700 tabular-nums">
                  {formatCurrency(resolved.assuranceCase.agreedRecoveryUsd)}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Case Owner</div>
                <div className="font-medium text-slate-800">{resolved.assuranceCase.owner}</div>
              </div>
              <div>
                <div className="text-slate-400">Target Resolution</div>
                <div className="font-medium text-slate-800">
                  {resolved.assuranceCase.targetResolutionDate}
                </div>
              </div>
            </div>

            <div className="rounded-md border border-slate-200 p-2.5 text-[11px] space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Governing Clauses & Next Action
              </div>
              <div className="font-mono text-slate-800">
                {resolved.assuranceCase.clauseCitations.join(' • ')}
              </div>
              <p className="text-slate-600">{resolved.assuranceCase.nextAction}</p>
            </div>

            {resolved.linkedExceptions.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Linked Exceptions ({resolved.linkedExceptions.length})
                </div>
                {resolved.linkedExceptions.map((ex) => (
                  <div key={ex.id} className="rounded-md border border-slate-200 p-2 text-[11px] space-y-0.5">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-slate-900">
                        {ex.exceptionCode}
                      </span>
                      <span className="font-semibold text-red-700 tabular-nums">
                        {formatCurrency(ex.financialImpactUsd)}
                      </span>
                    </div>
                    <div className="text-slate-700">{ex.evidenceSummary}</div>
                  </div>
                ))}
              </div>
            )}

            {resolved.recoveryClaims.length > 0 && (
              <div className="space-y-1.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Recovery Claims ({resolved.recoveryClaims.length})
                </div>
                {resolved.recoveryClaims.map((rc) => (
                  <div key={rc.id} className="rounded-md border border-slate-200 p-2 text-[11px]">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-slate-900">{rc.claimRef}</span>
                      <StatusBadge status={rc.status} />
                    </div>
                    <div className="text-slate-600 mt-0.5">
                      {rc.recoveryMechanism} • Recovered {formatCurrency(rc.recoveredAmountUsd)} /{' '}
                      {formatCurrency(rc.claimAmountUsd)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {!resolved.found && (
          <div className="rounded-md border border-amber-200 bg-amber-50/50 p-3 text-[11px] text-amber-900 space-y-1">
            <div className="font-semibold">No Additional Detail Record Indexed</div>
            <p className="text-amber-800 leading-relaxed">
              This citation excerpt is displayed directly from the assurance response. No deeper
              backing record matched reference <span className="font-mono">{citation.reference}</span>{' '}
              in the current mock repository.
            </p>
          </div>
        )}
      </div>

      {/* Footer Actions */}
      <div className="border-t border-slate-200 bg-slate-50/70 px-3.5 py-2.5 flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1 text-[10px] text-slate-500">
          <CheckCircle2
            className={`h-3 w-3 ${resolved.found ? 'text-emerald-600' : 'text-amber-500'}`}
          />
          {resolved.found ? 'Verified Citation' : 'Unresolved Reference'}
        </span>
        <div className="flex items-center gap-2">
          {citation.route && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate(citation.route!)}
              className="h-7 text-[11px]"
            >
              Open Full Record
              <ExternalLink className="h-3 w-3" />
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={onClose} className="h-7 text-[11px]">
            Close
          </Button>
        </div>
      </div>
    </aside>
  )
}
