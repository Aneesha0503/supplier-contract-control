import * as React from 'react'
import { Activity, Play, RefreshCw, RotateCcw, ShieldCheck, XCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { formatDateTime } from '@/domain/formatters'
import {
  ingestionOrchestrationApi,
  type ConnectorCapabilityDTO,
  type IngestionCheckpointDTO,
  type IngestionJobDTO,
} from '@/services/ingestionOrchestrationApi'

export function IngestionOrchestrationPanel() {
  const { can } = useAuthRole()
  const canSync = can('integrations:sync')
  const [capabilities, setCapabilities] = React.useState<ConnectorCapabilityDTO[]>([])
  const [jobs, setJobs] = React.useState<IngestionJobDTO[]>([])
  const [checkpoints, setCheckpoints] = React.useState<IngestionCheckpointDTO[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const loadAll = React.useCallback(async () => {
    setError(null)
    try {
      const [capRes, jobRes, cpRes] = await Promise.all([
        ingestionOrchestrationApi.listCapabilities(),
        ingestionOrchestrationApi.listJobs(),
        ingestionOrchestrationApi.listCheckpoints(),
      ])
      setCapabilities(capRes.data)
      setJobs(jobRes.data)
      setCheckpoints(cpRes.data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load ingestion orchestration state.')
    }
  }, [])

  React.useEffect(() => {
    void loadAll()
  }, [loadAll])

  const handleQueueSync = async (connectorCode: string, entityType: string) => {
    setBusyId(`${connectorCode}:${entityType}`)
    try {
      await ingestionOrchestrationApi.createJob({ connector_code: connectorCode, entity_type: entityType })
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to queue ingestion job.')
    } finally {
      setBusyId(null)
    }
  }

  const handleAction = async (jobId: string, action: 'cancel' | 'retry') => {
    setBusyId(jobId)
    try {
      if (action === 'cancel') await ingestionOrchestrationApi.cancelJob(jobId)
      else await ingestionOrchestrationApi.retryJob(jobId)
      await loadAll()
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} job.`)
    } finally {
      setBusyId(null)
    }
  }

  return (
    <Card className="border-slate-200">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-700" />
              Durable Ingestion Orchestration &amp; Job Queue
            </CardTitle>
            <CardDescription className="text-xs mt-0.5">
              Actual persisted connector capabilities, checkpoints, and ingestion job execution history.
              Live scheduled synchronization is disabled.
            </CardDescription>
          </div>
          <Button size="sm" variant="outline" onClick={() => void loadAll()}>
            <RefreshCw className="h-3.5 w-3.5 mr-1" />
            Refresh
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4 pt-0">
        {error && <p className="text-xs text-red-700">{error}</p>}

        {/* Connector Capabilities & Manual Queue Trigger */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {capabilities.map((cap) => {
            const lastCp = checkpoints.find((c) => c.connector_code === cap.connector_code)
            const defaultEntity = cap.supported_entity_types[0]
            return (
              <div key={cap.connector_code} className="rounded-md border border-slate-200 bg-slate-50/70 p-3 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">{cap.display_name}</span>
                  <span className="font-mono text-[10px] rounded border border-slate-200 bg-white px-1.5 py-0.5 text-slate-600">
                    {cap.connector_kind}
                  </span>
                </div>
                <div className="text-[11px] text-slate-600">
                  Entities ({cap.supported_entity_types.length}): {cap.supported_entity_types.join(', ')}
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-500">
                  <span>
                    Last Retrieval:{' '}
                    {lastCp?.last_successful_retrieval_utc
                      ? formatDateTime(lastCp.last_successful_retrieval_utc)
                      : 'Never (Not Run)'}
                  </span>
                  {canSync && defaultEntity && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busyId === `${cap.connector_code}:${defaultEntity}`}
                      onClick={() => void handleQueueSync(cap.connector_code, defaultEntity)}
                    >
                      <Play className="h-3 w-3 mr-1" />
                      Queue Job
                    </Button>
                  )}
                </div>
              </div>
            )
          })}
        </div>

        {/* Job History */}
        <div className="space-y-2">
          <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-700" />
            Ingestion Job History ({jobs.length})
          </div>
          {jobs.length === 0 ? (
            <p className="text-xs text-slate-500">
              No ingestion jobs have been executed yet. All counters strictly reflect persisted job records.
            </p>
          ) : (
            <div className="divide-y divide-slate-100 rounded-md border border-slate-200 bg-white">
              {jobs.map((j) => (
                <div key={j.job_id} className="p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-slate-900">
                        {j.connector_code} • {j.entity_type}
                      </span>
                      <StatusBadge status={j.state} />
                    </div>
                    <div className="text-[11px] text-slate-500 font-mono">
                      Retrieved: {j.records_retrieved} • Normalized: {j.records_normalized} • Docs:{' '}
                      {j.documents_processed} • Failures: {j.validation_failures} • Quarantined:{' '}
                      {j.quarantined_files}
                    </div>
                  </div>
                  {canSync && (
                    <div className="flex items-center gap-1.5">
                      {j.state === 'FAILED' && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === j.job_id}
                          onClick={() => void handleAction(j.job_id, 'retry')}
                        >
                          <RotateCcw className="h-3 w-3 mr-1" />
                          Retry
                        </Button>
                      )}
                      {(j.state === 'QUEUED' || j.state === 'CREATED' || j.state === 'RETRY_PENDING') && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === j.job_id}
                          onClick={() => void handleAction(j.job_id, 'cancel')}
                        >
                          <XCircle className="h-3 w-3 mr-1 text-red-600" />
                          Cancel
                        </Button>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  )
}
