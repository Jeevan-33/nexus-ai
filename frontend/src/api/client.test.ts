import { describe, expect, it } from 'vitest'

import { apiError, fakeBackend, TOKEN } from '../test/fakeBackend'
import { ApiError, apiRequest, refreshAccessToken, setAccessToken } from './client'

describe('apiRequest', () => {
  it('sends the access token as a bearer header', async () => {
    const backend = fakeBackend({ 'GET /thing': { ok: true } })
    setAccessToken('abc')

    await apiRequest('/thing')

    expect(backend.calls[0]?.headers.get('Authorization')).toBe('Bearer abc')
  })

  it('turns the error format into an ApiError', async () => {
    fakeBackend({
      'POST /thing': apiError(422, 'validation_error', 'The request is not valid.', {
        details: [{ field: 'body.email', message: 'bad email' }],
      }),
    })

    const error = await apiRequest('/thing', { method: 'POST', body: {}, anonymous: true }).catch(
      (e: unknown) => e,
    )

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 422,
      code: 'validation_error',
      requestId: 'req-1',
      details: [{ field: 'body.email', message: 'bad email' }],
    })
  })

  it('reports an unreachable server as a network error', async () => {
    fakeBackend({ 'GET /thing': () => Promise.reject(new TypeError('offline')) as never })

    await expect(apiRequest('/thing')).rejects.toMatchObject({ code: 'network_error', status: 0 })
  })

  it('copes with a non-JSON error body', async () => {
    fakeBackend({ 'GET /thing': new Response('<html>Bad gateway</html>', { status: 502 }) })

    await expect(apiRequest('/thing')).rejects.toMatchObject({ status: 502, code: 'http_error' })
  })

  it('reads Retry-After on a rate limit', async () => {
    fakeBackend({
      'POST /x': () => {
        const response = apiError(429, 'rate_limited', 'Slow down')
        return new Response(response.body, { status: 429, headers: { 'Retry-After': '30' } })
      },
    })

    await expect(apiRequest('/x', { method: 'POST', anonymous: true })).rejects.toMatchObject({
      retryAfterSeconds: 30,
    })
  })

  it('refreshes once on 401 and retries with the new token', async () => {
    let first = true
    const backend = fakeBackend({
      'GET /thing': ({ headers }) => {
        if (first) {
          first = false
          return apiError(401, 'not_authenticated', 'No')
        }
        return headers.get('Authorization') === 'Bearer access-1'
          ? Response.json({ ok: true })
          : apiError(401, 'not_authenticated', 'No')
      },
      'POST /auth/refresh': TOKEN,
    })
    setAccessToken('old')
    document.cookie = 'nexus_csrf=csrf-1; path=/'

    await expect(apiRequest('/thing')).resolves.toEqual({ ok: true })

    expect(backend.count('POST /auth/refresh')).toBe(1)
    const refresh = backend.calls.find((c) => c.key === 'POST /auth/refresh')
    expect(refresh?.headers.get('X-CSRF-Token')).toBe('csrf-1')
  })

  it('reports the session as lost when refresh fails', async () => {
    fakeBackend({
      'GET /thing': apiError(401, 'not_authenticated', 'No'),
      'POST /auth/refresh': apiError(401, 'not_authenticated', 'Expired'),
    })
    let lost = false
    const { setSessionLostHandler } = await import('./client')
    setSessionLostHandler(() => (lost = true))

    await expect(apiRequest('/thing')).rejects.toMatchObject({ status: 401 })
    expect(lost).toBe(true)
  })
})

describe('refreshAccessToken', () => {
  it('shares one request between simultaneous callers', async () => {
    const backend = fakeBackend({ 'POST /auth/refresh': TOKEN })

    const [a, b] = await Promise.all([refreshAccessToken(), refreshAccessToken()])

    expect(a).toBe('access-1')
    expect(b).toBe('access-1')
    expect(backend.count('POST /auth/refresh')).toBe(1)
  })
})
