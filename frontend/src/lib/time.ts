/**
 * Delivery windows are absolute instants on the server, but people enter and read
 * them in the *workspace's* time zone (e.g. Asia/Manila), whatever their laptop says.
 */

function parts(instant: Date, timeZone: string): Record<string, number> {
  const fmt = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
  const out: Record<string, number> = {}
  for (const p of fmt.formatToParts(instant)) {
    if (p.type !== 'literal') out[p.type] = Number(p.value)
  }
  return out
}

/** Offset of `timeZone` from UTC at `instant`, in minutes (Manila: +480). */
function offsetMinutes(instant: Date, timeZone: string): number {
  const p = parts(instant, timeZone)
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second)
  return Math.round((asUtc - instant.getTime()) / 60_000)
}

function formatOffset(minutes: number): string {
  const sign = minutes >= 0 ? '+' : '-'
  const abs = Math.abs(minutes)
  return `${sign}${String(Math.floor(abs / 60)).padStart(2, '0')}:${String(abs % 60).padStart(2, '0')}`
}

/** "2026-12-02T09:00" (a datetime-local value) in `timeZone` → "2026-12-02T09:00:00+08:00". */
export function zonedLocalToIso(local: string, timeZone: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(local)
  if (!m) return null
  const [, y, mo, d, h, mi] = m.map(Number)
  const guess = Date.UTC(y, mo - 1, d, h, mi)
  // Two passes settle the offset even across a DST change.
  let offset = offsetMinutes(new Date(guess), timeZone)
  offset = offsetMinutes(new Date(guess - offset * 60_000), timeZone)
  return `${local.slice(0, 16)}:00${formatOffset(offset)}`
}

/** ISO instant → datetime-local value as seen in `timeZone`. */
export function isoToZonedLocal(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return ''
  const p = parts(new Date(iso), timeZone)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`
}

const dayFmt = (timeZone: string) =>
  new Intl.DateTimeFormat('en-US', { timeZone, month: 'short', day: 'numeric' })
const timeFmt = (timeZone: string) =>
  new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

/** "Dec 2, 09:00–12:00" in the workspace zone. */
export function formatWindow(start: string | null, end: string | null, timeZone: string): string {
  if (!start && !end) return 'Any time'
  const day = dayFmt(timeZone)
  const time = timeFmt(timeZone)
  if (start && end) {
    const s = new Date(start)
    const e = new Date(end)
    const sameDay = day.format(s) === day.format(e)
    return sameDay
      ? `${day.format(s)}, ${time.format(s)}–${time.format(e)}`
      : `${day.format(s)} ${time.format(s)} – ${day.format(e)} ${time.format(e)}`
  }
  const only = new Date((start ?? end) as string)
  return `${start ? 'From' : 'By'} ${day.format(only)}, ${time.format(only)}`
}
