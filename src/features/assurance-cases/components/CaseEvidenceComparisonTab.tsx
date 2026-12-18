import * as React from 'react'
import { CheckCircle2, Database, FileText, Fingerprint, ShieldCheck } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useToast } from '@/components/shared/ToastProvider'
import { assuranceService } from '@/services/assuranceService'
import { formatDateTime } from '@/domain/formatters'
import type { EvidenceComparisonItem } from '@/types/completeness'

interface CaseEvidenceComparisonTabProps {
  caseId: string
  items: EvidenceComparisonItem[]
  onUpdated: () => void
}

export function CaseEvidenceComparisonTab({
  caseId,
  items,
  onUpdated,
}: CaseEvidenceComparisonTabProps) {
  const { notify } = useToast()
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const handleToggleVerify = async (item: EvidenceComparisonItem) => {
    setBusyId(item.id)
    try {
      await assuranceService.toggleEvidenceVerification(caseId, item.id, !item.verifiedByHuman)
      notify({
        tone: !item.verifiedByHuman ? 'success' : 'info',
        title: !item.verifiedByHuman ? 'Evidence Verified & Signed' : 'Evidence Re-Opened for Review',
        description: `${item.topic} (${item.provenanceHash}) updated and logged to Audit Trail.`,
      })
      onUpdated()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Verification Failed',
        description: err instanceof Error ? err.message : 'Unable to update verification.',
      })
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-4">
      {items.map((item) => (
        <Card key={item.id}>
          <CardHeader className="pb-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle>{item.topic}</CardTitle>
                  {item.verifiedByHuman ? (
                    <Badge variant="emerald">
                      <ShieldCheck className="h-3 w-3" />
                      Signed off by {item.verifiedBy ?? 'Reviewer'}
                    </Badge>
                  ) : (
                    <Badge variant="amber">Pending Analyst Sign-Off</Badge>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1 font-medium text-slate-700">
                    <Database className="h-3 w-3 text-blue-700" />
                    Source: {item.sourceSystem}
                  </span>
                  <span>•</span>
                  <span className="inline-flex items-center gap-1 font-mono">
                    <Fingerprint className="h-3 w-3 text-slate-400" />
                    {item.provenanceHash}
                  </span>
                  <span>•</span>
                  <span className="font-mono tabular-nums">
                    Captured {formatDateTime(item.capturedAt)}
                  </span>
                </div>
              </div>
              <Button
                size="sm"
                variant={item.verifiedByHuman ? 'outline' : 'default'}
                disabled={busyId === item.id}
                onClick={() => handleToggleVerify(item)}
                className="shrink-0"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {item.verifiedByHuman ? 'Re-Open Review' : 'Approve Evidence'}
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3.5 space-y-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <FileText className="h-3.5 w-3.5 text-blue-700" />
                  Governing Contract Clause ({item.contractClauseRef})
                </div>
                <p className="text-xs text-slate-800 leading-relaxed">{item.contractExcerpt}</p>
              </div>

              <div className="rounded-md border border-amber-200 bg-amber-50/30 p-3.5 space-y-1.5">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-800">
                  <Database className="h-3.5 w-3.5 text-amber-700" />
                  Observed Source Record ({item.sourceDocumentRef})
                </div>
                <p className="text-xs text-slate-800 leading-relaxed">{item.sourceExcerpt}</p>
              </div>
            </div>

            <div className="rounded-md border border-slate-200 bg-white px-3.5 py-2.5 text-xs text-slate-700">
              <strong className="text-slate-900">Discrepancy Verification Finding: </strong>
              {item.discrepancyFinding}
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  )
}
