import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  ClipboardList,
  GitPullRequestDraft,
  MessageSquareWarning,
  RotateCcw,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAsyncData } from '@/hooks/useAsyncData'
import { governanceService } from '@/services/governanceService'
import { formatCurrency, formatDate } from '@/domain/formatters'
import type { ApprovalStatus, ApprovalWorkflowItem } from '@/types/governance'
import type { InboxTaskItem } from '@/types/extensions'

type InboxTab = 'approvals' | 'investigations' | 'clarifications' | 'escalated'

export function WorkflowsPage() {
  const { notify } = useToast()
  const [activeTab, setActiveTab] = React.useState<InboxTab>('approvals')
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => governanceService.getTasksInbox(signal).then((res) => res.data),
    []
  )

  const handleDecision = React.useCallback(
    async (item: ApprovalWorkflowItem, status: ApprovalStatus) => {
      setBusyId(item.id)
      try {
        const res = await governanceService.decideApproval(item.id, status)
        notify({
          tone: status === 'Approved' ? 'success' : 'info',
          title: `Workflow ${status}`,
          description: `${res.data.workflowCode} updated via ${res.meta.source} and logged to Audit Trail.`,
        })
        refetch()
      } catch (err) {
        notify({
          tone: 'error',
          title: 'Workflow Action Failed',
          description: err instanceof Error ? err.message : 'Unable to record approval decision.',
        })
      } finally {
        setBusyId(null)
      }
    },
    [notify, refetch]
  )

  const handleCompleteTask = React.useCallback(
    async (task: InboxTaskItem) => {
      setBusyId(task.id)
      try {
        const res = await governanceService.updateInboxTaskStatus(task.id, 'Completed')
        notify({
          tone: 'success',
          title: 'Inbox Task Completed',
          description: `${res.data.taskCode} marked Completed and logged to Audit Trail.`,
        })
        refetch()
      } catch (err) {
        notify({
          tone: 'error',
          title: 'Task Update Failed',
          description: err instanceof Error ? err.message : 'Unable to update task status.',
        })
      } finally {
        setBusyId(null)
      }
    },
    [notify, refetch]
  )

  const approvalColumns = React.useMemo<ColumnDef<ApprovalWorkflowItem, unknown>[]>(
    () => [
      {
        accessorKey: 'workflowCode',
        header: 'Workflow ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.workflowCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.contractNumber}</div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Approval Request & Stage',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              {row.original.workflowType} • {row.original.currentStage}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'amountUsd',
        header: 'Commercial Value',
        cell: ({ row }) => (
          <span className="font-semibold text-slate-900 tabular-nums whitespace-nowrap">
            {formatCurrency(row.original.amountUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'assignedApprover',
        header: 'Approver / SLA',
        cell: ({ row }) => (
          <div className="text-xs whitespace-nowrap">
            <div className="font-medium text-slate-800">{row.original.assignedApprover}</div>
            <div className="text-[11px] text-slate-500">
              Due {formatDate(row.original.slaDueDate)}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        id: 'actions',
        header: 'Decision',
        enableSorting: false,
        cell: ({ row }) => {
          const item = row.original
          const actionable = item.status === 'Pending Approval' || item.status === 'Escalated'
          if (!actionable) {
            return <span className="text-xs text-slate-400">Completed</span>
          }
          return (
            <div className="flex items-center gap-1.5">
              <Button
                size="sm"
                disabled={busyId === item.id}
                onClick={() => handleDecision(item, 'Approved')}
              >
                <Check className="h-3.5 w-3.5" />
                Approve
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={busyId === item.id}
                onClick={() => handleDecision(item, 'Changes Requested')}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Return
              </Button>
            </div>
          )
        },
      },
    ],
    [busyId, handleDecision]
  )

  const taskColumns = React.useMemo<ColumnDef<InboxTaskItem, unknown>[]>(
    () => [
      {
        accessorKey: 'taskCode',
        header: 'Task ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.taskCode}</div>
            <div className="text-[11px] text-blue-700">{row.original.linkedRef}</div>
          </div>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Action Item & Context',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">
              {row.original.supplierName} • {row.original.contractNumber}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">{row.original.lastUpdateNote}</div>
          </div>
        ),
      },
      {
        accessorKey: 'priority',
        header: 'Priority',
        cell: ({ row }) => <StatusBadge status={row.original.priority} />,
      },
      {
        accessorKey: 'financialImpactUsd',
        header: 'Exposure',
        cell: ({ row }) => (
          <span className="font-semibold text-slate-900 tabular-nums whitespace-nowrap">
            {formatCurrency(row.original.financialImpactUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'assignee',
        header: 'Assignee / Due',
        cell: ({ row }) => (
          <div className="text-xs whitespace-nowrap">
            <div className="font-medium text-slate-800">{row.original.assignee}</div>
            <div className="text-[11px] text-slate-500">Due {formatDate(row.original.dueDate)}</div>
          </div>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        id: 'actions',
        header: 'Actions',
        enableSorting: false,
        cell: ({ row }) => {
          const task = row.original
          return (
            <div className="flex items-center gap-1.5">
              <Button size="sm" variant="outline" asChild>
                <Link to={task.linkedRoute}>
                  Inspect
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </Button>
              {task.status !== 'Completed' && (
                <Button
                  size="sm"
                  disabled={busyId === task.id}
                  onClick={() => handleCompleteTask(task)}
                >
                  <Check className="h-3.5 w-3.5" />
                  Complete
                </Button>
              )}
            </div>
          )
        },
      },
    ],
    [busyId, handleCompleteTask]
  )

  const investigations = React.useMemo(
    () => (data?.tasks ?? []).filter((t) => t.category === 'Assigned Investigation'),
    [data?.tasks]
  )
  const clarifications = React.useMemo(
    () => (data?.tasks ?? []).filter((t) => t.category === 'Supplier Clarification'),
    [data?.tasks]
  )
  const escalations = React.useMemo(
    () => (data?.tasks ?? []).filter((t) => t.category === 'Escalated Case'),
    [data?.tasks]
  )

  return (
    <div>
      <PageHeader
        title="Workflows & Approvals"
        description="Unified My Tasks & Approval Inbox for dual-control recovery sign-offs, assigned investigations, supplier clarification requests, and escalated cases."
      />

      {isLoading ? (
        <LoadingState variant="detail" />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : data ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Pending Approvals"
              value={String(data.summary.pendingApprovals)}
              subtitle="Recovery claims & AP invoice offsets"
              tone="blue"
              icon={<GitPullRequestDraft className="h-4 w-4" />}
              onClick={() => setActiveTab('approvals')}
            />
            <KpiCard
              label="Assigned Investigations"
              value={String(data.summary.assignedInvestigations)}
              subtitle="Field verification & rate card audits"
              tone="amber"
              icon={<ClipboardList className="h-4 w-4" />}
              onClick={() => setActiveTab('investigations')}
            />
            <KpiCard
              label="Supplier Clarifications"
              value={String(data.summary.supplierClarifications)}
              subtitle="Open commercial inquiries with vendors"
              tone="default"
              icon={<MessageSquareWarning className="h-4 w-4" />}
              onClick={() => setActiveTab('clarifications')}
            />
            <KpiCard
              label="Escalated Cases"
              value={String(data.summary.escalatedCases)}
              subtitle="Legal, quality & SLA board escalations"
              tone={data.summary.escalatedCases > 0 ? 'red' : 'emerald'}
              icon={<AlertTriangle className="h-4 w-4" />}
              onClick={() => setActiveTab('escalated')}
            />
          </div>

          <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as InboxTab)}>
            <TabsList>
              <TabsTrigger value="approvals">
                Pending Approvals ({data.approvals.length})
              </TabsTrigger>
              <TabsTrigger value="investigations">
                Assigned Investigations ({investigations.length})
              </TabsTrigger>
              <TabsTrigger value="clarifications">
                Supplier Clarifications ({clarifications.length})
              </TabsTrigger>
              <TabsTrigger value="escalated">
                Escalated Cases ({escalations.length})
              </TabsTrigger>
            </TabsList>

            <TabsContent value="approvals">
              <DataTable columns={approvalColumns} data={data.approvals} />
            </TabsContent>

            <TabsContent value="investigations">
              <DataTable
                columns={taskColumns}
                data={investigations}
                emptyTitle="No assigned investigations"
                emptyDescription="All assigned verification and discrepancy audits have been completed."
              />
            </TabsContent>

            <TabsContent value="clarifications">
              <DataTable
                columns={taskColumns}
                data={clarifications}
                emptyTitle="No pending supplier clarifications"
                emptyDescription="There are currently no open commercial clarification requests awaiting supplier response."
              />
            </TabsContent>

            <TabsContent value="escalated">
              <DataTable
                columns={taskColumns}
                data={escalations}
                emptyTitle="No escalated cases"
                emptyDescription="All high-severity cases are currently progressing within SLA windows."
              />
            </TabsContent>
          </Tabs>
        </div>
      ) : null}
    </div>
  )
}
