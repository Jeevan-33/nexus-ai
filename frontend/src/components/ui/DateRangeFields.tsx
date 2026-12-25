import type { Period } from '../../api/endpoints'
import { TextField } from './TextField'

export function DateRangeFields({
  value,
  onChange,
}: {
  value: Period
  onChange: (next: Period) => void
}) {
  return (
    <>
      <TextField
        label="From"
        type="date"
        min="2000-01-01"
        max="2100-12-31"
        value={value.from ?? ''}
        onChange={(event) => onChange({ ...value, from: event.target.value })}
      />
      <TextField
        label="To"
        type="date"
        min="2000-01-01"
        max="2100-12-31"
        value={value.to ?? ''}
        onChange={(event) => onChange({ ...value, to: event.target.value })}
      />
    </>
  )
}
