import { PublicLanguageProvider } from '../i18n/LanguageContext'
import { A11yProvider } from '../A11yContext'
import SiteNav from './SiteNav'
import SiteFooter from './SiteFooter'

// Every public page: its own language choice (en/es, apart from the study's),
// accessibility options, the shared navigation and footer.
export default function PublicLayout({ children }) {
  return (
    <PublicLanguageProvider>
      <A11yProvider>
        <div className="min-h-screen flex flex-col">
          <SiteNav />
          <main id="main" className="flex-1">
            {children}
          </main>
          <SiteFooter />
        </div>
      </A11yProvider>
    </PublicLanguageProvider>
  )
}
