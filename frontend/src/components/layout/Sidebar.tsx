import { NavLink } from 'react-router'

import { cn } from '../../lib/cn'
import { Icon } from './Icon'
import { NAV_ITEMS } from './navigation'

/** The main navigation. `onNavigate` lets the mobile drawer close itself after a click. */
export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex h-full flex-col gap-1 p-3">
      <div className="mb-4 flex items-center gap-2 px-3 py-2">
        <span
          aria-hidden="true"
          className="grid size-8 place-items-center rounded-lg bg-brand-600 text-sm font-bold text-white"
        >
          N
        </span>
        <span className="text-lg font-semibold tracking-tight text-white">NEXUS AI</span>
      </div>
      {NAV_ITEMS.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === '/'}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              'flex min-h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors',
              isActive
                ? 'bg-white/10 text-white'
                : 'text-slate-300 hover:bg-white/5 hover:text-white',
            )
          }
        >
          <Icon path={item.icon} />
          <span className="flex-1">{item.label}</span>
          {item.soon && (
            <span className="rounded-full bg-amber-400/20 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-200">
              Soon
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  )
}
