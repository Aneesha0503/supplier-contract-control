import * as React from 'react'
import { cn } from '@/lib/utils'

export interface PropertyItem {
  label: string
  value: React.ReactNode
  mono?: boolean
}

export function DetailPropertyGrid({
  items,
  columns = 2,
  className,
}: {
  items: PropertyItem[]
  columns?: 2 | 3 | 4
  className?: string
}) {
  const colClass =
    columns === 4
      ? 'sm:grid-cols-2 lg:grid-cols-4'
      : columns === 3
        ? 'sm:grid-cols-2 lg:grid-cols-3'
        : 'sm:grid-cols-2'

  return (
    <dl className={cn('grid gap-x-6 gap-y-4', colClass, className)}>
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
            {item.label}
          </dt>
          <dd
            className={cn(
              'mt-1 text-sm font-medium text-slate-900 break-words',
              item.mono && 'font-mono text-xs'
            )}
          >
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  )
}
