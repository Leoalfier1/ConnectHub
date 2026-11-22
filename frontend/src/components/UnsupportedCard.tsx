import { useI18n } from '../i18n/I18nProvider';

interface UnsupportedCardProps {
  onTryExample: () => void;
}

export default function UnsupportedCard({ onTryExample }: UnsupportedCardProps) {
  const { t } = useI18n();

  return (
    <section className="card-surface p-6 md:p-8" aria-labelledby="unsupported-heading">
      <h2 id="unsupported-heading" className="text-2xl font-bold text-navy">
        {t('unsupportedH2')}
      </h2>
      <p className="main-copy mt-4 max-w-3xl text-muted">{t('unsupportedParagraph')}</p>
      <button
        type="button"
        onClick={onTryExample}
        className="control-outline mt-6 inline-flex items-center px-5 font-semibold"
      >
        {t('unsupportedTryLabel', { example: t('unsupportedExample') })}
      </button>
    </section>
  );
}
