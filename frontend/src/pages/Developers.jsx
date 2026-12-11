import { Link } from 'react-router-dom'
import { useT } from '../i18n/LanguageContext'

const SNIPPET = `<script src="https://HCO-HOST/widget/v1.js" async></script>

<form action="/claim" method="post">
  <div class="hco-widget"
       data-sitekey="site_…"
       data-identity="user-or-wallet-id"
       data-lang="en"></div>
  <button>Continue</button>
  <!-- on success: hidden input "hco_token" -->
</form>`

function Code({ children }) {
  return (
    <pre className="mt-3 overflow-x-auto rounded-xl border border-[#2a2a38] bg-[#0b0b10] p-4 text-xs sm:text-sm text-gray-200 leading-relaxed">
      <code>{children}</code>
    </pre>
  )
}

function Section({ title, children }) {
  return (
    <section className="rounded-2xl border border-[#2a2a38] bg-card/60 p-5 sm:p-6">
      <h2 className="text-xl font-semibold">{title}</h2>
      {children}
    </section>
  )
}

export default function Developers() {
  const t = useT()
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 md:py-14">
      <h1 className="text-3xl md:text-4xl font-bold tracking-tight">{t('site.developers.title')}</h1>
      <p className="mt-3 text-gray-300 text-lg">{t('site.developers.lead')}</p>
      <div className="mt-6 flex flex-wrap gap-3">
        <a href="/v1/docs" className="px-5 py-2.5 rounded-xl bg-accent text-background font-semibold">
          {t('site.developers.docsLink')}
        </a>
        <Link to="/widget-demo" className="px-5 py-2.5 rounded-xl border border-[#2a2a38] hover:border-accent/60">
          {t('site.developers.demoLink')}
        </Link>
      </div>
      <div className="mt-10 space-y-6">
        <Section title={t('site.developers.widgetTitle')}>
          <p className="mt-2 text-gray-400">{t('site.developers.widgetText')}</p>
          <Code>{SNIPPET}</Code>
        </Section>
        <Section title={t('site.developers.apiTitle')}>
          <p className="mt-2 text-gray-400">{t('site.developers.apiText')}</p>
          <ol className="mt-3 space-y-2">
            {t('site.developers.apiSteps').map((s, i) => {
              const [endpoint, ...rest] = s.split(': ')
              return (
                <li key={s} className="flex gap-3 text-sm">
                  <span className="text-accent font-semibold">{i + 1}.</span>
                  <span>
                    <code className="text-gray-100 bg-white/5 rounded px-1.5 py-0.5">{endpoint}</code>{' '}
                    <span className="text-gray-400">{rest.join(': ')}</span>
                  </span>
                </li>
              )
            })}
          </ol>
        </Section>
        <Section title={t('site.developers.verifyTitle')}>
          <p className="mt-2 text-gray-400">{t('site.developers.verifyText')}</p>
        </Section>
        <Section title={t('site.developers.keysTitle')}>
          <p className="mt-2 text-gray-400">{t('site.developers.keysText')}</p>
        </Section>
      </div>
    </div>
  )
}
