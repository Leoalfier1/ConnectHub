import { useI18n } from '../i18n/I18nProvider';
import type { Language, SourceSummary } from '../types';
import { formatAnswerDate } from '../utils/answer';

interface SourceCardProps {
  source: SourceSummary;
  onSelect: (documentId: string) => void;
  language: Language;
}

export default function SourceCard({ source, onSelect, language }: SourceCardProps) {
  const { t } = useI18n();
  const dates = [
    source.issue_date ? t('sourceIssued', { date: formatAnswerDate(language, source.issue_date) }) : '',
    source.valid_until ? t('sourceValidUntil', { date: formatAnswerDate(language, source.valid_until) }) : '',
  ].filter(Boolean);

  return (
    <article className="rounded-lg border border-chip-border p-4">
      <button
        type="button"
        className="w-full text-left"
        onClick={() => onSelect(source.id)}
        title={source.title}
        aria-label={`${t(source.is_sample ? 'previewSampleSourceAction' : 'previewSourceAction')}: ${source.title}`}
      >
        <span className="inline-flex rounded-full bg-page px-2 py-1 text-xs font-bold text-navy">
          {t('sourceStatusApproved')}
        </span>
        <span className="mt-2 block text-base font-bold text-navy">{source.title}</span>
        <span className="mt-1 block text-sm text-muted">{source.office}</span>
        {source.is_sample && <span className="mt-2 block text-xs text-muted">{t('sampleNotice')}</span>}
        {dates.length > 0 && <span className="mt-2 block text-xs text-muted">{dates.join(' · ')}</span>}
        <span className="mt-1 block text-xs text-muted">
          {t('referencedFields')}: {source.referenced_fields.join(', ')}
        </span>
        <span className="mt-3 inline-flex min-h-[44px] items-center font-semibold text-navy underline">
          {t(source.is_sample ? 'previewSampleSourceAction' : 'previewSourceAction')} ↗
        </span>
      </button>
    </article>
  );
}
