import { useI18n } from '../i18n/I18nProvider';
import type { SufficientResult } from '../types';
import { formatAnswerDate } from '../utils/answer';
import AnswerActions from './AnswerActions';
import InfoGrid from './InfoGrid';
import RequirementsList from './RequirementsList';
import SourceBadge from './SourceBadge';
import SourceLinkButton from './SourceLinkButton';

interface AnswerCardProps {
  result: SufficientResult;
  idPrefix?: string;
  focusField?: string | null;
  mode?: 'default' | 'conversation';
  showBadge?: boolean;
  onPreviewSource: (documentId: string) => void;
}

export default function AnswerCard({ result, idPrefix, focusField, mode = 'default', showBadge = true, onPreviewSource }: AnswerCardProps) {
  const { t } = useI18n();
  const answer = result.answer;
  const primarySource = result.sources[0];
  const titleId = idPrefix ? `answer-card-title-${idPrefix}` : 'answer-card-title';
  const requirementsId = idPrefix ? `requirements-heading-${idPrefix}` : 'requirements-heading';
  const title = mode === 'conversation' ? result.service.title : t('conversationAnsweredLabel');
  const copyText = [
    `${title} — ${result.service.title}`,
    answer.intro,
    `${t('requirementsLabel')}:`,
    ...answer.requirements.map((item, index) => `${index + 1}. ${item}`),
    `${t('officeLabel')}: ${[answer.office.name, answer.office.location].filter(Boolean).join(' — ')}`,
    `${t('feesLabel')}: ${[answer.fees.amount, answer.fees.note].filter(Boolean).join(' — ')}`,
    `${t('processingTimeLabel')}: ${answer.processing_time}`,
    `${t('conditionsLabel')}: ${answer.conditions}`,
    `${t('sourcesLabel')}: ${result.sources.map((source) => source.title).join(' · ')}`,
  ]
    .filter(Boolean)
    .join('\n');

  return (
    <article className="card-surface p-6 md:p-8" aria-labelledby={titleId}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={titleId} className="text-2xl font-bold text-navy">
          {title}
        </h2>
        {showBadge && (
          <SourceBadge label={mode === 'conversation' ? t('conversationVerifiedLabel') : undefined} />
        )}
      </div>
      {mode !== 'conversation' && <p className="mt-2 text-sm text-muted">{result.service.title}</p>}

      {result.is_sample && (
        <p className="notice-surface mt-4 p-3 text-sm font-semibold text-navy">{t('sampleNotice')}</p>
      )}

      <p className="main-copy mt-6 text-body">{answer.intro}</p>

      <section className="mt-6" aria-labelledby={requirementsId}>
        <h3 id={requirementsId} className="text-lg font-bold text-navy">
          {t('requirementsLabel')}
        </h3>
        <RequirementsList
          items={answer.requirements}
          focused={Boolean(focusField && /requirement/i.test(focusField))}
          focusLabel={t('conversationFocusLabel')}
        />
      </section>

      <InfoGrid answer={answer} focusField={focusField} focusLabel={t('conversationFocusLabel')} />

      <p className="mt-6 text-sm text-muted">
        {t('generatedAt', { date: formatAnswerDate(result.answer_language, result.generated_at) })}
      </p>

      {primarySource && (
        <div className="mt-3">
          <SourceLinkButton
            documentId={primarySource.id}
            title={primarySource.title}
            onSelect={onPreviewSource}
          />
        </div>
      )}

      <AnswerActions
        text={copyText}
        language={result.answer_language}
        sources={result.sources}
        mode={mode}
      />
    </article>
  );
}
