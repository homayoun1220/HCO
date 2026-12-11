import { useEffect, useState } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { PUBLIC_LANGUAGES, useLanguage } from '../i18n/LanguageContext'
import { NAV_LINKS } from '../site/routes'

function LanguageToggle({ className = '' }) {
  const { lang, setLang, t } = useLanguage()
  return (
    <div role="group" aria-label={t('publicLang.label')} className={`flex gap-1 text-sm ${className}`}>
      {Object.values(PUBLIC_LANGUAGES).map(({ code }) => (
        <button
          key={code}
          type="button"
          lang={code}
          onClick={() => setLang(code)}
          aria-pressed={lang === code}
          title={PUBLIC_LANGUAGES[code].label}
          className={`px-2 py-1 rounded-md uppercase font-medium tracking-wide ${
            lang === code ? 'bg-accent/15 text-accent' : 'text-gray-400 hover:text-white'
          }`}
        >
          {code}
        </button>
      ))}
    </div>
  )
}

const linkClass = ({ isActive }) =>
  `px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
    isActive ? 'text-white bg-white/5' : 'text-gray-400 hover:text-white'
  }`

// Shared top navigation for the public website. Admin and the research study
// are deliberately not listed.
export default function SiteNav() {
  const { t } = useLanguage()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()

  useEffect(() => setOpen(false), [pathname])

  return (
    <header className="sticky top-0 z-30 border-b border-[#2a2a38] bg-background/85 backdrop-blur">
      <nav aria-label={t('site.nav.label')} className="max-w-6xl mx-auto flex items-center justify-between gap-4 px-4 h-14">
        <Link to="/" className="flex items-center gap-2 font-bold text-lg tracking-tight" data-testid="site-brand">
          <span aria-hidden="true" className="grid place-items-center w-7 h-7 rounded-lg bg-accent text-background text-sm">H</span>
          <span>{t('site.brand')}</span>
        </Link>
        <ul className="hidden md:flex items-center gap-1">
          {NAV_LINKS.map(({ to, key, end }) => (
            <li key={key}>
              <NavLink to={to} end={end} className={linkClass}>
                {t(`site.nav.${key}`)}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="hidden md:flex items-center gap-3">
          <LanguageToggle />
          <Link to="/test" className="px-4 py-2 rounded-lg bg-accent text-background text-sm font-semibold hover:brightness-110">
            {t('site.home.cta')}
          </Link>
        </div>
        <button
          type="button"
          className="md:hidden p-2 -me-2 rounded-lg text-gray-300 hover:text-white"
          aria-expanded={open}
          aria-controls="site-menu"
          aria-label={open ? t('site.nav.close') : t('site.nav.menu')}
          onClick={() => setOpen((o) => !o)}
        >
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            {open ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
          </svg>
        </button>
      </nav>
      {open && (
        <div id="site-menu" className="md:hidden border-t border-[#2a2a38] px-4 pb-4">
          <ul className="flex flex-col py-2">
            {NAV_LINKS.map(({ to, key, end }) => (
              <li key={key}>
                <NavLink to={to} end={end} className={(s) => `block ${linkClass(s)} text-base`}>
                  {t(`site.nav.${key}`)}
                </NavLink>
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between">
            <LanguageToggle />
            <Link to="/test" className="px-4 py-2 rounded-lg bg-accent text-background text-sm font-semibold">
              {t('site.home.cta')}
            </Link>
          </div>
        </div>
      )}
    </header>
  )
}
