import * as React from 'react'
import {
  AlertCircle,
  MessageSquarePlus,
  Network,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Square,
  Trash2,
  User,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { StructuredAiResponseCard } from './components/StructuredAiResponseCard'
import {
  createInitialConversations,
  generateAiAnalysis,
  SUGGESTED_AI_QUESTIONS,
} from './aiMockEngine'
import type { AiChatMessage, AiConversation } from '@/types/platformWorkspaces'

const CONVERSATION_STORAGE_KEY = 'scc_conversational_ai_history_v1'

function loadConversations(): AiConversation[] {
  try {
    const raw = window.localStorage.getItem(CONVERSATION_STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as AiConversation[]
      if (Array.isArray(parsed) && parsed.length > 0) return parsed
    }
  } catch {
    // Fallback cleanly
  }
  return createInitialConversations()
}

export function ConversationalAiPage() {
  const navigate = useNavigate()
  const [conversations, setConversations] = React.useState<AiConversation[]>(loadConversations)
  const [activeId, setActiveId] = React.useState<string>(() => loadConversations()[0]?.id ?? '')
  const [historyFilter, setHistoryFilter] = React.useState('')
  const [draft, setDraft] = React.useState('')
  const [isStreaming, setIsStreaming] = React.useState(false)
  const [streamingText, setStreamingText] = React.useState('')
  const [simulateErrorNext, setSimulateErrorNext] = React.useState(false)
  const streamTimerRef = React.useRef<number | null>(null)
  const bottomRef = React.useRef<HTMLDivElement | null>(null)

  const activeConversation =
    conversations.find((c) => c.id === activeId) ?? conversations[0] ?? null

  React.useEffect(() => {
    try {
      window.localStorage.setItem(CONVERSATION_STORAGE_KEY, JSON.stringify(conversations))
    } catch {
      // Ignore storage quota errors
    }
  }, [conversations])

  React.useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [activeConversation?.messages.length, streamingText])

  React.useEffect(() => {
    return () => {
      if (streamTimerRef.current !== null) {
        window.clearInterval(streamTimerRef.current)
      }
    }
  }, [])

  const stopStreaming = () => {
    if (streamTimerRef.current !== null) {
      window.clearInterval(streamTimerRef.current)
      streamTimerRef.current = null
    }
    setIsStreaming(false)
    setStreamingText('')
  }

  const handleNewConversation = () => {
    stopStreaming()
    const newConv: AiConversation = {
      id: `conv-${Date.now()}`,
      title: 'New Assurance Investigation',
      updatedAt: new Date().toISOString(),
      category: 'General',
      messages: [],
    }
    setConversations((prev) => [newConv, ...prev])
    setActiveId(newConv.id)
    setDraft('')
  }

  const handleDeleteConversation = (id: string, e: React.MouseEvent) => {
    e.stopPropagation()
    setConversations((prev) => {
      const remaining = prev.filter((c) => c.id !== id)
      if (remaining.length === 0) {
        const fresh: AiConversation = {
          id: `conv-${Date.now()}`,
          title: 'New Assurance Investigation',
          updatedAt: new Date().toISOString(),
          category: 'General',
          messages: [],
        }
        setActiveId(fresh.id)
        return [fresh]
      }
      if (activeId === id) setActiveId(remaining[0].id)
      return remaining
    })
  }

  const sendPrompt = (promptText: string) => {
    const trimmed = promptText.trim()
    if (!trimmed || isStreaming) return

    let targetConvId = activeConversation?.id
    if (!targetConvId) {
      const created: AiConversation = {
        id: `conv-${Date.now()}`,
        title: trimmed.slice(0, 44),
        updatedAt: new Date().toISOString(),
        category: 'General',
        messages: [],
      }
      targetConvId = created.id
      setConversations((prev) => [created, ...prev])
      setActiveId(created.id)
    }

    const nowIso = new Date().toISOString()
    const userMsg: AiChatMessage = {
      id: `msg-u-${Date.now()}`,
      role: 'user',
      timestamp: nowIso,
      content: trimmed,
    }

    setConversations((prev) =>
      prev.map((c) =>
        c.id === targetConvId
          ? {
              ...c,
              title: c.messages.length === 0 ? trimmed.slice(0, 46) : c.title,
              updatedAt: nowIso,
              messages: [...c.messages, userMsg],
            }
          : c
      )
    )
    setDraft('')

    if (simulateErrorNext) {
      setSimulateErrorNext(false)
      const errMsg: AiChatMessage = {
        id: `msg-err-${Date.now()}`,
        role: 'assistant',
        timestamp: new Date().toISOString(),
        content: '',
        error:
          'Simulated AI reasoning timeout while querying correlated ERP/QMS evidence. Click Retry to execute the analysis.',
      }
      setConversations((prev) =>
        prev.map((c) =>
          c.id === targetConvId ? { ...c, messages: [...c.messages, errMsg] } : c
        )
      )
      return
    }

    const { summaryText, structured } = generateAiAnalysis(trimmed)
    const words = summaryText.split(' ')
    let cursor = 0
    setIsStreaming(true)
    setStreamingText('')

    streamTimerRef.current = window.setInterval(() => {
      cursor += 3
      if (cursor >= words.length) {
        if (streamTimerRef.current !== null) {
          window.clearInterval(streamTimerRef.current)
          streamTimerRef.current = null
        }
        const assistantMsg: AiChatMessage = {
          id: `msg-a-${Date.now()}`,
          role: 'assistant',
          timestamp: new Date().toISOString(),
          content: summaryText,
          structured,
        }
        setConversations((prev) =>
          prev.map((c) =>
            c.id === targetConvId
              ? { ...c, updatedAt: assistantMsg.timestamp, messages: [...c.messages, assistantMsg] }
              : c
          )
        )
        setIsStreaming(false)
        setStreamingText('')
      } else {
        setStreamingText(words.slice(0, cursor).join(' '))
      }
    }, 35)
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    sendPrompt(draft)
  }

  const filteredConversations = conversations.filter((c) =>
    !historyFilter.trim()
      ? true
      : c.title.toLowerCase().includes(historyFilter.trim().toLowerCase())
  )

  return (
    <div className="space-y-4">
      <PageHeader
        title="Conversational AI"
        description="Agentic Supplier Contract Compliance & Assurance reasoning across obligations, PO/GRN/invoice variances, quality holds, and supplier emails — backed by deterministic verification and human approval."
        actions={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setSimulateErrorNext((prev) => !prev)}
              title="Toggle simulated failure state on next query to test recovery UX"
            >
              <AlertCircle className="h-3.5 w-3.5" />
              {simulateErrorNext ? 'Error Sim: Armed' : 'Test Error State'}
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigate('/evidence-correlation')}
            >
              <Network className="h-3.5 w-3.5" />
              Evidence Correlation
            </Button>
            <Button size="sm" onClick={handleNewConversation}>
              <MessageSquarePlus className="h-3.5 w-3.5" />
              New Conversation
            </Button>
          </>
        }
      />

      {/* Main Split Workspace */}
      <div className="grid gap-4 lg:grid-cols-12 min-h-[640px]">
        {/* Left Conversation History Sidebar */}
        <aside className="lg:col-span-3 flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden">
          <div className="border-b border-slate-200 p-3 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-900">Conversations</span>
              <span className="text-[11px] text-slate-400 tabular-nums">
                {conversations.length} threads
              </span>
            </div>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <Input
                value={historyFilter}
                onChange={(e) => setHistoryFilter(e.target.value)}
                placeholder="Search threads..."
                className="h-8 pl-8 text-xs"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-slate-100 max-h-[560px]">
            {filteredConversations.map((conv) => {
              const isSelected = conv.id === activeConversation?.id
              return (
                <div
                  key={conv.id}
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    stopStreaming()
                    setActiveId(conv.id)
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      stopStreaming()
                      setActiveId(conv.id)
                    }
                  }}
                  className={`group flex items-start justify-between gap-2 px-3 py-2.5 text-left transition-colors cursor-pointer ${
                    isSelected ? 'bg-blue-50/80 border-l-2 border-l-blue-700' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div
                      className={`truncate text-xs font-medium ${
                        isSelected ? 'text-blue-900' : 'text-slate-800'
                      }`}
                    >
                      {conv.title}
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                      <span>{conv.category}</span>
                      <span>•</span>
                      <span>{conv.messages.length} msgs</span>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => handleDeleteConversation(conv.id, e)}
                    aria-label="Delete conversation"
                    className="opacity-0 group-hover:opacity-100 rounded p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700 cursor-pointer"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              )
            })}
          </div>
        </aside>

        {/* Right Chat & Structured Evidence Workspace */}
        <section className="lg:col-span-9 flex flex-col rounded-lg border border-slate-200 bg-white overflow-hidden">
          {/* Conversation Header */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/60 px-4 py-2.5">
            <div className="flex items-center gap-2 min-w-0">
              <div className="flex h-6 w-6 items-center justify-center rounded-md bg-blue-700 text-white">
                <Sparkles className="h-3.5 w-3.5" />
              </div>
              <div className="min-w-0">
                <div className="truncate text-xs font-semibold text-slate-900">
                  {activeConversation?.title ?? 'SCC Obligation Intelligence'}
                </div>
                <div className="text-[11px] text-slate-500">
                  Correlates Contracts, ERP POs, WMS GRNs, QMS NCRs, AP Invoices & Supplier Emails
                </div>
              </div>
            </div>
            <span className="rounded border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-medium text-slate-600">
              Mock Intelligence Engine
            </span>
          </div>

          {/* Message Stream */}
          <div className="flex-1 overflow-y-auto px-4 py-5 space-y-5 max-h-[540px]">
            {(!activeConversation || activeConversation.messages.length === 0) && !isStreaming ? (
              <div className="mx-auto max-w-2xl py-6 space-y-5">
                <div className="text-center space-y-1.5">
                  <h2 className="text-base font-semibold text-slate-900">
                    Ask anything about supplier compliance, pricing, delivery, or evidence
                  </h2>
                  <p className="text-xs text-slate-500">
                    Every answer returns structured expected-vs-actual tables, deterministic exposure figures, source citations, and direct case actions.
                  </p>
                </div>

                <div className="grid gap-2 sm:grid-cols-2">
                  {SUGGESTED_AI_QUESTIONS.map((item) => (
                    <button
                      key={item.prompt}
                      type="button"
                      onClick={() => sendPrompt(item.prompt)}
                      className="rounded-md border border-slate-200 bg-slate-50/60 p-3 text-left hover:border-blue-300 hover:bg-blue-50/40 transition-colors cursor-pointer"
                    >
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-blue-700">
                        {item.label}
                      </div>
                      <div className="mt-1 text-xs font-medium text-slate-800 leading-snug">
                        {item.prompt}
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                {activeConversation?.messages.map((msg, idx) => (
                  <div
                    key={msg.id}
                    className={`flex items-start gap-3 ${
                      msg.role === 'user' ? 'justify-end' : 'justify-start'
                    }`}
                  >
                    {msg.role === 'assistant' && (
                      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-slate-900 text-white">
                        <Sparkles className="h-3.5 w-3.5" />
                      </div>
                    )}

                    <div
                      className={
                        msg.role === 'user'
                          ? 'max-w-[82%] rounded-lg bg-blue-700 px-3.5 py-2.5 text-xs text-white leading-relaxed'
                          : 'flex-1 min-w-0 max-w-full'
                      }
                    >
                      {msg.error ? (
                        <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800 flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
                            <span>{msg.error}</span>
                          </div>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              const prevUser = activeConversation.messages
                                .slice(0, idx)
                                .reverse()
                                .find((m) => m.role === 'user')
                              if (prevUser) sendPrompt(prevUser.content)
                            }}
                          >
                            <RefreshCw className="h-3 w-3" />
                            Retry
                          </Button>
                        </div>
                      ) : (
                        <>
                          <div
                            className={
                              msg.role === 'assistant'
                                ? 'text-xs text-slate-800 leading-relaxed'
                                : undefined
                            }
                          >
                            {msg.content}
                          </div>
                          {msg.structured && (
                            <StructuredAiResponseCard
                              block={msg.structured}
                              onFollowUpClick={(q) => sendPrompt(q)}
                            />
                          )}
                        </>
                      )}
                    </div>

                    {msg.role === 'user' && (
                      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-slate-200 text-slate-700">
                        <User className="h-3.5 w-3.5" />
                      </div>
                    )}
                  </div>
                ))}

                {isStreaming && (
                  <div className="flex items-start gap-3">
                    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-slate-900 text-white">
                      <Sparkles className="h-3.5 w-3.5 animate-pulse" />
                    </div>
                    <div className="flex-1 rounded-lg border border-blue-200 bg-blue-50/40 px-3.5 py-2.5 text-xs text-slate-800 space-y-2">
                      <div className="flex items-center justify-between text-[11px] font-medium text-blue-800">
                        <span>Correlating contracts, ERP POs, GRNs, QMS & supplier emails...</span>
                        <button
                          type="button"
                          onClick={stopStreaming}
                          className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] text-slate-600 hover:bg-white cursor-pointer"
                        >
                          <Square className="h-2.5 w-2.5 fill-current" />
                          Stop
                        </button>
                      </div>
                      <p className="leading-relaxed">
                        {streamingText}
                        <span className="inline-block h-3.5 w-1.5 ml-0.5 bg-blue-700 animate-pulse align-middle" />
                      </p>
                    </div>
                  </div>
                )}
              </>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Prompt Composer */}
          <form onSubmit={handleSubmit} className="border-t border-slate-200 bg-slate-50/60 p-3 space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {SUGGESTED_AI_QUESTIONS.slice(0, 4).map((s) => (
                <button
                  key={s.label}
                  type="button"
                  disabled={isStreaming}
                  onClick={() => sendPrompt(s.prompt)}
                  className="rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 hover:border-blue-300 hover:text-blue-700 disabled:opacity-50 cursor-pointer"
                >
                  {s.label}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <Input
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder="Ask e.g. 'Investigate PO-2026-44812' or 'Which invoices are on quality hold?'..."
                className="bg-white text-xs h-9"
                disabled={isStreaming}
              />
              <Button type="submit" size="sm" disabled={isStreaming || !draft.trim()} className="h-9 px-4">
                <Send className="h-3.5 w-3.5" />
                Send
              </Button>
            </div>
          </form>
        </section>
      </div>
    </div>
  )
}
