import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  ClipboardCheck,
  Database,
  FilePlus2,
  FileText,
  FolderOpen,
  GitBranch,
  Mail,
  RotateCcw,
  Search,
  ShieldCheck,
  Upload,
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
import {
  documentSimulatorStore,
  type DmsDocumentRecord,
  type DmsLibraryKey,
} from '@/simulators/documents/documentStore'

const LIBRARIES: Array<{ key: DmsLibraryKey; label: string }> = [
  { key: 'all', label: 'All Controlled Files' },
  { key: 'contracts', label: 'Executed Contracts' },
  { key: 'amendments', label: 'Amendments & Addenda' },
  { key: 'invoices', label: 'Supplier Invoices' },
  { key: 'quality-certs', label: 'Quality & Lab Certs' },
  { key: 'shipping-grns', label: 'Packing Lists & GRNs' },
]

export function DocumentSimulatorPage() {
  const navigate = useNavigate()
  const { notify } = useToast()
  const [snapshot, setSnapshot] = React.useState(() => documentSimulatorStore.getSnapshot())
  const [library, setLibrary] = React.useState<DmsLibraryKey>('all')
  const [search, setSearch] = React.useState('')
  const [selectedDoc, setSelectedDoc] = React.useState<DmsDocumentRecord | null>(
    () => snapshot.documents[0] ?? null
  )
  const [uploadOpen, setUploadOpen] = React.useState(false)

  // Upload form
  const [fileName, setFileName] = React.useState('MSA-2024-0142_Amendment_02_Q1_IndexCap.pdf')
  const [uploadLibrary, setUploadLibrary] =
    React.useState<Exclude<DmsLibraryKey, 'all'>>('amendments')
  const [mimeType, setMimeType] = React.useState<DmsDocumentRecord['mimeType']>('PDF')
  const [supplierId, setSupplierId] = React.useState(INITIAL_SUPPLIERS[0].id)
  const [plant, setPlant] = React.useState<string>(MANUFACTURING_PLANTS[1])
  const [relatedRef, setRelatedRef] = React.useState('PO-2026-44812')
  const [summary, setSummary] = React.useState(
    'Signed commercial addendum confirming 1.5% price variance cap through Q2 2027.'
  )

  React.useEffect(() => {
    return documentSimulatorStore.subscribe(() => setSnapshot(documentSimulatorStore.getSnapshot()))
  }, [])

  const filteredDocs = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    return snapshot.documents.filter((d) => {
      if (library !== 'all' && d.library !== library) return false
      if (q) {
        const hay = `${d.dmsDocId} ${d.fileName} ${d.supplierName} ${d.contractNumber ?? ''} ${d.relatedRef ?? ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [snapshot.documents, library, search])

  const handleUpload = (e: React.FormEvent) => {
    e.preventDefault()
    if (!fileName.trim()) return
    const created = documentSimulatorStore.uploadDocument({
      fileName,
      library: uploadLibrary,
      mimeType,
      supplierId,
      relatedRef,
      plant,
      owner: 'Document Control Admin',
      summary,
    })
    setSelectedDoc(created)
    setUploadOpen(false)
    notify({
      tone: 'success',
      title: `Published ${created.dmsDocId} (Browser Simulator)`,
      description: 'Saved in browser ApexDMS localStorage only (not synced to FastAPI PostgreSQL).',
    })
  }

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900 flex flex-col">
      {/* Independent DMS Simulator Header */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-cyan-900/30 bg-[#0B2029] px-4 lg:px-6 text-white">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-cyan-600 text-white">
            <FolderOpen className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold tracking-tight truncate">
                ApexDMS — SharePoint Document Control
              </span>
              <span className="hidden sm:inline rounded bg-cyan-500/20 border border-cyan-400/30 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-cyan-200">
                External Document Simulator
              </span>
            </div>
            <div className="text-[11px] text-cyan-200/70 truncate">
              Independent Enterprise DMS • Publishes controlled documents to SCC via n8n WF-DMS-04
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/erp-simulator')}
            className="hidden lg:inline-flex border-cyan-700/60 bg-transparent text-cyan-100 hover:bg-cyan-900/60 hover:text-white"
          >
            <Database className="h-3.5 w-3.5" /> ERP
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/email-simulator')}
            className="hidden lg:inline-flex border-cyan-700/60 bg-transparent text-cyan-100 hover:bg-cyan-900/60 hover:text-white"
          >
            <Mail className="h-3.5 w-3.5" /> Mail
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/qms-simulator')}
            className="hidden lg:inline-flex border-cyan-700/60 bg-transparent text-cyan-100 hover:bg-cyan-900/60 hover:text-white"
          >
            <ClipboardCheck className="h-3.5 w-3.5" /> QMS
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              documentSimulatorStore.reset()
              notify({ tone: 'info', title: 'DMS Demo Reset', description: 'Restored initial SharePoint document library.' })
            }}
            className="hidden sm:inline-flex border-cyan-700/60 bg-transparent text-cyan-100 hover:bg-cyan-900/60 hover:text-white"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            onClick={() => navigate('/documents')}
            className="bg-cyan-600 hover:bg-cyan-500 text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Return to SCC
          </Button>
        </div>
      </header>

      <div className="flex flex-1 min-h-0">
        {/* Libraries Sidebar */}
        <aside className="hidden md:flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white">
          <div className="px-3 py-3 border-b border-slate-100 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Document Libraries
          </div>
          <nav className="flex-1 p-2 space-y-0.5">
            {LIBRARIES.map((lib) => {
              const count =
                lib.key === 'all'
                  ? snapshot.documents.length
                  : snapshot.documents.filter((d) => d.library === lib.key).length
              const active = library === lib.key
              return (
                <button
                  key={lib.key}
                  type="button"
                  onClick={() => setLibrary(lib.key)}
                  className={`flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-2 text-xs font-medium cursor-pointer ${
                    active ? 'bg-cyan-700 text-white' : 'text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <span className="truncate">{lib.label}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] tabular-nums ${
                      active ? 'bg-cyan-600 text-white' : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {count}
                  </span>
                </button>
              )
            })}
          </nav>
          <div className="border-t border-slate-200 p-3 bg-slate-50">
            <Button size="sm" className="w-full bg-cyan-700 hover:bg-cyan-800 text-white" onClick={() => setUploadOpen(true)}>
              <Upload className="h-3.5 w-3.5" /> Publish Document
            </Button>
          </div>
        </aside>

        {/* Main Split Workspace */}
        <main className="flex-1 overflow-y-auto p-4 lg:p-6 space-y-5 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-lg font-semibold text-slate-900">
                {LIBRARIES.find((l) => l.key === library)?.label}
              </h1>
              <p className="text-xs text-slate-500">
                Source document vault — publishes immutable SHA-256 document events to SCC via simulated n8n <code className="font-mono text-cyan-800">WF-DMS-04</code>.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search filename, doc ID, contract..."
                  className="h-8.5 w-56 pl-8 bg-white text-xs"
                />
              </div>
              <Button size="sm" className="bg-cyan-700 hover:bg-cyan-800 text-white" onClick={() => setUploadOpen(true)}>
                <FilePlus2 className="h-3.5 w-3.5" /> Upload Controlled File
              </Button>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-12">
            {/* Files Table */}
            <div className="lg:col-span-8 rounded-lg border border-slate-200 bg-white overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="px-3.5 py-2.5">Doc ID & File</th>
                    <th className="px-3.5 py-2.5">Supplier / Contract</th>
                    <th className="px-3.5 py-2.5">Version</th>
                    <th className="px-3.5 py-2.5">Status</th>
                    <th className="px-3.5 py-2.5">n8n Sync</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredDocs.map((doc) => {
                    const active = selectedDoc?.id === doc.id
                    return (
                      <tr
                        key={doc.id}
                        onClick={() => setSelectedDoc(doc)}
                        className={`cursor-pointer ${
                          active ? 'bg-cyan-50/60' : 'hover:bg-slate-50'
                        }`}
                      >
                        <td className="px-3.5 py-2.5">
                          <div className="flex items-center gap-2">
                            <FileText className="h-4 w-4 shrink-0 text-cyan-700" />
                            <div className="min-w-0">
                              <div className="font-medium text-slate-900 truncate max-w-[240px]">
                                {doc.fileName}
                              </div>
                              <div className="font-mono text-[10px] text-slate-400">
                                {doc.dmsDocId} • {doc.mimeType} • {doc.sizeKb} KB
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="px-3.5 py-2.5">
                          <div className="text-slate-800 truncate max-w-[180px]">{doc.supplierName}</div>
                          <div className="font-mono text-[10px] text-slate-400">
                            {doc.contractNumber ?? 'Unlinked'}
                          </div>
                        </td>
                        <td className="px-3.5 py-2.5 font-mono font-semibold">{doc.version}</td>
                        <td className="px-3.5 py-2.5">
                          <StatusBadge
                            status={doc.status === 'Published' ? 'Active' : doc.status}
                          />
                        </td>
                        <td className="px-3.5 py-2.5">
                          <StatusBadge status="Processed" />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            {/* Right Metadata & Revision Inspector */}
            <div className="lg:col-span-4 rounded-lg border border-slate-200 bg-white p-4 space-y-4 self-start">
              {!selectedDoc ? (
                <div className="text-xs text-slate-500">Select a document to inspect metadata and version lineage.</div>
              ) : (
                <>
                  <div className="space-y-1 border-b border-slate-100 pb-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-cyan-800">
                        {selectedDoc.dmsDocId} ({selectedDoc.version})
                      </span>
                      <StatusBadge
                        status={selectedDoc.status === 'Published' ? 'Active' : selectedDoc.status}
                      />
                    </div>
                    <h2 className="text-sm font-semibold text-slate-900 break-words">
                      {selectedDoc.fileName}
                    </h2>
                    <div className="text-xs text-slate-500">{selectedDoc.supplierName}</div>
                  </div>

                  <div className="space-y-2 text-xs">
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">Contract Ref</span>
                      <span className="font-mono font-medium">{selectedDoc.contractNumber ?? '—'}</span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">Plant</span>
                      <span className="text-slate-800 text-right">{selectedDoc.plant}</span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">Owner</span>
                      <span className="text-slate-800">{selectedDoc.owner}</span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-slate-500">SHA-256 Digest</span>
                      <span className="font-mono text-[11px] text-slate-700">{selectedDoc.sha256Preview}</span>
                    </div>
                  </div>

                  <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700 leading-relaxed">
                    {selectedDoc.summary}
                  </div>

                  <div className="rounded-md border border-cyan-200 bg-cyan-50/60 p-2.5 flex items-center gap-2 text-[11px] text-cyan-900">
                    <ShieldCheck className="h-4 w-4 shrink-0 text-cyan-700" />
                    Metadata pushed to SCC via simulated n8n workflow <strong className="font-mono">WF-DMS-04</strong>
                  </div>

                  <div className="flex flex-col gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={selectedDoc.status === 'Superseded'}
                      onClick={() => {
                        const rev = documentSimulatorStore.publishRevision(selectedDoc.id)
                        if (rev) {
                          setSelectedDoc(rev)
                          notify({
                            tone: 'info',
                            title: `Published ${rev.version}`,
                            description: `Superseded ${selectedDoc.version} and emitted revision event via n8n WF-DMS-04.`,
                          })
                        }
                      }}
                    >
                      <GitBranch className="h-3.5 w-3.5" />
                      Publish New Revision (Supersede)
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => navigate('/event-monitoring')}
                      className="bg-cyan-700 hover:bg-cyan-800 text-white"
                    >
                      Inspect Event in SCC
                    </Button>
                  </div>
                </>
              )}
            </div>
          </div>
        </main>
      </div>

      {/* Upload Controlled Document Dialog */}
      <Dialog open={uploadOpen} onOpenChange={setUploadOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Publish Controlled Document to ApexDMS</DialogTitle>
            <DialogDescription>
              Stores a simulated enterprise document in ApexDMS and triggers simulated n8n workflow WF-DMS-04 into SCC.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleUpload} className="space-y-3 text-xs">
            <div className="space-y-1">
              <label className="font-medium text-slate-700">File Name</label>
              <Input value={fileName} onChange={(e) => setFileName(e.target.value)} />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Library</label>
                <Select value={uploadLibrary} onValueChange={(v) => setUploadLibrary(v as Exclude<DmsLibraryKey, 'all'>)}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="contracts">Executed Contracts</SelectItem>
                    <SelectItem value="amendments">Amendments & Addenda</SelectItem>
                    <SelectItem value="invoices">Supplier Invoices</SelectItem>
                    <SelectItem value="quality-certs">Quality & Lab Certs</SelectItem>
                    <SelectItem value="shipping-grns">Packing Lists & GRNs</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Format</label>
                <Select value={mimeType} onValueChange={(v) => setMimeType(v as DmsDocumentRecord['mimeType'])}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="PDF">PDF</SelectItem>
                    <SelectItem value="DOCX">DOCX</SelectItem>
                    <SelectItem value="XLSX">XLSX</SelectItem>
                    <SelectItem value="CSV">CSV</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Supplier</label>
                <Select value={supplierId} onValueChange={setSupplierId}>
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
                <Select value={plant} onValueChange={setPlant}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {MANUFACTURING_PLANTS.map((p) => (
                      <SelectItem key={p} value={p}>{p}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Related Transaction / PO Reference</label>
              <Input value={relatedRef} onChange={(e) => setRelatedRef(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Document Control Summary</label>
              <Input value={summary} onChange={(e) => setSummary(e.target.value)} />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setUploadOpen(false)}>Cancel</Button>
              <Button type="submit" className="bg-cyan-700 hover:bg-cyan-800 text-white">
                Publish & Emit WF-DMS-04
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
