import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeft,
  Award,
  ClipboardCheck,
  Database,
  FileWarning,
  FolderOpen,
  LayoutDashboard,
  Mail,
  Plus,
  RotateCcw,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { useToast } from '@/components/shared/ToastProvider'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { INITIAL_SUPPLIERS, MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'
import { qmsSimulatorStore, type QmsNcrRecord } from '@/simulators/qms/qmsStore'
import { formatCurrency, formatDate } from '@/domain/formatters'

type QmsTab = 'overview' | 'lots' | 'ncrs' | 'certificates'

export function QmsSimulatorPage() {
  const navigate = useNavigate()
  const { notify } = useToast()
  const [activeTab, setActiveTab] = React.useState<QmsTab>('overview')
  const [snapshot, setSnapshot] = React.useState(() => qmsSimulatorStore.getSnapshot())
  const [search, setSearch] = React.useState('')
  const [createNcrOpen, setCreateNcrOpen] = React.useState(false)
  const [recordLotOpen, setRecordLotOpen] = React.useState(false)

  // Record Inspection Lot form
  const [inspSupplierId, setInspSupplierId] = React.useState(INITIAL_SUPPLIERS[0].id)
  const [inspPoNumber, setInspPoNumber] = React.useState('PO-2026-45209')
  const [inspGrnNumber, setInspGrnNumber] = React.useState('GRN-SIM-89008')
  const [inspPlant, setInspPlant] = React.useState<string>(MANUFACTURING_PLANTS[1])
  const [inspSku, setInspSku] = React.useState('HM-4420-X')
  const [inspAcceptedQty, setInspAcceptedQty] = React.useState('560')
  const [inspRejectedQty, setInspRejectedQty] = React.useState('40')
  const [inspMeasuredSpec, setInspMeasuredSpec] = React.useState('Surface finish Ra 2.4µm (out of tolerance)')
  const [inspRequiredSpec, setInspRequiredSpec] = React.useState('Ra <= 1.6µm (Schedule B Annex C)')
  const [inspScrapUsd, setInspScrapUsd] = React.useState('16480')
  const [inspCategory, setInspCategory] =
    React.useState<QmsNcrRecord['defectCategory']>('Dimensional Drift')

  // Create NCR form
  const [lotId, setLotId] = React.useState(() => snapshot.inspectionLots[0]?.id ?? '')
  const [rejectedQty, setRejectedQty] = React.useState('45')
  const [estimatedScrapUsd, setEstimatedScrapUsd] = React.useState('32500')
  const [defectCategory, setDefectCategory] =
    React.useState<QmsNcrRecord['defectCategory']>('Dimensional Drift')
  const [severity, setSeverity] = React.useState<QmsNcrRecord['severity']>('High')
  const [defectDetails, setDefectDetails] = React.useState(
    'CMM inspection measured bore concentricity 0.04mm outside drawing tolerance.'
  )

  React.useEffect(() => {
    return qmsSimulatorStore.subscribe(() => setSnapshot(qmsSimulatorStore.getSnapshot()))
  }, [])

  const { inspectionLots, ncrs, certificates } = snapshot
  const openNcrs = ncrs.filter((n) => n.status !== 'Resolved')
  const totalRejectedUnits = inspectionLots.reduce((sum, l) => sum + l.rejectedQty, 0)
  const totalScrapUsd = openNcrs.reduce((sum, n) => sum + n.estimatedScrapUsd, 0)

  const handleRecordInspection = (e: React.FormEvent) => {
    e.preventDefault()
    if (!inspPoNumber.trim() || !inspGrnNumber.trim()) return
    const result = qmsSimulatorStore.recordInspectionLot({
      supplierId: inspSupplierId,
      poNumber: inspPoNumber,
      grnNumber: inspGrnNumber,
      plant: inspPlant,
      materialSku: inspSku,
      materialDescription: inspSku,
      acceptedQty: Math.max(0, Number(inspAcceptedQty) || 0),
      rejectedQty: Math.max(0, Number(inspRejectedQty) || 0),
      measuredSpec: inspMeasuredSpec,
      requiredSpec: inspRequiredSpec,
      inspector: 'Dr. Stefan Weber',
      defectCategory: inspCategory,
      estimatedScrapUsd: Math.max(0, Number(inspScrapUsd) || 0),
    })
    setRecordLotOpen(false)
    notify({
      tone: result.ncr ? 'error' : 'success',
      title: result.ncr
        ? `Logged ${result.lot.lotNumber} & Opened ${result.ncr.ncrNumber} (Browser Simulator)`
        : `Logged ${result.lot.lotNumber} (Browser Simulator)`,
      description: 'Saved in browser ApexQMS localStorage only (not synced to FastAPI PostgreSQL).',
    })
  }

  const handleCreateNcr = (e: React.FormEvent) => {
    e.preventDefault()
    const created = qmsSimulatorStore.createNcr({
      lotId,
      rejectedQty: Math.max(1, Number(rejectedQty) || 1),
      estimatedScrapUsd: Math.max(0, Number(estimatedScrapUsd) || 0),
      defectCategory,
      defectDetails,
      severity,
    })
    if (created) {
      setCreateNcrOpen(false)
      notify({
        tone: 'error',
        title: `Opened ${created.ncrNumber} (Browser Simulator)`,
        description: 'Saved in browser ApexQMS localStorage only (not synced to FastAPI PostgreSQL).',
      })
    }
  }

  const q = search.trim().toLowerCase()

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900 flex flex-col">
      {/* Independent QMS Simulator Header */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-amber-900/30 bg-[#23190B] px-4 lg:px-6 text-white">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-amber-600 text-white">
            <ClipboardCheck className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold tracking-tight truncate">
                ApexQMS — Quality & Inspection Management
              </span>
              <span className="hidden sm:inline rounded bg-amber-500/20 border border-amber-400/30 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-amber-200">
                External QMS Simulator
              </span>
            </div>
            <div className="text-[11px] text-amber-200/70 truncate">
              Independent Quality System • Emits NCR & inspection webhooks via n8n WF-QMS-03
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/erp-simulator')}
            className="hidden lg:inline-flex border-amber-700/60 bg-transparent text-amber-100 hover:bg-amber-900/60 hover:text-white"
          >
            <Database className="h-3.5 w-3.5" /> ERP
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/email-simulator')}
            className="hidden lg:inline-flex border-amber-700/60 bg-transparent text-amber-100 hover:bg-amber-900/60 hover:text-white"
          >
            <Mail className="h-3.5 w-3.5" /> Mail
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/document-simulator')}
            className="hidden lg:inline-flex border-amber-700/60 bg-transparent text-amber-100 hover:bg-amber-900/60 hover:text-white"
          >
            <FolderOpen className="h-3.5 w-3.5" /> DMS
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              qmsSimulatorStore.reset()
              notify({ tone: 'info', title: 'QMS Demo Reset', description: 'Restored initial QMS lots and NCRs.' })
            }}
            className="hidden sm:inline-flex border-amber-700/60 bg-transparent text-amber-100 hover:bg-amber-900/60 hover:text-white"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            onClick={() => navigate('/event-monitoring')}
            className="bg-amber-600 hover:bg-amber-500 text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Return to SCC
          </Button>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* QMS Sidebar */}
        <aside className="hidden md:flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white">
          <div className="px-3 py-3 border-b border-slate-100 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            QMS Modules
          </div>
          <nav className="flex-1 p-2 space-y-0.5">
            {(
              [
                { key: 'overview', label: 'QMS Dashboard', icon: LayoutDashboard },
                { key: 'lots', label: 'Inspection Lots', icon: ClipboardCheck },
                { key: 'ncrs', label: 'Non-Conformance (NCR)', icon: FileWarning },
                { key: 'certificates', label: 'Lab & MTC Certificates', icon: Award },
              ] as const
            ).map((item) => {
              const Icon = item.icon
              const active = activeTab === item.key
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setActiveTab(item.key)}
                  className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium cursor-pointer ${
                    active ? 'bg-amber-600 text-white' : 'text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </button>
              )
            })}
          </nav>
          <div className="border-t border-slate-200 p-3 bg-slate-50 space-y-2">
            <Button
              size="sm"
              className="w-full bg-amber-600 hover:bg-amber-700 text-white"
              onClick={() => setRecordLotOpen(true)}
            >
              <ClipboardCheck className="h-3.5 w-3.5" /> Record Inspection
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="w-full"
              onClick={() => setCreateNcrOpen(true)}
            >
              <Plus className="h-3.5 w-3.5" /> Open New NCR
            </Button>
          </div>
        </aside>

        {/* Main Workspace */}
        <main className="flex-1 overflow-y-auto p-4 lg:p-6 space-y-5 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-lg font-semibold text-slate-900">
                {activeTab === 'overview'
                  ? 'Quality & Inspection Dashboard'
                  : activeTab === 'lots'
                    ? 'Receiving Inspection Lots'
                    : activeTab === 'ncrs'
                      ? 'Non-Conformance Reports (NCRs)'
                      : 'Mill Test & Laboratory Certificates'}
              </h1>
              <p className="text-xs text-slate-500">
                Independent source system — SCC receives quality alerts read-only through simulated n8n workflow <code className="font-mono text-amber-800">WF-QMS-03</code>.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter lot, NCR, GRN, supplier..."
                className="h-8.5 w-56 bg-white text-xs"
              />
              <Button size="sm" className="bg-amber-600 hover:bg-amber-700 text-white" onClick={() => setCreateNcrOpen(true)}>
                <AlertTriangle className="h-3.5 w-3.5" />
                Open NCR & Emit Event
              </Button>
            </div>
          </div>

          {/* KPI Strip */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-medium text-slate-500">Inspected Lots</div>
              <div className="mt-1 text-2xl font-bold text-slate-900 tabular-nums">{inspectionLots.length}</div>
              <div className="text-[11px] text-slate-400">Across 4 manufacturing labs</div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-medium text-slate-500">Open NCRs</div>
              <div className="mt-1 text-2xl font-bold text-red-700 tabular-nums">{openNcrs.length}</div>
              <div className="text-[11px] text-slate-400">Routed to SCC via WF-QMS-03</div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-medium text-slate-500">Quarantined / Rejected Units</div>
              <div className="mt-1 text-2xl font-bold text-amber-700 tabular-nums">{totalRejectedUnits}</div>
              <div className="text-[11px] text-slate-400">Held from production lines</div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-medium text-slate-500">Estimated Scrap & Rework Liability</div>
              <div className="mt-1 text-2xl font-bold text-slate-900 tabular-nums">{formatCurrency(totalScrapUsd)}</div>
              <div className="text-[11px] text-slate-400">Subject to SCC contractual recovery</div>
            </div>
          </div>

          {/* NCR Table (Overview & NCRs) */}
          {(activeTab === 'overview' || activeTab === 'ncrs') && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <h2 className="text-sm font-semibold text-slate-900">Non-Conformance Reports (NCRs)</h2>
                <Button size="sm" variant="outline" onClick={() => navigate('/event-monitoring')}>
                  Inspect in SCC Event Monitoring
                </Button>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                    <tr>
                      <th className="px-4 py-2.5">NCR #</th>
                      <th className="px-4 py-2.5">Supplier & Contract</th>
                      <th className="px-4 py-2.5">GRN / PO</th>
                      <th className="px-4 py-2.5">Defect & Rejected Qty</th>
                      <th className="px-4 py-2.5">Scrap Liability</th>
                      <th className="px-4 py-2.5">Severity</th>
                      <th className="px-4 py-2.5">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {ncrs
                      .filter((n) => !q || `${n.ncrNumber} ${n.supplierName} ${n.grnNumber} ${n.defectCategory}`.toLowerCase().includes(q))
                      .map((ncr) => (
                        <tr key={ncr.id} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-mono font-semibold text-red-700 whitespace-nowrap">
                            {ncr.ncrNumber}
                          </td>
                          <td className="px-4 py-2.5">
                            <div className="font-medium text-slate-900">{ncr.supplierName}</div>
                            <div className="font-mono text-[10px] text-slate-400">{ncr.contractNumber} • {ncr.plant}</div>
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px] whitespace-nowrap">
                            <div>{ncr.grnNumber}</div>
                            <div className="text-slate-400">{ncr.poNumber}</div>
                          </td>
                          <td className="px-4 py-2.5 max-w-sm">
                            <div className="font-medium text-slate-900">
                              {ncr.defectCategory} ({ncr.rejectedQty} units)
                            </div>
                            <div className="text-[11px] text-slate-500">{ncr.defectDetails}</div>
                          </td>
                          <td className="px-4 py-2.5 tabular-nums font-semibold">
                            {formatCurrency(ncr.estimatedScrapUsd)}
                          </td>
                          <td className="px-4 py-2.5"><StatusBadge status={ncr.severity} /></td>
                          <td className="px-4 py-2.5">
                            <Select
                              value={ncr.status}
                              onValueChange={(next) => {
                                qmsSimulatorStore.updateNcrStatus(ncr.id, next as QmsNcrRecord['status'])
                                notify({ tone: 'info', title: `${ncr.ncrNumber} Updated`, description: `Set to ${next} and synced via n8n.` })
                              }}
                            >
                              <SelectTrigger className="h-7 w-36 text-[11px]">
                                <SelectValue />
                              </SelectTrigger>
                              <SelectContent>
                                {(['Open', 'Under Investigation', 'Awaiting Supplier', 'Resolved'] as QmsNcrRecord['status'][]).map((st) => (
                                  <SelectItem key={st} value={st}>{st}</SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Inspection Lots Table */}
          {(activeTab === 'overview' || activeTab === 'lots') && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold text-slate-900">
                Receiving Inspection Lots
              </div>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Lot #</th>
                    <th className="px-4 py-2.5">GRN / PO</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">Measured vs Required Spec</th>
                    <th className="px-4 py-2.5">Accepted / Rejected</th>
                    <th className="px-4 py-2.5">Disposition</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {inspectionLots
                    .filter((l) => !q || `${l.lotNumber} ${l.grnNumber} ${l.supplierName} ${l.materialSku}`.toLowerCase().includes(q))
                    .map((lot) => (
                      <tr key={lot.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 font-mono font-semibold">{lot.lotNumber}</td>
                        <td className="px-4 py-2.5 font-mono text-[11px]">
                          <div>{lot.grnNumber}</div>
                          <div className="text-slate-400">{lot.poNumber}</div>
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="font-medium text-slate-900">{lot.supplierName}</div>
                          <div className="text-[10px] text-slate-500">{lot.materialSku}</div>
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="text-slate-800">{lot.measuredSpec}</div>
                          <div className="text-[10px] text-slate-400">Spec: {lot.requiredSpec}</div>
                        </td>
                        <td className="px-4 py-2.5 tabular-nums">
                          <span className="text-emerald-700 font-medium">{lot.acceptedQty}</span> /{' '}
                          <span className={lot.rejectedQty > 0 ? 'text-red-700 font-bold' : 'text-slate-400'}>
                            {lot.rejectedQty}
                          </span>
                        </td>
                        <td className="px-4 py-2.5"><StatusBadge status={lot.disposition} /></td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Lab Certificates Table */}
          {activeTab === 'certificates' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Certificate #</th>
                    <th className="px-4 py-2.5">Type</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">PO / GRN</th>
                    <th className="px-4 py-2.5">Lab Facility</th>
                    <th className="px-4 py-2.5">Issued</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {certificates.map((c) => (
                    <tr key={c.id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono font-semibold">{c.certificateNumber}</td>
                      <td className="px-4 py-2.5 font-medium">{c.type}</td>
                      <td className="px-4 py-2.5">{c.supplierName}</td>
                      <td className="px-4 py-2.5 font-mono text-[11px]">{c.poNumber} / {c.grnNumber}</td>
                      <td className="px-4 py-2.5 text-slate-600">{c.labFacility}</td>
                      <td className="px-4 py-2.5 tabular-nums">{formatDate(c.issuedDate)}</td>
                      <td className="px-4 py-2.5"><StatusBadge status={c.verifiedStatus} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </main>
      </div>

      {/* Record Inspection Lot Dialog */}
      <Dialog open={recordLotOpen} onOpenChange={setRecordLotOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Record QMS Incoming Inspection Lot</DialogTitle>
            <DialogDescription>
              Logs accepted & rejected quantities in ApexQMS for any PO/GRN (automatically opens an NCR when rejected qty &gt; 0) and emits WF-QMS-03.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRecordInspection} className="space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Supplier</label>
                <Select value={inspSupplierId} onValueChange={setInspSupplierId}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {INITIAL_SUPPLIERS.map((s) => (
                      <SelectItem key={s.id} value={s.id}>{s.legalName}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Plant</label>
                <Select value={inspPlant} onValueChange={setInspPlant}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {MANUFACTURING_PLANTS.map((p) => (
                      <SelectItem key={p} value={p}>{p}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">PO Number</label>
                <Input value={inspPoNumber} onChange={(e) => setInspPoNumber(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">GRN Number</label>
                <Input value={inspGrnNumber} onChange={(e) => setInspGrnNumber(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Material SKU</label>
                <Input value={inspSku} onChange={(e) => setInspSku(e.target.value)} />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Accepted Qty</label>
                <Input type="number" min={0} value={inspAcceptedQty} onChange={(e) => setInspAcceptedQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Rejected Qty</label>
                <Input type="number" min={0} value={inspRejectedQty} onChange={(e) => setInspRejectedQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Est. Scrap (USD)</label>
                <Input type="number" min={0} value={inspScrapUsd} onChange={(e) => setInspScrapUsd(e.target.value)} />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Measured Spec</label>
                <Input value={inspMeasuredSpec} onChange={(e) => setInspMeasuredSpec(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Required Spec</label>
                <Input value={inspRequiredSpec} onChange={(e) => setInspRequiredSpec(e.target.value)} />
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Defect Category (if rejected &gt; 0)</label>
              <Select value={inspCategory} onValueChange={(v) => setInspCategory(v as QmsNcrRecord['defectCategory'])}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="Dimensional Drift">Dimensional Drift</SelectItem>
                  <SelectItem value="Coating Thickness">Coating Thickness</SelectItem>
                  <SelectItem value="Metallurgical Void">Metallurgical Void</SelectItem>
                  <SelectItem value="Missing MTC">Missing MTC</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRecordLotOpen(false)}>Cancel</Button>
              <Button type="submit" className="bg-amber-600 hover:bg-amber-700 text-white">
                Save Inspection & Emit WF-QMS-03
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Create NCR Dialog */}
      <Dialog open={createNcrOpen} onOpenChange={setCreateNcrOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Open Quality Non-Conformance Report (NCR)</DialogTitle>
            <DialogDescription>
              Records a quality rejection inside ApexQMS and emits a webhook event to SCC via simulated n8n workflow WF-QMS-03.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateNcr} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Inspection Lot</label>
              <Select value={lotId} onValueChange={setLotId}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {inspectionLots.map((l) => (
                    <SelectItem key={l.id} value={l.id}>
                      {l.lotNumber} — {l.supplierName} ({l.grnNumber})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Rejected Qty</label>
                <Input type="number" min={1} value={rejectedQty} onChange={(e) => setRejectedQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Est. Liability (USD)</label>
                <Input type="number" min={0} value={estimatedScrapUsd} onChange={(e) => setEstimatedScrapUsd(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Severity</label>
                <Select value={severity} onValueChange={(v) => setSeverity(v as QmsNcrRecord['severity'])}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Critical">Critical</SelectItem>
                    <SelectItem value="High">High</SelectItem>
                    <SelectItem value="Medium">Medium</SelectItem>
                    <SelectItem value="Low">Low</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Defect Category</label>
              <Select value={defectCategory} onValueChange={(v) => setDefectCategory(v as QmsNcrRecord['defectCategory'])}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="Coating Thickness">Coating Thickness</SelectItem>
                  <SelectItem value="Metallurgical Void">Metallurgical Void</SelectItem>
                  <SelectItem value="Dimensional Drift">Dimensional Drift</SelectItem>
                  <SelectItem value="Missing MTC">Missing MTC</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Inspection Findings</label>
              <Input value={defectDetails} onChange={(e) => setDefectDetails(e.target.value)} />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateNcrOpen(false)}>Cancel</Button>
              <Button type="submit" className="bg-amber-600 hover:bg-amber-700 text-white">
                Create NCR & Emit n8n Event
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
