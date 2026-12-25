import type { ReactNode } from 'react'

import { Badge } from './Badge'
import { Card } from './Card'

/** Honest placeholder for a feature whose backend does not exist yet. Shows no sample data. */
export function ComingSoonBadge() {
  return <Badge tone="soon">Coming soon</Badge>
}

export function ComingSoonPanel({
  title,
  phase,
  children,
}: {
  title: string
  phase: string
  children: ReactNode
}) {
  return (
    <Card>
      <div className="flex flex-col items-center px-4 py-10 text-center">
        <ComingSoonBadge />
        <h2 className="mt-3 text-lg font-semibold text-slate-900">{title}</h2>
        <p className="mt-2 max-w-lg text-sm text-slate-600">{children}</p>
        <p className="mt-3 text-xs text-slate-500">Planned for {phase}.</p>
      </div>
    </Card>
  )
}
