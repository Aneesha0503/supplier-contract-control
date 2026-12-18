import * as React from 'react'
import { Clock, FileText, Info, Plus } from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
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
import { FormField } from '@/components/shared/FormField'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { EmptyState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { useAsyncData } from '@/hooks/useAsyncData'
import { governanceService } from '@/services/governanceService'
import { supplierService } from '@/services/supplierService'
import { contractService } from '@/services/contractService'
import { MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'

const DOCUMENT_CATEGORIES = [
  'Executed Contract',
  'Amendment / Addendum',
  'Quality Inspection Certificate',
  'Goods Receipt Note',
  'Supplier Invoice',
  'Service Completion Report',
  'Assurance Evidence Pack',
] as const

interface DocumentIngestionTabProps {
  uploadOpen: boolean
  onUploadOpenChange: (open: boolean) => void
  onCatalogUpdated: () => void
}

export function DocumentIngestionTab({
  uploadOpen,
  onUploadOpenChange,
  onCatalogUpdated,
}: DocumentIngestionTabProps) {
  const { notify } = useToast()
  const [documentCode, setDocumentCode] = React.useState('')
  const [fileName, setFileName] = React.useState('')
  const [category, setCategory] = React.useState<string>('Executed Contract')
  const [supplierId, setSupplierId] = React.useState('')
  const [contractId, setContractId] = React.useState('')
  const [plant, setPlant] = React.useState<string>(MANUFACTURING_PLANTS[0])
  const [version, setVersion] = React.useState('v1.0')
  const [submitting, setSubmitting] = React.useState(false)
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null)

  const { data, isLoading } = useAsyncData(async (signal) => {
    const [supRes, ctrRes] = await Promise.all([
      supplierService.list({}, signal),
      contractService.list({}, signal),
    ])
    return {
      suppliers: supRes.data,
      contracts: ctrRes.data,
    }
  }, [])

  React.useEffect(() => {
    if (!supplierId && data?.suppliers[0]?.id) {
      setSupplierId(data.suppliers[0].id)
    }
  }, [data?.suppliers, supplierId])

  const supplierContracts = React.useMemo(
    () => (data?.contracts ?? []).filter((c) => !supplierId || c.supplierId === supplierId),
    [data?.contracts, supplierId]
  )

  const handleRegisterMetadata = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!documentCode.trim() || !fileName.trim() || !supplierId) return
    setSubmitting(true)
    setErrorMsg(null)
    try {
      const res = await governanceService.registerDocument({
        documentCode: documentCode.trim().toUpperCase(),
        fileName: fileName.trim(),
        category,
        supplierId,
        contractId: contractId || null,
        plant,
        version: version.trim() || 'v1.0',
      })
      notify({
        tone: 'success',
        title: 'Document Metadata Registered',
        description: `${res.data.documentCode} (${res.data.fileName}) saved to PostgreSQL /api/v1/documents.`,
      })
      setDocumentCode('')
      setFileName('')
      onUploadOpenChange(false)
      onCatalogUpdated()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to register document metadata.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-5">
      {/* Operational vs Planned Capability Distinction */}
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <FileText className="h-4 w-4 text-blue-700" />
                Live Document Metadata Registry
              </CardTitle>
              <StatusBadge status="Active" />
            </div>
            <CardDescription>
              Backed by PostgreSQL <code>GET / POST /api/v1/documents</code> with SHA-256 metadata digests and immutable audit logging.
            </CardDescription>
          </CardHeader>
          <CardContent className="pt-0">
            <Button size="sm" onClick={() => onUploadOpenChange(true)}>
              <Plus className="h-3.5 w-3.5" />
              Register Document Metadata
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Clock className="h-4 w-4 text-slate-500" />
                Automated Binary OCR &amp; Excel Bulk Import
              </CardTitle>
              <StatusBadge status="PLANNED_FUTURE" showDot={false} />
            </div>
            <CardDescription>
              Asynchronous PDF/DOCX OCR extraction queues, field-level confidence verification, and XLSX bulk import are planned future pipelines and are not active in this release.
            </CardDescription>
          </CardHeader>
        </Card>
      </div>

      <EmptyState
        icon={<Info className="h-5 w-5 text-slate-400" />}
        title="Automated Document Extraction Queue Is Planned (Not Connected)"
        description="Use Register Document Metadata above to persist real contract or evidence document metadata in PostgreSQL, or switch to the Document Catalog tab to inspect indexed records and SHA-256 lineage."
      />

      <Dialog open={uploadOpen} onOpenChange={(o) => !submitting && onUploadOpenChange(o)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Register Document Metadata (PostgreSQL)</DialogTitle>
            <DialogDescription>
              Records document metadata and provenance in <code>/api/v1/documents</code>. Binary file parsing and OCR extraction are planned for a later milestone.
            </DialogDescription>
          </DialogHeader>

          {isLoading ? (
            <LoadingState variant="table" rows={3} />
          ) : (
            <form onSubmit={handleRegisterMetadata} className="space-y-3 text-xs">
              {errorMsg && (
                <div className="rounded border border-red-200 bg-red-50 px-3 py-2 text-red-700">
                  {errorMsg}
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <FormField label="Document Code" htmlFor="docCode" required>
                  <Input
                    id="docCode"
                    value={documentCode}
                    onChange={(e) => setDocumentCode(e.target.value)}
                    placeholder="DOC-2026-0412"
                    required
                  />
                </FormField>

                <FormField label="Version" htmlFor="docVersion" required>
                  <Input
                    id="docVersion"
                    value={version}
                    onChange={(e) => setVersion(e.target.value)}
                    required
                  />
                </FormField>
              </div>

              <FormField label="File Name / Reference" htmlFor="docFileName" required>
                <Input
                  id="docFileName"
                  value={fileName}
                  onChange={(e) => setFileName(e.target.value)}
                  placeholder="MSA-2026-0041_Schedule_B.pdf"
                  required
                />
              </FormField>

              <div className="grid gap-3 sm:grid-cols-2">
                <FormField label="Category" required>
                  <Select value={category} onValueChange={setCategory}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {DOCUMENT_CATEGORIES.map((c) => (
                        <SelectItem key={c} value={c}>
                          {c}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormField>

                <FormField label="Plant" required>
                  <Select value={plant} onValueChange={setPlant}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {MANUFACTURING_PLANTS.map((p) => (
                        <SelectItem key={p} value={p}>
                          {p}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormField>
              </div>

              <FormField label="Supplier" required>
                <Select value={supplierId} onValueChange={setSupplierId}>
                  <SelectTrigger>
                    <SelectValue placeholder="Choose supplier..." />
                  </SelectTrigger>
                  <SelectContent>
                    {(data?.suppliers ?? []).map((s) => (
                      <SelectItem key={s.id} value={s.id}>
                        {s.legalName} ({s.code})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>

              <FormField label="Linked Contract (optional)">
                <Select value={contractId || 'NONE'} onValueChange={(v) => setContractId(v === 'NONE' ? '' : v)}>
                  <SelectTrigger>
                    <SelectValue placeholder="Optional contract..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="NONE">No linked contract</SelectItem>
                    {supplierContracts.map((c) => (
                      <SelectItem key={c.id} value={c.id}>
                        {c.contractNumber} — {c.title}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>

              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => onUploadOpenChange(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={submitting}>
                  {submitting ? 'Registering...' : 'Register Metadata'}
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
