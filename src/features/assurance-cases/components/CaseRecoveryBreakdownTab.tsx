import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatCurrency, formatNumber, formatUnitPrice } from '@/domain/formatters'
import type { computeRecoveryCalculationBreakdown } from '@/domain/assuranceMetrics'

interface CaseRecoveryBreakdownTabProps {
  breakdown: ReturnType<typeof computeRecoveryCalculationBreakdown>
  agreedRecoveryUsd: number
}

export function CaseRecoveryBreakdownTab({
  breakdown,
  agreedRecoveryUsd,
}: CaseRecoveryBreakdownTabProps) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-slate-500">Gross Variance Recovery</div>
            <div className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
              {formatCurrency(breakdown.grossCalculatedUsd)}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-slate-500">Contractual Adjustments / Fees</div>
            <div className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
              {formatCurrency(breakdown.totalAdjustmentsUsd)}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-slate-500">Net Calculated Recoverable</div>
            <div className="mt-1 text-xl font-semibold text-red-700 tabular-nums">
              {formatCurrency(breakdown.netRecoverableUsd)}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="text-xs text-slate-500">Agreed Commercial Settlement</div>
            <div className="mt-1 text-xl font-semibold text-emerald-700 tabular-nums">
              {formatCurrency(agreedRecoveryUsd)}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle>Auditable Recovery Calculation Breakdown</CardTitle>
          <CardDescription>
            Deterministic commercial recovery schedule anchored to executed contract clauses and compliance rule formulas.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Recovery Component & Basis</TableHead>
                <TableHead>Rule / Clause</TableHead>
                <TableHead className="text-right">Allowed Rate</TableHead>
                <TableHead className="text-right">Billed Rate</TableHead>
                <TableHead className="text-right">Unit Delta</TableHead>
                <TableHead className="text-right">Qualifying Qty</TableHead>
                <TableHead className="text-right">Adjustments</TableHead>
                <TableHead className="text-right">Line Recovery</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {breakdown.lines.map((line) => (
                <TableRow key={line.id}>
                  <TableCell>
                    <div className="min-w-[220px]">
                      <div className="font-medium text-slate-900">{line.lineLabel}</div>
                      <div className="text-xs text-slate-500">{line.basisDescription}</div>
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="font-mono text-xs whitespace-nowrap">
                      <div className="font-semibold text-blue-700">{line.ruleCode}</div>
                      <div className="text-[11px] text-slate-500">{line.clauseRef}</div>
                    </div>
                  </TableCell>
                  <TableCell className="text-right tabular-nums whitespace-nowrap">
                    {formatUnitPrice(line.allowedUnitRateUsd)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums whitespace-nowrap">
                    {formatUnitPrice(line.billedUnitAmountUsd)}
                  </TableCell>
                  <TableCell className="text-right font-semibold text-red-700 tabular-nums whitespace-nowrap">
                    {formatUnitPrice(line.unitVarianceUsd)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums whitespace-nowrap">
                    {formatNumber(line.qualifyingUnits)} {line.uom}
                  </TableCell>
                  <TableCell className="text-right tabular-nums whitespace-nowrap">
                    {formatCurrency(line.adjustmentUsd)}
                  </TableCell>
                  <TableCell className="text-right font-semibold text-slate-900 tabular-nums whitespace-nowrap">
                    {formatCurrency(line.lineTotalUsd)}
                  </TableCell>
                </TableRow>
              ))}
              <TableRow className="bg-slate-50 font-semibold">
                <TableCell colSpan={7} className="text-right text-xs uppercase tracking-wider text-slate-600">
                  Total Calculated Commercial Recovery
                </TableCell>
                <TableCell className="text-right text-sm font-bold text-red-700 tabular-nums whitespace-nowrap">
                  {formatCurrency(breakdown.netRecoverableUsd)}
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  )
}
