import { Outlet, useLocation } from 'react-router-dom';
import Header from './Header';
import Footer from './Footer';
import { useI18n } from '../i18n/I18nProvider';

export default function Layout() {
  const { t } = useI18n();
  const location = useLocation();

  return (
    <div className="flex min-h-screen flex-col bg-page text-body">
      <a href="#main-content" className="skip-link">
        {t('skipToMain')}
      </a>
      <Header />
      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto w-full max-w-content flex-1 px-6 py-12 focus:outline-none md:py-16"
      >
        <Outlet />
      </main>
      <Footer showAdmin={location.pathname === '/'} />
    </div>
  );
}
