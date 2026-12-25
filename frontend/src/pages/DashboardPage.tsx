import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { checkHealth } from '../api/health'
import { analyticsApi, organizationApi } from '../api/endpoints'
import { useAuth } from '../auth/useAuth'
import { TrendChart } from '../components/charts/TrendChart'
import { Badge } from '../components/ui/Badge'
import { Card } from '../components/ui/Card'
import { PageHeader } from '../components/ui/PageHeader'
import { StatCard } from '../components/ui/StatCard'
import { ErrorState, LoadingState } from '../components/ui/States'
import { useApiResource } from '../hooks/useApiResource'
import type { BackendStatus } from '../types/health'

// Stable functions, so useApiResource does not fetch again on every render
const loadOrganization = () => organizationApi.get()
const loadSuppliers = () => organizationApi.suppliers()
const loadTrend = () => analyticsApi.trend({}, 'week')

function SalesTrend() {
  const { state, reload } = useApiResource(loadTrend)
  if (state.status === 'loading') return <LoadingState label="Loading sales…" />
  if (state.status === 'error') return <ErrorState error={state.error} onRetry={reload} />
  if (state.data.points.length === 0) {
    return (
      <div className="grid h-56 place-items-center rounded-lg border border-dashed border-slate-300 px-4 text-center text-sm text-slate-600">
        The chart appears once sales data is uploaded. Nothing is shown until then, so you never see
        invented numbers.
      </div>
    )
  }
  return <TrendChart points={state.data.points} />
}

const STATUS_TEXT: Record<BackendStatus, string> = {
  checking: 'Checking…',
  online: 'Online',
  offline: 'Unavailable',
}

function useServerStatus(): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>('checking')
  useEffect(() => {
    let active = true
    checkHealth().then(
      () => active && setStatus('online'),
      () => active && setStatus('offline'),
    )
    return () => {
      active = false
    }
  }, [])
  return status
}

export function DashboardPage() {
  const { user } = useAuth()
  const organization = useApiResource(loadOrganization)
  const suppliers = useApiResource(loadSuppliers)
  const server = useServerStatus()

  if (organization.state.status === 'loading')
    return <LoadingState label="Loading your dashboard…" />
  if (organization.state.status === 'error') {
    return <ErrorState error={organization.state.error} onRetry={organization.reload} />
  }
  const org = organization.state.data

  return (
    <>
      <PageHeader
        title={org.name}
        description={`Signed in as ${user?.email}. Here is what is available today.`}
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Your role">
          <span className="capitalize">{user?.role}</span>
        </StatCard>
        <StatCard label="Suppliers" note="Suppliers recorded for this organization">
          {suppliers.state.status === 'ready' ? suppliers.state.data.length : '—'}
        </StatCard>
        <StatCard label="Currency" note={`${org.country} · ${org.timezone}`}>
          {org.currency}
        </StatCard>
        <StatCard label="Server">
          <span
            className={
              server === 'online'
                ? 'text-emerald-700'
                : server === 'offline'
                  ? 'text-red-700'
                  : 'text-slate-500'
            }
          >
            {STATUS_TEXT[server]}
          </span>
        </StatCard>
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <Card title="Revenue by week" className="lg:col-span-2">
          <SalesTrend />
        </Card>

        <Card title="Get started">
          <ul className="space-y-3 text-sm">
            <li>
              <Link to="/upload" className="text-brand-700 font-medium hover:underline">
                Upload sales and stock files
              </Link>
            </li>
            <li>
              <Link to="/reports" className="text-brand-700 font-medium hover:underline">
                Export reports
              </Link>
            </li>
            <li className="flex items-start justify-between gap-2">
              <span>Ask the AI assistant</span>
              <Badge tone="soon">Soon</Badge>
            </li>
            <li className="flex items-start justify-between gap-2">
              <Link to="/settings" className="font-medium text-brand-700 hover:underline">
                Review account settings
              </Link>
              <Badge tone="brand">Available</Badge>
            </li>
          </ul>
        </Card>
      </div>
    </>
  )
}
