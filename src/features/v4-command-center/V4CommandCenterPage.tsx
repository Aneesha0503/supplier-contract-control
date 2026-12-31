import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  BarChart3,
  BookOpen,
  Database,
  ExternalLink,
  FileSearch,
  MessageSquare,
  Play,
  RefreshCw,
  ShieldCheck,
  Upload,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { DemoDocumentUploadDialog } from '@/components/shared/DemoDocumentUploadDialog'
import {
  fetchV4OperationsSummary,
  type V4OperationsSummaryBundle,
} from '@/services/v4OperationsApi'
import {
  createCanonicalAssuranceCase,
  createCanonicalObligation,
  getCanonicalWorkflowOverview,
  listCanonicalAssuranceCases,
  listCanonicalContracts,
  listCanonicalEvidence,
  listCanonicalObligations,
  listCanonicalSuppliers,
  runV4DomainRules,
  type CanonicalAssuranceCaseItem,
  type CanonicalContractItem,
  type CanonicalEvidenceItem,
  type CanonicalObligationItem,
  type CanonicalSupplierItem,
  type CanonicalWorkflowOverview,
  type V4RuleRunResponse,
} from '@/services/v4DomainsApi'

type CapabilityId =
  | 'ingestion'
  | 'extraction'
  | 'compliance'
  | 'knowledge'
  | 'analytics'
  | 'communication'
  | 'monitoring'

const SEVEN_CAPABILITIES: {
  id: CapabilityId
  step: number
  title: string
  short: string
  icon: typeof Database
  workspacePath: string
  workspaceLabel: string
}[] = [
  {
    id: 'ingestion',
    step: 1,
    title: 'Data Ingestion',
    short: '1. Ingestion',
    icon: Database,
    workspacePath: '/integrations',
    workspaceLabel: 'Open Integrations Hub',
  },
  {
    id: 'extraction',
    step: 2,
    title: 'Obligation Extraction',
    short: '2. Obligations',
    icon: FileSearch,
    workspacePath: '/documents',
    workspaceLabel: 'Open Extraction Review',
  },
  {
    id: 'compliance',
    step: 3,
    title: 'Compliance Engine',
    short: '3. Compliance',
    icon: ShieldCheck,
    workspacePath: '/assurance-cases',
    workspaceLabel: 'Open Assurance Cases',
  },
  {
    id: 'knowledge',
    step: 4,
    title: 'Contract Knowledge Model',
    short: '4. Knowledge',
    icon: BookOpen,
    workspacePath: '/contracts',
    workspaceLabel: 'Open Contract Intelligence',
  },
  {
    id: 'analytics',
    step: 5,
    title: 'Reports & Analytics',
    short: '5. Analytics',
    icon: BarChart3,
    workspacePath: '/',
    workspaceLabel: 'Open Executive Dashboard',
  },
  {
    id: 'communication',
    step: 6,
    title: 'Supplier Communication',
    short: '6. Comms',
    icon: MessageSquare,
    workspacePath: '/assurance-cases',
    workspaceLabel: 'Open Supplier Disputes',
  },
  {
    id: 'monitoring',
    step: 7,
    title: 'Continuous Monitoring',
    short: '7. Monitoring',
    icon: Activity,
    workspacePath: '/event-monitoring',
    workspaceLabel: 'Open Event Monitoring',
  },
]

export function V4CommandCenterPage() {
  const navigate = useNavigate()
  const [active, setActive] = useState<CapabilityId>('ingestion')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [uploadOpen, setUploadOpen] = useState(false)

  // Live Canonical V4 State
  const [overview, setOverview] = useState<CanonicalWorkflowOverview | null>(null)
  const [suppliers, setSuppliers] = useState<CanonicalSupplierItem[]>([])
  const [contracts, setContracts] = useState<CanonicalContractItem[]>([])
  const [obligations, setObligations] = useState<CanonicalObligationItem[]>([])
  const [evidence, setEvidence] = useState<CanonicalEvidenceItem[]>([])
  const [cases, setCases] = useState<CanonicalAssuranceCaseItem[]>([])
  const [ops, setOps] = useState<V4OperationsSummaryBundle | null>(null)

  // Quick live actions
  const [newObTitle, setNewObTitle] = useState('')
  const [newObClause, setNewObClause] = useState('Section 4.2')
  const [runningRules, setRunningRules] = useState(false)
  const [ruleResult, setRuleResult] = useState<V4RuleRunResponse | null>(null)
  const [newCaseTitle, setNewCaseTitle] = useState('')
  const [newCaseClaim, setNewCaseClaim] = useState('14500.0000')

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [ov, sups, ctrs, obs, evs, acs, op] = await Promise.all([
        getCanonicalWorkflowOverview(),
        listCanonicalSuppliers(50),
        listCanonicalContracts(50),
        listCanonicalObligations(50),
        listCanonicalEvidence(50),
        listCanonicalAssuranceCases(50),
        fetchV4OperationsSummary(),
      ])
      setOverview(ov)
      setSuppliers(sups.items)
      setContracts(ctrs.items)
      setObligations(obs.items)
      setEvidence(evs.items)
      setCases(acs.items)
      setOps(op)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load live V4 canonical data')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const activeIdx = SEVEN_CAPABILITIES.findIndex((c) => c.id === active)
  const activeCap = SEVEN_CAPABILITIES[activeIdx]

  async function handleExtractObligation() {
    if (!newObTitle.trim()) return
    setNotice(null)
    setError(null)
    try {
      const tag = Date.now().toString(36).toUpperCase().slice(-5)
      const created = await createCanonicalObligation({
        record_code: `OBL-V4-${tag}`,
        title: newObTitle.trim(),
        status: 'ACTIVE',
        contract_id: contracts[0]?.id ?? null,
        clause_ref: newObClause.trim() || null,
        payload_json: { source: 'v4_7_capability_hub' },
      })
      setNewObTitle('')
      setNotice(`Extracted & saved canonical obligation ${created.recordCode} in obligation.obligations.`)
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create canonical obligation')
    }
  }

  async function handleRunComplianceRules() {
    setRunningRules(true)
    setNotice(null)
    setError(null)
    try {
      const res = await runV4DomainRules({ scenarios: ['C02', 'C05', 'P02', 'Q02'] })
      setRuleResult(res)
      setNotice(
        `Evaluated ${res.scenariosEvaluated.join(', ')} — ${res.findingsCount} findings ($${res.totalExposureAmount} exposure).`,
      )
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to execute V4 compliance rules')
    } finally {
      setRunningRules(false)
    }
  }

  async function handleEscalateCase() {
    if (!newCaseTitle.trim()) return
    setNotice(null)
    setError(null)
    try {
      const tag = Date.now().toString(36).toUpperCase().slice(-5)
      const created = await createCanonicalAssuranceCase({
        record_code: `CAS-V4-${tag}`,
        title: newCaseTitle.trim(),
        status: 'OPEN',
        supplier_id: suppliers[0]?.id ?? null,
        contract_id: contracts[0]?.id ?? null,
        obligation_id: obligations[0]?.id ?? null,
        claim_amount: newCaseClaim || null,
        payload_json: { source: 'v4_compliance_engine' },
      })
      setNewCaseTitle('')
      setNotice(`Escalated canonical assurance case ${created.recordCode} in assurance.assurance_cases.`)
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to escalate assurance case')
    }
  }

  const wf = overview?.workflows

  return (
    <div className="space-y-5">
      <PageHeader
        title="SCC V4 — 7-Capability End-to-End Flow"
        description="Connected live workflow across all 7 core product capabilities backed by the 21-domain canonical PostgreSQL V4 schema (RLS-enforced)."
        actions={
          <div className="flex items-center gap-2">
            <Button size="sm" onClick={() => setUploadOpen(true)} className="bg-blue-600 hover:bg-blue-700 text-white">
              <Upload className="h-3.5 w-3.5" />
              Upload Document
            </Button>
            <Button variant="outline" size="sm" onClick={() => void loadAll()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        }
      />

      {error && (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-700">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {/* 7-Capability Flow Stepper (7 Whitespaces) */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
        {SEVEN_CAPABILITIES.map((cap) => {
          const Icon = cap.icon
          const isActive = cap.id === active
          return (
            <button
              key={cap.id}
              type="button"
              onClick={() => setActive(cap.id)}
              className={`flex flex-col items-start gap-1.5 rounded-lg border px-3 py-2.5 text-left transition-all cursor-pointer ${
                isActive
                  ? 'border-blue-600 bg-blue-600 text-white shadow-sm'
                  : 'border-slate-200 bg-white text-slate-700 hover:border-blue-300 hover:bg-blue-50/40'
              }`}
            >
              <div className="flex w-full items-center justify-between">
                <Icon className={`h-4 w-4 ${isActive ? 'text-white' : 'text-blue-600'}`} />
                <span
                  className={`text-[10px] font-semibold uppercase tracking-wider ${
                    isActive ? 'text-blue-100' : 'text-slate-400'
                  }`}
                >
                  Step {cap.step}
                </span>
              </div>
              <div className="text-xs font-semibold leading-tight">{cap.title}</div>
            </button>
          )
        })}
      </div>

      {/* Active Capability Workspace Card */}
      <Card className="border-slate-200 shadow-sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2.5">
            <Badge className="bg-blue-600 text-white">Capability {activeCap.step} of 7</Badge>
            <CardTitle className="text-base font-semibold text-slate-900">{activeCap.title}</CardTitle>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => navigate(activeCap.workspacePath)}
              className="h-8 text-xs"
            >
              {activeCap.workspaceLabel}
              <ExternalLink className="h-3 w-3" />
            </Button>
          </div>
        </CardHeader>

        <CardContent className="pt-5 space-y-5">
          {/* 1. DATA INGESTION */}
          {active === 'ingestion' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-100 bg-blue-50/60 p-4">
                <div className="space-y-0.5">
                  <div className="text-sm font-semibold text-slate-900">
                    Enterprise Source Ingestion &amp; Direct Document Upload
                  </div>
                  <div className="text-xs text-slate-600">
                    Upload a contract PDF, price amendment, or invoice directly from the UI to compute SHA-256 provenance,
                    persist in <code className="text-[11px]">evidence.evidence_items</code>, and trigger obligation extraction.
                  </div>
                </div>
                <Button size="sm" onClick={() => setUploadOpen(true)} className="bg-blue-600 hover:bg-blue-700 text-white">
                  <Upload className="h-3.5 w-3.5" />
                  Upload Document Now
                </Button>
              </div>

              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <MetricTile label="Document Assets" value={wf?.contractsAndVersioning.documentAssets ?? 0} sub="document.document_assets" />
                <MetricTile label="Purchase Orders" value={wf?.operationsAndFinance.purchaseOrders ?? 0} sub="procurement.purchase_orders" />
                <MetricTile label="Service Entries" value={wf?.operationsAndFinance.serviceEntries ?? 0} sub="procurement.service_entries" />
                <MetricTile label="Invoices" value={wf?.operationsAndFinance.invoices ?? 0} sub="finance.invoices" />
              </div>

              <div className="space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Recent Canonical Evidence &amp; Uploaded Documents ({evidence.length})
                </div>
                <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                  {evidence.length === 0 ? (
                    <div className="p-4 text-xs text-slate-500">No evidence items yet. Click Upload Document above to ingest one.</div>
                  ) : (
                    evidence.slice(0, 6).map((ev) => (
                      <div key={ev.id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                        <div>
                          <span className="font-semibold text-slate-900">{ev.recordCode ?? ev.id.slice(0, 8)}</span>
                          <span className="mx-2 text-slate-300">|</span>
                          <span className="text-slate-700">{ev.title ?? 'Evidence Item'}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          {ev.provenanceHash && (
                            <span className="font-mono text-[10px] text-slate-400">
                              SHA256:{ev.provenanceHash.slice(0, 12)}…
                            </span>
                          )}
                          <Badge variant="slate">{ev.status}</Badge>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {/* 2. OBLIGATION EXTRACTION */}
          {active === 'extraction' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-end gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                <div className="flex-1 min-w-[220px] space-y-1">
                  <div className="text-[11px] font-medium text-slate-600">Extract / Register Canonical Obligation</div>
                  <Input
                    value={newObTitle}
                    onChange={(e) => setNewObTitle(e.target.value)}
                    placeholder="e.g. Price cap amendment $42.50/unit effective Q2"
                    className="h-8.5 text-xs bg-white"
                  />
                </div>
                <div className="w-40 space-y-1">
                  <div className="text-[11px] font-medium text-slate-600">Clause Reference</div>
                  <Input
                    value={newObClause}
                    onChange={(e) => setNewObClause(e.target.value)}
                    placeholder="Section 4.2"
                    className="h-8.5 text-xs bg-white"
                  />
                </div>
                <Button size="sm" onClick={() => void handleExtractObligation()} disabled={!newObTitle.trim()}>
                  Save to obligation.obligations
                </Button>
                <Button size="sm" variant="outline" onClick={() => setUploadOpen(true)}>
                  <Upload className="h-3.5 w-3.5" />
                  Extract from File
                </Button>
              </div>

              <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                {obligations.length === 0 ? (
                  <div className="p-4 text-xs text-slate-500">No canonical obligations recorded yet.</div>
                ) : (
                  obligations.map((ob) => (
                    <div key={ob.id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                      <div>
                        <span className="font-semibold text-slate-900">{ob.recordCode ?? ob.id.slice(0, 8)}</span>
                        <span className="mx-2 text-slate-300">|</span>
                        <span className="text-slate-700">{ob.title ?? 'Contractual Obligation'}</span>
                        {ob.clauseRef && <span className="ml-2 text-slate-400">({ob.clauseRef})</span>}
                      </div>
                      <Badge variant="slate">{ob.status}</Badge>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* 3. COMPLIANCE ENGINE */}
          {active === 'compliance' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                <div>
                  <div className="text-sm font-semibold text-slate-900">Deterministic V4 Compliance Evaluation</div>
                  <div className="text-xs text-slate-600">
                    Runs C02, C05, P02, and Q02 rules live against PostgreSQL and persists evaluation results &amp; findings.
                  </div>
                </div>
                <Button size="sm" onClick={() => void handleRunComplianceRules()} disabled={runningRules}>
                  <Play className="h-3.5 w-3.5" />
                  {runningRules ? 'Evaluating...' : 'Run V4 Rules Now'}
                </Button>
              </div>

              {ruleResult && (
                <div className="rounded-md border border-blue-200 bg-blue-50/70 px-3.5 py-2.5 text-xs text-blue-950">
                  <strong>Run {ruleResult.runCode}:</strong> {ruleResult.findingsCount} findings · Total exposure{' '}
                  <strong>${ruleResult.totalExposureAmount}</strong>
                </div>
              )}

              <div className="grid grid-cols-3 gap-3">
                <MetricTile label="Assurance Cases" value={wf?.assuranceAndEvaluation.assuranceCases ?? 0} sub="assurance.assurance_cases" />
                <MetricTile label="Evaluation Results" value={wf?.assuranceAndEvaluation.evaluationResults ?? 0} sub="assurance.evaluation_results" />
                <MetricTile label="Evaluation Runs" value={wf?.assuranceAndEvaluation.evaluationRuns ?? 0} sub="assurance.evaluation_runs" />
              </div>

              <div className="flex flex-wrap items-end gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="flex-1 min-w-[200px]">
                  <Input
                    value={newCaseTitle}
                    onChange={(e) => setNewCaseTitle(e.target.value)}
                    placeholder="Escalate new assurance case title (e.g. C01 Invoice Overcharge)..."
                    className="h-8.5 text-xs bg-white"
                  />
                </div>
                <Input
                  value={newCaseClaim}
                  onChange={(e) => setNewCaseClaim(e.target.value)}
                  placeholder="Claim USD"
                  className="h-8.5 w-32 text-xs bg-white"
                />
                <Button size="sm" onClick={() => void handleEscalateCase()} disabled={!newCaseTitle.trim()}>
                  Create Assurance Case
                </Button>
              </div>

              <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                {cases.map((c) => (
                  <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                    <div>
                      <span className="font-semibold text-slate-900">{c.recordCode ?? c.id.slice(0, 8)}</span>
                      <span className="mx-2 text-slate-300">|</span>
                      <span className="text-slate-700">{c.title ?? 'Assurance Case'}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      {c.claimAmount && <span className="font-semibold text-rose-700">${c.claimAmount}</span>}
                      <Badge variant="slate">{c.status}</Badge>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 4. CONTRACT KNOWLEDGE MODEL */}
          {active === 'knowledge' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <MetricTile label="Canonical Suppliers" value={wf?.supplierManagement.suppliers ?? 0} sub="supplier.suppliers" />
                <MetricTile label="Canonical Contracts" value={wf?.contractsAndVersioning.contracts ?? 0} sub="contract.contracts" />
                <MetricTile label="Contract Versions" value={wf?.contractsAndVersioning.contractVersions ?? 0} sub="contract.contract_versions" />
                <MetricTile label="Amendments" value={wf?.contractsAndVersioning.contractAmendments ?? 0} sub="contract.contract_amendments" />
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Canonical Suppliers (supplier.suppliers)
                  </div>
                  <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                    {suppliers.map((s) => (
                      <div key={s.id} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                        <div>
                          <div className="font-semibold text-slate-900">{s.legalName}</div>
                          <div className="text-[11px] text-slate-500">{s.supplierNumber}</div>
                        </div>
                        <Badge variant="slate">{s.lifecycleStatus}</Badge>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Canonical Contracts (contract.contracts)
                  </div>
                  <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                    {contracts.map((c) => (
                      <div key={c.id} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                        <div>
                          <div className="font-semibold text-slate-900">{c.contractNumber} — {c.title}</div>
                          <div className="text-[11px] text-slate-500">{c.contractFamily} · {c.currency}</div>
                        </div>
                        <Badge variant="slate">{c.status}</Badge>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* 5. REPORTS & ANALYTICS */}
          {active === 'analytics' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <MetricTile label="Canonical Schemas" value={(overview?.sharedDomains.length ?? 0) + (overview?.sccOwnedDomains.length ?? 0)} sub="13 shared + 8 SCC-owned" />
                <MetricTile label="Credit Entitlements" value={ops?.creditEntitlements.length ?? 0} sub="A01/X15 Recovery" />
                <MetricTile label="Spend Facts" value={ops?.spendFacts.length ?? 0} sub="Governed Spend Ledger" />
                <MetricTile label="Metric Snapshots" value={wf?.configurationAndAnalytics.metricSnapshots ?? 0} sub="analytics.metric_snapshots" />
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Live 21-Domain Canonical Schema Footprint
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(overview?.sharedDomains ?? []).map((s) => (
                    <Badge key={s} variant="slate" className="bg-white text-slate-700">
                      {s}
                    </Badge>
                  ))}
                  {(overview?.sccOwnedDomains ?? []).map((s) => (
                    <Badge key={s} className="bg-blue-50 text-blue-800 border border-blue-200">
                      {s}
                    </Badge>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* 6. SUPPLIER COMMUNICATION */}
          {active === 'communication' && (
            <div className="space-y-3">
              <div className="text-xs text-slate-600">
                Governed outbound supplier dispute &amp; clarification threads linked to active assurance cases.
              </div>
              <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                {(ops?.communicationThreads ?? []).length === 0 ? (
                  <div className="p-4 text-xs text-slate-500">No active supplier communication threads yet.</div>
                ) : (
                  (ops?.communicationThreads ?? []).map((t) => (
                    <div key={t.id} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                      <div>
                        <span className="font-semibold text-slate-900">{t.threadCode}</span>
                        <span className="mx-2 text-slate-300">|</span>
                        <span className="text-slate-700">{t.subject}</span>
                      </div>
                      <Badge variant="slate">{t.status}</Badge>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* 7. CONTINUOUS MONITORING */}
          {active === 'monitoring' && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                <MetricTile label="Monitoring Rules" value={ops?.monitoringRules.length ?? 0} sub="Active SLA & Expiry Watches" />
                <MetricTile label="Monitoring Alerts" value={ops?.monitoringAlerts.length ?? 0} sub="Triggered Contract Signals" />
                <MetricTile label="Config Sets" value={wf?.configurationAndAnalytics.configurationSets ?? 0} sub="configuration.configuration_sets" />
              </div>

              <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
                {(ops?.monitoringAlerts ?? []).length === 0 ? (
                  <div className="p-4 text-xs text-slate-500">No active monitoring alerts triggered.</div>
                ) : (
                  (ops?.monitoringAlerts ?? []).map((a) => (
                    <div key={a.id} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                      <div>
                        <span className="font-semibold text-slate-900">{a.subjectEntityType}</span>
                        <span className="mx-2 text-slate-300">|</span>
                        <span className="text-slate-700">{a.alertMessage}</span>
                      </div>
                      <Badge variant="slate">{a.status}</Badge>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* End-to-End Flow Step Footer */}
          <div className="flex items-center justify-between border-t border-slate-100 pt-4">
            <Button
              size="sm"
              variant="outline"
              disabled={activeIdx === 0}
              onClick={() => setActive(SEVEN_CAPABILITIES[activeIdx - 1].id)}
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              {activeIdx > 0 ? SEVEN_CAPABILITIES[activeIdx - 1].short : 'Start'}
            </Button>
            <div className="text-xs text-slate-400">
              End-to-End V4 Flow · Step {activeCap.step} of 7
            </div>
            <Button
              size="sm"
              disabled={activeIdx === SEVEN_CAPABILITIES.length - 1}
              onClick={() => setActive(SEVEN_CAPABILITIES[activeIdx + 1].id)}
            >
              {activeIdx < SEVEN_CAPABILITIES.length - 1
                ? `Next: ${SEVEN_CAPABILITIES[activeIdx + 1].short}`
                : 'Flow Complete'}
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </CardContent>
      </Card>

      <DemoDocumentUploadDialog
        open={uploadOpen}
        onOpenChange={setUploadOpen}
        onUploaded={() => void loadAll()}
      />
    </div>
  )
}

function MetricTile({ label, value, sub }: { label: string; value: number; sub: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3.5 py-3">
      <div className="text-[11px] font-medium text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-bold text-slate-900">{value}</div>
      <div className="mt-0.5 text-[10px] font-mono text-slate-400 truncate">{sub}</div>
    </div>
  )
}
