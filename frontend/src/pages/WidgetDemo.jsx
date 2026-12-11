import { Link } from 'react-router-dom'
import { useLanguage } from '../i18n/LanguageContext'
import { demoUrl } from '../site/routes'

export default function WidgetDemo() {
  const { t, lang } = useLanguage()
  const url = demoUrl(import.meta.env.VITE_DEMO_SITEKEY, lang)
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 md:py-14">
      <h1 className="text-3xl md:text-4xl font-bold tracking-tight">{t('site.demo.title')}</h1>
      <p className="mt-3 text-gray-300 text-lg">{t('site.demo.lead')}</p>
      <section className="mt-8 rounded-2xl border border-[#2a2a38] bg-card/60 p-5 sm:p-6">
        <h2 className="text-xl font-semibold">{t('site.demo.stepsTitle')}</h2>
        <ol className="mt-3 space-y-3">
          {t('site.demo.steps').map((s, i) => (
            <li key={s} className="flex gap-3">
              <span className="grid place-items-center shrink-0 w-7 h-7 rounded-full bg-accent/15 text-accent text-sm font-bold">{i + 1}</span>
              <span className="text-gray-300">{s}</span>
            </li>
          ))}
        </ol>
      </section>
      <div className="mt-8">
        {url ? (
          <a href={url} data-testid="demo-open" className="inline-block w-full sm:w-auto text-center px-8 py-3.5 rounded-xl bg-accent text-background font-semibold text-lg">
            {t('site.demo.open')} →
          </a>
        ) : (
          <p className="rounded-xl border border-[#2a2a38] p-4 text-gray-400">
            {t('site.demo.unavailable')}{' '}
            <Link to="/test" className="text-accent hover:underline">{t('site.home.cta')} →</Link>
          </p>
        )}
        <p className="mt-4 text-sm text-gray-500">{t('site.demo.note')}</p>
      </div>
    </div>
  )
}
