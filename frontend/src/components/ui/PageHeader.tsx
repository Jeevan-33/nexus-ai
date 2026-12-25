import type { ReactNode } from 'react'

export function PageHeader({
  title,
  description,
  badge,
}: {
  title: string
  description?: string
  badge?: ReactNode
}) {
  return (
    <header className="mb-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {badge}
      </div>
      {description && <p className="mt-1 max-w-2xl text-sm text-slate-600">{description}</p>}
    </header>
  )
}
