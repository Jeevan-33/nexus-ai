import { Navigate, Outlet, useLocation } from 'react-router'

import { FullPageSpinner } from '../components/ui/Spinner'
import { useAuth } from './useAuth'

/** Wraps the pages that need a signed-in user. Others are sent to /login. */
export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <FullPageSpinner label="Checking your session…" />
  if (status === 'anonymous') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return <Outlet />
}

/** Wraps login and registration. A signed-in user has no reason to see them. */
export function PublicOnly() {
  const { status } = useAuth()

  if (status === 'loading') return <FullPageSpinner label="Checking your session…" />
  if (status === 'authenticated') return <Navigate to="/" replace />
  return <Outlet />
}
