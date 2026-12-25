/**
 * The one place that talks to the backend.
 *
 * - The access token lives in memory only (never localStorage), as the security design requires.
 * - The refresh token is an HttpOnly cookie that scripts cannot read. The browser sends it.
 * - When a request gets 401 the client refreshes once and retries once.
 */

export const API_BASE = '/api/v1'
const CSRF_COOKIE = 'nexus_csrf'
const TIMEOUT_MS = 15_000
// A file upload is sent and imported in one request
const FILE_TIMEOUT_MS = 120_000
// A local model answers in seconds, but can take minutes to load
export const MODEL_TIMEOUT_MS = 200_000

export interface FieldProblem {
  field: string
  message: string
}

/** Every failure, including "could not reach the server", becomes one of these. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: FieldProblem[]
  readonly requestId: string | null
  readonly retryAfterSeconds: number | null

  constructor(init: {
    status: number
    code: string
    message: string
    details?: FieldProblem[]
    requestId?: string | null
    retryAfterSeconds?: number | null
  }) {
    super(init.message)
    this.name = 'ApiError'
    this.status = init.status
    this.code = init.code
    this.details = init.details ?? []
    this.requestId = init.requestId ?? null
    this.retryAfterSeconds = init.retryAfterSeconds ?? null
  }
}

let accessToken: string | null = null
let refreshInFlight: Promise<string> | null = null
let onSessionLost: (() => void) | null = null

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function hasAccessToken(): boolean {
  return accessToken !== null
}

/** Called once when a refresh fails, so the app can send the person back to sign in. */
export function setSessionLostHandler(handler: (() => void) | null): void {
  onSessionLost = handler
}

/** For tests: forget everything this module remembers. */
export function resetApiClient(): void {
  accessToken = null
  refreshInFlight = null
  onSessionLost = null
}

function readCookie(name: string): string | null {
  const match = document.cookie.split('; ').find((part) => part.startsWith(`${name}=`))
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null
}

/** True when the browser holds a session cookie pair, so a refresh is worth trying. */
export function hasSessionCookie(): boolean {
  return readCookie(CSRF_COOKIE) !== null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    // Not JSON, for example a proxy error page. The fallback below covers it.
  }
  const error = isRecord(body) && isRecord(body.error) ? body.error : {}
  const details = Array.isArray(error.details)
    ? error.details.filter(isRecord).map((item) => ({
        field: typeof item.field === 'string' ? item.field : '',
        message: typeof item.message === 'string' ? item.message : '',
      }))
    : []
  const retryAfter = Number(response.headers.get('Retry-After'))
  return new ApiError({
    status: response.status,
    code: typeof error.code === 'string' ? error.code : 'http_error',
    message:
      typeof error.message === 'string' ? error.message : 'Something went wrong. Please try again.',
    details,
    requestId: typeof error.request_id === 'string' ? error.request_id : null,
    retryAfterSeconds: Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null,
  })
}

async function send(path: string, init: RequestInit, timeout = TIMEOUT_MS): Promise<Response> {
  try {
    return await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: 'same-origin',
      signal: AbortSignal.timeout(timeout),
    })
  } catch {
    throw new ApiError({
      status: 0,
      code: 'network_error',
      message: 'Cannot reach the server. Check your connection and try again.',
    })
  }
}

interface TokenBody {
  access_token: string
}

function isTokenBody(value: unknown): value is TokenBody {
  return isRecord(value) && typeof value.access_token === 'string'
}

/**
 * Exchanges the refresh cookie for a new access token.
 * Shared: two callers at once get one request, because every refresh retires the old
 * token and using a retired token again would end the whole session.
 */
export function refreshAccessToken(): Promise<string> {
  refreshInFlight ??= (async () => {
    try {
      const response = await send('/auth/refresh', {
        method: 'POST',
        headers: { 'X-CSRF-Token': readCookie(CSRF_COOKIE) ?? '' },
      })
      if (!response.ok) throw await toApiError(response)
      const body: unknown = await response.json()
      if (!isTokenBody(body))
        throw new ApiError({
          status: 502,
          code: 'bad_response',
          message: 'Unexpected reply from the server.',
        })
      accessToken = body.access_token
      return body.access_token
    } catch (error) {
      // A network failure is not a lost session: keep the token and let the caller retry
      if (error instanceof ApiError && error.status !== 0) accessToken = null
      throw error
    } finally {
      refreshInFlight = null
    }
  })()
  return refreshInFlight
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  /** A file upload. The browser sets the multipart Content-Type itself. */
  form?: FormData
  /** Skip the Authorization header and the refresh-and-retry step. For login and register. */
  anonymous?: boolean
  /** Send the CSRF header. For the cookie endpoints. */
  csrf?: boolean
  /** For requests known to be slow. */
  timeoutMs?: number
}

function buildInit(options: RequestOptions): RequestInit {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (!options.anonymous && accessToken) headers.Authorization = `Bearer ${accessToken}`
  if (options.csrf) headers['X-CSRF-Token'] = readCookie(CSRF_COOKIE) ?? ''
  return {
    method: options.method ?? 'GET',
    headers,
    body: options.form ?? (options.body === undefined ? undefined : JSON.stringify(options.body)),
  }
}

async function request(path: string, options: RequestOptions): Promise<Response> {
  const timeout = options.timeoutMs ?? (options.form ? FILE_TIMEOUT_MS : TIMEOUT_MS)
  let response = await send(path, buildInit(options), timeout)

  if (response.status === 401 && !options.anonymous) {
    try {
      await refreshAccessToken()
    } catch (error) {
      if (error instanceof ApiError && error.status !== 0) onSessionLost?.()
      throw error
    }
    response = await send(path, buildInit(options), timeout)
    if (response.status === 401) {
      accessToken = null
      onSessionLost?.()
    }
  }

  if (!response.ok) throw await toApiError(response)
  return response
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await request(path, options)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

/** A file download. It needs the Authorization header, so a plain link would not work. */
export async function apiDownload(path: string): Promise<{ blob: Blob; filename: string }> {
  const response = await request(path, {})
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? 'report'
  return { blob: await response.blob(), filename }
}
