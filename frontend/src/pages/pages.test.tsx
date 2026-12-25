import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { apiError, fakeBackend, ORGANIZATION, TOKEN, USER } from '../test/fakeBackend'
import { renderApp } from '../test/renderApp'

const base = {
  'POST /auth/refresh': TOKEN,
  'GET /auth/me': USER,
  'GET /organization': ORGANIZATION,
  'GET /suppliers?limit=100': [{ id: 's1', name: 'Acme', default_lead_time_days: 3 }],
  'GET /health': { status: 'ok' },
  'GET /analytics/revenue-trend?interval=week': { interval: 'week', points: [] },
}

function signedIn() {
  document.cookie = 'nexus_csrf=csrf-1; path=/'
}

describe('dashboard', () => {
  it('shows real organization data and the supplier count', async () => {
    fakeBackend(base)
    signedIn()
    renderApp('/')

    expect(await screen.findByRole('heading', { name: 'Corner Shop' })).toBeTruthy()
    expect(await screen.findByText('Online')).toBeTruthy()
    const suppliers = screen.getByText('Suppliers').closest('section')!
    expect(await within(suppliers).findByText('1')).toBeTruthy()
  })

  it('shows an error with a retry button when loading fails', async () => {
    let attempts = 0
    fakeBackend({
      ...base,
      'GET /organization': () => {
        attempts += 1
        return attempts === 1
          ? apiError(503, 'service_unavailable', 'The service is not available.')
          : Response.json(ORGANIZATION)
      },
    })
    signedIn()
    const user = userEvent.setup()
    renderApp('/')

    expect((await screen.findByRole('alert')).textContent).toContain('not available')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Corner Shop' })).toBeTruthy()
  })
})

describe('settings', () => {
  const settingsRoutes = {
    ...base,
    'GET /members': [{ user_id: USER.user_id, email: USER.email, role: 'admin' }],
    'GET /auth/sessions': [
      { id: 'a', created_at: '2026-12-01T10:00:00Z', user_agent: 'Firefox', current: true },
      { id: 'b', created_at: '2026-12-02T10:00:00Z', user_agent: 'Chrome', current: false },
    ],
  }

  it('lets an admin rename the organization', async () => {
    const backend = fakeBackend({
      ...settingsRoutes,
      'PATCH /organization': Response.json({ ...ORGANIZATION, name: 'New Name' }),
    })
    signedIn()
    const user = userEvent.setup()
    renderApp('/settings')

    const field = await screen.findByLabelText('Organization name')
    await user.clear(field)
    await user.type(field, 'New Name')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByText('Organization name saved.')).toBeTruthy()
    expect(backend.calls.find((c) => c.key === 'PATCH /organization')?.body).toEqual({
      name: 'New Name',
    })
  })

  it('hides the team list and locks the name for a non-admin, and never asks for members', async () => {
    const backend = fakeBackend({
      ...settingsRoutes,
      'GET /auth/me': { ...USER, role: 'viewer' },
    })
    signedIn()
    renderApp('/settings')

    const field = await screen.findByLabelText('Organization name')
    expect((field as HTMLInputElement).disabled).toBe(true)
    expect(screen.queryByText('Team members')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()
    expect(backend.count('GET /members')).toBe(0)
  })

  it('revokes another session but not the current one', async () => {
    const backend = fakeBackend({
      ...settingsRoutes,
      'DELETE /auth/sessions/b': new Response(null, { status: 204 }),
    })
    signedIn()
    const user = userEvent.setup()
    renderApp('/settings')

    expect(await screen.findByText('This device')).toBeTruthy()
    const buttons = await screen.findAllByRole('button', { name: 'Sign out' })
    // One in the top bar, one for the other session
    await user.click(buttons[buttons.length - 1])

    await screen.findByText('Active sessions')
    expect(backend.count('DELETE /auth/sessions/b')).toBe(1)
    expect(backend.count('DELETE /auth/sessions/a')).toBe(0)
  })

  it('shows the server message when the current password is wrong', async () => {
    fakeBackend({
      ...settingsRoutes,
      'POST /auth/password': apiError(422, 'validation_error', 'The request is not valid.', {
        details: [{ field: 'body.current_password', message: 'The current password is wrong.' }],
      }),
    })
    signedIn()
    const user = userEvent.setup()
    renderApp('/settings')

    await user.type(await screen.findByLabelText('Current password'), 'old-password-123')
    await user.type(screen.getByLabelText('New password'), 'new-password-1234')
    await user.type(screen.getByLabelText('Confirm new password'), 'new-password-1234')
    await user.click(screen.getByRole('button', { name: 'Change password' }))

    expect(await screen.findByText('The current password is wrong.')).toBeTruthy()
    // Still signed in: a wrong password is not an expired session
    expect(screen.getByRole('heading', { name: 'Change password' })).toBeTruthy()
  })
})

describe('layout', () => {
  it('opens and closes the mobile menu, and closes it with Escape', async () => {
    fakeBackend(base)
    signedIn()
    const user = userEvent.setup()
    renderApp('/')

    await screen.findByRole('heading', { name: 'Corner Shop' })
    await user.click(screen.getByRole('button', { name: 'Open menu' }))
    expect(document.getElementById('mobile-menu')).toBeTruthy()

    await user.keyboard('{Escape}')
    expect(document.getElementById('mobile-menu')).toBeNull()
  })

  it('marks the current page in the navigation', async () => {
    fakeBackend(base)
    signedIn()
    renderApp('/settings')

    await screen.findByRole('heading', { level: 1, name: 'Settings' })
    const nav = screen.getAllByRole('navigation', { name: 'Main' })[0]
    expect(
      within(nav)
        .getByRole('link', { name: /Settings/ })
        .getAttribute('aria-current'),
    ).toBe('page')
    expect(
      within(nav)
        .getByRole('link', { name: /Dashboard/ })
        .getAttribute('aria-current'),
    ).toBeNull()
  })

  it('shows a not-found page for an unknown address', async () => {
    fakeBackend({})
    renderApp('/nope')
    expect(await screen.findByText('Page not found')).toBeTruthy()
  })
})
