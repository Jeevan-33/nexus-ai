import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { apiError, fakeBackend, TOKEN, USER } from '../test/fakeBackend'
import { renderApp } from '../test/renderApp'

const session = { 'POST /auth/refresh': TOKEN, 'GET /auth/me': USER }

function signedIn() {
  document.cookie = 'nexus_csrf=csrf-1; path=/'
}

async function chooseAndUpload() {
  const user = userEvent.setup()
  const file = new File(['Date,SKU,Qty,Price\n'], 'sales.csv', { type: 'text/csv' })
  await user.upload(await screen.findByLabelText(/^File/), file)
  await user.click(screen.getByRole('button', { name: 'Upload' }))
}

describe('data upload', () => {
  const routes = { ...session, 'GET /datasets?limit=20': [] }

  it('shows what was imported and any warning', async () => {
    const backend = fakeBackend({
      ...routes,
      'POST /datasets': {
        file_name: 'sales.csv',
        rows_total: 5,
        rows_imported: 4,
        rows_duplicate: 1,
        warnings: ['Some dates overlap.'],
      },
    })
    signedIn()
    renderApp('/upload')
    await chooseAndUpload()

    expect(await screen.findByText(/Imported 4 of 5 rows/)).toBeTruthy()
    expect(screen.getByText('Some dates overlap.')).toBeTruthy()
    // The browser must set the multipart boundary itself
    const sent = backend.calls.find((c) => c.key === 'POST /datasets')!
    expect(sent.headers.has('Content-Type')).toBe(false)
  })

  it('lists the problems with a rejected file', async () => {
    fakeBackend({
      ...routes,
      'POST /datasets': apiError(422, 'file_rejected', 'The file was not imported.', {
        details: [
          { field: 'row 3', message: "'sold_on' is not a valid date" },
          { field: 'dataset', message: 'an-id' },
        ],
      }),
    })
    signedIn()
    renderApp('/upload')
    await chooseAndUpload()

    expect((await screen.findByRole('alert')).textContent).toContain('not a valid date')
    expect(screen.queryByText(/an-id/)).toBeNull()
  })

  it('asks for the password before deleting an upload', async () => {
    const backend = fakeBackend({
      ...routes,
      'GET /datasets?limit=20': [
        {
          id: 'd1',
          kind: 'sales',
          status: 'completed',
          file_name: 'march.csv',
          rows_imported: 2,
          date_from: null,
          date_to: null,
          created_at: '2026-03-01T10:00:00Z',
        },
      ],
      'DELETE /datasets/d1': new Response(null, { status: 204 }),
    })
    signedIn()
    const user = userEvent.setup()
    renderApp('/upload')

    await user.click(await screen.findByRole('button', { name: 'Delete' }))
    const confirm = screen.getByRole<HTMLButtonElement>('button', { name: 'Delete for good' })
    expect(confirm.disabled).toBe(true)
    expect(backend.count('DELETE /datasets/d1')).toBe(0)

    await user.type(screen.getByLabelText('Your password'), 'a-password')
    await user.click(confirm)
    expect(backend.calls.find((c) => c.key === 'DELETE /datasets/d1')?.body).toEqual({
      password: 'a-password',
    })
  })

  it('offers a viewer no upload form', async () => {
    fakeBackend({ ...routes, 'GET /auth/me': { ...USER, role: 'viewer' } })
    signedIn()
    renderApp('/upload')

    expect(await screen.findByText(/not upload it/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Upload' })).toBeNull()
  })
})

describe('analytics', () => {
  it('draws the figures the server sends', async () => {
    fakeBackend({
      ...session,
      'GET /analytics/summary': {
        revenue: '125000.50',
        units: '25.000',
        lines: 6,
        orders: 5,
        products_sold: 3,
        returned_value: '0.00',
        average_daily_revenue: '37.43',
        previous_revenue: null,
        revenue_change_pct: null,
      },
      'GET /analytics/revenue-trend?interval=week': {
        interval: 'week',
        points: [{ period: '2026-03-02', revenue: '500.00', units: '5', lines: 2 }],
      },
      'GET /analytics/top-products': [
        { sku: 'A1', name: 'Rice', revenue: '700.00', units: '7', share_pct: '58.4' },
      ],
      'GET /analytics/revenue-by-category': [
        { category: 'Staples', revenue: '801.25', share_pct: '66.9' },
      ],
      'GET /analytics/inventory/summary': { as_of: null },
      'GET /analytics/inventory/items?limit=10': [],
    })
    signedIn()
    renderApp('/analytics')

    // Indian digit grouping
    expect(await screen.findByText('₹1,25,000.50')).toBeTruthy()
    expect(screen.getByRole('button', { name: /2 Mar 2026: ₹500\.00/ })).toBeTruthy()
    expect(screen.getByText('Rice')).toBeTruthy()
    expect(await screen.findByText('No stock counts uploaded yet')).toBeTruthy()
  })
})
