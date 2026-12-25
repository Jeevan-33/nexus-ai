import { useEffect, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router'

import { Icon } from './Icon'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'

/**
 * The frame around every signed-in page: sidebar on wide screens, a drawer on narrow ones,
 * the top bar, and the page itself where <Outlet /> is.
 */
export function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  const mainRef = useRef<HTMLElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  // Move keyboard and screen reader focus to the new page after navigating
  useEffect(() => {
    mainRef.current?.focus()
  }, [pathname])

  useEffect(() => {
    if (!menuOpen) return
    closeRef.current?.focus()
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setMenuOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [menuOpen])

  return (
    <div className="min-h-screen">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-lg focus:bg-white focus:px-3 focus:py-2"
      >
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 bg-slate-900 lg:block">
        <Sidebar />
      </aside>

      {menuOpen && (
        <div id="mobile-menu" className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close menu"
            tabIndex={-1}
            className="absolute inset-0 bg-slate-900/50"
            onClick={() => setMenuOpen(false)}
          />
          <aside className="relative h-full w-64 bg-slate-900">
            <button
              ref={closeRef}
              type="button"
              onClick={() => setMenuOpen(false)}
              aria-label="Close menu"
              className="absolute right-2 top-3 grid size-9 place-items-center rounded-lg text-slate-300 hover:bg-white/10"
            >
              <Icon path="M6 6l12 12M18 6L6 18" />
            </button>
            <Sidebar onNavigate={() => setMenuOpen(false)} />
          </aside>
        </div>
      )}

      <div className="lg:pl-64">
        <TopBar onOpenMenu={() => setMenuOpen(true)} menuOpen={menuOpen} />
        <main
          id="main"
          ref={mainRef}
          tabIndex={-1}
          className="mx-auto max-w-6xl p-4 outline-none sm:p-6"
        >
          <Outlet />
        </main>
      </div>
    </div>
  )
}
