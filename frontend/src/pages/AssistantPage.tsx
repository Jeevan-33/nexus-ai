import { useEffect, useState, type FormEvent } from 'react'

import { assistantApi } from '../api/endpoints'
import type { ChatMessage, Citation } from '../api/types'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { PageHeader } from '../components/ui/PageHeader'
import { LoadingState } from '../components/ui/States'
import { useApiResource } from '../hooks/useApiResource'
import { messageFor } from '../lib/errors'
import { DocumentsPanel } from './assistant/DocumentsPanel'

const loadStatus = () => assistantApi.status()
const loadConversations = () => assistantApi.conversations()

/** What one answer came with. Kept only for answers given while the page is open. */
interface Extra {
  warnings: string[]
  related: Citation[]
}

function Sources({ title, items }: { title: string; items: Citation[] }) {
  if (!items.length) return null
  return (
    <div className="mt-2">
      <p className="text-xs font-semibold text-slate-600">{title}</p>
      <ul className="space-y-1">
        {items.map((source) => (
          <li key={source.chunk_id}>
            <details>
              <summary className="cursor-pointer text-xs text-slate-700">
                [{source.number}] {source.title}
                {source.page !== null && `, page ${source.page}`}
                {source.flagged && ' (contains instructions, check it)'}
              </summary>
              {/* Plain text: nothing in a document becomes a link, an image or a script */}
              <blockquote className="mt-1 border-l-2 border-slate-300 pl-2 text-xs whitespace-pre-wrap text-slate-600">
                {source.excerpt}
              </blockquote>
            </details>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Message({ message, extra }: { message: ChatMessage; extra?: Extra }) {
  const mine = message.role === 'user'
  return (
    <li
      className={
        mine
          ? 'bg-brand-100 ml-auto max-w-[85%] rounded-lg px-3 py-2'
          : 'mr-auto max-w-[95%] rounded-lg border border-slate-200 bg-slate-50 px-3 py-2'
      }
    >
      <span className="sr-only">{mine ? 'You: ' : 'Assistant: '}</span>
      <p className="whitespace-pre-wrap">{message.content}</p>
      {extra?.warnings.map((warning) => (
        <div key={warning} className="mt-2">
          <Alert tone="info">{warning}</Alert>
        </div>
      ))}
      <Sources title="Sources" items={message.citations} />
      {message.status !== 'answered' && <Sources title="Related" items={extra?.related ?? []} />}
    </li>
  )
}

function Chat() {
  const conversations = useApiResource(loadConversations)
  const [current, setCurrent] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [extras, setExtras] = useState<Record<string, Extra>>({})
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const list = conversations.state.status === 'ready' ? conversations.state.data : []

  function startNew() {
    setCurrent(null)
    setMessages([])
    setError(null)
  }

  async function open(id: string) {
    setBusy(true)
    setError(null)
    try {
      const found = await assistantApi.conversation(id)
      setCurrent(id)
      setMessages(found.messages)
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  async function remove(id: string) {
    setError(null)
    try {
      await assistantApi.remove(id)
      startNew()
      conversations.reload()
    } catch (caught) {
      setError(messageFor(caught))
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const asked = question.trim()
    if (asked.length < 3) return
    setBusy(true)
    setError(null)
    try {
      const answer = await assistantApi.ask(asked, current)
      const mine: ChatMessage = {
        id: `question-${answer.message.id}`,
        role: 'user',
        content: asked,
        status: null,
        citations: [],
        created_at: answer.message.created_at,
      }
      setMessages((before) => [...before, mine, answer.message])
      setExtras((before) => ({
        ...before,
        [answer.message.id]: { warnings: answer.warnings, related: answer.related },
      }))
      setCurrent(answer.conversation_id)
      setQuestion('')
      conversations.reload()
    } catch (caught) {
      // The question stays in the box, to try again
      setError(messageFor(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card
      title="Ask"
      action={
        <Button variant="secondary" onClick={startNew} disabled={busy}>
          New conversation
        </Button>
      }
    >
      {list.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <select
            aria-label="Earlier conversations"
            value={current ?? ''}
            disabled={busy}
            onChange={(event) => {
              if (event.target.value) void open(event.target.value)
              else startNew()
            }}
            className="min-h-9 max-w-full rounded-lg border border-slate-300 bg-white px-2"
          >
            <option value="">Earlier conversations…</option>
            {list.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title.slice(0, 60)}
              </option>
            ))}
          </select>
          {current && (
            <Button variant="ghost" onClick={() => void remove(current)} disabled={busy}>
              Delete conversation
            </Button>
          )}
        </div>
      )}
      <ul className="max-h-[32rem] min-h-48 space-y-3 overflow-y-auto text-sm" aria-live="polite">
        {messages.map((message) => (
          <Message key={message.id} message={message} extra={extras[message.id]} />
        ))}
      </ul>
      {busy && <LoadingState label="Working… The first answer after a break can be slow." />}
      {error && <Alert>{error}</Alert>}
      <form className="mt-3 flex gap-2" onSubmit={(event) => void submit(event)}>
        <label htmlFor="assistant-input" className="sr-only">
          Message to the assistant
        </label>
        <input
          id="assistant-input"
          value={question}
          maxLength={1000}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="Ask about your documents"
          className="min-h-10 flex-1 rounded-lg border border-slate-300 bg-white px-3 text-sm"
        />
        <Button type="submit" loading={busy} disabled={question.trim().length < 3}>
          Send
        </Button>
      </form>
      <p className="mt-2 text-xs text-slate-500">
        Answers can be wrong: check the sources. Conversations are private to you and removed after
        90 days without activity.
      </p>
    </Card>
  )
}

export function AssistantPage() {
  const status = useApiResource(loadStatus)

  useEffect(() => {
    // Loads the models before the first question. If it fails, asking will say why
    assistantApi.warmUp().catch(() => undefined)
  }, [])

  const problems =
    status.state.status === 'ready' && !status.state.data.ready
      ? [status.state.data.embedding.problem, status.state.data.generation.problem].filter(Boolean)
      : []

  return (
    <>
      <PageHeader
        title="AI assistant"
        description="Ask questions about your documents. It runs on your own computer."
      />
      {problems.length > 0 && (
        <div className="mb-4">
          <Alert>
            The assistant cannot answer yet. {[...new Set(problems)].join(' ')}{' '}
            <button type="button" className="font-medium underline" onClick={status.reload}>
              Check again
            </button>
          </Alert>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-[1fr_22rem]">
        <Chat />
        <DocumentsPanel />
      </div>
    </>
  )
}
