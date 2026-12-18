import * as React from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Archive,
  ArrowLeft,
  Briefcase,
  ClipboardCheck,
  Database,
  FileText,
  Flag,
  FolderOpen,
  Inbox,
  Mail,
  MessageSquare,
  Network,
  Paperclip,
  Plus,
  RotateCcw,
  Search,
  Send,
  ShieldCheck,
} from 'lucide-react'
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
import { StatusBadge } from '@/components/shared/StatusBadge'
import { useToast } from '@/components/shared/ToastProvider'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { INITIAL_SUPPLIERS } from '@/mocks/manufacturingData'
import { emailSimulatorStore } from '@/simulators/email/emailStore'
import type { EmailAttachment, EmailFolder, SimulatedEmail } from '@/types/platformWorkspaces'

const FOLDERS: Array<{
  key: EmailFolder
  label: string
  icon: React.ComponentType<{ className?: string }>
}> = [
  { key: 'inbox', label: 'Inbox', icon: Inbox },
  { key: 'sent', label: 'Sent', icon: Send },
  { key: 'conversations', label: 'Supplier Conversations', icon: MessageSquare },
  { key: 'flagged', label: 'Flagged Emails', icon: Flag },
  { key: 'attachments', label: 'Attachments', icon: Paperclip },
  { key: 'archived', label: 'Archived', icon: Archive },
]

export function EmailSimulatorPage() {
  const navigate = useNavigate()
  const { notify } = useToast()
  const { user } = useAuthRole()
  const [snapshot, setSnapshot] = React.useState(() => emailSimulatorStore.getSnapshot())
  const [folder, setFolder] = React.useState<EmailFolder>('inbox')
  const [search, setSearch] = React.useState('')
  const [scenarioFilter, setScenarioFilter] = React.useState<string>('ALL')
  const [selectedId, setSelectedId] = React.useState<string>(() => snapshot.emails[0]?.id ?? '')
  const [replyDraft, setReplyDraft] = React.useState('')
  const [previewAttachment, setPreviewAttachment] = React.useState<EmailAttachment | null>(null)
  const [composeOpen, setComposeOpen] = React.useState(false)

  // New Inbound Supplier Email form state
  const [newSupplierId, setNewSupplierId] = React.useState(INITIAL_SUPPLIERS[0].id)
  const [newPoNumber, setNewPoNumber] = React.useState('PO-2026-45209')
  const [newSubject, setNewSubject] = React.useState(
    'Unilateral Q1 Surcharge Notice & Partial Shipment Update'
  )
  const [newScenarioTag, setNewScenarioTag] =
    React.useState<SimulatedEmail['scenarioTag']>('Price Revision Request')
  const [newRelation, setNewRelation] =
    React.useState<SimulatedEmail['evidenceRelation']>('Contradicts Contract')
  const [newBody, setNewBody] = React.useState(
    'We are applying a +$38/unit energy surcharge on the current PO shipment and confirming partial dispatch across two deliveries.'
  )
  const [newAttachment, setNewAttachment] = React.useState('Supplier_Surcharge_Notice.pdf')

  React.useEffect(() => {
    return emailSimulatorStore.subscribe(() => {
      setSnapshot(emailSimulatorStore.getSnapshot())
    })
  }, [])

  const emails = snapshot.emails

  const filteredEmails = React.useMemo(() => {
    const q = search.trim().toLowerCase()
    return emails.filter((e) => {
      if (folder === 'inbox' && e.folder !== 'inbox') return false
      if (folder === 'sent' && e.folder !== 'sent') return false
      if (folder === 'archived' && e.folder !== 'archived') return false
      if (folder === 'flagged' && !e.flagged) return false
      if (folder === 'attachments' && e.attachments.length === 0) return false
      if (scenarioFilter !== 'ALL' && e.scenarioTag !== scenarioFilter) return false
      if (q) {
        const hay = `${e.subject} ${e.fromName} ${e.supplierName} ${e.contractNumber} ${e.poNumber ?? ''} ${e.invoiceNumber ?? ''} ${e.preview}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [emails, folder, search, scenarioFilter])

  const selectedEmail: SimulatedEmail | null =
    filteredEmails.find((e) => e.id === selectedId) ?? filteredEmails[0] ?? null

  const handleSelectEmail = (email: SimulatedEmail) => {
    setSelectedId(email.id)
    setPreviewAttachment(null)
    if (!email.read) {
      emailSimulatorStore.markEmailRead(email.id)
    }
  }

  const handleSendReply = (e: React.FormEvent) => {
    e.preventDefault()
    if (!selectedEmail || !replyDraft.trim()) return
    emailSimulatorStore.replyToEmail(selectedEmail.id, replyDraft, user.name, user.email)
    setReplyDraft('')
    notify({
      tone: 'success',
      title: 'Reply Saved (Browser Simulator)',
      description: `Added response to ${selectedEmail.emailCode} in browser localStorage (not synced to FastAPI PostgreSQL).`,
    })
  }

  const handleLogSupplierEmail = (e: React.FormEvent) => {
    e.preventDefault()
    if (!newSubject.trim() || !newBody.trim()) return
    const created = emailSimulatorStore.receiveSupplierEmail({
      supplierId: newSupplierId,
      poNumber: newPoNumber,
      subject: newSubject,
      scenarioTag: newScenarioTag,
      body: newBody,
      evidenceRelation: newRelation,
      evidenceNote: newBody.trim().slice(0, 160),
      attachmentName: newAttachment,
    })
    setFolder('inbox')
    setSelectedId(created.id)
    setComposeOpen(false)
    notify({
      tone: created.evidenceRelation === 'Contradicts Contract' ? 'error' : 'success',
      title: `Received ${created.emailCode} (Browser Simulator)`,
      description: 'Saved in browser ApexMail localStorage only (not synced to FastAPI PostgreSQL).',
    })
  }

  const countForFolder = (key: EmailFolder): number => {
    if (key === 'inbox') return emails.filter((e) => e.folder === 'inbox').length
    if (key === 'sent') return emails.filter((e) => e.folder === 'sent').length
    if (key === 'flagged') return emails.filter((e) => e.flagged).length
    if (key === 'attachments') return emails.filter((e) => e.attachments.length > 0).length
    if (key === 'archived') return emails.filter((e) => e.folder === 'archived').length
    return emails.length
  }

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900 flex flex-col">
      {/* Standalone Enterprise Email Client Header (Distinct from SCC) */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-indigo-900/30 bg-[#171E38] px-4 lg:px-6 text-white">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-indigo-500 text-white">
            <Mail className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold tracking-tight truncate">
                ApexMail — Supplier Communications
              </span>
              <span className="hidden sm:inline rounded bg-indigo-500/20 border border-indigo-400/30 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-200">
                External Email Simulator
              </span>
            </div>
            <div className="text-[11px] text-indigo-200/70 truncate">
              Simulated Enterprise Mail Server • Supplier threads & attachments indexed as SCC evidence
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/erp-simulator')}
            className="hidden sm:inline-flex border-indigo-700/60 bg-transparent text-indigo-100 hover:bg-indigo-900/60 hover:text-white"
          >
            <Database className="h-3.5 w-3.5" />
            ERP
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/qms-simulator')}
            className="hidden lg:inline-flex border-indigo-700/60 bg-transparent text-indigo-100 hover:bg-indigo-900/60 hover:text-white"
          >
            <ClipboardCheck className="h-3.5 w-3.5" />
            QMS
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => navigate('/document-simulator')}
            className="hidden lg:inline-flex border-indigo-700/60 bg-transparent text-indigo-100 hover:bg-indigo-900/60 hover:text-white"
          >
            <FolderOpen className="h-3.5 w-3.5" />
            DMS
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              emailSimulatorStore.reset()
              notify({ tone: 'info', title: 'Email Demo Reset', description: 'Restored initial supplier threads.' })
            }}
            className="hidden sm:inline-flex border-indigo-700/60 bg-transparent text-indigo-100 hover:bg-indigo-900/60 hover:text-white"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </Button>
          <Button
            size="sm"
            onClick={() => navigate('/evidence-correlation')}
            className="bg-indigo-600 hover:bg-indigo-500 text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Return to SCC
          </Button>
        </div>
      </header>

      {/* 3-Column Enterprise Mail Layout */}
      <div className="flex-1 grid lg:grid-cols-12 min-h-0">
        {/* Column 1: Mail Folders */}
        <aside className="lg:col-span-2 border-b lg:border-b-0 lg:border-r border-slate-200 bg-white p-3 space-y-4">
          <Button
            size="sm"
            onClick={() => setComposeOpen(true)}
            className="w-full bg-indigo-600 hover:bg-indigo-700 text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            Log Supplier Email
          </Button>
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-2">
            Mailboxes
          </div>
          <nav className="flex lg:flex-col gap-1 overflow-x-auto pb-1 lg:pb-0">
            {FOLDERS.map((f) => {
              const Icon = f.icon
              const active = folder === f.key
              return (
                <button
                  key={f.key}
                  type="button"
                  onClick={() => setFolder(f.key)}
                  className={`flex items-center justify-between gap-2 rounded-md px-2.5 py-2 text-xs font-medium whitespace-nowrap cursor-pointer transition-colors ${
                    active
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    <span>{f.label}</span>
                  </span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] tabular-nums ${
                      active ? 'bg-indigo-500 text-white' : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {countForFolder(f.key)}
                  </span>
                </button>
              )
            })}
          </nav>

          <div className="hidden lg:block border-t border-slate-100 pt-3 px-2 space-y-1.5">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Scenario Filter
            </div>
            {[
              'ALL',
              'Price Revision Request',
              'Updated Invoice',
              'Partial Shipment',
              'Quality Rejection Response',
              'Delivery Delay',
              'Material Shortage',
              'Replacement Dispatch',
            ].map((tag) => (
              <button
                key={tag}
                type="button"
                onClick={() => setScenarioFilter(tag)}
                className={`block w-full truncate rounded px-2 py-1 text-left text-[11px] cursor-pointer ${
                  scenarioFilter === tag
                    ? 'bg-indigo-50 font-semibold text-indigo-800'
                    : 'text-slate-600 hover:bg-slate-50'
                }`}
              >
                {tag === 'ALL' ? 'All Scenarios' : tag}
              </button>
            ))}
          </div>
        </aside>

        {/* Column 2: Email Thread List */}
        <section className="lg:col-span-4 border-b lg:border-b-0 lg:border-r border-slate-200 bg-white flex flex-col max-h-[calc(100vh-56px)]">
          <div className="border-b border-slate-200 p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search supplier, PO, invoice, subject..."
                className="h-8.5 pl-8 text-xs"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
            {filteredEmails.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">
                No supplier emails match this folder or filter.
              </div>
            ) : (
              filteredEmails.map((email) => {
                const active = selectedEmail?.id === email.id
                return (
                  <div
                    key={email.id}
                    role="button"
                    tabIndex={0}
                    onClick={() => handleSelectEmail(email)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') handleSelectEmail(email)
                    }}
                    className={`p-3.5 transition-colors cursor-pointer ${
                      active
                        ? 'bg-indigo-50/70 border-l-2 border-l-indigo-600'
                        : 'hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        {!email.read && (
                          <span className="h-2 w-2 shrink-0 rounded-full bg-indigo-600" />
                        )}
                        <span className="truncate text-xs font-semibold text-slate-900">
                          {email.fromName}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0 text-[10px] text-slate-400">
                        {email.attachments.length > 0 && <Paperclip className="h-3 w-3 text-slate-400" />}
                        {email.flagged && <Flag className="h-3 w-3 fill-amber-500 text-amber-500" />}
                        <span className="tabular-nums">{email.receivedAt.slice(5, 10)}</span>
                      </div>
                    </div>
                    <div className="mt-1 truncate text-xs font-medium text-slate-800">
                      {email.subject}
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-500 leading-snug">
                      {email.preview}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                        {email.contractNumber}
                      </span>
                      {email.poNumber && (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                          {email.poNumber}
                        </span>
                      )}
                      <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                        {email.scenarioTag}
                      </span>
                    </div>
                  </div>
                )
              })
            )}
          </div>
        </section>

        {/* Column 3: Email Reader, Attachments & SCC Evidence Correlation */}
        <main className="lg:col-span-6 bg-slate-50/70 flex flex-col max-h-[calc(100vh-56px)] overflow-y-auto p-4 lg:p-5 space-y-4">
          {!selectedEmail ? (
            <div className="flex flex-1 items-center justify-center text-xs text-slate-500">
              Select a supplier email to inspect conversation threads, attachments, and SCC evidence links.
            </div>
          ) : (
            <>
              {/* Email Subject & Controls */}
              <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] font-semibold text-indigo-700">
                        {selectedEmail.emailCode}
                      </span>
                      <StatusBadge status={selectedEmail.scenarioTag} showDot={false} />
                      <StatusBadge
                        status={
                          selectedEmail.evidenceRelation === 'Contradicts Contract'
                            ? 'Contradicts'
                            : selectedEmail.evidenceRelation === 'Supports Finding'
                              ? 'Supports'
                              : 'Contextual'
                        }
                      />
                    </div>
                    <h2 className="text-base font-semibold text-slate-900">
                      {selectedEmail.subject}
                    </h2>
                    <div className="text-xs text-slate-500">
                      <strong className="text-slate-800">{selectedEmail.supplierName}</strong> •{' '}
                      {selectedEmail.fromName} ({selectedEmail.fromRole})
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => emailSimulatorStore.toggleEmailFlag(selectedEmail.id)}
                    >
                      <Flag
                        className={`h-3.5 w-3.5 ${
                          selectedEmail.flagged ? 'fill-amber-500 text-amber-500' : ''
                        }`}
                      />
                      {selectedEmail.flagged ? 'Flagged' : 'Flag'}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        emailSimulatorStore.archiveEmail(selectedEmail.id)
                        notify({ tone: 'info', title: 'Mailbox Updated', description: `Updated folder for ${selectedEmail.emailCode}.` })
                      }}
                    >
                      <Archive className="h-3.5 w-3.5" />
                      {selectedEmail.folder === 'archived' ? 'Unarchive' : 'Archive'}
                    </Button>
                  </div>
                </div>

                {/* SCC Evidence Relationship Strip */}
                <div className="rounded-md border border-indigo-200/80 bg-indigo-50/50 p-3 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-indigo-950">
                      <ShieldCheck className="h-4 w-4 text-indigo-700" />
                      SCC Email-to-Evidence Correlation
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                      <span className="rounded bg-white px-2 py-0.5 border border-indigo-200 text-slate-800">
                        Contract: {selectedEmail.contractNumber}
                      </span>
                      {selectedEmail.poNumber && (
                        <span className="rounded bg-white px-2 py-0.5 border border-indigo-200 text-slate-800">
                          PO: {selectedEmail.poNumber}
                        </span>
                      )}
                      {selectedEmail.invoiceNumber && (
                        <span className="rounded bg-white px-2 py-0.5 border border-indigo-200 text-slate-800">
                          INV: {selectedEmail.invoiceNumber}
                        </span>
                      )}
                    </div>
                  </div>
                  <p className="text-xs text-indigo-900/90 leading-relaxed">
                    {selectedEmail.evidenceNote}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 pt-0.5">
                    {selectedEmail.correlationChainId && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="bg-white h-7.5 text-xs"
                        onClick={() =>
                          navigate(`/evidence-correlation?chain=${selectedEmail.correlationChainId}`)
                        }
                      >
                        <Network className="h-3.5 w-3.5" />
                        Inspect Evidence Graph in SCC
                      </Button>
                    )}
                    {selectedEmail.caseId && (
                      <Button
                        size="sm"
                        className="h-7.5 text-xs"
                        onClick={() => navigate(`/assurance-cases/${selectedEmail.caseId}`)}
                      >
                        <Briefcase className="h-3.5 w-3.5" />
                        Open Case {selectedEmail.caseNumber}
                      </Button>
                    )}
                  </div>
                </div>

                {/* Attachments */}
                {selectedEmail.attachments.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Attachments ({selectedEmail.attachments.length})
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      {selectedEmail.attachments.map((att) => (
                        <button
                          key={att.id}
                          type="button"
                          onClick={() =>
                            setPreviewAttachment((prev) => (prev?.id === att.id ? null : att))
                          }
                          className={`flex items-start gap-2.5 rounded-md border p-2.5 text-left text-xs transition-colors cursor-pointer ${
                            previewAttachment?.id === att.id
                              ? 'border-indigo-400 bg-indigo-50/50'
                              : 'border-slate-200 bg-slate-50/60 hover:bg-white'
                          }`}
                        >
                          <FileText className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
                          <div className="min-w-0">
                            <div className="truncate font-medium text-slate-900">{att.fileName}</div>
                            <div className="text-[10px] text-slate-500">
                              {att.fileType} • {att.sizeKb} KB
                              {att.linkedDocCode ? ` • ${att.linkedDocCode}` : ''}
                            </div>
                          </div>
                        </button>
                      ))}
                    </div>

                    {previewAttachment && (
                      <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs">
                        <div className="font-semibold text-slate-900">
                          Extracted Attachment Summary — {previewAttachment.fileName}
                        </div>
                        <p className="mt-1 text-slate-700 leading-relaxed">
                          {previewAttachment.extractedSummary}
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Conversation Thread Messages */}
              <div className="space-y-3">
                {selectedEmail.thread.map((msg) => (
                  <div
                    key={msg.id}
                    className="rounded-lg border border-slate-200 bg-white p-4 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2">
                      <div className="text-xs">
                        <span className="font-semibold text-slate-900">{msg.senderName}</span>{' '}
                        <span className="text-slate-400">&lt;{msg.senderEmail}&gt;</span>
                      </div>
                      <span className="font-mono text-[11px] text-slate-400">
                        {msg.timestamp.replace('T', ' ').slice(0, 16)} UTC
                      </span>
                    </div>
                    <pre className="whitespace-pre-wrap font-sans text-xs text-slate-800 leading-relaxed">
                      {msg.body}
                    </pre>
                  </div>
                ))}
              </div>

              {/* Quick Reply Composer */}
              <form
                onSubmit={handleSendReply}
                className="rounded-lg border border-slate-200 bg-white p-3.5 space-y-2.5"
              >
                <div className="text-xs font-semibold text-slate-800">
                  Reply to {selectedEmail.fromName} ({selectedEmail.fromEmail})
                </div>
                <textarea
                  rows={3}
                  value={replyDraft}
                  onChange={(e) => setReplyDraft(e.target.value)}
                  placeholder="Write supplier clarification or credit memo request..."
                  className="w-full rounded-md border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-800 focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] text-slate-400">
                    Simulated reply — appends to thread and emits an SCC communication event
                  </span>
                  <Button type="submit" size="sm" disabled={!replyDraft.trim()}>
                    <Send className="h-3.5 w-3.5" />
                    Send Reply
                  </Button>
                </div>
              </form>
            </>
          )}
        </main>
      </div>

      {/* Log Simulated Inbound Supplier Email Dialog */}
      <Dialog open={composeOpen} onOpenChange={setComposeOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Log Inbound Supplier Email (ApexMail)</DialogTitle>
            <DialogDescription>
              Simulates an incoming supplier email in ApexMail referencing a PO and emits a webhook event to SCC via simulated n8n workflow WF-MAIL-02.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleLogSupplierEmail} className="space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Supplier</label>
                <Select value={newSupplierId} onValueChange={setNewSupplierId}>
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {INITIAL_SUPPLIERS.map((s) => (
                      <SelectItem key={s.id} value={s.id}>{s.legalName}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Referenced PO Number</label>
                <Input
                  value={newPoNumber}
                  onChange={(e) => setNewPoNumber(e.target.value)}
                  placeholder="e.g. PO-2026-45209"
                />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Scenario Tag</label>
                <Select
                  value={newScenarioTag}
                  onValueChange={(v) => setNewScenarioTag(v as SimulatedEmail['scenarioTag'])}
                >
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Price Revision Request">Price Revision Request</SelectItem>
                    <SelectItem value="Partial Shipment">Partial Shipment</SelectItem>
                    <SelectItem value="Quality Rejection Response">Quality Rejection Response</SelectItem>
                    <SelectItem value="Delivery Delay">Delivery Delay</SelectItem>
                    <SelectItem value="Updated Invoice">Updated Invoice</SelectItem>
                    <SelectItem value="Material Shortage">Material Shortage</SelectItem>
                    <SelectItem value="Replacement Dispatch">Replacement Dispatch</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <label className="font-medium text-slate-700">Contract Evidence Alignment</label>
                <Select
                  value={newRelation}
                  onValueChange={(v) => setNewRelation(v as SimulatedEmail['evidenceRelation'])}
                >
                  <SelectTrigger className="text-xs"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Contradicts Contract">Contradicts Contract</SelectItem>
                    <SelectItem value="Supports Finding">Supports Finding</SelectItem>
                    <SelectItem value="Contextual Evidence">Contextual Evidence</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Subject</label>
              <Input value={newSubject} onChange={(e) => setNewSubject(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Email Body</label>
              <Textarea rows={3} value={newBody} onChange={(e) => setNewBody(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="font-medium text-slate-700">Optional Attachment Filename</label>
              <Input
                value={newAttachment}
                onChange={(e) => setNewAttachment(e.target.value)}
                placeholder="e.g. Price_Surcharge_Notice.pdf"
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setComposeOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" className="bg-indigo-600 hover:bg-indigo-700 text-white">
                Receive Email & Emit WF-MAIL-02
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
