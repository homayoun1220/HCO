import { useEffect } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import LanguageSelector from '../components/LanguageSelector'
import { useT } from '../i18n/LanguageContext'
import { captureProlific } from '../prolific'

const LANG_PICKED_KEY = 'hco_lang_picked'

export function markLanguagePicked() {
  sessionStorage.setItem(LANG_PICKED_KEY, '1')
}

export function hasPickedLanguageThisSession() {
  return sessionStorage.getItem(LANG_PICKED_KEY) === '1'
}

/** Page 1 — study entry: full-screen language selection at /study-entry. */
export default function Language() {
  const navigate = useNavigate()
  const { search } = useLocation()
  const t = useT()

  // Keep the Prolific parameters for this tab (they used to be lost here).
  useEffect(() => {
    captureProlific(search)
  }, [search])

  const handleSelect = () => {
    markLanguagePicked()
    // Carry every URL parameter through to the welcome page.
    navigate({ pathname: '/welcome', search }, { replace: true })
  }

  return (
    <div className="fixed inset-0 z-10 flex flex-col bg-background overflow-hidden">
      <main className="flex-1 flex items-center justify-center px-4 sm:px-6 min-h-0">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
          className="w-full max-w-3xl"
        >
          <LanguageSelector prominent onSelect={handleSelect} />
          <p className="text-center mt-8">
            <Link to="/test" className="text-sm text-gray-400 hover:text-accent underline-offset-4 hover:underline">
              {t('selftest.entry')}
            </Link>
          </p>
        </motion.div>
      </main>
    </div>
  )
}
