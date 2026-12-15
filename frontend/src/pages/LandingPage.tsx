import { useEffect, useState } from 'react'

import { checkHealth } from '../api/health'
import type { BackendStatus } from '../types/health'

const STATUS_TEXT: Record<BackendStatus, string> = {
  checking: 'Checking the server…',
  online: 'Server is online',
  offline: 'Server is unavailable. Start the backend, then reload this page.',
}

const PLANNED = [
  'See which products earn the money and which are slowing down',
  'Know what will run out in the next few weeks',
  'Get reorder suggestions with the numbers behind them',
]

export function LandingPage() {
  const [status, setStatus] = useState<BackendStatus>('checking')

  useEffect(() => {
    let active = true
    checkHealth().then(
      () => active && setStatus('online'),
      () => active && setStatus('offline'),
    )
    return () => {
      active = false
    }
  }, [])

  return (
    <main>
      <h1>NEXUS AI</h1>
      <p className="tagline">Business intelligence for small retailers.</p>

      <h2>What we are building</h2>
      <ul>
        {PLANNED.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <p>These features are not available yet.</p>

      <p role="status" className={`status status-${status}`}>
        {STATUS_TEXT[status]}
      </p>
    </main>
  )
}
