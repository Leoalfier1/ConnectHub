import { useI18n } from '../i18n/I18nProvider';
import type { NoticeTone } from '../types';

interface NoticePillProps {
  tone: NoticeTone;
  label: string;
  prefix?: string;
}

export default function NoticePill({ tone, label, prefix }: NoticePillProps) {
  const { t } = useI18n();

  return (
    <span
      className={`notice-pill notice-pill--${tone} inline-flex items-center rounded-full px-3 py-1 text-sm font-bold`}
    >
      <span className="sr-only">{prefix ?? t('noticePrefix')} </span>
      {label}
    </span>
  );
}
