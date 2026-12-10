import { describe, expect, it } from 'vitest'
import { channelSummary, participationRows } from './participationFormat'

const data = {
  current_window: 11,
  windows: [
    { window: 11, window_start: 39600, window_end: 43200, attempts: 0, passed: 0, late: 0, cap_refusals: 0, identities: 0, active_identities: 0, channel_load: {} },
    { window: 10, window_start: 36000, window_end: 39600, attempts: 4, passed: 3, late: 1, cap_refusals: 1, identities: 3, active_identities: 2,
      channel_load: { ip: { channels: 1, max_identities: 2, mean_identities: 2, saturated: 1 } } },
    { window: 9, window_start: 32400, window_end: 36000, attempts: 0, passed: 0, late: 0, cap_refusals: 0, identities: 0, active_identities: 0, channel_load: {} },
  ],
}

describe('participation rows', () => {
  it('maps windows to table rows', () => {
    const rows = participationRows(data)
    expect(rows).toHaveLength(3)
    expect(rows[0].current).toBe(true)
    expect(rows[1]).toMatchObject({ window: 10, active: 2, attempts: 4, passRate: 75, capRefusals: 1 })
    expect(rows[1].channels).toBe('ip: 1 ch, max 2, 1 at cap')
    expect(rows[2].passRate).toBeNull()
  })

  it('can hide empty past windows but keeps the current one', () => {
    expect(participationRows(data, { hideEmpty: true }).map((r) => r.window)).toEqual([11, 10])
  })

  it('handles missing data', () => {
    expect(participationRows(null)).toEqual([])
    expect(channelSummary({})).toBe('–')
  })
})
