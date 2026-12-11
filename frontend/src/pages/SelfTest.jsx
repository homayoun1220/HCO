import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { completeSession, fetchFamilies, issueChallenge, startSession, submitChallenge } from '../api'
import Timer from '../components/Timer'
import ChallengeErrorBoundary from '../components/ChallengeErrorBoundary'
import { taskFor } from '../components/tasks/registry'
import { useT } from '../i18n/LanguageContext'
import { errorText, isRateLimited, retryAfterSeconds } from '../rateLimit'
import AccessibilityPanel from '../components/AccessibilityPanel'
import { useA11y } from '../A11yContext'
import { sessionAccessibility } from '../a11yPrefs'

const FEEDBACK_MS = 450

// Public "Test yourself" mode: 3-minute mixed session (no Prolific).
export default function SelfTest() {
  const t = useT()
  const navigate = useNavigate()
  const [phase, setPhase] = useState('intro') // intro | running | finishing
  const [error, setError] = useState(null)
  const [challenge, setChallenge] = useState(null)
  const [running, setRunning] = useState(false)
  const [feedback, setFeedback] = useState(null)
  const [remaining, setRemaining] = useState(180)
  const [limit, setLimit] = useState(180)
  const [solved, setSolved] = useState(0)

  const interactions = useRef({})
  const [families, setFamilies] = useState([])
  const { prefs, systemReducedMotion } = useA11y()
  const taskRef = useRef(null)
  const sessionRef = useRef(null)
  const scheduleRef = useRef([])
  const indexRef = useRef(0)
  const endsAtRef = useRef(0)
  const submittedRef = useRef(false)
  const finishedRef = useRef(false)

  useEffect(() => {
    fetchFamilies()
      .then(({ data }) => {
        interactions.current = Object.fromEntries(data.families.map((f) => [f.name, f.interaction]))
        setFamilies(data.families)
      })
      .catch(() => {})
  }, [])

  // Keyboard users: move focus into each new task (its board, answer field
  // or first option) without scrolling.
  useEffect(() => {
    if (!challenge || !taskRef.current) return
    const target = taskRef.current.querySelector('[role=application], input, button, [role=button]')
    target?.focus({ preventScroll: true })
  }, [challenge?.challenge_id])

  const finish = useCallback(async () => {
    if (finishedRef.current) return
    finishedRef.current = true
    setRunning(false)
    setPhase('finishing')
    try {
      await completeSession(sessionRef.current)
    } catch {
      // results endpoint completes expired sessions itself
    }
    navigate(`/test/results/${sessionRef.current}`, { replace: true })
  }, [navigate])

  const loadNext = useCallback(async () => {
    const i = indexRef.current
    if (performance.now() >= endsAtRef.current || i >= scheduleRef.current.length) {
      finish()
      return
    }
    try {
      const { data } = await issueChallenge(sessionRef.current, scheduleRef.current[i], i)
      indexRef.current = i + 1
      submittedRef.current = false
      setError(null)
      setFeedback(null)
      setChallenge(data)
      setRunning(true)
    } catch (e) {
      if (e?.response?.status === 409) finish()
      else if (isRateLimited(e)) {
        // wait as asked, then continue the run
        setError(errorText(t, e, 'selftest.error'))
        setTimeout(() => loadNext(), retryAfterSeconds(e) * 1000)
      } else setError(t('selftest.error'))
    }
  }, [finish, t])

  const start = async () => {
    setError(null)
    setPhase('starting')
    try {
      const { data } = await startSession('', '', {
        mode: 'self_test',
        accessibility: sessionAccessibility(prefs, systemReducedMotion),
      })
      sessionRef.current = data.session_id
      scheduleRef.current = data.block_order
      endsAtRef.current = performance.now() + data.time_limit_s * 1000
      setRemaining(data.time_limit_s)
      setLimit(data.time_limit_s)
      setPhase('running')
      loadNext()
    } catch (e) {
      setPhase('intro')
      setError(errorText(t, e, 'selftest.error'))
    }
  }

  useEffect(() => {
    if (phase !== 'running') return undefined
    const id = setInterval(() => {
      setRemaining(Math.max(0, Math.ceil((endsAtRef.current - performance.now()) / 1000)))
    }, 250)
    return () => clearInterval(id)
  }, [phase])

  const submit = useCallback(
    async (response) => {
      if (!challenge || submittedRef.current) return
      submittedRef.current = true
      setRunning(false)
      try {
        const { data } = await submitChallenge(sessionRef.current, challenge.challenge_id, response)
        if (data.passed) setSolved((n) => n + 1)
        setFeedback(data.passed ? 'correct' : data.latency_fail ? 'late' : 'wrong')
      } catch {
        setFeedback('wrong')
      }
      setTimeout(loadNext, FEEDBACK_MS)
    },
    [challenge, loadNext],
  )

  if (phase === 'intro' || phase === 'starting') {
    return (
      <div className="min-h-screen px-4 py-10 md:px-8">
        <div className="max-w-2xl mx-auto">
          <h1 className="text-3xl md:text-4xl font-bold mb-2">{t('selftest.title')}</h1>
          <p className="text-gray-400 mb-8">{t('selftest.subtitle')}</p>
          <section className="mb-6">
            <h2 className="text-lg font-semibold mb-2">{t('selftest.howTitle')}</h2>
            <ul className="list-disc ps-5 space-y-1 text-gray-300">
              {t('selftest.how').map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
          <section className="mb-8 rounded-xl border border-[#2a2a38] bg-card/60 p-4" data-testid="selftest-privacy">
            <h2 className="text-lg font-semibold mb-2">{t('selftest.privacyTitle')}</h2>
            <ul className="list-disc ps-5 space-y-1 text-sm text-gray-400">
              {t('selftest.privacy').map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
          <AccessibilityPanel families={families} />
          {error && <p className="text-danger mb-4">{error}</p>}
          <button
            type="button"
            onClick={start}
            disabled={phase === 'starting'}
            className="w-full md:w-auto px-8 py-3 rounded-xl bg-accent text-background font-semibold text-lg"
          >
            {phase === 'starting' ? t('selftest.starting') : t('selftest.start')}
          </button>
          <p className="mt-6">
            <Link to="/leaderboard" className="text-sm text-gray-400 hover:text-accent">
              {t('leaderboard.view')} →
            </Link>
          </p>
        </div>
      </div>
    )
  }

  const family = challenge?.challenge_data?.family
  const task = family ? taskFor(family, interactions.current[family]) : null
  const Task = task?.component
  const mm = Math.floor(remaining / 60)
  const ss = String(remaining % 60).padStart(2, '0')

  return (
    <div className="min-h-screen px-3 py-4 md:px-8 md:py-6">
      <div className="max-w-2xl mx-auto">
        <div className="flex items-center justify-between mb-2 text-sm">
          <span className="text-gray-400">
            {t('selftest.timeLeft')} <span className="font-mono text-white text-lg" data-testid="selftest-clock">{mm}:{ss}</span>
          </span>
          <span className="text-gray-400">
            {t('selftest.solved')} <span className="text-accent font-semibold text-lg">{solved}</span>
          </span>
        </div>
        <div className="h-1.5 rounded bg-[#2a2a38] mb-4 overflow-hidden">
          <div className="h-full bg-accent transition-all" style={{ width: `${(remaining / limit) * 100}%` }} />
        </div>

        {error && <p className="text-danger mb-4">{error}</p>}
        {phase === 'finishing' && <p className="text-center text-gray-300 py-10">{t('selftest.finishing')}</p>}

        {phase === 'running' && challenge && (
          <div className="relative rounded-2xl border border-[#2a2a38] bg-card/40 p-3 md:p-6">
            <div className="flex justify-between items-center mb-2 text-sm text-gray-400">
              <span>
                {t(`tasks.families.${family}`)} · L{challenge.difficulty}
              </span>
              <div className="scale-[0.4] origin-right rtl:origin-left -my-10">
                <Timer
                  key={challenge.challenge_id}
                  deltaResp={challenge.delta_resp}
                  isRunning={running}
                  onExpire={() => task && submit(task.timeoutAnswer)}
                />
              </div>
            </div>
            {Task && (
              <ChallengeErrorBoundary resetKey={challenge.challenge_id}>
                {/* Stimuli keep their physical layout in every language (sequences,
                    left/right shapes); prompts inside set their own direction. */}
                <div dir="ltr" ref={taskRef}>
                  <Task challengeData={challenge.challenge_data} onSubmit={submit} disabled={!running} />
                </div>
              </ChallengeErrorBoundary>
            )}
            {/* Always present, so screen readers announce each result. */}
            <div className="sr-only" aria-live="polite" data-testid="selftest-announce">
              {feedback ? t(`selftest.${feedback}`) : ''}
            </div>
            {feedback && (
              <div
                aria-hidden="true"
                className={`absolute inset-0 rounded-2xl flex items-center justify-center text-3xl font-bold bg-background/70 ${
                  feedback === 'correct' ? 'text-accent' : 'text-danger'
                }`}
              >
                {t(`selftest.${feedback}`)}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
