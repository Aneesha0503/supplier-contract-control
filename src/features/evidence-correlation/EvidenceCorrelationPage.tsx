import * as React from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  Briefcase,
  CheckCircle2,
  ExternalLink,
  FileCheck2,
  FileText,
  Mail,
  Network,
  PackageCheck,
  Receipt,
  Scale,
  ShieldAlert,
  Sparkles,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { Button } from '@/components/ui/button'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { CORRELATION_CHAINS } from '@/mocks/workspaceDemoStore'
import { formatCurrency } from '@/domain/formatters'
import type { CorrelationNode, CorrelationNodeType } from '@/types/platformWorkspaces'

const NODE_ICONS: Record<CorrelationNodeType, React.ComponentType<{ className?: string }>> = {
  Contract: FileText,
  Obligation: Scale,
  'Purchase Order': FileCheck2,
  'Goods Receipt': PackageCheck,
  'Quality Inspection': ShieldAlert,
  'Supplier Email': Mail,
  Invoice: Receipt,
  'Assurance Finding': AlertTriangle,
  'Assurance Case': Briefcase,
}

export function EvidenceCorrelationPage() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialChainId = searchParams.get('chain') || CORRELATION_CHAINS[0].id
  const activeChain =
    CORRELATION_CHAINS.find((c) => c.id === initialChainId) ?? CORRELATION_CHAINS[0]

  const [selectedNodeId, setSelectedNodeId] = React.useState<string>(
    () =>
      activeChain.nodes.find((n) => n.alignment === 'Contradicts')?.id ??
      activeChain.nodes[0].id
  )

  React.useEffect(() => {
    const defaultNode =
      activeChain.nodes.find((n) => n.alignment === 'Contradicts')?.id ??
      activeChain.nodes[0].id
    setSelectedNodeId(defaultNode)
  }, [activeChain.id])

  const selectedNode: CorrelationNode =
    activeChain.nodes.find((n) => n.id === selectedNodeId) ?? activeChain.nodes[0]

  const supportingCount = activeChain.nodes.filter((n) => n.alignment === 'Supports').length
  const contradictingCount = activeChain.nodes.filter((n) => n.alignment === 'Contradicts').length

  return (
    <div className="space-y-6">
      <PageHeader
        title="Evidence Correlation"
        description="End-to-end record lineage connecting Contracts, Obligations, POs, GRNs, Quality NCRs, Supplier Emails, Invoices, Findings, and Assurance Cases."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => navigate('/ai-assistant')}>
              <Sparkles className="h-3.5 w-3.5" />
              Investigate with AI
            </Button>
            {activeChain.caseId && (
              <Button size="sm" onClick={() => navigate(`/assurance-cases/${activeChain.caseId}`)}>
                <Briefcase className="h-3.5 w-3.5" />
                Open Case {activeChain.caseNumber}
              </Button>
            )}
          </>
        }
      />

      {/* Chain Selector Tabs */}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {CORRELATION_CHAINS.map((chain) => {
          const isSelected = chain.id === activeChain.id
          return (
            <button
              key={chain.id}
              type="button"
              onClick={() => setSearchParams({ chain: chain.id })}
              className={`rounded-lg border p-3.5 text-left transition-colors cursor-pointer ${
                isSelected
                  ? 'border-blue-600 bg-blue-50/50 ring-1 ring-blue-600/20'
                  : 'border-slate-200 bg-white hover:border-slate-300'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <span className="font-mono text-[11px] font-semibold text-blue-700 shrink-0">
                  {chain.chainCode}
                </span>
                <StatusBadge status={chain.overallStatus} className="max-w-full truncate" />
              </div>
              <div className="mt-1.5 text-xs font-semibold text-slate-900 line-clamp-2">
                {chain.title}
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
                <span className="truncate">{chain.poNumber}</span>
                <strong className="text-red-700 tabular-nums">
                  {formatCurrency(chain.financialVarianceUsd)}
                </strong>
              </div>
            </button>
          )
        })}
      </div>

      {/* Active Chain Summary Strip */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-3.5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Network className="h-4 w-4 text-blue-700" />
              <span className="font-mono text-xs font-semibold text-slate-500">
                {activeChain.contractNumber} • {activeChain.poNumber} • {activeChain.invoiceNumber}
              </span>
              <StatusBadge status={activeChain.overallStatus} />
            </div>
            <h2 className="text-base font-semibold text-slate-900">{activeChain.title}</h2>
            <p className="text-xs text-slate-600">
              <strong className="text-slate-800">{activeChain.supplierName}</strong> •{' '}
              {activeChain.plant} • Obligation: {activeChain.obligationRef}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-xs">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                Financial Variance
              </div>
              <div className="text-lg font-bold text-red-700 tabular-nums">
                {formatCurrency(activeChain.financialVarianceUsd)}
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                Evidence Completeness
              </div>
              <div className="text-lg font-bold text-emerald-700 tabular-nums">
                {activeChain.evidenceCompletenessPct}%
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">
                Alignment Breakdown
              </div>
              <div className="mt-0.5 flex items-center gap-2 text-[11px]">
                <span className="text-emerald-700 font-semibold">{supportingCount} Supports</span>
                <span className="text-slate-300">/</span>
                <span className="text-red-700 font-semibold">{contradictingCount} Contradicts</span>
              </div>
            </div>
          </div>
        </div>

        {/* Visual Horizontal / Responsive Correlation Graph */}
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-3">
            Interactive Evidence Lineage Graph — Click any node to inspect provenance & metrics
          </div>
          <div className="flex items-stretch gap-2 overflow-x-auto pb-2">
            {activeChain.nodes.map((node, index) => {
              const Icon = NODE_ICONS[node.type]
              const isSelected = node.id === selectedNode.id
              const isConflict = node.alignment === 'Contradicts'
              return (
                <React.Fragment key={node.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedNodeId(node.id)}
                    className={`group flex w-[196px] shrink-0 flex-col justify-between rounded-lg border p-3 text-left transition-all cursor-pointer ${
                      isSelected
                        ? isConflict
                          ? 'border-red-600 bg-red-50/70 ring-2 ring-red-600/20'
                          : 'border-blue-600 bg-blue-50/60 ring-2 ring-blue-600/20'
                        : isConflict
                          ? 'border-red-200 bg-red-50/30 hover:border-red-400'
                          : 'border-slate-200 bg-slate-50/50 hover:border-slate-300 hover:bg-white'
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                          <Icon
                            className={`h-3.5 w-3.5 ${
                              isConflict ? 'text-red-600' : 'text-blue-700'
                            }`}
                          />
                          {node.type}
                        </span>
                        <span
                          className={`h-2 w-2 rounded-full ${
                            isConflict
                              ? 'bg-red-600'
                              : node.alignment === 'Supports'
                                ? 'bg-emerald-600'
                                : 'bg-blue-500'
                          }`}
                        />
                      </div>
                      <div className="mt-1.5 font-mono text-xs font-bold text-slate-900 truncate">
                        {node.reference}
                      </div>
                      <div className="mt-0.5 text-[11px] font-medium text-slate-700 line-clamp-2 leading-snug">
                        {node.title}
                      </div>
                    </div>

                    <div className="mt-2.5 pt-2 border-t border-slate-200/70 flex items-center justify-between text-[10px]">
                      <span className="text-slate-500 truncate">{node.sourceSystem}</span>
                      <span
                        className={`font-semibold ${
                          isConflict ? 'text-red-700' : 'text-emerald-700'
                        }`}
                      >
                        {node.alignment}
                      </span>
                    </div>
                  </button>

                  {index < activeChain.nodes.length - 1 && (
                    <div className="hidden sm:flex items-center justify-center text-slate-300">
                      <ArrowRight className="h-4 w-4" />
                    </div>
                  )}
                </React.Fragment>
              )
            })}
          </div>
        </div>
      </div>

      {/* Selected Node Detailed Inspector */}
      <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Step {selectedNode.stepOrder} • {selectedNode.type}
              </span>
              <StatusBadge status={selectedNode.alignment} />
              <StatusBadge status={selectedNode.verificationStatus} />
            </div>
            <h3 className="mt-1 text-base font-semibold text-slate-900">
              {selectedNode.reference} — {selectedNode.title}
            </h3>
          </div>

          {selectedNode.route && (
            <Button size="sm" variant="outline" onClick={() => navigate(selectedNode.route!)}>
              Open Source Record
              <ExternalLink className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>

        <DetailPropertyGrid
          columns={3}
          items={[
            { label: 'Source System', value: selectedNode.sourceSystem },
            { label: 'Record Date', value: selectedNode.timestamp, mono: true },
            { label: 'Provenance Digest', value: selectedNode.provenanceHash, mono: true },
            ...selectedNode.keyMetrics.map((m) => ({
              label: m.label,
              value: m.value,
            })),
          ]}
        />

        <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3.5 flex items-start gap-2.5 text-xs text-slate-800">
          {selectedNode.alignment === 'Contradicts' ? (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          ) : (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          )}
          <div>
            <div className="font-semibold text-slate-900">
              Correlation Evidence Assessment ({selectedNode.alignment})
            </div>
            <p className="mt-1 leading-relaxed">{selectedNode.summary}</p>
          </div>
        </div>
      </div>
    </div>
  )
}
