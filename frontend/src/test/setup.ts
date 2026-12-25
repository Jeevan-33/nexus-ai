import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

import { resetApiClient } from '../api/client'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  resetApiClient()
  document.cookie = 'nexus_csrf=; max-age=0; path=/'
})
