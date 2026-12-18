import * as React from 'react'
import { Lock, ShieldCheck } from 'lucide-react'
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
import { FormField } from '@/components/shared/FormField'
import { useToast } from '@/components/shared/ToastProvider'
import { supplierService } from '@/services/supplierService'
import { ApiError } from '@/types/api'
import type { RiskLevel, Supplier, SupplierTier } from '@/types/supplier'

const TIERS: SupplierTier[] = ['Strategic', 'Preferred', 'Approved', 'Under Watch']
const RISK_LEVELS: RiskLevel[] = ['Low', 'Medium', 'High', 'Critical']

interface EditSupplierGovernanceDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  supplier: Supplier
  onSaved: (updated: Supplier) => void
}

export function EditSupplierGovernanceDialog({
  open,
  onOpenChange,
  supplier,
  onSaved,
}: EditSupplierGovernanceDialogProps) {
  const { notify } = useToast()
  const [tier, setTier] = React.useState<string>(supplier.tier)
  const [riskLevel, setRiskLevel] = React.useState<string>(supplier.riskLevel)
  const [category, setCategory] = React.useState<string>(supplier.category)
  const [accountOwner, setAccountOwner] = React.useState<string>(supplier.accountOwner)
  const [monitoringEnabled, setMonitoringEnabled] = React.useState<boolean>(
    supplier.monitoringEnabled ?? true
  )
  const [notes, setNotes] = React.useState<string>(supplier.notes ?? '')
  const [saving, setSaving] = React.useState(false)
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (open) {
      setTier(supplier.tier)
      setRiskLevel(supplier.riskLevel)
      setCategory(supplier.category)
      setAccountOwner(supplier.accountOwner)
      setMonitoringEnabled(supplier.monitoringEnabled ?? true)
      setNotes(supplier.notes ?? '')
      setErrorMsg(null)
    }
  }, [open, supplier])

  const isSourceOwned =
    supplier.recordOrigin === 'INTEGRATED' || Boolean(supplier.sourceSystemId)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setErrorMsg(null)
    try {
      const res = await supplierService.updateGovernance(supplier.id, {
        tier,
        riskLevel,
        category,
        accountOwner,
        monitoringEnabled,
        notes,
      })
      notify({
        tone: 'success',
        title: 'Governance Profile Updated',
        description: `SCC governance attributes saved for ${res.data.legalName}.`,
      })
      onOpenChange(false)
      onSaved(res.data)
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `${err.message} (${err.code})`
          : err instanceof Error
            ? err.message
            : 'Unable to update governance profile.'
      setErrorMsg(msg)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !saving && onOpenChange(o)}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-blue-700" />
            Edit SCC Governance Profile
          </DialogTitle>
          <DialogDescription>
            Update SCC-owned risk, tier, monitoring, and commercial governance annotations for {supplier.legalName}.
          </DialogDescription>
        </DialogHeader>

        {isSourceOwned && (
          <div className="flex items-start gap-2.5 rounded-md border border-blue-200 bg-blue-50/70 p-3 text-xs text-blue-950">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-700" />
            <span>
              <strong>ERP Master Fields Locked (D-6):</strong> Legal name, supplier code, Tax ID, DUNS, country, headquarters, and status are owned by the originating enterprise system and cannot be edited inside SCC.
            </span>
          </div>
        )}

        {errorMsg && (
          <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Supplier Tier">
              <Select value={tier} onValueChange={setTier}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {TIERS.map((t) => (
                    <SelectItem key={t} value={t}>
                      {t}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>

            <FormField label="Risk Level">
              <Select value={riskLevel} onValueChange={setRiskLevel}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {RISK_LEVELS.map((r) => (
                    <SelectItem key={r} value={r}>
                      {r}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>

            <FormField label="Manufacturing Category" htmlFor="govCategory">
              <Input
                id="govCategory"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              />
            </FormField>

            <FormField label="Internal Account Owner" htmlFor="govOwner">
              <Input
                id="govOwner"
                value={accountOwner}
                onChange={(e) => setAccountOwner(e.target.value)}
              />
            </FormField>
          </div>

          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-slate-300 text-blue-700"
              checked={monitoringEnabled}
              onChange={(e) => setMonitoringEnabled(e.target.checked)}
            />
            Continuous automated assurance monitoring enabled
          </label>

          <FormField label="Commercial & Governance Notes" htmlFor="govNotes">
            <Textarea
              id="govNotes"
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </FormField>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? 'Saving...' : 'Save Governance Profile'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
