import { useI18n } from '../i18n/I18nProvider';

export default function InfoNotice() {
  const { t } = useI18n();

  return (
    <section className="notice-surface p-6 md:p-8" aria-label={t('infoTitle')}>
      <h2 className="text-base font-bold text-navy md:text-lg">{t('infoTitle')}</h2>
      <p className="main-copy mt-2 text-muted">{t('infoBody')}</p>
    </section>
  );
}
