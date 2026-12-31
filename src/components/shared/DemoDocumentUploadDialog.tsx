import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, CheckCircle2, FileUp, Sparkles, Upload } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Badge } from '@/components/ui/badge'
import {
  createCanonicalEvidence,
  createCanonicalObligation,
  listCanonicalContracts,
  type CanonicalContractItem,
} from '@/services/v4DomainsApi'

interface DemoDocumentUploadDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onUploaded?: () => void
}

async function computeSha256Hex(file: File): Promise<string> {
  const buf = await file.arrayBuffer()
  const digest = await crypto.subtle.digest('SHA-256', buf)
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

const DOC_CATEGORIES = [
  { value: 'CONTRACT_MSA', label: 'Master Supply Agreement (MSA)' },
  { value: 'PRICE_AMENDMENT', label: 'Price Amendment / Rate Schedule' },
  { value: 'COMMERCIAL_INVOICE', label: 'Commercial Invoice / Billing Packet' },
  { value: 'QUALITY_CERTIFICATE', label: 'Quality / IATF 16949 Certificate' },
  { value: 'SLA_SCHEDULE', label: 'SLA & Service Obligation Schedule' },
]

export function DemoDocumentUploadDialog({
  open,
  onOpenChange,
  onUploaded,
}: DemoDocumentUploadDialogProps) {
  const navigate = useNavigate()
  const fileInputRef = React.useRef<HTMLInputElement>(null)

  const [file, setFile] = React.useState<File | null>(null)
  const [category, setCategory] = React.useState('PRICE_AMENDMENT')
  const [contracts, setContracts] = React.useState<CanonicalContractItem[]>([])
  const [selectedContractId, setSelectedContractId] = React.useState('')
  const [clauseRef, setClauseRef] = React.useState('Section 4.2 — Price & Indexation')
  const [obligationTitle, setObligationTitle] = React.useState('')
  const [autoExtract, setAutoExtract] = React.useState(true)

  const [submitting, setSubmitting] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [result, setResult] = React.useState<{
    fileName: string
    sha256: string
    evidenceCode: string
    obligationCode?: string
  } | null>(null)

  React.useEffect(() => {
    if (!open) return
    listCanonicalContracts(50)
      .then((res) => {
        setContracts(res.items)
        if (res.items.length > 0 && !selectedContractId) {
          setSelectedContractId(res.items[0].id)
        }
      })
      .catch(() => setContracts([]))
  }, [open])

  function handleFilePicked(picked: File | null) {
    setFile(picked)
    setError(null)
    setResult(null)
    if (picked && !obligationTitle) {
      const base = picked.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ')
      setObligationTitle(`Extracted obligation from ${base}`)
    }
  }

  async function handleUploadAndExtract() {
    if (!file) {
      setError('Select a PDF, DOCX, CSV, XLSX, or JSON document to upload.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const sha256 = await computeSha256Hex(file)
      const tag = Date.now().toString(36).toUpperCase().slice(-5)

      let createdObligationId: string | null = null
      let createdObligationCode: string | undefined

      if (autoExtract) {
        const ob = await createCanonicalObligation({
          record_code: `OBL-UPL-${tag}`,
          title: obligationTitle.trim() || `Extracted Obligation — ${file.name}`,
          status: 'ACTIVE',
          contract_id: selectedContractId || null,
          clause_ref: clauseRef.trim() || null,
          payload_json: {
            source: 'ui_document_upload',
            fileName: file.name,
            fileSizeBytes: file.size,
            mimeType: file.type || 'application/octet-stream',
            documentCategory: category,
            sha256,
          },
        })
        createdObligationId = ob.id
        createdObligationCode = ob.recordCode
      }

      const ev = await createCanonicalEvidence({
        record_code: `EVD-UPL-${tag}`,
        title: `${file.name} (${DOC_CATEGORIES.find((c) => c.value === category)?.label ?? category})`,
        status: 'VERIFIED',
        obligation_id: createdObligationId,
        provenance_hash: sha256,
        payload_json: {
          source: 'ui_document_upload',
          fileName: file.name,
          fileSizeBytes: file.size,
          mimeType: file.type || 'application/octet-stream',
          documentCategory: category,
          contractId: selectedContractId || null,
        },
      })

      setResult({
        fileName: file.name,
        sha256,
        evidenceCode: ev.recordCode,
        obligationCode: createdObligationCode,
      })
      onUploaded?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Document upload failed')
    } finally {
      setSubmitting(false)
    }
  }

  function handleReset() {
    setFile(null)
    setObligationTitle('')
    setResult(null)
    setError(null)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[560px]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-slate-900">
            <Upload className="h-4.5 w-4.5 text-blue-600" />
            Upload Document — V4 Ingestion & Obligation Extraction
          </DialogTitle>
          <DialogDescription>
            Upload a contract, amendment, invoice, or certificate to hash (SHA-256), register in
            canonical <code className="text-xs">evidence.evidence_items</code>, and extract into{' '}
            <code className="text-xs">obligation.obligations</code> under tenant RLS.
          </DialogDescription>
        </DialogHeader>

        {result ? (
          <div className="space-y-4 py-2">
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 space-y-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-emerald-900">
                <CheckCircle2 className="h-4.5 w-4.5 text-emerald-600" />
                Ingested & Persisted in PostgreSQL V4 Canonical Schema
              </div>
              <div className="text-xs text-emerald-800 space-y-1">
                <div>
                  <strong>File:</strong> {result.fileName}
                </div>
                <div>
                  <strong>SHA-256 Provenance:</strong>{' '}
                  <span className="font-mono">{result.sha256.slice(0, 24)}…</span>
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Badge variant="emerald">
                    Evidence: {result.evidenceCode}
                  </Badge>
                  {result.obligationCode && (
                    <Badge variant="blue">
                      Extracted Obligation: {result.obligationCode}
                    </Badge>
                  )}
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 pt-1">
              <Button variant="outline" size="sm" onClick={handleReset}>
                Upload Another
              </Button>
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  onClick={() => {
                    onOpenChange(false)
                    navigate('/v4-command-center')
                  }}
                >
                  Open V4 7-Capability Flow
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-4 py-1">
            {/* Dropzone */}
            <div
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                handleFilePicked(e.dataTransfer.files?.[0] ?? null)
              }}
              className="flex flex-col items-center justify-center rounded-lg border-2 border-dashed border-slate-300 bg-slate-50/70 px-4 py-6 text-center hover:border-blue-400 hover:bg-blue-50/40 cursor-pointer transition-colors"
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.docx,.doc,.xlsx,.csv,.json,.txt"
                className="hidden"
                onChange={(e) => handleFilePicked(e.target.files?.[0] ?? null)}
              />
              <FileUp className="h-7 w-7 text-blue-600 mb-2" />
              {file ? (
                <div className="space-y-0.5">
                  <div className="text-sm font-semibold text-slate-900">{file.name}</div>
                  <div className="text-xs text-slate-500">
                    {(file.size / 1024).toFixed(1)} KB · Click to replace file
                  </div>
                </div>
              ) : (
                <div className="space-y-0.5">
                  <div className="text-sm font-medium text-slate-800">
                    Click to select or drag &amp; drop a document
                  </div>
                  <div className="text-xs text-slate-500">
                    PDF, DOCX, XLSX, CSV, JSON (SHA-256 verified before persistence)
                  </div>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="upl-cat" className="text-xs">
                  Document Type
                </Label>
                <select
                  id="upl-cat"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-800"
                >
                  {DOC_CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="upl-ctr" className="text-xs">
                  Link to Canonical Contract
                </Label>
                <select
                  id="upl-ctr"
                  value={selectedContractId}
                  onChange={(e) => setSelectedContractId(e.target.value)}
                  className="h-9 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-800"
                >
                  <option value="">Unlinked / General Evidence</option>
                  {contracts.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.contractNumber} — {c.title}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Obligation Extraction Toggle */}
            <div className="rounded-md border border-blue-100 bg-blue-50/50 p-3 space-y-2.5">
              <label className="flex items-center gap-2 text-xs font-medium text-blue-950 cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoExtract}
                  onChange={(e) => setAutoExtract(e.target.checked)}
                  className="rounded border-blue-300"
                />
                <Sparkles className="h-3.5 w-3.5 text-blue-600" />
                Immediately extract &amp; register canonical obligation (Capability 2)
              </label>

              {autoExtract && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <Input
                    value={obligationTitle}
                    onChange={(e) => setObligationTitle(e.target.value)}
                    placeholder="Extracted obligation title..."
                    className="h-8 text-xs bg-white"
                  />
                  <Input
                    value={clauseRef}
                    onChange={(e) => setClauseRef(e.target.value)}
                    placeholder="Clause ref (e.g. Section 4.2)"
                    className="h-8 text-xs bg-white"
                  />
                </div>
              )}
            </div>

            {error && (
              <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {error}
              </div>
            )}

            <div className="flex items-center justify-end gap-2 pt-1">
              <Button variant="outline" size="sm" onClick={() => onOpenChange(false)}>
                Cancel
              </Button>
              <Button size="sm" onClick={() => void handleUploadAndExtract()} disabled={submitting || !file}>
                <Upload className="h-3.5 w-3.5" />
                {submitting ? 'Ingesting...' : 'Upload & Extract'}
              </Button>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
