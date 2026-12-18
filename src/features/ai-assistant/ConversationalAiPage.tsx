import { Sparkles } from 'lucide-react'
import { PageHeader } from '@/components/layout/PageHeader'
import { EmptyState } from '@/components/shared/AsyncStates'

export function ConversationalAiPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Conversational AI"
        description="Evidence-grounded supplier assurance investigation workspace."
      />

      <EmptyState
        icon={<Sparkles className="h-5 w-5 text-blue-600" />}
        title="Agentic AI runtime not yet connected"
        description="Simulated and mock AI responses are disabled in Live Mode. Connect the future backend agent orchestration service to query live PostgreSQL suppliers, contracts, and financial assurance evaluations."
      />
    </div>
  )
}
