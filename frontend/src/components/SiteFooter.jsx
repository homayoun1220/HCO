import { Link } from 'react-router-dom'
import { useT } from '../i18n/LanguageContext'
import { NAV_LINKS, STUDY_ENTRY } from '../site/routes'

export default function SiteFooter() {
  const t = useT()
  const year = new Date().getUTCFullYear()
  return (
    <footer className="border-t border-[#2a2a38] mt-16">
      <div className="max-w-6xl mx-auto px-4 py-10 grid gap-8 sm:grid-cols-3 text-sm">
        <div>
          <p className="font-semibold text-white">{t('site.brandLong')}</p>
          <p className="mt-2 text-gray-400">{t('site.footer.tagline')}</p>
        </div>
        <div>
          <p className="font-semibold text-white">{t('site.footer.explore')}</p>
          <ul className="mt-2 space-y-1">
            {NAV_LINKS.map(({ to, key }) => (
              <li key={key}>
                <Link to={to} className="text-gray-400 hover:text-accent">{t(`site.nav.${key}`)}</Link>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <p className="font-semibold text-white">{t('site.footer.research')}</p>
          <ul className="mt-2 space-y-1">
            <li>
              <Link to={STUDY_ENTRY} className="text-gray-400 hover:text-accent">{t('site.footer.studyEntry')}</Link>
            </li>
            <li>
              <a href="/v1/docs" className="text-gray-400 hover:text-accent">{t('site.footer.apiDocs')}</a>
            </li>
          </ul>
        </div>
      </div>
      <div className="max-w-6xl mx-auto px-4 pb-8 text-xs text-gray-500 flex flex-col sm:flex-row sm:justify-between gap-1">
        <span>© {year} HCO</span>
        <span>{t('site.footer.note')}</span>
      </div>
    </footer>
  )
}
