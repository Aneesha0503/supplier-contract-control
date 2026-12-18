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
import { normalizeGoodsAssuranceError } from '@/services/goodsAssuranceApi'
import type { GoodsEvaluationHistoryItem } from '@/types/goodsAssurance'
import {
  dispatchGoodsEvaluation,
  extractKnownGoodsRecordIds,
  isValidUuid,
  type DispatchedGoodsEvaluation,
  type GoodsEvaluationTargetType,
} from '../utils/goodsDisplay'

interface RunGoodsEvaluationDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  historyItems: GoodsEvaluationHistoryItem[]
  onEvaluated: (result: DispatchedGoodsEvaluation) => void
}

const TARGET_LABELS: Record<GoodsEvaluationTargetType, string> = {
  PURCHASE_ORDER: 'Purchase Order',
  INVOICE: 'Supplier Invoice',
  PO_INVOICES: 'Purchase Order (with all linked invoices)',
}

export function RunGoodsEvaluationDialog({
  open,
  onOpenChange,
  historyItems,
  onEvaluated,
}: RunGoodsEvaluationDialogProps) {
  const { can, requiredRolesFor } = useAuthRole()
  const canEvaluate = can('investigation:run_on_demand')

  const [targetType, setTargetType] = React.useState<GoodsEvaluationTargetType>('PURCHASE_ORDER')
  const [recordId, setRecordId] = React.useState('')
  const [forceNewRun, setForceNewRun] = React.useState(false)
  const [isSubmitting, setIsSubmitting] = React.useState(false)
  const [validationError, setValidationError] = React.useState<string | null>(null)
  const [submitError, setSubmitError] = React.useState<string | null>(null)

  const knownOptions = React.useMemo(
    () => extractKnownGoodsRecordIds(historyItems, targetType),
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
      const result = await dispatchGoodsEvaluation(targetType, trimmed, { forceNewRun })
      onEvaluated(result)
      setRecordId('')
      setForceNewRun(false)
      onOpenChange(false)
    } catch (err) {
      const norm = normalizeGoodsAssuranceError(err)
      setSubmitError(`${norm.userMessage} (${norm.code})`)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Run Goods Assurance Evaluation</DialogTitle>
          <DialogDescription>
            Execute the authoritative deterministic FastAPI engine against a canonical Purchase
            Order, Supplier Invoice, or Purchase Order with all linked invoices.
          </DialogDescription>
        </DialogHeader>

        {!canEvaluate ? (
          <PermissionNotice
            actionLabel="run on-demand Goods Assurance evaluations"
            requiredRoles={requiredRolesFor('investigation:run_on_demand')}
          />
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="flex items-start gap-2.5 rounded-md border border-blue-200 bg-blue-50/60 px-3 py-2.5 text-xs text-blue-900">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
              <p>
                Canonical Purchase Order and Supplier Invoice listing APIs are not yet exposed on
                the backend. Enter a canonical record UUID directly or pick a previously evaluated
                ID below.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="goods-eval-target">Evaluation Scope</Label>
              <Select
                value={targetType}
                onValueChange={(v) => {
                  setTargetType(v as GoodsEvaluationTargetType)
                  setValidationError(null)
                  setSubmitError(null)
                }}
              >
                <SelectTrigger id="goods-eval-target">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="PURCHASE_ORDER">Purchase Order</SelectItem>
                  <SelectItem value="INVOICE">Supplier Invoice</SelectItem>
                  <SelectItem value="PO_INVOICES">Purchase Order + All Linked Invoices</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {knownOptions.length > 0 && (
              <div className="space-y-1.5">
                <Label htmlFor="goods-eval-quickpick">Quick-pick from Evaluation History</Label>
                <Select
                  value=""
                  onValueChange={(id) => {
                    if (id) {
                      setRecordId(id)
                      setValidationError(null)
                      setSubmitError(null)
                    }
                  }}
                >
                  <SelectTrigger id="goods-eval-quickpick">
                    <SelectValue placeholder="Select a previously evaluated UUID..." />
                  </SelectTrigger>
                  <SelectContent>
                    {knownOptions.map((opt) => (
                      <SelectItem key={opt.id} value={opt.id}>
                        <span className="font-mono text-xs">{opt.label}</span>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="goods-eval-uuid">
                {targetType === 'INVOICE' ? 'Supplier Invoice UUID' : 'Purchase Order UUID'}
              </Label>
              <Input
                id="goods-eval-uuid"
                value={recordId}
                onChange={(e) => {
                  setRecordId(e.target.value)
                  if (validationError) setValidationError(null)
                  if (submitError) setSubmitError(null)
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

            <label className="flex items-start gap-2 rounded-md border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={forceNewRun}
                onChange={(e) => setForceNewRun(e.target.checked)}
                disabled={isSubmitting}
                className="mt-0.5 rounded border-slate-300"
              />
              <span>
                <span className="font-medium text-slate-900">Force new evaluation run</span> — bypass
                fingerprint deduplication and persist a fresh snapshot even if evidence is unchanged.
              </span>
            </label>

            {submitError && (
              <div
                className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800"
                role="alert"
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
                    Evaluating...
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
