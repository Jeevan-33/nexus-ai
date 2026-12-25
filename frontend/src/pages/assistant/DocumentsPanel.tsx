import { useRef, useState, type FormEvent } from 'react'

import { documentApi } from '../../api/endpoints'
import type { KnowledgeDocument, Role } from '../../api/types'
import { useAuth } from '../../auth/useAuth'
import { Alert } from '../../components/ui/Alert'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { useApiResource } from '../../hooks/useApiResource'
import { fieldErrors, messageFor } from '../../lib/errors'

const loadDocuments = () => documentApi.list()

const RANK: Record<Role, number> = { viewer: 1, analyst: 2, admin: 3 }
const WHO_CAN_SEE: Record<Role, string> = {
  viewer: 'Everyone',
  analyst: 'Analysts and admins',
  admin: 'Admins only',
}

/** The levels a person may set: never above their own role. */
function levels(role: Role): Role[] {
  return (Object.keys(RANK) as Role[]).filter((level) => RANK[level] <= RANK[role])
}

function AccessSelect({
  label,
  value,
  role,
  onChange,
}: {
  label: string
  value: Role
  role: Role
  onChange: (value: Role) => void
}) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(event) => onChange(event.target.value as Role)}
      className="min-h-9 rounded-lg border border-slate-300 bg-white px-2 text-sm"
    >
      {levels(role).map((level) => (
        <option key={level} value={level}>
          {WHO_CAN_SEE[level]}
        </option>
      ))}
    </select>
  )
}

/** The reason a request failed, with the file's own problem if there is one. */
function reason(error: unknown): string {
  return fieldErrors(error).file ?? messageFor(error)
}

function UploadForm({ role, onDone }: { role: Role; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [minRole, setMinRole] = useState<Role>('viewer')
  const [busy, setBusy] = useState(false)
  const [added, setAdded] = useState<KnowledgeDocument | null>(null)
  const [error, setError] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    setBusy(true)
    setError(null)
    setAdded(null)
    try {
      setAdded(await documentApi.upload(file, title.trim(), minRole))
      setFile(null)
      setTitle('')
      if (input.current) input.current.value = ''
      onDone()
    } catch (caught) {
      setError(reason(caught))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="mb-4 space-y-3 text-sm">
      <label className="block font-medium text-slate-800">
        Document (.pdf, .txt or .md, up to 10 MB)
        <input
          ref={input}
          type="file"
          accept=".pdf,.txt,.md,.markdown"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          className="mt-1 block text-sm"
        />
      </label>
      <TextField
        label="Title (optional)"
        maxLength={200}
        value={title}
        onChange={(event) => setTitle(event.target.value)}
      />
      <div className="flex flex-wrap items-center gap-2">
        <AccessSelect label="Who can see it" value={minRole} role={role} onChange={setMinRole} />
        <Button type="submit" loading={busy} disabled={!file}>
          Add document
        </Button>
      </div>
      {added && (
        <Alert tone="success">
          Added {added.title}.
          {added.flagged &&
            ' It contains text that looks like instructions to the AI. Check it, and check answers that cite it.'}
        </Alert>
      )}
      {error && <Alert>{error}</Alert>}
    </form>
  )
}

function DocumentRow({
  item,
  role,
  onChanged,
}: {
  item: KnowledgeDocument
  role: Role
  onChanged: () => void
}) {
  const [deleting, setDeleting] = useState(false)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const canChange = role !== 'viewer'

  async function run(change: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await change()
      onChanged()
    } catch (caught) {
      setError(fieldErrors(caught).password ?? messageFor(caught))
      setBusy(false)
    }
  }

  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium break-all">{item.title}</span>
        {item.flagged && <Badge tone="soon">Check: contains instructions</Badge>}
        {item.needs_reindex && <Badge tone="soon">Not searched until reindexed</Badge>}
      </div>
      {canChange ? (
        <div className="flex flex-wrap items-center gap-2">
          <AccessSelect
            label={`Who can see ${item.title}`}
            value={item.min_role}
            role={role}
            onChange={(level) => void run(() => documentApi.changeAccess(item.id, level))}
          />
          {item.needs_reindex && (
            <Button
              variant="ghost"
              loading={busy}
              onClick={() => void run(() => documentApi.reindex(item.id))}
            >
              Reindex
            </Button>
          )}
          <Button variant="ghost" onClick={() => setDeleting(true)}>
            Delete
          </Button>
        </div>
      ) : (
        <p className="text-slate-600">{WHO_CAN_SEE[item.min_role]}</p>
      )}
      {deleting && (
        <form
          className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3"
          onSubmit={(event) => {
            event.preventDefault()
            void run(() => documentApi.remove(item.id, password))
          }}
        >
          <p>This removes {item.title} and cannot be undone.</p>
          <TextField
            label="Your password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <div className="flex gap-2">
            <Button type="submit" variant="danger" loading={busy} disabled={!password}>
              Delete for good
            </Button>
            <Button variant="ghost" onClick={() => setDeleting(false)}>
              Cancel
            </Button>
          </div>
        </form>
      )}
      {error && <Alert>{error}</Alert>}
    </li>
  )
}

export function DocumentsPanel() {
  const { user } = useAuth()
  const documents = useApiResource(loadDocuments)
  const role = user?.role ?? 'viewer'

  return (
    <Card title="Documents">
      {role !== 'viewer' && <UploadForm role={role} onDone={documents.reload} />}
      {documents.state.status === 'loading' && <LoadingState />}
      {documents.state.status === 'error' && (
        <ErrorState error={documents.state.error} onRetry={documents.reload} />
      )}
      {documents.state.status === 'ready' && documents.state.data.length === 0 && (
        <EmptyState title="No documents yet">
          {role === 'viewer'
            ? 'An analyst or admin can add some.'
            : 'Add one to ask questions about it.'}
        </EmptyState>
      )}
      {documents.state.status === 'ready' && documents.state.data.length > 0 && (
        <ul className="divide-y divide-slate-100 text-sm">
          {documents.state.data.map((item) => (
            <DocumentRow key={item.id} item={item} role={role} onChanged={documents.reload} />
          ))}
        </ul>
      )}
    </Card>
  )
}
