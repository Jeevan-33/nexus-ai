import type { ReactNode } from 'react'

import { cn } from '../../lib/cn'

const TONES = {
  error: 'border-red-200 bg-red-50 text-red-900',
  success: 'border-emerald-200 bg-emerald-50 text-emerald-900',
  info: 'border-sky-200 bg-sky-50 text-sky-900',
}

/** Errors are announced to screen readers at once (role=alert). Others politely (role=status). */
export function Alert({
  tone = 'error',
  children,
}: {
  tone?: keyof typeof TONES
  children: ReactNode
}) {
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={cn('rounded-lg border px-4 py-3 text-sm', TONES[tone])}
    >
      {children}
    </div>
  )
}
