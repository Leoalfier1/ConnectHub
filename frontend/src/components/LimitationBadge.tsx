import { useI18n } from '../i18n/I18nProvider';

export default function LimitationBadge() {
  const { t } = useI18n();

  return (
    <span className="limitation-badge inline-flex items-center rounded-full px-3 py-1 text-sm font-bold uppercase tracking-[0.12em]">
      {t('limitationBadge')}
    </span>
  );
}
