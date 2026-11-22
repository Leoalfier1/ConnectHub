import { Link } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';

export default function NotFoundPage() {
  const { t } = useI18n();

  return (
    <div className="mx-auto max-w-3xl">
      <section className="card-surface p-6 md:p-8" aria-labelledby="not-found-title">
        <h1 id="not-found-title" className="text-3xl font-bold text-navy">
          {t('notFoundTitle')}
        </h1>
        <p className="main-copy mt-4 text-muted">{t('notFoundBody')}</p>
        <Link
          to="/"
          className="control-outline mt-6 inline-flex items-center justify-center px-5 font-semibold no-underline"
        >
          {t('goHome')}
        </Link>
      </section>
    </div>
  );
}
