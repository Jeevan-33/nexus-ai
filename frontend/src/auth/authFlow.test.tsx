import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { renderApp } from '../test/renderApp'
import { apiError, fakeBackend, ORGANIZATION, TOKEN, USER } from '../test/fakeBackend'

const signedInRoutes = {
  'POST /auth/login': TOKEN,
  'GET /auth/me': USER,
  'GET /organization': ORGANIZATION,
  'GET /suppliers?limit=100': [],
  'GET /health': { status: 'ok' },
}

describe('authentication flow', () => {
  it('sends a signed-out visitor from a protected page to the login page', async () => {
    fakeBackend({})
    renderApp('/settings')

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeTruthy()
  })

  it('signs in and lands on the dashboard', async () => {
    const backend = fakeBackend(signedInRoutes)
    const user = userEvent.setup()
    renderApp('/login')

    await user.type(await screen.findByLabelText('Email'), 'owner@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-long-password-123')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { name: 'Corner Shop' })).toBeTruthy()
    expect(backend.calls.find((c) => c.key === 'POST /auth/login')?.body).toEqual({
      email: 'owner@example.com',
      password: 'a-long-password-123',
    })
    // The token is used for the next requests
    expect(backend.calls.find((c) => c.key === 'GET /auth/me')?.headers.get('Authorization')).toBe(
      'Bearer access-1',
    )
  })

  it('shows the server message when the password is wrong, and stays on the page', async () => {
    fakeBackend({
      'POST /auth/login': apiError(401, 'not_authenticated', 'Email or password is wrong.'),
    })
    const user = userEvent.setup()
    renderApp('/login')

    await user.type(await screen.findByLabelText('Email'), 'owner@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect((await screen.findByRole('alert')).textContent).toContain('Email or password is wrong.')
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeTruthy()
    // The button works again so the person can retry
    await waitFor(() =>
      expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Sign in' }).disabled).toBe(
        false,
      ),
    )
  })

  it('restores the session after a reload using the refresh cookie', async () => {
    const backend = fakeBackend({ ...signedInRoutes, 'POST /auth/refresh': TOKEN })
    document.cookie = 'nexus_csrf=csrf-1; path=/'
    renderApp('/')

    expect(await screen.findByRole('heading', { name: 'Corner Shop' })).toBeTruthy()
    expect(backend.count('POST /auth/login')).toBe(0)
    expect(backend.count('POST /auth/refresh')).toBe(1)
  })

  it('does not try to refresh when there is no session cookie', async () => {
    const backend = fakeBackend({})
    renderApp('/')

    await screen.findByRole('heading', { name: 'Sign in' })
    expect(backend.fetchMock).not.toHaveBeenCalled()
  })

  it('signs out, tells the server, and returns to the login page', async () => {
    const backend = fakeBackend({
      ...signedInRoutes,
      'POST /auth/refresh': TOKEN,
      'POST /auth/logout': new Response(null, { status: 204 }),
    })
    document.cookie = 'nexus_csrf=csrf-1; path=/'
    const user = userEvent.setup()
    renderApp('/')

    await user.click(await screen.findByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeTruthy()
    const logout = backend.calls.find((c) => c.key === 'POST /auth/logout')
    expect(logout?.headers.get('X-CSRF-Token')).toBe('csrf-1')
  })

  it('still signs out in the browser when the server cannot be reached', async () => {
    fakeBackend({
      ...signedInRoutes,
      'POST /auth/refresh': TOKEN,
      'POST /auth/logout': () => Promise.reject(new TypeError('offline')) as never,
    })
    document.cookie = 'nexus_csrf=csrf-1; path=/'
    const user = userEvent.setup()
    renderApp('/')

    await user.click(await screen.findByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeTruthy()
  })
})

describe('registration', () => {
  it('blocks a short password and mismatched confirmation before sending anything', async () => {
    const backend = fakeBackend({})
    const user = userEvent.setup()
    renderApp('/register')

    await user.type(await screen.findByLabelText('Organization name'), 'Corner Shop')
    await user.type(screen.getByLabelText('Email'), 'owner@example.com')
    await user.type(screen.getByLabelText('Password'), 'short')
    await user.type(screen.getByLabelText('Confirm password'), 'other')

    expect(screen.getByText('Use at least 12 characters.', { selector: 'p' })).toBeTruthy()
    expect(screen.getByText('The passwords do not match.')).toBeTruthy()
    expect(
      screen.getByRole<HTMLButtonElement>('button', { name: 'Create organization' }).disabled,
    ).toBe(true)
    expect(backend.fetchMock).not.toHaveBeenCalled()
  })

  it('registers, signs in, and shows the dashboard', async () => {
    const backend = fakeBackend({
      ...signedInRoutes,
      'POST /auth/register': Response.json(
        { user_id: USER.user_id, organization_id: USER.organization_id, role: 'admin' },
        { status: 201 },
      ),
    })
    const user = userEvent.setup()
    renderApp('/register')

    await user.type(await screen.findByLabelText('Organization name'), 'Corner Shop')
    await user.type(screen.getByLabelText('Email'), 'owner@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-long-password-123')
    await user.type(screen.getByLabelText('Confirm password'), 'a-long-password-123')
    await user.click(screen.getByRole('button', { name: 'Create organization' }))

    expect(await screen.findByRole('heading', { name: 'Corner Shop' })).toBeTruthy()
    expect(backend.calls.find((c) => c.key === 'POST /auth/register')?.body).toEqual({
      organization_name: 'Corner Shop',
      email: 'owner@example.com',
      password: 'a-long-password-123',
    })
  })

  it('shows a conflict from the server', async () => {
    fakeBackend({
      'POST /auth/register': apiError(409, 'conflict', 'That email is already registered.'),
    })
    const user = userEvent.setup()
    renderApp('/register')

    await user.type(await screen.findByLabelText('Organization name'), 'Corner Shop')
    await user.type(screen.getByLabelText('Email'), 'owner@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-long-password-123')
    await user.type(screen.getByLabelText('Confirm password'), 'a-long-password-123')
    await user.click(screen.getByRole('button', { name: 'Create organization' }))

    expect((await screen.findByRole('alert')).textContent).toContain('already registered')
  })
})
