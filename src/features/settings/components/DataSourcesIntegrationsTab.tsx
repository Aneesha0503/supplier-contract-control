import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertCircle,
  CheckCircle2,
  Database,
  Info,
  RefreshCw,
  ServerCrash,
} from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useAsyncData } from '@/hooks/useAsyncData'
import { rulesAndIntegrationsService } from '@/services/rulesAndIntegrationsService'
import { formatDateTime, formatNumber } from '@/domain/formatters'
import type { IntegrationExecutionLog } from '@/types/extensions'

export function DataSourcesIntegrationsTab() {
  const { notify } = useToast()
  const [syncingCode, setSyncingCode] = React.useState<string | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => rulesAndIntegrationsService.getIntegrationsOverview(signal).then((res) => res.data),
    []
  )

  const handleTriggerLiveSync = async (connectorCode: string, systemName: string) => {
    setSyncingCode(connectorCode)
    try {
      const res = await rulesAndIntegrationsService.triggerLiveConnectorSync(connectorCode)
      notify({
        tone: 'success',
        title: `Live Sync Queued (${systemName})`,
        description: `FastAPI integration run ${res.data.runId} initiated.`,
      })
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Simulated Connector — FastAPI Required',
        description:
          err instanceof Error
            ? err.message
            : 'Live external synchronization requires the Python FastAPI integration worker.',
      })
    } finally {
      setSyncingCode(null)
    }
  }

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

  if (isLoading) return <LoadingState variant="detail" />
  if (error || !data) {
    return <ErrorState error={error ?? new Error('Failed to load connectors')} onRetry={refetch} />
  }

  const { connectors, logs, summary } = data

  return (
    <div className="space-y-6">
      {/* Transparent Simulation Notice */}
      <div className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50/70 p-4 text-xs text-blue-950">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
        <div className="space-y-0.5">
          <div className="font-semibold">Simulated Enterprise Connectors (Not Live Integrations)</div>
          <p className="text-blue-900/85">
            The procurement, ERP, WMS, QMS, Finance/AP, and CMMS connectors below reflect synthetic manufacturing snapshots for UI validation. Clicking <strong>Request Live Sync</strong> invokes the planned FastAPI endpoint contract and requires an active backend connector worker.
          </p>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Configured Data Sources"
          value={String(summary.total)}
          subtitle="Procurement, ERP, WMS, QMS, AP, CMMS"
          tone="blue"
          icon={<Database className="h-4 w-4" />}
        />
        <KpiCard
          label="Simulated Healthy"
          value={String(summary.healthy)}
          subtitle="Baseline staging feeds operational"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Degraded / Failed"
          value={String(summary.degraded + summary.failed)}
          subtitle={`${summary.degraded} degraded • ${summary.failed} sync failed`}
          tone={summary.failed > 0 ? 'red' : 'amber'}
          icon={<ServerCrash className="h-4 w-4" />}
        />
        <KpiCard
          label="Records Ingested (Last Run)"
          value={formatNumber(summary.totalRecordsLastRun)}
          subtitle="Across synthetic enterprise snapshots"
          tone="default"
          icon={<RefreshCw className="h-4 w-4" />}
        />
      </div>

      {/* Connector Cards Grid */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {connectors.map((conn) => (
          <Card key={conn.id} className="flex flex-col justify-between">
            <CardHeader className="pb-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-mono text-[11px] font-semibold text-slate-400">
                    {conn.connectorCode} • {conn.domain}
                  </div>
                  <CardTitle className="mt-1 text-sm">{conn.systemName}</CardTitle>
                  <CardDescription>{conn.vendorPlatform}</CardDescription>
                </div>
                <StatusBadge status={conn.connectionStatus} />
              </div>
            </CardHeader>
            <CardContent className="space-y-3 pt-0">
              <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-100 bg-slate-50/70 p-2.5 text-xs">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">Last Sync</div>
                  <div className="mt-0.5 font-mono text-[11px] font-medium text-slate-800 tabular-nums">
                    {formatDateTime(conn.lastSyncAt)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">Cadence / Rows</div>
                  <div className="mt-0.5 text-[11px] font-medium text-slate-800 tabular-nums">
                    {conn.syncCadence} ({formatNumber(conn.recordsSyncedLastRun)})
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {conn.dataEntities.map((entity) => (
                  <Badge key={entity} variant="slate">
                    {entity}
                  </Badge>
                ))}
              </div>

              {conn.lastError && (
                <div className="flex items-start gap-1.5 rounded border border-red-200 bg-red-50/70 p-2.5 text-[11px] text-red-800">
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
                  <span>{conn.lastError}</span>
                </div>
              )}

              <div className="flex items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <span className="truncate font-mono text-[10px] text-slate-400" title={conn.endpointContract}>
                  {conn.endpointContract}
                </span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={syncingCode === conn.connectorCode}
                  onClick={() => handleTriggerLiveSync(conn.connectorCode, conn.systemName)}
                  className="shrink-0"
                >
                  <RefreshCw className="h-3 w-3" />
                  {syncingCode === conn.connectorCode ? 'Requesting...' : 'Request Live Sync'}
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Integration Execution History */}
      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Integration Execution History</h3>
          <p className="text-xs text-slate-500">
            Historical record of simulated synchronization batches, record counts, and exception alerts.
          </p>
        </div>
        <DataTable columns={logColumns} data={logs} pageSize={8} />
      </div>
    </div>
  )
}
