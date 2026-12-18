import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  ArrowLeft,
  Boxes,
  Building2,
  ClipboardCheck,
  CreditCard,
  Database,
  FileSpreadsheet,
  FolderOpen,
  History,
  LayoutDashboard,
  Mail,
  PackageCheck,
  Plus,
  Receipt,
  RotateCcw,
  ShieldAlert,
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
import { INITIAL_CONTRACTS, INITIAL_SUPPLIERS, MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'
import { ERP_MATERIAL_MASTER, erpSimulatorStore } from '@/simulators/erp/erpStore'
import { formatCurrency, formatDate } from '@/domain/formatters'
import type { ErpInvoice, ErpPoStatus, ErpPurchaseOrder } from '@/types/platformWorkspaces'

type ErpModuleKey =
  | 'dashboard'
  | 'suppliers'
  | 'purchase-orders'
  | 'grns'
  | 'invoices'
  | 'payments'
  | 'quality'
  | 'materials'
  | 'transactions'
  | 'history'

const ERP_NAV: Array<{ key: ErpModuleKey; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { key: 'dashboard', label: 'ERP Dashboard', icon: LayoutDashboard },
  { key: 'suppliers', label: 'Supplier Master', icon: Building2 },
  { key: 'purchase-orders', label: 'Purchase Orders', icon: FileSpreadsheet },
  { key: 'grns', label: 'Goods Receipt Notes', icon: PackageCheck },
  { key: 'invoices', label: 'Invoices (AP)', icon: Receipt },
  { key: 'payments', label: 'Payments', icon: CreditCard },
  { key: 'quality', label: 'Quality Inspections', icon: ClipboardCheck },
  { key: 'materials', label: 'Material Master', icon: Boxes },
  { key: 'transactions', label: 'Procurement Ledger', icon: Activity },
  { key: 'history', label: 'Event History', icon: History },
]

export function ErpSimulatorPage() {
  const navigate = useNavigate()
  const { notify } = useToast()
  const [activeModule, setActiveModule] = React.useState<ErpModuleKey>('dashboard')
  const [snapshot, setSnapshot] = React.useState(() => erpSimulatorStore.getSnapshot())
  const [search, setSearch] = React.useState('')

  // Modals
  const [selectedPo, setSelectedPo] = React.useState<ErpPurchaseOrder | null>(null)
  const [createPoOpen, setCreatePoOpen] = React.useState(false)
  const [recordGrnOpen, setRecordGrnOpen] = React.useState(false)
  const [recordQmsOpen, setRecordQmsOpen] = React.useState(false)
  const [createInvOpen, setCreateInvOpen] = React.useState(false)

  // Form states
  const [poSupplierId, setPoSupplierId] = React.useState(INITIAL_SUPPLIERS[0].id)
  const [poPlant, setPoPlant] = React.useState<string>(MANUFACTURING_PLANTS[0])
  const [poSku, setPoSku] = React.useState(ERP_MATERIAL_MASTER[0].skuCode)
  const [poQty, setPoQty] = React.useState('1000')
  const [poUnitPrice, setPoUnitPrice] = React.useState(String(ERP_MATERIAL_MASTER[0].standardCostUsd))
  const [poDeliveryDate, setPoDeliveryDate] = React.useState('2026-12-28')

  const [grnPoNumber, setGrnPoNumber] = React.useState(() => snapshot.erpPurchaseOrders[0]?.poNumber ?? '')
  const [grnRecQty, setGrnRecQty] = React.useState('1000')
  const [grnAccQty, setGrnAccQty] = React.useState('980')
  const [grnRejQty, setGrnRejQty] = React.useState('20')
  const [grnDock, setGrnDock] = React.useState('Dock A-12 (Receiving)')

  const [qmsGrnNumber, setQmsGrnNumber] = React.useState(() => snapshot.erpGoodsReceipts[0]?.grnNumber ?? '')
  const [qmsAccQty, setQmsAccQty] = React.useState('950')
  const [qmsRejQty, setQmsRejQty] = React.useState('50')
  const [qmsInspector, setQmsInspector] = React.useState('Dr. Stefan Weber')
  const [qmsNotes, setQmsNotes] = React.useState('Ultrasonic inspection detected surface micro-porosity above tolerance')

  const [invPoNumber, setInvPoNumber] = React.useState(() => snapshot.erpPurchaseOrders[0]?.poNumber ?? '')
  const [invBilledQty, setInvBilledQty] = React.useState('')
  const [invUnitPrice, setInvUnitPrice] = React.useState('')
  const [invAmount, setInvAmount] = React.useState('648000')

  React.useEffect(() => {
    return erpSimulatorStore.subscribe(() => {
      setSnapshot(erpSimulatorStore.getSnapshot())
    })
  }, [])

  const {
    erpPurchaseOrders,
    erpGoodsReceipts,
    erpQualityRecords,
    erpInvoices,
    erpPayments,
    erpTransactions,
  } = snapshot

  const pendingInvoicesCount = erpInvoices.filter((i) => i.paymentStatus !== 'Paid').length
  const paidPaymentsCount = erpPayments.filter((p) => p.status === 'Paid').length
  const failedQmsCount = erpQualityRecords.filter((q) => q.result === 'Inspection Failed').length

  const handleCreatePo = (e: React.FormEvent) => {
    e.preventDefault()
    const mat = ERP_MATERIAL_MASTER.find((m) => m.skuCode === poSku) ?? ERP_MATERIAL_MASTER[0]
    const ctr = INITIAL_CONTRACTS.find((c) => c.supplierId === poSupplierId) ?? INITIAL_CONTRACTS[0]
    const created = erpSimulatorStore.createPurchaseOrder({
      supplierId: poSupplierId,
      plant: poPlant,
      contractId: ctr.id,
      contractNumber: ctr.contractNumber,
      materialSku: mat.skuCode,
      materialDescription: mat.description,
      orderedQty: Math.max(1, Number(poQty) || 100),
      unitPriceUsd: Math.max(1, Number(poUnitPrice) || mat.standardCostUsd),
      expectedDeliveryDate: poDeliveryDate,
    })
    setGrnPoNumber(created.poNumber)
    setInvPoNumber(created.poNumber)
    setCreatePoOpen(false)
    notify({
      tone: 'success',
      title: `Created ${created.poNumber} (Browser Simulator)`,
      description: 'Saved in local browser ApexERP store (sim_erp_state_v1). Not transmitted to FastAPI PostgreSQL.',
    })
  }

  const handleRecordGrn = (e: React.FormEvent) => {
    e.preventDefault()
    const created = erpSimulatorStore.recordGoodsReceipt({
      poNumber: grnPoNumber,
      receivedQty: Math.max(1, Number(grnRecQty) || 0),
      acceptedQty: Math.max(0, Number(grnAccQty) || 0),
      rejectedQty: Math.max(0, Number(grnRejQty) || 0),
      warehouseDock: grnDock,
    })
    if (created) {
      setQmsGrnNumber(created.grnNumber)
      setRecordGrnOpen(false)
      notify({
        tone: 'success',
        title: `Recorded ${created.grnNumber} (Browser Simulator)`,
        description: `Goods receipt linked to ${created.poNumber} in browser localStorage (not pushed to FastAPI PostgreSQL).`,
      })
    }
  }

  const handleRecordQms = (e: React.FormEvent) => {
    e.preventDefault()
    const created = erpSimulatorStore.recordQualityInspection({
      grnNumber: qmsGrnNumber,
      acceptedQty: Math.max(0, Number(qmsAccQty) || 0),
      rejectedQty: Math.max(0, Number(qmsRejQty) || 0),
      defectSummary: qmsNotes,
      inspector: qmsInspector,
    })
    if (created) {
      setRecordQmsOpen(false)
      notify({
        tone: created.rejectedQty > 0 ? 'error' : 'success',
        title: `Logged ${created.inspectionNumber} (Browser Simulator)`,
        description: `Quality inspection (${created.result}) saved in browser localStorage only.`,
      })
    }
  }

  const handleCreateInvoice = (e: React.FormEvent) => {
    e.preventDefault()
    const parsedQty = Number(invBilledQty)
    const parsedRate = Number(invUnitPrice)
    const created = erpSimulatorStore.createInvoice({
      poNumber: invPoNumber,
      invoiceAmountUsd: Math.max(1, Number(invAmount) || 0),
      invoicedQty: parsedQty > 0 ? parsedQty : undefined,
      invoicedUnitPriceUsd: parsedRate > 0 ? parsedRate : undefined,
    })
    if (created) {
      setCreateInvOpen(false)
      notify({
        tone: created.varianceUsd > 0 ? 'error' : 'success',
        title: `Posted ${created.invoiceNumber} (Browser Simulator)`,
        description:
          created.varianceUsd > 0
            ? `Detected +${formatCurrency(created.varianceUsd)} variance in browser ApexERP localStorage (not pushed to FastAPI).`
            : 'Invoice saved in local browser ApexERP store.',
      })
    }
  }

  const needle = search.trim().toLowerCase()

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900 flex flex-col">
      {/* Standalone ERP Application Top Bar (Visually Distinct from SCC) */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-emerald-900/30 bg-[#0B2320] px-4 lg:px-6 text-white">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-emerald-600 text-white">
            <Database className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold tracking-tight truncate">
                ApexERP Manufacturing Suite
              </span>
              <span className="hidden sm:inline rounded bg-emerald-500/20 border border-emerald-400/30 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-200">
                External ERP Simulator
              </span>
            </div>
            <div className="text-[11px] text-emerald-200/70 truncate">
              Simulated Manufacturing Enterprise ERP • Emits live mock events to SCC
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              erpSimulatorStore.reset()
              notify({ tone: 'info', title: 'ERP Demo Reset', description: 'Restored initial synthetic ERP records.' })
            }}
            className="hidden md:inline-flex border-emerald-700/60 bg-transparent text-emerald-100 hover:bg-emerald-900/60 hover:text-white"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Demo
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/email-simulator')}
            className="hidden sm:inline-flex border-emerald-700/60 bg-transparent text-emerald-100 hover:bg-emerald-900/60 hover:text-white"
          >
            <Mail className="h-3.5 w-3.5" />
            Mail
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/qms-simulator')}
            className="hidden lg:inline-flex border-emerald-700/60 bg-transparent text-emerald-100 hover:bg-emerald-900/60 hover:text-white"
          >
            <ClipboardCheck className="h-3.5 w-3.5" />
            QMS
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/document-simulator')}
            className="hidden lg:inline-flex border-emerald-700/60 bg-transparent text-emerald-100 hover:bg-emerald-900/60 hover:text-white"
          >
            <FolderOpen className="h-3.5 w-3.5" />
            DMS
          </Button>
          <Button
            size="sm"
            onClick={() => navigate('/event-monitoring')}
            className="bg-emerald-600 hover:bg-emerald-500 text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Return to SCC
          </Button>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* ERP Module Sidebar */}
        <aside className="hidden md:flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white">
          <div className="px-3 py-3 border-b border-slate-100 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            ERP Core Modules (10)
          </div>
          <nav className="flex-1 overflow-y-auto p-2 space-y-0.5">
            {ERP_NAV.map((item) => {
              const Icon = item.icon
              const active = activeModule === item.key
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setActiveModule(item.key)}
                  className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium transition-colors cursor-pointer ${
                    active
                      ? 'bg-emerald-700 text-white'
                      : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </button>
              )
            })}
          </nav>
          <div className="border-t border-slate-200 p-3 space-y-2 bg-slate-50">
            <div className="text-[11px] font-semibold text-slate-700">Quick ERP Actions</div>
            <div className="grid gap-1.5">
              <Button size="sm" variant="outline" className="justify-start text-xs h-8" onClick={() => setCreatePoOpen(true)}>
                <Plus className="h-3.5 w-3.5" /> Create Purchase Order
              </Button>
              <Button size="sm" variant="outline" className="justify-start text-xs h-8" onClick={() => setRecordGrnOpen(true)}>
                <PackageCheck className="h-3.5 w-3.5" /> Record Goods Receipt
              </Button>
              <Button size="sm" variant="outline" className="justify-start text-xs h-8" onClick={() => setCreateInvOpen(true)}>
                <Receipt className="h-3.5 w-3.5" /> Submit Supplier Invoice
              </Button>
            </div>
          </div>
        </aside>

        {/* ERP Main Workspace */}
        <main className="flex-1 overflow-y-auto p-4 lg:p-6 space-y-5 min-w-0">
          {/* Mobile Module Selector */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="md:hidden w-52">
                <Select value={activeModule} onValueChange={(v) => setActiveModule(v as ErpModuleKey)}>
                  <SelectTrigger className="h-9 bg-white text-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {ERP_NAV.map((item) => (
                      <SelectItem key={item.key} value={item.key}>
                        {item.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <h1 className="text-lg font-semibold text-slate-900">
                {ERP_NAV.find((n) => n.key === activeModule)?.label}
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter PO, GRN, invoice, supplier..."
                className="h-8.5 w-56 bg-white text-xs"
              />
              <Button size="sm" onClick={() => setCreatePoOpen(true)}>
                <Plus className="h-3.5 w-3.5" /> New PO
              </Button>
              <Button size="sm" variant="outline" onClick={() => setRecordGrnOpen(true)}>
                Record GRN
              </Button>
              <Button size="sm" variant="outline" onClick={() => setRecordQmsOpen(true)}>
                Log QMS Inspection
              </Button>
              <Button size="sm" variant="outline" onClick={() => setCreateInvOpen(true)}>
                Create Invoice
              </Button>
            </div>
          </div>

          {/* 1. ERP DASHBOARD */}
          {activeModule === 'dashboard' && (
            <div className="space-y-5">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
                {[
                  { label: 'Total Suppliers', value: String(INITIAL_SUPPLIERS.length), sub: 'Active master records' },
                  { label: 'Active Purchase Orders', value: String(erpPurchaseOrders.length), sub: 'Across 4 plants' },
                  { label: 'Goods Receipts (GRNs)', value: String(erpGoodsReceipts.length), sub: 'WMS dock verified' },
                  { label: 'Pending Invoices', value: String(pendingInvoicesCount), sub: 'Open or AP held' },
                  { label: 'Payments Processed', value: String(paidPaymentsCount), sub: 'Treasury settled' },
                  { label: 'Quality Exceptions', value: String(failedQmsCount), sub: 'NCR rejections', danger: failedQmsCount > 0 },
                ].map((stat) => (
                  <div
                    key={stat.label}
                    className="rounded-lg border border-slate-200 bg-white p-3.5"
                  >
                    <div className="text-[11px] font-medium text-slate-500">{stat.label}</div>
                    <div
                      className={`mt-1 text-2xl font-bold tabular-nums ${
                        stat.danger ? 'text-red-700' : 'text-slate-900'
                      }`}
                    >
                      {stat.value}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-400">{stat.sub}</div>
                  </div>
                ))}
              </div>

              <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
                <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">Recent ERP Transactions</h2>
                    <p className="text-xs text-slate-500">
                      Every ERP action recorded here emits a live mock event into SCC Event Monitoring.
                    </p>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => navigate('/event-monitoring')}>
                    View in SCC Event Monitoring
                  </Button>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                      <tr>
                        <th className="px-4 py-2.5">Txn Code</th>
                        <th className="px-4 py-2.5">Module</th>
                        <th className="px-4 py-2.5">Reference</th>
                        <th className="px-4 py-2.5">Supplier</th>
                        <th className="px-4 py-2.5">Summary</th>
                        <th className="px-4 py-2.5">Amount</th>
                        <th className="px-4 py-2.5">SCC Sync</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {erpTransactions.slice(0, 10).map((t) => (
                        <tr key={t.id} className="hover:bg-slate-50">
                          <td className="px-4 py-2.5 font-mono text-[11px] font-medium">{t.txnCode}</td>
                          <td className="px-4 py-2.5"><StatusBadge status={t.module} showDot={false} /></td>
                          <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">{t.reference}</td>
                          <td className="px-4 py-2.5 text-slate-700">{t.supplierName}</td>
                          <td className="px-4 py-2.5 text-slate-600 max-w-md">{t.summary}</td>
                          <td className="px-4 py-2.5 tabular-nums font-medium">
                            {t.amountUsd !== undefined ? formatCurrency(t.amountUsd) : '—'}
                          </td>
                          <td className="px-4 py-2.5"><StatusBadge status="Processed" /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* 2. SUPPLIER MASTER */}
          {activeModule === 'suppliers' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Vendor Code</th>
                    <th className="px-4 py-2.5">Legal Name</th>
                    <th className="px-4 py-2.5">Category</th>
                    <th className="px-4 py-2.5">Country</th>
                    <th className="px-4 py-2.5">Annual Spend</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {INITIAL_SUPPLIERS.filter((s) =>
                    !needle || `${s.code} ${s.legalName} ${s.category}`.toLowerCase().includes(needle)
                  ).map((s) => (
                    <tr key={s.id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono font-semibold">{s.code}</td>
                      <td className="px-4 py-2.5 font-medium text-slate-900">{s.legalName}</td>
                      <td className="px-4 py-2.5 text-slate-600">{s.category}</td>
                      <td className="px-4 py-2.5 text-slate-600">{s.country}</td>
                      <td className="px-4 py-2.5 tabular-nums font-medium">{formatCurrency(s.annualContractedSpendUsd)}</td>
                      <td className="px-4 py-2.5"><StatusBadge status={s.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 3. PURCHASE ORDERS */}
          {activeModule === 'purchase-orders' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-3 py-2.5">PO & Contract</th>
                    <th className="px-3 py-2.5">Supplier & Plant</th>
                    <th className="px-3 py-2.5">Material</th>
                    <th className="px-3 py-2.5">Qty</th>
                    <th className="px-3 py-2.5">Unit Price</th>
                    <th className="px-3 py-2.5">ETA</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Update</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {erpPurchaseOrders
                    .filter((po) =>
                      !needle || `${po.poNumber} ${po.supplierName} ${po.materialSku} ${po.contractNumber}`.toLowerCase().includes(needle)
                    )
                    .map((po) => (
                      <tr key={po.id} className="hover:bg-slate-50">
                        <td className="px-3 py-2 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => setSelectedPo(po)}
                            className="font-mono font-semibold text-emerald-700 hover:underline cursor-pointer block"
                          >
                            {po.poNumber}
                          </button>
                          <span className="font-mono text-[10px] text-slate-400">{po.contractNumber}</span>
                        </td>
                        <td className="px-3 py-2">
                          <div className="font-medium text-slate-900 truncate max-w-[180px]">{po.supplierName}</div>
                          <div className="text-[10px] text-slate-500 truncate max-w-[180px]">{po.plant}</div>
                        </td>
                        <td className="px-3 py-2">
                          <div className="font-mono text-[11px] font-medium">{po.materialSku}</div>
                          <div className="text-[10px] text-slate-500 truncate max-w-[150px]">{po.materialDescription}</div>
                        </td>
                        <td className="px-3 py-2 tabular-nums whitespace-nowrap">{po.orderedQty.toLocaleString()}</td>
                        <td className="px-3 py-2 tabular-nums font-medium whitespace-nowrap">{formatCurrency(po.unitPriceUsd)}</td>
                        <td className="px-3 py-2 tabular-nums whitespace-nowrap">{formatDate(po.expectedDeliveryDate)}</td>
                        <td className="px-3 py-2 whitespace-nowrap"><StatusBadge status={po.status} /></td>
                        <td className="px-3 py-2 whitespace-nowrap">
                          <Select
                            value={po.status}
                            onValueChange={(next) => {
                              erpSimulatorStore.updatePoStatus(po.id, next as ErpPoStatus)
                              notify({ tone: 'info', title: `${po.poNumber} Updated`, description: `Status changed to ${next}.` })
                            }}
                          >
                            <SelectTrigger className="h-7 w-32 text-[11px]">
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              {(['Open', 'Partially Delivered', 'Delivered', 'Delayed', 'Closed'] as ErpPoStatus[]).map((st) => (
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
          )}

          {/* 4. GOODS RECEIPT NOTES */}
          {activeModule === 'grns' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">GRN Number</th>
                    <th className="px-4 py-2.5">PO Ref</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">Received</th>
                    <th className="px-4 py-2.5">Accepted</th>
                    <th className="px-4 py-2.5">Rejected</th>
                    <th className="px-4 py-2.5">Receipt Date</th>
                    <th className="px-4 py-2.5">Inspection Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {erpGoodsReceipts
                    .filter((g) => !needle || `${g.grnNumber} ${g.poNumber} ${g.supplierName}`.toLowerCase().includes(needle))
                    .map((g) => (
                      <tr key={g.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">{g.grnNumber}</td>
                        <td className="px-4 py-2.5 font-mono text-emerald-700">{g.poNumber}</td>
                        <td className="px-4 py-2.5">{g.supplierName}</td>
                        <td className="px-4 py-2.5 tabular-nums">{g.receivedQty.toLocaleString()}</td>
                        <td className="px-4 py-2.5 tabular-nums text-emerald-700 font-medium">{g.acceptedQty.toLocaleString()}</td>
                        <td className={`px-4 py-2.5 tabular-nums font-semibold ${g.rejectedQty > 0 ? 'text-red-700' : 'text-slate-400'}`}>
                          {g.rejectedQty.toLocaleString()}
                        </td>
                        <td className="px-4 py-2.5 tabular-nums">{formatDate(g.receiptDate)}</td>
                        <td className="px-4 py-2.5"><StatusBadge status={g.inspectionStatus} /></td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 5. INVOICES */}
          {activeModule === 'invoices' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Invoice #</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">PO Ref</th>
                    <th className="px-4 py-2.5">Contracted</th>
                    <th className="px-4 py-2.5">Invoiced</th>
                    <th className="px-4 py-2.5">Tax (8%)</th>
                    <th className="px-4 py-2.5">Variance</th>
                    <th className="px-4 py-2.5">Invoice Status</th>
                    <th className="px-4 py-2.5">Payment Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {erpInvoices
                    .filter((inv) => !needle || `${inv.invoiceNumber} ${inv.poNumber} ${inv.supplierName}`.toLowerCase().includes(needle))
                    .map((inv) => (
                      <tr key={inv.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">{inv.invoiceNumber}</td>
                        <td className="px-4 py-2.5">{inv.supplierName}</td>
                        <td className="px-4 py-2.5 font-mono text-emerald-700">{inv.poNumber}</td>
                        <td className="px-4 py-2.5 tabular-nums">{formatCurrency(inv.contractedAmountUsd)}</td>
                        <td className="px-4 py-2.5 tabular-nums font-semibold">{formatCurrency(inv.invoiceAmountUsd)}</td>
                        <td className="px-4 py-2.5 tabular-nums text-slate-500">{formatCurrency(inv.taxUsd)}</td>
                        <td className={`px-4 py-2.5 tabular-nums font-bold ${inv.varianceUsd > 0 ? 'text-red-700' : 'text-emerald-700'}`}>
                          {inv.varianceUsd > 0 ? `+${formatCurrency(inv.varianceUsd)}` : '$0'}
                        </td>
                        <td className="px-4 py-2.5"><StatusBadge status={inv.invoiceStatus} /></td>
                        <td className="px-4 py-2.5">
                          <Select
                            value={inv.paymentStatus}
                            onValueChange={(next) => {
                              erpSimulatorStore.updatePaymentStatus(inv.id, next as ErpInvoice['paymentStatus'])
                              notify({ tone: 'info', title: `${inv.invoiceNumber} Payment Updated`, description: `Set to ${next}.` })
                            }}
                          >
                            <SelectTrigger className="h-7 w-36 text-[11px]">
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              {(['Paid', 'Pending Payment', 'Payment Scheduled', 'Payment Held', 'Overdue'] as ErpInvoice['paymentStatus'][]).map((ps) => (
                                <SelectItem key={ps} value={ps}>{ps}</SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 6. PAYMENTS */}
          {activeModule === 'payments' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Payment Ref</th>
                    <th className="px-4 py-2.5">Invoice #</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">Amount</th>
                    <th className="px-4 py-2.5">Method</th>
                    <th className="px-4 py-2.5">Date</th>
                    <th className="px-4 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {erpPayments.map((p) => (
                    <tr key={p.id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono font-semibold">{p.paymentRef}</td>
                      <td className="px-4 py-2.5 font-mono">{p.invoiceNumber}</td>
                      <td className="px-4 py-2.5">{p.supplierName}</td>
                      <td className="px-4 py-2.5 tabular-nums font-semibold">{formatCurrency(p.amountUsd)}</td>
                      <td className="px-4 py-2.5 text-slate-600">{p.method}</td>
                      <td className="px-4 py-2.5 tabular-nums">{formatDate(p.paymentDate)}</td>
                      <td className="px-4 py-2.5"><StatusBadge status={p.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 7. QUALITY INSPECTIONS */}
          {activeModule === 'quality' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Inspection / NCR #</th>
                    <th className="px-4 py-2.5">GRN / PO</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">Accepted / Rejected</th>
                    <th className="px-4 py-2.5">Findings</th>
                    <th className="px-4 py-2.5">Inspector</th>
                    <th className="px-4 py-2.5">Result</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {erpQualityRecords.map((q) => (
                    <tr key={q.id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono font-semibold">{q.inspectionNumber}</td>
                      <td className="px-4 py-2.5 font-mono text-[11px]">
                        <div>{q.grnNumber}</div>
                        <div className="text-slate-400">{q.poNumber}</div>
                      </td>
                      <td className="px-4 py-2.5">{q.supplierName}</td>
                      <td className="px-4 py-2.5 tabular-nums">
                        <span className="text-emerald-700 font-medium">{q.acceptedQty}</span> /{' '}
                        <span className={q.rejectedQty > 0 ? 'text-red-700 font-bold' : 'text-slate-400'}>
                          {q.rejectedQty}
                        </span>
                      </td>
                      <td className="px-4 py-2.5 text-slate-600 max-w-md">{q.defectSummary}</td>
                      <td className="px-4 py-2.5 text-slate-700">{q.inspector}</td>
                      <td className="px-4 py-2.5"><StatusBadge status={q.result} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 8. MATERIAL MASTER */}
          {activeModule === 'materials' && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Material SKU</th>
                    <th className="px-4 py-2.5">Description</th>
                    <th className="px-4 py-2.5">Category</th>
                    <th className="px-4 py-2.5">UoM</th>
                    <th className="px-4 py-2.5">Standard Cost</th>
                    <th className="px-4 py-2.5">Preferred Supplier</th>
                    <th className="px-4 py-2.5">QMS Required</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ERP_MATERIAL_MASTER.map((m) => (
                    <tr key={m.skuCode} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">{m.skuCode}</td>
                      <td className="px-4 py-2.5 font-medium">{m.description}</td>
                      <td className="px-4 py-2.5 text-slate-600">{m.category}</td>
                      <td className="px-4 py-2.5 font-mono">{m.uom}</td>
                      <td className="px-4 py-2.5 tabular-nums font-medium">{formatCurrency(m.standardCostUsd)}</td>
                      <td className="px-4 py-2.5 text-slate-700">{m.preferredSupplier}</td>
                      <td className="px-4 py-2.5">
                        <StatusBadge status={m.inspectionRequired ? 'Active' : 'Open'} showDot={false} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* 9 & 10. PROCUREMENT LEDGER / EVENT HISTORY */}
          {(activeModule === 'transactions' || activeModule === 'history') && (
            <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
                <div className="text-xs text-slate-600">
                  Showing <strong>{erpTransactions.length}</strong> persisted ERP simulator transactions emitted to SCC.
                </div>
                <Button size="sm" variant="outline" onClick={() => navigate('/event-monitoring')}>
                  Open SCC Event Monitoring
                </Button>
              </div>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-4 py-2.5">Timestamp</th>
                    <th className="px-4 py-2.5">Txn Code</th>
                    <th className="px-4 py-2.5">Module</th>
                    <th className="px-4 py-2.5">Reference</th>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5">Plant</th>
                    <th className="px-4 py-2.5">Summary</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {erpTransactions.map((t) => (
                    <tr key={t.id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                        {t.timestamp.replace('T', ' ').slice(0, 16)}
                      </td>
                      <td className="px-4 py-2.5 font-mono font-medium">{t.txnCode}</td>
                      <td className="px-4 py-2.5"><StatusBadge status={t.module} showDot={false} /></td>
                      <td className="px-4 py-2.5 font-mono font-semibold">{t.reference}</td>
                      <td className="px-4 py-2.5">{t.supplierName}</td>
                      <td className="px-4 py-2.5 text-slate-600">{t.plant}</td>
                      <td className="px-4 py-2.5 text-slate-700">{t.summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </main>
      </div>

      {/* PO Line Items Inspector Dialog */}
      <Dialog open={!!selectedPo} onOpenChange={(o) => !o && setSelectedPo(null)}>
        <DialogContent className="max-w-2xl">
          {selectedPo && (
            <>
              <DialogHeader>
                <DialogTitle className="font-mono">{selectedPo.poNumber} — Line Items</DialogTitle>
                <DialogDescription>
                  {selectedPo.supplierName} • Contract {selectedPo.contractNumber} • {selectedPo.plant}
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-3 text-xs">
                <div className="flex flex-wrap items-center gap-3">
                  <StatusBadge status={selectedPo.status} />
                  <span>Order Date: <strong>{formatDate(selectedPo.orderDate)}</strong></span>
                  <span>Expected Delivery: <strong>{formatDate(selectedPo.expectedDeliveryDate)}</strong></span>
                  <span>Total: <strong>{formatCurrency(selectedPo.totalAmountUsd)}</strong></span>
                </div>
                <div className="rounded-md border border-slate-200 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 border-b border-slate-200">
                      <tr>
                        <th className="px-3 py-2">Line</th>
                        <th className="px-3 py-2">SKU</th>
                        <th className="px-3 py-2">Description</th>
                        <th className="px-3 py-2">Ordered</th>
                        <th className="px-3 py-2">Received</th>
                        <th className="px-3 py-2">Unit Price</th>
                        <th className="px-3 py-2">Line Total</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedPo.lineItems.map((li) => (
                        <tr key={li.lineNumber}>
                          <td className="px-3 py-2 font-mono">{li.lineNumber}</td>
                          <td className="px-3 py-2 font-mono font-semibold">{li.skuCode}</td>
                          <td className="px-3 py-2">{li.materialDescription}</td>
                          <td className="px-3 py-2 tabular-nums">{li.orderedQty} {li.uom}</td>
                          <td className="px-3 py-2 tabular-nums">{li.receivedQty} {li.uom}</td>
                          <td className="px-3 py-2 tabular-nums">{formatCurrency(li.unitPriceUsd)}</td>
                          <td className="px-3 py-2 tabular-nums font-semibold">{formatCurrency(li.lineTotalUsd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <DialogFooter>
                <Button variant="outline" onClick={() => setSelectedPo(null)}>Close</Button>
                <Button onClick={() => navigate(`/contracts/${selectedPo.contractId}`)}>
                  Inspect Contract in SCC
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Create Purchase Order Dialog */}
      <Dialog open={createPoOpen} onOpenChange={setCreatePoOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create ERP Purchase Order</DialogTitle>
            <DialogDescription>
              Creates a simulated manufacturing PO and emits a live event to SCC Event Monitoring.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreatePo} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Supplier</label>
              <Select value={poSupplierId} onValueChange={setPoSupplierId}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {INITIAL_SUPPLIERS.map((s) => (
                    <SelectItem key={s.id} value={s.id}>{s.legalName} ({s.code})</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Plant</label>
                <Select value={poPlant} onValueChange={setPoPlant}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {MANUFACTURING_PLANTS.map((p) => (
                      <SelectItem key={p} value={p}>{p}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Material SKU</label>
                <Select
                  value={poSku}
                  onValueChange={(sku) => {
                    setPoSku(sku)
                    const m = ERP_MATERIAL_MASTER.find((item) => item.skuCode === sku)
                    if (m) setPoUnitPrice(String(m.standardCostUsd))
                  }}
                >
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {ERP_MATERIAL_MASTER.map((m) => (
                      <SelectItem key={m.skuCode} value={m.skuCode}>{m.skuCode} — {m.description}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Ordered Qty</label>
                <Input type="number" min={1} value={poQty} onChange={(e) => setPoQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Unit Price (USD)</label>
                <Input type="number" step="0.01" min={0.01} value={poUnitPrice} onChange={(e) => setPoUnitPrice(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Expected Delivery</label>
                <Input type="date" value={poDeliveryDate} onChange={(e) => setPoDeliveryDate(e.target.value)} />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreatePoOpen(false)}>Cancel</Button>
              <Button type="submit">Create PO & Emit Event</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Record GRN Dialog */}
      <Dialog open={recordGrnOpen} onOpenChange={setRecordGrnOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Record Goods Receipt Note (GRN)</DialogTitle>
            <DialogDescription>Log receiving dock quantities against an ERP Purchase Order.</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRecordGrn} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Purchase Order</label>
              <Select value={grnPoNumber} onValueChange={setGrnPoNumber}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {erpPurchaseOrders.map((po) => (
                    <SelectItem key={po.id} value={po.poNumber}>
                      {po.poNumber} — {po.supplierName} ({po.orderedQty} {po.materialSku})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Received Qty</label>
                <Input type="number" min={1} value={grnRecQty} onChange={(e) => setGrnRecQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Accepted Qty</label>
                <Input type="number" min={0} value={grnAccQty} onChange={(e) => setGrnAccQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Rejected Qty</label>
                <Input type="number" min={0} value={grnRejQty} onChange={(e) => setGrnRejQty(e.target.value)} />
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Warehouse Receiving Dock</label>
              <Input value={grnDock} onChange={(e) => setGrnDock(e.target.value)} />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRecordGrnOpen(false)}>Cancel</Button>
              <Button type="submit">Post GRN</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Record Quality Inspection Dialog */}
      <Dialog open={recordQmsOpen} onOpenChange={setRecordQmsOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Record Quality Inspection / NCR</DialogTitle>
            <DialogDescription>Submit QMS acceptance or rejection counts for a received GRN.</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRecordQms} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Goods Receipt Note</label>
              <Select value={qmsGrnNumber} onValueChange={setQmsGrnNumber}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {erpGoodsReceipts.map((g) => (
                    <SelectItem key={g.id} value={g.grnNumber}>
                      {g.grnNumber} — {g.supplierName} ({g.poNumber})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Accepted Qty</label>
                <Input type="number" min={0} value={qmsAccQty} onChange={(e) => setQmsAccQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Rejected Qty</label>
                <Input type="number" min={0} value={qmsRejQty} onChange={(e) => setQmsRejQty(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Inspector</label>
                <Input value={qmsInspector} onChange={(e) => setQmsInspector(e.target.value)} />
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Inspection Findings / NCR Note</label>
              <Input value={qmsNotes} onChange={(e) => setQmsNotes(e.target.value)} />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRecordQmsOpen(false)}>Cancel</Button>
              <Button type="submit">Save Inspection Record</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Create Supplier Invoice Dialog */}
      <Dialog open={createInvOpen} onOpenChange={setCreateInvOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Submit Supplier AP Invoice</DialogTitle>
            <DialogDescription>
              Submit an invoice above contracted PO value to simulate an automatic SCC price variance hold.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateInvoice} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Linked Purchase Order</label>
              <Select value={invPoNumber} onValueChange={setInvPoNumber}>
                <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {erpPurchaseOrders.map((po) => (
                    <SelectItem key={po.id} value={po.poNumber}>
                      {po.poNumber} — {po.supplierName} (Contracted {formatCurrency(po.totalAmountUsd)})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Billed Qty (Optional)</label>
                <Input
                  type="number"
                  min={1}
                  placeholder="e.g. 560 or 1000"
                  value={invBilledQty}
                  onChange={(e) => {
                    const nextQty = e.target.value
                    setInvBilledQty(nextQty)
                    const qNum = Number(nextQty)
                    const rNum = Number(invUnitPrice)
                    if (qNum > 0 && rNum > 0) {
                      setInvAmount(String(Math.round(qNum * rNum)))
                    }
                  }}
                />
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Billed Unit Price USD (Optional)</label>
                <Input
                  type="number"
                  step="0.01"
                  min={0.01}
                  placeholder="e.g. 450.00"
                  value={invUnitPrice}
                  onChange={(e) => {
                    const nextRate = e.target.value
                    setInvUnitPrice(nextRate)
                    const qNum = Number(invBilledQty)
                    const rNum = Number(nextRate)
                    if (qNum > 0 && rNum > 0) {
                      setInvAmount(String(Math.round(qNum * rNum)))
                    }
                  }}
                />
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Submitted Invoice Subtotal (USD, pre-tax)</label>
              <Input type="number" step="0.01" min={1} value={invAmount} onChange={(e) => setInvAmount(e.target.value)} />
              <div className="flex items-center gap-1.5 text-[11px] text-amber-700 pt-1">
                <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                Enter an amount or unit price exceeding contracted terms to trigger an automatic SCC price variance hold.
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateInvOpen(false)}>Cancel</Button>
              <Button type="submit">Post AP Invoice</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
