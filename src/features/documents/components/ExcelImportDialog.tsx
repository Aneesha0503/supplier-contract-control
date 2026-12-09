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
import { MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'
import { SAMPLE_EXCEL_SHEETS } from '@/mocks/enterpriseData'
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
  const [fileName, setFileName] = React.useState('Q4_Manufacturing_Supplier_Ledger.xlsx')
  const [sheetName, setSheetName] = React.useState<string>('Q4_Supplier_Invoices')
  const [supplierId, setSupplierId] = React.useState<string>(suppliers[0]?.id ?? 'sup-001')
  const [contractNumber, setContractNumber] = React.useState('MSA-2024-0142')
  const [plant, setPlant] = React.useState<string>(MANUFACTURING_PLANTS[0])
  const [submitting, setSubmitting] = React.useState(false)

  const sheetData = SAMPLE_EXCEL_SHEETS[sheetName] ?? SAMPLE_EXCEL_SHEETS.Q4_Supplier_Invoices

  const [columnMap, setColumnMap] = React.useState<Record<string, string>>({})

  React.useEffect(() => {
    const defaults: Record<string, string> = {}
    sheetData.columns.forEach((col, i) => {
      defaults[col] = TARGET_FIELDS[i % TARGET_FIELDS.length]
    })
    setColumnMap(defaults)
  }, [sheetData])

  const handleFilePick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) setFileName(file.name)
  }

  const handleImport = async () => {
    setSubmitting(true)
    try {
      const sampleRow = sheetData.previewRows[0] ?? {}
      const res = await enterpriseService.importMappedExcel({
        fileName,
        sheetName,
        supplierId: supplierId || suppliers[0]?.id || 'sup-001',
        contractNumber,
        plant,
        rowCount: sheetData.rowCount,
        columnMappings: sheetData.columns.map((col, idx) => ({
          sourceColumn: col,
          targetField: columnMap[col] ?? TARGET_FIELDS[idx % TARGET_FIELDS.length],
          sampleValue: sampleRow[col] ?? '—',
          required: idx < 4,
        })),
      })
      notify({
        tone: 'success',
        title: `Excel Sheet Mapped & Queued (${res.data.jobCode})`,
        description: `${sheetData.rowCount} rows from "${sheetName}" staged for extracted-cell verification.`,
      })
      onOpenChange(false)
      onImported()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Excel Import Failed',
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
            Select a workbook sheet, map spreadsheet columns to canonical Supplier Contract Control fields, preview normalized rows, and stage for human verification.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <FormField label="Spreadsheet File (.xlsx / .csv)" htmlFor="xlFile">
              <div className="flex gap-2">
                <Input id="xlFile" value={fileName} onChange={(e) => setFileName(e.target.value)} />
                <label className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer shrink-0">
                  <Upload className="h-3.5 w-3.5 text-blue-700" />
                  Browse
                  <input type="file" accept=".xlsx,.csv" onChange={handleFilePick} className="hidden" />
                </label>
              </div>
            </FormField>

            <FormField label="Select Worksheet">
              <Select value={sheetName} onValueChange={setSheetName}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.keys(SAMPLE_EXCEL_SHEETS).map((name) => (
                    <SelectItem key={name} value={name}>
                      {name} ({SAMPLE_EXCEL_SHEETS[name].rowCount} rows)
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>

            <FormField label="Supplier Scope">
              <Select value={supplierId} onValueChange={setSupplierId}>
                <SelectTrigger>
                  <SelectValue />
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

            <FormField label="Plant Scope">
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

          <FormField label="Linked Contract Reference" htmlFor="xlContract">
            <Input
              id="xlContract"
              value={contractNumber}
              onChange={(e) => setContractNumber(e.target.value)}
            />
          </FormField>

          {/* Column Mapping Table */}
          <div className="rounded-md border border-slate-200 overflow-hidden">
            <div className="bg-slate-50 px-3 py-2 border-b border-slate-200 text-xs font-semibold text-slate-700">
              Worksheet Column → Canonical Field Mapping ({sheetData.columns.length} columns detected)
            </div>
            <div className="max-h-52 overflow-y-auto divide-y divide-slate-100">
              {sheetData.columns.map((col) => (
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
                    Sample: {sheetData.previewRows[0]?.[col] ?? '—'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={handleImport} disabled={submitting}>
            {submitting ? 'Mapping & Staging...' : `Validate & Stage ${sheetData.rowCount} Rows`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
