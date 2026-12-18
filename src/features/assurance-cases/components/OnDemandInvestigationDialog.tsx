import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, PackageCheck, Play, Wrench } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { goodsAssuranceApi } from '@/services/goodsAssuranceApi'
import { servicesAssuranceApi } from '@/services/servicesAssuranceApi'
import { RunGoodsEvaluationDialog } from '@/features/goods-assurance/components/RunGoodsEvaluationDialog'
import { RunServiceEvaluationDialog } from '@/features/services-assurance/components/RunServiceEvaluationDialog'
import type { GoodsEvaluationHistoryItem } from '@/types/goodsAssurance'
import type { ServiceEvaluationHistoryItem } from '@/types/servicesAssurance'

interface OnDemandInvestigationDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  initialSupplierId?: string
  initialContractId?: string
  onCompleted?: () => void
}

export function OnDemandInvestigationDialog({
  open,
  onOpenChange,
  initialSupplierId,
  initialContractId,
  onCompleted,
}: OnDemandInvestigationDialogProps) {
  const navigate = useNavigate()
  const { can, requiredRolesFor } = useAuthRole()
  const { notify } = useToast()
  const canEvaluate = can('investigation:run_on_demand')

  const [goodsHistory, setGoodsHistory] = React.useState<GoodsEvaluationHistoryItem[]>([])
  const [servicesHistory, setServicesHistory] = React.useState<ServiceEvaluationHistoryItem[]>([])
  const [goodsDialogOpen, setGoodsDialogOpen] = React.useState(false)
  const [servicesDialogOpen, setServicesDialogOpen] = React.useState(false)

  React.useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    Promise.all([
      goodsAssuranceApi
        .listEvaluations({ limit: 25 }, { signal: controller.signal })
        .then((r) => r.data)
        .catch(() => [] as GoodsEvaluationHistoryItem[]),
      servicesAssuranceApi
        .listEvaluations({ limit: 25 }, { signal: controller.signal })
        .then((r) => r.data.items)
        .catch(() => [] as ServiceEvaluationHistoryItem[]),
    ]).then(([gItems, sItems]) => {
      setGoodsHistory(gItems)
      setServicesHistory(sItems)
    })
    return () => controller.abort()
  }, [open])

  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Play className="h-4 w-4 text-blue-700" />
              On-Demand Assurance Evaluation
            </DialogTitle>
            <DialogDescription>
              Launch a deterministic PostgreSQL-backed Goods or Services evaluation using verified canonical source records.
            </DialogDescription>
          </DialogHeader>

          {!canEvaluate && (
            <PermissionNotice
              actionLabel="execute on-demand assurance evaluations"
              requiredRoles={requiredRolesFor('investigation:run_on_demand')}
            />
          )}

          {(initialSupplierId || initialContractId) && (
            <div className="rounded-md border border-blue-200 bg-blue-50/70 px-3 py-2 text-xs text-blue-900">
              Scoped context:{' '}
              {initialSupplierId && <span className="font-mono">supplier:{initialSupplierId.slice(0, 8)}</span>}
              {initialSupplierId && initialContractId && ' • '}
              {initialContractId && <span className="font-mono">contract:{initialContractId.slice(0, 8)}</span>}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
              <div className="flex items-center gap-2">
                <PackageCheck className="h-4 w-4 text-blue-700" />
                <div className="text-sm font-semibold text-slate-900">Goods Assurance</div>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Evaluate Purchase Orders, multi-GRN receipts, QMS lots, and Supplier Invoices through the 20 deterministic Goods rules.
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <Button
                  size="sm"
                  disabled={!canEvaluate}
                  onClick={() => {
                    onOpenChange(false)
                    setGoodsDialogOpen(true)
                  }}
                >
                  <Play className="h-3.5 w-3.5" />
                  Run Goods Check
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    onOpenChange(false)
                    navigate('/goods-assurance')
                  }}
                >
                  Open Workbench
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
              <div className="flex items-center gap-2">
                <Wrench className="h-4 w-4 text-blue-700" />
                <div className="text-sm font-semibold text-slate-900">Services Assurance</div>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">
                Evaluate Service Work Orders, Entry Sheets (SES), SLA measurements, and Invoices through the 61 Services rules.
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <Button
                  size="sm"
                  disabled={!canEvaluate}
                  onClick={() => {
                    onOpenChange(false)
                    setServicesDialogOpen(true)
                  }}
                >
                  <Play className="h-3.5 w-3.5" />
                  Run Services Check
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    onOpenChange(false)
                    navigate('/services-assurance')
                  }}
                >
                  Open Workbench
                  <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => onOpenChange(false)}>
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <RunGoodsEvaluationDialog
        open={goodsDialogOpen}
        onOpenChange={setGoodsDialogOpen}
        historyItems={goodsHistory}
        onEvaluated={(result) => {
          notify({
            tone: 'success',
            title: 'Goods Evaluation Completed',
            description: `${result.primaryEvaluation.runCode} (${result.primaryEvaluation.overallOutcome}) persisted in PostgreSQL.`,
          })
          onCompleted?.()
          navigate('/goods-assurance')
        }}
      />

      <RunServiceEvaluationDialog
        open={servicesDialogOpen}
        onOpenChange={setServicesDialogOpen}
        historyItems={servicesHistory}
        onEvaluated={(ev) => {
          notify({
            tone: 'success',
            title: 'Services Evaluation Completed',
            description: `${ev.runCode} (${ev.overallOutcome}) persisted in PostgreSQL.`,
          })
          onCompleted?.()
          navigate('/services-assurance')
        }}
      />
    </>
  )
}
