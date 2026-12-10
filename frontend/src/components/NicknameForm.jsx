import { useState } from 'react'
import { setSelfTestNickname } from '../api'
import { useT } from '../i18n/LanguageContext'
import { errorText, isRateLimited } from '../rateLimit'

// Opt-in leaderboard nickname for a finished self-test. Nothing is sent
// unless the player submits the form.
export default function NicknameForm({ sessionId, initial = null }) {
  const t = useT()
  const [value, setValue] = useState('')
  const [saved, setSaved] = useState(initial)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const send = async (nickname) => {
    setBusy(true)
    setError(null)
    try {
      const { data } = await setSelfTestNickname(sessionId, nickname)
      setSaved(data.nickname)
      if (!data.nickname) setValue('')
    } catch (e) {
      setError(
        isRateLimited(e)
          ? errorText(t, e, 'selftest.error')
          : t('leaderboard.join.error', { msg: e?.response?.data?.detail ?? '' }),
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="rounded-xl border border-[#2a2a38] bg-card/60 p-4 mb-8" data-testid="nickname-form">
      <h2 className="font-semibold mb-1">{t('leaderboard.join.title')}</h2>
      <p className="text-xs text-gray-400 mb-3">{t('leaderboard.join.hint')}</p>
      {saved ? (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span className="text-accent">{t('leaderboard.join.saved', { nick: saved })}</span>
          <button type="button" disabled={busy} onClick={() => send(null)} className="text-gray-400 underline">
            {t('leaderboard.join.remove')}
          </button>
        </div>
      ) : (
        <form
          className="flex flex-col sm:flex-row gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (value.trim()) send(value)
          }}
        >
          <input
            value={value}
            onChange={(e) => setValue(e.target.value)}
            maxLength={20}
            placeholder={t('leaderboard.join.placeholder')}
            className="flex-1 px-3 py-2 rounded-lg bg-background border border-[#2a2a38] text-white"
          />
          <button
            type="submit"
            disabled={busy || value.trim().length < 2}
            className="px-4 py-2 rounded-lg bg-accent text-background font-semibold disabled:opacity-40"
          >
            {t('leaderboard.join.save')}
          </button>
        </form>
      )}
      {error && <p className="text-danger text-xs mt-2">{error}</p>}
    </section>
  )
}
