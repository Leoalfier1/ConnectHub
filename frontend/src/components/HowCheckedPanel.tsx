import { useI18n } from '../i18n/I18nProvider';
import type { CheckingSummary } from '../types';

interface HowCheckedPanelProps {
  summary: CheckingSummary;
}

export default function HowCheckedPanel({ summary }: HowCheckedPanelProps) {
  const { t } = useI18n();
  const statusKey =
    summary.decision.status === 'sufficient' ? 'statusSufficient' : 'statusInsufficient';
  const keywords = summary.mapping.matched_keywords ?? [];
  const fields = summary.mapping.required_fields ?? [];

  return (
    <section className="card-surface p-5 md:p-6" aria-labelledby="how-checked-title">
      <h2 id="how-checked-title" className="text-xl font-bold text-navy">
        {t('howCheckedLabel')}
      </h2>
      <dl className="mt-4 space-y-4">
        <div>
          <dt className="text-sm font-bold text-navy">{t('howCheckedMapping')}</dt>
          <dd className="main-copy mt-1 text-body">
            {summary.mapping.service_title || '—'}
            <span className="mt-1 block text-sm text-muted">
              {t('matchedKeywords')}: {keywords.length ? keywords.join(', ') : '—'}
            </span>
            {fields.length > 0 && (
              <span className="block text-sm text-muted">{fields.join(' · ')}</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-sm font-bold text-navy">{t('howCheckedRetrieval')}</dt>
          <dd className="main-copy mt-1 text-body">
            {t('approvedPassages')}: {summary.retrieval.approved_passages ?? 0}
          </dd>
        </div>
        <div>
          <dt className="text-sm font-bold text-navy">{t('howCheckedAssessment')}</dt>
          <dd className="mt-2 space-y-2">
            {summary.assessment.map((item) => (
              <div
                key={item.field}
                className="verified-answer-assessment flex flex-wrap items-center justify-between gap-2 rounded border border-chip-border px-3 py-2 text-sm"
              >
                <span className="font-semibold text-navy">{item.field}</span>
                <span className="text-muted">
                  {item.status === 'supported' ? t('supported') : t('missing')}
                  {item.source_title ? ` · ${item.source_title}` : ''}
                  {item.section ? ` · ${item.section}` : ''}
                </span>
              </div>
            ))}
          </dd>
        </div>
        <div>
          <dt className="text-sm font-bold text-navy">{t('howCheckedSelective')}</dt>
          <dd className="main-copy mt-1 text-body">
            {summary.selective_retrieval.needed ? t('needed') : t('notNeeded')}
            {(summary.selective_retrieval.missing_fields ?? []).length > 0 &&
              ` · ${summary.selective_retrieval.missing_fields?.join(', ')}`}
          </dd>
        </div>
        <div>
          <dt className="text-sm font-bold text-navy">{t('howCheckedDecision')}</dt>
          <dd className="main-copy mt-1 font-semibold text-navy">{t(statusKey)}</dd>
        </div>
      </dl>
    </section>
  );
}
