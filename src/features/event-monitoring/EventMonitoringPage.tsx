import * as React from 'react'
import { Activity, RefreshCw, Search } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { KpiCard } from '@/components/shared/KpiCard'
import { EmptyState, ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'

export function EventMonitoringPage() {
  const { can } = useAuthRole()
  const { notify } = useToast()
  const canSync = can('integrations:sync')
  const [search, setSearch] = React.useState('')
  const [statusFilter, setStatusFilter] = React.useState<string>('ALL')
  const [busyEventId, setBusyEventId] = React.useState<string | null>(null)
  const [processingQueue, setProcessingQueue] = React.useState(false)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) =>
      integrationsApi
        .listEvents({ status: statusFilter, limit: 100 }, { signal })
        .then((res) => res.data),
    [statusFilter]
  )

  const handleRetry = async (eventId: string, extId: string) => {
    setBusyEventId(eventId)
    try {
      const res = await integrationsApi.retryEvent(eventId)
      notify({
        tone: 'success',
        title: `Event Retried (${res.data.status})`,
        description: `${extId} processed with status ${res.data.status}.`,
      })
      refetch()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Retry Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyEventId(null)
    }
  }

  const handleProcessQueue = async () => {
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

  const events = data ?? []
  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return events
    return events.filter((e) =>
      `${e.externalEventId} ${e.sourceEntityType} ${e.externalRecordId} ${e.eventType} ${e.traceId} ${e.errorCode ?? ''}`
        .toLowerCase()
        .includes(q)
    )
  }, [events, search])

  const processedCount = events.filter((e) => e.processingStatus === 'PROCESSED').length
  const quarantinedCount = events.filter((e) => e.processingStatus === 'QUARANTINED').length
  const failedCount = events.filter((e) => e.processingStatus === 'FAILED').length

  return (
    <div className="space-y-6">
      <PageHeader
        title="Event Monitoring"
        description="Live enterprise ingestion events stored in PostgreSQL ingestion_events."
        actions={
          <div className="flex items-center gap-2">
            {canSync && (
              <Button
                variant="outline"
                size="sm"
                disabled={processingQueue}
                onClick={() => void handleProcessQueue()}
              >
                <Activity className="h-3.5 w-3.5" />
                {processingQueue ? 'Processing...' : 'Process Queue'}
              </Button>
            )}
            <Button variant="outline" size="sm" onClick={refetch}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
          </div>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard label="Total Events" value={String(events.length)} tone="blue" />
        <KpiCard label="Processed" value={String(processedCount)} tone="emerald" />
        <KpiCard label="Quarantined" value={String(quarantinedCount)} tone="amber" />
        <KpiCard label="Failed / Retrying" value={String(failedCount)} tone="red" />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-md">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by event ID, record ID, entity type, or trace..."
            className="pl-8"
          />
        </div>
        <Select value={statusFilter} onValueChange={setStatusFilter}>
          <SelectTrigger className="w-[180px]">
            <SelectValue placeholder="All Statuses" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All Statuses</SelectItem>
            <SelectItem value="RECEIVED">RECEIVED</SelectItem>
            <SelectItem value="PROCESSING">PROCESSING</SelectItem>
            <SelectItem value="PROCESSED">PROCESSED</SelectItem>
            <SelectItem value="QUARANTINED">QUARANTINED</SelectItem>
            <SelectItem value="FAILED">FAILED</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {isLoading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<Activity className="h-5 w-5 text-slate-400" />}
          title="No ingestion events recorded"
          description="Live source events received by POST /api/v1/integrations/events or fixture sync batches will appear here."
        />
      ) : (
        <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-medium text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">External Event ID</th>
                  <th className="px-4 py-2.5">Entity / Record</th>
                  <th className="px-4 py-2.5">Event Type</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Retries</th>
                  <th className="px-4 py-2.5">Received At</th>
                  <th className="px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filtered.map((evt) => (
                  <tr key={evt.id} className="hover:bg-slate-50">
                    <td className="px-4 py-2.5 font-mono text-slate-900">{evt.externalEventId}</td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-900">{evt.sourceEntityType}</div>
                      <div className="font-mono text-[11px] text-slate-500">{evt.externalRecordId}</div>
                    </td>
                    <td className="px-4 py-2.5 text-slate-700">{evt.eventType}</td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={evt.processingStatus} />
                      {evt.errorCode && (
                        <div className="mt-1 text-[11px] text-red-600">{evt.errorCode}</div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 tabular-nums text-slate-700">{evt.retryCount}</td>
                    <td className="px-4 py-2.5 text-slate-500 whitespace-nowrap">
                      {new Date(evt.receivedAt).toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {evt.processingStatus !== 'PROCESSED' && canSync ? (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyEventId === evt.id}
                          onClick={() => void handleRetry(evt.id, evt.externalEventId)}
                        >
                          {busyEventId === evt.id ? 'Retrying...' : 'Retry'}
                        </Button>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
