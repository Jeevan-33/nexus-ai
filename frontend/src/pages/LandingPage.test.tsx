import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { LandingPage } from './LandingPage'

function answerWith(response: () => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(response))
  render(<LandingPage />)
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('LandingPage', () => {
  it('shows the server as online after a good health check', async () => {
    answerWith(() => Promise.resolve(Response.json({ status: 'ok' })))

    expect(await screen.findByText('Server is online')).toBeTruthy()
    expect(fetch).toHaveBeenCalledWith('/health', expect.anything())
  })

  it.each([
    ['the request fails', () => Promise.reject(new TypeError('network'))],
    ['the server returns an error', () => Promise.resolve(new Response('', { status: 502 }))],
    ['the body is unexpected', () => Promise.resolve(Response.json({ hello: 'world' }))],
  ])('shows the server as unavailable when %s', async (_case, response) => {
    answerWith(response)

    expect(await screen.findByText(/Server is unavailable/)).toBeTruthy()
  })
})
