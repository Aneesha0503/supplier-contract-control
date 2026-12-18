import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileSpreadsheet,
  FileUp,
  RefreshCw,
  Upload,
} from 'lucide-react'
import { ExcelImportDialog } from './ExcelImportDialog'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { FormField } from '@/components/shared/FormField'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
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
import { useAsyncData } from '@/hooks/useAsyncData'
import { ingestionService } from '@/services/ingestionService'
import { supplierService } from '@/services/supplierService'
import { MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'
import { formatDateTime, formatFileSize, formatPercent } from '@/domain/formatters'
import {
  stageDocumentUploadSchema,
  type StageDocumentUploadValues,
} from '../schemas/uploadSchema'
import type { DocumentIngestionJob, IngestionStatus } from '@/types/extensions'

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
  const [search, setSearch] = React.useState('')
  const [statusFilter, setStatusFilter] = React.useState<IngestionStatus | 'ALL'>('ALL')
  const [retryingId, setRetryingId] = React.useState<string | null>(null)
  const [verifyingJobId, setVerifyingJobId] = React.useState<string | null>(null)
  const [busyFieldId, setBusyFieldId] = React.useState<string | null>(null)
  const [excelOpen, setExcelOpen] = React.useState(false)

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [queueRes, suppliersRes] = await Promise.all([
        ingestionService.listQueue(signal),
        supplierService.list({}, signal),
      ])
      return {
        queue: queueRes.data,
        suppliers: suppliersRes.data,
      }
    },
    []
  )

  const activeVerifyJob = React.useMemo(
    () => (data?.queue.jobs ?? []).find((j) => j.id === verifyingJobId) ?? null,
    [data?.queue.jobs, verifyingJobId]
  )

  const filteredJobs = React.useMemo(() => {
    const jobs = data?.queue.jobs ?? []
    const q = search.trim().toLowerCase()
    return jobs.filter((job) => {
      if (statusFilter !== 'ALL' && job.status !== statusFilter) return false
      if (q) {
        const hay = `${job.jobCode} ${job.fileName} ${job.supplierName} ${job.contractNumber ?? ''} ${job.currentStep}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.queue.jobs, search, statusFilter])

  const {
    register,
    control,
    handleSubmit,
    reset,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<StageDocumentUploadValues>({
    resolver: zodResolver(stageDocumentUploadSchema),
    defaultValues: {
      fileName: '',
      category: 'Supplier Invoice',
      plant: MANUFACTURING_PLANTS[0],
      uploadedBy: 'Catherine Alvarez',
    },
  })

  const handleLocalFileSelected = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setValue('fileName', file.name, { shouldValidate: true })
  }

  const handleStageUpload = async (values: StageDocumentUploadValues) => {
    try {
      const res = await ingestionService.stageUpload(values)
      notify({
        tone: 'success',
        title: 'Document Queued for Verification',
        description: `${res.data.jobCode} (${res.data.fileName}) staged via ${res.meta.source}.`,
      })
      reset()
      onUploadOpenChange(false)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Upload Failed',
        description: err instanceof Error ? err.message : 'Unable to stage document.',
      })
    }
  }

  const handleRetry = React.useCallback(
    async (job: DocumentIngestionJob) => {
      setRetryingId(job.id)
      try {
        const res = await ingestionService.retryJob(job.id)
        notify({
          tone: 'success',
          title: 'Extraction Retry Completed',
          description: `${res.data.jobCode} reprocessed (attempt #${res.data.retryCount}) and is ready for field verification.`,
        })
        refetch()
      } catch (err) {
        notify({
          tone: 'error',
          title: 'Retry Failed',
          description: err instanceof Error ? err.message : 'Unable to retry extraction job.',
        })
      } finally {
        setRetryingId(null)
      }
    },
    [notify, refetch]
  )

  const handleToggleField = async (jobId: string, fieldId: string, verified: boolean) => {
    setBusyFieldId(fieldId)
    try {
      const res = await ingestionService.verifyField(jobId, fieldId, verified)
      notify({
        tone: res.data.status === 'Verified' ? 'success' : 'info',
        title: res.data.status === 'Verified' ? 'Document Fully Verified & Indexed' : 'Field Updated',
        description:
          res.data.status === 'Verified'
            ? `${res.data.fileName} is now indexed in the Document Catalog.`
            : `Updated field verification status on ${res.data.jobCode}.`,
      })
      refetch()
      onCatalogUpdated()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Verification Update Failed',
        description: err instanceof Error ? err.message : 'Unable to update field status.',
      })
    } finally {
      setBusyFieldId(null)
    }
  }

  const columns = React.useMemo<ColumnDef<DocumentIngestionJob, unknown>[]>(
    () => [
      {
        accessorKey: 'jobCode',
        header: 'Job ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.jobCode}</div>
            <div className="text-[11px] text-slate-500">{formatFileSize(row.original.fileSizeKb)}</div>
          </div>
        ),
      },
      {
        accessorKey: 'fileName',
        header: 'Document & Pipeline State',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900 break-all">{row.original.fileName}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              {row.original.category} • {row.original.supplierName}
            </div>
            <div
              className={`mt-1 text-[11px] ${
                row.original.status === 'Failed' ? 'text-red-700 font-medium' : 'text-slate-500'
              }`}
            >
              {row.original.errorMessage ?? row.original.currentStep}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'extractionProgressPct',
        header: 'Extraction Progress',
        cell: ({ row }) => {
          const pct = row.original.extractionProgressPct
          const barColor =
            row.original.status === 'Failed'
              ? 'bg-red-600'
              : row.original.status === 'Verified'
                ? 'bg-emerald-600'
                : 'bg-blue-600'
          return (
            <div className="w-32 space-y-1">
              <div className="flex justify-between text-[11px] tabular-nums">
                <span className="text-slate-500">Progress</span>
                <span className="font-semibold text-slate-800">{pct}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
              </div>
            </div>
          )
        },
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'uploadedAt',
        header: 'Queued At',
        cell: ({ row }) => (
          <span className="text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.uploadedAt)}
          </span>
        ),
      },
      {
        id: 'actions',
        header: 'Action',
        enableSorting: false,
        cell: ({ row }) => {
          const job = row.original
          if (job.status === 'Failed') {
            return (
              <Button
                size="sm"
                variant="outline"
                disabled={retryingId === job.id}
                onClick={(e) => {
                  e.stopPropagation()
                  handleRetry(job)
                }}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                {retryingId === job.id ? 'Retrying...' : 'Retry OCR'}
              </Button>
            )
          }
          if (job.extractedFields.length > 0) {
            return (
              <Button
                size="sm"
                variant={job.status === 'Needs Verification' ? 'default' : 'outline'}
                onClick={(e) => {
                  e.stopPropagation()
                  setVerifyingJobId(job.id)
                }}
              >
                <ClipboardCheck className="h-3.5 w-3.5" />
                {job.status === 'Verified' ? 'Inspect Fields' : 'Verify Fields'}
              </Button>
            )
          }
          return <span className="text-xs text-slate-400">In pipeline</span>
        },
      },
    ],
    [handleRetry, retryingId]
  )

  if (isLoading) return <LoadingState variant="table" rows={5} />
  if (error || !data) return <ErrorState error={error ?? new Error('Failed to load ingestion queue')} onRetry={refetch} />

  const { summary } = data.queue

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Upload Queue Jobs"
          value={String(summary.total)}
          subtitle={`Average extraction progress ${summary.avgProgressPct}%`}
          tone="blue"
          icon={<FileUp className="h-4 w-4" />}
        />
        <KpiCard
          label="In Progress / Queued"
          value={String(summary.processingCount)}
          subtitle="Active OCR & clause parsing pipelines"
          tone="default"
          icon={<Clock className="h-4 w-4" />}
        />
        <KpiCard
          label="Needs Field Verification"
          value={String(summary.needsVerificationCount)}
          subtitle={`${summary.verifiedCount} fully verified & indexed`}
          tone="amber"
          icon={<ClipboardCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Failed Extraction Jobs"
          value={String(summary.failedCount)}
          subtitle={summary.failedCount > 0 ? 'Retry available with deskew pass' : 'No failed jobs'}
          tone={summary.failedCount > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
      </div>

      <DataTable
        columns={columns}
        data={filteredJobs}
        emptyTitle="No ingestion jobs match this filter"
        emptyDescription="Clear status filters or stage a new contract, invoice, GRN, or QA certificate."
        toolbar={
          <FilterBar
            searchValue={search}
            onSearchChange={setSearch}
            searchPlaceholder="Search job ID, file name, supplier..."
            hasActiveFilters={Boolean(search || statusFilter !== 'ALL')}
            onResetFilters={() => {
              setSearch('')
              setStatusFilter('ALL')
            }}
            rightSlot={
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" onClick={() => setExcelOpen(true)}>
                  <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-700" />
                  Import Excel / CSV
                </Button>
                <Button size="sm" onClick={() => onUploadOpenChange(true)}>
                  <Upload className="h-3.5 w-3.5" />
                  Stage Upload
                </Button>
              </div>
            }
          >
            <Select
              value={statusFilter}
              onValueChange={(v) => setStatusFilter(v as IngestionStatus | 'ALL')}
            >
              <SelectTrigger className="w-[185px]">
                <SelectValue placeholder="Processing Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Queue Statuses</SelectItem>
                <SelectItem value="Queued">Queued</SelectItem>
                <SelectItem value="Extracting">Extracting</SelectItem>
                <SelectItem value="Needs Verification">Needs Verification</SelectItem>
                <SelectItem value="Verified">Verified</SelectItem>
                <SelectItem value="Failed">Failed</SelectItem>
              </SelectContent>
            </Select>
          </FilterBar>
        }
      />

      {/* Stage Document Upload Dialog */}
      <Dialog open={uploadOpen} onOpenChange={onUploadOpenChange}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Stage Document for Ingestion</DialogTitle>
            <DialogDescription>
              Submit a contract, invoice, GRN, or quality inspection certificate into the processing & field extraction queue.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit(handleStageUpload)} noValidate className="space-y-4">
            <div className="rounded-md border border-dashed border-slate-300 bg-slate-50/70 p-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
              <div className="text-xs text-slate-600">
                <strong className="text-slate-900">Select local file</strong> to auto-fill filename (live byte upload to object storage activates in FastAPI Live Mode).
              </div>
              <label className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer shrink-0">
                <Upload className="h-3.5 w-3.5 text-blue-700" />
                Choose File
                <input
                  type="file"
                  accept=".pdf,.xlsx,.csv,.docx,.zip"
                  onChange={handleLocalFileSelected}
                  className="hidden"
                />
              </label>
            </div>

            <FormField
              label="File Name"
              htmlFor="fileName"
              required
              error={errors.fileName?.message}
              hint="Accepted extensions: .pdf, .xlsx, .csv, .docx, .zip"
            >
              <Input
                id="fileName"
                placeholder="e.g. RheinMetall_INV-RM-90550.pdf"
                {...register('fileName')}
              />
            </FormField>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField label="Document Category" required error={errors.category?.message}>
                <Controller
                  control={control}
                  name="category"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Executed Contract">Executed Contract</SelectItem>
                        <SelectItem value="Amendment / Addendum">Amendment / Addendum</SelectItem>
                        <SelectItem value="Quality Inspection Certificate">Quality Inspection Certificate</SelectItem>
                        <SelectItem value="Goods Receipt Note">Goods Receipt Note</SelectItem>
                        <SelectItem value="Supplier Invoice">Supplier Invoice</SelectItem>
                        <SelectItem value="Service Completion Report">Service Completion Report</SelectItem>
                        <SelectItem value="Assurance Evidence Pack">Assurance Evidence Pack</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Supplier" required error={errors.supplierId?.message}>
                <Controller
                  control={control}
                  name="supplierId"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue placeholder="Select supplier" />
                      </SelectTrigger>
                      <SelectContent>
                        {data.suppliers.map((s) => (
                          <SelectItem key={s.id} value={s.id}>
                            {s.legalName}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField label="Manufacturing Plant" required error={errors.plant?.message}>
                <Controller
                  control={control}
                  name="plant"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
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
                  )}
                />
              </FormField>

              <FormField label="Contract Reference" htmlFor="contractNumber">
                <Input id="contractNumber" placeholder="Optional e.g. MSA-2024-0142" {...register('contractNumber')} />
              </FormField>
            </div>

            <FormField label="Submitted By" htmlFor="uploadedBy" required error={errors.uploadedBy?.message}>
              <Input id="uploadedBy" {...register('uploadedBy')} />
            </FormField>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => onUploadOpenChange(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={isSubmitting}>
                {isSubmitting ? 'Queueing...' : 'Add to Ingestion Queue'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Extracted-Field Verification Dialog */}
      <Dialog open={!!activeVerifyJob} onOpenChange={(open) => !open && setVerifyingJobId(null)}>
        <DialogContent className="max-w-2xl">
          {activeVerifyJob && (
            <>
              <DialogHeader>
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {activeVerifyJob.jobCode}
                  </span>
                  <StatusBadge status={activeVerifyJob.status} />
                </div>
                <DialogTitle>Extracted-Field Verification</DialogTitle>
                <DialogDescription>
                  {activeVerifyJob.fileName} • {activeVerifyJob.supplierName}
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-3">
                {activeVerifyJob.extractedFields.map((field) => (
                  <div
                    key={field.id}
                    className={`rounded-md border p-3.5 ${
                      field.flaggedIssue
                        ? 'border-amber-200 bg-amber-50/40'
                        : field.verified
                          ? 'border-emerald-200 bg-emerald-50/30'
                          : 'border-slate-200 bg-white'
                    }`}
                  >
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-slate-900">
                            {field.fieldName}
                          </span>
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                            Page {field.sourcePage} • {formatPercent(field.confidencePct)} conf.
                          </span>
                        </div>
                        <div className="font-mono text-sm font-semibold text-slate-900">
                          {field.extractedValue}
                        </div>
                        {field.flaggedIssue && (
                          <div className="flex items-start gap-1.5 text-xs text-amber-800">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                            <span>{field.flaggedIssue}</span>
                          </div>
                        )}
                      </div>

                      <Button
                        size="sm"
                        variant={field.verified ? 'outline' : 'default'}
                        disabled={busyFieldId === field.id}
                        onClick={() =>
                          handleToggleField(activeVerifyJob.id, field.id, !field.verified)
                        }
                        className="shrink-0"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {field.verified ? 'Verified' : 'Verify Field'}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setVerifyingJobId(null)}>
                  Close
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ExcelImportDialog
        open={excelOpen}
        onOpenChange={setExcelOpen}
        suppliers={data.suppliers}
        onImported={refetch}
      />
    </div>
  )
}
