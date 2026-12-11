import { useEffect, useState } from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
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
import Home from './pages/Home'
import Developers from './pages/Developers'
import WidgetDemo from './pages/WidgetDemo'
import RateLimitBanner from './components/RateLimitBanner'
import PublicLayout from './components/PublicLayout'
import { STUDY_ENTRY } from './site/routes'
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
        <Route path="/" element={<PublicPage><Home /></PublicPage>} />
        {/* Research study entry (language choice, then /welcome). */}
        <Route path={STUDY_ENTRY} element={<Language />} />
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
        <Route path="/developers" element={<PublicPage><Developers /></PublicPage>} />
        <Route path="/widget-demo" element={<PublicPage><WidgetDemo /></PublicPage>} />
        <Route path="*" element={<ToHome />} />
      </Routes>
    </div>
  )
}

// Public website pages: English or Spanish (chosen apart from the study's
// language), shared navigation and footer.
function PublicPage({ children }) {
  return <PublicLayout>{children}</PublicLayout>
}

// Unknown paths go to the home page, keeping the query string (so a Prolific
// link with a stray path still reaches the study entry).
function ToHome() {
  const { search } = useLocation()
  return <Navigate to={{ pathname: '/', search }} replace />
}
