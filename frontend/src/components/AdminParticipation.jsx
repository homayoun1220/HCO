import { useCallback, useEffect, useState } from 'react'
import { fetchAdminParticipation } from '../adminApi'
import { participationRows } from '../participationFormat'

// Admin: /v1 participation windows. Active identities per window
// (identity-windows held), attempts, cap refusals and channel load.
export default function AdminParticipation({ onUnauthorized }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [count, setCount] = useState(24)
  const [hideEmpty, setHideEmpty] = useState(true)

  const load = useCallback(async () => {
    try {
      setData(await fetchAdminParticipation(count))
      setError('')
    } catch (err) {
      if (err?.response?.status === 401) onUnauthorized?.()
      else setError('Could not load participation data.')
    }
  }, [count, onUnauthorized])

  useEffect(() => {
    load()
    const id = setInterval(load, 30000)
    return () => clearInterval(id)
  }, [load])

  if (error) return <p className="text-danger">{error}</p>
  if (!data) return <p className="text-gray-400">Loading…</p>
  const rows = participationRows(data, { hideEmpty })
  const cfg = data.config

  return (
    <div data-testid="admin-participation">
      <p className="text-xs text-gray-500 mb-4">
        Third-party (/v1) identities only; study sessions are not counted. Window {cfg.window_seconds / 60} min ·
        quota {cfg.quota} passed challenge{cfg.quota === 1 ? '' : 's'} · at most {cfg.max_attempts} attempts per
        identity · channel cap τ = {cfg.channel_cap} identities per solver, session or IP.
      </p>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <Stat label="Identity-windows held" value={data.identity_windows_held} hint={`last ${data.windows.length} windows`} />
        <Stat label="Mean active per window" value={data.mean_active_per_window} />
        <Stat label="Channel-cap refusals" value={data.cap_refusals} />
      </div>

      <div className="flex flex-wrap items-center gap-4 mb-3 text-sm">
        <label className="flex items-center gap-2">
          Windows
          <select
            value={count}
            onChange={(e) => setCount(Number(e.target.value))}
            className="bg-card border border-[#2a2a38] rounded-lg px-2 py-1"
          >
            {[24, 72, 168].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={hideEmpty} onChange={(e) => setHideEmpty(e.target.checked)} />
          Hide empty windows
        </label>
      </div>

      <div className="overflow-x-auto rounded-xl border border-[#2a2a38]">
        <table className="w-full text-sm">
          <thead className="bg-card text-gray-400 text-left">
            <tr>
              <th className="px-3 py-2">Window</th>
              <th className="px-3 py-2">Active</th>
              <th className="px-3 py-2">Identities</th>
              <th className="px-3 py-2">Attempts</th>
              <th className="px-3 py-2">Pass rate</th>
              <th className="px-3 py-2">Late</th>
              <th className="px-3 py-2">Cap refusals</th>
              <th className="px-3 py-2">Channel load</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="border-t border-[#2a2a38]">
                <td className="px-3 py-2 whitespace-nowrap">
                  {r.range}
                  {r.current && <span className="ml-2 text-xs text-accent">current</span>}
                </td>
                <td className="px-3 py-2 font-semibold">{r.active}</td>
                <td className="px-3 py-2">{r.identities}</td>
                <td className="px-3 py-2">{r.attempts}</td>
                <td className="px-3 py-2">{r.passRate == null ? '–' : `${r.passRate}%`}</td>
                <td className="px-3 py-2">{r.late}</td>
                <td className="px-3 py-2">{r.capRefusals}</td>
                <td className="px-3 py-2 text-gray-400">{r.channels}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Stat({ label, value, hint }) {
  return (
    <div className="rounded-2xl border border-[#2a2a38] bg-card p-5">
      <p className="text-sm text-gray-400">{label}</p>
      <p className="text-3xl font-bold mt-1">{value}</p>
      {hint && <p className="text-xs text-gray-500 mt-1">{hint}</p>}
    </div>
  )
}
