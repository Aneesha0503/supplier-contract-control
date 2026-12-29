import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { FileText, Upload } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { DocumentIngestionTab } from './components/DocumentIngestionTab'
import { ExtractionReviewWorkspace } from './components/ExtractionReviewWorkspace'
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
import { useAsyncData } from '@/hooks/useAsyncData'
import { governanceService } from '@/services/governanceService'
import { formatDateTime, formatFileSize } from '@/domain/formatters'
import type { DocumentCategory, RepositoryDocument } from '@/types/governance'
import type { DocumentVersionRecord } from '@/types/completeness'

export function DocumentsPage() {
  const [search, setSearch] = React.useState('')
  const [category, setCategory] = React.useState<DocumentCategory | 'ALL'>('ALL')
  const [selectedDoc, setSelectedDoc] = React.useState<RepositoryDocument | null>(null)
  const [docVersions, setDocVersions] = React.useState<DocumentVersionRecord[]>([])
  const [activeTab, setActiveTab] = React.useState<'catalog' | 'ingestion' | 'review'>('catalog')
  const [uploadOpen, setUploadOpen] = React.useState(false)

  React.useEffect(() => {
    if (!selectedDoc) {
      setDocVersions([])
      return
    }
    const controller = new AbortController()
    governanceService
      .getDocumentVersions(selectedDoc.id, controller.signal)
      .then((res) => setDocVersions(res.data))
      .catch(() => {})
    return () => controller.abort()
  }, [selectedDoc])

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => governanceService.listDocuments(signal).then((res) => res.data),
    []
  )

  const filtered = React.useMemo(() => {
    const docs = data ?? []
    const q = search.trim().toLowerCase()
    return docs.filter((d) => {
      if (category !== 'ALL' && d.category !== category) return false
      if (q) {
        const hay = `${d.documentCode} ${d.fileName} ${d.supplierName} ${d.contractNumber ?? ''} ${d.plant}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data, search, category])

  const columns = React.useMemo<ColumnDef<RepositoryDocument, unknown>[]>(
    () => [
      {
        accessorKey: 'documentCode',
        header: 'Doc ID',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-semibold text-slate-900">
            {row.original.documentCode}
          </span>
        ),
      },
      {
        accessorKey: 'fileName',
        header: 'Document & Category',
        cell: ({ row }) => (
          <div className="flex items-start gap-2.5 min-w-[260px]">
            <FileText className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
            <div>
              <div className="font-medium text-slate-900">{row.original.fileName}</div>
              <div className="text-xs text-slate-500">
                {row.original.category} • {row.original.version} •{' '}
                {formatFileSize(row.original.fileSizeKb)}
              </div>
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier / Contract',
        cell: ({ row }) => (
          <div>
            <Link
              to={`/suppliers/${row.original.supplierId}`}
              onClick={(e) => e.stopPropagation()}
              className="font-medium text-blue-700 hover:underline"
            >
              {row.original.supplierName}
            </Link>
            {row.original.contractNumber && (
              <div className="font-mono text-[11px] text-slate-500">
                {row.original.contractNumber}
              </div>
            )}
          </div>
        ),
      },
      {
        accessorKey: 'extractedClausesCount',
        header: 'Clauses',
        cell: ({ row }) => (
          <span className="text-xs font-medium tabular-nums text-slate-700">
            {row.original.extractedClausesCount}
          </span>
        ),
      },
      {
        accessorKey: 'verificationState',
        header: 'Indexing State',
        cell: ({ row }) => <StatusBadge status={row.original.verificationState} />,
      },
      {
        accessorKey: 'uploadedAt',
        header: 'Uploaded',
        cell: ({ row }) => (
          <div className="text-xs text-slate-600 tabular-nums">
            <div>{formatDateTime(row.original.uploadedAt)}</div>
            <div className="text-[11px] text-slate-400">{row.original.uploadedBy}</div>
          </div>
        ),
      },
    ],
    []
  )

  return (
    <div>
      <PageHeader
        title="Document Repository"
        description="PostgreSQL-backed registry of executed contract metadata, quality certificates, and evidence digests, with planned OCR extraction roadmap visibility."
        actions={
          <Button
            size="sm"
            onClick={() => {
              setActiveTab('ingestion')
              setUploadOpen(true)
            }}
          >
            <Upload className="h-3.5 w-3.5" />
            Register Metadata
          </Button>
        }
      />

      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as 'catalog' | 'ingestion' | 'review')}>
        <TabsList>
          <TabsTrigger value="catalog">Document Catalog ({(data ?? []).length})</TabsTrigger>
          <TabsTrigger value="review">Extraction Review (Human-in-the-Loop)</TabsTrigger>
          <TabsTrigger value="ingestion">Metadata Intake &amp; Extraction Status (Planned)</TabsTrigger>
        </TabsList>

        <TabsContent value="catalog">
          {isLoading ? (
            <LoadingState variant="table" rows={6} />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <DataTable
              columns={columns}
              data={filtered}
              onRowClick={(doc) => setSelectedDoc(doc)}
              emptyTitle="No documents match your filter"
              emptyDescription="Adjust the document category or search query to inspect other indexed records."
              toolbar={
                <FilterBar
                  searchValue={search}
                  onSearchChange={setSearch}
                  searchPlaceholder="Search file name, doc ID, supplier, contract..."
                  hasActiveFilters={Boolean(search || category !== 'ALL')}
                  onResetFilters={() => {
                    setSearch('')
                    setCategory('ALL')
                  }}
                >
                  <Select
                    value={category}
                    onValueChange={(v) => setCategory(v as DocumentCategory | 'ALL')}
                  >
                    <SelectTrigger className="w-[225px]">
                      <SelectValue placeholder="Category" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="ALL">All Document Categories</SelectItem>
                      <SelectItem value="Executed Contract">Executed Contract</SelectItem>
                      <SelectItem value="Amendment / Addendum">Amendment / Addendum</SelectItem>
                      <SelectItem value="Quality Inspection Certificate">Quality Inspection Certificate</SelectItem>
                      <SelectItem value="Goods Receipt Note">Goods Receipt Note</SelectItem>
                      <SelectItem value="Supplier Invoice">Supplier Invoice</SelectItem>
                      <SelectItem value="Service Completion Report">Service Completion Report</SelectItem>
                      <SelectItem value="Assurance Evidence Pack">Assurance Evidence Pack</SelectItem>
                    </SelectContent>
                  </Select>
                </FilterBar>
              }
            />
          )}
        </TabsContent>

        <TabsContent value="review">
          <ExtractionReviewWorkspace />
        </TabsContent>

        <TabsContent value="ingestion">
          <DocumentIngestionTab
            uploadOpen={uploadOpen}
            onUploadOpenChange={setUploadOpen}
            onCatalogUpdated={refetch}
          />
        </TabsContent>
      </Tabs>

      <Dialog open={!!selectedDoc} onOpenChange={(open) => !open && setSelectedDoc(null)}>
        <DialogContent>
          {selectedDoc && (
            <>
              <DialogHeader>
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {selectedDoc.documentCode}
                  </span>
                  <StatusBadge status={selectedDoc.verificationState} />
                </div>
                <DialogTitle>{selectedDoc.fileName}</DialogTitle>
                <DialogDescription>{selectedDoc.category}</DialogDescription>
              </DialogHeader>

              <DetailPropertyGrid
                columns={2}
                items={[
                  { label: 'Supplier', value: selectedDoc.supplierName },
                  { label: 'Contract Number', value: selectedDoc.contractNumber ?? '—', mono: true },
                  { label: 'Plant Scope', value: selectedDoc.plant },
                  { label: 'Version & Size', value: `${selectedDoc.version} (${formatFileSize(selectedDoc.fileSizeKb)})` },
                  { label: 'Uploaded By', value: selectedDoc.uploadedBy },
                  { label: 'Timestamp', value: formatDateTime(selectedDoc.uploadedAt) },
                ]}
              />

              {docVersions.length > 0 && (
                <div className="space-y-2 border-t border-slate-100 pt-3">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Version History & Superseded Document Lineage ({docVersions.length})
                  </div>
                  <div className="space-y-2">
                    {docVersions.map((ver) => (
                      <div
                        key={ver.id}
                        className={`rounded-md border p-2.5 text-xs ${
                          ver.status === 'Superseded'
                            ? 'border-slate-200 bg-slate-50/80 text-slate-600'
                            : 'border-blue-200 bg-blue-50/30 text-slate-900'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-semibold">{ver.version}</span>
                            <StatusBadge status={ver.status} />
                            <span className="font-mono text-[10px] text-slate-400">
                              sha256:{ver.sha256Short}
                            </span>
                          </div>
                          <span className="font-mono text-[11px] text-slate-500 tabular-nums">
                            {formatDateTime(ver.uploadedAt)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px]">{ver.changeNote}</p>
                        {ver.supersededByVersion && (
                          <div className="mt-0.5 text-[10px] text-slate-500">
                            Superseded by <strong>{ver.supersededByVersion}</strong> • Uploaded by {ver.uploadedBy}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <DialogFooter>
                <Button variant="outline" onClick={() => setSelectedDoc(null)}>
                  Close
                </Button>
                {selectedDoc.contractId && (
                  <Button asChild>
                    <Link to={`/contracts/${selectedDoc.contractId}`}>Open Contract</Link>
                  </Button>
                )}
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
