import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { fetchSelfTestResults } from '../api'
import { useT } from '../i18n/LanguageContext'
import { errorText } from '../rateLimit'
import { verdict } from '../selftest/results'
import { shareCard } from '../selftest/card'
import NicknameForm from '../components/NicknameForm'

function Stat({ label, value, hint }) {
  return (
    <div className="rounded-xl bg-card border border-[#2a2a38] p-4">
      <div className="text-xs font-medium text-gray-400">{label}</div>
      <div className="text-2xl md:text-3xl font-bold mt-1">{value}</div>
      {hint && <div className="text-xs text-gray-500 mt-1">{hint}</div>}
    </div>
  )
}

export default function SelfTestResults() {
  const t = useT()
  const { sessionId } = useParams()
  const [results, setResults] = useState(null)
  const [error, setError] = useState(null)
  const [sharing, setSharing] = useState(false)

  useEffect(() => {
    let cancelled = false
    const load = (attempt = 0) =>
      fetchSelfTestResults(sessionId)
        .then(({ data }) => !cancelled && setResults(data))
        .catch((e) => {
          if (e?.response?.status === 409 && attempt < 5) setTimeout(() => load(attempt + 1), 1500)
          else if (!cancelled) setError(errorText(t, e, 'selftest.error'))
        })
    load()
    return () => {
      cancelled = true
    }
  }, [sessionId, t])

  if (error) return <p className="p-8 text-danger">{error}</p>
  if (!results) return <p className="p-8 text-gray-400">{t('selftest.loadingResults')}</p>

  const o = results.overall
  const share = async () => {
    setSharing(true)
    try {
      await shareCard(results, t)
    } finally {
      setSharing(false)
    }
  }

  return (
    <div className="min-h-screen px-4 py-8 md:px-8">
      <div className="max-w-3xl mx-auto">
        <h1 className="text-3xl font-bold mb-6">{t('selftest.results.title')}</h1>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-8">
          <Stat label={t('selftest.results.score')} value={o.score} hint={t('selftest.results.scoreHint')} />
          <Stat label={t('selftest.results.tauH')} value={o.tau_h ?? '–'} hint={t('selftest.results.tauHHint')} />
          <Stat
            label={t('selftest.results.accuracy')}
            value={o.accuracy == null ? '–' : `${Math.round(o.accuracy * 100)}%`}
            hint={`${o.passed}/${o.trials}`}
          />
          <Stat
            label={t('selftest.results.percentile')}
            value={o.percentile == null ? '–' : `${Math.round(o.percentile)}`}
            hint={
              o.percentile == null
                ? t('selftest.results.percentileNone', { n: o.peers, min: results.min_peers })
                : t('selftest.results.percentileValue', { p: Math.round(o.percentile) })
            }
          />
        </div>

        {results.plausible === false && (
          <p className="mb-6 rounded-xl border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
            {t('selftest.results.notRanked')}
          </p>
        )}

        <h2 className="text-lg font-semibold mb-3">{t('selftest.results.perFamily')}</h2>
        <div className="overflow-x-auto rounded-xl border border-[#2a2a38] mb-3">
          <table className="w-full text-sm" data-testid="selftest-table">
            <thead className="bg-card text-gray-400 text-start">
              <tr>
                <th className="px-3 py-2">{t('selftest.results.family')}</th>
                <th className="px-3 py-2">{t('selftest.results.accuracy')}</th>
                <th className="px-3 py-2 hidden sm:table-cell">{t('selftest.results.level')}</th>
                <th className="px-3 py-2">{t('selftest.results.time')}</th>
                <th className="px-3 py-2">{t('selftest.results.you')}</th>
                <th className="px-3 py-2">{t('selftest.results.ai')}</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {results.families.map((f) => {
                const v = verdict(f)
                return (
                  <tr key={f.family} className="border-t border-[#2a2a38]">
                    <td className="px-3 py-2">{t(`tasks.families.${f.family}`)}</td>
                    <td className="px-3 py-2">
                      {f.accuracy == null ? '–' : `${Math.round(f.accuracy * 100)}%`}
                      <span className="text-gray-500"> ({f.passed}/{f.trials})</span>
                    </td>
                    <td className="px-3 py-2 hidden sm:table-cell">{f.max_difficulty ?? '–'}</td>
                    <td className="px-3 py-2">{f.mean_pass_latency == null ? '–' : `${f.mean_pass_latency.toFixed(2)} s`}</td>
                    <td className="px-3 py-2 font-semibold">{f.tau_h ?? '–'}</td>
                    <td className="px-3 py-2" title={f.ai?.model ?? ''}>
                      {f.ai ? (
                        f.ai.tau_h
                      ) : (
                        <span className="text-gray-500">
                          <span className="sm:hidden">–</span>
                          <span className="hidden sm:inline">{t('selftest.results.aiNone')}</span>
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      {v && (
                        <span
                          className={`text-xs font-semibold px-2 py-1 rounded ${
                            v === 'human' ? 'bg-accent/15 text-accent' : v === 'ai' ? 'bg-danger/15 text-danger' : 'bg-gray-700'
                          }`}
                        >
                          {t(`selftest.results.verdict${v === 'human' ? 'Human' : v === 'ai' ? 'Ai' : 'Tie'}`)}
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-gray-500 mb-8">{t('selftest.results.note')}</p>

        {results.plausible !== false && <NicknameForm sessionId={sessionId} initial={results.nickname ?? null} />}

        <div className="flex flex-col sm:flex-row gap-3">
          <button
            type="button"
            onClick={share}
            disabled={sharing}
            className="px-6 py-3 rounded-xl bg-accent text-background font-semibold"
          >
            {typeof navigator !== 'undefined' && navigator.share ? t('selftest.results.share') : t('selftest.results.download')}
          </button>
          <Link to="/test" className="px-6 py-3 rounded-xl border border-[#2a2a38] text-center">
            {t('selftest.results.again')}
          </Link>
          <Link to="/leaderboard" className="px-6 py-3 rounded-xl border border-[#2a2a38] text-center">
            {t('leaderboard.view')}
          </Link>
        </div>
      </div>
    </div>
  )
}
