import * as React from 'react'
import { CheckCircle2, Layers, ShieldCheck } from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { apiRequest } from '@/services/apiClient'

interface NormalizationEntityReadiness {
  source_system: string
  entity_type: string
  normalizer_version: string
  supported_schema_versions: string[]
  target_canonical_table: string
  proposed_canonical_extension: string | null
}

interface NormalizationReadinessResponse {
  live_ingestion_enabled: boolean
  normalizer_count: number
  entities: NormalizationEntityReadiness[]
}

export function NormalizationReadinessPanel() {
  const [data, setData] = React.useState<NormalizationReadinessResponse | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    const controller = new AbortController()
    apiRequest<NormalizationReadinessResponse>('/integrations/normalization/readiness', {
      signal: controller.signal,
    })
      .then((res) => setData(res.data))
      .catch((err) => {
        if (controller.signal.aborted) return
        setError(err instanceof Error ? err.message : 'Normalization readiness metadata unavailable.')
      })
    return () => controller.abort()
  }, [])

  const grouped = React.useMemo(() => {
    const map: Record<string, NormalizationEntityReadiness[]> = {}
    for (const item of data?.entities ?? []) {
      map[item.source_system] = [...(map[item.source_system] ?? []), item]
    }
    return map
  }, [data])

  return (
    <Card className="border-slate-200">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm flex items-center gap-2">
              <Layers className="h-4 w-4 text-blue-700" />
              Structured Source Normalization Readiness
            </CardTitle>
            <CardDescription className="text-xs mt-0.5">
              Deterministic schema-to-canonical normalizer registry across all 4 source providers.
              Live source ingestion has not started.
            </CardDescription>
          </div>
          <span className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[11px] text-slate-700">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-700" />
            {data ? `${data.normalizer_count} Entity Normalizers Ready` : 'Loading Registry…'}
          </span>
        </div>
      </CardHeader>
      <CardContent className="pt-0">
        {error ? (
          <p className="text-xs text-slate-500">{error}</p>
        ) : !data ? (
          <p className="text-xs text-slate-500">Checking backend normalization registry…</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {Object.entries(grouped).map(([provider, items]) => (
              <div key={provider} className="rounded-md border border-slate-200 bg-slate-50/60 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-semibold text-slate-900">{provider}</span>
                  <span className="text-[11px] text-slate-500">
                    {items.length} entity families • Schema v1.0 / v1.1
                  </span>
                </div>
                <div className="space-y-1">
                  {items.map((ent) => (
                    <div
                      key={`${ent.source_system}-${ent.entity_type}`}
                      className="flex flex-wrap items-center justify-between gap-1 text-[11px] bg-white rounded border border-slate-200/80 px-2 py-1"
                    >
                      <span className="font-mono font-medium text-slate-800 flex items-center gap-1">
                        <CheckCircle2 className="h-3 w-3 text-emerald-600 shrink-0" />
                        {ent.entity_type}
                      </span>
                      <span className="font-mono text-[10px] text-slate-500">
                        {ent.proposed_canonical_extension
                          ? `Ext. proposed: ${ent.proposed_canonical_extension}`
                          : `Table: ${ent.target_canonical_table}`}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
