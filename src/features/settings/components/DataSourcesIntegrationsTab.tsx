import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import {
  ArrowUpRight,
  CheckCircle2,
  Database,
  Info,
  Link2,
  Plus,
  RefreshCw,
  ServerCrash,
} from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { FormField } from '@/components/shared/FormField'
import { ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { rulesAndIntegrationsService } from '@/services/rulesAndIntegrationsService'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import type { IntegrationMode, SourceDomainType } from '@/types/integrations'
import { assuranceEngineService, formatRunExposure } from '@/services/assuranceEngineService'
import { enterpriseService } from '@/services/enterpriseService'
import { supplierService } from '@/services/supplierService'
import { EnterpriseIntegrationCatalogue } from './EnterpriseIntegrationCatalogue'
import { MANUFACTURING_PLANTS } from '@/mocks/manufacturingData'
import { formatDateTime, formatNumber } from '@/domain/formatters'
import type { IntegrationExecutionLog } from '@/types/extensions'
import type { AssuranceEngineRun, ExternalEntityMapping } from '@/types/engine'

const mappingSchema = z.object({
  supplierId: z.string().min(1, 'Select a registered supplier'),
  sourceSystem: z.enum([
    'SAP S/4HANA MM',
    'SAP Ariba CLM',
    'Manhattan WMS',
    'ETQ Reliance QMS',
    'Oracle Fusion AP',
    'IBM Maximo CMMS',
  ]),
  externalVendorId: z.string().trim().min(3, 'Enter external ERP/system vendor ID'),
  externalContractRef: z.string().trim().optional(),
  businessUnit: z.string().min(1, 'Select a business unit / plant'),
  syncCadence: z.enum(['Webhook + Hourly', 'Every 4 Hours', 'Daily']),
  monitoringEnabled: z.boolean(),
})

type MappingFormValues = z.infer<typeof mappingSchema>

export function DataSourcesIntegrationsTab() {
  const { notify } = useToast()
  const { can, requiredRolesFor } = useAuthRole()
  const [togglingMapId, setTogglingMapId] = React.useState<string | null>(null)
  const [mapDialogOpen, setMapDialogOpen] = React.useState(false)
  const [sourceDialogOpen, setSourceDialogOpen] = React.useState(false)
  const [creatingSource, setCreatingSource] = React.useState(false)
  const [processingQueue, setProcessingQueue] = React.useState(false)
  const [srcCode, setSrcCode] = React.useState('')
  const [srcName, setSrcName] = React.useState('')
  const [srcDomain, setSrcDomain] = React.useState<SourceDomainType>('ERP')
  const [srcVendor, setSrcVendor] = React.useState('SAP S/4HANA')
  const [srcMode, setSrcMode] = React.useState<IntegrationMode>('SIMULATED')

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [intRes, catRes, mapRes, runsRes, supRes, healthRes] = await Promise.all([
        rulesAndIntegrationsService.getIntegrationsOverview(signal),
        enterpriseService.listEnterpriseConnectors(signal),
        assuranceEngineService.listExternalMappings(undefined, signal),
        assuranceEngineService.listRuns(signal),
        supplierService.list({}, signal),
        integrationsApi.getHealth({ signal }),
      ])
      return {
        integrations: intRes.data,
        catalogue: catRes.data,
        mappings: mapRes.data,
        runs: runsRes.data,
        suppliers: supRes.data,
        health: healthRes.data,
      }
    },
    []
  )

  const handleRegisterSource = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!srcCode.trim() || !srcName.trim() || !srcVendor.trim()) return
    setCreatingSource(true)
    try {
      const res = await integrationsApi.createSource({
        systemCode: srcCode.trim().toUpperCase(),
        name: srcName.trim(),
        domainType: srcDomain,
        vendorType: srcVendor.trim(),
        integrationMode: srcMode,
        isSimulated: srcMode === 'SIMULATED',
      })
      notify({
        tone: 'success',
        title: `Source System Registered (${res.data.systemCode})`,
        description: `${res.data.name} persisted in PostgreSQL source_systems.`,
      })
      setSourceDialogOpen(false)
      setSrcCode('')
      setSrcName('')
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Registration Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setCreatingSource(false)
    }
  }

  const handleProcessWorkerQueue = async () => {
    setProcessingQueue(true)
    try {
      const res = await integrationsApi.processWorkerQueue({ maxEvents: 25 })
      const d = res.data
      notify({
        tone: 'success',
        title: 'Worker Queue Processed',
        description: `Claimed ${d.claimedCount}: processed ${d.processedCount}, quarantined ${d.quarantinedCount}, failed ${d.failedCount}.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Worker Queue Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setProcessingQueue(false)
    }
  }

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<MappingFormValues>({
    resolver: zodResolver(mappingSchema),
    defaultValues: {
      sourceSystem: 'SAP S/4HANA MM',
      businessUnit: MANUFACTURING_PLANTS[0],
      syncCadence: 'Every 4 Hours',
      monitoringEnabled: true,
      externalVendorId: '',
      externalContractRef: '',
    },
  })

  const handleToggleMonitoring = React.useCallback(
    async (mapping: ExternalEntityMapping) => {
      setTogglingMapId(mapping.id)
      try {
        await assuranceEngineService.toggleExternalMapping(mapping.id, !mapping.monitoringEnabled)
        notify({
          tone: 'success',
          title: !mapping.monitoringEnabled
            ? 'Continuous Monitoring Enabled'
            : 'Continuous Monitoring Paused',
          description: `${mapping.supplierName} (${mapping.sourceSystem}) updated and logged to Audit Trail.`,
        })
        refetch()
      } catch (err) {
        notify({
          tone: 'error',
          title: 'Scope Update Failed',
          description: err instanceof Error ? err.message : 'Unable to update monitoring scope.',
        })
      } finally {
        setTogglingMapId(null)
      }
    },
    [notify, refetch]
  )

  const onAddMapping = async (values: MappingFormValues) => {
    try {
      const res = await assuranceEngineService.createExternalMapping(values)
      notify({
        tone: 'success',
        title: 'External ERP Identity Mapped',
        description: `${res.data.externalVendorId} linked to ${res.data.supplierName}.`,
      })
      reset()
      setMapDialogOpen(false)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Mapping Failed',
        description: err instanceof Error ? err.message : 'Unable to add mapping.',
      })
    }
  }

  const canConfigure = can('supplier:configure_monitoring')
  const canSync = can('integrations:sync')

  const mappingColumns = React.useMemo<ColumnDef<ExternalEntityMapping, unknown>[]>(
    () => [
      {
        accessorKey: 'supplierName',
        header: 'Supplier & Business Unit',
        cell: ({ row }) => (
          <div className="min-w-[210px]">
            <Link
              to={`/suppliers/${row.original.supplierId}`}
              className="font-medium text-blue-700 hover:underline"
            >
              {row.original.supplierName}
            </Link>
            <div className="text-xs text-slate-500">{row.original.businessUnit}</div>
          </div>
        ),
      },
      {
        accessorKey: 'sourceSystem',
        header: 'Source System & External ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.externalVendorId}</div>
            <div className="text-[11px] text-slate-500">
              {row.original.sourceSystem}
              {row.original.externalContractRef ? ` • ${row.original.externalContractRef}` : ''}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'syncCadence',
        header: 'Sync Cadence',
        cell: ({ row }) => (
          <span className="text-xs text-slate-700 whitespace-nowrap">{row.original.syncCadence}</span>
        ),
      },
      {
        accessorKey: 'monitoringEnabled',
        header: 'Monitoring Scope',
        cell: ({ row }) => (
          <StatusBadge status={row.original.monitoringEnabled ? 'Active' : 'Draft'} />
        ),
      },
      {
        id: 'actions',
        header: 'Control',
        enableSorting: false,
        cell: ({ row }) => (
          <Button
            size="sm"
            variant="outline"
            disabled={!canConfigure || togglingMapId === row.original.id}
            onClick={() => handleToggleMonitoring(row.original)}
          >
            {row.original.monitoringEnabled ? 'Pause' : 'Enable'}
          </Button>
        ),
      },
    ],
    [canConfigure, handleToggleMonitoring, togglingMapId]
  )

  const runColumns = React.useMemo<ColumnDef<AssuranceEngineRun, unknown>[]>(
    () => [
      {
        accessorKey: 'runCode',
        header: 'Run ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.runCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.businessModule}</div>
          </div>
        ),
      },
      {
        accessorKey: 'entryPoint',
        header: 'Entry Point',
        cell: ({ row }) => <StatusBadge status={row.original.entryPoint} showDot={false} />,
      },
      {
        accessorKey: 'supplierName',
        header: 'Supplier / Contract & Findings',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">
              {row.original.supplierName}{' '}
              <span className="font-mono text-xs text-slate-500">({row.original.contractNumber})</span>
            </div>
            <div className="mt-0.5 text-xs text-slate-600 line-clamp-2">{row.original.summary}</div>
          </div>
        ),
      },
      {
        accessorKey: 'outcome',
        header: 'Engine Decision',
        cell: ({ row }) => <StatusBadge status={row.original.outcome} />,
      },
      {
        accessorKey: 'calculatedExposure',
        header: 'Exposure',
        cell: ({ row }) => {
          const exp = formatRunExposure(row.original)
          return (
            <span
              className={`font-mono font-semibold tabular-nums whitespace-nowrap ${
                exp.isPositive ? 'text-red-700' : 'text-slate-500'
              }`}
            >
              {exp.text}
            </span>
          )
        },
      },
      {
        id: 'link',
        header: 'Case',
        enableSorting: false,
        cell: ({ row }) =>
          row.original.linkedCaseId ? (
            <Button size="sm" variant="outline" asChild>
              <Link to={`/assurance-cases/${row.original.linkedCaseId}`}>
                {row.original.linkedCaseNumber ?? 'Case'}
                <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          ) : (
            <span className="text-xs text-slate-400">—</span>
          ),
      },
    ],
    []
  )

  const logColumns = React.useMemo<ColumnDef<IntegrationExecutionLog, unknown>[]>(
    () => [
      {
        accessorKey: 'runId',
        header: 'Run ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.runId}</div>
            <div className="text-[11px] text-slate-500">{row.original.connectorCode}</div>
          </div>
        ),
      },
      {
        accessorKey: 'systemName',
        header: 'System & Domain',
        cell: ({ row }) => (
          <div>
            <div className="font-medium text-slate-900">{row.original.systemName}</div>
            <div className="text-xs text-slate-500">{row.original.domain}</div>
          </div>
        ),
      },
      {
        accessorKey: 'recordsProcessed',
        header: 'Processed / Rejected',
        cell: ({ row }) => (
          <div className="text-xs tabular-nums whitespace-nowrap">
            <span className="font-semibold text-slate-800">
              {formatNumber(row.original.recordsProcessed)}
            </span>{' '}
            /{' '}
            <span
              className={
                row.original.recordsRejected > 0 ? 'font-semibold text-amber-700' : 'text-slate-400'
              }
            >
              {row.original.recordsRejected} rejected
            </span>
          </div>
        ),
      },
      {
        accessorKey: 'startedAt',
        header: 'Timestamp (UTC)',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.startedAt)} ({row.original.durationSec}s)
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: 'summary',
        header: 'Execution Summary',
        cell: ({ row }) => (
          <span className="text-xs text-slate-600 line-clamp-2 min-w-[220px]">
            {row.original.summary}
          </span>
        ),
      },
    ],
    []
  )

  if (isLoading && !data) return <LoadingState variant="detail" />
  if (error || !data) {
    return <ErrorState error={error ?? new Error('Failed to load connectors')} onRetry={refetch} />
  }

  const { logs, summary } = data.integrations
  const { connectors: enterpriseConnectors, emails } = data.catalogue
  const { runs, summary: runsSummary } = data.runs

  return (
    <div className="space-y-6">
      {/* Transparent Runtime Notice */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50/70 p-4 text-xs text-blue-950">
        <div className="flex items-start gap-3">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
          <div className="space-y-0.5">
            <div className="font-semibold">
              PostgreSQL Integration Gateway — Source Systems &amp; Dev Fixture Sync
            </div>
            <p className="text-blue-900/85">
              Source records, batches, and checkpoints persist in PostgreSQL. Sources marked <code>DEV_FIXTURE_BACKEND</code> execute deterministic server-side fixture bundles, not live external customer ERP/CLM instances.
            </p>
          </div>
        </div>
        <Button size="sm" variant="outline" asChild>
          <Link to="/integrations">Open Unified Integrations Hub</Link>
        </Button>
      </div>

      {!canSync && (
        <PermissionNotice
          actionLabel="trigger live enterprise connector synchronizations"
          requiredRoles={requiredRolesFor('integrations:sync')}
        />
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Enterprise Connectors"
          value={String(enterpriseConnectors.length)}
          subtitle={`${summary.healthy} core feeds healthy • ${summary.degraded + summary.failed} degraded/expired`}
          tone="blue"
          icon={<Database className="h-4 w-4" />}
        />
        <KpiCard
          label="Common Engine Runs"
          value={String(runsSummary.total)}
          subtitle={`${runsSummary.continuousCount} Continuous • ${runsSummary.onDemandCount} On-Demand`}
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Incomplete / Pending Records"
          value={String(runsSummary.incompleteCount)}
          subtitle="Held pending missing docs or delayed sync"
          tone="amber"
          icon={<ServerCrash className="h-4 w-4" />}
        />
        <KpiCard
          label="Potential Exceptions Routed"
          value={String(runsSummary.exceptionCount)}
          subtitle={`${runsSummary.passCount} checks passed cleanly`}
          tone={runsSummary.exceptionCount > 0 ? 'red' : 'emerald'}
          icon={<RefreshCw className="h-4 w-4" />}
        />
      </div>

      {/* Gateway Actions Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-xs">
        <span className="text-slate-600">
          Runtime: <strong className="font-mono text-slate-900">{data.health.runtimeMode ?? 'POSTGRESQL_DURABLE_WORKER'}</strong> •
          Sources: <strong>{data.health.sourceCount}</strong> •
          Open Quarantine: <strong>{data.health.openQuarantineCount}</strong>
        </span>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={!can('integrations:sync') || processingQueue}
            onClick={() => void handleProcessWorkerQueue()}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            {processingQueue ? 'Processing...' : 'Process Worker Queue'}
          </Button>
          <Button
            size="sm"
            disabled={!canConfigure}
            onClick={() => setSourceDialogOpen(true)}
          >
            <Plus className="h-3.5 w-3.5" />
            Register Source System
          </Button>
        </div>
      </div>

      {/* Full 15-Connector Enterprise Integration Catalogue + Email Attachment Feed */}
      <EnterpriseIntegrationCatalogue
        connectors={enterpriseConnectors}
        emails={emails}
        onUpdated={refetch}
      />

      {/* Supplier & Contract Monitoring Scope + External ERP Vendor Mappings */}
      <div className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Monitoring Scope & External ERP Identity Mappings
            </h3>
            <p className="text-xs text-slate-500">
              Maps internal suppliers and contracts to external ERP, AP, WMS, QMS, and CMMS vendor identifiers governing Continuous Monitoring.
            </p>
          </div>
          <Button
            size="sm"
            variant="outline"
            disabled={!canConfigure}
            onClick={() => setMapDialogOpen(true)}
          >
            <Plus className="h-3.5 w-3.5" />
            Map External Vendor ID
          </Button>
        </div>
        <DataTable columns={mappingColumns} data={data.mappings} pageSize={8} />
      </div>

      {/* Unified Common Assurance Engine Runs (Entry Point A + Entry Point B Convergence) */}
      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Common Assurance Engine Runs (Continuous Monitoring + On-Demand Convergence)
          </h3>
          <p className="text-xs text-slate-500">
            Both automated monitoring events and auditor-initiated investigations execute through the exact same deterministic engine and decision router (PASS, INCOMPLETE_PENDING, POTENTIAL_EXCEPTION).
          </p>
        </div>
        <DataTable columns={runColumns} data={runs} pageSize={8} />
      </div>

      {/* Integration Execution History */}
      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Integration Execution History</h3>
          <p className="text-xs text-slate-500">
            Historical record of simulated synchronization batches, record counts, and connector errors.
          </p>
        </div>
        <DataTable columns={logColumns} data={logs} pageSize={8} />
      </div>

      {/* Add External Mapping Dialog */}
      <Dialog open={mapDialogOpen} onOpenChange={setMapDialogOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Link2 className="h-4 w-4 text-blue-700" />
              Map External Enterprise Vendor ID
            </DialogTitle>
            <DialogDescription>
              Bind an external ERP, AP, QMS, or CMMS vendor code to an internal supplier profile for automated identity resolution.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleSubmit(onAddMapping)} noValidate className="space-y-4">
            <FormField label="Internal Supplier" required error={errors.supplierId?.message}>
              <Controller
                control={control}
                name="supplierId"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue placeholder="Select supplier" />
                    </SelectTrigger>
                    <SelectContent>
                      {data.suppliers.map((s) => (
                        <SelectItem key={s.id} value={s.id}>
                          {s.legalName} ({s.code})
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <div className="grid gap-4 sm:grid-cols-2">
              <FormField label="Source System" required error={errors.sourceSystem?.message}>
                <Controller
                  control={control}
                  name="sourceSystem"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="SAP S/4HANA MM">SAP S/4HANA MM</SelectItem>
                        <SelectItem value="SAP Ariba CLM">SAP Ariba CLM</SelectItem>
                        <SelectItem value="Manhattan WMS">Manhattan WMS</SelectItem>
                        <SelectItem value="ETQ Reliance QMS">ETQ Reliance QMS</SelectItem>
                        <SelectItem value="Oracle Fusion AP">Oracle Fusion AP</SelectItem>
                        <SelectItem value="IBM Maximo CMMS">IBM Maximo CMMS</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>

              <FormField
                label="External Vendor ID"
                htmlFor="extVendorId"
                required
                error={errors.externalVendorId?.message}
              >
                <Input id="extVendorId" placeholder="e.g. LIFNR-0000109842" {...register('externalVendorId')} />
              </FormField>

              <FormField label="External Contract Ref" htmlFor="extContractRef">
                <Input id="extContractRef" placeholder="Optional e.g. 4600019200" {...register('externalContractRef')} />
              </FormField>

              <FormField label="Sync Cadence" required error={errors.syncCadence?.message}>
                <Controller
                  control={control}
                  name="syncCadence"
                  render={({ field }) => (
                    <Select value={field.value} onValueChange={field.onChange}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Webhook + Hourly">Webhook + Hourly</SelectItem>
                        <SelectItem value="Every 4 Hours">Every 4 Hours</SelectItem>
                        <SelectItem value="Daily">Daily</SelectItem>
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>
            </div>

            <FormField label="Business Unit / Plant Scope" required error={errors.businessUnit?.message}>
              <Controller
                control={control}
                name="businessUnit"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {MANUFACTURING_PLANTS.map((plant) => (
                        <SelectItem key={plant} value={plant}>
                          {plant}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-slate-300 text-blue-700"
                {...register('monitoringEnabled')}
              />
              Activate Continuous Monitoring immediately for this mapping
            </label>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setMapDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={isSubmitting}>
                {isSubmitting ? 'Saving...' : 'Save Mapping'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
      {/* Register Source System Dialog (POST /api/v1/integrations/sources) */}
      <Dialog open={sourceDialogOpen} onOpenChange={(o) => !creatingSource && setSourceDialogOpen(o)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Register Enterprise Source System</DialogTitle>
            <DialogDescription>
              Register a simulated or external ERP, CMMS, QMS, DMS, CLM, or Email source system.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRegisterSource} className="space-y-3">
            <FormField label="System Code" htmlFor="srcCode" required>
              <Input
                id="srcCode"
                value={srcCode}
                onChange={(e) => setSrcCode(e.target.value)}
                placeholder="SAP-S4-PROD"
                required
              />
            </FormField>
            <FormField label="Display Name" htmlFor="srcName" required>
              <Input
                id="srcName"
                value={srcName}
                onChange={(e) => setSrcName(e.target.value)}
                placeholder="SAP S/4HANA Production"
                required
              />
            </FormField>
            <FormField label="Domain" htmlFor="srcDomain" required>
              <Select value={srcDomain} onValueChange={(v) => setSrcDomain(v as SourceDomainType)}>
                <SelectTrigger id="srcDomain"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(['ERP', 'CMMS', 'QMS', 'DMS', 'CLM', 'EMAIL', 'WMS', 'ITSM'] as SourceDomainType[]).map((d) => (
                    <SelectItem key={d} value={d}>{d}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <FormField label="Vendor / Platform" htmlFor="srcVendor" required>
              <Input
                id="srcVendor"
                value={srcVendor}
                onChange={(e) => setSrcVendor(e.target.value)}
                required
              />
            </FormField>
            <FormField label="Integration Mode" htmlFor="srcMode" required>
              <Select value={srcMode} onValueChange={(v) => setSrcMode(v as IntegrationMode)}>
                <SelectTrigger id="srcMode"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(['SIMULATED', 'REST_API', 'WEBHOOK', 'POLLING', 'SFTP', 'MANUAL_IMPORT'] as IntegrationMode[]).map((m) => (
                    <SelectItem key={m} value={m}>{m}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </FormField>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setSourceDialogOpen(false)} disabled={creatingSource}>
                Cancel
              </Button>
              <Button type="submit" disabled={creatingSource}>
                {creatingSource ? 'Registering...' : 'Register Source'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
