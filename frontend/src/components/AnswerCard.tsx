import { useI18n } from '../i18n/I18nProvider';
import type { SufficientResult } from '../types';
import { formatAnswerDate } from '../utils/answer';
import AnswerActions from './AnswerActions';
import InfoGrid from './InfoGrid';
import RequirementsList from './RequirementsList';
import SourceBadge from './SourceBadge';

interface AnswerCardProps {
  result: SufficientResult;
}

export default function AnswerCard({ result }: AnswerCardProps) {
  const { t } = useI18n();
  const answer = result.answer;
  const copyText = [
    `${t('answerTitle')} — ${result.service.title}`,
    answer.intro,
    `${t('requirementsLabel')}:`,
    ...answer.requirements.map((item, index) => `${index + 1}. ${item}`),
    `${t('officeLabel')}: ${[answer.office.name, answer.office.location].filter(Boolean).join(' — ')}`,
    `${t('feesLabel')}: ${[answer.fees.amount, answer.fees.note].filter(Boolean).join(' — ')}`,
    `${t('processingTimeLabel')}: ${answer.processing_time}`,
    `${t('conditionsLabel')}: ${answer.conditions}`,
  ]
    .filter(Boolean)
    .join('\n');

  return (
    <article className="card-surface p-6 md:p-8" aria-labelledby="answer-card-title">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="answer-card-title" className="text-2xl font-bold text-navy">
          {t('answerTitle')}
        </h2>
        <SourceBadge />
      </div>
      <p className="mt-2 text-sm text-muted">{result.service.title}</p>

      {result.is_sample && (
        <p className="notice-surface mt-4 p-3 text-sm font-semibold text-navy">{t('sampleNotice')}</p>
      )}

      <p className="main-copy mt-6 text-body">{answer.intro}</p>

      <section className="mt-6" aria-labelledby="requirements-heading">
        <h3 id="requirements-heading" className="text-lg font-bold text-navy">
          {t('requirementsLabel')}
        </h3>
        <RequirementsList items={answer.requirements} />
      </section>

      <InfoGrid answer={answer} />

      <p className="mt-6 text-sm text-muted">
        {t('generatedAt', { date: formatAnswerDate(result.answer_language, result.generated_at) })}
      </p>

      <AnswerActions text={copyText} language={result.answer_language} sources={result.sources} />
    </article>
  );
}
