import { useState } from 'react'

import { authApi } from '../../api/endpoints'
import { Alert } from '../../components/ui/Alert'
import { Badge } from '../../components/ui/Badge'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorState, LoadingState } from '../../components/ui/States'
import { useApiResource } from '../../hooks/useApiResource'
import { formatDateTime } from '../../lib/format'
import { messageFor } from '../../lib/errors'

const load = () => authApi.sessions()

export function SessionsSection() {
  const { state, reload } = useApiResource(load)
  const [revoking, setRevoking] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function revoke(id: string) {
    setRevoking(id)
    setError(null)
    try {
      await authApi.revokeSession(id)
      reload()
    } catch (caught) {
      setError(messageFor(caught))
    } finally {
      setRevoking(null)
    }
  }

  return (
    <Card title="Active sessions">
      {error && <Alert>{error}</Alert>}
      {state.status === 'loading' && <LoadingState />}
      {state.status === 'error' && <ErrorState error={state.error} onRetry={reload} />}
      {state.status === 'ready' && (
        <ul className="divide-y divide-slate-100">
          {state.data.map((session) => (
            <li key={session.id} className="flex items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-900">
                  {session.user_agent ?? 'Unknown device'}
                </p>
                <p className="text-xs text-slate-500">
                  Signed in {formatDateTime(session.created_at)}
                </p>
              </div>
              {session.current ? (
                <Badge tone="brand">This device</Badge>
              ) : (
                <Button
                  variant="secondary"
                  loading={revoking === session.id}
                  onClick={() => void revoke(session.id)}
                >
                  Sign out
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
