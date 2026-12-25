import type { ReactNode } from 'react'

/** The centered card around the login and registration forms. */
export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string
  subtitle: string
  children: ReactNode
  footer: ReactNode
}) {
  return (
    <div className="grid min-h-screen place-items-center bg-linear-to-br from-slate-900 via-slate-900 to-brand-700 p-4">
      <main className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl sm:p-8">
        <div className="mb-6 flex items-center gap-2">
          <span
            aria-hidden="true"
            className="grid size-9 place-items-center rounded-lg bg-brand-600 font-bold text-white"
          >
            N
          </span>
          <span className="text-lg font-semibold tracking-tight">NEXUS AI</span>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        <p className="mt-1 mb-6 text-sm text-slate-600">{subtitle}</p>
        {children}
        <p className="mt-6 text-center text-sm text-slate-600">{footer}</p>
      </main>
    </div>
  )
}
