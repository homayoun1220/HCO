import { PUBLIC_LANGUAGES, useLanguage } from '../i18n/LanguageContext'

// en / es / fa switcher for the public self-test pages.
export default function PublicLanguageSwitcher() {
  const { lang, setLang, t } = useLanguage()
  return (
    <div role="group" aria-label={t('publicLang.label')} className="flex justify-end gap-1 px-4 pt-3 text-sm">
      {Object.values(PUBLIC_LANGUAGES).map(({ code, label }) => (
        <button
          key={code}
          type="button"
          lang={code}
          dir={PUBLIC_LANGUAGES[code].dir}
          onClick={() => setLang(code)}
          aria-pressed={lang === code}
          className={`px-3 py-1 rounded-lg border ${
            lang === code ? 'border-accent text-accent' : 'border-[#2a2a38] text-gray-400 hover:text-white'
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
