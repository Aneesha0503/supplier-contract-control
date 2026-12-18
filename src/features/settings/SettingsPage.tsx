import * as React from 'react'
import { useSearchParams } from 'react-router-dom'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Activity, AlertCircle, CheckCircle2, KeyRound, LogOut, Save, Server } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { FormField } from '@/components/shared/FormField'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ComplianceRulesTab } from './components/ComplianceRulesTab'
import { DataSourcesIntegrationsTab } from './components/DataSourcesIntegrationsTab'
import { DataMappingQualityTab } from './components/DataMappingQualityTab'
import { OrganizationGovernanceTab } from './components/OrganizationGovernanceTab'
import { useAsyncData } from '@/hooks/useAsyncData'
import { governanceService } from '@/services/governanceService'
import {
  checkFastApiHealth,
  getStoredAuthSession,
  loginFastApi,
  logoutFastApi,
  type FastApiAuthSession,
} from '@/services/apiClient'
import {
  platformSettingsSchema,
  type PlatformSettingsFormValues,
} from './schemas/settingsSchema'

export function SettingsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const { notify } = useToast()
  const activeTab = searchParams.get('tab') || 'platform'
  const [healthResult, setHealthResult] = React.useState<{
    ok: boolean
    message: string
  } | null>(null)
  const [testingHealth, setTestingHealth] = React.useState(false)
  const [liveSession, setLiveSession] = React.useState<FastApiAuthSession | null>(() =>
    getStoredAuthSession()
  )
  const [loginEmail, setLoginEmail] = React.useState('c.alvarez@apex-manufacturing.com')
  const [loginPassword, setLoginPassword] = React.useState('SupplierControl2026!')
  const [signingIn, setSigningIn] = React.useState(false)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => governanceService.getSettings(signal).then((res) => res.data),
    []
  )

  const {
    register,
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<PlatformSettingsFormValues>({
    resolver: zodResolver(platformSettingsSchema),
  })

  React.useEffect(() => {
    if (data) {
      reset(data)
    }
  }, [data, reset])

  const apiBaseUrl = watch('apiBaseUrl')

  const handleHealthCheck = async () => {
    if (!apiBaseUrl) return
    setTestingHealth(true)
    setHealthResult(null)
    const result = await checkFastApiHealth(apiBaseUrl)
    setHealthResult({ ok: result.ok, message: result.message })
    setTestingHealth(false)
  }

  const handleLiveSignIn = async () => {
    const targetUrl = apiBaseUrl || 'http://localhost:8000/api/v1'
    setSigningIn(true)
    try {
      const session = await loginFastApi(targetUrl, loginEmail, loginPassword)
      setLiveSession(session)
      notify({
        tone: 'success',
        title: 'FastAPI JWT Session Active',
        description: `Signed in as ${session.user.name} (${session.user.roleLabel}).`,
      })
    } catch (err) {
      notify({
        tone: 'error',
        title: 'FastAPI Sign-In Failed',
        description: err instanceof Error ? err.message : 'Unable to authenticate with FastAPI.',
      })
    } finally {
      setSigningIn(false)
    }
  }

  const handleLiveSignOut = async () => {
    await logoutFastApi(apiBaseUrl || 'http://localhost:8000/api/v1')
    setLiveSession(null)
    notify({
      tone: 'info',
      title: 'FastAPI Session Revoked',
      description: 'Revoked JWT server-side and cleared browser storage.',
    })
  }

  const onSubmit = async (values: PlatformSettingsFormValues) => {
    try {
      const res = await governanceService.saveSettings(values)
      reset(res.data)
      notify({
        tone: 'success',
        title: 'Settings Saved',
        description: `Updated configuration via ${res.meta.source}.`,
      })
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Failed to Save Settings',
        description: err instanceof Error ? err.message : 'Unable to persist configuration.',
      })
    }
  }

  return (
    <div>
      <PageHeader
        title="Settings"
        description="Configure FastAPI backend integration, deterministic compliance rules & tolerances, and enterprise data source connectors."
      />

      <Tabs
        value={activeTab}
        onValueChange={(next) => setSearchParams(next === 'platform' ? {} : { tab: next })}
      >
        <TabsList>
          <TabsTrigger value="platform">Platform & FastAPI</TabsTrigger>
          <TabsTrigger value="org">Organization & Access</TabsTrigger>
          <TabsTrigger value="integrations">Continuous Monitoring & Integrations</TabsTrigger>
          <TabsTrigger value="mapping">Data Mapping & Quality</TabsTrigger>
          <TabsTrigger value="rules">Compliance Rules & Tolerances</TabsTrigger>
        </TabsList>

        <TabsContent value="platform">
          {isLoading ? (
            <LoadingState variant="detail" />
          ) : error ? (
            <ErrorState error={error} onRetry={refetch} />
          ) : (
            <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-6 max-w-4xl">
          {/* FastAPI Integration Card */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Server className="h-4 w-4 text-blue-700" />
                Python FastAPI Backend Integration
              </CardTitle>
              <CardDescription>
                Switch between the local synthetic manufacturing repository and a live Python FastAPI REST service.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-3">
                <FormField
                  label="FastAPI Base URL"
                  htmlFor="apiBaseUrl"
                  required
                  error={errors.apiBaseUrl?.message}
                  className="sm:col-span-2"
                >
                  <Input
                    id="apiBaseUrl"
                    placeholder="http://localhost:8000/api/v1"
                    className="font-mono text-xs"
                    {...register('apiBaseUrl')}
                  />
                </FormField>

                <div className="flex items-end">
                  <Button
                    type="button"
                    variant="outline"
                    className="w-full"
                    disabled={testingHealth}
                    onClick={handleHealthCheck}
                  >
                    <Activity className="h-3.5 w-3.5" />
                    {testingHealth ? 'Checking /health...' : 'Test FastAPI Health'}
                  </Button>
                </div>
              </div>

              {healthResult && (
                <div
                  className={`flex items-start gap-2.5 rounded-md border p-3 text-xs ${
                    healthResult.ok
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      : 'border-red-200 bg-red-50 text-red-800'
                  }`}
                >
                  {healthResult.ok ? (
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  ) : (
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                  )}
                  <span>{healthResult.message}</span>
                </div>
              )}

              <label className="flex items-start gap-2.5 rounded-md border border-slate-200 bg-slate-50/70 p-3 cursor-pointer">
                <input
                  type="checkbox"
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-blue-700 focus:ring-blue-600"
                  {...register('useMockData')}
                />
                <span className="text-xs">
                  <strong className="block text-slate-900">Use Local Mock Manufacturing Repository</strong>
                  <span className="text-slate-500">
                    Uncheck to direct all service requests to the configured FastAPI backend URL. Unreachable endpoints will surface explicit API error states.
                  </span>
                </span>
              </label>

              {/* FastAPI Live JWT Session */}
              <div className="rounded-md border border-slate-200 bg-white p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                    <KeyRound className="h-3.5 w-3.5 text-blue-700" />
                    FastAPI Live JWT Session (Milestone 1 Multi-Tenant Auth)
                  </div>
                  {liveSession ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700 border border-emerald-200">
                      Authenticated: {liveSession.user.name} ({liveSession.user.roleLabel})
                    </span>
                  ) : (
                    <span className="text-[11px] text-slate-500">Not signed in to FastAPI</span>
                  )}
                </div>

                {liveSession ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600">
                    <div>
                      <span className="font-medium text-slate-800">{liveSession.user.email}</span> · Tenant{' '}
                      <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px]">
                        {liveSession.user.organizationId}
                      </code>
                    </div>
                    <Button type="button" size="sm" variant="outline" onClick={handleLiveSignOut}>
                      <LogOut className="h-3.5 w-3.5" />
                      Sign Out JWT
                    </Button>
                  </div>
                ) : (
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Input
                      type="email"
                      value={loginEmail}
                      onChange={(e) => setLoginEmail(e.target.value)}
                      placeholder="user@apex-manufacturing.com"
                      className="text-xs"
                    />
                    <Input
                      type="password"
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                      placeholder="Password"
                      className="text-xs"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      disabled={signingIn}
                      onClick={handleLiveSignIn}
                    >
                      <KeyRound className="h-3.5 w-3.5" />
                      {signingIn ? 'Signing in...' : 'Sign In to FastAPI'}
                    </Button>
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          {/* Commercial Tolerance & Governance Rules */}
          <Card>
            <CardHeader>
              <CardTitle>Verification Tolerances & Approval Governance</CardTitle>
              <CardDescription>
                Default variance thresholds governing automated exception detection and recovery sign-off tiers.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <FormField
                  label="Price Variance Tolerance (%)"
                  htmlFor="priceVarianceTolerancePct"
                  required
                  error={errors.priceVarianceTolerancePct?.message}
                >
                  <Input
                    id="priceVarianceTolerancePct"
                    type="number"
                    step="0.05"
                    {...register('priceVarianceTolerancePct')}
                  />
                </FormField>

                <FormField
                  label="Quantity Shortfall Tolerance (%)"
                  htmlFor="quantityShortfallTolerancePct"
                  required
                  error={errors.quantityShortfallTolerancePct?.message}
                >
                  <Input
                    id="quantityShortfallTolerancePct"
                    type="number"
                    step="0.05"
                    {...register('quantityShortfallTolerancePct')}
                  />
                </FormField>

                <FormField
                  label="Auto-Escalation Threshold (USD)"
                  htmlFor="autoEscalateThresholdUsd"
                  required
                  error={errors.autoEscalateThresholdUsd?.message}
                >
                  <Input
                    id="autoEscalateThresholdUsd"
                    type="number"
                    step={1000}
                    {...register('autoEscalateThresholdUsd')}
                  />
                </FormField>

                <FormField
                  label="Dual-Approval Recovery Threshold (USD)"
                  htmlFor="dualApprovalThresholdUsd"
                  required
                  error={errors.dualApprovalThresholdUsd?.message}
                >
                  <Input
                    id="dualApprovalThresholdUsd"
                    type="number"
                    step={1000}
                    {...register('dualApprovalThresholdUsd')}
                  />
                </FormField>

                <FormField label="Default Reporting Currency" required error={errors.defaultCurrency?.message}>
                  <Controller
                    control={control}
                    name="defaultCurrency"
                    render={({ field }) => (
                      <Select value={field.value} onValueChange={field.onChange}>
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="USD">USD — US Dollar</SelectItem>
                          <SelectItem value="EUR">EUR — Euro</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  />
                </FormField>

                <FormField label="ERP / WMS / CMMS Sync Cadence" required error={errors.erpSyncSchedule?.message}>
                  <Controller
                    control={control}
                    name="erpSyncSchedule"
                    render={({ field }) => (
                      <Select value={field.value} onValueChange={field.onChange}>
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="Hourly">Hourly</SelectItem>
                          <SelectItem value="Every 4 Hours">Every 4 Hours</SelectItem>
                          <SelectItem value="Daily 02:00 UTC">Daily 02:00 UTC</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  />
                </FormField>
              </div>

              <div className="flex flex-col gap-2 pt-2 border-t border-slate-100">
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-slate-300 text-blue-700"
                    {...register('notifyProcurementLeads')}
                  />
                  Notify Category & Procurement Leads on High/Critical discrepancies
                </label>
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-slate-300 text-blue-700"
                    {...register('notifyPlantControllers')}
                  />
                  Notify Plant Controllers when AP invoice holds exceed dual-approval threshold
                </label>
              </div>
            </CardContent>
          </Card>

          <div className="flex items-center justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => data && reset(data)} disabled={!isDirty}>
              Discard Changes
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              <Save className="h-4 w-4" />
              {isSubmitting ? 'Saving...' : 'Save Platform Settings'}
            </Button>
          </div>
        </form>
      )}
        </TabsContent>

        <TabsContent value="org">
          <OrganizationGovernanceTab />
        </TabsContent>

        <TabsContent value="mapping">
          <DataMappingQualityTab />
        </TabsContent>

        <TabsContent value="rules">
          <ComplianceRulesTab />
        </TabsContent>

        <TabsContent value="integrations">
          <DataSourcesIntegrationsTab />
        </TabsContent>
      </Tabs>
    </div>
  )
}
