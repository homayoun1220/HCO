import { useEffect, useState } from 'react'
import { Routes, Route } from 'react-router-dom'
import Language from './pages/Language'
import Welcome from './pages/Welcome'
import Consent from './pages/Consent'
import Guide from './pages/Guide'
import Practice from './pages/Practice'
import SpeedTrial from './pages/SpeedTrial'
import Study from './pages/Study'
import Debrief from './pages/Debrief'
import Admin from './pages/Admin'
import Lab from './pages/Lab'
import SelfTest from './pages/SelfTest'
import SelfTestResults from './pages/SelfTestResults'
import Leaderboard from './pages/Leaderboard'
import Embed from './pages/Embed'
import RateLimitBanner from './components/RateLimitBanner'
import PublicLanguageSwitcher from './components/PublicLanguageSwitcher'
import { PublicLanguageProvider } from './i18n/LanguageContext'
import { A11yProvider } from './A11yContext'
import { loadSession } from './sessionStorage'

export default function App() {
  const [sessionId, setSessionId] = useState(null)
  const [participantId, setParticipantId] = useState(null)
  const [blockOrder, setBlockOrder] = useState([])
  const [prolificPid, setProlificPid] = useState('')
  const [studyId, setStudyId] = useState('')
  const [score, setScore] = useState(null)
  const [completionCode, setCompletionCode] = useState(null)

  useEffect(() => {
    const stored = loadSession()
    if (stored?.session_id) {
      setSessionId(stored.session_id)
      setParticipantId(stored.participant_id ?? null)
      setBlockOrder(stored.block_order ?? [])
    }
  }, [])

  return (
    <div className="min-h-screen bg-background text-white font-sans">
      <RateLimitBanner />
      <Routes>
        <Route path="/" element={<Language />} />
        <Route path="/welcome" element={<Welcome setProlificPid={setProlificPid} setStudyId={setStudyId} />} />
        <Route path="/consent" element={<Consent />} />
        <Route path="/guide" element={<Guide />} />
        <Route path="/practice" element={<Practice />} />
        <Route path="/speed-trial" element={<SpeedTrial />} />
        <Route
          path="/study"
          element={
            <Study
              sessionId={sessionId}
              setSessionId={setSessionId}
              participantId={participantId}
              setParticipantId={setParticipantId}
              blockOrder={blockOrder}
              setBlockOrder={setBlockOrder}
              prolificPid={prolificPid}
              studyId={studyId}
              setScore={setScore}
              setCompletionCode={setCompletionCode}
            />
          }
        />
        <Route
          path="/debrief"
          element={
            <Debrief
              sessionId={sessionId}
              score={score}
              setScore={setScore}
              completionCode={completionCode}
              setCompletionCode={setCompletionCode}
              setSessionId={setSessionId}
              setParticipantId={setParticipantId}
              setBlockOrder={setBlockOrder}
            />
          }
        />
        <Route path="/admin" element={<Admin />} />
        <Route path="/lab" element={<Lab />} />
        <Route path="/embed" element={<Embed />} />
        <Route path="/test" element={<PublicPage><SelfTest /></PublicPage>} />
        <Route path="/test/results/:sessionId" element={<PublicPage><SelfTestResults /></PublicPage>} />
        <Route path="/leaderboard" element={<PublicPage><Leaderboard /></PublicPage>} />
        <Route path="*" element={<Language />} />
      </Routes>
    </div>
  )
}

// Public self-test pages: English, Spanish or Persian (RTL), chosen apart
// from the study's language.
function PublicPage({ children }) {
  return (
    <PublicLanguageProvider>
      <A11yProvider>
        <PublicLanguageSwitcher />
        {children}
      </A11yProvider>
    </PublicLanguageProvider>
  )
}
