const date = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

export function formatDateTime(iso: string): string {
  const parsed = new Date(iso)
  return Number.isNaN(parsed.getTime()) ? iso : date.format(parsed)
}

const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
const number = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 3 })
const day = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'UTC' })

export const formatMoney = (value: string | number) => rupees.format(Number(value))
export const formatNumber = (value: string | number) => number.format(Number(value))
/** A calendar date such as 2026-03-01, which no time zone may move. */
export const formatDay = (iso: string) => day.format(new Date(`${iso}T00:00:00Z`))
