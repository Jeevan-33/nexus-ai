import { useCallback, useState } from 'react'
import { Link } from 'react-router'

import { analyticsApi, type Period } from '../api/endpoints'
import type { Interval, InventoryItem } from '../api/types'
import { BarList } from '../components/charts/BarList'
import { TrendChart } from '../components/charts/TrendChart'
import { Card } from '../components/ui/Card'
import { DateRangeFields } from '../components/ui/DateRangeFields'
import { PageHeader } from '../components/ui/PageHeader'
import { StatCard } from '../components/ui/StatCard'
import { EmptyState, ErrorState, LoadingState } from '../components/ui/States'
import { useApiResource } from '../hooks/useApiResource'
import { formatDay, formatMoney, formatNumber } from '../lib/format'

const STATUS: Record<InventoryItem['status'], string> = {
  out_of_stock: 'Out of stock',
  low_stock: 'Low stock',
  in_stock: 'In stock',
}

const loadStock = () =>
  Promise.all([analyticsApi.inventorySummary(), analyticsApi.inventoryItems()])

function Sales({ period, interval }: { period: Period; interval: Interval }) {
  const load = useCallback(
    () =>
      Promise.all([
        analyticsApi.summary(period),
        analyticsApi.trend(period, interval),
        analyticsApi.topProducts(period),
        analyticsApi.categories(period),
      ]),
    [period, interval],
  )
  const { state, reload } = useApiResource(load)
  if (state.status === 'loading') return <LoadingState label="Loading sales…" />
  if (state.status === 'error') return <ErrorState error={state.error} onRetry={reload} />
  const [summary, trend, products, categories] = state.data

  if (summary.lines === 0) {
    return (
      <EmptyState title="No sales in this period">
        Change the dates, or <Link to="/upload">upload a sales file</Link>.
      </EmptyState>
    )
  }

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label="Revenue"
          note={
            summary.revenue_change_pct === null
              ? `${formatMoney(summary.average_daily_revenue)} a day on average`
              : `${summary.revenue_change_pct}% against the period before`
          }
        >
          {formatMoney(summary.revenue)}
        </StatCard>
        <StatCard
          label="Units sold"
          note={
            Number(summary.returned_value) > 0
              ? `Net of ${formatMoney(summary.returned_value)} returned`
              : `${formatNumber(summary.products_sold)} products`
          }
        >
          {formatNumber(summary.units)}
        </StatCard>
        <StatCard label="Orders" note={`${formatNumber(summary.lines)} sales lines`}>
          {formatNumber(summary.orders)}
        </StatCard>
      </div>
      <Card title={`Revenue by ${trend.interval}`} className="mt-4">
        <TrendChart points={trend.points} />
      </Card>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title="Top products by revenue">
          <BarList
            items={products.map((p) => ({
              key: p.sku,
              label: p.name,
              value: p.revenue,
              share: p.share_pct,
            }))}
          />
        </Card>
        <Card title="Revenue by category">
          <BarList
            items={categories.map((c) => ({
              key: c.category,
              label: c.category,
              value: c.revenue,
              share: c.share_pct,
            }))}
          />
        </Card>
      </div>
    </>
  )
}

function Stock() {
  const { state, reload } = useApiResource(loadStock)
  if (state.status === 'loading') return <LoadingState label="Loading stock…" />
  if (state.status === 'error') return <ErrorState error={state.error} onRetry={reload} />
  const [summary, items] = state.data
  if (!summary.as_of) return <EmptyState title="No stock counts uploaded yet" />

  return (
    <Card title={`Stock as of ${formatDay(summary.as_of)}`}>
      <p className="mb-3 text-sm text-slate-600">
        {formatMoney(summary.stock_value)} at cost · {summary.out_of_stock} out of stock ·{' '}
        {summary.low_stock} low
        {summary.products_without_cost > 0 &&
          ` · ${summary.products_without_cost} without a cost price, not in the value`}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">The ten most urgent products</caption>
          <thead>
            <tr className="text-slate-500">
              <th className="font-medium">Product</th>
              <th className="font-medium">Status</th>
              <th className="text-right font-medium">On hand</th>
              <th className="text-right font-medium">Days of cover</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {items.map((item) => (
              <tr key={item.sku} className="border-t border-slate-100">
                <td className="py-1">{item.name}</td>
                <td>{STATUS[item.status]}</td>
                <td className="text-right">{formatNumber(item.quantity_on_hand)}</td>
                <td className="text-right">{item.days_of_cover ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

export function AnalyticsPage() {
  const [period, setPeriod] = useState<Period>({})
  const [interval, setInterval] = useState<Interval>('week')

  return (
    <>
      <PageHeader
        title="Business analytics"
        description="See which products earn the money and what is running out."
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <DateRangeFields value={period} onChange={setPeriod} />
        <label className="block text-sm font-medium text-slate-800">
          Group by
          <select
            value={interval}
            onChange={(event) => setInterval(event.target.value as Interval)}
            className="mt-1 block min-h-10 rounded-lg border border-slate-300 bg-white px-3"
          >
            <option value="day">Day</option>
            <option value="week">Week</option>
            <option value="month">Month</option>
          </select>
        </label>
      </div>
      <Sales period={period} interval={interval} />
      <div className="mt-4">
        <Stock />
      </div>
    </>
  )
}
