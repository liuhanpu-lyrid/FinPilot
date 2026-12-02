import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { ApiError, apiRequest } from '../services/api.ts'
import { EvidenceCards, ReplyText } from '../features/advisor/EvidenceCards.tsx'
import { composerEnabled, confidenceLabel, displayReply, isProviderFailure, showsToolFallback, visibleWarnings } from '../features/advisor/display.ts'
import type { AgentMessage, AgentSession, AgentStatus, AgentTrace, ChatReply } from '../features/advisor/types.ts'

const SUGGESTIONS = [
  'What was my signed net expense last month?',
  'What is my current tracked balance?',
  'How much Dining budget is left this month?',
  'Can I save HK$20,000 in six months?',
  '我上个月的净支出是多少？',
]

type SessionList = { items: AgentSession[]; total: number }
type MessageList = { items: AgentMessage[]; total: number }

async function loadMessages(sessionId: string): Promise<AgentMessage[]> {
  const first = await apiRequest<MessageList>(`/api/v1/agent/sessions/${sessionId}/messages?page=1&page_size=100`)
  if (first.total <= first.items.length) {
    return first.items
  }
  const second = await apiRequest<MessageList>(`/api/v1/agent/sessions/${sessionId}/messages?page=2&page_size=100`)
  return [...first.items, ...second.items]
}

export function AdvisorPage(): ReactNode {
  const queryClient = useQueryClient()
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [lastMessage, setLastMessage] = useState('')
  const [error, setError] = useState<string | null>(null)
  const status = useQuery({
    queryKey: ['agent-status'],
    queryFn: () => apiRequest<AgentStatus>('/api/v1/agent/status'),
  })
  const sessions = useQuery({
    queryKey: ['agent-sessions'],
    queryFn: () => apiRequest<SessionList>('/api/v1/agent/sessions?page=1&page_size=50'),
  })
  const activeSessionId = sessionId ?? sessions.data?.items[0]?.id ?? null
  const messages = useQuery({
    queryKey: ['agent-messages', activeSessionId],
    queryFn: () => loadMessages(activeSessionId ?? ''),
    enabled: activeSessionId !== null,
  })
  const createSession = useMutation({
    mutationFn: () => apiRequest<AgentSession>('/api/v1/agent/sessions', { method: 'POST', body: JSON.stringify({}) }),
    onSuccess: async (session) => {
      setSessionId(session.id)
      setError(null)
      await queryClient.invalidateQueries({ queryKey: ['agent-sessions'] })
    },
  })
  const chat = useMutation({
    mutationFn: (input: { sessionId: string; message: string }) =>
      apiRequest<ChatReply>('/api/v1/agent/chat', {
        method: 'POST',
        body: JSON.stringify({ session_id: input.sessionId, message: input.message }),
      }),
    onSuccess: async (_reply, input) => {
      setDraft('')
      setError(null)
      await queryClient.invalidateQueries({ queryKey: ['agent-messages', input.sessionId] })
      await queryClient.invalidateQueries({ queryKey: ['agent-sessions'] })
    },
    onError: async (reason: unknown, input) => {
      const message = reason instanceof ApiError ? reason.message : 'The advisor could not complete that request.'
      setError(message)
      await queryClient.invalidateQueries({ queryKey: ['agent-messages', input.sessionId] })
    },
  })
  const configured = status.data?.availability === 'configured'
  const canSend = composerEnabled(status.data?.availability, chat.isPending) && draft.trim().length > 0

  async function ensureSession(): Promise<string | null> {
    if (activeSessionId) {
      return activeSessionId
    }
    const session = await createSession.mutateAsync()
    return session.id
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const message = draft.trim()
    if (!message || !configured || chat.isPending) {
      return
    }
    setLastMessage(message)
    const id = await ensureSession()
    if (!id) {
      return
    }
    chat.mutate({ sessionId: id, message })
  }

  return (
    <div className="grid gap-4 md:grid-cols-[220px_minmax(0,1fr)]">
      <section className="rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-sm font-semibold">Conversations</h1>
          <button
            type="button"
            className="rounded-md border border-slate-300 px-2 py-1 text-xs"
            onClick={() => {
              void createSession.mutateAsync()
            }}
          >
            New
          </button>
        </div>
        <label className="mt-3 block text-sm md:hidden">
          Conversation
          <select
            className="mt-1 w-full rounded border border-slate-300 px-2 py-2"
            value={activeSessionId ?? ''}
            onChange={(event) => setSessionId(event.target.value)}
          >
            {(sessions.data?.items ?? []).map((session) => (
              <option key={session.id} value={session.id}>
                {session.title}
              </option>
            ))}
          </select>
        </label>
        <ul className="mt-3 hidden space-y-1 md:block">
          {(sessions.data?.items ?? []).map((session) => (
            <li key={session.id}>
              <button
                type="button"
                className={`w-full rounded px-2 py-2 text-left text-sm ${
                  session.id === activeSessionId ? 'bg-teal font-semibold text-white' : 'hover:bg-slate-100'
                }`}
                onClick={() => setSessionId(session.id)}
              >
                {session.title}
              </button>
            </li>
          ))}
        </ul>
        {sessions.data && sessions.data.total === 0 ? (
          <p className="mt-3 text-sm text-slate-600">No conversations yet.</p>
        ) : null}
      </section>
      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-xl font-semibold">AI Advisor</h2>
        {status.data?.availability === 'not_configured' ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm" role="status">
            The model API key is not configured on the server. Add FINPILOT_LLM_API_KEY to the server .env file and
            restart the backend. Dashboard, transactions, budgets, and goals keep working.
          </p>
        ) : null}
        <div className="mt-3 flex flex-wrap gap-2">
          {SUGGESTIONS.map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              className="rounded-full border border-slate-300 px-3 py-1 text-xs"
              onClick={() => setDraft(suggestion)}
            >
              {suggestion}
            </button>
          ))}
        </div>
        <div className="mt-4 space-y-3" aria-live="polite">
          {messages.data?.length === 0 ? (
            <p className="text-sm text-slate-600">Ask a question about your ledger. Amounts appear only after a tool result.</p>
          ) : null}
          {(messages.data ?? []).map((message) => {
            const showClaim = message.reply
              ? showsToolFallback(message.reply.grounding_status, message.reply.evidence)
              : false
            return (
            <article key={message.id} className="rounded-md border border-slate-200 p-3">
              <p className="text-xs font-semibold uppercase text-slate-500">{message.role}</p>
              <ReplyText text={message.reply ? displayReply(message.content, showClaim) : message.content} />
              {message.reply ? <AssistantDetails reply={message.reply} /> : null}
            </article>
            )
          })}
          {chat.isPending ? (
            <p role="status" className="text-sm text-slate-700">
              Analyzing your finances...
            </p>
          ) : null}
          {error ? (
            <p className="text-sm text-danger" role="alert">
              {error}{' '}
              <button
                type="button"
                className="underline"
                onClick={() => {
                  if (lastMessage && activeSessionId) {
                    chat.mutate({ sessionId: activeSessionId, message: lastMessage })
                  }
                }}
              >
                Retry
              </button>
            </p>
          ) : null}
        </div>
        <form className="mt-4" onSubmit={(event) => void submit(event)}>
          <label className="block text-sm" htmlFor="advisor-message">
            Message
            <textarea
              id="advisor-message"
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              rows={3}
              value={draft}
              disabled={!configured || chat.isPending}
              onChange={(event) => setDraft(event.target.value)}
            />
          </label>
          <button
            type="submit"
            className="mt-2 rounded-md bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            disabled={!canSend}
          >
            Send
          </button>
        </form>
      </section>
    </div>
  )
}

function AssistantDetails({ reply }: { reply: ChatReply }): ReactNode {
  if (isProviderFailure(reply.grounding_status, reply.status)) {
    return null
  }
  const showClaim = showsToolFallback(reply.grounding_status, reply.evidence)
  const warnings = visibleWarnings(reply.warnings, showClaim)
  return (
    <div className="mt-2">
      {showClaim ? (
        <p className="text-sm text-amber-800">This answer was replaced with the tool results.</p>
      ) : null}
      <p className="text-xs text-slate-600">Confidence: {confidenceLabel(reply.confidence)}</p>
      {reply.data_period ? (
        <p className="text-xs text-slate-600">
          Period: {reply.data_period.start} to {reply.data_period.end_exclusive} (end exclusive)
        </p>
      ) : null}
      <EvidenceCards evidence={reply.evidence} />
      {warnings.length > 0 ? (
        <ul className="mt-2 list-disc pl-5 text-xs text-slate-700">
          {warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}
      {reply.trace_id ? <TracePanel traceId={reply.trace_id} /> : null}
    </div>
  )
}

function TracePanel({ traceId }: { traceId: string }): ReactNode {
  const [open, setOpen] = useState(false)
  const trace = useQuery({
    queryKey: ['agent-trace', traceId],
    queryFn: () => apiRequest<AgentTrace>(`/api/v1/agent/traces/${traceId}`),
    enabled: open,
  })
  return (
    <div className="mt-2">
      <button type="button" className="text-xs underline" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        Tool trace
      </button>
      {open ? (
        <div className="mt-2 text-xs text-slate-700">
          {trace.isPending ? <p>Loading trace...</p> : null}
          {trace.data ? (
            <ul className="space-y-1">
              {trace.data.tool_calls.map((call, index) => (
                <li key={`${call.tool_name}-${index}`}>
                  {call.tool_name} · {call.status} · {call.duration_ms} ms
                  {call.result_summary.metrics ? ` · ${call.result_summary.metrics.join(', ')}` : ''}
                </li>
              ))}
              <li>
                Estimated cost {trace.data.estimated_cost_usd ?? 'unavailable'}
                {trace.data.estimated_cost_basis ? ` (${trace.data.estimated_cost_basis})` : ''}. Not an invoice.
              </li>
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
