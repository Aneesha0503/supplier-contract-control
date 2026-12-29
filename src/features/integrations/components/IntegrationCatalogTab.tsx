import * as React from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Database,
  FolderOpen,
  Mail,
  Play,
  PowerOff,
  Settings2,
  ShieldCheck,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/domain/formatters'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { useToast } from '@/components/shared/ToastProvider'
import { ConnectionSetupWizardDialog } from './ConnectionSetupWizardDialog'
import { IngestionOrchestrationPanel } from './IngestionOrchestrationPanel'
import { NormalizationReadinessPanel } from './NormalizationReadinessPanel'
import type {
  ApexSourceSystemCode,
  ConnectionLifecycleState,
  ConnectorCatalogItem,
} from '@/types/integrations'

interface IntegrationCatalogTabProps {
  catalog: ConnectorCatalogItem[]
  canConfigure: boolean
  organizationLabel: string
  onRefresh: () => void
}

const ICON_BY_CODE: Record<ApexSourceSystemCode, React.ReactNode> = {
  APEX_ERP: <Database className="h-5 w-5 text-blue-600" />,
  APEX_DMS: <FolderOpen className="h-5 w-5 text-indigo-600" />,
  APEX_QMS: <ClipboardCheck className="h-5 w-5 text-emerald-600" />,
  APEX_MAIL: <Mail className="h-5 w-5 text-amber-600" />,
}

function statusBadgeStyle(status: ConnectionLifecycleState): string {
  switch (status) {
    case 'CONNECTED':
      return 'border-emerald-200 bg-emerald-50 text-emerald-700'
    case 'CONFIGURED':
      return 'border-blue-200 bg-blue-50 text-blue-700'
    case 'TESTING':
      return 'border-indigo-200 bg-indigo-50 text-indigo-700'
    case 'CONNECTION_FAILED':
      return 'border-red-200 bg-red-50 text-red-700'
    case 'DISABLED':
      return 'border-slate-300 bg-slate-100 text-slate-600'
    default:
      return 'border-slate-200 bg-white text-slate-500'
  }
}

export function IntegrationCatalogTab({
  catalog,
  canConfigure,
  organizationLabel,
  onRefresh,
}: IntegrationCatalogTabProps) {
  const { notify } = useToast()
  const [wizardItem, setWizardItem] = React.useState<ConnectorCatalogItem | null>(null)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const handleQuickTest = async (item: ConnectorCatalogItem) => {
    if (!item.connection) return
    setBusyId(`test:${item.connection.connectionId}`)
    try {
      const res = await integrationsApi.testConnection(item.connection.connectionId)
      notify({
        tone: res.data.outcome === 'SUCCESS' ? 'success' : 'error',
        title: `${item.displayName} Test: ${res.data.outcome}`,
        description: res.data.message,
      })
      onRefresh()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Test Connection Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  const handleDeactivate = async (item: ConnectorCatalogItem) => {
    if (!item.connection) return
    setBusyId(`deact:${item.connection.connectionId}`)
    try {
      await integrationsApi.deactivateConnection(item.connection.connectionId)
      notify({
        tone: 'info',
        title: `${item.displayName} Deactivated`,
        description: 'Connection status set to DISABLED. Credentials remain encrypted on server.',
      })
      onRefresh()
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      notify({ tone: 'error', title: 'Deactivation Failed', description: `${norm.userMessage} (${norm.code})` })
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50/50 px-4 py-3 text-xs text-slate-700">
        <div className="flex items-start gap-2.5">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
          <div>
            <div className="font-semibold text-slate-900">
              Enterprise Source Connector Catalog — Connection Management Only
            </div>
            <div className="text-slate-600">
              Connect and test external enterprise systems for <strong>{organizationLabel}</strong>. All authentication, SSRF validation, and encryption run exclusively on the SCC backend; no business data is ingested in this phase.
            </div>
          </div>
        </div>
        <Badge variant="blue" className="border border-blue-200 bg-white text-blue-700">
          {catalog.filter((c) => c.configurationStatus === 'CONNECTED').length} / {catalog.length} Connected
        </Badge>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {catalog.map((item) => {
          const conn = item.connection
          const isTesting = busyId === `test:${conn?.connectionId}`
          const isDeactivating = busyId === `deact:${conn?.connectionId}`

          return (
            <Card key={item.sourceSystemCode} className="flex flex-col justify-between border-slate-200 shadow-xs">
              <CardHeader className="pb-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-slate-200 bg-slate-50">
                      {ICON_BY_CODE[item.sourceSystemCode]}
                    </div>
                    <div>
                      <CardTitle className="text-base">{item.displayName}</CardTitle>
                      <CardDescription className="text-xs">{item.category}</CardDescription>
                    </div>
                  </div>
                  <Badge variant="slate" className={`border text-[11px] font-semibold ${statusBadgeStyle(item.configurationStatus)}`}>
                    {item.configurationStatus}
                  </Badge>
                </div>
                <p className="pt-2 text-xs leading-relaxed text-slate-600">{item.description}</p>
              </CardHeader>

              <CardContent className="space-y-3 pt-0">
                <div>
                  <div className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500">
                    Capabilities
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {item.capabilities.map((cap) => (
                      <Badge key={cap} variant="slate" className="bg-slate-100 text-[11px] font-normal text-slate-700">
                        {cap}
                      </Badge>
                    ))}
                  </div>
                </div>

                <div className="rounded-md border border-slate-200 bg-slate-50/70 p-2.5 text-xs">
                  {conn ? (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-slate-500">Connection Name</span>
                        <span className="font-medium text-slate-900">{conn.connectionName}</span>
                      </div>
                      <div className="flex items-center justify-between">
                        <span className="text-slate-500">Last Successful Test</span>
                        <span className="flex items-center gap-1 text-slate-700">
                          {conn.lastSuccessfulTestAt ? (
                            <>
                              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                              {formatDateTime(conn.lastSuccessfulTestAt)}
                            </>
                          ) : (
                            <>
                              <Clock className="h-3.5 w-3.5 text-slate-400" />
                              Never verified
                            </>
                          )}
                        </span>
                      </div>
                      {conn.lastErrorCategory && (
                        <div className="mt-1 flex items-start gap-1.5 rounded bg-red-50 px-2 py-1 text-[11px] text-red-700">
                          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <span>
                            <strong>{conn.lastErrorCategory}:</strong> {conn.lastErrorMessage}
                          </span>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="text-slate-500">
                      Not configured yet. Default trusted endpoint: <code>{item.defaultInternalUrl}</code>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => setWizardItem(item)}
                    disabled={!canConfigure}
                    className="gap-1.5"
                  >
                    <Settings2 className="h-3.5 w-3.5" />
                    {conn ? 'Configure' : 'Connect'}
                  </Button>

                  {conn && conn.configurationStatus !== 'DISABLED' && (
                    <>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => handleQuickTest(item)}
                        disabled={!canConfigure || isTesting}
                        className="gap-1.5"
                      >
                        <Play className="h-3.5 w-3.5" />
                        {isTesting ? 'Testing...' : 'Test Connection'}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => handleDeactivate(item)}
                        disabled={!canConfigure || isDeactivating}
                        className="gap-1 text-slate-600 hover:text-red-700"
                      >
                        <PowerOff className="h-3.5 w-3.5" />
                        Deactivate
                      </Button>
                    </>
                  )}
                </div>
              </CardContent>
            </Card>
          )
        })}
      </div>

      <IngestionOrchestrationPanel />

      <NormalizationReadinessPanel />

      <ConnectionSetupWizardDialog
        item={wizardItem}
        organizationLabel={organizationLabel}
        open={Boolean(wizardItem)}
        onOpenChange={(open) => {
          if (!open) setWizardItem(null)
        }}
        onSaved={onRefresh}
      />
    </div>
  )
}
