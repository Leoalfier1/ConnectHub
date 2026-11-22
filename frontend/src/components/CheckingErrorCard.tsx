import { useI18n } from '../i18n/I18nProvider';

interface CheckingErrorCardProps {
  onTryAgain: () => void;
  onBack: () => void;
  isRetrying?: boolean;
}

export default function CheckingErrorCard({ onTryAgain, onBack, isRetrying = false }: CheckingErrorCardProps) {
  const { t } = useI18n();

  return (
    <section className="card-surface p-6 md:p-8" role="alert">
      <h2 className="text-xl font-bold text-navy">{t('errorTitle')}</h2>
      <p className="main-copy mt-3 text-body">{t('errorMessage')}</p>
      <div className="mt-6 flex flex-wrap gap-3">
        <button
          type="button"
          onClick={onTryAgain}
          disabled={isRetrying}
          className="primary-button px-5 font-semibold"
        >
          {t('tryAgain')}
        </button>
        <button type="button" onClick={onBack} className="control-outline px-5 font-semibold">
          {t('backToQuestionShort')}
        </button>
      </div>
    </section>
  );
}
