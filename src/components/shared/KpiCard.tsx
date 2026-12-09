import * as React from 'react'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

interface KpiCardProps {
  label: string
  value: string
  subtitle?: string
  icon?: React.ReactNode
  tone?: 'default' | 'blue' | 'emerald' | 'amber' | 'red'
  onClick?: () => void
}

const TONE_ICON_STYLES: Record<NonNullable<KpiCardProps['tone']>, string> = {
  default: 'bg-slate-100 text-slate-700',
  blue: 'bg-blue-50 text-blue-700',
  emerald: 'bg-emerald-50 text-emerald-700',
  amber: 'bg-amber-50 text-amber-700',
  red: 'bg-red-50 text-red-700',
}

export function KpiCard({
  label,
  value,
  subtitle,
  icon,
  tone = 'default',
  onClick,
}: KpiCardProps) {
  return (
    <Card
      onClick={onClick}
      className={cn(
        'transition-colors',
        onClick && 'cursor-pointer hover:border-slate-300 hover:bg-slate-50/40'
      )}
    >
      <CardContent className="p-4 sm:p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1.5">
            <p className="text-xs font-medium text-slate-500 truncate">{label}</p>
            <p className="text-2xl font-semibold tracking-tight text-slate-900 tabular-nums">
              {value}
            </p>
          </div>
          {icon && (
            <div
              className={cn(
                'flex h-9 w-9 shrink-0 items-center justify-center rounded-md',
                TONE_ICON_STYLES[tone]
              )}
            >
              {icon}
            </div>
          )}
        </div>
        {subtitle && <p className="mt-2.5 text-xs text-slate-500">{subtitle}</p>}
      </CardContent>
    </Card>
  )
}
