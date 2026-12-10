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
    mode: opts.mode ?? 'standard',
    family: opts.family ?? '',
  })

export const issueChallenge = (sessionId, family, trialIndex, opts = {}) =>
  api.post('/api/challenge/issue', {
    session_id: sessionId,
    family,
    trial_index: trialIndex,
    ...(opts.difficulty != null ? { difficulty: opts.difficulty } : {}),
  })

export const fetchFamilies = () => api.get('/api/families')

export const submitChallenge = (sessionId, challengeId, response) =>
  api.post('/api/challenge/submit', {
    session_id: sessionId,
    challenge_id: challengeId,
    response,
  })

export const completeSession = (sessionId) =>
  api.post('/api/session/complete', { session_id: sessionId })

export const fetchSolverBaseline = () => api.get('/api/solver-baseline')

export default api

export const fetchSelfTestResults = (sessionId) => api.get(`/api/selftest/results/${encodeURIComponent(sessionId)}`)

export const setSelfTestNickname = (sessionId, nickname) =>
  api.post('/api/selftest/nickname', { session_id: sessionId, nickname })

export const fetchLeaderboard = (day) => api.get('/api/leaderboard', { params: day ? { day } : {} })
