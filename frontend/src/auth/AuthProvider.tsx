import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import {
  hasSessionCookie,
  refreshAccessToken,
  setAccessToken,
  setSessionLostHandler,
} from '../api/client'
import { authApi } from '../api/endpoints'
import type { CurrentUser } from '../api/types'
import { AuthContext, type AuthStatus, type AuthValue } from './context'

/** Owns "who is signed in". Everything else reads it through useAuth(). */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<CurrentUser | null>(null)

  const forget = useCallback(() => {
    setAccessToken(null)
    setUser(null)
    setStatus('anonymous')
  }, [])

  // On page load the access token is gone (it lives in memory), but the refresh cookie
  // may still be valid. Try it once, so a reload does not sign the person out.
  useEffect(() => {
    let active = true
    async function restore() {
      if (!hasSessionCookie()) return forget()
      try {
        await refreshAccessToken()
        const me = await authApi.me()
        if (!active) return
        setUser(me)
        setStatus('authenticated')
      } catch {
        if (active) forget()
      }
    }
    void restore()
    return () => {
      active = false
    }
  }, [forget])

  // If a later request finds the session ended, drop to the sign-in screen
  useEffect(() => {
    setSessionLostHandler(forget)
    return () => setSessionLostHandler(null)
  }, [forget])

  const signIn = useCallback(async (email: string, password: string) => {
    await authApi.login(email, password)
    setUser(await authApi.me())
    setStatus('authenticated')
  }, [])

  const signUp = useCallback(
    async (organizationName: string, email: string, password: string) => {
      await authApi.register(organizationName, email, password)
      await signIn(email, password)
    },
    [signIn],
  )

  const signOut = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // The server could not be told. The session expires there by itself, and this
      // browser forgets it below either way, so there is nothing useful to show.
    } finally {
      forget()
    }
  }, [forget])

  const value = useMemo<AuthValue>(
    () => ({ status, user, signIn, signUp, signOut }),
    [status, user, signIn, signUp, signOut],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}
