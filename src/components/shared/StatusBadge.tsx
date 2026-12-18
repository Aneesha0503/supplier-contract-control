import { Badge, type BadgeProps } from '@/components/ui/badge'

type Variant = NonNullable<BadgeProps['variant']>

const STATUS_STYLE_MAP: Record<string, { variant: Variant; dotClass: string }> = {
  // Positive / Verified
  Active: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Compliant: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Matched: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Verified: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Recovered: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Closed - Recovered': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Settled: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Approved: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Success: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Indexed & Verified': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Completed: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Simulated — Healthy': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Executed: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Accepted: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Verified Closed': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  PASS: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Verified Active': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Simulated — Connected': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Valid: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Extracted: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'Resolved — Mapped': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Reprocessed: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Low: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Paid: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Delivered: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Passed: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Processed: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Correlated: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Supports: { variant: 'emerald', dotClass: 'bg-emerald-600' },
  'High Confidence': { variant: 'emerald', dotClass: 'bg-emerald-600' },
  Released: { variant: 'emerald', dotClass: 'bg-emerald-600' },

  // Blue / In Progress / Actioned
  'Case Created': { variant: 'blue', dotClass: 'bg-blue-600' },
  'Issued to Supplier': { variant: 'blue', dotClass: 'bg-blue-600' },
  'Settlement Agreed': { variant: 'blue', dotClass: 'bg-blue-600' },
  'Offset Against Invoice': { variant: 'blue', dotClass: 'bg-blue-600' },
  'Debit Memo Issued': { variant: 'blue', dotClass: 'bg-blue-600' },
  'In Renewal': { variant: 'blue', dotClass: 'bg-blue-600' },
  'In Progress': { variant: 'blue', dotClass: 'bg-blue-600' },
  Extracting: { variant: 'blue', dotClass: 'bg-blue-600' },
  'Continuous Monitoring': { variant: 'blue', dotClass: 'bg-blue-600' },
  'On-Demand Investigation': { variant: 'navy', dotClass: 'bg-blue-400' },
  Strategic: { variant: 'blue', dotClass: 'bg-blue-600' },
  'In Transit': { variant: 'blue', dotClass: 'bg-blue-600' },
  'Partially Delivered': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Payment Scheduled': { variant: 'blue', dotClass: 'bg-blue-600' },
  'Case Triggered': { variant: 'blue', dotClass: 'bg-blue-600' },
  Contextual: { variant: 'blue', dotClass: 'bg-blue-600' },

  // Warning / Review / Medium
  'Under Review': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Under Audit': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Under Investigation': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Expiring Soon': { variant: 'amber', dotClass: 'bg-amber-600' },
  'At Risk': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Pending Approval': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Pending Supplier Response': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Pending Verification': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Pending Extraction': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Pending Evidence': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Needs Verification': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Needs Review': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Internal Review': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Credit Note Requested': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Changes Requested': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Missing Sign-off': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Quantity Shortfall': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Price Variance': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Under Watch': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Action Required': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Awaiting Supplier': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Completed with Alerts': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Partial Warning': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Simulated — Degraded': { variant: 'amber', dotClass: 'bg-amber-600' },
  'In Legal Review': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Verification Pending': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Short-Shipped': { variant: 'amber', dotClass: 'bg-amber-600' },
  INCOMPLETE_PENDING: { variant: 'amber', dotClass: 'bg-amber-600' },
  'AI Draft — Pending Verification': { variant: 'amber', dotClass: 'bg-amber-600' },
  Warning: { variant: 'amber', dotClass: 'bg-amber-600' },
  'Duplicate Flagged': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Evidence Insufficient': { variant: 'amber', dotClass: 'bg-amber-600' },
  Delegated: { variant: 'blue', dotClass: 'bg-blue-600' },
  Medium: { variant: 'amber', dotClass: 'bg-amber-600' },
  Flagged: { variant: 'amber', dotClass: 'bg-amber-600' },

  // Critical / Breach / High Risk
  Critical: { variant: 'red', dotClass: 'bg-red-600' },
  High: { variant: 'red', dotClass: 'bg-red-600' },
  Breached: { variant: 'red', dotClass: 'bg-red-600' },
  Probation: { variant: 'red', dotClass: 'bg-red-600' },
  Suspended: { variant: 'red', dotClass: 'bg-red-600' },
  Terminated: { variant: 'red', dotClass: 'bg-red-600' },
  'SLA Breach': { variant: 'red', dotClass: 'bg-red-600' },
  'Rate Card Overbill': { variant: 'red', dotClass: 'bg-red-600' },
  'Unapproved Surcharge': { variant: 'red', dotClass: 'bg-red-600' },
  'Quality Hold': { variant: 'red', dotClass: 'bg-red-600' },
  'Supplier Disputed': { variant: 'red', dotClass: 'bg-red-600' },
  Disputed: { variant: 'red', dotClass: 'bg-red-600' },
  Escalated: { variant: 'red', dotClass: 'bg-red-600' },
  Rejected: { variant: 'red', dotClass: 'bg-red-600' },
  Failed: { variant: 'red', dotClass: 'bg-red-600' },
  Mismatched: { variant: 'red', dotClass: 'bg-red-600' },
  'Missing Evidence': { variant: 'red', dotClass: 'bg-red-600' },
  Blocked: { variant: 'red', dotClass: 'bg-red-600' },
  'Simulated — Sync Failed': { variant: 'red', dotClass: 'bg-red-600' },
  POTENTIAL_EXCEPTION: { variant: 'red', dotClass: 'bg-red-600' },
  'Simulated — Credential Expired': { variant: 'red', dotClass: 'bg-red-600' },
  Quarantined: { variant: 'red', dotClass: 'bg-red-600' },
  Invalid: { variant: 'red', dotClass: 'bg-red-600' },
  'Confirmed Non-Compliance': { variant: 'red', dotClass: 'bg-red-600' },
  'Potential Exception': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Potential Discrepancy': { variant: 'red', dotClass: 'bg-red-600' },
  Contradicts: { variant: 'red', dotClass: 'bg-red-600' },
  'Payment Held': { variant: 'red', dotClass: 'bg-red-600' },
  Delayed: { variant: 'red', dotClass: 'bg-red-600' },
  Overdue: { variant: 'red', dotClass: 'bg-red-600' },
  'Inspection Failed': { variant: 'red', dotClass: 'bg-red-600' },
  'Pending Inspection': { variant: 'amber', dotClass: 'bg-amber-600' },
  'Pending Payment': { variant: 'amber', dotClass: 'bg-amber-600' },

  // Neutral / Draft
  Open: { variant: 'slate', dotClass: 'bg-slate-500' },
  Draft: { variant: 'slate', dotClass: 'bg-slate-400' },
  'Draft Evidence Pack': { variant: 'slate', dotClass: 'bg-slate-400' },
  Queued: { variant: 'slate', dotClass: 'bg-slate-400' },
  Pending: { variant: 'slate', dotClass: 'bg-slate-400' },
  Superseded: { variant: 'slate', dotClass: 'bg-slate-400' },
  Disconnected: { variant: 'slate', dotClass: 'bg-slate-500' },
  'Planned (Not Configured)': { variant: 'slate', dotClass: 'bg-slate-400' },
  'Suppressed Duplicate': { variant: 'slate', dotClass: 'bg-slate-500' },
  Dismissed: { variant: 'slate', dotClass: 'bg-slate-400' },
  Identified: { variant: 'slate', dotClass: 'bg-slate-500' },
  Preferred: { variant: 'slate', dotClass: 'bg-slate-500' },
  Approved_Tier: { variant: 'slate', dotClass: 'bg-slate-500' },
}

interface StatusBadgeProps {
  status: string
  showDot?: boolean
  className?: string
}

export function StatusBadge({ status, showDot = true, className }: StatusBadgeProps) {
  const mapped = STATUS_STYLE_MAP[status] ?? { variant: 'default' as Variant, dotClass: 'bg-slate-500' }

  return (
    <Badge variant={mapped.variant} className={className}>
      {showDot && <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${mapped.dotClass}`} />}
      {status}
    </Badge>
  )
}
