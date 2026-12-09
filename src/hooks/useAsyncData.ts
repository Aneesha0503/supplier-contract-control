import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '@/types/api'

export interface AsyncDataState<T> {
  data: T | null
  isLoading: boolean
  error: ApiError | Error | null
  refetch: () => void
}

export function useAsyncData<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[] = []
): AsyncDataState<T> {
  const [data, setData] = useState<T | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(true)
  const [error, setError] = useState<ApiError | Error | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  const refetch = useCallback(() => {
    setReloadTick((t) => t + 1)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    setError(null)

    fetcher(controller.signal)
      .then((result) => {
        if (!active) return
        setData(result)
        setIsLoading(false)
      })
      .catch((err: unknown) => {
        if (!active) return
        if (err instanceof DOMException && err.name === 'AbortError') return
        setError(err instanceof Error ? err : new Error('Unexpected data loading error'))
        setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, reloadTick])

  return { data, isLoading, error, refetch }
}
