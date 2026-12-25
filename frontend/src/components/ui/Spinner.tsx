import { cn } from '../../lib/cn'

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        'inline-block size-5 animate-spin rounded-full border-2 border-current border-t-transparent',
        className,
      )}
    />
  )
}

/** Fills the screen. Used while the app decides whether someone is signed in. */
export function FullPageSpinner({ label }: { label: string }) {
  return (
    <div role="status" className="grid min-h-screen place-items-center text-slate-600">
      <span className="flex items-center gap-3">
        <Spinner className="text-brand-600" />
        {label}
      </span>
    </div>
  )
}
