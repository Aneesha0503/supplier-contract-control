import { useEffect, useState } from 'react'
import { Database, Play, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import {
  getV4DomainCatalog,
  runV4DomainRules,
  type V4DomainCatalogResponse,
  type V4RuleRunResponse,
} from '@/services/v4DomainsApi'
import { fetchV4OperationsSummary, type V4OperationsSummaryBundle } from '@/services/v4OperationsApi'

export function ConversationalAiPage() {
  const [catalog, setCatalog] = useState<V4DomainCatalogResponse | null>(null)
  const [ops, setOps] = useState<V4OperationsSummaryBundle | null>(null)
  const [ruleRun, setRuleRun] = useState<V4RuleRunResponse | null>(null)
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function loadLiveContext() {
    setLoading(true)
    setError(null)
    try {
      const [c, o] = await Promise.all([getV4DomainCatalog(), fetchV4OperationsSummary()])
      setCatalog(c)
      setOps(o)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load live V4 evidence context')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadLiveContext()
  }, [])

  async function handleRunDeterministicCheck() {
    setRunning(true)
    setError(null)
    try {
      const res = await runV4DomainRules({ scenarios: ['C02', 'C05', 'P02', 'Q02'] })
      setRuleRun(res)
      await loadLiveContext()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to run V4 deterministic rules')
    } finally {
      setRunning(false)
    }
  }

  const q = query.trim().toLowerCase()
  const matchingFindings = (ops?.findings ?? []).filter(
    (f) =>
      !q ||
      `${f.findingCode} ${f.scenarioCode} ${f.ruleId} ${f.severity} ${f.status} ${f.explanation}`
        .toLowerCase()
        .includes(q),
  )

  return (
    <div className="space-y-6">
      <PageHeader
        title="V4 Evidence-Grounded Assurance Assistant"
        description="Live PostgreSQL V4 investigation workspace — zero mock responses. Queries real tenant-scoped V4 findings, 21-domain canonical catalog, and deterministic C02/C05/P02/Q02 rule evaluations."
        actions={
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => void loadLiveContext()} disabled={loading}>
              <RefreshCw className={`mr-2 h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
              Refresh Live Context
            </Button>
            <Button size="sm" onClick={() => void handleRunDeterministicCheck()} disabled={running}>
              <Play className="mr-2 h-4 w-4" />
              {running ? 'Running Rules...' : 'Run C02/C05/P02/Q02 Rules'}
            </Button>
          </div>
        }
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500 flex items-center gap-1.5">
              <Database className="h-3.5 w-3.5" /> V4 Canonical Schema
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">
              {catalog ? `${catalog.totalCanonicalTables} Tables (${catalog.completeCoveragePct}%)` : '—'}
            </div>
            <p className="text-xs text-slate-500 mt-1">Single baseline 0001_v4_baseline · 21 V4 Domains</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500 flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5" /> Live Persisted V4 Findings
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">{ops?.findings.length ?? 0}</div>
            <p className="text-xs text-slate-500 mt-1">
              Backed by PostgreSQL v4_findings + v4_evidence_assessments
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500 flex items-center gap-1.5">
              <Sparkles className="h-3.5 w-3.5" /> Latest Deterministic Run
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">
              {ruleRun ? `${ruleRun.findingsCount} Findings ($${ruleRun.totalExposureAmount})` : 'Ready'}
            </div>
            <p className="text-xs text-slate-500 mt-1">
              {ruleRun ? ruleRun.runCode : 'Click Run C02/C05/P02/Q02 Rules to evaluate live V4 records'}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Search Live V4 Findings & Evidence</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <Input
            placeholder="Filter live PostgreSQL findings by scenario (C01, C02, C05, P02, Q02), rule ID, severity, or explanation..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          {matchingFindings.length === 0 ? (
            <p className="text-sm text-slate-500">
              No persisted V4 findings match the current filter. Create V4 commercial/procurement/quality records in the V4 Command Center and run deterministic rules to generate evidence-backed findings.
            </p>
          ) : (
            <div className="space-y-2">
              {matchingFindings.map((f) => (
                <div key={f.id} className="rounded-lg border p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {f.findingCode} · {f.scenarioCode} ({f.ruleId})
                    </span>
                    <div className="flex items-center gap-2">
                      <Badge variant={f.severity === 'HIGH' ? 'red' : 'amber'}>{f.severity}</Badge>
                      <span className="font-mono font-semibold">
                        {f.financialExposureAmount} {f.currencyCode}
                      </span>
                    </div>
                  </div>
                  <p className="text-slate-600">{f.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
