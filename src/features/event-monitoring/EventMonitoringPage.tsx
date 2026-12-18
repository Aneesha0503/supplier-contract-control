import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  Briefcase,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Database,
  FolderOpen,
  GitBranch,
  List,
  Mail,
  Network,
  Search,
  Sparkles,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { KpiCard } from '@/components/shared/KpiCard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { DetailPropertyGrid } from '@/components/shared/DetailPropertyGrid'
import { sccSourceAdapter } from '@/integrations/sccSourceAdapter'
import type { OrchestratedBusinessEvent } from '@/integrations/n8nOrchestrationAdapter'
import type { BusinessEventType } from '@/types/platformWorkspaces'

const EVENT_TYPES: BusinessEventType[] = [
  'Purchase Order Created',
  'Purchase Order Updated',
  'Goods Receipt Recorded',
  'Invoice Submitted',
  'Payment Processed',
  'Quality Inspection Failed',
  'Delivery Delayed',
  'Supplier Email Received',
  'Document Published',
  'Document Revised',
  'Obligation Due Approaching',
]

export function EventMonitoringPage() {
  const navigate = useNavigate()
  const [events, setEvents] = React.useState<readonly OrchestratedBusinessEvent[]>(() =>
    sccSourceAdapter.getOrchestratedEvents()
  )
  const workflows = sccSourceAdapter.getN8nWorkflows()
  const [search, setSearch] = React.useState('')
  const [typeFilter, setTypeFilter] = React.useState<string>('ALL')
  const [statusFilter, setStatusFilter] = React.useState<string>('ALL')
  const [workflowFilter, setWorkflowFilter] = React.useState<string>('ALL')
  const [viewMode, setViewMode] = React.useState<'table' | 'timeline'>('table')
  const [selectedEvent, setSelectedEvent] = React.useState<OrchestratedBusinessEvent | null>(null)

  React.useEffect(() => {
    return sccSourceAdapter.subscribe(() => {
      setEvents([...sccSourceAdapter.getOrchestratedEvents()])
    })
  }, [])

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    return events.filter((e) => {
      if (typeFilter !== 'ALL' && e.eventType !== typeFilter) return false
      if (statusFilter !== 'ALL' && e.processingStatus !== statusFilter) return false
      if (workflowFilter !== 'ALL' && e.n8nWorkflowId !== workflowFilter) return false
      if (q) {
        const hay = `${e.eventCode} ${e.eventType} ${e.sourceSystem} ${e.n8nWorkflowId} ${e.supplierName} ${e.relatedRef} ${e.summary}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [events, search, typeFilter, statusFilter, workflowFilter])

  const caseTriggeredCount = events.filter((e) => e.processingStatus === 'Case Triggered').length
  const actionRequiredCount = events.filter((e) => e.processingStatus === 'Action Required').length

  return (
    <div className="space-y-6">
      <PageHeader
        title="Event Monitoring"
        description="Business events routed from independent external source systems (ERP, Mail, QMS, Document DMS) into SCC through the planned n8n workflow orchestration boundary."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => navigate('/erp-simulator')}>
              <Database className="h-3.5 w-3.5 text-emerald-600" />
              ERP Sim
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/email-simulator')}>
              <Mail className="h-3.5 w-3.5 text-indigo-600" />
              Mail Sim
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/qms-simulator')}>
              <ClipboardCheck className="h-3.5 w-3.5 text-amber-600" />
              QMS Sim
            </Button>
            <Button variant="outline" size="sm" onClick={() => navigate('/document-simulator')}>
              <FolderOpen className="h-3.5 w-3.5 text-cyan-600" />
              DMS Sim
            </Button>
            <Button size="sm" onClick={() => navigate('/ai-assistant')}>
              <Sparkles className="h-3.5 w-3.5" />
              Ask AI
            </Button>
          </>
        }
      />

      {/* Summary Strip */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Orchestrated Events"
          value={String(events.length)}
          subtitle="Normalized via simulated n8n webhook bus"
          tone="blue"
          icon={<Activity className="h-4 w-4" />}
        />
        <KpiCard
          label="Cases Triggered"
          value={String(caseTriggeredCount)}
          subtitle="Routed to SCC Assurance Engine"
          tone="red"
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Action Required"
          value={String(actionRequiredCount)}
          subtitle="Pending analyst verification or AP hold review"
          tone="amber"
          icon={<Clock className="h-4 w-4" />}
        />
        <KpiCard
          label="n8n Integration Routes"
          value={String(workflows.length)}
          subtitle="ERP, Mail, QMS & DMS (Simulated — Planned)"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
      </div>

      {/* Planned n8n Orchestration Layer Boundary Strip */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
            <GitBranch className="h-4 w-4 text-blue-700" />
            Workflow Automation Layer — Planned n8n Integration Routes (Simulated)
          </div>
          <span className="text-[11px] text-slate-500">
            n8n orchestrates webhooks & routing only • Source systems own records • SCC owns assurance decisions
          </span>
        </div>
        <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
          {workflows.map((wf) => (
            <button
              key={wf.workflowId}
              type="button"
              onClick={() =>
                setWorkflowFilter((cur) => (cur === wf.workflowId ? 'ALL' : wf.workflowId))
              }
              className={`rounded-md border p-2.5 text-left text-xs transition-colors cursor-pointer ${
                workflowFilter === wf.workflowId
                  ? 'border-blue-600 bg-blue-50/60'
                  : 'border-slate-200 bg-slate-50/50 hover:bg-white'
              }`}
            >
              <div className="flex items-center justify-between gap-1.5">
                <span className="font-mono text-[11px] font-bold text-blue-800">
                  {wf.workflowId}
                </span>
                <span className="rounded bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                  {wf.triggerType}
                </span>
              </div>
              <div className="mt-1 font-medium text-slate-800 line-clamp-1">{wf.name}</div>
              <div className="mt-0.5 font-mono text-[10px] text-slate-400 truncate">
                {wf.targetSccEndpoint}
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Filters & View Mode Switch */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex flex-wrap items-center gap-2.5 flex-1">
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search event ID, WF route, PO, NCR..."
              className="h-8.5 pl-8 text-xs"
            />
          </div>

          <Select value={typeFilter} onValueChange={setTypeFilter}>
            <SelectTrigger className="h-8.5 w-44 text-xs">
              <SelectValue placeholder="All Event Types" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All Event Types</SelectItem>
              {EVENT_TYPES.map((t) => (
                <SelectItem key={t} value={t}>{t}</SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={workflowFilter} onValueChange={setWorkflowFilter}>
            <SelectTrigger className="h-8.5 w-40 text-xs">
              <SelectValue placeholder="All n8n Routes" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All n8n Routes</SelectItem>
              {workflows.map((wf) => (
                <SelectItem key={wf.workflowId} value={wf.workflowId}>
                  {wf.workflowId} ({wf.sourceSystem})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select value={statusFilter} onValueChange={setStatusFilter}>
            <SelectTrigger className="h-8.5 w-36 text-xs">
              <SelectValue placeholder="All Statuses" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All Statuses</SelectItem>
              <SelectItem value="Processed">Processed</SelectItem>
              <SelectItem value="Case Triggered">Case Triggered</SelectItem>
              <SelectItem value="Action Required">Action Required</SelectItem>
              <SelectItem value="Pending Review">Pending Review</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="inline-flex rounded-md border border-slate-200 bg-slate-50 p-0.5">
          <button
            type="button"
            onClick={() => setViewMode('table')}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium cursor-pointer ${
              viewMode === 'table' ? 'bg-white text-slate-900 shadow-2xs' : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <List className="h-3.5 w-3.5" />
            Table
          </button>
          <button
            type="button"
            onClick={() => setViewMode('timeline')}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium cursor-pointer ${
              viewMode === 'timeline' ? 'bg-white text-slate-900 shadow-2xs' : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            <Clock className="h-3.5 w-3.5" />
            Timeline
          </button>
        </div>
      </div>

      {/* Table View */}
      {viewMode === 'table' ? (
        <div className="rounded-lg border border-slate-200 bg-white overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-semibold text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-2.5">Event ID</th>
                <th className="px-4 py-2.5">Event Type</th>
                <th className="px-4 py-2.5">Source System</th>
                <th className="px-4 py-2.5">n8n Route</th>
                <th className="px-4 py-2.5">Supplier</th>
                <th className="px-4 py-2.5">Related Record</th>
                <th className="px-4 py-2.5">Timestamp</th>
                <th className="px-4 py-2.5">SCC Status</th>
                <th className="px-4 py-2.5">Case</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                    No business events match your active filters.
                  </td>
                </tr>
              ) : (
                filtered.map((evt) => (
                  <tr
                    key={evt.id}
                    onClick={() => setSelectedEvent(evt)}
                    className="hover:bg-slate-50 cursor-pointer"
                  >
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900 whitespace-nowrap">
                      {evt.eventCode}
                    </td>
                    <td className="px-4 py-2.5 font-medium text-slate-900 whitespace-nowrap">
                      {evt.eventType}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 whitespace-nowrap">{evt.sourceSystem}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                        {evt.n8nWorkflowId}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-800">{evt.supplierName}</td>
                    <td className="px-4 py-2.5 font-mono text-[11px] font-medium text-blue-700 whitespace-nowrap">
                      {evt.relatedRef}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {evt.timestamp.replace('T', ' ').slice(0, 16)}
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <StatusBadge status={evt.processingStatus} />
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      {evt.relatedCaseNumber ? (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            navigate(`/assurance-cases/${evt.relatedCaseId}`)
                          }}
                          className="font-mono text-[11px] font-semibold text-blue-700 hover:underline cursor-pointer"
                        >
                          {evt.relatedCaseNumber}
                        </button>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      ) : (
        /* Timeline View */
        <div className="rounded-lg border border-slate-200 bg-white p-5">
          <div className="relative border-l-2 border-slate-200 pl-6 space-y-5">
            {filtered.map((evt) => (
              <div
                key={evt.id}
                onClick={() => setSelectedEvent(evt)}
                className="relative rounded-md border border-slate-200 bg-slate-50/50 p-3.5 hover:border-blue-300 hover:bg-white transition-colors cursor-pointer"
              >
                <span
                  className={`absolute -left-[31px] top-4 h-3 w-3 rounded-full border-2 border-white ${
                    evt.severity === 'Critical'
                      ? 'bg-red-600'
                      : evt.severity === 'High'
                        ? 'bg-amber-500'
                        : 'bg-blue-600'
                  }`}
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-900">
                      {evt.eventCode}
                    </span>
                    <span className="text-xs font-semibold text-slate-800">{evt.eventType}</span>
                    <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                      via n8n {evt.n8nWorkflowId}
                    </span>
                    <StatusBadge status={evt.processingStatus} />
                  </div>
                  <span className="font-mono text-[11px] text-slate-400">
                    {evt.timestamp.replace('T', ' ').slice(0, 16)} UTC
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-slate-700 leading-relaxed">{evt.summary}</p>
                <div className="mt-2 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                  <span>Source: <strong className="text-slate-700">{evt.sourceSystem}</strong></span>
                  <span>Supplier: <strong className="text-slate-700">{evt.supplierName}</strong></span>
                  <span>Ref: <strong className="font-mono text-blue-700">{evt.relatedRef}</strong></span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Event Details Inspector Dialog */}
      <Dialog open={!!selectedEvent} onOpenChange={(o) => !o && setSelectedEvent(null)}>
        <DialogContent className="max-w-2xl">
          {selectedEvent && (
            <>
              <DialogHeader>
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    {selectedEvent.eventCode}
                  </span>
                  <span className="rounded bg-blue-50 border border-blue-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-800">
                    n8n: {selectedEvent.n8nWorkflowId} (Simulated)
                  </span>
                  <StatusBadge status={selectedEvent.processingStatus} />
                  <StatusBadge status={selectedEvent.severity} />
                </div>
                <DialogTitle>{selectedEvent.eventType}</DialogTitle>
                <DialogDescription>
                  Source: {selectedEvent.sourceSystem} • Routed via {selectedEvent.n8nWorkflowName}
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-4">
                <DetailPropertyGrid
                  columns={2}
                  items={[
                    { label: 'Supplier', value: selectedEvent.supplierName },
                    { label: 'Plant / Scope', value: selectedEvent.plant },
                    { label: 'Related Record', value: selectedEvent.relatedRef, mono: true },
                    { label: 'Contract', value: selectedEvent.contractNumber ?? 'Unlinked', mono: true },
                  ]}
                />

                <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                    SCC Assurance Engine Assessment
                  </div>
                  {selectedEvent.summary}
                </div>

                <div className="rounded-md border border-slate-200 bg-slate-950 p-3 text-[11px] font-mono text-emerald-300 overflow-x-auto">
                  {JSON.stringify(selectedEvent.payloadPreview, null, 2)}
                </div>
              </div>

              <DialogFooter>
                <Button variant="outline" onClick={() => setSelectedEvent(null)}>
                  Close
                </Button>
                {selectedEvent.correlationChainId && (
                  <Button
                    variant="outline"
                    onClick={() => {
                      const cId = selectedEvent.correlationChainId
                      setSelectedEvent(null)
                      navigate(`/evidence-correlation?chain=${cId}`)
                    }}
                  >
                    <Network className="h-3.5 w-3.5" />
                    Inspect Evidence Correlation
                  </Button>
                )}
                {selectedEvent.relatedCaseId && (
                  <Button
                    onClick={() => {
                      const caseId = selectedEvent.relatedCaseId
                      setSelectedEvent(null)
                      navigate(`/assurance-cases/${caseId}`)
                    }}
                  >
                    <Briefcase className="h-3.5 w-3.5" />
                    Open Case {selectedEvent.relatedCaseNumber}
                  </Button>
                )}
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
