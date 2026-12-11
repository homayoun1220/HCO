import axios from 'axios'
import { installRateLimitInterceptor } from './rateLimit'

const API_BASE = import.meta.env.VITE_API_URL || ''

const api = installRateLimitInterceptor(
  axios.create({
    baseURL: API_BASE,
    headers: { 'Content-Type': 'application/json' },
  }),
)

export const startSession = (prolificPid, studyId, opts = {}) =>
  api.post('/api/session/start', {
    prolific_pid: prolificPid,
    study_id: studyId,
    prolific_session_id: opts.prolificSessionId ?? '',
    mode: opts.mode ?? 'standard',
    family: opts.family ?? '',
    ...(opts.accessibility ? { accessibility: opts.accessibility } : {}),
  })

// Signed challenge envelopes ("binding") by challenge id. The server signs
// every issued challenge and requires the envelope back with the answer.
const bindings = new Map()
const MAX_BINDINGS = 200

export const rememberBinding = (data) => {
  if (!data?.challenge_id || !data.binding) return
  bindings.set(data.challenge_id, data.binding)
  if (bindings.size > MAX_BINDINGS) bindings.delete(bindings.keys().next().value)
}

export const bindingFor = (challengeId) => bindings.get(challengeId) ?? null

export const issueChallenge = async (sessionId, family, trialIndex, opts = {}) => {
  const res = await api.post('/api/challenge/issue', {
    session_id: sessionId,
    family,
    trial_index: trialIndex,
    ...(opts.difficulty != null ? { difficulty: opts.difficulty } : {}),
  })
  rememberBinding(res.data)
  return res
}

export const fetchFamilies = () => api.get('/api/families')

export const submitChallenge = (sessionId, challengeId, response) =>
  api.post('/api/challenge/submit', {
    session_id: sessionId,
    challenge_id: challengeId,
    response,
    binding: bindingFor(challengeId),
  })

export const completeSession = (sessionId) =>
  api.post('/api/session/complete', { session_id: sessionId })

export const fetchSolverBaseline = () => api.get('/api/solver-baseline')

export default api

export const fetchSelfTestResults = (sessionId) => api.get(`/api/selftest/results/${encodeURIComponent(sessionId)}`)

export const setSelfTestNickname = (sessionId, nickname) =>
  api.post('/api/selftest/nickname', { session_id: sessionId, nickname })

export const fetchLeaderboard = (day) => api.get('/api/leaderboard', { params: day ? { day } : {} })

// Embed widget (/v1/widget): public site key + embedding page origin.
export const widgetConfig = (siteKey, origin) =>
  api.get('/v1/widget/config', { params: { site_key: siteKey, origin } })

export const widgetChallenge = (siteKey, origin, identity, session, family) =>
  api.post('/v1/widget/challenges', {
    site_key: siteKey,
    origin,
    identity,
    session,
    ...(family ? { family } : {}),
  })

export const widgetAnswer = (siteKey, origin, challenge, response) =>
  api.post(`/v1/widget/challenges/${challenge.challenge_id}/answer`, {
    site_key: siteKey,
    origin,
    response,
    binding: challenge.binding,
  })
