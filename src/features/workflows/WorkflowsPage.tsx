import * as React from 'react'
import { Link } from 'react-router-dom'
import { type ColumnDef } from '@tanstack/react-table'
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  ClipboardList,
  GitPullRequestDraft,
  History,
  MessageSquareWarning,
  RotateCcw,
  ShieldAlert,
  UserCheck,
} from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { DataTable } from '@/components/shared/DataTable'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { ConfirmActionDialog } from '@/components/shared/ConfirmActionDialog'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAsyncData } from '@/hooks/useAsyncData'
import { governanceService } from '@/services/governanceService'
import { enterpriseService } from '@/services/enterpriseService'
import { formatCurrency, formatDate, formatDateTime } from '@/domain/formatters'
import type { ApprovalStatus, ApprovalWorkflowItem } from '@/types/governance'
import type { InboxTaskItem } from '@/types/extensions'
import type { ApprovalHistoryRecord, DelegationRecord } from '@/types/enterprise'

type InboxTab = 'approvals' | 'investigations' | 'clarifications' | 'escalated' | 'delegation' | 'history'

export function WorkflowsPage() {
  const { notify } = useToast()
  const { user, can, requiredRolesFor } = useAuthRole()
  const [activeTab, setActiveTab] = React.useState<InboxTab>('approvals')
  const [busyId, setBusyId] = React.useState<string | null>(null)
  const [confirmDecision, setConfirmDecision] = React.useState<{
    item: ApprovalWorkflowItem
    status: ApprovalStatus
  } | null>(null)

  const canApprove = can('workflow:approve_recovery')

  const { data, isLoading, error, refetch } = useAsyncData(
    async (signal) => {
      const [inboxRes, govRes] = await Promise.all([
        governanceService.getTasksInbox(signal),
        enterpriseService.getGovernanceDirectory(signal),
      ])
      return {
        ...inboxRes.data,
        delegations: govRes.data.delegations,
        approvalHistory: govRes.data.approvalHistory,
      }
    },
    []
  )

  const handleDecision = React.useCallback(
    async (item: ApprovalWorkflowItem, status: ApprovalStatus) => {
      setBusyId(item.id)
      try {
        const res = await governanceService.decideApproval(item.id, status, user.name)
        notify({
          tone: status === 'Approved' ? 'success' : 'info',
          title: `Workflow ${status}`,
          description: `${res.data.workflowCode} updated by ${user.name} via ${res.meta.source} and logged to Audit Trail.`,
        })
        setConfirmDecision(null)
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
          const isSelfSubmitted = item.submittedBy === user.name
          if (isSelfSubmitted) {
            return (
              <Badge variant="red" title="Segregation of Duties: Submitter cannot approve own request">
                <ShieldAlert className="h-3 w-3" />
                SoD Blocked (Self-Submitted)
              </Badge>
            )
          }
          return (
            <div className="flex items-center gap-1.5">
              <Button
                size="sm"
                disabled={!canApprove || busyId === item.id}
                onClick={() => setConfirmDecision({ item, status: 'Approved' })}
              >
                <Check className="h-3.5 w-3.5" />
                Approve
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={!canApprove || busyId === item.id}
                onClick={() => setConfirmDecision({ item, status: 'Changes Requested' })}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Return
              </Button>
            </div>
          )
        },
      },
    ],
    [busyId, canApprove, user.name]
  )

  const delegationColumns = React.useMemo<ColumnDef<DelegationRecord, unknown>[]>(
    () => [
      { accessorKey: 'delegatorName', header: 'Delegator' },
      { accessorKey: 'delegateName', header: 'Authorized Delegate' },
      {
        accessorKey: 'maxAmountUsd',
        header: 'Authority Ceiling',
        cell: ({ row }) => (
          <span className="font-semibold tabular-nums">
            {formatCurrency(row.original.maxAmountUsd)}
          </span>
        ),
      },
      {
        id: 'window',
        header: 'Effective Window',
        cell: ({ row }) => (
          <span className="text-xs tabular-nums whitespace-nowrap">
            {formatDate(row.original.validFrom)} → {formatDate(row.original.validTo)}
          </span>
        ),
      },
      { accessorKey: 'reason', header: 'Business Justification' },
      {
        accessorKey: 'status',
        header: 'Status',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  const historyColumns = React.useMemo<ColumnDef<ApprovalHistoryRecord, unknown>[]>(
    () => [
      {
        accessorKey: 'workflowCode',
        header: 'Workflow ID',
        cell: ({ row }) => (
          <span className="font-mono text-xs font-semibold text-slate-900">
            {row.original.workflowCode}
          </span>
        ),
      },
      {
        accessorKey: 'title',
        header: 'Decision & Audit Note',
        cell: ({ row }) => (
          <div className="min-w-[240px]">
            <div className="font-medium text-slate-900">{row.original.title}</div>
            <div className="text-xs text-slate-500">{row.original.notes}</div>
          </div>
        ),
      },
      {
        accessorKey: 'amountUsd',
        header: 'Value',
        cell: ({ row }) => (
          <span className="font-semibold tabular-nums">{formatCurrency(row.original.amountUsd)}</span>
        ),
      },
      {
        id: 'actors',
        header: 'Submitter → Approver (SoD)',
        cell: ({ row }) => (
          <div className="text-xs whitespace-nowrap">
            <span>{row.original.submittedBy}</span> →{' '}
            <strong className="text-slate-900">{row.original.decidedBy}</strong>
            {row.original.sodVerified && (
              <div className="text-[10px] text-emerald-700">SoD Verified</div>
            )}
          </div>
        ),
      },
      {
        accessorKey: 'decision',
        header: 'Decision',
        cell: ({ row }) => <StatusBadge status={row.original.decision} />,
      },
      {
        accessorKey: 'decidedAt',
        header: 'Timestamp',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-500 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.decidedAt)}
          </span>
        ),
      },
    ],
    []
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

      {isLoading && !data ? (
        <LoadingState variant="detail" />
      ) : error ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : data ? (
        <div className="space-y-6">
          {!canApprove && (
            <PermissionNotice
              actionLabel="approve or return commercial recovery workflows"
              requiredRoles={requiredRolesFor('workflow:approve_recovery')}
            />
          )}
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
              <TabsTrigger value="delegation">
                <UserCheck className="mr-1.5 h-3.5 w-3.5" />
                Delegation ({data.delegations.length})
              </TabsTrigger>
              <TabsTrigger value="history">
                <History className="mr-1.5 h-3.5 w-3.5" />
                Approval History ({data.approvalHistory.length})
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

            <TabsContent value="delegation">
              <DataTable
                columns={delegationColumns}
                data={data.delegations}
                emptyTitle="No active approval delegations"
                emptyDescription="Active authority delegations for out-of-office executive approvers appear here."
              />
            </TabsContent>

            <TabsContent value="history">
              <DataTable
                columns={historyColumns}
                data={data.approvalHistory}
                emptyTitle="No historical approvals recorded"
                emptyDescription="Completed dual-control approval decisions with Segregation of Duties verification appear here."
              />
            </TabsContent>
          </Tabs>
        </div>
      ) : null}

      <ConfirmActionDialog
        open={!!confirmDecision}
        onOpenChange={(open) => !open && setConfirmDecision(null)}
        title={
          confirmDecision?.status === 'Approved'
            ? `Approve ${confirmDecision.item.workflowCode}?`
            : `Return ${confirmDecision?.item.workflowCode ?? ''} for Revision?`
        }
        description={
          confirmDecision
            ? `${confirmDecision.item.title} (${formatCurrency(confirmDecision.item.amountUsd)}).`
            : ''
        }
        consequenceNote="This approval decision is recorded permanently in the immutable Audit Trail and enforces Segregation of Duties in the planned FastAPI backend."
        confirmLabel={confirmDecision?.status === 'Approved' ? 'Confirm Approval' : 'Return to Submitter'}
        tone={confirmDecision?.status === 'Approved' ? 'default' : 'destructive'}
        isLoading={!!confirmDecision && busyId === confirmDecision.item.id}
        onConfirm={() => {
          if (confirmDecision) {
            return handleDecision(confirmDecision.item, confirmDecision.status)
          }
        }}
      />
    </div>
  )
}
