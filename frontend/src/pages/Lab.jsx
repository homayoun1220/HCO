import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchFamilies, issueChallenge, startSession, submitChallenge } from '../api'
import Timer from '../components/Timer'
import ChallengeErrorBoundary from '../components/ChallengeErrorBoundary'
import { taskFor } from '../components/tasks/registry'
import { useT } from '../i18n/LanguageContext'
import { errorText } from '../rateLimit'

// Developer playground: play any self-test family at a chosen difficulty.
// Uses a 'lab' session, which the backend keeps out of study exports/stats.
export default function Lab() {
  const t = useT()
  const [families, setFamilies] = useState([])
  const [family, setFamily] = useState('')
  const [difficulty, setDifficulty] = useState('auto')
  const [challenge, setChallenge] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [running, setRunning] = useState(false)
  const sessionRef = useRef(null)
  const indexRef = useRef(0)
  const submittedRef = useRef(false)

  useEffect(() => {
    fetchFamilies()
      .then(({ data }) => {
        const labFamilies = data.families.filter((f) => f.modes.includes('lab'))
        setFamilies(labFamilies)
        if (labFamilies.length) setFamily(labFamilies[0].name)
      })
      .catch((e) => setError(errorText(t, e, 'lab.error')))
  }, [t])

  const meta = families.find((f) => f.name === family)

  const load = useCallback(async () => {
    setError(null)
    setResult(null)
    setChallenge(null)
    try {
      if (!sessionRef.current) {
        const { data } = await startSession('', '', { mode: 'lab' })
        sessionRef.current = data.session_id
      }
      const { data } = await issueChallenge(sessionRef.current, family, indexRef.current++, { difficulty: difficulty === 'auto' ? null : difficulty })
      submittedRef.current = false
      setChallenge(data)
      setRunning(true)
    } catch (e) {
      setError(errorText(t, e, 'lab.error'))
    }
  }, [family, difficulty, t])

  const submit = useCallback(
    async (response) => {
      if (!challenge || submittedRef.current) return
      submittedRef.current = true
      setRunning(false)
      try {
        const { data } = await submitChallenge(sessionRef.current, challenge.challenge_id, response)
        setResult(data)
      } catch (e) {
        setError(errorText(t, e, 'lab.error'))
      }
    },
    [challenge, t],
  )

  const task = challenge ? taskFor(challenge.challenge_data.family, meta?.interaction) : null
  const Task = task?.component

  return (
    <div className="min-h-screen px-4 py-8 md:px-8">
      <div className="max-w-3xl mx-auto">
        <h1 className="text-2xl md:text-3xl font-bold mb-2">{t('lab.title')}</h1>
        <p className="text-gray-400 mb-6">{t('lab.subtitle')}</p>

        <div className="flex flex-wrap gap-3 items-end mb-6">
          <label className="flex flex-col text-xs text-gray-400 gap-1">
            {t('lab.family')}
            <select
              value={family}
              onChange={(e) => setFamily(e.target.value)}
              className="bg-card border border-[#2a2a38] rounded-lg px-3 py-2 text-white text-sm"
            >
              {families.map((f) => (
                <option key={f.name} value={f.name}>
                  {t(`tasks.families.${f.name}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col text-xs text-gray-400 gap-1">
            {t('lab.difficulty')}
            <select
              value={difficulty}
              onChange={(e) => setDifficulty(e.target.value === 'auto' ? 'auto' : Number(e.target.value))}
              className="bg-card border border-[#2a2a38] rounded-lg px-3 py-2 text-white text-sm"
            >
              <option value="auto">{t('lab.auto')}</option>
              {Array.from({ length: (meta?.max_difficulty ?? 1) - (meta?.min_difficulty ?? 1) + 1 }, (_, i) => (meta?.min_difficulty ?? 1) + i).map(
                (d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ),
              )}
            </select>
          </label>
          <button
            type="button"
            onClick={load}
            disabled={!family}
            className="px-5 py-2 rounded-lg bg-accent text-background font-semibold"
          >
            {t('lab.start')}
          </button>
        </div>

        {error && <p className="text-danger text-sm mb-4">{error}</p>}

        {challenge && (
          <div className="rounded-2xl border border-[#2a2a38] bg-card/40 p-4 md:p-6">
            <div className="flex justify-between items-center mb-4 text-sm text-gray-400">
              <span>
                {t(`tasks.families.${challenge.challenge_data.family}`)} · {t('lab.difficulty')} {challenge.difficulty}
                {challenge.difficulty_source === 'staircase' ? ` (${t('lab.adaptive')})` : ''}
              </span>
              <div className="scale-50 origin-right -my-8">
                <Timer
                  deltaResp={challenge.delta_resp}
                  isRunning={running}
                  onExpire={() => task && submit(task.timeoutAnswer)}
                />
              </div>
            </div>
            {Task && (
              <ChallengeErrorBoundary>
                <Task challengeData={challenge.challenge_data} onSubmit={submit} disabled={!running} />
              </ChallengeErrorBoundary>
            )}
            {result && (
              <p className={`mt-6 text-center font-semibold ${result.passed ? 'text-accent' : 'text-danger'}`}>
                {result.passed ? t('lab.correct') : result.latency_fail ? t('lab.late') : t('lab.wrong')} ·{' '}
                {t('lab.latency', { s: result.latency.toFixed(2) })}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
