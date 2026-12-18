import * as React from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  DollarSign,
  FileText,
  Info,
  Play,
  Scale,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { usePlantScope } from '@/components/layout/AppShell'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { DataTable } from '@/components/shared/DataTable'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { ConfirmActionDialog } from '@/components/shared/ConfirmActionDialog'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAsyncData } from '@/hooks/useAsyncData'
import { contractService, type EnrichedPriceScheduleItem } from '@/services/contractService'
import { assuranceEngineService } from '@/services/assuranceEngineService'
import {
  formatCurrency,
  formatDate,
  formatFileSize,
  formatNumber,
  formatPercent,
  formatUnitPrice,
} from '@/domain/formatters'
import type { ContractObligation, ContractSlaTerm } from '@/types/contract'
import type { ContractAmendmentVersion } from '@/types/completeness'
import type { ComplianceException } from '@/types/assurance'
import type { RepositoryDocument } from '@/types/governance'

export function ContractDetailPage() {
  const { contractId = '' } = useParams()
  const navigate = useNavigate()
  const { openOnDemandInvestigation } = usePlantScope()
  const { user, can } = useAuthRole()
  const { notify } = useToast()
  const [verifyTarget, setVerifyTarget] = React.useState<ContractObligation | null>(null)
  const [verifyingObl, setVerifyingObl] = React.useState(false)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => contractService.getDetail(contractId, signal).then((res) => res.data),
    [contractId]
  )

  const handleConfirmVerifyObligation = async () => {
    if (!verifyTarget) return
    setVerifyingObl(true)
    try {
      await assuranceEngineService.verifyObligation(contractId, verifyTarget.id, user.name)
      notify({
        tone: 'success',
        title: 'Obligation Verified & Activated',
        description: `${verifyTarget.clauseRef} is now active for automated compliance decisions.`,
      })
      setVerifyTarget(null)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Verification Failed',
        description: err instanceof Error ? err.message : 'Unable to verify obligation.',
      })
    } finally {
      setVerifyingObl(false)
    }
  }

  const obligationColumns = React.useMemo<ColumnDef<ContractObligation, unknown>[]>(
    () => [
      {
        accessorKey: 'clauseRef',
        header: 'Clause Reference',
        cell: ({ row }) => (
          <div>
            <div className="font-mono text-xs font-semibold text-slate-900">
              {row.original.clauseRef}
            </div>
            <div className="text-xs text-slate-500">{row.original.category}</div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Obligation & Threshold',
        cell: ({ row }) => (
          <div className="min-w-[240px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              Target: {row.original.threshold}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'actualPerformance',
        header: 'Observed Performance',
        cell: ({ row }) => (
          <div className="max-w-[240px] text-xs text-slate-700">{row.original.actualPerformance}</div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'estimatedExposureUsd',
        header: 'Exposure',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.estimatedExposureUsd > 0 ? 'text-red-700' : 'text-slate-500'
            }`}
          >
            {formatCurrency(row.original.estimatedExposureUsd)}
          </span>
        ),
      },
      {
        id: 'activationGate',
        header: 'Governance Gate',
        enableSorting: false,
        cell: ({ row }) => {
          const state =
            row.original.activationState ??
            (row.index === 0 ? 'AI Draft — Pending Verification' : 'Verified Active')
          if (state === 'Verified Active') {
            return <StatusBadge status="Verified Active" />
          }
          return (
            <div className="flex flex-col gap-1 items-start">
              <StatusBadge status="AI Draft — Pending Verification" />
              <Button
                size="sm"
                variant="outline"
                disabled={!can('obligation:verify_activate')}
                onClick={() => setVerifyTarget(row.original)}
                className="h-7 text-[11px]"
              >
                <ShieldCheck className="h-3 w-3" />
                Verify & Activate
              </Button>
            </div>
          )
        },
      },
    ],
    [can]
  )

  const priceColumns = React.useMemo<ColumnDef<EnrichedPriceScheduleItem, unknown>[]>(
    () => [
      {
        accessorKey: 'skuCode',
        header: 'SKU / Rate Code',
        cell: ({ row }) => (
          <div>
            <div className="font-mono text-xs font-semibold text-slate-900">
              {row.original.skuCode}
            </div>
            <div className="text-xs text-slate-500">{row.original.description}</div>
          </div>
        ),
      },
      {
        accessorKey: 'contractedUnitPriceUsd',
        header: 'Contracted Rate',
        cell: ({ row }) => (
          <span className="tabular-nums font-medium">
            {formatUnitPrice(row.original.contractedUnitPriceUsd)} / {row.original.uom}
          </span>
        ),
      },
      {
        accessorKey: 'latestInvoicedUnitPriceUsd',
        header: 'Latest Invoiced',
        cell: ({ row }) => (
          <span className="tabular-nums font-semibold text-slate-900">
            {formatUnitPrice(row.original.latestInvoicedUnitPriceUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'variancePct',
        header: 'Variance %',
        cell: ({ row }) => {
          const item = row.original
          return (
            <span
              className={`font-mono text-xs font-semibold tabular-nums ${
                item.exceedsTolerance ? 'text-red-700' : 'text-emerald-700'
              }`}
            >
              {item.variancePct > 0 ? `+${item.variancePct}%` : `${item.variancePct}%`} (max{' '}
              {item.maxAllowedVariancePct}%)
            </span>
          )
        },
      },
      {
        accessorKey: 'ytdReceivedQty',
        header: 'YTD / Committed',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums text-slate-700">
            {formatNumber(row.original.ytdReceivedQty)} / {formatNumber(row.original.annualCommittedQty)}{' '}
            {row.original.uom}
          </span>
        ),
      },
      {
        accessorKey: 'estimatedImpactUsd',
        header: 'Est. Commercial Impact',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.estimatedImpactUsd > 0 ? 'text-red-700' : 'text-slate-500'
            }`}
          >
            {formatCurrency(row.original.estimatedImpactUsd)}
          </span>
        ),
      },
    ],
    []
  )

  const slaColumns = React.useMemo<ColumnDef<ContractSlaTerm, unknown>[]>(
    () => [
      { accessorKey: 'metricName', header: 'SLA Metric' },
      { accessorKey: 'targetValue', header: 'Contractual Target' },
      { accessorKey: 'measuredValue', header: 'Measured Performance' },
      { accessorKey: 'creditRule', header: 'Credit / Penalty Rule' },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  const exceptionColumns = React.useMemo<ColumnDef<ComplianceException, unknown>[]>(
    () => [
      {
        accessorKey: 'exceptionCode',
        header: 'Code',
        cell: ({ row }) => <span className="font-mono text-xs font-semibold">{row.original.exceptionCode}</span>,
      },
      { accessorKey: 'title', header: 'Discrepancy' },
      {
        accessorKey: 'severity',
        header: 'Severity',
        cell: ({ row }) => <StatusBadge status={row.original.severity} />,
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'financialImpactUsd',
        header: 'Impact',
        cell: ({ row }) => (
          <span className="font-semibold text-red-700 tabular-nums">
            {formatCurrency(row.original.financialImpactUsd)}
          </span>
        ),
      },
    ],
    []
  )

  const amendmentColumns = React.useMemo<ColumnDef<ContractAmendmentVersion, unknown>[]>(
    () => [
      {
        accessorKey: 'versionNumber',
        header: 'Version / Code',
        cell: ({ row }) => {
          const verLabel = row.original.versionNumber || row.original.version || '—'
          return (
            <div className="font-mono text-xs whitespace-nowrap">
              <div className="font-semibold text-blue-700">{verLabel}</div>
              <div className="text-[11px] text-slate-500">{row.original.amendmentCode || '—'}</div>
            </div>
          )
        },
      },
      {
        accessorKey: 'title',
        header: 'Amendment & Commercial Summary',
        cell: ({ row }) => {
          const summaryText = row.original.changeSummary || row.original.summary || '—'
          const clauses = Array.isArray(row.original.modifiedClauses)
            ? row.original.modifiedClauses
            : []
          return (
            <div className="min-w-[260px]">
              <div className="font-medium text-slate-900">{row.original.title || '—'}</div>
              <div className="mt-0.5 text-xs text-slate-500">{summaryText}</div>
              {clauses.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1">
                  {clauses.map((clause) => (
                    <span
                      key={clause}
                      className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-slate-600"
                    >
                      {clause}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )
        },
      },
      {
        accessorKey: 'commercialDeltaUsd',
        header: 'Commercial Impact',
        cell: ({ row }) => {
          const delta = row.original.commercialDeltaUsd
          if (delta === null || delta === undefined || Number.isNaN(delta)) {
            return <span className="text-xs text-slate-400">Unavailable</span>
          }
          if (delta > 0) {
            return (
              <span className="font-semibold text-slate-900 tabular-nums whitespace-nowrap">
                +{formatCurrency(delta, true)}
              </span>
            )
          }
          if (delta < 0) {
            return (
              <span className="font-semibold text-emerald-700 tabular-nums whitespace-nowrap">
                {formatCurrency(delta, true)}
              </span>
            )
          }
          return (
            <span className="font-medium text-slate-600 tabular-nums whitespace-nowrap">
              Terms Only ($0)
            </span>
          )
        },
      },
      {
        accessorKey: 'effectiveDate',
        header: 'Effective Date',
        cell: ({ row }) => (
          <span className="text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {row.original.effectiveDate ? formatDate(row.original.effectiveDate) : '—'}
          </span>
        ),
      },
      {
        accessorKey: 'legalApprover',
        header: 'Legal Sign-Off',
        cell: ({ row }) => (
          <span className="text-xs text-slate-700">{row.original.legalApprover || '—'}</span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status || 'Executed'} />,
      },
    ],
    []
  )

  const documentColumns = React.useMemo<ColumnDef<RepositoryDocument, unknown>[]>(
    () => [
      {
        accessorKey: 'documentCode',
        header: 'Document ID',
        cell: ({ row }) => <span className="font-mono text-xs font-semibold">{row.original.documentCode}</span>,
      },
      {
        accessorKey: 'fileName',
        header: 'File & Category',
        cell: ({ row }) => (
          <div>
            <div className="font-medium text-slate-900">{row.original.fileName}</div>
            <div className="text-xs text-slate-500">
              {row.original.category} • {row.original.version} • {formatFileSize(row.original.fileSizeKb)}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'verificationState',
        header: 'Verification',
        cell: ({ row }) => <StatusBadge status={row.original.verificationState} />,
      },
      {
        accessorKey: 'uploadedBy',
        header: 'Uploaded By',
        cell: ({ row }) => <span className="text-xs text-slate-700">{row.original.uploadedBy}</span>,
      },
    ],
    []
  )

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Loading Contract Control Record..." backTo={{ label: 'Back to Contracts', to: '/contracts' }} />
        <LoadingState variant="detail" />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div>
        <PageHeader title="Contract Not Available" backTo={{ label: 'Back to Contracts', to: '/contracts' }} />
        <ErrorState error={error ?? new Error('Contract record not found')} onRetry={refetch} />
      </div>
    )
  }

  const {
    contract,
    utilizationPct,
    daysUntilExpiration,
    enrichedPriceSchedule,
    amendments,
    exceptions,
    documents,
  } = data

  return (
    <div>
      <PageHeader
        title={contract.title}
        description={contract.summary}
        backTo={{ label: 'Back to Contracts', to: '/contracts' }}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-800">
              {contract.contractNumber}
            </span>
            <StatusBadge status={contract.status} />
            <Badge variant="slate">{contract.contractType}</Badge>
          </div>
        }
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                const params = new URLSearchParams({
                  prompt: `Verify active obligations, price schedules, and exposure under contract ${contract.contractNumber} (${contract.supplierName}).`,
                  agent: 'obligation',
                  entityType: 'contract',
                  entityId: contract.id,
                  title: `Ask SCC: ${contract.contractNumber}`,
                })
                navigate(`/ai-assistant?${params.toString()}`)
              }}
            >
              <Sparkles className="h-3.5 w-3.5 text-blue-700" />
              Ask SCC
            </Button>
            <Button
              size="sm"
              onClick={() =>
                openOnDemandInvestigation({
                  supplierId: contract.supplierId,
                  contractId: contract.id,
                })
              }
            >
              <Play className="h-3.5 w-3.5" />
              Run Evaluation
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/assurance-cases')}>
              <Scale className="h-3.5 w-3.5" />
              Cases
            </Button>
          </>
        }
      />

      {/* Financial & Term KPI Strip */}
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Total Contract Value"
          value={formatCurrency(contract.totalContractValueUsd, true)}
          subtitle={`YTD spend ${formatCurrency(contract.ytdInvoicedSpendUsd, true)} (${formatPercent(utilizationPct)})`}
          tone="blue"
          icon={<DollarSign className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Compliance Score"
          value={formatPercent(contract.complianceScorePct)}
          subtitle={`${contract.obligations.length} monitored obligations`}
          tone={contract.complianceScorePct >= 90 ? 'emerald' : 'amber'}
          icon={<CheckCircle2 className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Open Financial Exposure"
          value={formatCurrency(contract.identifiedExposureUsd)}
          subtitle={`Recovered to date: ${formatCurrency(contract.recoveredToDateUsd)}`}
          tone={contract.identifiedExposureUsd > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Contract Expiration"
          value={formatDate(contract.expirationDate)}
          subtitle={`${daysUntilExpiration} days remaining • ${contract.renewalNoticeDays}d notice`}
          tone={daysUntilExpiration <= 90 ? 'amber' : 'default'}
          icon={<CalendarClock className="h-4.5 w-4.5" />}
        />
      </div>

      {/* Contract Governance Summary Card */}
      <Card className="mb-6">
        <CardContent className="p-5">
          <DetailPropertyGrid
            columns={4}
            items={[
              {
                label: 'Supplier Entity',
                value: (
                  <Link
                    to={`/suppliers/${contract.supplierId}`}
                    className="text-blue-700 hover:underline"
                  >
                    {contract.supplierName}
                  </Link>
                ),
              },
              { label: 'Effective -> Expiration', value: `${formatDate(contract.effectiveDate)} — ${formatDate(contract.expirationDate)}` },
              { label: 'Payment Terms & Renewal', value: `${contract.paymentTerms} • ${contract.autoRenew ? 'Auto-Renew' : 'Manual Renewal'}` },
              { label: 'Owners (Commercial / Legal)', value: `${contract.contractOwner} / ${contract.legalReviewer}` },
            ]}
          />
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-400 mr-1">
              Covered Plants:
            </span>
            {contract.coveredPlants.map((plant) => (
              <Badge key={plant} variant="slate">
                {plant}
              </Badge>
            ))}
          </div>
        </CardContent>
      </Card>

      <Tabs defaultValue="obligations">
        <TabsList>
          <TabsTrigger value="obligations">
            Obligations ({contract.obligations.length})
          </TabsTrigger>
          <TabsTrigger value="pricing">
            Price Schedule & Variance ({enrichedPriceSchedule.length})
          </TabsTrigger>
          <TabsTrigger value="slas">
            SLAs & Exceptions ({contract.slaTerms.length + exceptions.length})
          </TabsTrigger>
          <TabsTrigger value="amendments">
            Amendments & Versions ({amendments.length})
          </TabsTrigger>
          <TabsTrigger value="documents">
            Documents ({documents.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="obligations">
          <DataTable
            columns={obligationColumns}
            data={contract.obligations}
            emptyTitle="No obligations extracted yet"
            emptyDescription="Connect the FastAPI clause extraction service or add obligations manually to start automated verification."
          />
        </TabsContent>

        <TabsContent value="pricing">
          <DataTable
            columns={priceColumns}
            data={enrichedPriceSchedule}
            emptyTitle="No price schedule items recorded"
            emptyDescription="Attach Schedule B / rate card line items to verify supplier invoice pricing."
          />
        </TabsContent>

        <TabsContent value="slas">
          <div className="space-y-6">
            <div>
              <h3 className="mb-3 text-sm font-semibold text-slate-900">Service Level Agreements</h3>
              <DataTable
                columns={slaColumns}
                data={contract.slaTerms}
                emptyTitle="No SLA terms defined"
                emptyDescription="This contract does not currently have quantified SLA metrics."
              />
            </div>
            <div>
              <h3 className="mb-3 text-sm font-semibold text-slate-900">Linked Compliance Exceptions</h3>
              <DataTable
                columns={exceptionColumns}
                data={exceptions}
                emptyTitle="No exceptions on this contract"
                emptyDescription="All recent deliveries, services, and invoices match contract terms."
              />
            </div>
          </div>
        </TabsContent>

        <TabsContent value="amendments">
          <div className="mb-4 flex items-start gap-2.5 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-700">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
            <div>
              <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
                <span>Contract Version Snapshots & Amendment Timeline</span>
                <StatusBadge status="PLANNED_FUTURE" showDot={false} />
              </div>
              <p className="mt-0.5 text-slate-600">
                Persisted baseline version rows are displayed below. Immutable commercial term snapshots, side-by-side diffs, future-scheduled effective windows, and point-in-time AssuranceRun lineage are scheduled in the upcoming contract versioning release (Migration 0007).
              </p>
            </div>
          </div>
          <DataTable
            columns={amendmentColumns}
            data={amendments}
            emptyTitle="No contract version rows stored"
            emptyDescription="Executed contract addenda and baseline versions will populate here."
          />
        </TabsContent>

        <TabsContent value="documents">
          <Card className="mb-4">
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <FileText className="h-4 w-4 text-blue-700" />
                    Controlled Contract & Evidence Artifacts
                  </CardTitle>
                  <CardDescription>
                    Metadata documents linked to {contract.contractNumber} via PostgreSQL <code>/api/v1/documents</code>.
                  </CardDescription>
                </div>
                <StatusBadge status="PLANNED_FUTURE" showDot={false} />
              </div>
            </CardHeader>
            <CardContent className="pt-0 text-xs text-slate-600">
              <strong>Automated PDF/OCR Clause Extraction (Planned):</strong> Binary file ingestion and asynchronous AI clause extraction are not yet connected on the backend. Use the Obligations tab human verification gate (<code>Verify &amp; Activate</code>) for persisted contract obligations.
            </CardContent>
          </Card>
          <DataTable
            columns={documentColumns}
            data={documents}
            emptyTitle="No indexed documents for this contract"
            emptyDescription="Register executed contract metadata in the Document Repository."
          />
        </TabsContent>
      </Tabs>
      <ConfirmActionDialog
        open={!!verifyTarget}
        onOpenChange={(open) => !open && setVerifyTarget(null)}
        title="Verify & Activate Contractual Obligation?"
        description={
          verifyTarget
            ? `Confirm that "${verifyTarget.title}" (${verifyTarget.clauseRef}) accurately reflects the executed contract.`
            : ''
        }
        consequenceNote="Once verified by an authorized user, this obligation becomes active in the deterministic compliance engine for Continuous Monitoring and On-Demand Investigations."
        confirmLabel="Verify & Activate"
        isLoading={verifyingObl}
        onConfirm={handleConfirmVerifyObligation}
      />
    </div>
  )
}
