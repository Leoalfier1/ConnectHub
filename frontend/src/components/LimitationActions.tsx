import { Link } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';
import { clearLastQuestion } from '../utils/storage';

export default function LimitationActions() {
  const { t } = useI18n();

  return (
    <section className="limitation-actions flex flex-wrap gap-3" aria-label={t('moreActions')}>
      <Link
        to="/"
        state={{ question: '', prefill: '', focusInput: true }}
        onClick={clearLastQuestion}
        className="control-outline inline-flex items-center px-5 font-semibold no-underline"
      >
        {t('askAnother')}
      </Link>
      <button
        type="button"
        className="control-outline px-5 font-semibold"
        onClick={() => window.print()}
      >
        {t('limitationPrint')}
      </button>
    </section>
  );
}
