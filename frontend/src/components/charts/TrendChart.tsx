import { useState } from 'react'

import type { TrendPoint } from '../../api/types'
import { formatDay, formatMoney, formatNumber } from '../../lib/format'

function Bar({
  value,
  range,
  zero,
  on,
}: {
  value: number
  range: number
  zero: number
  on: boolean
}) {
  const height = (Math.abs(value) / range) * 100
  const tone = value < 0 ? (on ? 'bg-red-700' : 'bg-red-500') : on ? 'bg-brand-700' : 'bg-brand-500'
  return (
    <span
      className={`absolute inset-x-0 mx-auto max-w-10 ${value < 0 ? 'rounded-b' : 'rounded-t'} ${tone}`}
      style={{ height: `${height}%`, bottom: `${value < 0 ? zero - height : zero}%` }}
    />
  )
}

/** Revenue per period as bars from a zero baseline. One series, so the title names it. */
export function TrendChart({ points }: { points: TrendPoint[] }) {
  const [active, setActive] = useState<number | null>(null)
  const highest = Math.max(...points.map((p) => Number(p.revenue)), 0)
  const lowest = Math.min(...points.map((p) => Number(p.revenue)), 0)
  // Where zero sits, as a share of the height. Returns hang below it
  const range = highest - lowest || 1
  const zero = (-lowest / range) * 100
  const shown = active === null ? undefined : points[active]

  return (
    <figure>
      <p className="mb-2 min-h-5 text-sm text-slate-700" aria-live="polite">
        {shown
          ? `${formatDay(shown.period)}: ${formatMoney(shown.revenue)}, ${formatNumber(shown.units)} units`
          : `Highest: ${formatMoney(highest)}. Point at a bar for its figures.`}
      </p>
      <div
        className="flex h-56 items-end border-b border-slate-300"
        style={{ gap: points.length > 80 ? 0 : 2 }}
        onMouseLeave={() => setActive(null)}
      >
        {points.map((point, index) => (
          // The full-height column is the hover target, not just the bar
          <button
            key={point.period}
            type="button"
            className="relative h-full min-w-0 flex-1"
            aria-label={`${formatDay(point.period)}: ${formatMoney(point.revenue)}`}
            onMouseEnter={() => setActive(index)}
            onFocus={() => setActive(index)}
          >
            <Bar value={Number(point.revenue)} range={range} zero={zero} on={active === index} />
          </button>
        ))}
      </div>
      <figcaption className="mt-1 flex justify-between text-xs text-slate-500">
        <span>{formatDay(points[0].period)}</span>
        <span>{formatDay(points[points.length - 1].period)}</span>
      </figcaption>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-slate-600">Show as a table</summary>
        <div className="mt-2 max-h-64 overflow-auto">
          <table className="w-full text-left">
            <thead>
              <tr className="text-slate-500">
                <th className="font-medium">Period starting</th>
                <th className="text-right font-medium">Revenue</th>
                <th className="text-right font-medium">Units</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {points.map((point) => (
                <tr key={point.period} className="border-t border-slate-100">
                  <td>{formatDay(point.period)}</td>
                  <td className="text-right">{formatMoney(point.revenue)}</td>
                  <td className="text-right">{formatNumber(point.units)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  )
}
