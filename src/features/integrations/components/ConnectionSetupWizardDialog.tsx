import * as React from 'react'
import {
  AlertCircle,
  CheckCircle2,
  KeyRound,
  Lock,
  Play,
  Server,
  ShieldCheck,
} from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import { useToast } from '@/components/shared/ToastProvider'
import type {
  ConnectionTestResult,
  ConnectorCatalogItem,
} from '@/types/integrations'

interface ConnectionSetupWizardDialogProps {
  item: ConnectorCatalogItem | null
  organizationLabel: string
  open: boolean
  onOpenChange: (open: boolean) => void
  onSaved: () => void
}

const STEPS = [
  { id: 1, label: '1. Basic Config' },
  { id: 2, label: '2. Authentication' },
  { id: 3, label: '3. Tenant Scope' },
  { id: 4, label: '4. Test Connection' },
  { id: 5, label: '5. Save' },
] as const

export function ConnectionSetupWizardDialog({
  item,
  organizationLabel,
  open,
  onOpenChange,
  onSaved,
}: ConnectionSetupWizardDialogProps) {
  const { notify } = useToast()
  const [step, setStep] = React.useState<number>(1)
  const [connectionName, setConnectionName] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [apiBaseUrl, setApiBaseUrl] = React.useState('')
  const [apiKey, setApiKey] = React.useState('')
  const [externalTenantRef, setExternalTenantRef] = React.useState('org-helios-mfg-001')
  const [testing, setTesting] = React.useState(false)
  const [saving, setSaving] = React.useState(false)
  const [testResult, setTestResult] = React.useState<ConnectionTestResult | null>(null)
  const [formError, setFormError] = React.useState<string | null>(null)

  const isEdit = Boolean(item?.connection)

  React.useEffect(() => {
    if (!open || !item) return
    setStep(1)
    setConnectionName(item.connection?.connectionName || `${item.displayName} Production Connection`)
    setDescription(item.connection?.description || item.description)
    setApiBaseUrl(item.connection?.apiBaseUrl || item.defaultInternalUrl)
    setExternalTenantRef(item.connection?.externalTenantRef || 'org-helios-mfg-001')
    // Never pre-populate or persist credentials in browser state/storage
    setApiKey('')
    setTestResult(null)
    setFormError(null)
  }, [open, item])

  // Clear credential immediately when dialog closes
  const handleClose = (nextOpen: boolean) => {
    if (!nextOpen) {
      setApiKey('')
      setTestResult(null)
      setFormError(null)
    }
    onOpenChange(nextOpen)
  }

  if (!item) return null

  const canAdvanceFromStep1 = connectionName.trim().length >= 2 && apiBaseUrl.trim().length >= 8
  const canAdvanceFromStep2 = isEdit ? true : apiKey.trim().length >= 4
  const canAdvanceFromStep3 = externalTenantRef.trim().length >= 2

  const handleTestConnection = async () => {
    setTesting(true)
    setFormError(null)
    try {
      let res
      if (apiKey.trim().length >= 4) {
        res = await integrationsApi.testDraftConnection({
          sourceSystemCode: item.sourceSystemCode,
          apiBaseUrl: apiBaseUrl.trim(),
          apiKey: apiKey.trim(),
          externalTenantRef: externalTenantRef.trim(),
        })
      } else if (item.connection) {
        res = await integrationsApi.testConnection(item.connection.connectionId)
      } else {
        setFormError('Enter an API key in Step 2 before running Test Connection.')
        return
      }
      setTestResult(res.data)
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      setFormError(`${norm.userMessage} (${norm.code})`)
    } finally {
      setTesting(false)
    }
  }

  const handleSave = async () => {
    setSaving(true)
    setFormError(null)
    try {
      if (item.connection) {
        await integrationsApi.updateConnection(item.connection.connectionId, {
          connectionName: connectionName.trim(),
          description: description.trim(),
          apiBaseUrl: apiBaseUrl.trim(),
          externalTenantRef: externalTenantRef.trim(),
          ...(apiKey.trim() ? { apiKey: apiKey.trim() } : {}),
        })
        notify({
          tone: 'success',
          title: `${item.displayName} Connection Updated`,
          description: apiKey.trim()
            ? 'Configuration updated and server-side credential rotated securely.'
            : 'Configuration saved securely on the SCC backend.',
        })
      } else {
        const created = await integrationsApi.createConnection({
          sourceSystemCode: item.sourceSystemCode,
          connectionName: connectionName.trim(),
          description: description.trim(),
          apiBaseUrl: apiBaseUrl.trim(),
          apiKey: apiKey.trim(),
          externalTenantRef: externalTenantRef.trim(),
        })
        if (testResult?.outcome === 'SUCCESS') {
          // Immediately run backend saved-connection test to promote CONFIGURED -> CONNECTED
          await integrationsApi.testConnection(created.data.connectionId)
        }
        notify({
          tone: 'success',
          title: `${item.displayName} Connected`,
          description: 'Credentials encrypted at rest on the SCC backend. No business data has been ingested.',
        })
      }
      setApiKey('')
      onSaved()
      handleClose(false)
    } catch (err) {
      const norm = normalizeIntegrationsError(err)
      setFormError(`${norm.userMessage} (${norm.code})`)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Server className="h-4 w-4 text-blue-600" />
            {isEdit ? `Configure ${item.displayName}` : `Connect ${item.displayName}`}
            <Badge variant="slate" className="ml-1 text-[11px]">
              {item.category}
            </Badge>
          </DialogTitle>
          <DialogDescription>
            Connection management only — credentials are encrypted server-side and never stored in browser storage. No business data is ingested during setup.
          </DialogDescription>
        </DialogHeader>

        {/* Step Indicator */}
        <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-3">
          {STEPS.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => setStep(s.id)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                step === s.id
                  ? 'bg-blue-600 text-white'
                  : step > s.id
                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                    : 'bg-slate-100 text-slate-600'
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        <div className="space-y-4 py-2 text-sm">
          {step === 1 && (
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Source System</label>
                <Input value={`${item.displayName} (${item.sourceSystemCode})`} disabled className="bg-slate-50" />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Connection Name</label>
                <Input
                  value={connectionName}
                  onChange={(e) => setConnectionName(e.target.value)}
                  placeholder={`${item.displayName} Production`}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Description</label>
                <Input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Purpose and operational scope"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Backend Service API Base URL (Trusted Docker Network)
                </label>
                <Input
                  value={apiBaseUrl}
                  onChange={(e) => setApiBaseUrl(e.target.value)}
                  placeholder={item.defaultInternalUrl}
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Trusted internal PoC endpoint: <code>{item.defaultInternalUrl}</code>. Arbitrary localhost or private-network URLs are blocked by SSRF protection.
                </p>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                  <KeyRound className="h-3.5 w-3.5 text-blue-600" />
                  Provider Authentication Mechanism: <code>{item.authMethod}</code>
                </div>
                <p className="mt-1 text-slate-600">
                  {item.displayName} authenticates server-to-server requests using the{' '}
                  <code>{item.authHeaderName}</code> header paired with <code>{item.tenantHeaderName}</code>.
                </p>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  {isEdit ? 'Rotate API Key (leave blank to keep existing encrypted key)' : 'Source System API Key'}
                </label>
                <Input
                  type="password"
                  autoComplete="off"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={isEdit ? '•••••••• (encrypted on server — enter new key to rotate)' : 'Enter provider API key'}
                />
                <p className="mt-1 flex items-center gap-1 text-[11px] text-slate-500">
                  <Lock className="h-3 w-3" />
                  Encrypted at rest on SCC backend (HMAC-SHA256-CTR-ETM-V1). Never returned in API responses or stored in browser storage.
                </p>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-3">
              <div className="rounded-md border border-blue-200 bg-blue-50/70 p-3 text-xs text-blue-900">
                <div className="flex items-center gap-1.5 font-semibold">
                  <ShieldCheck className="h-4 w-4 text-blue-600" />
                  Authenticated SCC Organization Scope
                </div>
                <p className="mt-1">
                  This connection will be owned exclusively by <strong>{organizationLabel}</strong> and enforced by PostgreSQL Row-Level Security (RLS).
                </p>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  External Source Tenant ID ({item.tenantHeaderName})
                </label>
                <Input
                  value={externalTenantRef}
                  onChange={(e) => setExternalTenantRef(e.target.value)}
                  placeholder="org-helios-mfg-001"
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Validated by the SCC backend during Test Connection against the source provider&apos;s tenant allowlist.
                </p>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="space-y-3">
              <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <div className="font-semibold text-slate-900">Backend-to-Backend Verification Checks</div>
                <p className="mt-1 text-slate-600">
                  Clicking <strong>Test Connection</strong> performs a read-only server-side check of{' '}
                  <code>/health</code>, <code>/openapi.json</code> (API version &amp; capabilities), and authenticated{' '}
                  <code>/api/v1/metadata</code>. Zero business records are ingested.
                </p>
              </div>

              <Button
                type="button"
                variant="outline"
                onClick={handleTestConnection}
                disabled={testing}
                className="w-full justify-center gap-2"
              >
                <Play className="h-3.5 w-3.5" />
                {testing ? 'Testing Connection via SCC Backend...' : 'Test Connection'}
              </Button>

              {testResult && (
                <div
                  className={`rounded-md border p-3 text-xs ${
                    testResult.outcome === 'SUCCESS'
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                      : 'border-amber-200 bg-amber-50 text-amber-900'
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold">
                    {testResult.outcome === 'SUCCESS' ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    ) : (
                      <AlertCircle className="h-4 w-4 text-amber-600" />
                    )}
                    Outcome: {testResult.outcome}
                  </div>
                  <p className="mt-1">{testResult.message}</p>
                  {testResult.apiVersion && (
                    <p className="mt-1 text-[11px] opacity-80">
                      API Version: v{testResult.apiVersion} | Capabilities Verified: {testResult.capabilitiesVerified ? 'Yes' : 'No'}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}

          {step === 5 && (
            <div className="space-y-2 rounded-md border border-slate-200 bg-slate-50 p-4 text-xs">
              <div className="font-semibold text-slate-900">Review Connection Configuration</div>
              <div className="grid grid-cols-2 gap-y-1.5 pt-1">
                <span className="text-slate-500">Source System:</span>
                <span className="font-medium text-slate-900">{item.displayName} ({item.sourceSystemCode})</span>
                <span className="text-slate-500">Connection Name:</span>
                <span className="font-medium text-slate-900">{connectionName}</span>
                <span className="text-slate-500">Service Endpoint:</span>
                <span className="font-mono text-slate-900">{apiBaseUrl}</span>
                <span className="text-slate-500">Authentication:</span>
                <span className="font-medium text-slate-900">
                  {item.authMethod} ({apiKey.trim() ? 'New key ready to encrypt' : 'Existing encrypted key retained'})
                </span>
                <span className="text-slate-500">External Tenant Ref:</span>
                <span className="font-mono text-slate-900">{externalTenantRef}</span>
                <span className="text-slate-500">Last Test Outcome:</span>
                <span className="font-medium text-slate-900">{testResult?.outcome ?? 'Not yet tested (will save as CONFIGURED)'}</span>
              </div>
            </div>
          )}

          {formError && (
            <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {formError}
            </div>
          )}
        </div>

        <DialogFooter className="flex items-center justify-between gap-2 sm:justify-between">
          <Button
            type="button"
            variant="ghost"
            onClick={() => (step > 1 ? setStep(step - 1) : handleClose(false))}
          >
            {step > 1 ? 'Back' : 'Cancel'}
          </Button>
          <div className="flex gap-2">
            {step < 5 ? (
              <Button
                type="button"
                onClick={() => setStep(step + 1)}
                disabled={
                  (step === 1 && !canAdvanceFromStep1) ||
                  (step === 2 && !canAdvanceFromStep2) ||
                  (step === 3 && !canAdvanceFromStep3)
                }
              >
                Next
              </Button>
            ) : (
              <Button
                type="button"
                onClick={handleSave}
                disabled={saving || !canAdvanceFromStep1 || !canAdvanceFromStep2 || !canAdvanceFromStep3}
              >
                {saving ? 'Saving...' : isEdit ? 'Save Changes' : 'Save Connection'}
              </Button>
            )}
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
