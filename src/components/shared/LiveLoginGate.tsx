import * as React from 'react'
import { AlertCircle, CheckCircle2, Lock, Server, ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  checkFastApiHealth,
  getStoredBackendConnection,
  setStoredBackendConnection,
} from '@/services/apiClient'

interface LiveLoginGateProps {
  onLogin: (apiBaseUrl: string, email: string, password: string) => Promise<void>
}

const DEV_ACCOUNTS = [
  {
    email: 'c.alvarez@apex-manufacturing.com',
    label: 'Catherine Alvarez',
    role: 'VP Procurement · Apex Manufacturing',
  },
  {
    email: 'm.klein@apex-manufacturing.com',
    label: 'Marcus Klein',
    role: 'Compliance Auditor · Apex Manufacturing',
  },
  {
    email: 'r.sterling@apex-manufacturing.com',
    label: 'Richard Sterling',
    role: 'Finance Controller · Apex Manufacturing',
  },
  {
    email: 's.lindholm@apex-manufacturing.com',
    label: 'Sophia Lindholm',
    role: 'Org Admin · Apex Manufacturing',
  },
  {
    email: 'e.vance@apex-aerospace.com',
    label: 'Elena Vance',
    role: 'VP Procurement · Apex Aerospace (Tenant B)',
  },
] as const

export function LiveLoginGate({ onLogin }: LiveLoginGateProps) {
  const initialConn = React.useMemo(() => getStoredBackendConnection(), [])
  const [apiBaseUrl, setApiBaseUrl] = React.useState(initialConn.apiBaseUrl)
  const [email, setEmail] = React.useState('c.alvarez@apex-manufacturing.com')
  const [password, setPassword] = React.useState('SupplierControl2026!')
  const [submitting, setSubmitting] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [health, setHealth] = React.useState<{ ok: boolean; message: string } | null>(null)

  React.useEffect(() => {
    let active = true
    checkFastApiHealth(apiBaseUrl).then((res) => {
      if (active) setHealth({ ok: res.ok, message: res.message })
    })
    return () => {
      active = false
    }
  }, [apiBaseUrl])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const cleanedUrl = apiBaseUrl.trim()
      setStoredBackendConnection({ apiBaseUrl: cleanedUrl, useMockData: false })
      await onLogin(cleanedUrl, email.trim(), password)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md space-y-5">
        <div className="flex flex-col items-center text-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-slate-900 text-white shadow-sm">
            <ShieldCheck className="h-6 w-6 text-blue-400" />
          </div>
          <h1 className="mt-3 text-xl font-semibold text-slate-900 tracking-tight">
            Supplier Contract Control
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            Agentic Platform for Supplier Contract Compliance &amp; Assurance
          </p>
        </div>

        <Card className="border-slate-200 shadow-sm">
          <CardHeader className="pb-4">
            <CardTitle className="text-base">Sign in to Live FastAPI Backend</CardTitle>
            <CardDescription className="text-xs">
              Authenticate against PostgreSQL (JWT + RLS tenant isolation). Mock data mode is disabled.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {health && (
              <div
                className={`flex items-start gap-2 rounded-md border px-3 py-2 text-xs ${
                  health.ok
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-amber-200 bg-amber-50 text-amber-800'
                }`}
              >
                {health.ok ? (
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                ) : (
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                )}
                <span>{health.message}</span>
              </div>
            )}

            {error && (
              <div className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-medium text-slate-700 flex items-center gap-1.5">
                  <Server className="h-3.5 w-3.5 text-slate-400" />
                  FastAPI Base URL
                </label>
                <Input
                  type="url"
                  value={apiBaseUrl}
                  onChange={(e) => setApiBaseUrl(e.target.value)}
                  required
                  className="font-mono text-xs"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-medium text-slate-700">Email Address</label>
                <Input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  autoComplete="username"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-medium text-slate-700 flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-slate-400" />
                  Password
                </label>
                <Input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="current-password"
                />
              </div>

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? 'Signing in...' : 'Sign In'}
              </Button>
            </form>

            <div className="border-t border-slate-100 pt-3">
              <div className="text-[11px] font-medium text-slate-500 mb-2">
                Seeded PostgreSQL Accounts (click to fill)
              </div>
              <div className="space-y-1">
                {DEV_ACCOUNTS.map((acct) => (
                  <button
                    key={acct.email}
                    type="button"
                    onClick={() => {
                      setEmail(acct.email)
                      setPassword('SupplierControl2026!')
                    }}
                    className={`w-full flex items-center justify-between rounded border px-2.5 py-1.5 text-left text-xs transition-colors cursor-pointer ${
                      email === acct.email
                        ? 'border-blue-300 bg-blue-50/70 text-blue-900'
                        : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    <span className="font-medium">{acct.label}</span>
                    <span className="text-[11px] text-slate-500">{acct.role}</span>
                  </button>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
