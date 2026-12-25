import { useState, type FormEvent } from 'react'

import { reportApi, type Period } from '../api/endpoints'
import { useAuth } from '../auth/useAuth'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { DateRangeFields } from '../components/ui/DateRangeFields'
import { PageHeader } from '../components/ui/PageHeader'
import { messageFor } from '../lib/errors'

const REPORTS = [
  ['full', 'Full report (Excel)'],
  ['sales_by_day', 'Sales by day'],
  ['sales_by_product', 'Sales by product'],
  ['sales_by_category', 'Sales by category'],
  ['inventory_status', 'Inventory status'],
]

function save(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

function ExportForm() {
  const [report, setReport] = useState('full')
  const [format, setFormat] = useState<'csv' | 'xlsx'>('xlsx')
  const [period, setPeriod] = useState<Period>({})
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  // The full report has several tables, which CSV cannot hold
  const chosen = report === 'full' ? 'xlsx' : format

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setProblem(null)
    try {
      const file = await reportApi.download(report, chosen, period)
      save(file.blob, file.filename)
    } catch (error) {
      setProblem(messageFor(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="Download a report">
      <form onSubmit={(event) => void submit(event)} className="space-y-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm font-medium text-slate-800">
            Report
            <select
              value={report}
              onChange={(event) => setReport(event.target.value)}
              className="mt-1 block min-h-10 rounded-lg border border-slate-300 bg-white px-3"
            >
              {REPORTS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm font-medium text-slate-800">
            Format
            <select
              value={chosen}
              disabled={report === 'full'}
              onChange={(event) => setFormat(event.target.value as 'csv' | 'xlsx')}
              className="mt-1 block min-h-10 rounded-lg border border-slate-300 bg-white px-3"
            >
              <option value="xlsx">Excel</option>
              <option value="csv">CSV</option>
            </select>
          </label>
          <DateRangeFields value={period} onChange={setPeriod} />
        </div>
        <Button type="submit" loading={busy}>
          Download
        </Button>
        {problem && <Alert>{problem}</Alert>}
      </form>
    </Card>
  )
}

export function ReportsPage() {
  const { user } = useAuth()
  return (
    <>
      <PageHeader title="Reports" description="Export your sales and stock figures." />
      {user?.role === 'viewer' ? (
        <Alert tone="info">Your role can view analytics but not export reports.</Alert>
      ) : (
        <ExportForm />
      )}
    </>
  )
}
