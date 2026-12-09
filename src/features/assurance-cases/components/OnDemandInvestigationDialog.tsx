import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  Briefcase,
  CheckCircle2,
  Clock,
  FileUp,
  Info,
  Play,
  X,
} from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Badge } from '@/components/ui/badge'
import { FormField } from '@/components/shared/FormField'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { PendingProcessingBanner, PermissionNotice } from '@/components/shared/AsyncStates'
import { ConfirmActionDialog } from '@/components/shared/ConfirmActionDialog'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { supplierService } from '@/services/supplierService'
import { contractService } from '@/services/contractService'
import { assuranceService } from '@/services/assuranceService'
import { assuranceEngineService } from '@/services/assuranceEngineService'
import { formatCurrency } from '@/domain/formatters'
import type { Supplier } from '@/types/supplier'
import type { Contract } from '@/types/contract'
import type { GoodsReceiptRecord, MaintenanceWorkOrder } from '@/types/assurance'
import type { AssuranceEngineRun, BusinessModuleType } from '@/types/engine'

interface OnDemandInvestigationDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  initialSupplierId?: string
  initialContractId?: string
  onCompleted?: (run: AssuranceEngineRun) => void
}

export function OnDemandInvestigationDialog({
  open,
  onOpenChange,
  initialSupplierId,
  initialContractId,
  onCompleted,
}: OnDemandInvestigationDialogProps) {
  const navigate = useNavigate()
  const { user, can, requiredRolesFor } = useAuthRole()
  const { notify } = useToast()

  const [step, setStep] = React.useState<1 | 2 | 3>(1)
  const [suppliers, setSuppliers] = React.useState<Supplier[]>([])
  const [contracts, setContracts] = React.useState<Contract[]>([])
  const [goods, setGoods] = React.useState<GoodsReceiptRecord[]>([])
  const [workOrders, setWorkOrders] = React.useState<MaintenanceWorkOrder[]>([])

  const [supplierId, setSupplierId] = React.useState(initialSupplierId ?? '')
  const [contractId, setContractId] = React.useState(initialContractId ?? '')
  const [businessModule, setBusinessModule] = React.useState<BusinessModuleType>('Goods Assurance')
  const [periodStart, setPeriodStart] = React.useState('2026-11-01')
  const [periodEnd, setPeriodEnd] = React.useState('2026-12-09')
  const [selectedTxnRefs, setSelectedTxnRefs] = React.useState<string[]>([])
  const [uploadedFiles, setUploadedFiles] = React.useState<string[]>([])
  const [notes, setNotes] = React.useState('')
  const [validationError, setValidationError] = React.useState<string | null>(null)
  const [isRunning, setIsRunning] = React.useState(false)
  const [runResult, setRunResult] = React.useState<AssuranceEngineRun | null>(null)
  const [confirmOpenCase, setConfirmOpenCase] = React.useState(false)
  const [openingCase, setOpeningCase] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    Promise.all([
      supplierService.list({}, controller.signal),
      contractService.list({}, controller.signal),
      assuranceService.getGoodsAssurance(controller.signal),
      assuranceService.getServicesAssurance(controller.signal),
    ])
      .then(([sRes, cRes, gRes, wRes]) => {
        setSuppliers(sRes.data)
        setContracts(cRes.data)
        setGoods(gRes.data.records)
        setWorkOrders(wRes.data.records)
        if (initialSupplierId) setSupplierId(initialSupplierId)
        if (initialContractId) setContractId(initialContractId)
      })
      .catch(() => {})
    return () => controller.abort()
  }, [open, initialSupplierId, initialContractId])

  const filteredContracts = React.useMemo(
    () => contracts.filter((c) => !supplierId || c.supplierId === supplierId),
    [contracts, supplierId]
  )

  const connectedRecords = React.useMemo(() => {
    if (!contractId) return []
    const gItems = goods
      .filter((g) => g.contractId === contractId)
      .map((g) => ({
        ref: g.grnNumber,
        secondary: `${g.poNumber} / ${g.invoiceNumber}`,
        label: `${g.materialSku} — ${formatCurrency(g.invoiceTotalUsd)}`,
        status: g.matchStatus,
        kind: 'Goods Receipt / Invoice',
      }))
    const wItems = workOrders
      .filter((w) => w.contractId === contractId)
      .map((w) => ({
        ref: w.workOrderNumber,
        secondary: `${w.assetTag} / ${w.invoiceNumber}`,
        label: `${w.serviceScope.slice(0, 48)}... (${formatCurrency(w.billedTotalUsd)})`,
        status: w.status,
        kind: 'Maintenance Work Order',
      }))
    return [...gItems, ...wItems]
  }, [contractId, goods, workOrders])

  const resetWizard = () => {
    setStep(1)
    setSelectedTxnRefs([])
    setUploadedFiles([])
    setNotes('')
    setValidationError(null)
    setRunResult(null)
  }

  const handleClose = (nextOpen: boolean) => {
    if (!nextOpen) resetWizard()
    onOpenChange(nextOpen)
  }

  const goToStep2 = () => {
    setValidationError(null)
    if (!supplierId) {
      setValidationError('Select a supplier to scope the investigation.')
      return
    }
    if (!contractId) {
      setValidationError('Select a governing contract for this supplier.')
      return
    }
    if (!periodStart || !periodEnd || new Date(periodEnd) < new Date(periodStart)) {
      setValidationError('Period end date must be on or after the start date.')
      return
    }
    setStep(2)
  }

  const handleFilePick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files
    if (!files || files.length === 0) return
    const names = Array.from(files).map((f) => f.name)
    setUploadedFiles((prev) => Array.from(new Set([...prev, ...names])))
    e.target.value = ''
  }

  const toggleTxn = (ref: string) => {
    setSelectedTxnRefs((prev) =>
      prev.includes(ref) ? prev.filter((r) => r !== ref) : [...prev, ref]
    )
  }

  const handleRunEngine = async () => {
    setValidationError(null)
    setIsRunning(true)
    setStep(3)
    try {
      const res = await assuranceEngineService.executeOnDemandInvestigation({
        supplierId,
        contractId,
        businessModule,
        periodStart,
        periodEnd,
        selectedTransactionRefs: selectedTxnRefs,
        uploadedFileNames: uploadedFiles,
        initiatedBy: user.name,
        investigationNotes: notes || undefined,
      })
      setRunResult(res.data)
      notify({
        tone: res.data.outcome === 'POTENTIAL_EXCEPTION' ? 'info' : 'success',
        title: `Assurance Engine Complete (${res.data.outcome})`,
        description: `${res.data.runCode} evaluated via ${res.meta.source}.`,
      })
      onCompleted?.(res.data)
    } catch (err) {
      setStep(2)
      setValidationError(err instanceof Error ? err.message : 'Unable to run assurance check')
    } finally {
      setIsRunning(false)
    }
  }

  const handleOpenCaseFromRun = async () => {
    if (!runResult) return
    setOpeningCase(true)
    try {
      const res = await assuranceEngineService.openCaseFromRun(runResult.id, user.name)
      setConfirmOpenCase(false)
      handleClose(false)
      notify({
        tone: 'success',
        title: 'Supplier Assurance Case Opened',
        description: `Routed ${runResult.runCode} to ${res.data.caseNumber}.`,
      })
      navigate(`/assurance-cases/${res.data.id}`)
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Unable to Open Case',
        description: err instanceof Error ? err.message : 'Unexpected error',
      })
    } finally {
      setOpeningCase(false)
    }
  }

  const allowed = can('investigation:run_on_demand')

  return (
    <>
      <Dialog open={open} onOpenChange={handleClose}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <div className="flex items-center gap-2 mb-1">
              <Badge variant="navy">Entry Point B</Badge>
              <span className="text-xs font-medium text-slate-500">
                Step {step} of 3 — Converges into Common Assurance Engine
              </span>
            </div>
            <DialogTitle>On-Demand Supplier Assurance Investigation</DialogTitle>
            <DialogDescription>
              Combine connected enterprise records with uploaded supporting documents and execute the exact same deterministic assurance rules used by Continuous Monitoring.
            </DialogDescription>
          </DialogHeader>

          {!allowed ? (
            <PermissionNotice
              actionLabel="initiate an On-Demand Investigation"
              requiredRoles={requiredRolesFor('investigation:run_on_demand')}
            />
          ) : (
            <div className="space-y-4">
              {/* Stepper Indicator */}
              <div className="grid grid-cols-3 gap-2">
                {[
                  { num: 1, label: '1. Scope & Contract' },
                  { num: 2, label: '2. Records & Uploads' },
                  { num: 3, label: '3. Engine Decision' },
                ].map((s) => (
                  <div
                    key={s.num}
                    className={`rounded border px-3 py-1.5 text-xs font-medium ${
                      step === s.num
                        ? 'border-blue-600 bg-blue-50 text-blue-800'
                        : step > s.num
                          ? 'border-emerald-200 bg-emerald-50/50 text-emerald-800'
                          : 'border-slate-200 bg-slate-50 text-slate-500'
                    }`}
                  >
                    {s.label}
                  </div>
                ))}
              </div>

              {validationError && (
                <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700" role="alert">
                  {validationError}
                </div>
              )}

              {/* STEP 1 */}
              {step === 1 && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <FormField label="Supplier" required>
                    <Select
                      value={supplierId}
                      onValueChange={(v) => {
                        setSupplierId(v)
                        setContractId('')
                        setSelectedTxnRefs([])
                      }}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Select supplier entity" />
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

                  <FormField label="Governing Contract" required>
                    <Select
                      value={contractId}
                      onValueChange={(v) => {
                        setContractId(v)
                        setSelectedTxnRefs([])
                      }}
                      disabled={!supplierId}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder={supplierId ? 'Select contract' : 'Select supplier first'} />
                      </SelectTrigger>
                      <SelectContent>
                        {filteredContracts.map((c) => (
                          <SelectItem key={c.id} value={c.id}>
                            {c.contractNumber} — {c.title}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </FormField>

                  <FormField label="Business Module" required className="sm:col-span-2">
                    <Select
                      value={businessModule}
                      onValueChange={(v) => setBusinessModule(v as BusinessModuleType)}
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Goods Assurance">Goods Supplier Compliance & Assurance</SelectItem>
                        <SelectItem value="Services Assurance">Services Supplier Compliance & Assurance</SelectItem>
                        <SelectItem value="Obligations & Recovery">Supplier Obligation & Recovery</SelectItem>
                      </SelectContent>
                    </Select>
                  </FormField>

                  <FormField label="Audit Period Start" htmlFor="odStart" required>
                    <Input
                      id="odStart"
                      type="date"
                      value={periodStart}
                      onChange={(e) => setPeriodStart(e.target.value)}
                    />
                  </FormField>

                  <FormField label="Audit Period End" htmlFor="odEnd" required>
                    <Input
                      id="odEnd"
                      type="date"
                      value={periodEnd}
                      onChange={(e) => setPeriodEnd(e.target.value)}
                    />
                  </FormField>
                </div>
              )}

              {/* STEP 2 */}
              {step === 2 && (
                <div className="space-y-4">
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-slate-900">
                      Connected Enterprise Transactions ({connectedRecords.length} found for contract)
                    </div>
                    {connectedRecords.length === 0 ? (
                      <div className="rounded-md border border-dashed border-slate-300 bg-slate-50 p-3 text-xs text-slate-500">
                        No synced ERP/WMS/CMMS transactions matched this contract in mock mode. Upload supporting documents below or run the check to test the <code>INCOMPLETE_PENDING</code> outcome.
                      </div>
                    ) : (
                      <div className="max-h-44 overflow-y-auto space-y-1.5 rounded-md border border-slate-200 p-2 bg-slate-50/50">
                        {connectedRecords.map((rec) => {
                          const checked = selectedTxnRefs.includes(rec.ref)
                          return (
                            <label
                              key={rec.ref}
                              className="flex items-start justify-between gap-2 rounded border border-slate-200 bg-white px-3 py-2 text-xs cursor-pointer hover:bg-slate-50"
                            >
                              <div className="flex items-start gap-2 min-w-0">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() => toggleTxn(rec.ref)}
                                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-blue-700"
                                />
                                <div className="min-w-0">
                                  <div className="font-mono font-semibold text-slate-900">
                                    {rec.ref}{' '}
                                    <span className="font-normal text-slate-500">({rec.secondary})</span>
                                  </div>
                                  <div className="text-slate-600 truncate">{rec.label}</div>
                                </div>
                              </div>
                              <StatusBadge status={rec.status} />
                            </label>
                          )
                        })}
                      </div>
                    )}
                    <p className="text-[11px] text-slate-500">
                      Leave all unchecked to evaluate every connected transaction in the date window, or select specific records.
                    </p>
                  </div>

                  <div className="space-y-2 border-t border-slate-100 pt-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-slate-900">
                        Upload Additional Supporting Documents
                      </span>
                      <label className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer">
                        <FileUp className="h-3.5 w-3.5 text-blue-700" />
                        Select Files
                        <input
                          type="file"
                          multiple
                          accept=".pdf,.xlsx,.csv,.docx,.zip"
                          onChange={handleFilePick}
                          className="hidden"
                        />
                      </label>
                    </div>
                    {uploadedFiles.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {uploadedFiles.map((name) => (
                          <span
                            key={name}
                            className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2 py-0.5 font-mono text-[11px] text-blue-800"
                          >
                            {name}
                            <button
                              type="button"
                              onClick={() => setUploadedFiles((prev) => prev.filter((f) => f !== name))}
                              className="hover:text-red-700 cursor-pointer"
                            >
                              <X className="h-3 w-3" />
                            </button>
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="flex items-start gap-2 rounded bg-slate-50 border border-slate-200 px-2.5 py-2 text-[11px] text-slate-600">
                      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                      <span>
                        In Mock Mode, selected file names stage locally; connecting FastAPI Live Mode streams file bytes to object storage + Docling/OCR extraction.
                      </span>
                    </div>
                  </div>

                  <FormField label="Auditor Scope Notes" htmlFor="odNotes">
                    <Textarea
                      id="odNotes"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="Optional focus area (e.g., verify Q4 alloy surcharge cap or Saturday OT timesheets)..."
                    />
                  </FormField>
                </div>
              )}

              {/* STEP 3 */}
              {step === 3 && (
                <div className="space-y-4">
                  {isRunning ? (
                    <PendingProcessingBanner
                      title="Executing Common Assurance Engine..."
                      description="Normalizing selected transactions, checking verified contractual obligations, and computing deterministic compliance outcomes."
                    />
                  ) : runResult ? (
                    <div className="space-y-4">
                      <div
                        className={`rounded-lg border p-4 space-y-2.5 ${
                          runResult.outcome === 'POTENTIAL_EXCEPTION'
                            ? 'border-red-200 bg-red-50/40'
                            : runResult.outcome === 'INCOMPLETE_PENDING'
                              ? 'border-amber-200 bg-amber-50/40'
                              : 'border-emerald-200 bg-emerald-50/40'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            {runResult.outcome === 'POTENTIAL_EXCEPTION' ? (
                              <AlertTriangle className="h-4.5 w-4.5 text-red-600" />
                            ) : runResult.outcome === 'INCOMPLETE_PENDING' ? (
                              <Clock className="h-4.5 w-4.5 text-amber-600" />
                            ) : (
                              <CheckCircle2 className="h-4.5 w-4.5 text-emerald-600" />
                            )}
                            <span className="font-mono text-xs font-semibold text-slate-900">
                              {runResult.runCode}
                            </span>
                            <StatusBadge status={runResult.outcome} />
                          </div>
                          <span className="text-sm font-bold text-slate-900 tabular-nums">
                            Exposure: {formatCurrency(runResult.calculatedExposureUsd)}
                          </span>
                        </div>
                        <p className="text-xs text-slate-800 leading-relaxed">{runResult.summary}</p>
                        <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px] text-slate-600">
                          <span>Rules executed:</span>
                          {runResult.rulesExecuted.map((rule) => (
                            <span
                              key={rule}
                              className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px]"
                            >
                              {rule}
                            </span>
                          ))}
                        </div>
                      </div>

                      {runResult.missingEvidenceNotes.length > 0 && (
                        <div className="rounded-md border border-amber-200 bg-amber-50/50 p-3 text-xs text-amber-900 space-y-1">
                          <div className="font-semibold">Missing / Pending Evidence Notes</div>
                          <ul className="list-disc pl-4 space-y-0.5">
                            {runResult.missingEvidenceNotes.map((note) => (
                              <li key={note}>{note}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  ) : null}
                </div>
              )}
            </div>
          )}

          <DialogFooter>
            {step === 1 && (
              <>
                <Button variant="outline" onClick={() => handleClose(false)}>
                  Cancel
                </Button>
                <Button onClick={goToStep2} disabled={!allowed}>
                  Next: Select Records & Upload
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </>
            )}

            {step === 2 && (
              <>
                <Button variant="outline" onClick={() => setStep(1)}>
                  Back
                </Button>
                <Button onClick={handleRunEngine} disabled={isRunning}>
                  <Play className="h-3.5 w-3.5" />
                  Run Common Assurance Engine
                </Button>
              </>
            )}

            {step === 3 && !isRunning && runResult && (
              <>
                <Button variant="outline" onClick={() => handleClose(false)}>
                  Done
                </Button>
                {runResult.outcome === 'POTENTIAL_EXCEPTION' && (
                  <Button
                    onClick={() => {
                      if (runResult.linkedCaseId) {
                        const target = runResult.linkedCaseId
                        handleClose(false)
                        navigate(`/assurance-cases/${target}`)
                      } else {
                        setConfirmOpenCase(true)
                      }
                    }}
                  >
                    <Briefcase className="h-3.5 w-3.5" />
                    {runResult.linkedCaseNumber
                      ? `Open Linked Case (${runResult.linkedCaseNumber})`
                      : 'Open Supplier Assurance Case'}
                  </Button>
                )}
              </>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={confirmOpenCase}
        onOpenChange={setConfirmOpenCase}
        title="Open Persistent Supplier Assurance Case?"
        description="This escalates the potential exception into the governed Supplier Assurance Case lifecycle for investigation, approval, and recovery tracking."
        consequenceNote="Opening a case logs an immutable audit event and assigns investigation ownership. Potential exceptions are not confirmed non-compliance until evidence is verified."
        confirmLabel="Create Assurance Case"
        isLoading={openingCase}
        onConfirm={handleOpenCaseFromRun}
      />
    </>
  )
}
