import { useCallback, useEffect, useState } from 'react'
import { Building2, Database, Globe2, Layers, Play, RefreshCw, ShieldCheck, Wallet } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import {
  createV4BusinessUnit,
  fetchV4OrgHierarchy,
  fetchV4ReferenceData,
} from '@/services/v4FoundationApi'
import { fetchV4SupplierHierarchy } from '@/services/v4SupplierMdmApi'
import {
  createV4CreditEntitlement,
  fetchV4OperationsSummary,
  type V4OperationsSummaryBundle,
} from '@/services/v4OperationsApi'
import {
  fetchV4GlobalAutomotiveSummary,
  recordV4FxRate,
  type V4GlobalAutomotiveSummaryBundle,
} from '@/services/v4GlobalAutomotiveApi'
import {
  createV4DomainRecord,
  getV4DomainCatalog,
  listV4DomainRecords,
  runV4DomainRules,
  type V4DomainCatalogResponse,
  type V4DomainRecordsResponse,
  type V4RuleRunResponse,
} from '@/services/v4DomainsApi'
import type { V4OrgHierarchyBundle, V4ReferenceDataBundle } from '@/types/v4Foundation'
import type { V4SupplierHierarchyBundle } from '@/types/v4SupplierMdm'

type V4Tab = 'foundation' | 'suppliers' | 'operations' | 'global' | 'domains' | 'rules'

export function V4CommandCenterPage() {
  const [activeTab, setActiveTab] = useState<V4Tab>('foundation')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [refData, setRefData] = useState<V4ReferenceDataBundle | null>(null)
  const [orgHier, setOrgHier] = useState<V4OrgHierarchyBundle | null>(null)
  const [supHier, setSupHier] = useState<V4SupplierHierarchyBundle | null>(null)
  const [ops, setOps] = useState<V4OperationsSummaryBundle | null>(null)
  const [globalAuto, setGlobalAuto] = useState<V4GlobalAutomotiveSummaryBundle | null>(null)
  const [catalog, setCatalog] = useState<V4DomainCatalogResponse | null>(null)
  const [selectedTable, setSelectedTable] = useState<string>('v4_rebate_programs')
  const [domainRecords, setDomainRecords] = useState<V4DomainRecordsResponse | null>(null)
  const [newRecCode, setNewRecCode] = useState('')
  const [newRecName, setNewRecName] = useState('')
  const [newRecAmount, setNewRecAmount] = useState('100000.0000')
  const [ruleRunResult, setRuleRunResult] = useState<V4RuleRunResponse | null>(null)
  const [runningRules, setRunningRules] = useState(false)

  // Quick live create inputs
  const [buCode, setBuCode] = useState('')
  const [buName, setBuName] = useState('')
  const [credCode, setCredCode] = useState('')
  const [credAmount, setCredAmount] = useState('5000.0000')
  const [fxRate, setFxRate] = useState('1.08500000')
  const [actionMsg, setActionMsg] = useState<string | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [r, o, s, op, g, cat] = await Promise.all([
        fetchV4ReferenceData(),
        fetchV4OrgHierarchy(),
        fetchV4SupplierHierarchy(),
        fetchV4OperationsSummary(),
        fetchV4GlobalAutomotiveSummary(),
        getV4DomainCatalog(),
      ])
      setRefData(r)
      setOrgHier(o)
      setSupHier(s)
      setOps(op)
      setGlobalAuto(g)
      setCatalog(cat)
      const recs = await listV4DomainRecords(selectedTable)
      setDomainRecords(recs)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load V4 Command Center data')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  async function handleCreateBu() {
    const corpId = orgHier?.corporateOrganisations[0]?.id
    if (!corpId || !buCode.trim() || !buName.trim()) return
    setActionMsg(null)
    try {
      await createV4BusinessUnit({ corporate_org_id: corpId, unit_code: buCode.trim(), name: buName.trim() })
      setBuCode('')
      setBuName('')
      setActionMsg('Created V4 Business Unit in PostgreSQL.')
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create business unit')
    }
  }

  async function handleCreateCredit() {
    if (!credCode.trim()) return
    setActionMsg(null)
    try {
      await createV4CreditEntitlement({
        entitlement_code: credCode.trim(),
        entitled_amount: credAmount,
        currency_code: 'USD',
        due_date: '2026-12-31',
      })
      setCredCode('')
      setActionMsg('Created A01 V4 Credit Entitlement in PostgreSQL.')
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create credit entitlement')
    }
  }

  async function handleRecordFx() {
    setActionMsg(null)
    try {
      await recordV4FxRate({
        provider_source: 'ECB',
        base_currency_code: 'EUR',
        quote_currency_code: 'USD',
        fixing_date: new Date().toISOString().slice(0, 10),
        exchange_rate: fxRate,
        source_version: `ECB-${Date.now()}`,
      })
      setActionMsg('Recorded append-only E04/X11 FX Rate in PostgreSQL.')
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to record FX rate')
    }
  }

  async function handleSelectTable(tname: string) {
    setSelectedTable(tname)
    try {
      const recs = await listV4DomainRecords(tname)
      setDomainRecords(recs)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load V4 entity records')
    }
  }

  async function handleCreateDomainRecord() {
    if (!newRecCode.trim() || !newRecName.trim()) return
    setActionMsg(null)
    try {
      await createV4DomainRecord(selectedTable, {
        record_code: newRecCode.trim(),
        name: newRecName.trim(),
        currency_code: 'USD',
        amount_value: newRecAmount.trim() || undefined,
      })
      setNewRecCode('')
      setNewRecName('')
      setActionMsg(`Created live V4 record in ${selectedTable} (with forced RLS + audit_logs).`)
      await handleSelectTable(selectedTable)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create V4 canonical record')
    }
  }

  async function handleRunV4Rules() {
    setRunningRules(true)
    setError(null)
    setActionMsg(null)
    try {
      const res = await runV4DomainRules({ scenarios: ['C02', 'C05', 'P02', 'Q02'] })
      setRuleRunResult(res)
      setActionMsg(
        `Executed ${res.runCode}: ${res.findingsCount} findings ($${res.totalExposureAmount} total exposure) persisted to PostgreSQL.`,
      )
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to execute V4 deterministic rules')
    } finally {
      setRunningRules(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="SCC V4 Enterprise Command Center"
        description="Live PostgreSQL V4 Canonical Schema (Single 0001_v4_baseline · 247 Tables · 240 Forced RLS Policies · 100% 225/225 Entity Coverage) across all 21 V4 Domains + Deterministic C02/C05/P02/Q02 Rules."
        actions={
          <Button variant="outline" size="sm" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw className={`mr-2 h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh Live V4 Data
          </Button>
        }
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {actionMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {actionMsg}
        </div>
      )}

      {/* Top V4 Live KPI Strip */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500">V4 Reference & Org</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">
              {(refData?.currencies.length ?? 0)} Currencies · {(orgHier?.businessUnits.length ?? 0)} BUs
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Tenant: {orgHier?.tenant?.tenantKey ?? '—'} ({orgHier?.tenant?.deploymentTier ?? 'SHARED_RLS'})
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500">3-Tier Supplier MDM</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">
              {(supHier?.groups.length ?? 0)} Groups · {(supHier?.legalEntities.length ?? 0)} Entities
            </div>
            <p className="text-xs text-slate-500 mt-1">
              {(supHier?.sites.length ?? 0)} Sites · {(supHier?.siteApprovals.length ?? 0)} Site Approvals
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500">Assurance & A01 Credits</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">
              {(ops?.findings.length ?? 0)} Findings · {(ops?.creditEntitlements.length ?? 0)} Credits
            </div>
            <p className="text-xs text-slate-500 mt-1">
              {(ops?.communicationThreads.length ?? 0)} Comm Threads · {(ops?.spendFacts.length ?? 0)} Spend Facts
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium uppercase text-slate-500">Global Auto & EAM</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-slate-900">
              {(globalAuto?.assets.length ?? 0)} Assets · {(globalAuto?.fxRates.length ?? 0)} FX Rates
            </div>
            <p className="text-xs text-slate-500 mt-1">
              {(globalAuto?.tariffMeasures.length ?? 0)} Tariffs · {(globalAuto?.sanctionsScreenings.length ?? 0)} Sanctions
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Tab Bar */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        <Button variant={activeTab === 'foundation' ? 'default' : 'outline'} size="sm" onClick={() => setActiveTab('foundation')}>
          <Layers className="mr-1.5 h-4 w-4" /> Platform, Org & Reference
        </Button>
        <Button variant={activeTab === 'suppliers' ? 'default' : 'outline'} size="sm" onClick={() => setActiveTab('suppliers')}>
          <Building2 className="mr-1.5 h-4 w-4" /> 3-Tier Supplier MDM
        </Button>
        <Button variant={activeTab === 'operations' ? 'default' : 'outline'} size="sm" onClick={() => setActiveTab('operations')}>
          <Wallet className="mr-1.5 h-4 w-4" /> Assurance, A01 Credits & Analytics
        </Button>
        <Button variant={activeTab === 'global' ? 'default' : 'outline'} size="sm" onClick={() => setActiveTab('global')}>
          <Globe2 className="mr-1.5 h-4 w-4" /> Global Auto (EAM, Trade, FX, Sanctions)
        </Button>
        <Button variant={activeTab === 'domains' ? 'default' : 'outline'} size="sm" onClick={() => setActiveTab('domains')}>
          <Database className="mr-1.5 h-4 w-4" /> All 21 V4 Domains ({catalog?.totalCanonicalTables ?? 247})
        </Button>
        <Button variant={activeTab === 'rules' ? 'default' : 'outline'} size="sm" onClick={() => setActiveTab('rules')}>
          <Play className="mr-1.5 h-4 w-4" /> V4 Rules (C02/C05/P02/Q02)
        </Button>
      </div>

      {/* Tab 1: Platform, Org & Reference */}
      {activeTab === 'foundation' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Corporate Organisations & Business Units</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                {(orgHier?.corporateOrganisations ?? []).map((c) => (
                  <div key={c.id} className="flex items-center justify-between rounded border p-2.5 text-sm">
                    <div>
                      <div className="font-semibold text-slate-900">{c.name}</div>
                      <div className="text-xs text-slate-500">
                        Code: {c.orgCode} · {c.countryCode} · {c.defaultCurrencyCode}
                      </div>
                    </div>
                    <Badge variant="emerald">{c.status}</Badge>
                  </div>
                ))}
              </div>
              <div className="flex gap-2">
                <Input placeholder="BU Code (e.g. EV-BATTERY)" value={buCode} onChange={(e) => setBuCode(e.target.value)} />
                <Input placeholder="Business Unit Name" value={buName} onChange={(e) => setBuName(e.target.value)} />
                <Button size="sm" onClick={() => void handleCreateBu()}>Add BU</Button>
              </div>
              <div className="space-y-1.5">
                {(orgHier?.businessUnits ?? []).map((b) => (
                  <div key={b.id} className="flex justify-between rounded bg-slate-50 px-3 py-2 text-xs">
                    <span className="font-medium">{b.unitCode} — {b.name}</span>
                    <span className="text-slate-500">{b.status}</span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Governed ISO Reference Data (D06)</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div>
                <div className="mb-1 font-semibold text-slate-700">Currencies ({refData?.currencies.length ?? 0})</div>
                <div className="flex flex-wrap gap-1.5">
                  {(refData?.currencies ?? []).map((c) => (
                    <Badge key={c.code} variant="blue">{c.code} ({c.symbol})</Badge>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-1 font-semibold text-slate-700">Countries ({refData?.countries.length ?? 0})</div>
                <div className="flex flex-wrap gap-1.5">
                  {(refData?.countries ?? []).map((c) => (
                    <Badge key={c.code} variant="slate">{c.code} — {c.name}</Badge>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-1 font-semibold text-slate-700">Incoterms 2020 ({refData?.incoterms.length ?? 0})</div>
                <div className="flex flex-wrap gap-1.5">
                  {(refData?.incoterms ?? []).map((i) => (
                    <Badge key={i.code} variant="slate">{i.code}</Badge>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-1 font-semibold text-slate-700">Units of Measure ({refData?.unitsOfMeasure.length ?? 0})</div>
                <div className="flex flex-wrap gap-1.5">
                  {(refData?.unitsOfMeasure ?? []).map((u) => (
                    <Badge key={u.code} variant="slate">{u.code} ({u.name})</Badge>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Tab 2: 3-Tier Supplier MDM */}
      {activeTab === 'suppliers' && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">3-Tier Supplier Hierarchy (Groups → Legal Entities → Sites)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {(supHier?.legalEntities ?? []).map((le) => {
              const sites = (supHier?.sites ?? []).filter((s) => s.supplierLegalEntityId === le.id)
              return (
                <div key={le.id} className="rounded-lg border p-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="font-semibold text-slate-900">{le.legalName}</div>
                      <div className="text-xs text-slate-500">
                        Entity: {le.entityCode} · Country: {le.countryCode} · Tax ID: {le.jurisdictionalTaxId ?? '—'}
                      </div>
                    </div>
                    <Badge variant="emerald">{le.status}</Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {sites.map((s) => (
                      <Badge key={s.id} variant="blue">
                        Site: {s.siteCode} ({s.countryCode})
                      </Badge>
                    ))}
                  </div>
                </div>
              )
            })}
          </CardContent>
        </Card>
      )}

      {/* Tab 3: Assurance, A01 Credits, Comm, Monitoring & Spend */}
      {activeTab === 'operations' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">A01 / X15 Supplier Credit Entitlement Ledger</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex gap-2">
                <Input placeholder="Entitlement Code (e.g. CRED-2026-01)" value={credCode} onChange={(e) => setCredCode(e.target.value)} />
                <Input placeholder="Amount" value={credAmount} onChange={(e) => setCredAmount(e.target.value)} className="w-36" />
                <Button size="sm" onClick={() => void handleCreateCredit()}>Record Credit</Button>
              </div>
              {(ops?.creditEntitlements ?? []).length === 0 ? (
                <p className="text-xs text-slate-500">No credit entitlements recorded yet. Create one above to test A01 persistence.</p>
              ) : (
                (ops?.creditEntitlements ?? []).map((c) => (
                  <div key={c.id} className="flex items-center justify-between rounded border p-2.5 text-xs">
                    <div>
                      <div className="font-semibold text-slate-900">{c.entitlementCode}</div>
                      <div className="text-slate-500">
                        Entitled: {c.currencyCode} {c.entitledAmount} · Remaining: {c.remainingAmount} · Due: {c.dueDate}
                      </div>
                    </div>
                    <Badge variant="emerald">{c.status}</Badge>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">V4 Durable Findings & Reconciled Spend Facts</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="font-semibold text-slate-700">Findings ({ops?.findings.length ?? 0})</div>
              {(ops?.findings ?? []).map((f) => (
                <div key={f.id} className="rounded border p-2">
                  <span className="font-semibold">{f.findingCode}</span> [{f.scenarioCode}] — {f.currencyCode} {f.financialExposureAmount} ({f.severity})
                </div>
              ))}
              <div className="font-semibold text-slate-700 pt-2">Reconciled Spend Facts ({ops?.spendFacts.length ?? 0})</div>
              {(ops?.spendFacts ?? []).map((sf) => (
                <div key={sf.id} className="rounded border p-2">
                  {sf.periodMonth}: Net Reconciled {sf.currencyCode} {sf.netReconciledSpend} (Invoiced {sf.invoicedAmount} − Credited {sf.creditedAmount})
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Tab 4: Global Automotive */}
      {activeTab === 'global' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-600" /> Append-Only FX Rate Sets (E04 / X11)
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex gap-2">
                <Input placeholder="EUR/USD Rate" value={fxRate} onChange={(e) => setFxRate(e.target.value)} />
                <Button size="sm" onClick={() => void handleRecordFx()}>Record ECB EUR/USD</Button>
              </div>
              {(globalAuto?.fxRates ?? []).map((fx) => (
                <div key={fx.id} className="flex justify-between rounded border p-2 text-xs">
                  <span className="font-medium">{fx.pair} = {fx.exchangeRate}</span>
                  <span className="text-slate-500">{fx.providerSource} · {fx.fixingDate}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">EAM Assets, Tariffs & Human-Reviewed Sanctions</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              <div><strong>EAM Assets:</strong> {(globalAuto?.assets.length ?? 0)}</div>
              <div><strong>Tariff Measures (E03):</strong> {(globalAuto?.tariffMeasures.length ?? 0)}</div>
              <div><strong>Sanctions Screenings (E01/X10):</strong> {(globalAuto?.sanctionsScreenings.length ?? 0)}</div>
              {(globalAuto?.sanctionsScreenings ?? []).map((s) => (
                <div key={s.id} className="flex justify-between rounded border p-2">
                  <span>{s.screeningCode} — {s.matchedName} ({s.matchScore})</span>
                  <Badge variant="amber">{s.reviewStatus}</Badge>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Tab 5: All 21 V4 Domains Canonical Explorer */}
      {activeTab === 'domains' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-1">
            <CardHeader>
              <CardTitle className="text-base">
                21 V4 Domains ({catalog?.dynamicEndpointTables ?? 130} Canonical Tables)
              </CardTitle>
            </CardHeader>
            <CardContent className="max-h-[480px] overflow-y-auto space-y-3 text-xs">
              {Object.entries(catalog?.domains ?? {}).map(([domain, entities]) => (
                <div key={domain} className="space-y-1">
                  <div className="font-semibold uppercase text-slate-600">
                    {domain} ({entities.length})
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {entities.map((ent) => (
                      <Button
                        key={ent.tableName}
                        size="sm"
                        variant={selectedTable === ent.tableName ? 'default' : 'outline'}
                        className="h-6 px-2 text-[11px]"
                        onClick={() => void handleSelectTable(ent.tableName)}
                      >
                        {ent.entityName}
                      </Button>
                    ))}
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base">
                Live Table: <code className="text-blue-700">{selectedTable}</code> ({domainRecords?.total ?? 0} rows)
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
                <Input placeholder="Record Code" value={newRecCode} onChange={(e) => setNewRecCode(e.target.value)} />
                <Input placeholder="Name" value={newRecName} onChange={(e) => setNewRecName(e.target.value)} />
                <Input placeholder="Amount (USD)" value={newRecAmount} onChange={(e) => setNewRecAmount(e.target.value)} />
                <Button size="sm" onClick={() => void handleCreateDomainRecord()}>Create V4 Record</Button>
              </div>
              <div className="space-y-2 text-xs">
                {(domainRecords?.items ?? []).length === 0 ? (
                  <p className="text-slate-500">No tenant-scoped rows in {selectedTable} yet.</p>
                ) : (
                  (domainRecords?.items ?? []).map((item) => (
                    <div key={item.id} className="flex items-center justify-between rounded border p-2.5">
                      <div>
                        <span className="font-semibold">{item.recordCode}</span> — {item.name}
                        {item.amountValue && (
                          <span className="ml-2 font-mono text-slate-600">
                            ({item.amountValue} {item.currencyCode ?? 'USD'})
                          </span>
                        )}
                      </div>
                      <Badge variant="emerald">{item.status}</Badge>
                    </div>
                  ))
                )}
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Tab 6: Deterministic V4 Assurance Rules (C02, C05, P02, Q02) */}
      {activeTab === 'rules' && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">
              Deterministic V4 Assurance Rules — C02 Rebates · C05 Tooling · P02 Late Delivery · Q02 Quality/PPAP
            </CardTitle>
            <Button size="sm" onClick={() => void handleRunV4Rules()} disabled={runningRules}>
              <Play className="mr-1.5 h-4 w-4" />
              {runningRules ? 'Evaluating PostgreSQL...' : 'Execute All 4 Rules Now'}
            </Button>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            {!ruleRunResult ? (
              <p className="text-slate-600">
                Click <strong>Execute All 4 Rules Now</strong> to run exact Decimal evaluations across{' '}
                <code>v4_rebate_programs</code>, <code>v4_commercial_schedules</code>,{' '}
                <code>v4_purchase_order_schedules</code>, and <code>v4_quality_certificates</code> and persist findings into{' '}
                <code>v4_evaluation_runs</code>, <code>v4_findings</code>, <code>v4_evidence_assessments</code>, and{' '}
                <code>audit_logs</code>.
              </p>
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-4 rounded bg-slate-50 p-3 font-medium">
                  <span>Run: <code>{ruleRunResult.runCode}</code></span>
                  <span>Findings: <strong>{ruleRunResult.findingsCount}</strong></span>
                  <span>Total Exposure: <strong className="font-mono">${ruleRunResult.totalExposureAmount}</strong></span>
                </div>
                {ruleRunResult.findings.map((f) => (
                  <div key={f.findingId} className="rounded border p-3 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">
                        [{f.scenarioCode}] {f.findingCode} ({f.ruleId})
                      </span>
                      <span className="font-mono font-bold text-red-700">
                        {f.financialExposureAmount} {f.currencyCode}
                      </span>
                    </div>
                    <p className="text-slate-600">{f.explanation}</p>
                    <p className="text-[11px] text-slate-400">
                      Source: {f.sourceTable} ({f.sourceRecordCode}) · Evidence ID: {f.evidenceAssessmentId}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
