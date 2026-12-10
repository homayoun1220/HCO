import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ChallengeErrorBoundary from '../components/ChallengeErrorBoundary'
import { taskFor } from '../components/tasks/registry'
import { StaticLanguageProvider, useT } from '../i18n/LanguageContext'
import { A11yProvider } from '../A11yContext'
import { widgetAnswer, widgetChallenge, widgetConfig } from '../api'
import { errorText } from '../rateLimit'
import {
  actualParentOrigin,
  makeMessage,
  parentMatches,
  parseEmbedParams,
  resultKey,
} from '../embedProtocol'

// The embeddable widget, shown inside an iframe by public/widget/v1.js.
// Runs challenges for one identity until it is active in the current window,
// then posts the signed attestation to the embedding page (and only to its
// origin).
export default function Embed() {
  const params = useMemo(() => parseEmbedParams(window.location.search), [])
  return (
    <StaticLanguageProvider lang={params.lang}>
      {/* Follows the device's reduced-motion setting; never stored. */}
      <A11yProvider persist={false}>
        <EmbedWidget params={params} />
      </A11yProvider>
    </StaticLanguageProvider>
  )
}

function widgetSession() {
  const KEY = 'hco_widget_session'
  try {
    let id = sessionStorage.getItem(KEY)
    if (!id) {
      id = crypto.randomUUID()
      sessionStorage.setItem(KEY, id)
    }
    return id
  } catch {
    return crypto.randomUUID()
  }
}

function EmbedWidget({ params }) {
  const t = useT()
  const [phase, setPhase] = useState('idle') // idle | loading | solving | checking | result | done | blocked | badsite
  const [challenge, setChallenge] = useState(null)
  const [result, setResult] = useState(null)
  const [message, setMessage] = useState('')
  const rootRef = useRef(null)
  const taskRef = useRef(null)
  const [families, setFamilies] = useState([])
  const [textOnly, setTextOnly] = useState(false)
  const session = useMemo(widgetSession, [])
  const textAvailable = families.includes('reasoning') && (!params.family || params.family === 'reasoning')

  const framedByClaimedOrigin = useMemo(
    () => parentMatches(params.origin, actualParentOrigin(window.location, document.referrer)),
    [params.origin],
  )
  const ok = params.errors.length === 0 && framedByClaimedOrigin

  const post = useCallback(
    (type, payload) => {
      if (!ok || window.parent === window) return
      window.parent.postMessage(makeMessage(params.wid, type, payload), params.origin)
    },
    [ok, params.origin, params.wid],
  )

  // Check the site key and origin once.
  useEffect(() => {
    if (!ok) {
      setPhase('badsite')
      return
    }
    widgetConfig(params.siteKey, params.origin)
      .then(({ data }) => {
        setFamilies(data.families ?? [])
        post('ready')
      })
      .catch(() => setPhase('badsite'))
  }, [ok, params.siteKey, params.origin, post])

  // Tell the parent our height so it can size the iframe.
  useEffect(() => {
    if (!rootRef.current || typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(() => post('resize', { height: Math.ceil(rootRef.current.scrollHeight) }))
    ro.observe(rootRef.current)
    return () => ro.disconnect()
  }, [post])

  const start = useCallback(async (forceText) => {
    const text = forceText === true || textOnly
    if (forceText === true) setTextOnly(true)
    setPhase('loading')
    setMessage('')
    try {
      const { data } = await widgetChallenge(params.siteKey, params.origin, params.identity, session, text ? 'reasoning' : params.family)
      setChallenge(data)
      setPhase('solving')
    } catch (e) {
      const detail = e?.response?.data?.detail || ''
      if (/Channel cap/i.test(detail)) setMessage(t('widget.capped'))
      else if (/Attempt limit/i.test(detail)) setMessage(t('widget.noAttempts'))
      else setMessage(errorText(t, e, 'widget.error'))
      setPhase('blocked')
      post('error', { reason: detail || 'error' })
    }
  }, [params, session, t, post, textOnly])

  const submit = useCallback(
    async (response) => {
      if (phase !== 'solving') return
      setPhase('checking')
      try {
        const { data } = await widgetAnswer(params.siteKey, params.origin, challenge, response)
        setResult(data)
        if (data.attestation) {
          setPhase('done')
          post('success', {
            token: data.attestation.token,
            claims: data.attestation.claims,
            expires_at: data.attestation.expires_at,
          })
        } else if (data.reason === 'channel_cap' || data.window_status?.remaining_attempts === 0) {
          setMessage(t(data.reason === 'channel_cap' ? 'widget.capped' : 'widget.noAttempts'))
          setPhase('blocked')
          post('error', { reason: data.reason })
        } else {
          setPhase('result')
        }
      } catch (e) {
        setMessage(errorText(t, e, 'widget.error'))
        setPhase('result')
        setResult(null)
      }
    },
    [phase, params, challenge, post, t],
  )

  // Ask for the next puzzle automatically after a correct answer short of the quota.
  useEffect(() => {
    if (phase === 'result' && result?.accepted && !result?.attestation) {
      const id = setTimeout(() => start(), 900)
      return () => clearTimeout(id)
    }
    return undefined
  }, [phase, result, start])

  // Keyboard users: focus the new task's first control.
  useEffect(() => {
    if (phase !== 'solving' || !taskRef.current) return
    taskRef.current.querySelector('[role=application], input, button, [role=button]')?.focus({ preventScroll: true })
  }, [phase, challenge?.challenge_id])

  const textButton = textAvailable && !textOnly && (
    <button type="button" onClick={() => start(true)} className="mt-2 text-sm text-gray-300 underline underline-offset-2"
      data-testid="widget-text-puzzle">
      {t('widget.textPuzzle')}
    </button>
  )

  const entry = challenge ? taskFor(challenge.family, challenge.interaction) : null
  const Task = entry?.component

  return (
    <div ref={rootRef} className="bg-background text-white p-4 font-sans" data-testid="hco-embed" data-phase={phase}>
      <div className="flex items-center justify-between mb-3">
        <h1 className="text-base font-semibold">{t('widget.title')}</h1>
        <span className="text-[11px] text-gray-500">{t('widget.poweredBy')}</span>
      </div>

      {phase === 'badsite' && <p className="text-sm text-danger" role="alert">{t('widget.badSite')}</p>}

      {phase === 'idle' && (
        <div>
          <p className="text-sm text-gray-300 mb-3">{t('widget.intro')}</p>
          <button
            type="button"
            onClick={() => start()}
            className="w-full py-3 rounded-xl bg-accent text-background font-semibold"
            data-testid="widget-start"
          >
            {t('widget.start')}
          </button>
          {textButton}
        </div>
      )}

      {phase === 'loading' && <p className="text-sm text-gray-400">{t('widget.loading')}</p>}

      {(phase === 'solving' || phase === 'checking') && challenge && Task && (
        <div>
          <Countdown key={challenge.challenge_id} seconds={challenge.delta_resp} running={phase === 'solving'}
            onExpire={() => submit(entry.timeoutAnswer)} label={t('widget.solve')} unit={t('timer.sec')} />
          <ChallengeErrorBoundary resetKey={challenge.challenge_id}>
            <div dir="ltr" ref={taskRef}>
              <Task challengeData={challenge.challenge} onSubmit={submit} disabled={phase !== 'solving'} />
            </div>
          </ChallengeErrorBoundary>
          {phase === 'checking' && <p className="text-sm text-gray-400 mt-2">{t('widget.checking')}</p>}
        </div>
      )}

      {phase === 'result' && (
        <div role="status">
          <p className="text-sm mb-3">
            {message ||
              t(resultKey(result), {
                passed: result?.window_status?.passed,
                quota: result?.window_status?.quota,
              })}
          </p>
          {!result?.accepted && (
            <button type="button" onClick={() => start()} className="w-full py-2 rounded-xl border border-accent text-accent">
              {t('widget.tryAgain')}
            </button>
          )}
          {!result?.accepted && textButton}
        </div>
      )}

      {phase === 'done' && (
        <p className="text-sm text-accent font-semibold flex items-center gap-2" role="status" data-testid="widget-success">
          <svg aria-hidden="true" viewBox="0 0 20 20" className="w-5 h-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="2.5">
            <path d="M4 10.5l4 4 8-9" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          {t('widget.success')}
        </p>
      )}

      {phase === 'blocked' && <p className="text-sm text-danger" role="alert">{message}</p>}
    </div>
  )
}

function Countdown({ seconds, running, onExpire, label, unit }) {
  const [left, setLeft] = useState(seconds)
  const expired = useRef(false)
  const onExpireRef = useRef(onExpire)
  onExpireRef.current = onExpire

  useEffect(() => {
    if (!running) return undefined
    const t0 = performance.now()
    const id = setInterval(() => {
      const remaining = Math.max(0, seconds - (performance.now() - t0) / 1000)
      setLeft(remaining)
      if (remaining <= 0 && !expired.current) {
        expired.current = true
        clearInterval(id)
        onExpireRef.current?.()
      }
    }, 100)
    return () => clearInterval(id)
  }, [running, seconds])

  return (
    <div className="mb-3">
      <div className="flex justify-between text-xs text-gray-400 mb-1">
        <span>{label}</span>
        <span>
          {Math.ceil(left)} {unit}
        </span>
      </div>
      <div className="h-1.5 rounded bg-[#2a2a38] overflow-hidden">
        <div className="h-full bg-accent transition-[width] duration-100" style={{ width: `${(100 * left) / seconds}%` }} />
      </div>
    </div>
  )
}
