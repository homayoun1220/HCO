import { Link, Navigate, useLocation } from 'react-router-dom'
import { motion } from 'framer-motion'
import { useT } from '../i18n/LanguageContext'
import { studyRedirect } from '../site/routes'

const CARDS = [
  { key: 'leaderboard', to: '/leaderboard', icon: 'M4 20V10M10 20V4M16 20v-7M22 20H2' },
  { key: 'demo', to: '/widget-demo', icon: 'M4 5h16v14H4zM4 9h16M8 13h4' },
  { key: 'developers', to: '/developers', icon: 'M8 8l-4 4 4 4M16 8l4 4-4 4M14 5l-4 14' },
]

export default function Home() {
  const { search } = useLocation()
  const redirect = studyRedirect(search)
  if (redirect) return <Navigate to={redirect} replace />
  return <HomeContent />
}

function HomeContent() {
  const t = useT()
  return (
    <div>
      <section className="relative overflow-hidden">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{ background: 'radial-gradient(60% 55% at 50% 0%, rgb(var(--hco-accent) / 0.14), transparent 70%)' }}
        />
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
          className="relative max-w-3xl mx-auto px-4 pt-16 pb-14 md:pt-24 md:pb-20 text-center"
        >
          <p className="inline-block rounded-full border border-accent/40 bg-accent/10 px-3 py-1 text-xs font-semibold uppercase tracking-widest text-accent">
            {t('site.home.eyebrow')}
          </p>
          <h1 className="mt-5 text-4xl sm:text-5xl md:text-6xl font-bold tracking-tight leading-tight">{t('site.home.title')}</h1>
          <p className="mt-5 text-lg text-gray-300 leading-relaxed">{t('site.home.lead')}</p>
          <div className="mt-9 flex flex-col items-center gap-3">
            <Link
              to="/test"
              data-testid="home-cta"
              className="w-full sm:w-auto px-10 py-4 rounded-2xl bg-accent text-background text-xl font-bold shadow-lg shadow-accent/20 hover:brightness-110 transition"
            >
              {t('site.home.cta')} →
            </Link>
            <p className="text-sm text-gray-400">{t('site.home.ctaNote')}</p>
          </div>
        </motion.div>
      </section>

      <section className="max-w-5xl mx-auto px-4 py-10" aria-labelledby="how">
        <h2 id="how" className="text-2xl font-bold mb-6 text-center">{t('site.home.howTitle')}</h2>
        <ol className="grid gap-4 md:grid-cols-3">
          {t('site.home.steps').map((s, i) => (
            <li key={s.title} className="rounded-2xl border border-[#2a2a38] bg-card/60 p-5">
              <span className="grid place-items-center w-8 h-8 rounded-full bg-accent/15 text-accent font-bold">{i + 1}</span>
              <h3 className="mt-3 font-semibold">{s.title}</h3>
              <p className="mt-1 text-sm text-gray-400">{s.text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="max-w-5xl mx-auto px-4 py-10" aria-labelledby="explore">
        <h2 id="explore" className="text-2xl font-bold mb-6 text-center">{t('site.home.exploreTitle')}</h2>
        <div className="grid gap-4 md:grid-cols-3">
          {CARDS.map(({ key, to, icon }) => (
            <Link
              key={key}
              to={to}
              className="group rounded-2xl border border-[#2a2a38] bg-card/60 p-6 hover:border-accent/60 transition-colors"
            >
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="text-accent" aria-hidden="true">
                <path d={icon} strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <h3 className="mt-4 text-lg font-semibold">{t(`site.home.cards.${key}.title`)}</h3>
              <p className="mt-1 text-sm text-gray-400">{t(`site.home.cards.${key}.text`)}</p>
              <p className="mt-4 text-sm font-medium text-accent group-hover:underline underline-offset-4">
                {t(`site.home.cards.${key}.link`)} →
              </p>
            </Link>
          ))}
        </div>
      </section>
    </div>
  )
}
