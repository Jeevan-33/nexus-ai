import { useState, type FormEvent } from 'react'

import { authApi } from '../../api/endpoints'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { TextField } from '../../components/ui/TextField'
import { fieldErrors, messageFor } from '../../lib/errors'

const MIN_PASSWORD = 12

export function PasswordSection() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [problems, setProblems] = useState<Record<string, string>>({})
  const [done, setDone] = useState(false)

  const mismatch = confirm !== '' && confirm !== next
  const tooShort = next !== '' && next.length < MIN_PASSWORD

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    setProblems({})
    setDone(false)
    try {
      await authApi.changePassword(current, next)
      setCurrent('')
      setNext('')
      setConfirm('')
      setDone(true)
    } catch (caught) {
      setError(messageFor(caught))
      setProblems(fieldErrors(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card title="Change password">
      <form
        onSubmit={(event) => void handleSubmit(event)}
        className="max-w-md space-y-4"
        noValidate
      >
        {error && <Alert>{error}</Alert>}
        {done && <Alert tone="success">Password changed.</Alert>}
        <TextField
          label="Current password"
          type="password"
          autoComplete="current-password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          error={problems.current_password}
        />
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          hint={`At least ${MIN_PASSWORD} characters.`}
          error={tooShort ? `Use at least ${MIN_PASSWORD} characters.` : problems.new_password}
        />
        <TextField
          label="Confirm new password"
          type="password"
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          error={mismatch ? 'The passwords do not match.' : undefined}
        />
        <Button
          type="submit"
          loading={saving}
          disabled={!current || next.length < MIN_PASSWORD || next !== confirm}
        >
          Change password
        </Button>
      </form>
    </Card>
  )
}
