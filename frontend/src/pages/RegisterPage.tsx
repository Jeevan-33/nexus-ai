import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'

import { useAuth } from '../auth/useAuth'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { TextField } from '../components/ui/TextField'
import { fieldErrors, messageFor } from '../lib/errors'
import { AuthShell } from './AuthShell'

const MIN_PASSWORD = 12

export function RegisterPage() {
  const { signUp } = useAuth()
  const navigate = useNavigate()
  const [organization, setOrganization] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [problems, setProblems] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)

  // Checked here for quick feedback. The server checks again and has the final say.
  const clientProblems: Record<string, string> = {}
  if (password && password.length < MIN_PASSWORD) {
    clientProblems.password = `Use at least ${MIN_PASSWORD} characters.`
  }
  if (confirm && confirm !== password) clientProblems.confirm = 'The passwords do not match.'

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setProblems({})
    setSubmitting(true)
    try {
      await signUp(organization.trim(), email.trim(), password)
      void navigate('/', { replace: true })
    } catch (caught) {
      setError(messageFor(caught))
      setProblems(fieldErrors(caught))
      setSubmitting(false)
    }
  }

  const ready =
    organization.trim() && email && password.length >= MIN_PASSWORD && confirm === password

  return (
    <AuthShell
      title="Create your organization"
      subtitle="You will be its administrator and can add your team later."
      footer={
        <>
          Already registered?{' '}
          <Link to="/login" className="font-medium text-brand-700 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={(event) => void handleSubmit(event)} className="space-y-4" noValidate>
        {error && <Alert>{error}</Alert>}
        <TextField
          label="Organization name"
          autoComplete="organization"
          required
          value={organization}
          onChange={(e) => setOrganization(e.target.value)}
          error={problems.organization_name}
        />
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={problems.email}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint={`At least ${MIN_PASSWORD} characters.`}
          error={clientProblems.password ?? problems.password}
        />
        <TextField
          label="Confirm password"
          type="password"
          autoComplete="new-password"
          required
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          error={clientProblems.confirm}
        />
        <Button type="submit" loading={submitting} className="w-full" disabled={!ready}>
          Create organization
        </Button>
      </form>
    </AuthShell>
  )
}
