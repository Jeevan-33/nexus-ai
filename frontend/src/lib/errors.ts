import { ApiError } from '../api/client'

/** A sentence that is safe to show a person. */
export function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'rate_limited' && error.retryAfterSeconds) {
      return `Too many attempts. Try again in ${error.retryAfterSeconds} seconds.`
    }
    return error.message
  }
  return 'Something went wrong. Please try again.'
}

/** Field-level problems from a 422, keyed by the last part of the field path. */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError)) return {}
  const result: Record<string, string> = {}
  for (const item of error.details) {
    const name = item.field.split('.').pop() ?? ''
    if (name && !(name in result)) result[name] = item.message
  }
  return result
}
