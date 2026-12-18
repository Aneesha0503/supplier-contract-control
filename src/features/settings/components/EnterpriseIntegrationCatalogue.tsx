import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertCircle,
  CheckCircle2,
  Mail,
  Plug,
  PowerOff,
  RefreshCw,
  Settings2,
} from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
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
import { DataTable } from '@/components/shared/DataTable'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { FormField } from '@/components/shared/FormField'
import { ConfirmActionDialog } from '@/components/shared/ConfirmActionDialog'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { enterpriseService } from '@/services/enterpriseService'
import { rulesAndIntegrationsService } from '@/services/rulesAndIntegrationsService'
import { formatDate, formatDateTime, formatNumber } from '@/domain/formatters'
import type {
  AuthMethod,
  EnterpriseConnector,
  IngestedEmailEvidence,
  IntegrationCategory,
} from '@/types/enterprise'

const CATEGORIES: Array<IntegrationCategory | 'ALL'> = [
  'ALL',
  'ERP',
  'Procurement & Operations',
  'Email',
  'Cloud Storage',
  'File & API',
]

interface EnterpriseIntegrationCatalogueProps {
  connectors: EnterpriseConnector[]
  emails: IngestedEmailEvidence[]
  onUpdated: () => void
}

export function EnterpriseIntegrationCatalogue({
  connectors,
  emails,
  onUpdated,
}: EnterpriseIntegrationCatalogueProps) {
  const navigate = useNavigate()
  const { notify } = useToast()
  const { can } = useAuthRole()
  const [category, setCategory] = React.useState<IntegrationCategory | 'ALL'>('ALL')
  const [editing, setEditing] = React.useState<EnterpriseConnector | null>(null)
  const [disconnectTarget, setDisconnectTarget] = React.useState<EnterpriseConnector | null>(null)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const [endpointUrl, setEndpointUrl] = React.useState('')
  const [authMethod, setAuthMethod] = React.useState<AuthMethod>('OAuth 2.0 Client Credentials')
  const [permissionScope, setPermissionScope] = React.useState('')
  const [syncMode, setSyncMode] = React.useState<EnterpriseConnector['syncMode']>('Initial + Incremental')
  const [syncSchedule, setSyncSchedule] = React.useState('Every 4 Hours')

  const canConfigure = can('integrations:configure')
  const canSync = can('integrations:sync')

  const filteredConnectors = React.useMemo(
    () => connectors.filter((c) => category === 'ALL' || c.category === category),
    [connectors, category]
  )

  const openConfigure = (conn: EnterpriseConnector) => {
    setEditing(conn)
    setEndpointUrl(conn.endpointUrl)
    setAuthMethod(conn.authMethod)
    setPermissionScope(conn.permissionScope)
    setSyncMode(conn.syncMode)
    setSyncSchedule(conn.syncSchedule)
  }

  const handleSaveConfig = async () => {
    if (!editing) return
    setBusyId(editing.id)
    try {
      await enterpriseService.updateConnectorConfig({
        id: editing.id,
        endpointUrl,
        authMethod,
        permissionScope,
        syncMode,
        syncSchedule,
        selectedPlants: editing.selectedPlants,
      })
      notify({
        tone: 'success',
        title: `Connector Saved (${editing.providerName})`,
        description: 'Simulated connector profile updated and logged to Audit Trail.',
      })
      setEditing(null)
      onUpdated()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Save Failed',
        description: err instanceof Error ? err.message : 'Unable to save configuration.',
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleReconnect = async (conn: EnterpriseConnector) => {
    setBusyId(conn.id)
    try {
      await enterpriseService.reconnectConnector(conn.id)
      notify({
        tone: 'success',
        title: `Reconnected ${conn.providerName} (Simulated)`,
        description: 'Simulated OAuth token refreshed; connector status restored.',
      })
      onUpdated()
    } finally {
      setBusyId(null)
    }
  }

  const handleConfirmDisconnect = async () => {
    if (!disconnectTarget) return
    setBusyId(disconnectTarget.id)
    try {
      await enterpriseService.disconnectConnector(disconnectTarget.id)
      notify({
        tone: 'info',
        title: `Disconnected ${disconnectTarget.providerName}`,
        description: 'Access credentials revoked and recorded in Audit Trail.',
      })
      setDisconnectTarget(null)
      onUpdated()
    } finally {
      setBusyId(null)
    }
  }

  const handleTestLiveSync = async (conn: EnterpriseConnector) => {
    setBusyId(conn.id)
    try {
      await rulesAndIntegrationsService.triggerLiveConnectorSync(conn.connectorCode)
      notify({
        tone: 'success',
        title: `Live Sync Triggered (${conn.providerName})`,
        description: 'FastAPI sync worker acknowledged request.',
      })
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Simulated Connector — FastAPI Backend Required',
        description:
          err instanceof Error
            ? err.message
            : 'Live external ERP/Email/Cloud sync requires the planned FastAPI backend.',
      })
    } finally {
      setBusyId(null)
    }
  }

  const handleRouteEmail = React.useCallback(
    async (email: IngestedEmailEvidence) => {
      setBusyId(email.id)
      try {
        const res = await enterpriseService.routeEmailAttachmentToIngestion(email.id)
        notify({
          tone: 'success',
          title: 'Email Attachment Routed to Document Intelligence',
          description: `${email.attachmentName} queued as ${res.data.jobCode} for verification.`,
        })
        onUpdated()
      } finally {
        setBusyId(null)
      }
    },
    [notify, onUpdated]
  )

  const emailColumns = React.useMemo<ColumnDef<IngestedEmailEvidence, unknown>[]>(
    () => [
      {
        accessorKey: 'messageCode',
        header: 'Email / Provider',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.messageCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.provider}</div>
          </div>
        ),
      },
      {
        accessorKey: 'subject',
        header: 'Supplier Email & Attachment',
        cell: ({ row }) => (
          <div className="min-w-[250px]">
            <div className="font-medium text-slate-900">{row.original.subject}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              From: {row.original.senderEmail} • {row.original.supplierName} ({row.original.contractNumber})
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-blue-700">
              {row.original.attachmentName} ({row.original.attachmentType} • {row.original.classification})
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'receivedAt',
        header: 'Received (UTC)',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.receivedAt)}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Capture State',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        id: 'actions',
        header: 'Evidence Action',
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5">
            <Button
              size="sm"
              variant="outline"
              disabled={busyId === row.original.id}
              onClick={() => handleRouteEmail(row.original)}
            >
              Extract Attachment
            </Button>
            <Button size="sm" variant="ghost" onClick={() => navigate('/documents')}>
              Queue
            </Button>
          </div>
        ),
      },
    ],
    [busyId, handleRouteEmail, navigate]
  )

  return (
    <div className="space-y-6">
      {/* Category Filter Pills */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Enterprise Integration Catalogue ({connectors.length} Connectors)
          </h3>
          <p className="text-xs text-slate-500">
            ERP (SAP S/4HANA, SAP ECC, Oracle, Dynamics), Procurement/CLM/WMS/QMS/CMMS, Email (Outlook, Gmail), Cloud Storage (SharePoint, OneDrive), and SFTP/Webhook/File channels.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {CATEGORIES.map((cat) => (
            <Button
              key={cat}
              size="sm"
              variant={category === cat ? 'default' : 'outline'}
              onClick={() => setCategory(cat)}
              className="h-7.5 text-xs"
            >
              {cat === 'ALL' ? `All (${connectors.length})` : cat}
            </Button>
          ))}
        </div>
      </div>

      {/* Connector Grid */}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {filteredConnectors.map((conn) => {
          const needsReconnect =
            conn.status === 'Simulated — Credential Expired' || conn.status === 'Disconnected'
          return (
            <Card key={conn.id} className="flex flex-col justify-between">
              <CardHeader className="pb-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-mono text-[11px] font-semibold text-slate-400">
                      {conn.connectorCode} • {conn.category}
                    </div>
                    <CardTitle className="mt-1 text-sm">{conn.providerName}</CardTitle>
                    <CardDescription>{conn.domain}</CardDescription>
                  </div>
                  <StatusBadge status={conn.status} />
                </div>
              </CardHeader>
              <CardContent className="space-y-3 pt-0">
                <div className="grid grid-cols-2 gap-2 rounded-md border border-slate-100 bg-slate-50/70 p-2.5 text-xs">
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-slate-400">Last Sync</div>
                    <div className="mt-0.5 font-mono text-[11px] font-medium text-slate-800 tabular-nums">
                      {conn.lastSyncAt ? formatDateTime(conn.lastSyncAt) : 'Never synced'}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-slate-400">Schedule / Rows</div>
                    <div className="mt-0.5 text-[11px] font-medium text-slate-800 tabular-nums">
                      {conn.syncSchedule} ({formatNumber(conn.recordsSyncedLastRun)})
                    </div>
                  </div>
                </div>

                <div className="text-[11px] text-slate-600 space-y-0.5">
                  <div>
                    <span className="text-slate-400">Auth:</span>{' '}
                    <strong className="font-medium text-slate-800">{conn.authMethod}</strong>
                  </div>
                  {conn.credentialExpiresAt && (
                    <div>
                      <span className="text-slate-400">Credential Expiry:</span>{' '}
                      <span
                        className={`font-mono ${
                          conn.status === 'Simulated — Credential Expired'
                            ? 'font-semibold text-red-700'
                            : 'text-slate-700'
                        }`}
                      >
                        {formatDate(conn.credentialExpiresAt)}
                      </span>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap gap-1">
                  {conn.dataEntities.map((entity) => (
                    <Badge key={entity} variant="slate">
                      {entity}
                    </Badge>
                  ))}
                </div>

                {conn.lastError && (
                  <div className="flex items-start gap-1.5 rounded border border-red-200 bg-red-50/70 p-2 text-[11px] text-red-800">
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
                    <span>{conn.lastError}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => openConfigure(conn)}
                    className="h-7.5 text-xs"
                  >
                    <Settings2 className="h-3 w-3" />
                    Configure
                  </Button>
                  {needsReconnect ? (
                    <Button
                      size="sm"
                      disabled={!canConfigure || busyId === conn.id}
                      onClick={() => handleReconnect(conn)}
                      className="h-7.5 text-xs"
                    >
                      <Plug className="h-3 w-3" />
                      Reconnect
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!canSync || busyId === conn.id}
                      onClick={() => handleTestLiveSync(conn)}
                      className="h-7.5 text-xs"
                    >
                      <RefreshCw className="h-3 w-3" />
                      Test Live Sync
                    </Button>
                  )}
                  {conn.status !== 'Disconnected' && conn.status !== 'Planned (Not Configured)' && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!canConfigure}
                      onClick={() => setDisconnectTarget(conn)}
                      className="h-7.5 text-xs text-red-700 hover:bg-red-50 hover:text-red-800 ml-auto"
                    >
                      <PowerOff className="h-3 w-3" />
                      Revoke
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          )
        })}
      </div>

      {/* Email & Attachment Ingestion Feed (Outlook / Gmail) */}
      <div className="space-y-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Mail className="h-4 w-4 text-blue-700" />
            Supplier Email & Attachment Capture Feed (Outlook / Gmail — Simulated)
          </h3>
          <p className="text-xs text-slate-500">
            Automatically classifies supplier invoices, credit notes, and metrology attachments arriving in monitored mailboxes and routes them to the Document Intelligence queue.
          </p>
        </div>
        <DataTable columns={emailColumns} data={emails} pageSize={6} />
      </div>

      {/* Connector Configuration Dialog */}
      <Dialog open={!!editing} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="max-w-xl">
          {editing && (
            <>
              <DialogHeader>
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {editing.connectorCode}
                  </span>
                  <StatusBadge status={editing.status} />
                </div>
                <DialogTitle>Configure {editing.providerName}</DialogTitle>
                <DialogDescription>
                  Simulated connector blueprint — live external credential vaulting and execution require the planned FastAPI backend.
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-4">
                <FormField label="Service Endpoint / Host URL" htmlFor="connEndpoint" required>
                  <Input
                    id="connEndpoint"
                    className="font-mono text-xs"
                    value={endpointUrl}
                    onChange={(e) => setEndpointUrl(e.target.value)}
                  />
                </FormField>

                <div className="grid gap-4 sm:grid-cols-2">
                  <FormField label="Authentication Method" required>
                    <Select value={authMethod} onValueChange={(v) => setAuthMethod(v as AuthMethod)}>
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="OAuth 2.0 Client Credentials">OAuth 2.0 Client Credentials</SelectItem>
                        <SelectItem value="OAuth 2.0 Delegated Mailbox">OAuth 2.0 Delegated Mailbox</SelectItem>
                        <SelectItem value="API Key + HMAC Signature">API Key + HMAC Signature</SelectItem>
                        <SelectItem value="SSH Key / SFTP">SSH Key / SFTP</SelectItem>
                        <SelectItem value="Basic / Service Principal">Basic / Service Principal</SelectItem>
                        <SelectItem value="None (Manual Upload)">None (Manual Upload)</SelectItem>
                      </SelectContent>
                    </Select>
                  </FormField>

                  <FormField label="Synchronization Mode" required>
                    <Select
                      value={syncMode}
                      onValueChange={(v) => setSyncMode(v as EnterpriseConnector['syncMode'])}
                    >
                      <SelectTrigger>
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="Initial + Incremental">Initial + Incremental</SelectItem>
                        <SelectItem value="Event Webhook + Incremental">Event Webhook + Incremental</SelectItem>
                        <SelectItem value="Scheduled Pull">Scheduled Pull</SelectItem>
                        <SelectItem value="On-Demand">On-Demand</SelectItem>
                      </SelectContent>
                    </Select>
                  </FormField>
                </div>

                <FormField label="Read-Only Permission Scope" htmlFor="connScope" required>
                  <Input
                    id="connScope"
                    className="font-mono text-xs"
                    value={permissionScope}
                    onChange={(e) => setPermissionScope(e.target.value)}
                  />
                </FormField>

                <FormField label="Sync Schedule" htmlFor="connSched" required>
                  <Input
                    id="connSched"
                    value={syncSchedule}
                    onChange={(e) => setSyncSchedule(e.target.value)}
                  />
                </FormField>

                <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 space-y-1">
                  <div className="font-semibold text-slate-900">
                    Active Scope: {editing.selectedSupplierCount} Suppliers •{' '}
                    {editing.selectedPlants.length} Manufacturing Plant(s)
                  </div>
                  <div>{editing.selectedPlants.join(', ') || 'All plants (unrestricted)'}</div>
                </div>
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setEditing(null)}>
                  Cancel
                </Button>
                <Button
                  variant="outline"
                  onClick={() => handleTestLiveSync(editing)}
                  disabled={busyId === editing.id}
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Test Connection
                </Button>
                <Button onClick={handleSaveConfig} disabled={!canConfigure || busyId === editing.id}>
                  Save Connector Config
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <ConfirmActionDialog
        open={!!disconnectTarget}
        onOpenChange={(open) => !open && setDisconnectTarget(null)}
        title={`Revoke & Disconnect ${disconnectTarget?.providerName ?? ''}?`}
        description="This immediately suspends scheduled pulls and revokes stored connector credentials."
        consequenceNote="Disconnecting a connector halts new ingestion from this source without deleting historical evidence or marking suppliers non-compliant."
        confirmLabel="Revoke Access"
        tone="destructive"
        isLoading={!!disconnectTarget && busyId === disconnectTarget.id}
        onConfirm={handleConfirmDisconnect}
      />
    </div>
  )
}
