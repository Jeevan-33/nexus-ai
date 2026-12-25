import { Link } from 'react-router'

import { EmptyState } from '../components/ui/States'

export function NotFoundPage() {
  return (
    <main className="mx-auto max-w-xl p-6">
      <EmptyState
        title="Page not found"
        action={
          <Link to="/" className="font-medium text-brand-700 hover:underline">
            Go to the dashboard
          </Link>
        }
      >
        The page you asked for does not exist.
      </EmptyState>
    </main>
  )
}
