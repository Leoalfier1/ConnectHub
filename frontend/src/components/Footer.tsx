import { Link } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';

interface FooterProps {
  showAdmin?: boolean;
}

export default function Footer({ showAdmin = true }: FooterProps) {
  const { t, messages } = useI18n();

  return (
    <footer className="border-t-[length:var(--border-width)] border-border bg-card">
      <div className="mx-auto flex w-full max-w-content flex-col gap-6 px-6 py-8 md:flex-row md:items-center md:justify-between">
        <div>
          <div className="font-bold text-navy">{t('footerBrand')}</div>
          <p className="main-copy mt-1 max-w-xl text-sm text-muted">{messages.footerNote}</p>
        </div>
        {showAdmin && (
          <Link
            to="/admin/login"
            className="control-outline inline-flex items-center justify-center px-5 font-semibold no-underline"
          >
            {t('adminSignIn')}
          </Link>
        )}
      </div>
    </footer>
  );
}
