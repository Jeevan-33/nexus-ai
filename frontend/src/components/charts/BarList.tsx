import { formatMoney } from '../../lib/format'

/** Ranked horizontal bars with the value written beside each, so no axis is needed. */
export function BarList({
  items,
}: {
  items: { key: string; label: string; value: string; share: string }[]
}) {
  const highest = Math.max(...items.map((item) => Number(item.value)), 0)
  return (
    <ul className="space-y-3 text-sm">
      {items.map((item) => (
        <li key={item.key}>
          <div className="flex justify-between gap-3">
            <span className="truncate text-slate-800">{item.label}</span>
            <span className="shrink-0 text-slate-600 tabular-nums">
              {formatMoney(item.value)} · {item.share}%
            </span>
          </div>
          <div
            aria-hidden="true"
            className="bg-brand-500 mt-1 h-2 rounded-r"
            // Returns can outweigh sales: the figure shows it, the bar stays empty
            style={{ width: `${highest ? (Math.max(Number(item.value), 0) / highest) * 100 : 0}%` }}
          />
        </li>
      ))}
    </ul>
  )
}
