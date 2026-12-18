import * as React from 'react'
import { ArrowRight, FileSpreadsheet, Upload } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { FormField } from '@/components/shared/FormField'
import { useToast } from '@/components/shared/ToastProvider'
import { enterpriseService } from '@/services/enterpriseService'
import type { Supplier } from '@/types/supplier'

const TARGET_FIELDS = [
  'supplier.code',
  'contract.contractNumber',
  'transaction.poNumber',
  'transaction.grnNumber',
  'transaction.invoiceNumber',
  'transaction.materialSku',
  'transaction.quantity',
  'transaction.unitPriceUsd',
  'transaction.totalAmountUsd',
  'transaction.plantCode',
  'transaction.qaRef',
]

interface ParsedSheet {
  columns: string[]
  previewRow: Record<string, string>
  rowCount: number
}

interface ExcelImportDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  suppliers: Supplier[]
  onImported: () => void
}

export function ExcelImportDialog({
  open,
  onOpenChange,
  suppliers,
  onImported,
}: ExcelImportDialogProps) {
  const { notify } = useToast()
  const [fileName, setFileName] = React.useState('')
  const [sheetName, setSheetName] = React.useState('Sheet1')
  const [supplierId, setSupplierId] = React.useState<string>(suppliers[0]?.id ?? '')
  const [contractNumber, setContractNumber] = React.useState('')
  const [plant, setPlant] = React.useState('')
  const [parsed, setParsed] = React.useState<ParsedSheet | null>(null)
  const [columnMap, setColumnMap] = React.useState<Record<string, string>>({})
  const [submitting, setSubmitting] = React.useState(false)

  const availablePlants = React.useMemo(() => {
    const set = new Set<string>()
    suppliers.forEach((s) => s.plantsServed.forEach((p) => set.add(p)))
    return Array.from(set).sort()
  }, [suppliers])

  React.useEffect(() => {
    if (!supplierId && suppliers[0]?.id) setSupplierId(suppliers[0].id)
    if (!plant && availablePlants[0]) setPlant(availablePlants[0])
  }, [suppliers, supplierId, availablePlants, plant])

  const handleFilePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setFileName(file.name)
    if (file.name.toLowerCase().endsWith('.csv')) {
      const text = await file.text()
      const lines = text
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean)
      if (lines.length >= 1) {
        const columns = lines[0].split(',').map((c) => c.trim().replace(/^"|"$/g, ''))
        const firstDataCols =
          lines.length >= 2 ? lines[1].split(',').map((c) => c.trim().replace(/^"|"$/g, '')) : []
        const previewRow: Record<string, string> = {}
        const defaults: Record<string, string> = {}
        columns.forEach((col, i) => {
          previewRow[col] = firstDataCols[i] ?? '—'
          defaults[col] = TARGET_FIELDS[i % TARGET_FIELDS.length]
        })
        setParsed({
          columns,
          previewRow,
          rowCount: Math.max(0, lines.length - 1),
        })
        setColumnMap(defaults)
        return
      }
    }
    setParsed({ columns: [], previewRow: {}, rowCount: 0 })
    setColumnMap({})
  }

  const handleImport = async () => {
    if (!fileName || !supplierId) return
    setSubmitting(true)
    try {
      const cols = parsed?.columns ?? []
      const res = await enterpriseService.importMappedExcel({
        fileName,
        sheetName: sheetName || 'Sheet1',
        supplierId,
        contractNumber,
        plant,
        rowCount: parsed?.rowCount ?? 0,
        columnMappings: cols.map((col, idx) => ({
          sourceColumn: col,
          targetField: columnMap[col] ?? TARGET_FIELDS[idx % TARGET_FIELDS.length],
          sampleValue: parsed?.previewRow[col] ?? '—',
          required: idx < 4,
        })),
      })
      notify({
        tone: 'success',
        title: `Workbook Queued (${res.data.jobCode})`,
        description: `${parsed?.rowCount ?? 0} rows from "${fileName}" staged for verification.`,
      })
      onOpenChange(false)
      onImported()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Import Failed',
        description: err instanceof Error ? err.message : 'Unable to import workbook.',
      })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <FileSpreadsheet className="h-4.5 w-4.5 text-emerald-700" />
            Excel / CSV Sheet & Column Mapping Import
          </DialogTitle>
          <DialogDescription>
            Upload a real `.csv` or `.xlsx` workbook, map detected columns to canonical SCC fields, and submit to the FastAPI ingestion pipeline.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <FormField label="Spreadsheet File (.csv / .xlsx)" htmlFor="xlFile">
              <div className="flex gap-2">
                <Input
                  id="xlFile"
                  placeholder="Choose a CSV or XLSX file..."
                  value={fileName}
                  onChange={(e) => setFileName(e.target.value)}
                />
                <label className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer shrink-0">
                  <Upload className="h-3.5 w-3.5 text-blue-700" />
                  Browse
                  <input type="file" accept=".csv,.xlsx" onChange={handleFilePick} className="hidden" />
                </label>
              </div>
            </FormField>

            <FormField label="Worksheet Name" htmlFor="xlSheet">
              <Input
                id="xlSheet"
                value={sheetName}
                onChange={(e) => setSheetName(e.target.value)}
                placeholder="e.g. Sheet1"
              />
            </FormField>

            <FormField label="Supplier Scope">
              <Select value={supplierId} onValueChange={setSupplierId}>
                <SelectTrigger>
                  <SelectValue placeholder="Select supplier" />
                </SelectTrigger>
                <SelectContent>
                  {suppliers.map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.legalName} ({s.code})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>

            <FormField label="Plant Scope" htmlFor="xlPlant">
              {availablePlants.length > 0 ? (
                <Select value={plant} onValueChange={setPlant}>
                  <SelectTrigger>
                    <SelectValue placeholder="Select plant" />
                  </SelectTrigger>
                  <SelectContent>
                    {availablePlants.map((p) => (
                      <SelectItem key={p} value={p}>
                        {p}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : (
                <Input
                  id="xlPlant"
                  value={plant}
                  onChange={(e) => setPlant(e.target.value)}
                  placeholder="Enter plant name"
                />
              )}
            </FormField>
          </div>

          <FormField label="Linked Contract Reference" htmlFor="xlContract">
            <Input
              id="xlContract"
              value={contractNumber}
              onChange={(e) => setContractNumber(e.target.value)}
              placeholder="e.g. MSA-2026-0041"
            />
          </FormField>

          {parsed && parsed.columns.length > 0 ? (
            <div className="rounded-md border border-slate-200 overflow-hidden">
              <div className="bg-slate-50 px-3 py-2 border-b border-slate-200 text-xs font-semibold text-slate-700">
                Detected Columns → Canonical Field Mapping ({parsed.columns.length} columns • {parsed.rowCount} rows)
              </div>
              <div className="max-h-52 overflow-y-auto divide-y divide-slate-100">
                {parsed.columns.map((col) => (
                  <div
                    key={col}
                    className="grid grid-cols-[1fr_auto_1fr_1fr] items-center gap-2 px-3 py-2 text-xs"
                  >
                    <span className="font-mono font-semibold text-slate-900 truncate">{col}</span>
                    <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
                    <Select
                      value={columnMap[col] ?? TARGET_FIELDS[0]}
                      onValueChange={(v) => setColumnMap((prev) => ({ ...prev, [col]: v }))}
                    >
                      <SelectTrigger className="h-7.5 text-xs font-mono">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {TARGET_FIELDS.map((tf) => (
                          <SelectItem key={tf} value={tf}>
                            {tf}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <span className="font-mono text-[11px] text-slate-500 truncate">
                      Row 1: {parsed.previewRow[col] ?? '—'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="rounded-md border border-dashed border-slate-300 bg-slate-50/70 px-4 py-6 text-center text-xs text-slate-500">
              Select a `.csv` file above to inspect column headers and map fields before importing.
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={handleImport} disabled={submitting || !fileName || !supplierId}>
            {submitting ? 'Mapping & Staging...' : 'Validate & Stage Workbook'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
