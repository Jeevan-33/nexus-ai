import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { Button } from './Button'
import { TextField } from './TextField'

describe('Button', () => {
  it('ignores clicks while loading, so a form cannot be sent twice', async () => {
    const onClick = vi.fn()
    render(
      <Button loading onClick={onClick}>
        Save
      </Button>,
    )

    await userEvent.click(screen.getByRole('button', { name: 'Save' }))

    expect(onClick).not.toHaveBeenCalled()
    expect(screen.getByRole('button').getAttribute('aria-busy')).toBe('true')
  })

  it('is a plain button by default, so it never submits a form by accident', () => {
    render(<Button>Go</Button>)
    expect(screen.getByRole('button').getAttribute('type')).toBe('button')
  })
})

describe('TextField', () => {
  it('connects the label, the hint and the error to the input', () => {
    render(<TextField label="Email" hint="Work address" error="Not valid" />)

    const input = screen.getByLabelText('Email')
    expect(input.getAttribute('aria-invalid')).toBe('true')
    const describedBy = input.getAttribute('aria-describedby')!.split(' ')
    const text = describedBy.map((id) => document.getElementById(id)?.textContent)
    expect(text).toEqual(['Work address', 'Not valid'])
  })

  it('is not marked invalid without an error', () => {
    render(<TextField label="Email" />)
    expect(screen.getByLabelText('Email').getAttribute('aria-invalid')).toBeNull()
  })
})
