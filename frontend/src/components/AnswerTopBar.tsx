import { Link } from 'react-router-dom';
import { useI18n } from '../i18n/I18nProvider';

interface AnswerTopBarProps {
  question: string;
}

export default function AnswerTopBar({ question }: AnswerTopBarProps) {
  const { t } = useI18n();

  return (
    <section className="space-y-4" aria-labelledby="verified-answer-title">
      <p className="text-sm font-bold uppercase tracking-[0.18em] text-navy">
        {t('verifiedAnswerEyebrow')}
      </p>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-3xl">
          <h1
            id="verified-answer-title"
            tabIndex={-1}
            autoFocus
            className="text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
          >
            {t('verifiedAnswerTitle')}
          </h1>
          <p className="main-copy mt-3 text-lg text-muted md:text-xl">{t('verifiedAnswerSubtitle')}</p>
        </div>
        <Link to="/" state={{ question }} className="control-outline inline-flex items-center px-5 font-semibold no-underline">
          {t('backToHome')}
        </Link>
      </div>
    </section>
  );
}
