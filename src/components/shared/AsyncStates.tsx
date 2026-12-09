import * as React from 'react'
import { AlertTriangle, Inbox, Loader2, Lock, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { ApiError } from '@/types/api'

export function LoadingState({
  variant = 'table',
  rows = 6,
}: {
  variant?: 'dashboard' | 'table' | 'detail'
  rows?: number
}) {
  if (variant === 'dashboard') {
    return (
      <div className="space-y-6">
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Card key={i}>
              <CardContent className="p-5 space-y-3">
                <Skeleton className="h-3.5 w-28" />
                <Skeleton className="h-7 w-32" />
                <Skeleton className="h-3 w-40" />
              </CardContent>
            </Card>
          ))}
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardContent className="p-5 space-y-4">
              <Skeleton className="h-4 w-48" />
              <Skeleton className="h-64 w-full" />
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-5 space-y-4">
              <Skeleton className="h-4 w-40" />
              <Skeleton className="h-64 w-full" />
            </CardContent>
          </Card>
        </div>
      </div>
    )
  }

  if (variant === 'detail') {
    return (
      <div className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full rounded-lg" />
          ))}
        </div>
        <Skeleton className="h-10 w-80" />
        <Skeleton className="h-72 w-full rounded-lg" />
      </div>
    )
  }

  return (
    <Card>
      <CardContent className="p-5 space-y-3">
        <div className="flex items-center justify-between">
          <Skeleton className="h-9 w-64" />
          <Skeleton className="h-9 w-36" />
        </div>
        <div className="space-y-2.5 pt-2">
          {Array.from({ length: rows }).map((_, i) => (
            <Skeleton key={i} className="h-11 w-full" />
          ))}
        </div>
      </CardContent>
    </Card>
  )
}

export function EmptyState({
  title,
  description,
  icon,
  action,
}: {
  title: string
  description: string
  icon?: React.ReactNode
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
        {icon ?? <Inbox className="h-5 w-5" />}
      </div>
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-500">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorState({
  error,
  onRetry,
}: {
  error: Error | ApiError
  onRetry?: () => void
}) {
  const apiErr = error instanceof ApiError ? error : null

  return (
    <Card className="border-red-200 bg-red-50/40">
      <CardContent className="flex flex-col items-start gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-red-100 text-red-700">
            <AlertTriangle className="h-4.5 w-4.5" />
          </div>
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-red-900">Unable to load compliance data</h3>
              {apiErr && (
                <span className="rounded bg-red-100 px-1.5 py-0.5 font-mono text-[11px] font-medium text-red-800">
                  {apiErr.code} ({apiErr.status})
                </span>
              )}
            </div>
            <p className="text-xs text-red-800/90 max-w-2xl">{error.message}</p>
            {apiErr && (
              <p className="font-mono text-[11px] text-red-700/80">Endpoint: {apiErr.endpoint}</p>
            )}
          </div>
        </div>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry} className="border-red-300 bg-white">
            <RefreshCw className="h-3.5 w-3.5" />
            Retry Request
          </Button>
        )}
      </CardContent>
    </Card>
  )
}

export function PermissionNotice({
  actionLabel,
  requiredRoles,
}: {
  actionLabel: string
  requiredRoles: string
}) {
  return (
    <div className="flex items-start gap-2.5 rounded-md border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
      <div>
        <span className="font-semibold text-slate-900">Permission Restricted:</span> Your current
        role cannot <strong>{actionLabel}</strong>. Required role: {requiredRoles}.
      </div>
    </div>
  )
}

export function PendingProcessingBanner({
  title,
  description,
}: {
  title: string
  description: string
}) {
  return (
    <div className="flex items-start gap-3 rounded-md border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-950">
      <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-blue-700" />
      <div>
        <div className="font-semibold">{title}</div>
        <p className="mt-0.5 text-blue-900/80">{description}</p>
      </div>
    </div>
  )
}
