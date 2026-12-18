import * as React from 'react'
import { type ColumnDef } from '@tanstack/react-table'
import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { AlertTriangle, CheckCircle2, DollarSign, Edit3, ShieldCheck } from 'lucide-react'
import { DataTable } from '@/components/shared/DataTable'
import { FilterBar } from '@/components/shared/FilterBar'
import { KpiCard } from '@/components/shared/KpiCard'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { FormField } from '@/components/shared/FormField'
import { ErrorState, LoadingState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { rulesAndIntegrationsService } from '@/services/rulesAndIntegrationsService'
import { formatCurrency, formatDateTime, formatNumber } from '@/domain/formatters'
import {
  updateComplianceRuleSchema,
  type UpdateComplianceRuleValues,
} from '../schemas/ruleSchema'
import type {
  ComplianceRule,
  ComplianceRuleCategory,
  RuleExecutionRecord,
} from '@/types/extensions'

export function ComplianceRulesTab() {
  const { notify } = useToast()
  const [search, setSearch] = React.useState('')
  const [categoryFilter, setCategoryFilter] = React.useState<ComplianceRuleCategory | 'ALL'>('ALL')
  const [editingRule, setEditingRule] = React.useState<ComplianceRule | null>(null)

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => rulesAndIntegrationsService.getRulesAndHistory(signal).then((res) => res.data),
    []
  )

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<UpdateComplianceRuleValues>({
    resolver: zodResolver(updateComplianceRuleSchema),
  })

  React.useEffect(() => {
    if (editingRule) {
      reset({
        thresholdValue: editingRule.thresholdValue,
        recoveryFormula: editingRule.recoveryFormula,
        severityOnBreach: editingRule.severityOnBreach,
        enabled: editingRule.enabled,
      })
    }
  }, [editingRule, reset])

  const filteredRules = React.useMemo(() => {
    const list = data?.rules ?? []
    const q = search.trim().toLowerCase()
    return list.filter((r) => {
      if (categoryFilter !== 'ALL' && r.category !== categoryFilter) return false
      if (q) {
        const hay = `${r.ruleCode} ${r.name} ${r.category} ${r.thresholdValue} ${r.scope}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [data?.rules, search, categoryFilter])

  const handleSaveRule = async (values: UpdateComplianceRuleValues) => {
    if (!editingRule) return
    try {
      const res = await rulesAndIntegrationsService.updateRule({
        id: editingRule.id,
        ...values,
      })
      notify({
        tone: 'success',
        title: 'Compliance Rule Updated',
        description: `${res.data.ruleCode} saved and logged to Audit Trail.`,
      })
      setEditingRule(null)
      refetch()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Rule Update Failed',
        description: err instanceof Error ? err.message : 'Unable to save rule.',
      })
    }
  }

  const ruleColumns = React.useMemo<ColumnDef<ComplianceRule, unknown>[]>(
    () => [
      {
        accessorKey: 'ruleCode',
        header: 'Rule ID',
        cell: ({ row }) => (
          <div className="whitespace-nowrap">
            <div className="font-mono text-xs font-semibold text-blue-700">
              {row.original.ruleCode}
            </div>
            <div className="text-[11px] text-slate-500">{row.original.category}</div>
          </div>
        ),
      },
      {
        accessorKey: 'name',
        header: 'Rule Definition & Recovery Formula',
        cell: ({ row }) => (
          <div className="min-w-[260px]">
            <div className="font-medium text-slate-900">{row.original.name}</div>
            <div className="mt-0.5 text-xs text-slate-600">
              Threshold: <strong className="text-slate-800">{row.original.thresholdValue}</strong>
            </div>
            <div className="mt-0.5 font-mono text-[11px] text-slate-500">
              Recovery: {row.original.recoveryFormula}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'severityOnBreach',
        header: 'Breach Severity',
        cell: ({ row }) => <StatusBadge status={row.original.severityOnBreach} />,
      },
      {
        accessorKey: 'enabled',
        header: 'State',
        cell: ({ row }) => (
          <StatusBadge status={row.original.enabled ? 'Active' : 'Draft'} />
        ),
      },
      {
        id: 'actions',
        header: 'Configure',
        enableSorting: false,
        cell: ({ row }) => (
          <Button
            size="sm"
            variant="outline"
            onClick={() => setEditingRule(row.original)}
          >
            <Edit3 className="h-3.5 w-3.5" />
            Edit
          </Button>
        ),
      },
    ],
    []
  )

  const executionColumns = React.useMemo<ColumnDef<RuleExecutionRecord, unknown>[]>(
    () => [
      {
        accessorKey: 'runCode',
        header: 'Run ID',
        cell: ({ row }) => (
          <div className="font-mono text-xs whitespace-nowrap">
            <div className="font-semibold text-slate-900">{row.original.runCode}</div>
            <div className="text-[11px] text-slate-500">{row.original.ruleCode}</div>
          </div>
        ),
      },
      {
        accessorKey: 'ruleName',
        header: 'Executed Rule & Plant Scope',
        cell: ({ row }) => (
          <div className="min-w-[230px]">
            <div className="font-medium text-slate-900">{row.original.ruleName}</div>
            <div className="text-xs text-slate-500">
              {row.original.category} • {row.original.plantScope}
            </div>
          </div>
        ),
      },
      {
        accessorKey: 'recordsEvaluated',
        header: 'Evaluated / Triggered',
        cell: ({ row }) => (
          <div className="text-xs tabular-nums whitespace-nowrap">
            <span className="font-medium text-slate-800">
              {formatNumber(row.original.recordsEvaluated)}
            </span>{' '}
            /{' '}
            <span
              className={
                row.original.exceptionsTriggered > 0
                  ? 'font-semibold text-red-700'
                  : 'text-emerald-700'
              }
            >
              {row.original.exceptionsTriggered} flagged
            </span>
          </div>
        ),
      },
      {
        accessorKey: 'exposureFlaggedUsd',
        header: 'Exposure Flagged',
        cell: ({ row }) => (
          <span className="font-semibold text-slate-900 tabular-nums whitespace-nowrap">
            {formatCurrency(row.original.exposureFlaggedUsd)}
          </span>
        ),
      },
      {
        accessorKey: 'executedAt',
        header: 'Executed (UTC)',
        cell: ({ row }) => (
          <span className="font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.executedAt)} ({row.original.durationMs}ms)
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: 'Outcome',
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    []
  )

  if (isLoading) return <LoadingState variant="table" rows={5} />
  if (error || !data) return <ErrorState error={error ?? new Error('Unable to load rules')} onRetry={refetch} />

  const { summary, executions } = data

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Active Compliance Rules"
          value={`${summary.activeRules} / ${summary.totalRules}`}
          subtitle="Quantity, Price, Quality, SLA & Recovery"
          tone="blue"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <KpiCard
          label="Records Evaluated"
          value={formatNumber(summary.totalEvaluated)}
          subtitle="Across recent automated batch runs"
          tone="default"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <KpiCard
          label="Exceptions Triggered"
          value={String(summary.totalExceptions)}
          subtitle="Routed to assurance & recovery workflow"
          tone="amber"
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <KpiCard
          label="Exposure Flagged"
          value={formatCurrency(summary.totalFlaggedUsd)}
          subtitle="Identified by automated rule engine"
          tone="red"
          icon={<DollarSign className="h-4 w-4" />}
        />
      </div>

      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Compliance Rules & Tolerance Registry
          </h3>
          <p className="text-xs text-slate-500">
            Deterministic contractual verification policies governing automated variance detection and recovery calculations.
          </p>
        </div>

        <DataTable
          columns={ruleColumns}
          data={filteredRules}
          emptyTitle="No compliance rules match your filter"
          emptyDescription="Reset the category filter to view all five compliance rule domains."
          toolbar={
            <FilterBar
              searchValue={search}
              onSearchChange={setSearch}
              searchPlaceholder="Search rule ID, name, threshold..."
              hasActiveFilters={Boolean(search || categoryFilter !== 'ALL')}
              onResetFilters={() => {
                setSearch('')
                setCategoryFilter('ALL')
              }}
            >
              <Select
                value={categoryFilter}
                onValueChange={(v) => setCategoryFilter(v as ComplianceRuleCategory | 'ALL')}
              >
                <SelectTrigger className="w-[215px]">
                  <SelectValue placeholder="Rule Category" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="ALL">All Rule Categories</SelectItem>
                  <SelectItem value="Quantity Tolerance">Quantity Tolerance</SelectItem>
                  <SelectItem value="Price Variance">Price Variance</SelectItem>
                  <SelectItem value="Quality Acceptance">Quality Acceptance</SelectItem>
                  <SelectItem value="Service SLA Threshold">Service SLA Threshold</SelectItem>
                  <SelectItem value="Recovery Calculation">Recovery Calculation</SelectItem>
                </SelectContent>
              </Select>
            </FilterBar>
          }
        />
      </div>

      <div className="space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Rule Execution History</h3>
          <p className="text-xs text-slate-500">
            Audit log of scheduled and triggered compliance rule engine evaluations across manufacturing plants.
          </p>
        </div>
        <DataTable columns={executionColumns} data={executions} pageSize={8} />
      </div>

      {/* Edit Rule Dialog */}
      <Dialog open={!!editingRule} onOpenChange={(open) => !open && setEditingRule(null)}>
        <DialogContent className="max-w-lg">
          {editingRule && (
            <>
              <DialogHeader>
                <DialogTitle>Edit Rule — {editingRule.ruleCode}</DialogTitle>
                <DialogDescription>
                  {editingRule.name} ({editingRule.category})
                </DialogDescription>
              </DialogHeader>

              <form onSubmit={handleSubmit(handleSaveRule)} noValidate className="space-y-4">
                <FormField
                  label="Tolerance / Threshold Policy"
                  htmlFor="thresholdValue"
                  required
                  error={errors.thresholdValue?.message}
                >
                  <Input id="thresholdValue" {...register('thresholdValue')} />
                </FormField>

                <FormField
                  label="Recovery Calculation Formula"
                  htmlFor="recoveryFormula"
                  required
                  error={errors.recoveryFormula?.message}
                >
                  <Textarea id="recoveryFormula" className="font-mono text-xs" {...register('recoveryFormula')} />
                </FormField>

                <FormField label="Severity on Breach" required error={errors.severityOnBreach?.message}>
                  <Controller
                    control={control}
                    name="severityOnBreach"
                    render={({ field }) => (
                      <Select value={field.value} onValueChange={field.onChange}>
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="Critical">Critical</SelectItem>
                          <SelectItem value="High">High</SelectItem>
                          <SelectItem value="Medium">Medium</SelectItem>
                          <SelectItem value="Low">Low</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  />
                </FormField>

                <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-slate-300 text-blue-700"
                    {...register('enabled')}
                  />
                  Rule enabled for automated verification runs
                </label>

                <DialogFooter>
                  <Button type="button" variant="outline" onClick={() => setEditingRule(null)}>
                    Cancel
                  </Button>
                  <Button type="submit" disabled={isSubmitting}>
                    {isSubmitting ? 'Saving...' : 'Save Rule'}
                  </Button>
                </DialogFooter>
              </form>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}
