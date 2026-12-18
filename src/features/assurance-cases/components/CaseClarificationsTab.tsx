import { Controller, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Info, Mail, Paperclip, Send } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Textarea } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { FormField } from '@/components/shared/FormField'
import { EmptyState } from '@/components/shared/AsyncStates'
import { useToast } from '@/components/shared/ToastProvider'
import { assuranceService } from '@/services/assuranceService'
import { formatDate, formatDateTime } from '@/domain/formatters'
import type { SupplierClarificationMessage } from '@/types/completeness'

const clarificationSchema = z.object({
  direction: z.enum(['Outbound Request', 'Supplier Response', 'Internal Escalation Note']),
  subject: z.string().trim().min(5, 'Enter a concise subject line'),
  body: z.string().trim().min(12, 'Provide clear commercial or technical clarification details'),
  responseDueDate: z.string().optional(),
  attachmentRef: z.string().trim().optional(),
})

type ClarificationFormValues = z.infer<typeof clarificationSchema>

interface CaseClarificationsTabProps {
  caseId: string
  messages: SupplierClarificationMessage[]
  onUpdated: () => void
}

export function CaseClarificationsTab({
  caseId,
  messages,
  onUpdated,
}: CaseClarificationsTabProps) {
  const { notify } = useToast()

  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<ClarificationFormValues>({
    resolver: zodResolver(clarificationSchema),
    mode: 'onSubmit',
    reValidateMode: 'onChange',
    defaultValues: {
      direction: 'Outbound Request',
      subject: '',
      body: '',
      responseDueDate: '',
      attachmentRef: '',
    },
  })

  const onSubmit = async (values: ClarificationFormValues) => {
    try {
      await assuranceService.addClarification(caseId, values)
      notify({
        tone: 'success',
        title: `${values.direction} Recorded`,
        description: 'Logged in case communication thread (simulated dispatch) and Audit Trail.',
      })
      reset({ direction: 'Outbound Request', subject: '', body: '', responseDueDate: '', attachmentRef: '' })
      onUpdated()
    } catch (err) {
      notify({
        tone: 'error',
        title: 'Unable to Log Communication',
        description: err instanceof Error ? err.message : 'Unexpected error',
      })
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <div className="space-y-4 lg:col-span-7">
        <div className="flex items-start gap-2.5 rounded-md border border-blue-200 bg-blue-50/70 p-3 text-xs text-blue-950">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
          <span>
            <strong>Simulated Supplier Portal Dispatch:</strong> Messages logged here persist to the local case dossier. Outbound email and supplier portal webhooks activate when connected to the FastAPI backend.
          </span>
        </div>

        {messages.length === 0 ? (
          <EmptyState
            title="No supplier communications logged"
            description="Issue a formal clarification request or record an incoming supplier response using the form."
            icon={<Mail className="h-5 w-5" />}
          />
        ) : (
          messages.map((msg) => (
            <Card key={msg.id}>
              <CardHeader className="pb-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={
                        msg.direction === 'Supplier Response'
                          ? 'amber'
                          : msg.direction === 'Outbound Request'
                            ? 'blue'
                            : 'slate'
                      }
                    >
                      {msg.direction}
                    </Badge>
                    <span className="text-xs font-semibold text-slate-900">{msg.senderName}</span>
                    <span className="text-[11px] text-slate-500">({msg.senderOrganization})</span>
                  </div>
                  <span className="font-mono text-[11px] text-slate-500 tabular-nums">
                    {formatDateTime(msg.sentAt)}
                  </span>
                </div>
                <CardTitle className="mt-1 text-sm">{msg.subject}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5 pt-0">
                <p className="text-xs text-slate-700 leading-relaxed">{msg.body}</p>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                  {msg.responseDueDate && (
                    <span>
                      Response SLA Due: <strong className="text-slate-800">{formatDate(msg.responseDueDate)}</strong>
                    </span>
                  )}
                  {msg.attachmentRef && (
                    <span className="inline-flex items-center gap-1 font-mono text-blue-700">
                      <Paperclip className="h-3 w-3" />
                      {msg.attachmentRef}
                    </span>
                  )}
                </div>
              </CardContent>
            </Card>
          ))
        )}
      </div>

      <Card className="lg:col-span-5 h-fit">
        <CardHeader>
          <CardTitle>Log Clarification / Supplier Response</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
            <FormField label="Communication Type" required error={errors.direction?.message}>
              <Controller
                control={control}
                name="direction"
                render={({ field }) => (
                  <Select value={field.value} onValueChange={field.onChange}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="Outbound Request">Outbound Clarification Request</SelectItem>
                      <SelectItem value="Supplier Response">Recorded Supplier Response</SelectItem>
                      <SelectItem value="Internal Escalation Note">Internal Commercial / Legal Note</SelectItem>
                    </SelectContent>
                  </Select>
                )}
              />
            </FormField>

            <FormField label="Subject" htmlFor="clrSubject" required error={errors.subject?.message}>
              <Input
                id="clrSubject"
                placeholder="e.g. Request for Credit Note Number & Settlement Date"
                {...register('subject')}
              />
            </FormField>

            <FormField label="Message Details" htmlFor="clrBody" required error={errors.body?.message}>
              <Textarea
                id="clrBody"
                placeholder="Cite specific invoice lines, contract clauses, and expected supplier commitment..."
                {...register('body')}
              />
            </FormField>

            <div className="grid gap-3 sm:grid-cols-2">
              <FormField label="Response Due Date" htmlFor="clrDue">
                <Input id="clrDue" type="date" {...register('responseDueDate')} />
              </FormField>
              <FormField label="Evidence Attachment Ref" htmlFor="clrAtt">
                <Input id="clrAtt" placeholder="e.g. DOC-2026-8912" {...register('attachmentRef')} />
              </FormField>
            </div>

            <Button type="submit" disabled={isSubmitting} className="w-full">
              <Send className="h-3.5 w-3.5" />
              {isSubmitting ? 'Recording...' : 'Record Communication'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
