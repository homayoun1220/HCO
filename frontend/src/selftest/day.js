// UTC calendar-day helpers for the daily leaderboard.
export function shiftDay(day, delta) {
  const d = new Date(`${day}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + delta)
  return d.toISOString().slice(0, 10)
}

export const todayUtc = () => new Date().toISOString().slice(0, 10)
