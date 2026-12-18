import * as React from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  DollarSign,
  Edit3,
  FileText,
  Link2,
  Lock,
  Mail,
  Phone,
  Play,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { usePlantScope } from '@/components/layout/AppShell'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { loadUnifiedMappingsWithNotice } from '@/features/integrations/utils/loadUnifiedMappingsWithNotice'
import { EditSupplierGovernanceDialog } from './components/EditSupplierGovernanceDialog'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { DataTable } from '@/components/shared/DataTable'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAsyncData } from '@/hooks/useAsyncData'
import { supplierService } from '@/services/supplierService'
import { formatCurrency, formatDate, formatDateTime, formatPercent } from '@/domain/formatters'
import type { Contract } from '@/types/contract'
import type {
  ComplianceException,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
} from '@/types/assurance'
import type { MappingLifecycleAction, SourceSystemRecord } from '@/types/integrations'

export function SupplierDetailPage() {
  const { supplierId = '' } = useParams()
  const navigate = useNavigate()
  const { openOnDemandInvestigation } = usePlantScope()
  const { can } = useAuthRole()
  const { notify } = useToast()
  const [editGovOpen, setEditGovOpen] = React.useState(false)
  const [busyMapId, setBusyMapId] = React.useState<string | null>(null)

  const canUpdateGovernance = can('supplier:update')
  const canVerifyMapping = can('supplier:verify_mapping')
  const canEditMapping = can('mapping:edit')
  const canManageExceptions = can('supplier:manage_integration_exceptions')

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [detailRes, sourcesRes] = await Promise.all([
        supplierService.getDetail(supplierId, signal),
        integrationsApi
          .listSources({ signal })
          .catch(() => ({ data: [] as SourceSystemRecord[] })),
      ])
      const unifiedRes = await loadUnifiedMappingsWithNotice(
        { entityType: 'SUPPLIER', supplierId },
        { signal, sources: sourcesRes.data }
      ).catch(() => ({
        mappings: { items: [], totalCount: 0, limit: 200, offset: 0 },
        unifiedEndpointError: null,
        usedLegacyFallback: false,
      }))
      const sourceMap = new Map<string, SourceSystemRecord>()
      sourcesRes.data.forEach((s) => sourceMap.set(s.id, s))
      return {
        ...detailRes.data,
        externalMappings: unifiedRes.mappings.items,
        sourceMap,
      }
    },
    [supplierId]
  )

  const handleMappingAction = async (mappingId: string, action: MappingLifecycleAction) => {
    setBusyMapId(mappingId)
    try {
      await integrationsApi.patchSupplierMapping(mappingId, {
        action,
        note: `${action} from Supplier Detail view`,
        reason: action === 'DEACTIVATE' || action === 'DEPRECATE' ? `${action} via UI` : undefined,
      })
      notify({
        tone: 'success',
        title: `Mapping ${action} Completed`,
        description: 'Supplier identity mapping updated in PostgreSQL.',
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({
        tone: 'error',
        title: `Mapping ${action} Blocked`,
        description: `${norm.userMessage} (${norm.code})`,
      })
    } finally {
      setBusyMapId(null)
    }
  }

  const contractColumns = React.useMemo<ColumnDef<Contract, unknown>[]>(
    () => [
      {
        accessorKey: 'contractNumber',
        header: 'Contract ID',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-semibold text-blue-700">
            {row.original.contractNumber}
          </span>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Agreement Title',
        cell: ({ row }) => (
          <div className="min-w-[220px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="text-xs text-slate-500">{row.original.contractType}</div>
          </div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'totalContractValueUsd',
        header: 'Total Value',
        cell: ({ row }) => (
          <span className="font-medium tabular-nums">
            {formatCurrency(row.original.totalContractValueUsd, true)}
          </span>
        ),
      },
      {
        accessorKey: 'expirationDate',
        header: 'Expiration',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums">{formatDate(row.original.expirationDate)}</span>
        ),
      },
      {
        accessorKey: 'identifiedExposureUsd',
        header: 'Open Exposure',
        cell: ({ row }) => (
          <span className="font-semibold text-red-700 tabular-nums">
            {formatCurrency(row.original.identifiedExposureUsd)}
          </span>
        ),
      },
    ],
    []
  )

  const exceptionColumns = React.useMemo<ColumnDef<ComplianceException, unknown>[]>(
    () => [
      {
        accessorKey: 'exceptionCode',
        header: 'Code',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-medium">{row.original.exceptionCode}</span>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Discrepancy',
        cell: ({ row }) => (
          <div>
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="text-xs text-slate-500">
              {row.original.contractNumber} • {row.original.clauseRef} • {row.original.plant}
            </div>
          </div>
        ),
      },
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

  const goodsColumns = React.useMemo<ColumnDef<GoodsReceiptRecord, unknown>[]>(
    () => [
      {
        accessorKey: 'grnNumber',
        header: 'PO / GRN / Invoice',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="font-semibold text-slate-900">{row.original.grnNumber}</div>
            <div className="text-[11px] text-slate-500">
              {row.original.poNumber} • {row.original.invoiceNumber}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'materialDescription',
        header: 'Material',
        cell: ({ row }) => (
          <div>
            <div className="font-medium text-slate-900">{row.original.materialSku}</div>
            <div className="text-xs text-slate-500">{row.original.materialDescription}</div>
          </div>
        ),
      },
      {
        accessorKey: 'receivedDate',
        header: 'Received',
        cell: ({ row }) => <span className="text-xs tabular-nums">{formatDate(row.original.receivedDate)}</span>,
      },
      {
        accessorKey: 'invoiceTotalUsd',
        header: 'Invoiced',
        cell: ({ row }) => <span className="tabular-nums">{formatCurrency(row.original.invoiceTotalUsd)}</span>,
      },
      {
        accessorKey: 'varianceUsd',
        header: 'Variance',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.varianceUsd > 0 ? 'text-red-700' : 'text-emerald-700'
            }`}
          >
            {formatCurrency(row.original.varianceUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'matchStatus',
        header: 'Match Status',
        cell: ({ row }) => <StatusBadge status={row.original.matchStatus} />,
      },
    ],
    []
  )

  const workOrderColumns = React.useMemo<ColumnDef<MaintenanceWorkOrder, unknown>[]>(
    () => [
      {
        accessorKey: 'workOrderNumber',
        header: 'Work Order',
        cell: ({ row }) => (
          <div className="font-mono text-xs">
            <div className="font-semibold text-slate-900">{row.original.workOrderNumber}</div>
            <div className="text-[11px] text-slate-500">{row.original.assetTag}</div>
          </div>
        ),
      },
      {
        accessorKey: 'serviceScope',
        header: 'Maintenance Scope',
        cell: ({ row }) => <span className="text-xs text-slate-800">{row.original.serviceScope}</span>,
      },
      {
        accessorKey: 'actualResponseHours',
        header: 'SLA Response',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums">
            {row.original.actualResponseHours}h / {row.original.slaTargetHours}h target
          </span>
        ),
      },
      {
        accessorKey: 'varianceUsd',
        header: 'Variance',
        cell: ({ row }) => (
          <span
            className={`font-semibold tabular-nums ${
              row.original.varianceUsd > 0 ? 'text-red-700' : 'text-emerald-700'
            }`}
          >
            {formatCurrency(row.original.varianceUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Verification',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  if (isLoading) {
    return (
      <div>
        <PageHeader title="Loading Supplier Profile..." backTo={{ label: 'Back to Suppliers', to: '/suppliers' }} />
        <LoadingState variant="detail" />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div>
        <PageHeader title="Supplier Not Available" backTo={{ label: 'Back to Suppliers', to: '/suppliers' }} />
        <ErrorState error={error ?? new Error('Supplier record not found')} onRetry={refetch} />
      </div>
    )
  }

  const {
    supplier,
    contracts,
    exceptions,
    goodsReceipts,
    workOrders,
    assuranceCases,
    externalMappings,
    sourceMap,
  } = data

  const sourceSystem = supplier.sourceSystemId ? sourceMap.get(supplier.sourceSystemId) : undefined
  const isIntegratedOrigin =
    supplier.recordOrigin === 'INTEGRATED' || Boolean(supplier.sourceSystemId)

  return (
    <div>
      <PageHeader
        title={supplier.legalName}
        description={`${supplier.category} • ${supplier.headquarters} • Account Owner: ${supplier.accountOwner}`}
        backTo={{ label: 'Back to Supplier Intelligence', to: '/suppliers' }}
        meta={
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs font-medium text-slate-700">
              {supplier.code}
            </span>
            <StatusBadge status={supplier.recordOrigin ?? 'MANUAL'} showDot={false} />
            <StatusBadge status={supplier.identityVerificationStatus ?? 'VERIFIED'} />
            <StatusBadge status={supplier.syncStatus ?? 'UNSYNCED'} showDot={false} />
            <StatusBadge status={supplier.status} />
            <StatusBadge status={supplier.riskLevel} />
          </div>
        }
        actions={
          <>
            {canUpdateGovernance && (
              <Button size="sm" variant="outline" onClick={() => setEditGovOpen(true)}>
                <Edit3 className="h-3.5 w-3.5" />
                Edit Governance
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                const params = new URLSearchParams({
                  prompt: `Analyze compliance posture, open exceptions, and contract obligations for ${supplier.legalName} (${supplier.code}).`,
                  agent: 'obligation',
                  entityType: 'supplier',
                  entityId: supplier.id,
                  title: `Ask SCC: ${supplier.legalName}`,
                })
                navigate(`/ai-assistant?${params.toString()}`)
              }}
            >
              <Sparkles className="h-3.5 w-3.5 text-blue-700" />
              Ask SCC
            </Button>
            <Button
              size="sm"
              onClick={() => openOnDemandInvestigation({ supplierId: supplier.id })}
            >
              <Play className="h-3.5 w-3.5" />
              Run Evaluation
            </Button>
            <Button size="sm" variant="outline" onClick={() => navigate('/contracts')}>
              <FileText className="h-3.5 w-3.5" />
              Contracts
            </Button>
          </>
        }
      />

      {/* Supplier KPI Row */}
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label="Annual Contracted Spend"
          value={formatCurrency(supplier.annualContractedSpendUsd, true)}
          subtitle={`${contracts.length} active agreements`}
          tone="blue"
          icon={<DollarSign className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Compliance Score"
          value={formatPercent(supplier.complianceScorePct)}
          subtitle={`OTD ${formatPercent(supplier.onTimeDeliveryPct)} • Quality ${formatPercent(supplier.qualityAcceptancePct)}`}
          tone={supplier.complianceScorePct >= 90 ? 'emerald' : 'amber'}
          icon={<ShieldCheck className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Identified Exposure"
          value={formatCurrency(supplier.identifiedExposureUsd)}
          subtitle={`${exceptions.length} flagged compliance exceptions`}
          tone={supplier.identifiedExposureUsd > 0 ? 'red' : 'emerald'}
          icon={<AlertTriangle className="h-4.5 w-4.5" />}
        />
        <KpiCard
          label="Recovered YTD"
          value={formatCurrency(supplier.recoveredYtdUsd)}
          subtitle={`${assuranceCases.length} assurance cases logged`}
          tone="emerald"
          icon={<CheckCircle2 className="h-4.5 w-4.5" />}
        />
      </div>

      <Tabs defaultValue="overview">
        <TabsList>
          <TabsTrigger value="overview">Overview & Governance</TabsTrigger>
          <TabsTrigger value="contracts">Contracts ({contracts.length})</TabsTrigger>
          <TabsTrigger value="exceptions">Exceptions ({exceptions.length})</TabsTrigger>
          <TabsTrigger value="activity">
            Goods & Services ({goodsReceipts.length + workOrders.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="overview">
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>Corporate Identity, Source Provenance & Governance</CardTitle>
                    <CardDescription>
                      {isIntegratedOrigin
                        ? 'Authoritative ERP master fields are read-only in SCC; governance fields remain editable.'
                        : 'Manual / seeded supplier record; link external ERP vendor mappings to enable synchronization.'}
                    </CardDescription>
                  </div>
                  {isIntegratedOrigin && (
                    <Badge variant="blue">
                      <Lock className="h-3 w-3" />
                      ERP Master Locked (D-6)
                    </Badge>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-5">
                <DetailPropertyGrid
                  columns={3}
                  items={[
                    { label: 'Supplier Code', value: supplier.code, mono: true },
                    { label: 'DUNS Number', value: supplier.dunsNumber, mono: true },
                    { label: 'Tax ID / VAT', value: supplier.taxId, mono: true },
                    { label: 'Supplier Tier', value: supplier.tier },
                    { label: 'Region / Country', value: `${supplier.region} — ${supplier.country}` },
                    { label: 'Last On-Site Audit', value: formatDate(supplier.lastAuditDate) },
                    {
                      label: 'Source System & Origin',
                      value: sourceSystem
                        ? `${sourceSystem.name} (${supplier.recordOrigin ?? 'INTEGRATED'})`
                        : supplier.recordOrigin ?? 'MANUAL',
                    },
                    {
                      label: 'External Record / Version',
                      value: supplier.externalRecordId
                        ? `${supplier.externalRecordId}${supplier.externalVersion ? ` (${supplier.externalVersion})` : ''}`
                        : '—',
                      mono: true,
                    },
                    {
                      label: 'Last Synchronized',
                      value: supplier.lastSyncedAt ? formatDateTime(supplier.lastSyncedAt) : 'Not synced',
                      mono: true,
                    },
                  ]}
                />

                <div className="border-t border-slate-100 pt-4">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                    Manufacturing Plants Served
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {supplier.plantsServed.map((plant) => (
                      <Badge key={plant} variant="slate">
                        <Building2 className="h-3 w-3" />
                        {plant}
                      </Badge>
                    ))}
                  </div>
                </div>

                <div className="border-t border-slate-100 pt-4">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                    Active Quality & Security Certifications
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {supplier.isoCertifications.map((cert) => (
                      <Badge key={cert} variant="blue">
                        {cert}
                      </Badge>
                    ))}
                  </div>
                </div>

                <div className="border-t border-slate-100 pt-4">
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                      External Vendor Identity Mappings (Unified View & SoD Controls)
                    </div>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 text-xs text-blue-700"
                      onClick={() => navigate('/integrations')}
                    >
                      Open Integrations Hub
                    </Button>
                  </div>
                  <div className="mt-2 space-y-2">
                    {externalMappings.length === 0 ? (
                      <p className="text-xs text-slate-500">
                        No external ERP/AP/CMMS vendor IDs mapped yet. Ingest an ERP supplier event or map an external vendor ID in the Integrations Hub.
                      </p>
                    ) : (
                      externalMappings.map((m) => (
                        <div
                          key={m.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs"
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <Link2 className="h-3.5 w-3.5 text-blue-700 shrink-0" />
                            <span className="font-semibold text-slate-900">
                              {m.sourceSystemName ?? m.sourceSystemCode ?? 'Source System'}
                            </span>
                            <span className="font-mono text-slate-700">{m.externalEntityId}</span>
                            {m.isPrimarySource && <Badge variant="blue">Primary</Badge>}
                            <StatusBadge status={m.verified ? 'VERIFIED' : 'UNVERIFIED'} />
                            <StatusBadge status={m.mappingStatus} showDot={false} />
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {!m.verified && canVerifyMapping && (
                              <Button
                                size="sm"
                                variant="outline"
                                className="h-7 text-[11px]"
                                disabled={busyMapId === m.id}
                                onClick={() => void handleMappingAction(m.id, 'VERIFY')}
                              >
                                Verify
                              </Button>
                            )}
                            {m.verified &&
                              m.mappingStatus === 'ACTIVE' &&
                              !m.isPrimarySource &&
                              (canVerifyMapping || canEditMapping) && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  className="h-7 text-[11px]"
                                  disabled={busyMapId === m.id}
                                  onClick={() => void handleMappingAction(m.id, 'SET_PRIMARY')}
                                >
                                  Set Primary
                                </Button>
                              )}
                            {m.mappingStatus === 'ACTIVE' &&
                              (canManageExceptions || canEditMapping || canVerifyMapping) && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="h-7 text-[11px] text-amber-700 hover:bg-amber-50"
                                  disabled={busyMapId === m.id}
                                  onClick={() => void handleMappingAction(m.id, 'DEPRECATE')}
                                >
                                  Deprecate
                                </Button>
                              )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>

                <div className="border-t border-slate-100 pt-4">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                    Commercial & Assurance Notes
                  </div>
                  <p className="mt-1.5 text-sm text-slate-700 leading-relaxed">{supplier.notes}</p>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Primary Supplier Contact</CardTitle>
                <CardDescription>Commercial escalation and recovery representative</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div>
                  <div className="text-sm font-semibold text-slate-900">
                    {supplier.primaryContact.name}
                  </div>
                  <div className="text-xs text-slate-500">{supplier.primaryContact.role}</div>
                </div>
                <div className="space-y-2 text-xs text-slate-700">
                  <div className="flex items-center gap-2">
                    <Mail className="h-3.5 w-3.5 text-slate-400" />
                    <a
                      href={`mailto:${supplier.primaryContact.email}`}
                      className="text-blue-700 hover:underline break-all"
                    >
                      {supplier.primaryContact.email}
                    </a>
                  </div>
                  <div className="flex items-center gap-2">
                    <Phone className="h-3.5 w-3.5 text-slate-400" />
                    <span className="tabular-nums">{supplier.primaryContact.phone}</span>
                  </div>
                </div>

                <div className="border-t border-slate-100 pt-4 space-y-2.5">
                  <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
                    Operational Scorecards
                  </div>
                  <div className="space-y-2 text-xs">
                    <div className="flex justify-between">
                      <span className="text-slate-600">On-Time Delivery (OTD)</span>
                      <span className="font-semibold tabular-nums">
                        {formatPercent(supplier.onTimeDeliveryPct)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-600">Quality Lot Acceptance</span>
                      <span className="font-semibold tabular-nums">
                        {formatPercent(supplier.qualityAcceptancePct)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-slate-600">Internal Owner</span>
                      <span className="font-semibold text-slate-900">{supplier.accountOwner}</span>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="contracts">
          <DataTable
            columns={contractColumns}
            data={contracts}
            onRowClick={(c) => navigate(`/contracts/${c.id}`)}
            emptyTitle="No active contracts for this supplier"
            emptyDescription="Register a Master Supply Agreement or SLA to monitor commercial compliance."
          />
        </TabsContent>

        <TabsContent value="exceptions">
          <DataTable
            columns={exceptionColumns}
            data={exceptions}
            emptyTitle="No summary exceptions attached to this endpoint"
            emptyDescription="Inspect live findings across Assurance Cases, Goods Assurance, and Services Assurance workbenches."
            emptyAction={
              <Button size="sm" variant="outline" onClick={() => navigate('/assurance-cases')}>
                View Assurance Cases ({assuranceCases.length})
              </Button>
            }
          />
        </TabsContent>

        <TabsContent value="activity">
          <div className="space-y-6">
            <div>
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">
                  Goods Receipts & 3-Way Match Records
                </h3>
                <Button size="sm" variant="outline" onClick={() => navigate('/goods-assurance')}>
                  Open Goods Assurance Workbench
                </Button>
              </div>
              <DataTable
                columns={goodsColumns}
                data={goodsReceipts}
                emptyTitle="Evaluated in Goods Assurance Workbench"
                emptyDescription="Canonical PO, GRN, QMS, and Invoice evaluations are persisted in the Goods Assurance Engine."
              />
            </div>
            <div>
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-900">
                  Maintenance & Technical Service Work Orders
                </h3>
                <Button size="sm" variant="outline" onClick={() => navigate('/services-assurance')}>
                  Open Services Assurance Workbench
                </Button>
              </div>
              <DataTable
                columns={workOrderColumns}
                data={workOrders}
                emptyTitle="Evaluated in Services Assurance Workbench"
                emptyDescription="Canonical service work orders, SES, SLA measurements, and invoices are persisted in the Services Assurance Engine."
              />
            </div>
          </div>
        </TabsContent>
      </Tabs>

      <EditSupplierGovernanceDialog
        open={editGovOpen}
        onOpenChange={setEditGovOpen}
        supplier={supplier}
        onSaved={() => refetch()}
      />
    </div>
  )
}
