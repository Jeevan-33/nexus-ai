import { vi } from 'vitest'

type Handler = (request: {
  url: string
  method: string
  headers: Headers
  body: unknown
}) => Response

/**
 * Replaces fetch with a tiny fake server. Routes are "METHOD /path" (without /api/v1).
 * A request with no matching route fails the test, so nothing is silently unmocked.
 */
export function fakeBackend(routes: Record<string, Handler | Response | object>) {
  const calls: { key: string; headers: Headers; body: unknown }[] = []
  const fetchMock = vi.fn((input: string | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method ?? 'GET'
    const key = `${method} ${url.replace(/^\/api\/v1/, '').replace(/^\/health/, '/health')}`
    const headers = new Headers(init?.headers)
    const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    calls.push({ key, headers, body })
    const route = routes[key]
    if (route === undefined) throw new Error(`Unmocked request: ${key}`)
    if (typeof route === 'function') return Promise.resolve(route({ url, method, headers, body }))
    return Promise.resolve(route instanceof Response ? route.clone() : Response.json(route))
  })
  vi.stubGlobal('fetch', fetchMock)
  return { calls, fetchMock, count: (key: string) => calls.filter((c) => c.key === key).length }
}

export const apiError = (status: number, code: string, message: string, extra: object = {}) =>
  Response.json(
    { error: { code, message, details: [], request_id: 'req-1', ...extra } },
    { status },
  )

export const USER = {
  user_id: '11111111-1111-1111-1111-111111111111',
  email: 'owner@example.com',
  organization_id: '22222222-2222-2222-2222-222222222222',
  role: 'admin',
}

export const ORGANIZATION = {
  id: USER.organization_id,
  name: 'Corner Shop',
  country: 'IN',
  currency: 'INR',
  timezone: 'Asia/Kolkata',
  locale: 'en-IN',
  date_format: 'DD/MM/YYYY',
}

export const TOKEN = { access_token: 'access-1', token_type: 'bearer', expires_in: 600 }
