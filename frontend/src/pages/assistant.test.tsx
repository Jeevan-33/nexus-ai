import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { apiError, fakeBackend, TOKEN, USER } from '../test/fakeBackend'
import { renderApp } from '../test/renderApp'

const MODEL = { name: 'm', available: true, problem: null }
const routes = {
  'POST /auth/refresh': TOKEN,
  'GET /auth/me': USER,
  'GET /assistant/status': { ready: true, embedding: MODEL, generation: MODEL },
  'POST /assistant/warm-up': Response.json(null, { status: 202 }),
  'GET /assistant/conversations?limit=30': [],
  'GET /documents?limit=100': [],
}

const SOURCE = {
  number: 1,
  document_id: 'd1',
  chunk_id: 'c1',
  title: 'Returns policy',
  page: 2,
  excerpt: 'Items <img src=x> may be returned within 30 days.',
  flagged: false,
}

function open() {
  document.cookie = 'nexus_csrf=csrf-1; path=/'
  renderApp('/assistant')
  return userEvent.setup()
}

async function send(user: ReturnType<typeof userEvent.setup>, text: string) {
  await user.type(await screen.findByLabelText('Message to the assistant'), text)
  await user.click(screen.getByRole('button', { name: 'Send' }))
}

describe('assistant', () => {
  it('shows an answer with its source and warnings, as plain text', async () => {
    const backend = fakeBackend({
      ...routes,
      'POST /assistant/questions': {
        conversation_id: 'v1',
        message: {
          id: 'm1',
          role: 'assistant',
          content: '30 days [1] <script>alert(1)</script>',
          status: 'answered',
          citations: [SOURCE],
          created_at: '2026-12-01T10:00:00Z',
        },
        related: [],
        warnings: ['Check the figures.'],
      },
    })
    const user = open()
    await send(user, 'How long for returns?')

    expect(await screen.findByText(/30 days \[1\]/)).toBeTruthy()
    expect(screen.getByText(/Returns policy, page 2/)).toBeTruthy()
    expect(screen.getByText('Check the figures.')).toBeTruthy()
    // Markup from a model or a document is shown, never run
    expect(document.querySelector('img, script:not([src])')).toBeNull()
    expect(backend.calls.find((c) => c.key === 'POST /assistant/questions')!.body).toEqual({
      question: 'How long for returns?',
    })
    expect(backend.count('POST /assistant/warm-up')).toBeGreaterThan(0)
  })

  it('keeps the question when the model is unavailable', async () => {
    fakeBackend({
      ...routes,
      'POST /assistant/questions': apiError(503, 'service_unavailable', 'Ollama is not running.'),
    })
    const user = open()
    await send(user, 'Anything?')

    expect((await screen.findByRole('alert')).textContent).toContain('not running')
    expect(screen.getByLabelText<HTMLInputElement>('Message to the assistant').value).toBe(
      'Anything?',
    )
  })

  it('says why it is not ready', async () => {
    fakeBackend({
      ...routes,
      'GET /assistant/status': {
        ready: false,
        embedding: { ...MODEL, available: false, problem: 'Run: ollama pull nomic-embed-text' },
        generation: MODEL,
      },
    })
    open()

    expect((await screen.findByRole('alert')).textContent).toContain('ollama pull')
  })

  it('flags a suspicious document and asks for the password to delete it', async () => {
    const backend = fakeBackend({
      ...routes,
      'GET /documents?limit=100': [
        { id: 'd1', title: 'Odd notice', min_role: 'viewer', flagged: true, needs_reindex: false },
      ],
      'DELETE /documents/d1': new Response(null, { status: 204 }),
    })
    const user = open()

    expect(await screen.findByText('Check: contains instructions')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Delete' }))
    const confirm = screen.getByRole<HTMLButtonElement>('button', { name: 'Delete for good' })
    expect(confirm.disabled).toBe(true)
    await user.type(screen.getByLabelText('Your password'), 'a-password')
    await user.click(confirm)
    expect(backend.calls.find((c) => c.key === 'DELETE /documents/d1')!.body).toEqual({
      password: 'a-password',
    })
  })

  it('gives a viewer no way to add or change documents', async () => {
    fakeBackend({
      ...routes,
      'GET /auth/me': { ...USER, role: 'viewer' },
      'GET /documents?limit=100': [
        { id: 'd1', title: 'Policy', min_role: 'viewer', flagged: false, needs_reindex: false },
      ],
    })
    open()

    expect(await screen.findByText('Policy')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Add document' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull()
  })
})
