import * as React from 'react'
import { AlertCircle, Info, Loader2, Play } from 'lucide-react'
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
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { normalizeServicesAssuranceError } from '@/services/servicesAssuranceApi'
import type {
  ServiceEvaluationHistoryItem,
  ServiceEvaluationResponse,
} from '@/types/servicesAssurance'
import {
  dispatchServiceEvaluation,
  extractKnownRecordIds,
  isValidUuid,
  type EvaluationTargetType,
} from '../utils/decimalDisplay'

interface RunServiceEvaluationDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  historyItems: ServiceEvaluationHistoryItem[]
  onEvaluated: (evaluation: ServiceEvaluationResponse) => void
}

const TARGET_LABELS: Record<EvaluationTargetType, string> = {
  WORK_ORDER: 'Service Work Order',
  ENTRY_SHEET: 'Service Entry Sheet (SES)',
  INVOICE: 'Service / Mixed Invoice',
}

export function RunServiceEvaluationDialog({
  open,
  onOpenChange,
  historyItems,
  onEvaluated,
}: RunServiceEvaluationDialogProps) {
  const { can, requiredRolesFor } = useAuthRole()
  const canEvaluate = can('investigation:run_on_demand')

  const [targetType, setTargetType] = React.useState<EvaluationTargetType>('WORK_ORDER')
  const [recordId, setRecordId] = React.useState('')
  const [forceNewRun, setForceNewRun] = React.useState(false)
  const [isSubmitting, setIsSubmitting] = React.useState(false)
  const [validationError, setValidationError] = React.useState<string | null>(null)
  const [submitError, setSubmitError] = React.useState<string | null>(null)

  const knownOptions = React.useMemo(
    () => extractKnownRecordIds(historyItems, targetType),
    [historyItems, targetType]
  )

  const handleClose = (nextOpen: boolean) => {
    if (isSubmitting) return
    if (!nextOpen) {
      setValidationError(null)
      setSubmitError(null)
    }
    onOpenChange(nextOpen)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!canEvaluate || isSubmitting) return

    const trimmed = recordId.trim()
    if (!trimmed) {
      setValidationError(`Enter a ${TARGET_LABELS[targetType]} UUID to evaluate.`)
      return
    }
    if (!isValidUuid(trimmed)) {
      setValidationError(
        'Invalid UUID format. Expected 36-character canonical identifier (e.g. 550e8400-e29b-41d4-a716-446655440000).'
      )
      return
    }

    setValidationError(null)
    setSubmitError(null)
    setIsSubmitting(true)

    try {
      const res = await dispatchServiceEvaluation(targetType, trimmed, {
        forceNewRun,
      })
      onEvaluated(res.data)
      setRecordId('')
      setForceNewRun(false)
      onOpenChange(false)
    } catch (err) {
      const norm = normalizeServicesAssuranceError(err)
      setSubmitError(`${norm.userMessage} (${norm.code})`)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Run Services Assurance Evaluation</DialogTitle>
          <DialogDescription>
            Execute the authoritative deterministic FastAPI engine against a canonical Work Order,
            Service Entry Sheet, or Invoice.
          </DialogDescription>
        </DialogHeader>

        {!canEvaluate ? (
          <PermissionNotice
            actionLabel="run on-demand Services Assurance evaluations"
            requiredRoles={requiredRolesFor('investigation:run_on_demand')}
          />
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="flex items-start gap-2.5 rounded-md border border-blue-200 bg-blue-50/60 px-3 py-2.5 text-xs text-blue-900">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
              <p>
                Canonical Work Order, Entry Sheet, and Service Invoice listing APIs are not yet
                exposed on the backend. Enter a canonical record UUID directly or pick a previously
                evaluated ID below.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="svc-eval-target">Target Record Type</Label>
              <Select
                value={targetType}
                onValueChange={(v) => {
                  setTargetType(v as EvaluationTargetType)
                  setValidationError(null)
                  setSubmitError(null)
                }}
              >
                <SelectTrigger id="svc-eval-target">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="WORK_ORDER">Service Work Order</SelectItem>
                  <SelectItem value="ENTRY_SHEET">Service Entry Sheet (SES)</SelectItem>
                  <SelectItem value="INVOICE">Service / Mixed Invoice</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="svc-eval-uuid">{TARGET_LABELS[targetType]} UUID</Label>
              <Input
                id="svc-eval-uuid"
                value={recordId}
                onChange={(e) => {
                  setRecordId(e.target.value)
                  if (validationError) setValidationError(null)
                }}
                placeholder="550e8400-e29b-41d4-a716-446655440000"
                className="font-mono text-xs"
                autoComplete="off"
                disabled={isSubmitting}
              />
              {validationError && (
                <p className="text-xs text-red-700" role="alert">
                  {validationError}
                </p>
              )}
            </div>

            {knownOptions.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-[11px] font-medium text-slate-500">
                  Recent {TARGET_LABELS[targetType]} IDs from evaluation history:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {knownOptions.slice(0, 6).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      disabled={isSubmitting}
                      onClick={() => {
                        setRecordId(opt.id)
                        setValidationError(null)
                      }}
                      className="rounded border border-slate-200 bg-slate-50 px-2 py-1 font-mono text-[11px] text-slate-700 hover:border-blue-300 hover:bg-blue-50 disabled:opacity-50"
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <label className="flex items-start gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={forceNewRun}
                onChange={(e) => setForceNewRun(e.target.checked)}
                disabled={isSubmitting}
                className="mt-0.5 rounded border-slate-300"
              />
              <span>
                Force new evaluation run (otherwise unchanged evidence & rule version reuse the
                existing persisted run)
              </span>
            </label>

            {submitError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                <span>{submitError}</span>
              </div>
            )}

            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => handleClose(false)}
                disabled={isSubmitting}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={isSubmitting}>
                {isSubmitting ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Evaluating…
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" />
                    Run Evaluation
                  </>
                )}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
