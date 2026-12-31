import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Database,
  FileSearch,
  GitMerge,
  PackageCheck,
  Play,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Upload,
  UserCheck,
  Wrench,
} from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { DemoDocumentUploadDialog } from '@/components/shared/DemoDocumentUploadDialog'
import {
  fetchV4OperationsSummary,
  type V4OperationsSummaryBundle,
} from '@/services/v4OperationsApi'
import {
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

type ScenarioId = 'goods' | 'services' | 'commercial' | 'recovery'

const SCENARIOS: {
  id: ScenarioId
  tag: string
  title: string
  icon: typeof PackageCheck
  path: string
  issue: string
  evidence: string
  impact: string
  action: string
}[] = [
  {
    id: 'goods',
    tag: 'Goods',
    title: 'Warranty replacement billed after QMS rejection',
    icon: PackageCheck,
    path: '/goods-assurance',
    issue: 'Supplier billed replacement parts covered by free warranty.',
    evidence: 'QMS rejection + GRN + Invoice + Warranty clause',
    impact: 'Duplicate payment prevented',
    action: 'Hold payment & request warranty credit',
  },
  {
    id: 'services',
    tag: 'Services',
    title: 'Maintenance billed without completion proof',
    icon: Wrench,
    path: '/services-assurance',
    issue: 'Preventive maintenance invoiced with no verified work order.',
    evidence: 'CMMS work orders + Service entries + SLA rates',
    impact: 'Unsupported service billing blocked',
    action: 'Hold invoice & request completion sign-off',
  },
  {
    id: 'commercial',
    tag: 'Commercial',
    title: 'Price amendment not applied on invoice',
    icon: ShieldAlert,
    path: '/assurance-cases',
    issue: 'INV-88412 billed +10% above executed §4.2 price cap.',
    evidence: 'Contract amendment §4.2 + Invoice INV-88412',
    impact: '$45,600 overbill (Case SAC-2026-101)',
    action: 'Approve variance & issue credit claim',
  },
  {
    id: 'recovery',
    tag: 'Recovery',
    title: 'Approved supplier credit not received',
    icon: Scale,
    path: '/obligations-recovery',
    issue: 'Earned volume rebates (§7.4) & credits missing in AP.',
    evidence: 'Credit entitlements + Supplier email + AP ledger',
    impact: 'Direct cash recovery opportunity',
    action: 'Escalate credit memo offset',
  },
]

type StepId =
  | 'ingestion'
  | 'extraction'
  | 'mapping'
  | 'assessment'
  | 'exceptions'
  | 'investigation'
  | 'approval'
  | 'monitoring'

const STEPS: {
  id: StepId
  n: number
  label: string
  status: 'Live' | 'Partial'
  icon: typeof Database
  path: string
}[] = [
  { id: 'ingestion', n: 1, label: 'Ingest', status: 'Live', icon: Database, path: '/documents' },
  { id: 'extraction', n: 2, label: 'Extract', status: 'Live', icon: FileSearch, path: '/documents' },
  { id: 'mapping', n: 3, label: 'Map', status: 'Live', icon: GitMerge, path: '/evidence-correlation' },
  { id: 'assessment', n: 4, label: 'Assess', status: 'Live', icon: ShieldCheck, path: '/goods-assurance' },
  { id: 'exceptions', n: 5, label: 'Flag', status: 'Live', icon: AlertTriangle, path: '/assurance-cases' },
  { id: 'investigation', n: 6, label: 'Investigate', status: 'Partial', icon: Sparkles, path: '/ai-assistant' },
  { id: 'approval', n: 7, label: 'Approve', status: 'Live', icon: UserCheck, path: '/workflows' },
  { id: 'monitoring', n: 8, label: 'Monitor', status: 'Live', icon: Activity, path: '/event-monitoring' },
]

export function V4CommandCenterPage() {
  const navigate = useNavigate()
  const [scenarioId, setScenarioId] = useState<ScenarioId>('commercial')
  const [stepId, setStepId] = useState<StepId>('ingestion')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [running, setRunning] = useState(false)
  const [ruleRun, setRuleRun] = useState<V4RuleRunResponse | null>(null)

  const [overview, setOverview] = useState<CanonicalWorkflowOverview | null>(null)
  const [suppliers, setSuppliers] = useState<CanonicalSupplierItem[]>([])
  const [contracts, setContracts] = useState<CanonicalContractItem[]>([])
  const [obligations, setObligations] = useState<CanonicalObligationItem[]>([])
  const [evidence, setEvidence] = useState<CanonicalEvidenceItem[]>([])
  const [cases, setCases] = useState<CanonicalAssuranceCaseItem[]>([])
  const [ops, setOps] = useState<V4OperationsSummaryBundle | null>(null)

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
      setError(e instanceof Error ? e.message : 'Failed to load data')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  async function handleRunCheck() {
    setRunning(true)
    setError(null)
    try {
      const res = await runV4DomainRules({ scenarios: ['C02', 'C05', 'P02', 'Q02'] })
      setRuleRun(res)
      setStepId('exceptions')
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Assessment failed')
    } finally {
      setRunning(false)
    }
  }

  const wf = overview?.workflows
  const sc = SCENARIOS.find((s) => s.id === scenarioId) ?? SCENARIOS[2]
  const step = STEPS.find((s) => s.id === stepId) ?? STEPS[0]
  const exposure = cases.reduce((sum, c) => sum + (c.claimAmount ? Number(c.claimAmount) || 0 : 0), 0)

  return (
    <div className="space-y-4">
      {/* Compact Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h1 className="text-lg font-bold text-slate-900">SCC V4 Assurance</h1>
          <Badge variant="emerald">Live · Read-Only Sources</Badge>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" onClick={() => setUploadOpen(true)} className="bg-blue-600 hover:bg-blue-700 text-white">
            <Upload className="h-3.5 w-3.5" />
            Upload Document
          </Button>
          <Button size="sm" variant="outline" onClick={() => void handleRunCheck()} disabled={running}>
            <Play className="h-3.5 w-3.5 text-blue-600" />
            {running ? 'Running...' : 'Run Check'}
          </Button>
          <Button size="sm" variant="outline" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          </Button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>
      )}

      {/* 6 KPIs */}
      <div className="grid grid-cols-3 lg:grid-cols-6 gap-2.5">
        <Kpi label="Suppliers" value={String(wf?.supplierManagement.suppliers ?? 0)} onClick={() => navigate('/suppliers')} />
        <Kpi label="Contracts" value={String(wf?.contractsAndVersioning.contracts ?? 0)} onClick={() => navigate('/contracts')} />
        <Kpi label="Obligations" value={String(wf?.obligationsAndEvidence.obligations ?? 0)} onClick={() => navigate('/documents')} />
        <Kpi label="Checks" value={String(wf?.assuranceAndEvaluation.evaluationResults ?? 0)} onClick={() => navigate('/evidence-correlation')} />
        <Kpi label="Open Cases" value={String(wf?.assuranceAndEvaluation.assuranceCases ?? 0)} tone="amber" onClick={() => navigate('/assurance-cases')} />
        <Kpi label="Exposure" value={`$${exposure.toLocaleString('en-US', { maximumFractionDigits: 0 })}`} tone="rose" onClick={() => navigate('/obligations-recovery')} />
      </div>

      {/* 4 Core MVP Scenarios */}
      <Card className="border-slate-200">
        <CardContent className="p-4 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2">
            {SCENARIOS.map((item) => {
              const Icon = item.icon
              const active = item.id === sc.id
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setScenarioId(item.id)}
                  className={`flex items-start gap-2.5 rounded-md border p-3 text-left transition-colors cursor-pointer ${
                    active ? 'border-blue-600 bg-blue-50/70' : 'border-slate-200 bg-white hover:bg-slate-50'
                  }`}
                >
                  <Icon className={`h-4 w-4 mt-0.5 shrink-0 ${active ? 'text-blue-600' : 'text-slate-400'}`} />
                  <div className="min-w-0">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-blue-700">{item.tag}</div>
                    <div className="text-xs font-semibold text-slate-900 leading-snug">{item.title}</div>
                  </div>
                </button>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 flex-1">
              <div>
                <span className="text-[10px] font-semibold uppercase text-slate-400 block">Issue</span>
                <span className="text-slate-800 font-medium">{sc.issue}</span>
              </div>
              <div>
                <span className="text-[10px] font-semibold uppercase text-slate-400 block">Evidence</span>
                <span className="text-slate-700">{sc.evidence}</span>
              </div>
              <div>
                <span className="text-[10px] font-semibold uppercase text-slate-400 block">Impact</span>
                <span className="text-rose-700 font-semibold">{sc.impact}</span>
              </div>
              <div>
                <span className="text-[10px] font-semibold uppercase text-slate-400 block">Next Step</span>
                <span className="text-blue-800 font-medium">{sc.action}</span>
              </div>
            </div>
            <Button size="sm" onClick={() => navigate(sc.path)} className="shrink-0">
              Open
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* 8-Step Automatic Flow */}
      <Card className="border-slate-200">
        <CardContent className="p-4 space-y-3">
          <div className="grid grid-cols-4 lg:grid-cols-8 gap-1.5">
            {STEPS.map((st) => {
              const Icon = st.icon
              const active = st.id === step.id
              return (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => setStepId(st.id)}
                  className={`flex items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-xs font-semibold transition-colors cursor-pointer ${
                    active
                      ? 'border-blue-600 bg-blue-600 text-white'
                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">{st.n}. {st.label}</span>
                </button>
              )
            })}
          </div>

          <div className="flex items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-slate-900">{step.n}. {step.label}</span>
              <Badge variant={step.status === 'Live' ? 'emerald' : 'amber'}>{step.status}</Badge>
            </div>
            <Button size="sm" variant="outline" onClick={() => navigate(step.path)}>
              Open Workspace
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </div>

          {/* Crisp Live Data Table for Selected Step */}
          {step.id === 'ingestion' && (
            <SimpleList
              rows={evidence.map((e) => ({
                left: e.recordCode ?? 'EVD',
                mid: e.title ?? 'Evidence',
                right: e.status,
              }))}
              empty="No ingested evidence yet."
            />
          )}

          {step.id === 'extraction' && (
            <SimpleList
              rows={obligations.map((o) => ({
                left: o.recordCode ?? 'OBL',
                mid: `${o.title ?? 'Obligation'}${o.clauseRef ? ` (${o.clauseRef})` : ''}`,
                right: o.status,
              }))}
              empty="No obligations extracted."
            />
          )}

          {step.id === 'mapping' && (
            <SimpleList
              rows={contracts.map((c) => ({
                left: c.contractNumber,
                mid: c.title,
                right: c.status,
              }))}
              empty="No mapped contracts."
            />
          )}

          {(step.id === 'assessment' || step.id === 'exceptions') && (
            <div className="space-y-2">
              {ruleRun && (
                <div className="text-xs text-blue-800 bg-blue-50 border border-blue-200 rounded px-3 py-1.5">
                  Run {ruleRun.runCode}: {ruleRun.findingsCount} findings · ${ruleRun.totalExposureAmount}
                </div>
              )}
              <SimpleList
                rows={cases.map((c) => ({
                  left: c.recordCode ?? 'CASE',
                  mid: c.title ?? 'Assurance Case',
                  right: c.claimAmount ? `$${c.claimAmount}` : c.status,
                }))}
                empty="No open exceptions."
              />
            </div>
          )}

          {step.id === 'investigation' && (
            <SimpleList
              rows={cases.map((c) => ({
                left: c.recordCode ?? 'CASE',
                mid: c.title ?? 'Investigation',
                right: 'AI Guided (Partial)',
              }))}
              empty="No active investigations."
            />
          )}

          {step.id === 'approval' && (
            <SimpleList
              rows={cases.map((c) => ({
                left: c.recordCode ?? 'CASE',
                mid: c.title ?? 'Pending Approval',
                right: c.status,
              }))}
              empty="No items pending approval."
            />
          )}

          {step.id === 'monitoring' && (
            <SimpleList
              rows={(ops?.monitoringRules ?? []).map((r) => ({
                left: r.ruleCode,
                mid: r.name,
                right: r.severity,
              }))}
              empty={`${suppliers.length} suppliers · ${contracts.length} contracts actively monitored.`}
            />
          )}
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

function Kpi({
  label,
  value,
  tone = 'slate',
  onClick,
}: {
  label: string
  value: string
  tone?: 'slate' | 'amber' | 'rose'
  onClick: () => void
}) {
  const color = tone === 'rose' ? 'text-rose-700' : tone === 'amber' ? 'text-amber-700' : 'text-slate-900'
  return (
    <button
      type="button"
      onClick={onClick}
      className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-left hover:border-blue-300 cursor-pointer"
    >
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className={`text-xl font-bold ${color}`}>{value}</div>
    </button>
  )
}

function SimpleList({
  rows,
  empty,
}: {
  rows: { left: string; mid: string; right: string }[]
  empty: string
}) {
  if (rows.length === 0) {
    return <div className="rounded-md border border-slate-200 px-3 py-2.5 text-xs text-slate-500">{empty}</div>
  }
  return (
    <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
      {rows.map((r, i) => (
        <div key={i} className="flex items-center justify-between gap-3 px-3 py-2 text-xs">
          <div className="min-w-0 truncate">
            <span className="font-semibold text-slate-900">{r.left}</span>
            <span className="mx-2 text-slate-300">|</span>
            <span className="text-slate-700">{r.mid}</span>
          </div>
          <Badge variant="slate" className="shrink-0">{r.right}</Badge>
        </div>
      ))}
    </div>
  )
}
