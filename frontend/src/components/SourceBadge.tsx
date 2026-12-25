import { useI18n } from '../i18n/I18nProvider';

interface SourceBadgeProps {
  label?: string;
}

export default function SourceBadge({ label }: SourceBadgeProps) {
  const { t } = useI18n();
  return (
    <span className="verified-answer-badge inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-bold">
      <span aria-hidden="true">✓</span>
      {label ?? t('verifiedBadge')}
    </span>
  );
}
