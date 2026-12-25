import { useCallback, useEffect, useState } from 'react'

import { ApiError } from '../api/client'

export type ResourceState<T> =
  { status: 'loading' } | { status: 'error'; error: ApiError } | { status: 'ready'; data: T }

/**
 * Loads data when the component appears and gives back one of three states.
 * `load` should be stable (define it outside the component, or wrap it in useCallback),
 * because a new function means a new request.
 */
export function useApiResource<T>(load: () => Promise<T>) {
  const [state, setState] = useState<ResourceState<T>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    load().then(
      (data) => active && setState({ status: 'ready', data }),
      (error: unknown) =>
        active &&
        setState({
          status: 'error',
          error:
            error instanceof ApiError
              ? error
              : new ApiError({ status: 0, code: 'unknown', message: 'Something went wrong.' }),
        }),
    )
    return () => {
      active = false
    }
  }, [load, attempt])

  /** Runs the request again, showing the loading state first. */
  const reload = useCallback(() => {
    setState({ status: 'loading' })
    setAttempt((n) => n + 1)
  }, [])

  return { state, reload }
}
