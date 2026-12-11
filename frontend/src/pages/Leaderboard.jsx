import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { fetchLeaderboard } from '../api'
import { useT } from '../i18n/LanguageContext'
import { errorText } from '../rateLimit'
import { shiftDay, todayUtc } from '../selftest/day'

export default function Leaderboard() {
  const t = useT()
  const [params, setParams] = useSearchParams()
  const day = params.get('day') || todayUtc()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    setData(null)
    setError(null)
    fetchLeaderboard(day)
      .then(({ data: d }) => setData(d))
      .catch((e) => setError(errorText(t, e, 'selftest.error')))
  }, [day, t])

  const go = (delta) => setParams({ day: shiftDay(day, delta) })
  const isToday = day >= todayUtc()

  return (
    <div className="min-h-screen px-4 py-8 md:px-8">
      <div className="max-w-2xl mx-auto">
        <h1 className="text-3xl font-bold mb-2">{t('leaderboard.title')}</h1>
        <p className="text-gray-400 text-sm mb-6">{t('leaderboard.subtitle')}</p>

        <div className="flex items-center justify-between mb-4 text-sm">
          <button type="button" onClick={() => go(-1)} className="text-gray-400 hover:text-white">
            {t('leaderboard.prev')}
          </button>
          <span className="font-mono" data-testid="leaderboard-day">
            {isToday ? `${t('leaderboard.today')} · ${day}` : day}
          </span>
          <button
            type="button"
            onClick={() => go(1)}
            disabled={isToday}
            className="text-gray-400 hover:text-white disabled:opacity-30"
          >
            {t('leaderboard.next')}
          </button>
        </div>

        {error && <p className="text-danger">{error}</p>}
        {data && data.entries.length === 0 && <p className="text-gray-400 py-8 text-center">{t('leaderboard.empty')}</p>}
        {data && data.entries.length > 0 && (
          <div className="overflow-x-auto rounded-xl border border-[#2a2a38]">
            <table className="w-full text-sm" data-testid="leaderboard-table">
              <thead className="bg-card text-gray-400 text-start">
                <tr>
                  <th className="px-3 py-2">{t('leaderboard.rank')}</th>
                  <th className="px-3 py-2">{t('leaderboard.nickname')}</th>
                  <th className="px-3 py-2">{t('leaderboard.score')}</th>
                  <th className="px-3 py-2 hidden sm:table-cell">{t('leaderboard.perMinute')}</th>
                  <th className="px-3 py-2">{t('leaderboard.tauH')}</th>
                  <th className="px-3 py-2">{t('leaderboard.accuracy')}</th>
                </tr>
              </thead>
              <tbody>
                {data.entries.map((e) => (
                  <tr key={e.rank} className="border-t border-[#2a2a38]">
                    <td className={`px-3 py-2 font-semibold ${e.rank <= 3 ? 'text-accent' : 'text-gray-400'}`}>{e.rank}</td>
                    <td className="px-3 py-2 max-w-[9rem] sm:max-w-none truncate" title={e.nickname}>{e.nickname}</td>
                    <td className="px-3 py-2 font-semibold">{e.score}</td>
                    <td className="px-3 py-2 hidden sm:table-cell">{e.passed_per_minute}</td>
                    <td className="px-3 py-2">{e.tau_h ?? '–'}</td>
                    <td className="px-3 py-2">{e.accuracy == null ? '–' : `${Math.round(e.accuracy * 100)}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-8">
          <Link to="/test" className="inline-block px-6 py-3 rounded-xl bg-accent text-background font-semibold">
            {t('leaderboard.play')}
          </Link>
        </div>
      </div>
    </div>
  )
}
