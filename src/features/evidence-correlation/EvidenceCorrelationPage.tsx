import * as React from 'react'
import { Link } from 'react-router-dom'
import { Network, RefreshCw, ShieldCheck } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { KpiCard } from '@/components/shared/KpiCard'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { CrossSourceCorrelationWorkspace } from './components/CrossSourceCorrelationWorkspace'
import { useAsyncData } from '@/hooks/useAsyncData'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { goodsAssuranceApi } from '@/services/goodsAssuranceApi'

export function EvidenceCorrelationPage() {
  const { can } = useAuthRole()
  const { notify } = useToast()
  const canVerify = can('case:verify_evidence')
  const [busyLinkId, setBusyLinkId] = React.useState<string | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(async (signal) => {
    const [linksRes, evalsRes] = await Promise.all([
      integrationsApi.listCorrelationLinks({}, { signal }),
      goodsAssuranceApi.listEvaluations({ limit: 50 }, { signal }),
    ])
    return {
      links: linksRes.data,
      evaluations: evalsRes.data,
    }
  }, [])

  const handleVerify = async (linkId: string) => {
    setBusyLinkId(linkId)
    try {
      await integrationsApi.verifyCorrelationLink(linkId, { evidenceNote: 'Verified via UI' })
      notify({ tone: 'success', title: 'Correlation Link Verified', description: 'Link marked VERIFIED.' })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Verification Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyLinkId(null)
    }
  }

  const handleDispute = async (linkId: string) => {
    const reason = window.prompt('Enter dispute reason (minimum 5 characters):')
    if (!reason || reason.trim().length < 5) return
    setBusyLinkId(linkId)
    try {
      await integrationsApi.disputeCorrelationLink(linkId, { evidenceNote: reason.trim() })
      notify({ tone: 'success', title: 'Correlation Link Disputed', description: 'Link marked DISPUTED.' })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Dispute Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyLinkId(null)
    }
  }

  const links = data?.links ?? []
  const evaluations = data?.evaluations ?? []
  const verifiedLinks = links.filter((l) => l.verificationStatus === 'VERIFIED').length
  const disputedLinks = links.filter((l) => l.verificationStatus === 'DISPUTED').length

  return (
    <div className="space-y-6">
      <PageHeader
        title="Evidence Correlation & Financial Evaluations"
        description="Live cross-system correlation links and deterministic Python Decimal financial assurance evaluations persisted in PostgreSQL."
        actions={
          <Button variant="outline" size="sm" onClick={refetch}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        }
      />

      <Tabs defaultValue="persisted">
        <TabsList>
          <TabsTrigger value="persisted">Persisted Correlation Links &amp; Evaluations ({links.length})</TabsTrigger>
          <TabsTrigger value="cross-source">Cross-Source Evidence Correlation (26 Families)</TabsTrigger>
        </TabsList>

        <TabsContent value="cross-source" className="mt-4">
          <CrossSourceCorrelationWorkspace />
        </TabsContent>

        <TabsContent value="persisted" className="mt-4 space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard label="Correlation Links" value={String(links.length)} tone="blue" />
        <KpiCard label="Verified Links" value={String(verifiedLinks)} tone="emerald" />
        <KpiCard label="Disputed Links" value={String(disputedLinks)} tone="amber" />
        <KpiCard label="Financial Evaluations" value={String(evaluations.length)} tone="blue" />
      </div>

      {isLoading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : (
        <div className="space-y-6">
          <div className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">
              Deterministic Financial Assurance Evaluations
            </h2>
            {evaluations.length === 0 ? (
              <EmptyState
                icon={<ShieldCheck className="h-5 w-5 text-slate-400" />}
                title="No financial assurance evaluations persisted"
                description="Run an evaluation via POST /api/v1/assurance/evaluate/purchase-orders/{po_id} or /invoices/{invoice_id} to inspect deterministic payable, hold, and rule traces here."
              />
            ) : (
              <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-medium text-slate-500">
                      <tr>
                        <th className="px-4 py-2.5">Run Code</th>
                        <th className="px-4 py-2.5">Scope</th>
                        <th className="px-4 py-2.5">Outcome</th>
                        <th className="px-4 py-2.5 text-right">Supported Payable</th>
                        <th className="px-4 py-2.5 text-right">Recommended Hold</th>
                        <th className="px-4 py-2.5 text-right">Completeness</th>
                        <th className="px-4 py-2.5">Executed</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {evaluations.map((ev) => (
                        <tr key={ev.evaluationId} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-mono text-slate-900">
                            <Link to="/goods-assurance" className="text-blue-700 hover:underline">
                              {ev.runCode}
                            </Link>
                          </td>
                          <td className="px-4 py-2.5 text-slate-700">{ev.evaluationScope}</td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={ev.overallOutcome} />
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums text-emerald-700">
                            {ev.currency} {ev.recommendedPayable}
                          </td>
                          <td className="px-4 py-2.5 text-right font-mono tabular-nums text-amber-700">
                            {ev.currency} {ev.recommendedHold}
                          </td>
                          <td className="px-4 py-2.5 text-right tabular-nums text-slate-700">
                            {ev.evidenceCompletenessPct}%
                          </td>
                          <td className="px-4 py-2.5 text-slate-500 whitespace-nowrap">
                            {new Date(ev.executedAt).toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>

          <div className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">
              Validated Cross-System Correlation Links
            </h2>
            {links.length === 0 ? (
              <EmptyState
                icon={<Network className="h-5 w-5 text-slate-400" />}
                title="No correlation links recorded"
                description="Cross-system links created via /api/v1/integrations/correlation-links will appear here."
              />
            ) : (
              <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-medium text-slate-500">
                      <tr>
                        <th className="px-4 py-2.5">From Entity</th>
                        <th className="px-4 py-2.5">Relationship</th>
                        <th className="px-4 py-2.5">To Entity</th>
                        <th className="px-4 py-2.5">Method</th>
                        <th className="px-4 py-2.5">Verification</th>
                        <th className="px-4 py-2.5">Note</th>
                        <th className="px-4 py-2.5 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {links.map((link) => (
                        <tr key={link.id} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-mono text-slate-900">
                            {link.fromEntityType}
                          </td>
                          <td className="px-4 py-2.5 font-medium text-blue-700">
                            {link.relationshipType}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-slate-900">
                            {link.toEntityType}
                          </td>
                          <td className="px-4 py-2.5 text-slate-700">{link.matchMethod}</td>
                          <td className="px-4 py-2.5">
                            <StatusBadge status={link.verificationStatus} />
                          </td>
                          <td className="px-4 py-2.5 text-slate-500 max-w-xs truncate">
                            {link.evidenceNote || '—'}
                          </td>
                          <td className="px-4 py-2.5 text-right whitespace-nowrap space-x-1.5">
                            {link.verificationStatus === 'UNVERIFIED' ? (
                              <>
                                {canVerify && (
                                  <Button
                                    size="sm"
                                    disabled={busyLinkId === link.id}
                                    onClick={() => void handleVerify(link.id)}
                                  >
                                    Verify
                                  </Button>
                                )}
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={busyLinkId === link.id}
                                  onClick={() => void handleDispute(link.id)}
                                >
                                  Dispute
                                </Button>
                              </>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
        </TabsContent>
      </Tabs>
    </div>
  )
}
