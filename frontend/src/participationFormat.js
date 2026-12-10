// Formatting for the admin "Participation" tab (GET /api/admin/participation).

const pad = (n) => String(n).padStart(2, '0')

export function formatWindowRange(startSec, endSec) {
  const s = new Date(startSec * 1000)
  const e = new Date(endSec * 1000)
  const day = `${s.getFullYear()}-${pad(s.getMonth() + 1)}-${pad(s.getDate())}`
  return `${day} ${pad(s.getHours())}:${pad(s.getMinutes())}–${pad(e.getHours())}:${pad(e.getMinutes())}`
}

export function channelSummary(load) {
  const kinds = Object.keys(load || {}).sort()
  if (!kinds.length) return '–'
  return kinds
    .map((k) => {
      const l = load[k]
      return `${k}: ${l.channels} ch, max ${l.max_identities}${l.saturated ? `, ${l.saturated} at cap` : ''}`
    })
    .join(' · ')
}

export function participationRows(data, { hideEmpty = false } = {}) {
  if (!data?.windows) return []
  return data.windows
    .filter((w) => !hideEmpty || w.attempts > 0 || w.window === data.current_window)
    .map((w) => ({
      key: w.window,
      window: w.window,
      current: w.window === data.current_window,
      range: formatWindowRange(w.window_start, w.window_end),
      active: w.active_identities,
      identities: w.identities,
      attempts: w.attempts,
      passRate: w.attempts ? Math.round((100 * w.passed) / w.attempts) : null,
      late: w.late,
      capRefusals: w.cap_refusals,
      channels: channelSummary(w.channel_load),
    }))
}
