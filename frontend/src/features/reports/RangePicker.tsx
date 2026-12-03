import { useState } from 'react'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { MAX_DAYS, type Range, shiftDate, spanDays } from './api'

const presets = [
  { label: 'Last 7 days', days: 7 },
  { label: 'Last 30 days', days: 30 },
  { label: 'Last 90 days', days: 90 },
] as const

const selectClass =
  'border-input bg-background focus-visible:ring-ring h-9 rounded-md border px-3 text-sm shadow-xs focus-visible:ring-2 focus-visible:outline-none'

/** Period presets plus a custom from/to; only a valid range is reported upward. */
export function RangePicker({ today, onChange }: { today: string; onChange: (range: Range) => void }) {
  const [preset, setPreset] = useState<string>(presets[0].label)
  const [custom, setCustom] = useState<Range>({ from: shiftDate(today, -6), to: today })
  const days = spanDays(custom)
  const error = !(days >= 1)
    ? 'Pick a start on or before the end.'
    : days > MAX_DAYS
      ? `Pick up to ${MAX_DAYS} days.`
      : null

  function choose(label: string) {
    setPreset(label)
    const found = presets.find((p) => p.label === label)
    if (found) onChange({ from: shiftDate(today, -(found.days - 1)), to: today })
    else if (!error) onChange(custom)
  }

  function edit(next: Range) {
    setCustom(next)
    const n = spanDays(next)
    if (n >= 1 && n <= MAX_DAYS) onChange(next)
  }

  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="grid gap-1.5">
        <Label htmlFor="report-period">Period</Label>
        <select id="report-period" className={selectClass} value={preset} onChange={(e) => choose(e.target.value)}>
          {presets.map((p) => (
            <option key={p.label}>{p.label}</option>
          ))}
          <option>Custom</option>
        </select>
      </div>
      {preset === 'Custom' && (
        <>
          <div className="grid gap-1.5">
            <Label htmlFor="report-from">From</Label>
            <Input
              id="report-from"
              type="date"
              className="h-9 w-40"
              value={custom.from}
              max={today}
              aria-invalid={error !== null}
              onChange={(e) => edit({ ...custom, from: e.target.value })}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="report-to">To</Label>
            <Input
              id="report-to"
              type="date"
              className="h-9 w-40"
              value={custom.to}
              aria-invalid={error !== null}
              onChange={(e) => edit({ ...custom, to: e.target.value })}
            />
          </div>
          {error && (
            <p role="alert" className="text-destructive pb-2 text-sm font-medium">
              {error}
            </p>
          )}
        </>
      )}
    </div>
  )
}
