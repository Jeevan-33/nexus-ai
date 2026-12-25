import { useState, type FormEvent } from 'react'

import { organizationApi } from '../../api/endpoints'
import type { Organization } from '../../api/types'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { TextField } from '../../components/ui/TextField'
import { useApiResource } from '../../hooks/useApiResource'
import { fieldErrors, messageFor } from '../../lib/errors'

const load = () => organizationApi.get()

export function OrganizationSection({ canEdit }: { canEdit: boolean }) {
  const { state, reload } = useApiResource(load)
  // After a save we show the server's answer directly instead of reloading, so the
  // form (and its "saved" message) stays on screen
  const [saved, setSaved] = useState<Organization | null>(null)

  return (
    <Card title="Organization">
      {state.status === 'loading' && <LoadingState />}
      {state.status === 'error' && <ErrorState error={state.error} onRetry={reload} />}
      {state.status === 'ready' && (
        <OrganizationForm
          key={state.data.id}
          organization={saved ?? state.data}
          canEdit={canEdit}
          onSaved={setSaved}
        />
      )}
    </Card>
  )
}

function OrganizationForm({
  organization,
  canEdit,
  onSaved,
}: {
  organization: Organization
  canEdit: boolean
  onSaved: (organization: Organization) => void
}) {
  const [name, setName] = useState(organization.name)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [fieldError, setFieldError] = useState<string | undefined>()
  const [saved, setSaved] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    setFieldError(undefined)
    setSaved(false)
    try {
      const updated = await organizationApi.rename(name.trim())
      setSaved(true)
      onSaved(updated)
    } catch (caught) {
      setError(messageFor(caught))
      setFieldError(fieldErrors(caught).name)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} className="max-w-md space-y-4" noValidate>
      {error && <Alert>{error}</Alert>}
      {saved && <Alert tone="success">Organization name saved.</Alert>}
      <TextField
        label="Organization name"
        value={name}
        onChange={(e) => setName(e.target.value)}
        disabled={!canEdit}
        error={fieldError}
        hint={canEdit ? undefined : 'Only an administrator can change this.'}
      />
      <dl className="grid grid-cols-2 gap-2 text-sm text-slate-600">
        <dt>Country</dt>
        <dd className="text-slate-900">{organization.country}</dd>
        <dt>Currency</dt>
        <dd className="text-slate-900">{organization.currency}</dd>
        <dt>Time zone</dt>
        <dd className="text-slate-900">{organization.timezone}</dd>
      </dl>
      {canEdit && (
        <Button
          type="submit"
          loading={saving}
          disabled={!name.trim() || name.trim() === organization.name}
        >
          Save
        </Button>
      )}
    </form>
  )
}
