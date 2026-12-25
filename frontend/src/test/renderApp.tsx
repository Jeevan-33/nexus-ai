import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'

import { App } from '../App'
import { AuthProvider } from '../auth/AuthProvider'

/** Renders the whole app at a URL, the way main.tsx does but with an in-memory history. */
export function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  )
}
