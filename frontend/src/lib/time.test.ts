import { describe, expect, it } from 'vitest'
import { formatWindow, isoToZonedLocal, zonedLocalToIso } from './time'

describe('workspace time zone conversion', () => {
  it('turns a local time in Manila into an ISO string with +08:00', () => {
    expect(zonedLocalToIso('2026-12-02T09:00', 'Asia/Manila')).toBe('2026-12-02T09:00:00+08:00')
  })

  it('handles zones behind UTC', () => {
    expect(zonedLocalToIso('2026-12-02T09:00', 'America/New_York')).toBe('2026-12-02T09:00:00-05:00')
  })

  it('round-trips an ISO instant back to the local input value', () => {
    expect(isoToZonedLocal('2026-12-02T01:00:00Z', 'Asia/Manila')).toBe('2026-12-02T09:00')
  })

  it('returns empty for empty input', () => {
    expect(zonedLocalToIso('', 'Asia/Manila')).toBeNull()
    expect(isoToZonedLocal(null, 'Asia/Manila')).toBe('')
  })

  it('formats a same-day window compactly', () => {
    expect(formatWindow('2026-12-02T01:00:00Z', '2026-12-02T04:00:00Z', 'Asia/Manila')).toBe(
      'Dec 2, 09:00–12:00',
    )
    expect(formatWindow(null, null, 'Asia/Manila')).toBe('Any time')
  })
})
