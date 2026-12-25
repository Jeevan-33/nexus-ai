import { describe, expect, it } from 'vitest'

import { safeDestination } from './redirect'

describe('safeDestination', () => {
  it.each([
    ['/settings', '/settings'],
    ['/', '/'],
    ['https://evil.example', '/'],
    ['//evil.example', '/'],
    ['javascript:alert(1)', '/'],
    [undefined, '/'],
    [42, '/'],
  ])('%s -> %s', (input, expected) => {
    expect(safeDestination(input)).toBe(expected)
  })
})
