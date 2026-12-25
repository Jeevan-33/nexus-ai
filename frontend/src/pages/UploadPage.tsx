import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { ApiError } from '../api/client'
import { datasetApi } from '../api/endpoints'
import type { Dataset, DatasetKind } from '../api/types'
import { useAuth } from '../auth/useAuth'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { PageHeader } from '../components/ui/PageHeader'
import { TextField } from '../components/ui/TextField'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/States'
import { useApiResource } from '../hooks/useApiResource'
import { messageFor } from '../lib/errors'
import { formatDateTime, formatDay, formatNumber } from '../lib/format'

const loadDatasets = () => datasetApi.list()

const COLUMNS: Record<DatasetKind, string> = {
  sales: 'date, sku, quantity, price. Optional: amount, product name, category, order id.',
  inventory: 'date, sku, stock. Optional: cost price, reorder level, product name, category.',
}

function Result({ dataset }: { dataset: Dataset }) {
  return (
    <div className="space-y-2">
      <Alert tone="success">
        Imported {formatNumber(dataset.rows_imported)} of {formatNumber(dataset.rows_total)} rows
        from {dataset.file_name}.
        {dataset.rows_duplicate > 0 &&
          ` ${formatNumber(dataset.rows_duplicate)} repeated rows were skipped.`}{' '}
        <Link to="/analytics" className="font-medium underline">
          See the analytics
        </Link>
      </Alert>
      {dataset.warnings.map((warning) => (
        <Alert key={warning} tone="info">
          {warning}
        </Alert>
      ))}
    </div>
  )
}

function Rejection({ error }: { error: ApiError }) {
  // The last entry is the dataset's id, for the API. It means nothing to a person
  const problems = error.details.filter((item) => item.field !== 'dataset')
  return (
    <Alert>
      {messageFor(error)}
      <ul className="mt-2 list-disc pl-5">
        {problems.map((item, index) => (
          <li key={index}>
            <span className="capitalize">{item.field}</span>: {item.message}
          </li>
        ))}
      </ul>
    </Alert>
  )
}

function toApiError(caught: unknown): ApiError {
  return caught instanceof ApiError
    ? caught
    : new ApiError({ status: 0, code: 'unknown', message: 'Something went wrong.' })
}

/** The message for the whole request, and for the password field if that is what was wrong. */
function ChangeProblem({ error }: { error: ApiError }) {
  const password = error.details.find((item) => item.field === 'body.password')
  return password ? <Alert>{password.message}</Alert> : <Rejection error={error} />
}

/** Delete or replace one upload. Both destroy data, so the password is asked again. */
function ChangeForm({
  dataset,
  action,
  onClose,
  onDone,
}: {
  dataset: Dataset
  action: 'delete' | 'replace'
  onClose: () => void
  onDone: () => void
}) {
  const [password, setPassword] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (action === 'delete') {
        await datasetApi.remove(dataset.id, password)
      } else if (file) {
        await datasetApi.upload(dataset.kind, file, { replaces: dataset.id, password })
      }
      onDone()
    } catch (caught) {
      setError(toApiError(caught))
      setBusy(false)
    }
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      className="mt-2 w-full space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-3"
    >
      <p>
        {action === 'delete'
          ? `This removes ${dataset.file_name} and every row it brought. It cannot be undone.`
          : `The new file takes the place of ${dataset.file_name}. If it is rejected, nothing changes.`}
      </p>
      {action === 'replace' && (
        <label className="block font-medium">
          New file
          <input
            type="file"
            accept=".csv,.xlsx"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="mt-1 block"
          />
        </label>
      )}
      <TextField
        label="Your password"
        type="password"
        autoComplete="current-password"
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      <div className="flex gap-2">
        <Button
          type="submit"
          variant={action === 'delete' ? 'danger' : 'primary'}
          loading={busy}
          disabled={!password || (action === 'replace' && !file)}
        >
          {action === 'delete' ? 'Delete for good' : 'Replace'}
        </Button>
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
      </div>
      {error && <ChangeProblem error={error} />}
    </form>
  )
}

function UploadRow({
  item,
  canChange,
  onChanged,
}: {
  item: Dataset
  canChange: boolean
  onChanged: () => void
}) {
  const [action, setAction] = useState<'delete' | 'replace' | null>(null)
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2">
      <span className="font-medium break-all">{item.file_name}</span>
      <span className="text-slate-600">
        {item.kind} · {item.status}
        {item.status === 'completed' && ` · ${formatNumber(item.rows_imported)} rows`}
        {item.date_from &&
          item.date_to &&
          ` · ${formatDay(item.date_from)} to ${formatDay(item.date_to)}`}
        {` · ${formatDateTime(item.created_at)}`}
      </span>
      {canChange && item.status !== 'processing' && (
        <span className="flex gap-1">
          {item.status === 'completed' && (
            <Button variant="ghost" onClick={() => setAction('replace')}>
              Replace
            </Button>
          )}
          <Button variant="ghost" onClick={() => setAction('delete')}>
            Delete
          </Button>
        </span>
      )}
      {action && (
        <ChangeForm
          key={action}
          dataset={item}
          action={action}
          onClose={() => setAction(null)}
          onDone={() => {
            setAction(null)
            onChanged()
          }}
        />
      )}
    </li>
  )
}

function UploadForm({ onDone }: { onDone: () => void }) {
  const [kind, setKind] = useState<DatasetKind>('sales')
  const [file, setFile] = useState<File | null>(null)
  const [keepRepeats, setKeepRepeats] = useState(false)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<Dataset | null>(null)
  const [error, setError] = useState<ApiError | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    setBusy(true)
    setResult(null)
    setError(null)
    try {
      setResult(
        await datasetApi.upload(kind, file, { keepRepeats: kind === 'sales' && keepRepeats }),
      )
    } catch (caught) {
      setError(toApiError(caught))
    } finally {
      setBusy(false)
      onDone()
    }
  }

  return (
    <Card title="Upload a file">
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        <label className="block text-sm font-medium text-slate-800">
          What the file contains
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as DatasetKind)}
            className="mt-1 block min-h-10 rounded-lg border border-slate-300 bg-white px-3"
          >
            <option value="sales">Sales</option>
            <option value="inventory">Inventory (stock count)</option>
          </select>
        </label>
        <p className="text-sm text-slate-600">Columns: {COLUMNS[kind]}</p>
        <label className="block text-sm font-medium text-slate-800">
          File (.csv or .xlsx, up to 10 MB)
          <input
            type="file"
            accept=".csv,.xlsx"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="mt-1 block text-sm"
          />
        </label>
        {kind === 'sales' && (
          <label className="flex items-start gap-2 text-sm text-slate-800">
            <input
              type="checkbox"
              checked={keepRepeats}
              onChange={(event) => setKeepRepeats(event.target.checked)}
              className="mt-1"
            />
            Keep repeated rows. Tick this only if identical rows are separate sales.
          </label>
        )}
        <Button type="submit" loading={busy} disabled={!file}>
          Upload
        </Button>
        {result && <Result dataset={result} />}
        {error && <Rejection error={error} />}
      </form>
    </Card>
  )
}

export function UploadPage() {
  const { user } = useAuth()
  const datasets = useApiResource(loadDatasets)

  return (
    <>
      <PageHeader
        title="Data upload"
        description="Bring in your sales and stock files. A file with any bad row imports nothing."
      />
      {user?.role === 'viewer' ? (
        <Alert tone="info">Your role can view data but not upload it.</Alert>
      ) : (
        <UploadForm onDone={datasets.reload} />
      )}

      <Card title="Recent uploads" className="mt-4">
        {datasets.state.status === 'loading' && <LoadingState />}
        {datasets.state.status === 'error' && (
          <ErrorState error={datasets.state.error} onRetry={datasets.reload} />
        )}
        {datasets.state.status === 'ready' && datasets.state.data.length === 0 && (
          <EmptyState title="Nothing uploaded yet" />
        )}
        {datasets.state.status === 'ready' && datasets.state.data.length > 0 && (
          <ul className="divide-y divide-slate-100 text-sm">
            {datasets.state.data.map((item) => (
              <UploadRow
                key={item.id}
                item={item}
                canChange={user?.role !== 'viewer'}
                onChanged={datasets.reload}
              />
            ))}
          </ul>
        )}
      </Card>
    </>
  )
}
